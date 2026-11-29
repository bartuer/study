#!/usr/bin/env python3
"""
Repair a corrupted Copilot CLI session by synthesizing tool.execution_complete
events for orphan tool_use calls (assistant emitted a tool_call but no
tool_result was ever recorded because the CLI crashed mid-execution).

Usage:
    python3 repair.py <session-uuid>
    python3 repair.py <session-name>          # e.g. dc.research
    python3 repair.py <path-to-session-dir>
    python3 repair.py <path-to-events.jsonl>
    python3 repair.py <arg> --no-empty-assistant   # skip empty-assistant fix

Three corruption classes are repaired (all in a single pass):

  1. Orphan tool_use — an assistant.message requested a tool call but no
     matching tool.execution_complete was ever recorded. Fixed by INJECTING a
     synthetic tool.execution_complete. → API 400: "tool_call_ids did not have
     response messages".

  2. Empty assistant message — an assistant.message with neither content nor
     toolRequests (typically recorded right after the user SKIPPED an ask_user
     prompt). The API rejects it with 400: "Assistant message must have either
     content, tool_calls, or function_call". Fixed by REMOVING the empty event
     and re-parenting any child event (parentId == removed id) onto the removed
     event's own parentId, so the event tree stays intact. Disable with
     --no-empty-assistant.

  3. Empty assistant turn — an assistant.turn_start followed directly by an
     assistant.turn_end with no content-bearing event between them (either
     nothing at all, or ONLY empty assistant.messages that class 2 would strip).
     Materializes as replay error 400 or a stuck resume. Fixed by REMOVING both
     the turn_start and turn_end (and any empty assistant.messages between
     them), then re-parenting downstream events onto the turn_start's own
     parentId. The scanner treats empty assistant.messages as non-content, so a
     class-2-inside-class-3 nesting is detected and repaired in a SINGLE pass
     rather than requiring two runs. Also disabled by --no-empty-assistant.

Resolution order:
    1. If the argument is an existing path (file or dir), use it directly.
    2. If it looks like a UUID and ~/.copilot/session-state/<uuid>/events.jsonl
       exists, use that.
    3. Otherwise treat as a session NAME and look it up in
       ~/.copilot/session-store.db (sessions.summary). When multiple sessions
       share the name, pick the most recently updated one and warn.
    4. Last-resort: scan workspace.yaml files for `name: <arg>` matches.

Behaviour:
    - Walks events.jsonl, finds every tool.execution_start without a matching
      tool.execution_complete.
    - For each orphan, synthesizes a minimal tool.execution_complete event
      placed immediately after the orphan start. The synthetic event is wired
      so its toolCallId, interactionId, turnId, model, and parentId all match
      the canonical shape the Copilot CLI itself would have written.
    - Never edits in place: writes events.jsonl.repaired first, re-verifies,
      then backs the original up to events.jsonl.bak and swaps the file in.
    - Preserves strict (0600) permissions on the new events.jsonl.
    - Exits 0 with no file changes when there are no orphans to fix.
    - Exits non-zero (leaving everything untouched) on any parse or verify
      failure.

This script is the executable counterpart of the SKILL.md alongside it. Read
the skill doc before running on a session you can't afford to re-corrupt.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import sqlite3
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

UUID_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.IGNORECASE
)

# ---------------------------------------------------------------------------
# Recovery message the model will read on replay. Keep it short and factual —
# the model needs to understand the original execution was lost and not try to
# trust any synthesized output.
# ---------------------------------------------------------------------------
RECOVERY_TEXT = (
    "<recovery>\n"
    "This tool call was never completed because the Copilot CLI session\n"
    "crashed or shut down before tool.execution_complete could be written.\n"
    "A synthetic completion event was injected during session repair so the\n"
    "Anthropic API stops rejecting the conversation for an orphan tool_use\n"
    "with no matching tool_result.\n"
    "</recovery>"
)

# CLASS 4 -- a FAILED tool call recorded with an empty `result` object, so
# `result.content` is absent and serialises as null.  The API rejects the whole
# conversation with "tool.content.str: Input should be a valid string".
CONTENT_RECOVERY_NOTE = (
    "<recovery>\n"
    "This tool call FAILED and the Copilot CLI recorded it with an empty\n"
    "result object, so result.content was absent and serialised as null.\n"
    "The Anthropic API requires a tool result's content to be a string and\n"
    "rejected the conversation with 'tool.content.str: Input should be a\n"
    "valid string'. A placeholder was written during session repair; the\n"
    "original tool output was never captured and is not recoverable.\n"
    "</recovery>"
)


def parse_ts(ts: str) -> datetime:
    """Parse an ISO-8601 timestamp; tolerate the trailing Z that Python <3.11 rejects."""
    return datetime.fromisoformat(ts.replace("Z", "+00:00"))


def fmt_ts(dt: datetime) -> str:
    """Format a datetime back to the CLI's canonical millisecond-precision UTC."""
    dt = dt.astimezone(timezone.utc)
    return dt.strftime("%Y-%m-%dT%H:%M:%S.") + f"{dt.microsecond // 1000:03d}Z"


def _state_root() -> Path:
    return Path(os.environ.get("HOME", "/root")) / ".copilot" / "session-state"


def _events_for_uuid(uuid_str: str) -> Path | None:
    candidate = _state_root() / uuid_str / "events.jsonl"
    return candidate if candidate.is_file() else None


def _resolve_by_name_sqlite(name: str) -> list[tuple[str, str]]:
    """
    Look up sessions whose `summary` equals `name` in ~/.copilot/session-store.db.
    Returns a list of (uuid, updated_at) tuples, newest first. Empty list if no
    match or the DB is missing/unreadable.
    """
    db = Path(os.environ.get("HOME", "/root")) / ".copilot" / "session-store.db"
    if not db.is_file():
        return []
    try:
        # read-only + immutable so we don't fight a running CLI's writer
        uri = f"file:{db}?mode=ro&immutable=1"
        conn = sqlite3.connect(uri, uri=True, timeout=2.0)
        try:
            rows = conn.execute(
                "SELECT id, COALESCE(updated_at, created_at, '') "
                "FROM sessions WHERE summary = ? "
                "ORDER BY updated_at DESC, created_at DESC",
                (name,),
            ).fetchall()
        finally:
            conn.close()
        return [(r[0], r[1] or "") for r in rows]
    except sqlite3.Error as e:
        print(f"[resolve] sqlite lookup failed ({e}); falling back to yaml scan",
              file=sys.stderr)
        return []


def _resolve_by_name_yaml(name: str) -> list[tuple[str, str]]:
    """
    Fallback: scan every workspace.yaml under ~/.copilot/session-state/*/ for a
    line like `name: <name>`. Returns (uuid, mtime_iso) tuples, newest first.
    Slower than sqlite but works when the store is corrupt or out-of-date.
    """
    root = _state_root()
    if not root.is_dir():
        return []
    matches: list[tuple[str, float]] = []
    # match `name: dc.research` with optional surrounding quotes/whitespace
    pattern = re.compile(
        r"^\s*name\s*:\s*['\"]?" + re.escape(name) + r"['\"]?\s*$",
        re.MULTILINE,
    )
    for sess_dir in root.iterdir():
        if not sess_dir.is_dir():
            continue
        ws = sess_dir / "workspace.yaml"
        ev = sess_dir / "events.jsonl"
        if not ws.is_file() or not ev.is_file():
            continue
        try:
            txt = ws.read_text(errors="replace")
        except OSError:
            continue
        if pattern.search(txt):
            matches.append((sess_dir.name, ev.stat().st_mtime))
    matches.sort(key=lambda x: x[1], reverse=True)
    return [
        (uuid_str, datetime.fromtimestamp(mt, tz=timezone.utc).isoformat())
        for uuid_str, mt in matches
    ]


def resolve_events_path(arg: str) -> Path:
    """
    Resolve `arg` to an events.jsonl path. Accepts (in priority order):
      1. an existing path (file or directory containing events.jsonl)
      2. a UUID under ~/.copilot/session-state/
      3. a session name — looked up via session-store.db (`sessions.summary`)
      4. a session name — fallback workspace.yaml scan

    On ambiguous name match, picks the most recently updated session and
    prints a warning listing the others.
    """
    p = Path(arg).expanduser()
    if p.is_file():
        return p
    if p.is_dir():
        candidate = p / "events.jsonl"
        if candidate.is_file():
            return candidate
        raise FileNotFoundError(f"no events.jsonl under {p}")

    # UUID form
    if UUID_RE.match(arg):
        candidate = _events_for_uuid(arg)
        if candidate:
            return candidate
        raise FileNotFoundError(
            f"UUID {arg!r} has no events.jsonl under {_state_root()}"
        )

    # Name form — try sqlite first, fall back to yaml scan
    rows = _resolve_by_name_sqlite(arg) or _resolve_by_name_yaml(arg)
    if not rows:
        raise FileNotFoundError(
            f"could not resolve {arg!r}: not a path, not a UUID, and no session "
            f"named {arg!r} found in session-store.db or workspace.yaml files "
            f"under {_state_root()}"
        )

    chosen_uuid, chosen_ts = rows[0]
    if len(rows) > 1:
        print(
            f"[resolve] WARNING: {len(rows)} sessions named {arg!r} — "
            f"picking most recent ({chosen_uuid} updated {chosen_ts}):",
            file=sys.stderr,
        )
        for uuid_str, ts in rows[1:]:
            print(f"           also: {uuid_str} updated {ts}", file=sys.stderr)
        print(
            f"[resolve] if that's the wrong one, re-run with the explicit UUID",
            file=sys.stderr,
        )
    else:
        print(
            f"[resolve] name {arg!r} -> {chosen_uuid} (updated {chosen_ts})",
            file=sys.stderr,
        )

    candidate = _events_for_uuid(chosen_uuid)
    if not candidate:
        raise FileNotFoundError(
            f"session {chosen_uuid} ({arg!r}) has no events.jsonl on disk"
        )
    return candidate


def is_empty_assistant(obj: dict) -> bool:
    """
    True if `obj` is an assistant.message with NEITHER usable content NOR any
    tool request — the shape the Anthropic API rejects with
    "Assistant message must have either content, tool_calls, or function_call".

    Content is considered empty when it is None, a blank/whitespace-only string,
    or an empty list. toolRequests must also be empty/absent.
    """
    if obj.get("type") != "assistant.message":
        return False
    d = obj.get("data", {}) or {}
    if d.get("toolRequests"):
        return False
    content = d.get("content")
    if content is None:
        return True
    if isinstance(content, str):
        return content.strip() == ""
    if isinstance(content, (list, tuple)):
        return len(content) == 0
    return False


def scan(path: Path) -> tuple[dict, dict, set, int, list, list]:
    """
    Single pass over events.jsonl.

    Returns:
      pending_starts: {toolCallId: (line_no, start_event_dict)}
      assistant_msgs: {toolCallId: originating assistant.message event}
      completed:      {toolCallId, …}
      parse_errors:   count of unparseable lines
      empty_assistants: [(line_no, event_dict), …] — empty assistant.messages
      empty_turns:    [(start_ln, start_ev, end_ln, end_ev), …] — assistant
                      turn_start / turn_end pairs with NO assistant.message
                      between them.  Third corruption class: the wrapper pair
                      without any assistant.message inside replays as an
                      assistant turn with no content → API 400: "Assistant
                      message must have either content, tool_calls, or
                      function_call".  Fix by removing the pair and
                      reparenting downstream events onto the turn_start's
                      own parent.  NOTE: this class can be CREATED by
                      class-2 repair (removing an empty message from between
                      turn_start/turn_end) — so a single scan pass must
                      detect them BOTH; when both are present, the class-3
                      detection here will trigger AFTER the class-2 repair
                      in a second scan pass.  For robustness we detect
                      turns whose only "content" is an empty assistant.message
                      as empty too (this collapses class 2-inside-class-3
                      into a single class-3 repair in one pass).
    """
    pending_starts: dict[str, tuple[int, dict]] = {}
    assistant_msgs: dict[str, dict] = {}
    completed: set[str] = set()
    parse_errors = 0
    empty_assistants: list[tuple[int, dict]] = []
    empty_turns: list[tuple[int, dict, int, dict]] = []
    nonstring_content: list[tuple[int, dict]] = []

    # State for empty-turn detection.  When we see an assistant.turn_start we
    # remember it; we clear the memory the moment a NON-EMPTY
    # assistant.message (or any tool.execution_start) shows up.  When the
    # matching assistant.turn_end arrives, if we still remember an unmatched
    # turn_start with no meaningful content we record the pair as empty.
    open_turn: tuple[int, dict] | None = None
    saw_content_in_open_turn = False

    with path.open() as f:
        for ln, line in enumerate(f, 1):
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                parse_errors += 1
                continue
            t = obj.get("type")
            d = obj.get("data", {}) or {}
            if t == "assistant.turn_start":
                open_turn = (ln, obj)
                saw_content_in_open_turn = False
            elif t == "assistant.turn_end":
                if open_turn is not None and not saw_content_in_open_turn:
                    empty_turns.append((open_turn[0], open_turn[1], ln, obj))
                open_turn = None
                saw_content_in_open_turn = False
            elif t == "assistant.message":
                # An empty assistant.message is NOT content — the class-2
                # scanner will remove it, and if it was the only thing in the
                # turn, that leaves an empty turn (class 3).  Detect both in
                # one pass by treating empty messages as non-content.
                if is_empty_assistant(obj):
                    empty_assistants.append((ln, obj))
                    # do NOT set saw_content — this turn is still empty
                else:
                    if open_turn is not None:
                        saw_content_in_open_turn = True
                for tr in d.get("toolRequests", []) or []:
                    tcid = tr.get("toolCallId")
                    if tcid:
                        assistant_msgs[tcid] = obj
            elif t == "tool.execution_start":
                if open_turn is not None:
                    saw_content_in_open_turn = True
                tcid = d.get("toolCallId")
                if tcid:
                    pending_starts[tcid] = (ln, obj)
            elif t == "tool.execution_complete":
                tcid = d.get("toolCallId")
                if tcid:
                    completed.add(tcid)
                # CLASS 4: a tool result whose content is not a string.
                # A FAILED call is sometimes recorded with `result: {}`, so
                # result.content is absent and marshals to null.  The API
                # rejects the whole conversation with
                #   messages.N.tool.content.str: Input should be a valid string
                # This is invisible to the other three scanners: the call has
                # a start AND a complete (no orphan), and no assistant message
                # is empty.  Structurally fine, semantically unserialisable.
                r = d.get("result")
                c = r.get("content") if isinstance(r, dict) else None
                if not isinstance(c, str):
                    nonstring_content.append((ln, obj))
    return (pending_starts, assistant_msgs, completed, parse_errors,
            empty_assistants, empty_turns, nonstring_content)


def synthesize_completion(start_ev: dict, assistant_msg: dict) -> dict:
    """Build the synthetic tool.execution_complete event for one orphan."""
    sdata = start_ev.get("data", {}) or {}
    amdata = (assistant_msg or {}).get("data", {}) or {}

    tcid = sdata.get("toolCallId")
    turn_id = sdata.get("turnId", "")
    tool_name = sdata.get("toolName", "unknown")
    interaction_id = amdata.get("interactionId", "")
    model = amdata.get("model", "claude-opus-4-7")

    start_ts = parse_ts(start_ev["timestamp"])
    synth_ts = fmt_ts(start_ts + timedelta(milliseconds=1))

    return {
        "type": "tool.execution_complete",
        "data": {
            "toolCallId": tcid,
            "model": model,
            "interactionId": interaction_id,
            "turnId": turn_id,
            "success": False,
            "result": {
                "content": RECOVERY_TEXT,
                "detailedContent": RECOVERY_TEXT,
            },
            "toolTelemetry": {
                "properties": {
                    "syntheticRecovery": "true",
                    "originalToolName": tool_name,
                },
                "metrics": {},
            },
        },
        "id": str(uuid.uuid4()),
        "timestamp": synth_ts,
        "parentId": start_ev.get("id"),
    }


def rewrite(
    src: Path,
    dst: Path,
    orphans: dict,
    assistant_msgs: dict,
    empty_reparent: dict | None = None,
    nonstring_ids: set | None = None,
) -> tuple[int, int, int, int, int]:
    """
    Copy src -> dst applying two repairs:

      * INJECT a synthetic tool.execution_complete immediately after each
        tool.execution_start whose toolCallId is an orphan.
      * REMOVE each empty assistant.message whose event id is a key of
        `empty_reparent`, and re-parent any later event whose parentId points at
        a removed id onto the removed event's own parentId (the mapped value),
        so the parentId chain never dangles.

    `empty_reparent` maps {removed_event_id: grandparent_id}. It may chain
    (two adjacent empty messages) — we resolve transitively.

    Returns:
      (lines_written_from_source, synthetic_events_injected,
       empty_messages_removed, children_reparented)
    """
    empty_reparent = empty_reparent or {}
    nonstring_ids = nonstring_ids or set()

    # Resolve transitive re-parenting: if a removed id's grandparent is itself a
    # removed id, walk up until we hit a surviving ancestor (or None).
    def resolve_parent(pid: str | None) -> str | None:
        seen = set()
        while pid in empty_reparent and pid not in seen:
            seen.add(pid)
            pid = empty_reparent[pid]
        return pid

    n_lines = n_injected = n_removed = n_reparented = n_content = 0
    with src.open() as fin, dst.open("w") as fout:
        for ln, line in enumerate(fin, 1):
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                # keep unparseable lines byte-identical (shouldn't happen —
                # main() refuses to run when parse_errors > 0)
                fout.write(line)
                n_lines += 1
                continue

            # --- removal: drop empty assistant.messages AND the turn_start /
            #     turn_end wrappers of empty assistant turns ---
            _REMOVABLE_TYPES = {
                "assistant.message",
                "assistant.turn_start",
                "assistant.turn_end",
            }
            if obj.get("id") in empty_reparent and obj.get("type") in _REMOVABLE_TYPES:
                n_removed += 1
                d = obj.get("data") or {}
                print(
                    f"[remove] line {ln} {obj.get('type')} "
                    f"turn={d.get('turnId')} id={obj.get('id')}",
                    file=sys.stderr,
                )
                continue

            # --- re-parent: fix children of removed events ---
            if obj.get("parentId") in empty_reparent:
                new_parent = resolve_parent(obj.get("parentId"))
                print(
                    f"[reparent] line {ln} {obj.get('type')} "
                    f"parentId {obj.get('parentId')} -> {new_parent}",
                    file=sys.stderr,
                )
                obj["parentId"] = new_parent
                fout.write(json.dumps(obj, ensure_ascii=False) + "\n")
                n_lines += 1
                n_reparented += 1
                continue

            # --- CLASS 4: give a non-string tool result a string content ---
            # MINIMAL: nothing inserted, nothing removed, no parentId moves.
            # Only the one field the API rejects is filled, on exactly the
            # events carrying the defect.  A FAILED call recorded with
            # `result: {}` serialises content as null and the API answers
            # "tool.content.str: Input should be a valid string".
            if obj.get("id") in nonstring_ids:
                d = obj.get("data") or {}
                r = d.get("result")
                if not isinstance(r, dict):
                    r = {}
                    d["result"] = r
                r["content"] = CONTENT_RECOVERY_NOTE
                if not isinstance(r.get("detailedContent"), str):
                    r["detailedContent"] = CONTENT_RECOVERY_NOTE
                tel = d.setdefault("toolTelemetry", {}).setdefault("properties", {})
                tel["syntheticContentRecovery"] = "true"
                print(
                    f"[content] line {ln} tool.execution_complete "
                    f"tcid={str(d.get('toolCallId'))[:22]} result.content "
                    f"was {type(None).__name__ if r is None else 'non-string'} "
                    f"-> placeholder",
                    file=sys.stderr,
                )
                fout.write(json.dumps(obj, ensure_ascii=False) + "\n")
                n_lines += 1
                n_content += 1
                continue

            # --- passthrough: write the ORIGINAL bytes verbatim so untouched
            #     lines stay byte-identical (only mutated lines are re-encoded) ---
            fout.write(line if line.endswith("\n") else line + "\n")
            n_lines += 1

            # --- injection: close orphan tool calls ---
            if obj.get("type") != "tool.execution_start":
                continue
            tcid = (obj.get("data") or {}).get("toolCallId")
            if tcid not in orphans:
                continue
            am = assistant_msgs.get(tcid, {})
            synth = synthesize_completion(obj, am)
            fout.write(json.dumps(synth, ensure_ascii=False) + "\n")
            n_injected += 1
            print(
                f"[inject] after line {ln} tcid={tcid} "
                f"turn={(obj.get('data') or {}).get('turnId')} "
                f"tool={(obj.get('data') or {}).get('toolName')}",
                file=sys.stderr,
            )
    return n_lines, n_injected, n_removed, n_reparented, n_content


def verify(path: Path) -> tuple[int, int, list[str], int, list[int], list[str], list[int]]:
    """
    Re-scan a file to confirm all FOUR corruption classes are gone.

    Returns (total_lines, parse_errors, orphan_tcids, num_starts,
             empty_assistant_lines, dangling_parent_lines,
             empty_turn_lines, nonstring_content_lines).
    """
    starts: dict[str, int] = {}
    completes: set[str] = set()
    empty_lines: list[int] = []
    ids: set[str] = set()
    parents: list[tuple[int, str]] = []
    parse_errors = total = 0
    nonstring_lines: list[int] = []

    open_turn_line: int | None = None
    saw_content_in_open_turn = False
    empty_turn_lines: list[int] = []

    with path.open() as f:
        for ln, line in enumerate(f, 1):
            total += 1
            try:
                obj = json.loads(line)
            except json.JSONDecodeError as e:
                parse_errors += 1
                print(f"[verify] parse error line {ln}: {e}", file=sys.stderr)
                continue
            t = obj.get("type")
            d = obj.get("data", {}) or {}
            if obj.get("id"):
                ids.add(obj.get("id"))
            if obj.get("parentId"):
                parents.append((ln, obj.get("parentId")))
            if is_empty_assistant(obj):
                empty_lines.append(ln)
            if t == "assistant.turn_start":
                open_turn_line = ln
                saw_content_in_open_turn = False
            elif t == "assistant.turn_end":
                if open_turn_line is not None and not saw_content_in_open_turn:
                    empty_turn_lines.append(open_turn_line)
                open_turn_line = None
                saw_content_in_open_turn = False
            elif t == "assistant.message":
                if open_turn_line is not None and not is_empty_assistant(obj):
                    saw_content_in_open_turn = True
            elif t == "tool.execution_start":
                if open_turn_line is not None:
                    saw_content_in_open_turn = True
            if t == "tool.execution_start":
                tcid = d.get("toolCallId")
                if tcid:
                    starts[tcid] = ln
            elif t == "tool.execution_complete":
                tcid = d.get("toolCallId")
                if tcid:
                    completes.add(tcid)
                r = d.get("result")
                c = r.get("content") if isinstance(r, dict) else None
                if not isinstance(c, str):
                    nonstring_lines.append(ln)
    orphans = [tcid for tcid in starts if tcid not in completes]
    dangling = [f"line {ln} -> {pid}" for ln, pid in parents if pid not in ids]
    return (total, parse_errors, orphans, len(starts), empty_lines, dangling,
            empty_turn_lines, nonstring_lines)


def main(argv: list[str]) -> int:
    args = argv[1:]
    fix_empty = True
    if "--no-empty-assistant" in args:
        fix_empty = False
        args = [a for a in args if a != "--no-empty-assistant"]
    if len(args) != 1 or args[0] in {"-h", "--help"}:
        print(__doc__, file=sys.stderr)
        return 2

    try:
        src = resolve_events_path(args[0])
    except FileNotFoundError as e:
        print(f"[error] {e}", file=sys.stderr)
        return 2

    print(f"[scan ] events file: {src}", file=sys.stderr)

    (pending_starts, assistant_msgs, completed, parse_errors,
     empty_assistants, empty_turns, nonstring_content) = scan(src)
    print(
        f"[scan ] starts={len(pending_starts)} "
        f"completes={len(completed)} parse_errors={parse_errors} "
        f"empty_assistants={len(empty_assistants)} "
        f"empty_turns={len(empty_turns)} "
        f"nonstring_content={len(nonstring_content)}",
        file=sys.stderr,
    )
    if nonstring_content:
        print(
            f"[scan ] {len(nonstring_content)} tool result(s) with non-string "
            f"content (class 4):", file=sys.stderr)
        for ln, ev in nonstring_content[:10]:
            d = ev.get("data") or {}
            print(f"  - line {ln} tcid={str(d.get('toolCallId'))[:24]} "
                  f"success={d.get('success')}", file=sys.stderr)
    nonstring_ids = {ev.get("id") for _, ev in nonstring_content if ev.get("id")}
    if parse_errors:
        print(
            "[error] source events.jsonl has parse errors — refusing to repair "
            "(fix the truncated lines first)",
            file=sys.stderr,
        )
        return 3

    orphans = {tcid: info for tcid, info in pending_starts.items() if tcid not in completed}

    if not fix_empty and empty_assistants:
        print(
            f"[scan ] {len(empty_assistants)} empty assistant message(s) present "
            "but --no-empty-assistant was given — leaving them in place",
            file=sys.stderr,
        )
        empty_assistants = []
    if not fix_empty and empty_turns:
        print(
            f"[scan ] {len(empty_turns)} empty assistant turn(s) present "
            "but --no-empty-assistant was given — leaving them in place",
            file=sys.stderr,
        )
        empty_turns = []

    if not orphans and not empty_assistants and not empty_turns and not nonstring_content:
        print(
            "[scan ] no orphan tool calls, no empty assistant messages, "
            "no empty assistant turns, and no non-string tool contents "
            "— nothing to repair",
            file=sys.stderr,
        )
        return 0

    if orphans:
        print(f"[scan ] {len(orphans)} orphan(s):", file=sys.stderr)
        for tcid, (ln, ev) in orphans.items():
            d = ev.get("data", {}) or {}
            print(
                f"  - line {ln} turn={d.get('turnId')} "
                f"tool={d.get('toolName')} tcid={tcid}",
                file=sys.stderr,
            )

    # Build the removal/re-parent map for empty assistant messages AND for
    # the turn_start / turn_end wrappers of empty assistant turns.
    #   {removed_event_id: its_own_parentId}
    # For an empty turn we map BOTH the turn_start.id and the turn_end.id
    # onto the turn_start's parentId, so any downstream event whose parentId
    # points at either wrapper gets reparented over the whole empty block.
    empty_reparent: dict[str, str | None] = {}
    if empty_assistants:
        print(f"[scan ] {len(empty_assistants)} empty assistant message(s):", file=sys.stderr)
        for ln, ev in empty_assistants:
            eid = ev.get("id")
            if not eid:
                # Can't safely remove an event with no id — bail rather than guess.
                print(
                    f"[error] empty assistant.message at line {ln} has no `id` — "
                    "refusing to remove (would break parent chain)",
                    file=sys.stderr,
                )
                return 5
            empty_reparent[eid] = ev.get("parentId")
            d = ev.get("data", {}) or {}
            print(
                f"  - line {ln} turn={d.get('turnId')} id={eid} "
                f"parentId={ev.get('parentId')}",
                file=sys.stderr,
            )
    if empty_turns:
        print(f"[scan ] {len(empty_turns)} empty assistant turn(s):", file=sys.stderr)
        for start_ln, start_ev, end_ln, end_ev in empty_turns:
            sid = start_ev.get("id")
            eid = end_ev.get("id")
            if not sid or not eid:
                print(
                    f"[error] empty assistant turn at lines {start_ln}/{end_ln} "
                    f"missing `id` (start={sid!r} end={eid!r}) — refusing to remove",
                    file=sys.stderr,
                )
                return 5
            outer_parent = start_ev.get("parentId")
            empty_reparent[sid] = outer_parent
            empty_reparent[eid] = outer_parent
            sd = start_ev.get("data", {}) or {}
            print(
                f"  - lines {start_ln}-{end_ln} turn={sd.get('turnId')} "
                f"start.id={sid} end.id={eid} outer_parent={outer_parent}",
                file=sys.stderr,
            )

    repaired = src.with_suffix(src.suffix + ".repaired")
    backup = src.with_suffix(src.suffix + ".bak")

    # Always write to .repaired first; never touch the original until verify passes.
    n_lines, n_injected, n_removed, n_reparented, n_content = rewrite(
        src, repaired, orphans, assistant_msgs, empty_reparent, nonstring_ids
    )
    print(
        f"[write] wrote {n_lines} source lines "
        f"(+{n_injected} synthetic completions, "
        f"-{n_removed} empty-turn events removed [messages + turn wrappers], "
        f"{n_reparented} reparented, {n_content} non-string contents filled) "
        f"-> {repaired}",
        file=sys.stderr,
    )

    (total, vparse, vorphans, vstarts, vempty, vdangling, vempty_turns,
     vnonstring) = verify(repaired)

    # A dangling parentId is only OUR bug if WE created it.  Long-lived
    # sessions legitimately carry pre-existing dangles: compaction prunes
    # parent events but keeps their children, so the child's parentId points
    # at an id that no longer exists in the file.  Measured on session
    # a948a8cc (128,555 lines, 942 compactions): 7 dangles in the UNTOUCHED
    # original, every one sitting immediately after a compaction boundary.
    # Testing the ABSOLUTE count made those 7 veto a repair that was
    # otherwise perfect (200 API-invalid messages -> 0, 93 empty turns -> 0,
    # 1 orphan -> 0), so the tool refused to fix a session it had correctly
    # diagnosed -- a false negative that grows with session age.
    # Compare against the SOURCE baseline instead: fail on dangles the
    # rewrite INTRODUCED, ignore the ones it inherited.  Line numbers shift
    # when events are removed, so the comparison is on parentId VALUES.
    _, _, _, _, _, sdangling, _, _ = verify(src)
    _pid = lambda s: s.rsplit(" -> ", 1)[-1]
    baseline_pids = {_pid(s) for s in sdangling}
    new_dangling = [s for s in vdangling if _pid(s) not in baseline_pids]
    if sdangling and not new_dangling:
        print(
            f"[verify] {len(vdangling)} pre-existing dangling parentId(s) "
            f"carried over from the source (compaction artifacts, not "
            f"introduced by this repair) — not a failure",
            file=sys.stderr,
        )

    if vparse or vorphans or vempty or new_dangling or vempty_turns or vnonstring:
        vdangling = new_dangling
        print(
            f"[error] verify failed on {repaired}: parse_errors={vparse} "
            f"orphans={len(vorphans)} empty_assistants={len(vempty)} "
            f"empty_turns={len(vempty_turns)} "
            f"nonstring_content={len(vnonstring)} "
            f"dangling_parents={len(vdangling)} — leaving original untouched",
            file=sys.stderr,
        )
        for dg in vdangling[:5]:
            print(f"         dangling parentId: {dg}", file=sys.stderr)
        for et in vempty_turns[:5]:
            print(f"         empty turn at line: {et}", file=sys.stderr)
        return 4
    print(
        f"[verify] OK — lines={total} starts={vstarts} orphans=0 "
        f"nonstring_content=0 "
        f"empty_assistants=0 empty_turns=0 parse_errors=0 "
        f"dangling_parents={len(vdangling)} (new=0, "
        f"pre-existing={len(baseline_pids)})",
        file=sys.stderr,
    )

    # Back up the original, swap in the repaired file, restore strict perms.
    shutil.copy2(src, backup)
    repaired.replace(src)
    os.chmod(src, 0o600)
    print(f"[done ] backup at {backup}", file=sys.stderr)
    print(f"[done ] repaired events.jsonl is in place (mode 600)", file=sys.stderr)
    print(
        "[done ] reopen the session; on rollback: "
        f"`mv {backup} {src} && chmod 600 {src}`",
        file=sys.stderr,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

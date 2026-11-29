---
name: session_rescue
description: Repair a corrupt LOCAL Copilot CLI session — the on-disk `~/.copilot/session-state/<uuid>/events.jsonl` log. This is on-disk session-file repair, NOT server-side Kusto/telemetry investigation (that is `session-logs-investigation`). Fixes orphan `tool_use` blocks (assistant tool calls with no matching `tool_result`, from a crash or shutdown before `tool.execution_complete` flushed) that make the API reject replay with `HTTP 400 ... tool_call_ids did not have response messages`. Use when the user says "fix session", "session is corrupt", "rescue session", "/session_rescue", "session keeps crashing on resume", "orphan tool_call_id", pastes a CAPIError mentioning `tool_call_ids did not have response messages` or `Assistant message must have either content, tool_calls, or function_call`, or hands you a session name, UUID, or events.jsonl path. The bundled `repair.py` resolves names via `session-store.db`, synthesizes minimal `tool.execution_complete` events per orphan, and backs up to `events.jsonl.bak`.
---

# Session Rescue Skill

When a Copilot CLI session refuses to resume because the on-disk event log
(`~/.copilot/session-state/<uuid>/events.jsonl`) is malformed, the Anthropic API
rejects every subsequent replay with HTTP 400 and the session enters a
`session.error` → `session.shutdown` loop. `repair.py` fixes **four distinct
corruption classes** in a single pass:

1. **Orphan `tool_use`** — an `assistant.message` requested a tool call but no
   matching `tool.execution_complete` was ever recorded (CLI crashed mid-tool).
   API error: `tool_call_ids did not have response messages`. **Fix:** inject a
   synthetic `tool.execution_complete` after the orphan `tool.execution_start`.

2. **Empty `assistant.message`** — an `assistant.message` with neither `content`
   nor `toolRequests`. This is commonly written right after the user **skips an
   `ask_user` prompt** (the tool_result is "User skipped question" and the model
   emits an empty turn). API error:
   `messages.N.assistant: Assistant message must have either content, tool_calls, or function_call`.
   **Fix:** *remove* the empty event and *re-parent* any child event
   (`parentId == removed id`) onto the removed event's own `parentId`, so the
   event tree never dangles. Disable with `--no-empty-assistant`.

3. **Empty assistant turn** — an `assistant.turn_start` immediately followed by
   an `assistant.turn_end` (or with only Class-2 empty `assistant.message`s
   between them). Typically produced when the CLI crashes right after opening a
   turn, or as a *side-effect* of the Class-2 fix itself (removing the empty
   message leaves bare turn wrappers around nothing). API error is the same
   Class-2 string on replay, or the session simply hangs on resume.
   **Fix:** *remove* BOTH the `turn_start` and `turn_end` events (plus any empty
   messages between them) and re-parent downstream events onto the
   `turn_start`'s own `parentId`. The scanner treats empty
   `assistant.message`s as **non-content**, so a Class-2-inside-Class-3
   nesting is detected and repaired in a **single pass** — no need to run
   `repair.py` twice. Also gated by `--no-empty-assistant`.

4. **Non-string tool `content`** — a tool call that FAILED is sometimes recorded
   with an empty `result` object, so `result.content` is absent and serialises
   as `null`. API error:
   `messages.N.tool.content.str: Input should be a valid string`.
   **Fix:** fill `result.content` (and `detailedContent`) with a `<recovery>`
   placeholder on exactly those events. Nothing is inserted, nothing removed,
   no `parentId` moves — the one field the API rejects is the only field
   written, so every other byte of the line survives.

   **This class is INVISIBLE to the other three scanners, and that is the
   trap.** The call has both a `start` and a `complete` (so `orphans == 0`) and
   every assistant message has content (so `empty_assistants == 0`). The event
   is *structurally* fine and *semantically* unserialisable. A run that reports
   `orphans=0 empty_assistants=0`, fixes only an empty turn, and declares
   success has **not** fixed a session whose error says `content.str`.
   Measured on session `309b3d2f`: 11,156 lines, 2,188/2,188 starts/completes,
   0 empty assistants — and 3 tool results with `result: {}`.

> **Same symptom, different cause.** All four classes look identical to the
> user (session won't resume, HTTP 400 or hang). **The error STRING is the
> only thing that tells them apart — read it first, every time:**
>
> | API error string | class |
> |---|---|
> | `tool_call_ids did not have response messages` | 1 — orphan `tool_use` |
> | `Assistant message must have either content, tool_calls, or function_call` | 2 or 3 |
> | `tool.content.str: Input should be a valid string` | **4 — non-string content** |
>
> The last `session.error` event in `events.jsonl` carries it in
> `data.message`, so you do not need the L-server log:
>
> ```bash
> tail -n1 "$SESSION_DIR/events.jsonl" \
>   | python3 -c "import sys,json;print(json.load(sys.stdin)['data']['message'][:400])"
> ```
>
> An orphan-only repair that reports success while the session STILL 400s means
> you fixed a different class than the one that is blocking. `repair.py`
> handles all four in one run.

This is the *complement* of `org_plan` (authoring) and `exec_plan` (execution):
those two skills assume the session is healthy. When the session itself is the
problem, run `session_rescue` first.

---

## What the user typically asks

Real-world invocation patterns:

- `I have session <uuid> corrupt because wrong tool format, fix it`
- `dc.research session keeps shutting down on resume` ← **by name**
- `/session_rescue dc.research` ← **by name**
- `/session_rescue a948a8cc-ff19-43a2-ae6f-46a9bdf446c4` ← by UUID
- `tail '/root/.copilot/session-state/<uuid>/events.jsonl', it's broken`
- pastes the error message: `tool_call_ids did not have response messages: toolu_…`
- `session won't open, rescue it`

**Don't ask the user for a UUID — `repair.py` handles four input forms in
priority order:**

1. **Existing path** — file (`…/events.jsonl`) or session directory.
2. **UUID** — resolves to `~/.copilot/session-state/<uuid>/events.jsonl`.
3. **Session name** — looked up in `~/.copilot/session-store.db`
   (`SELECT id FROM sessions WHERE summary = ? ORDER BY updated_at DESC`).
   Opens the DB read-only + immutable so it won't fight a running CLI writer.
4. **Session name fallback** — scans every `workspace.yaml` under
   `~/.copilot/session-state/*/` for `name: <arg>`. Used automatically when
   the SQLite store is locked, missing, or out of sync.

On ambiguous name match (the user has multiple sessions with the same name
over time), the resolver picks the **most recently updated** one and prints a
warning listing the others, so you can re-run with the explicit UUID if it
chose wrong.

---

## Failure pattern recap (so you recognise it)

The smoking gun in `events.jsonl` is **three events in this order, with no
`tool.execution_complete` between them**:

1. `assistant.message` with `data.toolRequests[].toolCallId = toolu_X…`
2. `tool.execution_start` with `data.toolCallId = toolu_X…`
3. … *no* matching `tool.execution_complete` for `toolu_X…` ever appears …
4. Eventually: `session.error` with `data.message` containing
   `"tool_call_ids did not have response messages: toolu_X…"`
5. `session.shutdown`

Common root causes:

- CLI process was OOM-killed or `kill -9`'d during a long `bash` tool call.
- The container was stopped while an `ask_user` was awaiting input.
- A subagent / Task tool was running and its parent crashed before the result
  was joined back.
- A network/IO failure during write of the `tool.execution_complete` line.

In every case the *fix shape* is identical: synthesize a recovery
`tool.execution_complete` so the orphan is closed.

---

## Live ERR session: rescue it in its pane (plan 52, `bin/session-rescue.py`)

Use this when a CLI is **still running** in tmux but stuck in ERR (`cli -r`
shows `ERR`). The session is lost only if someone kills the pane. Everything
runs ON the box that owns the pane, over ssh with the script on stdin, so
the remote checkout does not need to be current:

```bash
R='env RESCUE_REPAIR=/workspace/cluster/.github/skills/session_rescue/repair.py python3 -'
ssh c01wsl "$R classify NAME"          < bin/session-rescue.py   # CLASS sid pid pane msg
ssh c01wsl "$R rescue NAME [--dry-run]" < bin/session-rescue.py  # RESCUED rung=N | FAILED ...
for b in c00wsl cj00wsl c01wsl; do ssh $b "$R sweep --dry-run" < bin/session-rescue.py; done
```

From c00 (or any box with `cli`), the same thing in one verb (52 E.4):
`cli NAME --rescue [--dry-run]`. It ships both scripts over ssh stdin.
Every `cli -r` that sees an ERR row posts ONE room `issue --to human` per
ERR episode, naming that command (52 E.3; `CLI_ERR_ROOM=0` turns it off).

**"The shared writer lock or its directory changed"** (52-F5, helix
after a reboot) blocks MCP start and every send. `~/.copilot/.mcp-writer.binding`
pins the lock by (device, inode), and a reboot can renumber the WSL disk.
Rung 2 moves `.mcp-writer.lock` and `.binding` together to `*.stale.<ts>`
when no other copilot is alive on the box. Moving the lock alone is not enough.

The class comes from the last `session.error`:
- FORMAT = 400, including a 502 that wraps an inner HTTP 400 or "must have either content".
- TRANSIENT = 429/5xx/"retried"/"No response was returned".
- HOST = "did not acknowledge", "session.send failed", and anything else.

The rescue ladder. Success means `tool.execution_start` or an assistant
message with content; `turn_start` alone does not count.
1. (not FORMAT) Type `continue` into the pane.
2. Stop the CLI. If copilot is the pane's root process, use `respawn-pane -k`;
   otherwise kill the numeric pids. Run `repair.py`, then resume the SAME sid
   with the CLI's own argv and provider env, plus `-i continue`.
3. If it errors again: **rewind** `events.jsonl` to the last turn with a real
   answer (the backup is `events.jsonl.rewind.<ts>`), repair, and resume.
   This fixes the "empty reply" loop (52-F3, measured on c01): the model
   answers ONE prompt with nothing, the CLI saves that empty reply, and every
   later send fails with a 400. Tell the human that the dropped prompts must
   be re-asked, reworded.

The room dispatcher does this automatically for a claimed task. The
watcher reports `ERR` and `hold()` runs `rescue`. RESCUED keeps holding the
task. FAILED counts as a strike, and 2 strikes posts a hitl.

## The repair pipeline (always run in this order)

### 1. Locate and inspect

Resolve the session directory and confirm the failure mode before touching anything.

```bash
SESSION_DIR=~/.copilot/session-state/<uuid>
ls -lah "$SESSION_DIR/"
wc -l "$SESSION_DIR/events.jsonl"
tail -n 5 "$SESSION_DIR/events.jsonl" | python3 -c "
import sys, json
for i, line in enumerate(sys.stdin):
    try:
        obj = json.loads(line)
        print(i, obj.get('type'), obj.get('data',{}).get('turnId',''), obj.get('timestamp'))
    except Exception as e:
        print(i, 'PARSE_ERR', e)
"
```

Read the last `session.error` event in full — its `data.message` field names
the offending `toolu_…` id(s).

> **Don't `cat` the whole file.** It can be tens of MB and is mostly noise.
> Always `tail` or `sed -n`.

### 2. Back up first

```bash
cp "$SESSION_DIR/events.jsonl" "$SESSION_DIR/events.jsonl.bak"
```

The backup is non-negotiable. If anything in the repair goes sideways
(`mv events.jsonl.bak events.jsonl` is the rollback) you must be able to
recover the original byte-for-byte. Preserve permissions later with `chmod 600`.

### 3. Scan for *all* orphans (not just the one in the error)

The session.error message only names the orphan that's blocking *right now*.
There may be older orphans (e.g. an `ask_user` from a previous session that was
hidden by compaction but will resurface during a future replay). The repair
script must find every `tool.execution_start` without a matching
`tool.execution_complete`.

Use the bundled `repair.py` — see [repair.py](./repair.py "repair script") —
which does a single full pass and prints a summary like:

```
[scan] starts=6698 completes=6696 orphans=2
  - line 20336 turn=62 tool=ask_user tcid=toolu_0178…
  - line 38489 turn=69 tool=bash     tcid=toolu_01WK…
```

If `orphans=0` the session is not actually corrupt in the way this skill
fixes — investigate further (could be a compaction artifact, schema-version
mismatch, or `session.db` rather than `events.jsonl`).

### 4. Synthesize completions

For every orphan, the script emits one synthetic `tool.execution_complete`
event placed **immediately after** the corresponding `tool.execution_start`.
The synthetic event must match the canonical shape:

```json
{
  "type": "tool.execution_complete",
  "data": {
    "toolCallId": "<orphan tcid>",
    "model": "<model from originating assistant.message>",
    "interactionId": "<interactionId from originating assistant.message>",
    "turnId": "<turnId from the start event>",
    "success": false,
    "result": {
      "content": "<recovery>…</recovery>",
      "detailedContent": "<recovery>…</recovery>"
    },
    "toolTelemetry": {
      "properties": {
        "syntheticRecovery": "true",
        "originalToolName": "<bash | ask_user | …>"
      },
      "metrics": {}
    }
  },
  "id": "<new uuid>",
  "timestamp": "<start.timestamp + 1ms>",
  "parentId": "<start.id>"
}
```

Wiring rules — **all of these matter**:

| Field | Where it comes from | Why |
|---|---|---|
| `data.toolCallId` | the orphan start event | the API matches `tool_use` ↔ `tool_result` on this id |
| `data.interactionId` | the originating `assistant.message` (NOT the start) | turn replay groups by interaction |
| `data.turnId` | the start event's turnId | must match the orphan's turn |
| `data.model` | the originating `assistant.message` | downstream telemetry & replay |
| `data.success` | `false` | the call genuinely didn't complete |
| `data.result.content` | `<recovery>…</recovery>` note | what the model will read on replay |
| `id` | freshly minted UUID v4 | must not collide with any existing event id |
| `timestamp` | start.timestamp + 1ms | preserves causal ordering |
| `parentId` | the start event's `id` | preserves the event tree |

The `<recovery>` block should be short, factual, and self-describing — the
model needs to understand that the original execution was lost. The bundled
script uses this default:

```
<recovery>
This tool call was never completed because the Copilot CLI session
crashed or shut down before tool.execution_complete could be written.
A synthetic completion event was injected during session repair so the
Anthropic API stops rejecting the conversation for an orphan tool_use
with no matching tool_result.
</recovery>
```

The script writes the repaired stream to `events.jsonl.repaired` first
(never in-place) so a parse failure mid-write doesn't damage the original.

### 5. Verify the repaired file

Before installing, re-scan the `.repaired` file:

```bash
python3 - <<'PY'
import json
path = "<SESSION_DIR>/events.jsonl.repaired"
starts, completes = {}, set()
bad = total = 0
with open(path) as f:
    for ln, line in enumerate(f, 1):
        total += 1
        try: obj = json.loads(line)
        except Exception as e: bad += 1; print(f'parse err line {ln}: {e}'); continue
        t = obj.get('type'); d = obj.get('data', {})
        if t == 'tool.execution_start':    starts[d.get('toolCallId')] = ln
        elif t == 'tool.execution_complete': completes.add(d.get('toolCallId'))
orphans = [(t,l) for t,l in starts.items() if t not in completes]
print(f'lines={total} parse_errors={bad} starts={len(starts)} completes={len(completes)} orphans={len(orphans)}')
for o in orphans: print('  orphan:', o)
PY
```

Success criteria:

- `parse_errors == 0`
- `orphans == 0`
- new line count = original line count + (number of orphans repaired)
- `tail -n 3` of the repaired file shows the same trailing events as the
  original (you injected earlier in the stream, not at the end)

### 6. Install + restore perms

```bash
mv "$SESSION_DIR/events.jsonl.repaired" "$SESSION_DIR/events.jsonl"
chmod 600 "$SESSION_DIR/events.jsonl"   # match the rest of session-state
ls -lah "$SESSION_DIR/events.jsonl"*
```

Tell the user to reopen the session.

---

## Bundled tools

This skill ships three Python tools and a sandbox harness:

| file | purpose |
|---|---|
| [`repair.py`](./repair.py) | fix orphan tool_use blocks in `events.jsonl` (the original repair) |
| [`pack.py`](./pack.py) | bundle a whole session (state + sqlite rows + skills + plan docs) into a portable `.session.tar.gz` |
| [`unpack.py`](./unpack.py) | install that tarball into a fresh `~/.copilot/` on any container; rides inside the tarball itself |
| [`sim_bootstrap.sh`](./sim_bootstrap.sh) | materialise a sandbox `~/.copilot/` under `/tmp/session-tool-sim/` for safe iteration |

User-facing copy-paste recipes are in [`README.md`](./README.md "quick reference").
This SKILL.md focuses on what the skill router needs to know to route correctly.

### Pack / ship / unpack — trigger phrases

Route to this skill (with `pack.py` + `unpack.py`) when the user says any of:

- `pack my session`, `pack session <name>`, `/session_rescue --pack`
- `bundle this session`, `export session <name>`
- `ship session to <host>`, `move session to new container`
- `transfer session`, `tar up session`, `archive session for transport`
- `install bundle on this container`, `restore session from tar.gz`
- `unpack <name>.session.tar.gz`, `/session_rescue --unpack`

One-liners:

```bash
# Pack
python3 .github/skills/session_rescue/pack.py <name|uuid|path>

# Ship
scp <name>.session.tar.gz user@dest:/tmp/

# Unpack (on dest)
mkdir -p /tmp/unpacked && cd /tmp/unpacked
tar xzf /tmp/<name>.session.tar.gz
python3 unpack.py
```

The bundle includes `org_plan`, `exec_plan`, and `session_rescue` skills
plus the curated `.github/REPL/` plan docs (`*.org.txt`, `*.md`, `pdf/`),
so the destination container inherits the project's cognitive context too.

---

## Bundled tool: [repair.py](./repair.py "repair script")

A single-file Python repair tool that does scan + rewrite in one shot.
**Prefer running this over hand-rolling the repair** — it has been fault-
injection tested and handles all four input forms identically:

```bash
python3 /workspace/OfficeAgent/.github/skills/session_rescue/repair.py <arg>
```

Argument forms accepted:

- a **session name** (e.g. `dc.research`) — resolved via session-store.db,
  with workspace.yaml scan fallback when the store is locked or unreadable
- a **session UUID** (e.g. `a948a8cc-ff19-43a2-ae6f-46a9bdf446c4`) — resolves
  to `$HOME/.copilot/session-state/<uuid>/events.jsonl`
- an absolute path to a **session directory**
- an absolute path to an **`events.jsonl` file**

Stale-store note: when the user's CLI is currently holding `session-store.db`
open with a writer lock, the read-only/immutable SQLite probe will fail for
just-recently-updated rows. The yaml fallback kicks in transparently. You'll
see a `[resolve] sqlite lookup failed …; falling back to yaml scan` line —
that's expected, not an error.

Behaviour:

- always writes to `events.jsonl.repaired` first (never in-place)
- prints the scan summary (starts / completes / orphans / empty_assistants)
- if `orphans == 0` **and** `empty_assistants == 0`, exits code 0 without
  touching any file
- otherwise writes `.repaired` (injecting completions for orphans, removing +
  re-parenting empty assistant messages), re-verifies that orphans == 0,
  empty_assistants == 0, and no *newly introduced* parentId dangles, and
  **only then** swaps in the
  repaired file after `cp`'ing the original to `events.jsonl.bak`
- restores `chmod 600` on the new `events.jsonl`
- exits non-zero on any parse/verify failure, leaving the original intact
- `--no-empty-assistant` opts out of the empty-assistant fix (orphan-only mode)

> **Pre-existing dangling parentIds are normal on aged sessions — not a
> failure.** Compaction prunes parent events while keeping their children, so
> the child's `parentId` points at an id no longer present in the file. A
> long-lived session accumulates these legitimately. `verify()` therefore
> compares the repaired file's dangles against a **baseline taken from the
> source** and fails only on ones the rewrite *introduced*. You'll see:
>
> ```
> [verify] 7 pre-existing dangling parentId(s) carried over from the source
>          (compaction artifacts, not introduced by this repair) — not a failure
> [verify] OK — … dangling_parents=7 (new=0, pre-existing=7)
> ```
>
> Earlier versions tested the **absolute** count, so any compacted session
> (session `a948a8cc`: 128k lines, 942 compactions, 7 inherited dangles) could
> never pass verify no matter how correct the repair — the tool refused to
> install a fix it had correctly produced. If you see `dangling_parents=N`
> with `new=0`, the repair is sound.

Read the script before running it on a session you can't afford to re-corrupt.

---

## What this skill deliberately does NOT do

- **Does not edit `session.db`.** The SQLite sidecar is regenerated from
  `events.jsonl` on resume, so it self-heals once the jsonl is valid.
- **For the orphan-tool class, does not modify any existing event line.** The
  fix is purely *insertion* of synthetic `tool.execution_complete` events; the
  original byte stream survives in `.bak`. (The empty-assistant class is the one
  exception — see below.)
- **Does not delete the orphan `assistant.message` / `tool.execution_start`.**
  Deleting them would change message ordering and break the parentId chain.
  Pairing them with a synthetic completion is the minimal lawful fix.
- **For the empty-assistant class, it DOES delete exactly the empty
  `assistant.message` event(s)** and re-parent their children — because an empty
  assistant turn cannot be made lawful by insertion (the API forbids the message
  outright). Every child event whose `parentId` referenced the removed event is
  re-parented onto the removed event's own `parentId` (resolved transitively for
  adjacent empties), so the tree stays connected and untouched lines remain
  byte-identical. Non-empty assistant messages are never removed.
- **Does not paper over `session.db` schema errors, compaction failures, or
  truncated lines mid-record.** Those need different repairs — call them out
  and stop rather than risk further corruption.
- **Does not run against an actively-running session.** If the user's CLI is
  still holding the session open, ask them to close it first. Editing
  `events.jsonl` while a writer has it open is undefined behaviour.

---

## Rollback

If the repaired session still misbehaves:

```bash
cd ~/.copilot/session-state/<uuid>
mv events.jsonl.bak events.jsonl
chmod 600 events.jsonl
```

Then escalate — possible follow-ups:

- inspect `session.db` with `sqlite3` for parallel corruption
- compact past the bad turn (CLI-internal tooling)
- last resort: archive the session and start a fresh one

---

## Worked example (the one this skill was born from)

Session `dc.research` (UUID `a948a8cc-ff19-43a2-ae6f-46a9bdf446c4`) had two orphans:

| Line | Time (UTC) | Turn | Tool | toolCallId |
|---|---|---|---|---|
| 20336 | 2026-05-20 06:22:53 | 62 | `ask_user` | `toolu_0178Jog6bxMDnPZvJBErXHqQ` |
| 38489 | 2026-05-27 09:20:20 | 69 | `bash`     | `toolu_01WK4q4eeeH8CuHmKwYW4Vqc` |

The bash orphan (turn 69 running `plan23-gate.sh`) blocked replay; the
`ask_user` orphan (turn 62) was historically dormant under compaction but the
repair pass closed both for safety. After injection: `starts == completes ==
6698`, `orphans == 0`, file grew by exactly 2 lines, and the session reopened
cleanly on next resume.

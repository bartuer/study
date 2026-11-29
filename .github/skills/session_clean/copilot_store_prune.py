#!/usr/bin/env python3
"""Prune empty GHCP CLI sessions from `~/.copilot/session-state/` + the
`session-store.db` index so the `--resume` list stops drowning in
never-used one-shot spawns.

This is the `~/.copilot/`-store counterpart to conv_classify/conv_prune
(which handle `/agent/conversations/`).  The `--resume` picker is driven
by `session-store.db`, so shrinking it REQUIRES deleting the DB rows —
not just the on-disk dirs.

PRUNE CRITERION (conservative — union keep, so we keep anything with real
signal):  a session is prunable iff it has
    * ZERO turns          (no user<->assistant exchange committed), AND
    * ZERO checkpoints     (no durable CLI checkpoint), AND
    * ZERO session_files   AND ZERO session_refs.
Anything with a single turn, checkpoint, file, or ref is KEPT.

SAFETY
    * Dry-run by DEFAULT.  Pass --apply to actually delete.
    * Hot backup of the DB (sqlite backup API) before any delete.
    * Live-writer aware: uses busy_timeout + a single transaction, and
      NEVER VACUUMs while the CLI may hold the DB (VACUUM needs an
      exclusive lock).  Pass --vacuum ONLY when no copilot process is
      running; the script refuses --vacuum if it detects one.
    * Recent-grace: sessions updated within --grace-min minutes are kept
      regardless (a just-opened session that hasn't turned yet).
    * On-disk dirs are removed only for sessions the DB confirms prunable,
      plus true ORPHAN dirs (present on disk, absent from DB, and empty of
      events.jsonl + checkpoints).

USAGE
    # classify only (read-only, prints the plan):
    python copilot_store_prune.py

    # back up + delete rows and dirs (no vacuum — safe while CLI running):
    python copilot_store_prune.py --apply

    # additionally reclaim DB file space (ONLY when copilot is stopped):
    python copilot_store_prune.py --apply --vacuum
"""

from __future__ import annotations

import argparse
import datetime as _dt
import os
import shutil
import sqlite3
import sys
from pathlib import Path

HOME = Path(os.path.expanduser("~"))
DEFAULT_ROOT = HOME / ".copilot"
BUSY_TIMEOUT_MS = 15000


def _log(msg: str) -> None:
    print(msg, flush=True)


def _copilot_running() -> bool:
    """True if a `copilot` process is live (best-effort, /proc scan)."""
    try:
        for pid in os.listdir("/proc"):
            if not pid.isdigit():
                continue
            try:
                with open(f"/proc/{pid}/cmdline", "rb") as fh:
                    cl = fh.read().replace(b"\x00", b" ").decode(
                        "utf-8", "replace")
            except (OSError, IOError):
                continue
            if "copilot" in cl and "copilot_store_prune" not in cl:
                return True
    except OSError:
        pass
    return False


def _connect(db_path: Path) -> sqlite3.Connection:
    con = sqlite3.connect(str(db_path), timeout=BUSY_TIMEOUT_MS / 1000.0)
    con.execute(f"PRAGMA busy_timeout={BUSY_TIMEOUT_MS};")
    return con


def _prunable_ids(con: sqlite3.Connection, grace_min: int) -> list[str]:
    """Session ids with zero turns/checkpoints/files/refs, older than the
    grace window."""
    cutoff = (_dt.datetime.now(_dt.timezone.utc)
              - _dt.timedelta(minutes=grace_min)).strftime(
                  "%Y-%m-%dT%H:%M:%S.000Z")
    rows = con.execute(
        """
        SELECT s.id FROM sessions s
        WHERE NOT EXISTS (SELECT 1 FROM turns t        WHERE t.session_id=s.id)
          AND NOT EXISTS (SELECT 1 FROM checkpoints c  WHERE c.session_id=s.id)
          AND NOT EXISTS (SELECT 1 FROM session_files f WHERE f.session_id=s.id)
          AND NOT EXISTS (SELECT 1 FROM session_refs r  WHERE r.session_id=s.id)
          AND COALESCE(s.updated_at,'') < ?
        """,
        (cutoff,),
    ).fetchall()
    return [r[0] for r in rows]


def _cwd_prunable_ids(con: sqlite3.Connection, cwd_glob: str,
                      grace_min: int) -> list[str]:
    """Session ids whose cwd matches `cwd_glob` (a SQL LIKE pattern) AND that
    carry NO checkpoint — i.e. harness/one-shot spawns launched in that dir.

    This is a SECOND, opt-in prune dimension for sessions that DO have real
    signal by the union-keep rule (typically a single injected turn) but that
    you never want in the interactive `--resume` picker — e.g. the
    OfficeAgent container spawns a fresh `copilot` per conversation with
    cwd=/agent/conversations/<uuid>, runs one Excel document_context turn,
    and leaves it behind.

    The checkpoint guard is deliberate: a genuine dev session that happened
    to run in that cwd (and therefore wrote a durable CLI checkpoint) is
    KEPT.  Grace window still applies.
    """
    cutoff = (_dt.datetime.now(_dt.timezone.utc)
              - _dt.timedelta(minutes=grace_min)).strftime(
                  "%Y-%m-%dT%H:%M:%S.000Z")
    rows = con.execute(
        """
        SELECT s.id FROM sessions s
        WHERE s.cwd LIKE ?
          AND NOT EXISTS (SELECT 1 FROM checkpoints c WHERE c.session_id=s.id)
          AND COALESCE(s.updated_at,'') < ?
        """,
        (cwd_glob, cutoff),
    ).fetchall()
    return [r[0] for r in rows]


def _orphan_dirs(state_dir: Path, db_ids: set[str]) -> list[Path]:
    """On-disk dirs not in the DB and empty of events.jsonl + checkpoints."""
    out: list[Path] = []
    if not state_dir.is_dir():
        return out
    for d in state_dir.iterdir():
        if not d.is_dir() or d.name in db_ids:
            continue
        ev = d / "events.jsonl"
        cp = d / "checkpoints"
        ev_empty = (not ev.exists()) or ev.stat().st_size == 0
        cp_empty = (not cp.is_dir()) or not any(cp.iterdir())
        if ev_empty and cp_empty:
            out.append(d)
    return out


# Child tables that reference sessions(id) — deleted before the parent row.
_CHILD_TABLES = (
    "turns", "checkpoints", "session_files", "session_refs",
    "assistant_usage_events", "dynamic_context_items",
    "forge_skill_proposals", "forge_trajectory_events",
)


def _table_exists(con: sqlite3.Connection, name: str) -> bool:
    return con.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        (name,),
    ).fetchone() is not None


def _table_has_session_col(con: sqlite3.Connection, name: str) -> bool:
    cols = [r[1] for r in con.execute(f"PRAGMA table_info({name})").fetchall()]
    return "session_id" in cols


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default=str(DEFAULT_ROOT),
                    help="~/.copilot root (default: %(default)s)")
    ap.add_argument("--apply", action="store_true",
                    help="actually delete (default: dry-run)")
    ap.add_argument("--vacuum", action="store_true",
                    help="VACUUM after delete (refuses if copilot running)")
    ap.add_argument("--grace-min", type=int, default=10,
                    help="keep sessions updated within N min (default: 10)")
    ap.add_argument("--drop-cwd", metavar="LIKE", action="append", default=[],
                    help="ALSO prune sessions whose cwd matches this SQL LIKE "
                         "pattern, EXCEPT any with a checkpoint (opt-in, "
                         "repeatable). Ex: --drop-cwd '/agent/conversations%%' "
                         "drops harness one-shot spawns. Checkpointed sessions "
                         "in that cwd are always kept.")
    ap.add_argument("--no-backup", action="store_true",
                    help="skip the DB backup (NOT recommended)")
    args = ap.parse_args(argv)

    root = Path(args.root)
    db_path = root / "session-store.db"
    state_dir = root / "session-state"
    if not db_path.exists():
        _log(f"ERROR: {db_path} not found"); return 2

    con = _connect(db_path)
    total = con.execute("SELECT COUNT(*) FROM sessions").fetchone()[0]
    all_ids = {r[0] for r in con.execute("SELECT id FROM sessions").fetchall()}
    empty_ids = _prunable_ids(con, args.grace_min)

    # Optional second dimension: cwd-matched harness/one-shot spawns
    # (checkpoint-guarded). Union with the empty set, de-duped.
    cwd_ids: list[str] = []
    for glob in args.drop_cwd:
        cwd_ids.extend(_cwd_prunable_ids(con, glob, args.grace_min))
    prunable = list(dict.fromkeys([*empty_ids, *cwd_ids]))  # ordered de-dup
    n_cwd_extra = len(prunable) - len(empty_ids)
    keep = total - len(prunable)
    orphans = _orphan_dirs(state_dir, all_ids)

    _log("=" * 60)
    _log(f"  copilot session-store prune  ({'APPLY' if args.apply else 'DRY-RUN'})")
    _log("=" * 60)
    _log(f"  DB sessions total     : {total}")
    _log(f"  prunable (empty)      : {len(empty_ids)}")
    if args.drop_cwd:
        _log(f"  prunable (--drop-cwd) : {n_cwd_extra}   "
             f"[patterns: {', '.join(args.drop_cwd)}]")
    _log(f"  prunable (total)      : {len(prunable)}")
    _log(f"  keep (real signal)    : {keep}")
    _log(f"  orphan dirs on disk   : {len(orphans)}")
    _log(f"  grace window (min)    : {args.grace_min}")
    _log("=" * 60)

    if not prunable and not orphans:
        _log("Nothing to prune. ✅"); return 0

    if not args.apply:
        _log("DRY-RUN: no changes made. Re-run with --apply to delete.")
        for sid in prunable[:5]:
            _log(f"   would delete session {sid[:12]}  (+ its dir)")
        if len(prunable) > 5:
            _log(f"   … and {len(prunable) - 5} more")
        return 0

    # ---- APPLY ----
    if not args.no_backup:
        ts = _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
        bak = Path("/tmp") / f"session-store.backup-{ts}.db"
        bcon = sqlite3.connect(str(bak))
        with bcon:
            con.backup(bcon)
        bcon.close()
        _log(f"  backup written: {bak}")

    # Delete child rows then parent rows, in one transaction.
    idset = prunable
    CHUNK = 500
    deleted_rows = 0
    with con:  # transaction
        for tbl in _CHILD_TABLES:
            if not _table_exists(con, tbl) or not _table_has_session_col(con, tbl):
                continue
            for i in range(0, len(idset), CHUNK):
                chunk = idset[i:i + CHUNK]
                q = (f"DELETE FROM {tbl} WHERE session_id IN "
                     f"({','.join('?' * len(chunk))})")
                con.execute(q, chunk)
        for i in range(0, len(idset), CHUNK):
            chunk = idset[i:i + CHUNK]
            q = (f"DELETE FROM sessions WHERE id IN "
                 f"({','.join('?' * len(chunk))})")
            cur = con.execute(q, chunk)
            deleted_rows += cur.rowcount
    _log(f"  deleted {deleted_rows} session rows (+ child rows)")

    # Remove the on-disk dirs for pruned sessions + orphans.
    removed_dirs = 0
    for sid in prunable:
        d = state_dir / sid
        if d.is_dir():
            shutil.rmtree(d, ignore_errors=True); removed_dirs += 1
    for d in orphans:
        shutil.rmtree(d, ignore_errors=True); removed_dirs += 1
    _log(f"  removed {removed_dirs} on-disk dirs")

    if args.vacuum:
        if _copilot_running():
            _log("  SKIP VACUUM: a copilot process is running "
                 "(VACUUM needs an exclusive lock). Stop copilot and "
                 "re-run with --vacuum, or run: sqlite3 "
                 f"{db_path} 'VACUUM;'")
        else:
            _log("  VACUUM …")
            con.execute("VACUUM")
            _log("  VACUUM done")

    con.close()
    remaining = total - deleted_rows
    _log("=" * 60)
    _log(f"  DONE. sessions {total} -> {remaining}  "
         f"(--resume list shrunk by {deleted_rows})")
    _log("=" * 60)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

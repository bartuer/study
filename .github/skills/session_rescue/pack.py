#!/usr/bin/env python3
"""
pack.py — bundle a Copilot CLI session into a self-contained tar.gz.

Produces `<name>.session.tar.gz` containing:
  • MANIFEST.json               — bundle metadata + sha256 of payload
  • unpack.py                   — destination-side installer (stdlib only)
  • session-store.schema.sql    — idempotent CREATE TABLE statements
  • session-store.sql           — INSERT OR REPLACE for this session's rows
  • session-state/<uuid>/…      — full copy of ~/.copilot/session-state/<uuid>/
  • skills/{org_plan,exec_plan,session_rescue}/  — the three skills
  • repl/                        — top-level *.org.txt + *.md + pdf/ from
                                   <session.cwd>/.github/REPL/  (default ON)

Usage:
    python3 pack.py <name|uuid|path> [-o OUTPUT] [--sandbox-home DIR]
                                     [--include-skills DIR ...]
                                     [--with-events-rescue]
                                     [--no-repl | --repl-root DIR]

Argument resolution mirrors `repair.py`:
    1. Existing path (file or session dir)
    2. UUID under $HOME/.copilot/session-state/
    3. Session name in session-store.db (sessions.summary)
    4. Session name in workspace.yaml fallback scan

--sandbox-home overrides $HOME so the sandbox tests can point at
/tmp/session-tool-sim/src_home without polluting the real one.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import shutil
import sqlite3
import sys
import tarfile
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

# ─── reuse the resolver from repair.py ────────────────────────────────────
THIS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(THIS_DIR))
from repair import (  # noqa: E402  (intentional sys.path mutation above)
    resolve_events_path,
    _state_root,
    UUID_RE,
)

TOOL_VERSION = "1.0.0"

# Files inside the session-state dir that must NEVER be packed.
SKIP_NAMES = {
    # repair backups
    "events.jsonl.bak",
    "events.jsonl.repaired",
}
SKIP_PREFIXES = ("inuse.",)        # live-process pid lock files
SKIP_SUFFIXES = (".bak", ".tmp", ".repaired")

# Session-store tables that are per-session and we want to round-trip.
PER_SESSION_TABLES = [
    # order matters: parents before children for FK-style references
    "sessions",
    "turns",
    "checkpoints",
    "session_files",
    "session_refs",
]

# Tables to exclude from schema dump (FTS5 virtual + autoincrement bookkeeping).
SCHEMA_EXCLUDE_PREFIXES = ("search_index", "sqlite_sequence")


# ─── helpers ──────────────────────────────────────────────────────────────
def err(msg: str) -> None:
    print(f"[error] {msg}", file=sys.stderr)


def log(msg: str) -> None:
    print(f"[pack ] {msg}", file=sys.stderr)


def sha256_of(path: Path, _bufsize: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(_bufsize):
            h.update(chunk)
    return h.hexdigest()


def sha256_of_tree(root: Path) -> tuple[str, int]:
    """
    Stable sha256 of a directory tree's content (sorted by relative path).
    Returns (hex_digest, total_bytes). Skips files matched by the SKIP rules
    so the hash reflects what actually ends up in the bundle.
    """
    h = hashlib.sha256()
    total = 0
    for rel, abs_path in iter_session_files(root):
        h.update(rel.encode("utf-8"))
        h.update(b"\0")
        size = abs_path.stat().st_size
        h.update(size.to_bytes(8, "big"))
        with abs_path.open("rb") as f:
            while chunk := f.read(1 << 20):
                h.update(chunk)
        total += size
    return h.hexdigest(), total


def should_skip(name: str) -> bool:
    if name in SKIP_NAMES:
        return True
    if any(name.startswith(p) for p in SKIP_PREFIXES):
        return True
    if any(name.endswith(s) for s in SKIP_SUFFIXES):
        return True
    return False


def iter_session_files(root: Path):
    """
    Yield (relative_posix_path, absolute_path) for every file in `root` that
    is NOT on the skip list. Output order is deterministic (sorted).
    """
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        if any(should_skip(part) for part in path.relative_to(root).parts):
            continue
        yield path.relative_to(root).as_posix(), path


# ─── resolution ───────────────────────────────────────────────────────────
def resolve(arg: str, sandbox_home: Path | None) -> tuple[Path, str, str]:
    """
    Resolve `arg` to (events_jsonl_path, uuid, session_name).
    `sandbox_home` overrides $HOME so we don't accidentally read the live
    store during sandbox runs.
    """
    if sandbox_home is not None:
        os.environ["HOME"] = str(sandbox_home)
        log(f"HOME pinned to sandbox: {sandbox_home}")

    events = resolve_events_path(arg)
    uuid_str = events.parent.name
    name = read_session_name(events.parent) or arg
    return events, uuid_str, name


def read_session_name(session_dir: Path) -> str | None:
    """Pull `name: <foo>` out of workspace.yaml without a yaml dependency."""
    yaml = session_dir / "workspace.yaml"
    if not yaml.is_file():
        return None
    for line in yaml.read_text(errors="replace").splitlines():
        line = line.strip()
        if line.startswith("name:"):
            return line.split(":", 1)[1].strip().strip("'\"") or None
    return None


# ─── session-store dump ───────────────────────────────────────────────────
def _quote_sql(value) -> str:
    """SQLite literal quoting (the same dialect `sqlite3 .dump` uses)."""
    if value is None:
        return "NULL"
    if isinstance(value, (int, float)):
        return repr(value)
    if isinstance(value, bytes):
        return "X'" + value.hex() + "'"
    return "'" + str(value).replace("'", "''") + "'"


def dump_session_rows(store_db: Path, uuid_str: str) -> tuple[str, dict[str, int]]:
    """
    Build a transactional SQL script that recreates this session's rows.
    Returns (sql_text, {table: row_count}).
    """
    if not store_db.is_file():
        raise FileNotFoundError(f"session-store.db not found at {store_db}")

    uri = f"file:{store_db}?mode=ro&immutable=1"
    out = io.StringIO()
    out.write("-- session-store.sql (generated by pack.py)\n")
    out.write(f"-- session uuid: {uuid_str}\n")
    out.write("BEGIN TRANSACTION;\n")
    counts: dict[str, int] = {}

    try:
        conn = sqlite3.connect(uri, uri=True, timeout=5.0)
    except sqlite3.Error as e:
        # immutable mode can fail if -wal is missing/stale; fall back.
        log(f"sqlite immutable open failed ({e}); retrying read-only")
        conn = sqlite3.connect(f"file:{store_db}?mode=ro", uri=True, timeout=5.0)

    try:
        for table in PER_SESSION_TABLES:
            # Discover the right session-id column for each table.
            id_col = "id" if table == "sessions" else "session_id"
            try:
                cols_info = conn.execute(f"PRAGMA table_info({table})").fetchall()
            except sqlite3.Error:
                log(f"table {table!r} missing — skipping")
                counts[table] = 0
                continue
            if not cols_info:
                counts[table] = 0
                continue
            cols = [c[1] for c in cols_info]
            placeholders = ", ".join(cols)
            rows = conn.execute(
                f"SELECT {placeholders} FROM {table} WHERE {id_col} = ?",
                (uuid_str,),
            ).fetchall()
            counts[table] = len(rows)
            for row in rows:
                values = ", ".join(_quote_sql(v) for v in row)
                out.write(
                    f"INSERT OR REPLACE INTO {table} ({placeholders}) "
                    f"VALUES ({values});\n"
                )
    finally:
        conn.close()

    out.write("COMMIT;\n")
    return out.getvalue(), counts


def dump_store_schema(store_db: Path) -> str:
    """
    Idempotent CREATE TABLE / CREATE INDEX dump. Excludes FTS5 virtual
    tables and sqlite_sequence. The output uses `IF NOT EXISTS` so it's
    safe to run against a destination that may already have the schema.
    """
    uri = f"file:{store_db}?mode=ro&immutable=1"
    try:
        conn = sqlite3.connect(uri, uri=True, timeout=5.0)
    except sqlite3.Error:
        conn = sqlite3.connect(f"file:{store_db}?mode=ro", uri=True, timeout=5.0)
    try:
        rows = conn.execute(
            "SELECT type, name, sql FROM sqlite_master "
            "WHERE type IN ('table','index') AND sql IS NOT NULL"
        ).fetchall()
    finally:
        conn.close()

    lines = ["-- session-store.schema.sql (generated by pack.py)"]
    for type_, name, sql in rows:
        if any(name.startswith(p) for p in SCHEMA_EXCLUDE_PREFIXES):
            continue
        if name.startswith("sqlite_"):
            continue
        # Inject IF NOT EXISTS so destination DBs that already have the
        # schema don't error out.
        sql = sql.strip().rstrip(";")
        if type_ == "table" and " IF NOT EXISTS " not in sql.upper():
            sql = sql.replace("CREATE TABLE ", "CREATE TABLE IF NOT EXISTS ", 1)
        elif type_ == "index" and " IF NOT EXISTS " not in sql.upper():
            sql = sql.replace("CREATE INDEX ", "CREATE INDEX IF NOT EXISTS ", 1)
        lines.append(sql + ";")
    return "\n".join(lines) + "\n"


# ─── skill bundling ───────────────────────────────────────────────────────
def find_skill_dirs(explicit: list[str]) -> list[Path]:
    """
    Resolve the three bundled skills. Caller can override via
    --include-skills, otherwise default to the three siblings under
    this script's parent (skills/ directory).
    """
    if explicit:
        return [Path(p).resolve() for p in explicit]
    skills_root = THIS_DIR.parent  # …/.github/skills/
    defaults = ["org_plan", "exec_plan", "session_rescue"]
    found = []
    for s in defaults:
        cand = skills_root / s
        if cand.is_dir():
            found.append(cand)
        else:
            log(f"skill not found at {cand} (skipping)")
    return found


# ─── REPL bundling (top-level *.org.txt + *.md + pdf/) ───────────────────
# Curated subset: plan docs + small reference dir.
# We deliberately EXCLUDE heavy sweep/eval outputs (dceval/, fix.archive/,
# velixo-docs/) — those are run artifacts, not cognitive context.
REPL_FILE_GLOBS = ("*.org.txt", "*.md")
REPL_INCLUDE_SUBDIRS = ("pdf",)


def collect_repl_paths(repl_root: Path) -> list[tuple[Path, str]]:
    """
    Returns [(abs_path, arc_rel)] pairs for files we want to bundle under
    `repl/`. Walks top-level only for *.org.txt / *.md, plus full recursion
    inside the small allowed subdirs.
    """
    pairs: list[tuple[Path, str]] = []
    if not repl_root.is_dir():
        return pairs
    # top-level matching files
    for pat in REPL_FILE_GLOBS:
        for p in sorted(repl_root.glob(pat)):
            if p.is_file():
                pairs.append((p, p.name))
    # whitelisted small subdirs (full recurse)
    for sub in REPL_INCLUDE_SUBDIRS:
        sub_root = repl_root / sub
        if not sub_root.is_dir():
            continue
        for p in sorted(sub_root.rglob("*")):
            if not p.is_file():
                continue
            name = p.name
            if name in {".DS_Store"} or name.endswith(".pyc"):
                continue
            pairs.append((p, p.relative_to(repl_root).as_posix()))
    return pairs


def sha256_of_repl(pairs: list[tuple[Path, str]]) -> tuple[str, int]:
    """Deterministic hash over (arc_rel, size, content) for repl bundle."""
    h = hashlib.sha256()
    total = 0
    for abs_path, arc_rel in sorted(pairs, key=lambda x: x[1]):
        h.update(arc_rel.encode("utf-8"))
        h.update(b"\0")
        size = abs_path.stat().st_size
        h.update(size.to_bytes(8, "big"))
        with abs_path.open("rb") as f:
            while chunk := f.read(1 << 20):
                h.update(chunk)
        total += size
    return h.hexdigest(), total


# ─── unpack.py shim (rendered into the archive) ───────────────────────────
def render_unpack_py() -> str:
    """
    Returns the literal text of the destination-side installer. Kept as a
    string constant rather than a separate file so pack.py + unpack.py
    travel together and the archive is self-contained.
    """
    return UNPACK_PY_SOURCE


# Filled in by load-time concat of the unpack.py file alongside this one.
# We resolve at import time so pack.py can be run from any cwd.
_UNPACK_PATH = THIS_DIR / "unpack.py"
if _UNPACK_PATH.is_file():
    UNPACK_PY_SOURCE = _UNPACK_PATH.read_text()
else:
    UNPACK_PY_SOURCE = ""  # filled in once Phase 3 produces unpack.py


# ─── main packer ──────────────────────────────────────────────────────────
def pack(
    events: Path,
    uuid_str: str,
    name: str,
    output: Path,
    skill_dirs: list[Path],
    source_home: Path,
    repl_root: Path | None = None,
) -> dict:
    session_dir = events.parent
    store_db = source_home / ".copilot" / "session-store.db"

    log(f"session uuid: {uuid_str}")
    log(f"session name: {name}")
    log(f"session dir : {session_dir}")
    log(f"store db    : {store_db}")
    log(f"output      : {output}")

    # ---- 1. SQL dumps ---------------------------------------------------
    sql_text, store_counts = dump_session_rows(store_db, uuid_str)
    schema_text = dump_store_schema(store_db)
    log(f"store rows  : {store_counts}")

    # ---- 2. content hashes ---------------------------------------------
    log("hashing session-state tree …")
    state_sha, state_bytes = sha256_of_tree(session_dir)
    log(f"session-state sha256: {state_sha[:16]}…  ({state_bytes:,} bytes)")

    # ---- 3. workspace.yaml metadata ------------------------------------
    yaml_data = parse_workspace_yaml(session_dir / "workspace.yaml")

    # ---- 4. unpack.py + skills sanity ----------------------------------
    unpack_src = render_unpack_py()
    if not unpack_src:
        err("unpack.py source not found alongside pack.py — Phase 3 must produce it first")
        raise SystemExit(2)
    for sd in skill_dirs:
        if not sd.is_dir():
            err(f"skill dir missing: {sd}")
            raise SystemExit(2)

    # ---- 5. count events.jsonl lines for the manifest ------------------
    log("counting events.jsonl lines …")
    with (session_dir / "events.jsonl").open() as f:
        events_lines = sum(1 for _ in f)
    log(f"events.jsonl lines: {events_lines}")

    # ---- 5b. collect REPL files (plan docs etc) ------------------------
    repl_pairs: list[tuple[Path, str]] = []
    repl_block = None
    if repl_root is not None:
        if repl_root.is_dir():
            repl_pairs = collect_repl_paths(repl_root)
            repl_sha, repl_bytes = sha256_of_repl(repl_pairs)
            log(f"repl files  : {len(repl_pairs)} from {repl_root}")
            log(f"repl sha256 : {repl_sha[:16]}…  ({repl_bytes:,} bytes)")
            repl_block = {
                "source_root": str(repl_root),
                "file_count": len(repl_pairs),
                "bytes": repl_bytes,
                "sha256": repl_sha,
            }
        else:
            log(f"repl root {repl_root} not found — skipping repl bundle")

    # ---- 6. MANIFEST.json ----------------------------------------------
    manifest = {
        "tool": "session-tool",
        "tool_version": TOOL_VERSION,
        "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source_home": str(source_home),
        "session": {
            "uuid": uuid_str,
            "name": name,
            "repository": yaml_data.get("repository"),
            "branch": yaml_data.get("branch"),
            "cwd": yaml_data.get("cwd"),
            "host_type": yaml_data.get("host_type"),
        },
        "payload": {
            "session_state_sha256": state_sha,
            "session_state_bytes": state_bytes,
            "events_jsonl_lines": events_lines,
            "store_rows": store_counts,
        },
        "skills": [sd.name for sd in skill_dirs],
        "repl": repl_block,
    }

    # ---- 7. write the tarball ------------------------------------------
    output.parent.mkdir(parents=True, exist_ok=True)
    tmp_out = output.with_suffix(output.suffix + ".tmp")
    log(f"writing {tmp_out} …")
    t0 = time.monotonic()
    with tarfile.open(tmp_out, mode="w:gz") as tar:
        # MANIFEST first so consumers can stream-parse it.
        add_text(tar, "MANIFEST.json", json.dumps(manifest, indent=2) + "\n")
        add_text(tar, "unpack.py", unpack_src, mode=0o755)
        add_text(tar, "session-store.schema.sql", schema_text)
        add_text(tar, "session-store.sql", sql_text)

        # session-state/<uuid>/…  (filtered)
        log(f"adding session-state/{uuid_str}/ …")
        add_filtered_tree(tar, session_dir, f"session-state/{uuid_str}")

        # skills/…
        for sd in skill_dirs:
            log(f"adding skills/{sd.name}/ …")
            add_filtered_tree(tar, sd, f"skills/{sd.name}", skip_check=skip_skill)

        # repl/… (curated subset)
        if repl_pairs:
            log(f"adding repl/ ({len(repl_pairs)} files) …")
            for abs_path, arc_rel in sorted(repl_pairs, key=lambda x: x[1]):
                tar.add(abs_path, arcname=f"repl/{arc_rel}", recursive=False)
    dt = time.monotonic() - t0
    tmp_out.replace(output)
    log(f"wrote {output} ({output.stat().st_size:,} bytes) in {dt:.2f}s")

    return manifest


def add_text(tar: tarfile.TarFile, name: str, text: str, mode: int = 0o644) -> None:
    data = text.encode("utf-8")
    info = tarfile.TarInfo(name=name)
    info.size = len(data)
    info.mode = mode
    info.mtime = int(time.time())
    tar.addfile(info, io.BytesIO(data))


def add_filtered_tree(
    tar: tarfile.TarFile,
    root: Path,
    arcname_root: str,
    skip_check=None,
) -> None:
    """Add `root` recursively under `arcname_root/`, applying skip rules."""
    skip_check = skip_check or (lambda rel: should_skip(Path(rel).name))
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root).as_posix()
        if any(should_skip(part) or skip_check(part) for part in Path(rel).parts):
            continue
        arc = f"{arcname_root}/{rel}" if rel else arcname_root
        tar.add(path, arcname=arc, recursive=False)


def skip_skill(name: str) -> bool:
    """Drop __pycache__ and editor cruft from skill folders."""
    return name in {"__pycache__", ".DS_Store"} or name.endswith(".pyc")


def parse_workspace_yaml(path: Path) -> dict:
    """Minimal YAML reader (top-level `key: value` only — that's all we need)."""
    if not path.is_file():
        return {}
    out = {}
    for line in path.read_text(errors="replace").splitlines():
        if line.startswith(" ") or ":" not in line or line.startswith("#"):
            continue
        k, _, v = line.partition(":")
        out[k.strip()] = v.strip().strip("'\"") or None
    return out


# ─── CLI ──────────────────────────────────────────────────────────────────
def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("session", help="session name, UUID, dir, or events.jsonl path")
    ap.add_argument("-o", "--output", help="output tar.gz path (default: <name>.session.tar.gz in cwd)")
    ap.add_argument(
        "--sandbox-home",
        help="override $HOME so resolution / store lookups use a sandbox tree",
    )
    ap.add_argument(
        "--include-skills",
        nargs="+",
        default=[],
        metavar="DIR",
        help="explicit skill directories to bundle (defaults to org_plan, exec_plan, session_rescue siblings)",
    )
    ap.add_argument(
        "--with-events-rescue",
        action="store_true",
        help="run session_rescue/repair.py on the source events.jsonl before packing",
    )
    ap.add_argument(
        "--no-repl",
        action="store_true",
        help="skip bundling <session.cwd>/.github/REPL/ files",
    )
    ap.add_argument(
        "--repl-root",
        help="override the source REPL dir (default: <session.cwd>/.github/REPL/)",
    )
    args = ap.parse_args(argv)

    sandbox_home = Path(args.sandbox_home).expanduser().resolve() if args.sandbox_home else None
    source_home = sandbox_home or Path(os.environ.get("HOME", "/root"))

    # Optionally heal any orphans before snapshotting.
    if args.with_events_rescue:
        from repair import main as repair_main  # noqa: PLC0415
        log("running session_rescue/repair.py on the source")
        rc = repair_main(["repair.py", args.session])
        if rc not in (0,):
            err(f"repair.py exited {rc}; aborting pack")
            return rc

    try:
        events, uuid_str, name = resolve(args.session, sandbox_home)
    except FileNotFoundError as e:
        err(str(e))
        return 2

    output = (
        Path(args.output).expanduser().resolve()
        if args.output
        else Path.cwd() / f"{name}.session.tar.gz"
    )
    skill_dirs = find_skill_dirs(args.include_skills)
    if not skill_dirs:
        err("no skill directories resolved; pass --include-skills explicitly")
        return 2

    # Resolve REPL root from session.cwd (workspace.yaml) unless overridden / disabled.
    repl_root: Path | None = None
    if not args.no_repl:
        if args.repl_root:
            repl_root = Path(args.repl_root).expanduser().resolve()
        else:
            session_dir = events.parent
            ws = parse_workspace_yaml(session_dir / "workspace.yaml")
            cwd = ws.get("cwd")
            if cwd:
                repl_root = Path(cwd) / ".github" / "REPL"

    manifest = pack(events, uuid_str, name, output, skill_dirs, source_home, repl_root)

    # Final stdout summary (machine-readable).
    print(json.dumps({"output": str(output), "manifest": manifest}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

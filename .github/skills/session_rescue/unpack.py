#!/usr/bin/env python3
"""
unpack.py — destination-side installer for a session-tool bundle.

Bundled at the ROOT of the .session.tar.gz produced by pack.py. Run after
extracting the tarball:

    tar xzf <name>.session.tar.gz -C /tmp/unpacked
    cd /tmp/unpacked
    python3 unpack.py [--home DIR] [--force]
                      [--skill-dest=home|repo|none]
                      [--repl-dest=cwd|none|DIR]
                      [--no-sql] [--no-rescue]
                      [--dry-run]

Behaviour (all 10 steps from plan-25 Phase 3):
  1. Read MANIFEST.json, verify session_state_sha256 against the extracted
     session-state/<uuid>/ tree.
  2. Resolve target paths under --home (default $HOME).
  3. Refuse to clobber an existing session-state/<uuid>/ unless --force.
  4. Ensure ~/.copilot/ exists with mode 700.
  5. Stage session-state/<uuid>/ into a `.staging` sibling, mv into place
     only after the integrity gate passes.
  6. If session-store.db is missing, apply session-store.schema.sql.
  7. Apply session-store.sql (already wrapped in BEGIN; COMMIT;).
  8. Stage skills/ into `.staging`, mv into place last.
  9. Run skills/session_rescue/repair.py from the BUNDLE (not the
     destination — works even on a fresh container).
 10. Clean up staging dirs, print success banner.

Stdlib only — must run on any GHCP container with python3 + sqlite3 +
tar (tar is for extraction, not used by this script).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

VERSION_EXPECTED_MAJOR = 1   # tool_version major we know how to install

SKIP_NAMES = {"events.jsonl.bak", "events.jsonl.repaired"}
SKIP_PREFIXES = ("inuse.",)
SKIP_SUFFIXES = (".bak", ".tmp", ".repaired")


# ─── tiny logger ──────────────────────────────────────────────────────────
def log(msg: str) -> None: print(f"[unpack] {msg}", file=sys.stderr)
def ok(msg: str)  -> None: print(f"[  ok  ] {msg}", file=sys.stderr)
def err(msg: str) -> None: print(f"[ err  ] {msg}", file=sys.stderr)


# ─── content hash (must match pack.py's sha256_of_tree) ──────────────────
def should_skip(name: str) -> bool:
    if name in SKIP_NAMES: return True
    if any(name.startswith(p) for p in SKIP_PREFIXES): return True
    if any(name.endswith(s) for s in SKIP_SUFFIXES):   return True
    return False


def sha256_of_repl_tree(root: Path) -> tuple[str, int]:
    """
    Mirror of pack.py's sha256_of_repl(): hash all regular files under
    `root` (already the extracted `repl/` dir), sorted by arc-relative
    path, including (relpath, size, content).
    """
    h = hashlib.sha256()
    total = 0
    files: list[tuple[Path, str]] = []
    for p in root.rglob("*"):
        if not p.is_file():
            continue
        name = p.name
        if name in {".DS_Store"} or name.endswith(".pyc"):
            continue
        files.append((p, p.relative_to(root).as_posix()))
    for abs_path, arc_rel in sorted(files, key=lambda x: x[1]):
        h.update(arc_rel.encode("utf-8"))
        h.update(b"\0")
        size = abs_path.stat().st_size
        h.update(size.to_bytes(8, "big"))
        with abs_path.open("rb") as f:
            while chunk := f.read(1 << 20):
                h.update(chunk)
        total += size
    return h.hexdigest(), total


def sha256_of_tree(root: Path) -> tuple[str, int]:
    """Identical algorithm to pack.py — DO NOT diverge."""
    h = hashlib.sha256()
    total = 0
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(root)
        if any(should_skip(p) for p in rel.parts):
            continue
        h.update(rel.as_posix().encode("utf-8"))
        h.update(b"\0")
        size = path.stat().st_size
        h.update(size.to_bytes(8, "big"))
        with path.open("rb") as f:
            while chunk := f.read(1 << 20):
                h.update(chunk)
        total += size
    return h.hexdigest(), total


# ─── core install ─────────────────────────────────────────────────────────
def install(
    bundle_root: Path,
    home: Path,
    force: bool,
    skill_dest: str,
    repl_dest: str,
    do_sql: bool,
    do_rescue: bool,
    dry_run: bool,
) -> int:
    # --- step 1: manifest + sha256 verify ----------------------------
    manifest_path = bundle_root / "MANIFEST.json"
    if not manifest_path.is_file():
        err(f"MANIFEST.json not found at {manifest_path}")
        return 2
    manifest = json.loads(manifest_path.read_text())
    tv = manifest.get("tool_version", "?")
    try:
        major = int(str(tv).split(".")[0])
    except ValueError:
        major = -1
    if major != VERSION_EXPECTED_MAJOR:
        err(f"unsupported bundle tool_version={tv} (expected major {VERSION_EXPECTED_MAJOR})")
        return 3

    uuid_str = manifest["session"]["uuid"]
    name = manifest["session"].get("name") or uuid_str
    log(f"bundle: tool_version={tv} session={name!r} uuid={uuid_str}")

    state_src = bundle_root / "session-state" / uuid_str
    if not state_src.is_dir():
        err(f"bundle missing session-state/{uuid_str}/")
        return 2

    log("verifying session-state sha256 against MANIFEST.json …")
    actual_sha, actual_bytes = sha256_of_tree(state_src)
    expected = manifest["payload"]["session_state_sha256"]
    if actual_sha != expected:
        err(f"sha256 mismatch! manifest={expected[:16]}… actual={actual_sha[:16]}…")
        return 4
    ok(f"sha256 verified ({actual_bytes:,} bytes)")

    # Verify repl bundle sha256 too, if present.
    repl_meta = manifest.get("repl")
    if repl_meta:
        repl_src_dir = bundle_root / "repl"
        if not repl_src_dir.is_dir():
            err(f"manifest declares repl bundle but {repl_src_dir} missing")
            return 4
        actual_repl_sha, actual_repl_bytes = sha256_of_repl_tree(repl_src_dir)
        expected_repl = repl_meta.get("sha256")
        if actual_repl_sha != expected_repl:
            err(f"repl sha256 mismatch! manifest={expected_repl[:16] if expected_repl else '?'}… "
                f"actual={actual_repl_sha[:16]}…")
            return 4
        ok(f"repl sha256 verified ({repl_meta.get('file_count')} files, {actual_repl_bytes:,} bytes)")

    # --- step 2: resolve targets ------------------------------------
    copilot_dir = home / ".copilot"
    state_dst = copilot_dir / "session-state" / uuid_str
    store_db = copilot_dir / "session-store.db"

    if skill_dest == "home":
        skills_dst_root = copilot_dir / "skills"
    elif skill_dest == "repo":
        # Look up workspace.yaml's cwd field — if it exists and is writable
        # we drop skills under <cwd>/.github/skills/. Otherwise refuse.
        repo_cwd = manifest["session"].get("cwd")
        if not repo_cwd or not Path(repo_cwd).is_dir():
            err(f"--skill-dest=repo requested but session cwd {repo_cwd!r} is not a directory")
            return 2
        skills_dst_root = Path(repo_cwd) / ".github" / "skills"
    elif skill_dest == "none":
        skills_dst_root = None
    else:
        err(f"invalid --skill-dest: {skill_dest!r}")
        return 2

    # Resolve REPL destination.
    repl_src = bundle_root / "repl"
    repl_dst: Path | None = None
    if repl_dest == "none" or not repl_src.is_dir():
        repl_dst = None
    elif repl_dest == "cwd":
        repo_cwd = manifest["session"].get("cwd")
        if repo_cwd and Path(repo_cwd).is_dir():
            repl_dst = Path(repo_cwd) / ".github" / "REPL"
        else:
            log(f"repl-dest=cwd but session cwd {repo_cwd!r} not a dir — skipping repl install")
            repl_dst = None
    else:
        # explicit path
        repl_dst = Path(repl_dest).expanduser().resolve()

    log(f"target HOME       : {home}")
    log(f"target state dst  : {state_dst}")
    log(f"target store db   : {store_db}")
    log(f"target skills root: {skills_dst_root}")
    log(f"target repl  dst  : {repl_dst}")

    if dry_run:
        ok("--dry-run; not modifying anything")
        return 0

    # --- step 3: clobber check --------------------------------------
    if state_dst.exists() and not force:
        err(f"refusing to clobber existing {state_dst} (pass --force to overwrite)")
        return 1

    # --- step 4: ensure ~/.copilot/ exists --------------------------
    copilot_dir.mkdir(parents=True, exist_ok=True)
    try:
        copilot_dir.chmod(0o700)
    except PermissionError:
        log(f"could not chmod 700 {copilot_dir} (continuing)")

    # --- step 5: stage session-state into .staging ------------------
    staging_state = state_dst.with_name(state_dst.name + ".staging")
    if staging_state.exists():
        shutil.rmtree(staging_state)
    log(f"staging session-state → {staging_state}")
    shutil.copytree(state_src, staging_state, symlinks=True)
    # Restore strict perms on the events log.
    ev = staging_state / "events.jsonl"
    if ev.is_file():
        try:
            ev.chmod(0o600)
        except PermissionError:
            pass

    # --- step 6+7: schema + data SQL --------------------------------
    if do_sql:
        schema_sql_path = bundle_root / "session-store.schema.sql"
        data_sql_path = bundle_root / "session-store.sql"
        if not store_db.is_file():
            if not schema_sql_path.is_file():
                err(f"session-store.db missing and no schema.sql in bundle")
                cleanup(staging_state)
                return 2
            log(f"creating session-store.db from schema")
            try:
                conn = sqlite3.connect(store_db)
                conn.executescript(schema_sql_path.read_text())
                conn.close()
            except sqlite3.Error as e:
                err(f"schema apply failed: {e}")
                cleanup(staging_state)
                return 5
        if data_sql_path.is_file():
            log(f"applying session-store.sql ({data_sql_path.stat().st_size} bytes)")
            try:
                conn = sqlite3.connect(store_db, timeout=10.0)
                conn.executescript(data_sql_path.read_text())
                conn.close()
            except sqlite3.Error as e:
                err(f"session-store.sql apply failed: {e}")
                cleanup(staging_state)
                return 5
            ok("session-store rows installed")
        else:
            log("session-store.sql missing — skipping data step")
    else:
        log("--no-sql; skipping session-store.db mutation")

    # --- step 8: stage skills ---------------------------------------
    staging_skills = None
    if skills_dst_root is not None:
        skills_src = bundle_root / "skills"
        if not skills_src.is_dir():
            log("bundle has no skills/ dir — skipping skill install")
        else:
            staging_skills = skills_dst_root.with_name(skills_dst_root.name + ".staging")
            if staging_skills.exists():
                shutil.rmtree(staging_skills)
            log(f"staging skills → {staging_skills}")
            staging_skills.mkdir(parents=True, exist_ok=True)
            for sd in sorted(skills_src.iterdir()):
                if not sd.is_dir():
                    continue
                shutil.copytree(sd, staging_skills / sd.name, symlinks=True)
            # Preserve +x on repair.py.
            for repair in staging_skills.rglob("repair.py"):
                try:
                    repair.chmod(0o755)
                except PermissionError:
                    pass

    # --- step 8b: stage repl ---------------------------------------
    staging_repl = None
    if repl_dst is not None:
        staging_repl = repl_dst.with_name(repl_dst.name + ".staging")
        if staging_repl.exists():
            shutil.rmtree(staging_repl)
        log(f"staging repl → {staging_repl}")
        staging_repl.mkdir(parents=True, exist_ok=True)
        for p in (bundle_root / "repl").rglob("*"):
            if not p.is_file():
                continue
            rel = p.relative_to(bundle_root / "repl")
            dst = staging_repl / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, dst)

    # --- step 9: integrity gate — run repair.py from the bundle ----
    if do_rescue:
        bundle_repair = bundle_root / "skills" / "session_rescue" / "repair.py"
        target_events = staging_state / "events.jsonl"
        if bundle_repair.is_file() and target_events.is_file():
            log(f"running integrity gate: {bundle_repair.name} on staged events.jsonl")
            res = subprocess.run(
                [sys.executable, str(bundle_repair), str(target_events)],
                capture_output=True, text=True,
            )
            # Surface the gate's output for transparency.
            for line in (res.stderr or "").rstrip().splitlines():
                log(f"  gate: {line}")
            if res.returncode != 0:
                err(f"integrity gate failed (rc={res.returncode}); rolling back")
                cleanup(staging_state, staging_skills, staging_repl)
                return 6
            ok("integrity gate passed")
        else:
            log("skipping integrity gate (missing repair.py or events.jsonl)")
    else:
        log("--no-rescue; skipping integrity gate")

    # --- step 10: atomic move into place + cleanup ------------------
    if state_dst.exists():
        log(f"removing existing {state_dst} (--force)")
        shutil.rmtree(state_dst)
    state_dst.parent.mkdir(parents=True, exist_ok=True)
    staging_state.rename(state_dst)
    ok(f"installed session-state → {state_dst}")

    if staging_skills is not None:
        if skills_dst_root.exists():
            # Merge: copy each subdir over, replacing if present.
            for sd in sorted(staging_skills.iterdir()):
                target = skills_dst_root / sd.name
                if target.exists():
                    shutil.rmtree(target)
                shutil.move(str(sd), str(target))
            shutil.rmtree(staging_skills)
        else:
            staging_skills.rename(skills_dst_root)
        ok(f"installed skills → {skills_dst_root}")

    if staging_repl is not None:
        # Merge into existing repl dir if present (file-by-file overlay).
        if repl_dst.exists():
            for src_file in staging_repl.rglob("*"):
                if not src_file.is_file():
                    continue
                rel = src_file.relative_to(staging_repl)
                target = repl_dst / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src_file, target)
            shutil.rmtree(staging_repl)
        else:
            repl_dst.parent.mkdir(parents=True, exist_ok=True)
            staging_repl.rename(repl_dst)
        ok(f"installed repl → {repl_dst}")

    # ─── final banner ─────────────────────────────────────────────
    rows = manifest["payload"].get("store_rows", {})
    print()
    print(f"╭─ session-tool install OK ──────────────────────────────")
    print(f"│ session:  {name}  ({uuid_str})")
    print(f"│ HOME:     {home}")
    print(f"│ rows:     {rows}")
    print(f"│ skills:   {manifest.get('skills', [])}")
    if repl_meta:
        print(f"│ repl:     {repl_meta.get('file_count')} files → {repl_dst}")
    print(f"╰────────────────────────────────────────────────────────")
    print(f"  open it via: copilot session resume {name}   (or by uuid)")
    return 0


def cleanup(*staged: Path | None) -> None:
    for s in staged:
        if s is not None and s.exists():
            try:
                shutil.rmtree(s)
            except OSError:
                pass


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--home", default=os.environ.get("HOME", "/root"),
                    help="target HOME directory (default: $HOME)")
    ap.add_argument("--bundle-root", default=".",
                    help="extracted bundle dir (default: cwd)")
    ap.add_argument("--force", action="store_true",
                    help="overwrite existing session-state/<uuid>/")
    ap.add_argument("--skill-dest", choices=("home", "repo", "none"), default="home",
                    help="where to drop skills/ (default: home → ~/.copilot/skills/)")
    ap.add_argument("--repl-dest", default="cwd",
                    help="where to drop repl/ files: 'cwd' → <session.cwd>/.github/REPL/, "
                         "'none' → skip, or an explicit path (default: cwd)")
    ap.add_argument("--no-sql", action="store_true",
                    help="skip session-store.db mutation")
    ap.add_argument("--no-rescue", action="store_true",
                    help="skip the session_rescue integrity gate")
    ap.add_argument("--dry-run", action="store_true",
                    help="print planned actions, don't modify anything")
    args = ap.parse_args(argv)

    bundle_root = Path(args.bundle_root).expanduser().resolve()
    home = Path(args.home).expanduser().resolve()
    return install(
        bundle_root=bundle_root,
        home=home,
        force=args.force,
        skill_dest=args.skill_dest,
        repl_dest=args.repl_dest,
        do_sql=not args.no_sql,
        do_rescue=not args.no_rescue,
        dry_run=args.dry_run,
    )


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

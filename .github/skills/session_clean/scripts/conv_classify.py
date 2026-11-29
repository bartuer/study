#!/usr/bin/env python3
"""
conv_classify.py — classify /agent/conversations/*/ UUID dirs into
                   SKELETON / HARNESS / DEV using two signals.

Read-only. Writes /tmp/conv_classify.tsv and prints:
  - histogram of buckets
  - top-10 DEV leaderboard sorted by mtime span (desc)

Usage:
  python3 conv_classify.py                # default root /agent/conversations
  python3 conv_classify.py --root PATH    # override root
  python3 conv_classify.py --tsv PATH     # override TSV path
  python3 conv_classify.py --quiet        # TSV only, no stdout

The two-signal DEV rule (union — either flags DEV):
  S1: mtime span >= 60 s across all files in the UUID dir
  S2: at least one file exists in workspace/input/, workspace/output/,
      or .claude/logs/

Otherwise:
  SKELETON = 17 files, ~248 KB, no workspace/systemPrompt.md
  HARNESS  = 18 files, ~304 KB or ~252 KB, with workspace/systemPrompt.md,
             but still one-shot (span < 60 s, empty io)
  UNKNOWN  = doesn't match any pattern (kept out of prune targets)
"""

from __future__ import annotations

import argparse
import datetime as dt
import os
import re
import sys
from pathlib import Path

UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")

DEV_SPAN_THRESHOLD_S = 60.0
CONTENT_SUBDIRS = ("workspace/input", "workspace/output", ".claude/logs")

# Empirical baselines observed 2026-08-03 (see references/dev-signals.md).
# Kept lenient (±15 %) so a runtime template drift doesn't misclassify
# a fresh spawn as UNKNOWN.
SKELETON_FILES = 17
HARNESS_FILES = 18
SKELETON_KB_LO, SKELETON_KB_HI = 210, 285
HARNESS_KB_LO, HARNESS_KB_HI = 210, 350


def classify(d: Path) -> tuple[str, int, int, float, float, str]:
    """Return (bucket, files, size_kb, mtime_span_s, last_mtime, reason)."""
    files = [f for f in d.rglob("*") if f.is_file()]
    if not files:
        return ("UNKNOWN", 0, 0, 0.0, 0.0, "empty-dir")

    size_kb = sum(f.stat().st_size for f in files) // 1024
    mtimes = [f.stat().st_mtime for f in files]
    span = max(mtimes) - min(mtimes)
    last = max(mtimes)

    # S2 — any content subdir has a file?
    has_content = False
    which_content = None
    for sub in CONTENT_SUBDIRS:
        subp = d / sub
        if subp.exists() and subp.is_dir():
            for _ in subp.rglob("*"):
                if _.is_file():
                    has_content = True
                    which_content = sub
                    break
            if has_content:
                break

    # S1 — long-running span?
    if span >= DEV_SPAN_THRESHOLD_S:
        return ("DEV", len(files), size_kb, span, last, f"span={span:.0f}s>=60")
    if has_content:
        return ("DEV", len(files), size_kb, span, last, f"content-in-{which_content}")

    # One-shot spawn — is it a known template shape?
    has_sysprompt = (d / "workspace" / "systemPrompt.md").is_file()
    if len(files) == SKELETON_FILES and SKELETON_KB_LO <= size_kb <= SKELETON_KB_HI and not has_sysprompt:
        return ("SKELETON", len(files), size_kb, span, last, f"17f/{size_kb}KB/no-sysprompt")
    if len(files) == HARNESS_FILES and HARNESS_KB_LO <= size_kb <= HARNESS_KB_HI and has_sysprompt:
        return ("HARNESS", len(files), size_kb, span, last, f"18f/{size_kb}KB/sysprompt")

    # Doesn't fit any known pattern — safe default is UNKNOWN (never pruned).
    return ("UNKNOWN", len(files), size_kb, span, last,
            f"{len(files)}f/{size_kb}KB/sp={has_sysprompt}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    ap.add_argument("--root", default="/agent/conversations",
                    help="conversations root (default: %(default)s)")
    ap.add_argument("--tsv", default="/tmp/conv_classify.tsv",
                    help="output TSV path (default: %(default)s)")
    ap.add_argument("--quiet", action="store_true",
                    help="TSV only, no stdout summary")
    ap.add_argument("--top", type=int, default=10,
                    help="rows in DEV leaderboard (default: %(default)s)")
    args = ap.parse_args()

    root = Path(args.root)
    if not root.is_dir():
        print(f"ERROR: {root} does not exist or is not a directory", file=sys.stderr)
        return 2

    rows: list[tuple] = []
    for entry in sorted(root.iterdir()):
        if not entry.is_dir():
            continue
        if not UUID_RE.match(entry.name):
            # skip anything that isn't a session UUID
            continue
        try:
            bucket, files, size_kb, span, last, reason = classify(entry)
        except (PermissionError, OSError) as e:
            bucket, files, size_kb, span, last, reason = ("UNKNOWN", 0, 0, 0.0, 0.0, f"err:{e}")
        rows.append((entry.name, bucket, files, size_kb, span, last, reason))

    # write TSV
    tsv = Path(args.tsv)
    tsv.parent.mkdir(parents=True, exist_ok=True)
    with tsv.open("w") as fh:
        fh.write("uuid\tbucket\tfiles\tsize_kb\tmtime_span_s\tlast_mtime_iso\treason\n")
        for uuid, bucket, files, size_kb, span, last, reason in rows:
            last_iso = dt.datetime.fromtimestamp(last).isoformat(timespec="seconds") if last else ""
            fh.write(f"{uuid}\t{bucket}\t{files}\t{size_kb}\t{span:.0f}\t{last_iso}\t{reason}\n")

    if args.quiet:
        return 0

    # histogram
    counts = {"SKELETON": 0, "HARNESS": 0, "DEV": 0, "UNKNOWN": 0}
    total_size = 0
    prune_size = 0
    for _, bucket, _, size_kb, _, _, _ in rows:
        counts[bucket] = counts.get(bucket, 0) + 1
        total_size += size_kb
        if bucket in ("SKELETON", "HARNESS"):
            prune_size += size_kb

    print(f"root: {root}   uuids: {len(rows)}   tsv: {tsv}")
    print("-" * 68)
    print(f"  SKELETON : {counts['SKELETON']:>4}  (one-shot init, no systemPrompt)")
    print(f"  HARNESS  : {counts['HARNESS']:>4}  (one-shot init, with systemPrompt)")
    print(f"  DEV      : {counts['DEV']:>4}  (keeps: real work)")
    print(f"  UNKNOWN  : {counts['UNKNOWN']:>4}  (kept, doesn't match template)")
    print(f"  total    : {total_size / 1024:>7.1f} MB")
    print(f"  prunable : {prune_size / 1024:>7.1f} MB  (SKELETON + HARNESS)")
    print()

    # DEV leaderboard
    dev_rows = [r for r in rows if r[1] == "DEV"]
    dev_rows.sort(key=lambda r: r[4], reverse=True)  # by span desc
    print(f"top {args.top} DEV sessions by mtime span (candidates for the")
    print(f"long-running dev work you were looking for):")
    print("-" * 68)
    print(f"{'uuid':36}  {'span':>7}  {'files':>5}  {'size_kb':>7}  last_mtime")
    for row in dev_rows[: args.top]:
        uuid, _, files, size_kb, span, last, _ = row
        h = span / 3600
        span_h = f"{h:.1f}h" if h >= 1 else f"{span / 60:.0f}m"
        last_iso = dt.datetime.fromtimestamp(last).strftime("%Y-%m-%d %H:%M") if last else ""
        print(f"{uuid}  {span_h:>7}  {files:>5}  {size_kb:>7}  {last_iso}")

    if counts["UNKNOWN"]:
        print()
        print(f"NOTE: {counts['UNKNOWN']} UNKNOWN uuid(s) — inspect TSV.  Not pruned.")

    return 0


if __name__ == "__main__":
    sys.exit(main())

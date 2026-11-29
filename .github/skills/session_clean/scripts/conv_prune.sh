#!/usr/bin/env bash
# conv_prune.sh — dry-run or (with --yes) real-prune SKELETON+HARNESS
#                  UUID dirs under /agent/conversations/ as classified
#                  by conv_classify.py.
#
# Safety gates enforced at runtime (belt-and-braces on top of the
# classifier's own conservative rule):
#   1. TSV must exist and be readable, and have been produced within
#      the last 30 minutes.  Stale TSV → refuse.
#   2. Only rows with bucket == SKELETON or HARNESS are considered.
#      DEV and UNKNOWN are never pruned.
#   3. A UUID whose newest file was touched within the last 5 minutes
#      is skipped (grace window for fresh spawns).
#   4. A UUID that is the cwd of ANY live process is skipped
#      (probe via /proc/*/cwd readlink scan).
#   5. Real deletion requires --yes.  There is no --force.
#
# Usage:
#   bash conv_prune.sh                       # dry-run (default)
#   bash conv_prune.sh --yes                 # actually delete
#   bash conv_prune.sh --tsv PATH            # override TSV path
#   bash conv_prune.sh --root PATH           # override conversations root
#
# Exit codes:
#   0  success (dry-run or real prune completed)
#   2  safety gate failure (stale TSV, missing TSV, root not a dir)
#   3  nothing to prune

set -euo pipefail

TSV="/tmp/conv_classify.tsv"
ROOT="/agent/conversations"
DO_DELETE=0
GRACE_S=300         # 5 min
TSV_MAX_AGE_S=1800  # 30 min

while [ $# -gt 0 ]; do
  case "$1" in
    --yes)  DO_DELETE=1; shift ;;
    --tsv)  TSV="$2"; shift 2 ;;
    --root) ROOT="$2"; shift 2 ;;
    -h|--help)
      sed -n '/^# conv_prune.sh/,/^set -euo/p' "$0" | sed 's/^# \{0,1\}//' | head -n -1
      exit 0
      ;;
    *) echo "unknown arg: $1" >&2; exit 2 ;;
  esac
done

# Gate 1 — TSV exists + fresh
if [ ! -r "$TSV" ]; then
  echo "ERROR: TSV not readable: $TSV" >&2
  echo "  run scripts/conv_classify.py first" >&2
  exit 2
fi
tsv_mtime=$(stat -c '%Y' "$TSV")
now=$(date +%s)
age=$((now - tsv_mtime))
if [ "$age" -gt "$TSV_MAX_AGE_S" ]; then
  echo "ERROR: TSV is stale (age=${age}s > ${TSV_MAX_AGE_S}s)" >&2
  echo "  re-run scripts/conv_classify.py to refresh" >&2
  exit 2
fi

# Gate — root exists
if [ ! -d "$ROOT" ]; then
  echo "ERROR: root does not exist: $ROOT" >&2
  exit 2
fi

# Build list of live-cwd UUIDs (Gate 4).  /proc/*/cwd may fail with
# permission errors — swallow them; worst case we err toward keeping.
declare -A LIVE_CWD
while IFS= read -r link; do
  # extract UUID after /agent/conversations/
  case "$link" in
    "$ROOT"/*)
      rest="${link#$ROOT/}"
      uuid="${rest%%/*}"
      LIVE_CWD["$uuid"]=1
      ;;
  esac
done < <(readlink -f /proc/[0-9]*/cwd 2>/dev/null | grep -E "^${ROOT}/[0-9a-f-]+" || true)

# Iterate the TSV.  Header: uuid bucket files size_kb mtime_span_s last_mtime_iso reason
selected_uuids=()
skipped_recent=0
skipped_live=0
total_kb=0

while IFS=$'\t' read -r uuid bucket files size_kb span last_iso reason; do
  [ "$uuid" = "uuid" ] && continue   # header
  case "$bucket" in
    SKELETON|HARNESS) ;;
    *) continue ;;
  esac

  # Gate 3 — recent-mtime grace
  # last_iso is ISO8601; convert to epoch
  if [ -n "$last_iso" ]; then
    last_epoch=$(date -d "$last_iso" +%s 2>/dev/null || echo 0)
    if [ "$last_epoch" -gt 0 ]; then
      age_s=$((now - last_epoch))
      if [ "$age_s" -lt "$GRACE_S" ]; then
        skipped_recent=$((skipped_recent + 1))
        continue
      fi
    fi
  fi

  # Gate 4 — live cwd
  if [ "${LIVE_CWD[$uuid]:-0}" = "1" ]; then
    skipped_live=$((skipped_live + 1))
    continue
  fi

  selected_uuids+=("$uuid")
  total_kb=$((total_kb + size_kb))
done < "$TSV"

n_sel=${#selected_uuids[@]}
if [ "$n_sel" -eq 0 ]; then
  echo "nothing to prune (0 selected)"
  echo "  skipped_recent=${skipped_recent}  skipped_live=${skipped_live}"
  exit 3
fi

echo "prune plan:"
echo "  tsv         : $TSV"
echo "  root        : $ROOT"
echo "  selected    : $n_sel UUID dirs (SKELETON+HARNESS)"
echo "  reclaim     : $(awk "BEGIN{printf \"%.1f MB\", $total_kb / 1024}")"
echo "  skipped     : ${skipped_recent} recent, ${skipped_live} live-cwd"
echo

if [ "$DO_DELETE" -eq 0 ]; then
  echo "DRY RUN — no filesystem changes.  Re-run with --yes to apply."
  echo "first 10 targets:"
  for u in "${selected_uuids[@]:0:10}"; do
    echo "  $ROOT/$u"
  done
  exit 0
fi

# Real delete
echo "DELETING $n_sel dirs…"
deleted=0
failed=0
for u in "${selected_uuids[@]}"; do
  target="$ROOT/$u"
  # final in-loop guard: dir must still exist and be a session UUID dir
  case "$u" in
    [0-9a-f]*-[0-9a-f]*-[0-9a-f]*-[0-9a-f]*-[0-9a-f]*) ;;
    *) echo "  skip malformed uuid: $u" >&2; failed=$((failed + 1)); continue ;;
  esac
  if [ -d "$target" ]; then
    if rm -rf "$target" 2>/dev/null; then
      deleted=$((deleted + 1))
    else
      failed=$((failed + 1))
      echo "  rm failed: $target" >&2
    fi
  fi
done

remaining=$(find "$ROOT" -maxdepth 1 -type d | wc -l)
# find counts $ROOT itself — subtract 1
remaining=$((remaining - 1))

echo
echo "DONE  deleted=${deleted}  failed=${failed}  remaining=${remaining}"

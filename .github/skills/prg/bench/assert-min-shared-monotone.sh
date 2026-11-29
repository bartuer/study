#!/usr/bin/env bash
# assert-min-shared-monotone.sh — raising --min-shared must SHRINK output (6.15).
#
# WHY THIS EXISTS.  `--min-shared N` reads like a filter but does not act
# like one.  In join-candidates.jq the flag only sets `verdict`
# ("candidate" vs "reject"), while the emit arm ships every same-name
# reject unconditionally.  So raising the floor DEMOTES candidates into
# the reject stream instead of dropping them, and the file barely moves:
#
#     N=1   234 693 lines   82 675 418 B   cand 198 697 / rej  35 996
#     N=5   147 036 lines   51 742 296 B   cand  67 272 / rej  79 764
#     N=20  126 130 lines   44 305 446 B   cand      65 / rej 126 065
#
# 200x tighter on candidates, 1.9x smaller on disk.  The DATA is right --
# the 65 match `--all` post-filtered exactly -- only the flag's REACH is
# wrong.
#
# WHAT IS AND IS NOT THE FINDING.  The reject arm is load-bearing (6.0,
# 6.2): a same-name / ZERO-overlap pair is the headline result, the join a
# name-matching agent would confidently have made and gotten wrong.  That
# set is 35 996 and must never shrink with N -- it does not depend on N.
# But at N=20, 90 069 of 126 065 rejects are merely BELOW THE FLOOR. Those
# are not that finding; they are candidates wearing a reject label.
#
# THE ASSERTION -- and why the plan's original one was WRONG.  6.15 asked
# for "bytes decrease monotonically as --min-shared rises", predicting it
# would fail today.  MEASURED: IT ALREADY PASSES (82.6MB > 51.7MB > 44.3MB).
# It passes by ACCIDENT: the $rej selector keeps only same_name rows, so
# demoted rows that are NOT same_name vanish and mask the ones that stay.
# A monotone-only test would therefore have gone green on a broken build.
#
# The property that actually matters is CATEGORICAL, not a size trend:
#   (1) NO FLOOR-DEMOTED ROWS.  Nothing with verdict=="reject" and
#       n_shared>0 may be emitted.  Measured at N=20: 90 069 such rows,
#       30 527 210 B -- rows the caller asked to have filtered out.
#   (2) PRESERVED  the same-name/zero-overlap reject count is IDENTICAL at
#                  every N.  Guards against "fixing" (1) by deleting the
#                  rejects wholesale -- which would pass (1) and destroy
#                  the finding.
#   (3) MONOTONE   kept as a regression guard only.  It passes now and
#                  must not start failing.
#
# USAGE:  assert-min-shared-monotone.sh [case-dir]
set -u

SKILL_DIR="$(cd "$(dirname "$0")/.." && pwd)"
JOIN="$SKILL_DIR/prg-join.sh"
CASE="${1:-/workspace/datasets/microcosmo/crossapp-cases-1224/cases/soc-29-2072.00_task-22878_v2/files}"
[ -d "$CASE" ] || { echo "FATAL: no such case dir: $CASE" >&2; exit 2; }

WORK="$(mktemp -d)"; trap 'rm -rf "$WORK"' EXIT
rc=0
prev_b=""; prev_n=""

for N in 1 5 20; do
  out="$WORK/ms$N.jsonl"
  "$JOIN" candidates "$CASE" --min-shared "$N" > "$out" 2>/dev/null
  b=$(wc -c < "$out" | tr -d ' ')
  l=$(wc -l < "$out" | tr -d ' ')
  # the finding: same-name AND zero shared values
  f=$(jq -c 'select(.verdict=="reject" and .same_name and .n_shared==0)' "$out" | wc -l | tr -d ' ')
  # the defect: rows the floor should have REMOVED but which are emitted
  d=$(jq -c 'select(.verdict=="reject" and .n_shared>0)' "$out" | wc -l | tr -d ' ')
  echo "N=$N  lines=$l  bytes=$b  zero-overlap-rejects=$f  floor-demoted=$d"
  eval "FIND_$N=$f"
  if [ "$d" -eq 0 ]; then
    echo "  PASS no-demoted: floor removed rows instead of relabelling them"
  else
    echo "  FAIL no-demoted: $d rows with verdict=reject AND n_shared>0 emitted"; rc=1
  fi
  if [ -n "$prev_b" ]; then
    if [ "$b" -lt "$prev_b" ]; then
      echo "  PASS monotone: bytes shrank $prev_b -> $b (N=$prev_n -> $N)"
    else
      echo "  FAIL monotone: bytes $prev_b -> $b (N=$prev_n -> $N) did NOT shrink"; rc=1
    fi
  fi
  prev_b="$b"; prev_n="$N"
done

# (2) the finding must be N-invariant
if [ "$FIND_1" = "$FIND_5" ] && [ "$FIND_5" = "$FIND_20" ]; then
  echo "PASS preserved: zero-overlap reject count N-invariant ($FIND_1)"
else
  echo "FAIL preserved: zero-overlap rejects moved: $FIND_1 / $FIND_5 / $FIND_20"; rc=1
fi

[ $rc -eq 0 ] && echo "OK: --min-shared tightens the right set" \
              || echo "FAILED: --min-shared does not shrink output"
exit $rc

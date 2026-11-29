#!/usr/bin/env bash
# skew-scaling.sh — does the sum(postings^2) blowup GROW with corpus size? (6.12)
#
# WHY THIS EXISTS.  6.12 (replace the quadratic pairing with a SPIDER-style
# sort-merge sweep) is deliberately GATED: "MEASURE THE FULL-TREE SKEW
# FIRST; if the blowup stays ~65x and the absolute time stays seconds,
# this item should be CLOSED UNBUILT.  Do not write the sweep before that
# number exists."  This produces that number.
#
# THE QUESTION IS THE DERIVATIVE, NOT THE VALUE.  65x on one case proves
# nothing about whether to build: what matters is whether blowup is
# roughly CONSTANT in corpus size (then sort-merge is a constant-factor
# win and the gate says close it) or GROWS with it (then the quadratic is
# an existential problem at full-tree scale and the sweep must be built).
#
# Emits one row per case, ascending by column count, so the trend is
# readable directly:
#     n_side  n_cols  distinct  sum_p  sum_p2  blowup  ms
# where blowup = sum(postings^2) / sum(postings) -- the ratio of what the
# inverted-index pairing costs to what a sort-merge sweep would cost.
set -u

SKILL_DIR="$(cd "$(dirname "$0")/.." && pwd)"
JOIN="$SKILL_DIR/prg-join.sh"
CASES="${CASES:-/workspace/datasets/microcosmo/crossapp-cases-1224/cases}"
LIST="${1:-}"

printf 'n_side\tn_cols\tdistinct\tsum_p\tsum_p2\tblowup\tms\tcase\n'

emit_one() {
  local f="$1"
  local n_side t0 t1 ms
  n_side=$(find "$f" -maxdepth 1 -type f -name '*.prg.jsonl' \
             ! -name 'join.prg.jsonl' ! -name '*.out.prg.jsonl' | wc -l | tr -d ' ')
  [ "$n_side" -ge 2 ] || return 0
  t0=$(date +%s%N)
  "$JOIN" colvals "$f" > /tmp/skew_cv.$$ 2>/dev/null
  t1=$(date +%s%N)
  ms=$(( (t1 - t0) / 1000000 ))
  # postings per VALUE: how many columns contain it.  sum(p) is the
  # sort-merge cost; sum(p^2) is the pairing cost.
  jq -r ".vals[]? // empty" /tmp/skew_cv.$$ 2>/dev/null | sort | uniq -c \
  | awk -v ns="$n_side" -v ms="$ms" -v f="$f" '
      { d++; p+=$1; p2+=$1*$1 }
      END {
        if (d==0) exit
        printf "%d\t%d\t%d\t%d\t%d\t%.1f\t%d\t%s\n", ns, ncol, d, p, p2, (p?p2/p:0), ms, f
      }' ncol="$(wc -l < /tmp/skew_cv.$$ | tr -d ' ')"
  rm -f /tmp/skew_cv.$$
}

if [ -n "$LIST" ] && [ -f "$LIST" ]; then
  cut -d'|' -f2 "$LIST" | while read -r f; do emit_one "$f"; done
else
  ls -d "$CASES"/*/ 2>/dev/null | while read -r c; do emit_one "$c/files"; done
fi

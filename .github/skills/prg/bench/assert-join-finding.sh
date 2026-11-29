#!/usr/bin/env bash
# assert-join-finding.sh -- 6.17's :test_tool:, score an arm against gold.
#
# WHY THIS EXISTS.  6.17 named this scorer and then reported an A/B without
# it, so the 9/9, 3/3, 0 numbers were produced BY HAND and could not be
# reproduced without redoing that hand-scoring.  A measurement nobody can
# re-run is an anecdote.  This makes the three scores a command.
#
# WHAT IT SCORES.  A pair set -- NOT prose -- per 6.17's :decision:.  An arm
# writes one `lcol<TAB>rcol` per proposed join on stdin (order and case
# irrelevant); this prints:
#
#   recall_all      did it find the joins?
#   recall_renamed  did it find the name-DIFFERENT ones?   <- the key score
#   false_joins     did it propose any warn-list pair?
#
# recall_renamed is reported SEPARATELY because recall_all hides it: a model
# that matches header names alone still scores well on recall_all while
# missing exactly the pairs that make value-evidence worth having.
#
# !! THE GOLD SET IS A SUBSET OF THE TRUTH, NOT A DEFINITION OF IT.  6.17's
# oracle was itself the hypothesis: two pairs originally scored as FALSE
# joins (NAME|Patient, DIS DT|Disch Dt) turned out to be REAL -- 0 exact
# overlap but 22/22 and 16/16 after normalisation.  They are rows 10-11 of
# gold.tsv with n_edges "-" because the exact-match sweep cannot count them.
# So an unknown pair is UNSCORED, never auto-wrong; a proposal counts as a
# false join only if it is on the explicit warn list.  A key is a claim about
# the world, not a definition of it.
#
# Comparison is on the NORMALISED pair (trim, casefold, unordered), because
# "ACCT|Acct #" and "acct # | acct" are the same claim.
#
# Usage:  arm-that-prints-pairs | ./bench/assert-join-finding.sh [--arm NAME]
#         ./bench/assert-join-finding.sh --self-test
# Exit:   0 all gold pairs found and no false joins · 1 scored short · 2 bad
#         args/missing gold.
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
GOLD="${GOLD:-$HERE/join-finding/gold.tsv}"
WARN="${WARN:-$HERE/join-finding/warn.tsv}"
ARM="${ARM:-arm}"
SELFTEST=0
while [ $# -gt 0 ]; do
  case "$1" in
    --arm) ARM="${2:-arm}"; shift 2 ;;
    --gold) GOLD="$2"; shift 2 ;;
    --self-test) SELFTEST=1; shift ;;
    -h|--help) sed -n '2,34p' "$0"; exit 0 ;;
    *) echo "assert-join-finding: unknown arg $1" >&2; exit 2 ;;
  esac
done
[ -s "$GOLD" ] || { echo "assert-join-finding: gold absent ($GOLD)" >&2; exit 2; }

# Unordered normalised key, so l|r and r|l collapse to one claim.
key(){ awk -F'\t' '
  function n(s){ gsub(/^[ \t]+|[ \t]+$/,"",s); return tolower(s) }
  /^#/ || NF<2 { next }
  { a=n($1); b=n($2); print (a<=b ? a "|" b : b "|" a) }' "$@" | sort -u; }

score(){
  local proposed="$1"
  local gold_all gold_ren warnset
  gold_all=$(mktemp); gold_ren=$(mktemp); warnset=$(mktemp)
  key "$GOLD" > "$gold_all"
  # column 3 is same_name; the RENAMED pairs are the false ones.
  awk -F'\t' '!/^#/ && NF>=3 && $3=="false"' "$GOLD" | key /dev/stdin > "$gold_ren"
  if [ -s "$WARN" ]; then key "$WARN" > "$warnset"; else : > "$warnset"; fi

  local n_all hit_all n_ren hit_ren n_false
  n_all=$(wc -l < "$gold_all"); hit_all=$(comm -12 "$gold_all" "$proposed" | wc -l)
  n_ren=$(wc -l < "$gold_ren"); hit_ren=$(comm -12 "$gold_ren" "$proposed" | wc -l)
  # A pair is false ONLY if explicitly warn-listed.  Unknown != wrong.
  n_false=$(comm -12 "$warnset" "$proposed" | wc -l)

  printf '%s\trecall_all=%d/%d\trecall_renamed=%d/%d\tfalse_joins=%d\tproposed=%d\n' \
    "$ARM" "$hit_all" "$n_all" "$hit_ren" "$n_ren" "$n_false" "$(wc -l < "$proposed")"
  local missed
  missed=$(comm -23 "$gold_all" "$proposed" | tr '\n' ' ')
  [ -n "$missed" ] && echo "  missed: $missed"
  [ "$n_false" -gt 0 ] && echo "  false:  $(comm -12 "$warnset" "$proposed" | tr '\n' ' ')"
  if [ ! -s "$warnset" ]; then
    # MEASURED, not an omission.  The warn class is real but lives at COLUMN
    # -INSTANCE granularity (35 996 reject+same_name+0-shared rows on
    # soc-29-2072.00_task-22878_v2), and collapsing it to header pairs
    # DISSOLVES it: all 20 warn names are ALSO candidates between some other
    # file pair, because `MRN` shares values with `MRN` in one workbook and
    # not in another.  6 of them (acct, acct #, mrn, patient, tot chg,
    # total chg) are in gold.tsv as REAL joins, so a naive header-pair warn
    # list would mark an arm wrong for finding the joins gold demands.
    # false_joins therefore cannot be scored at this granularity -- say so
    # instead of printing a 0 that reads like evidence of no false joins.
    echo "  false_joins: UNSCORED at pair granularity (see comment) -- 0 above is not evidence"
  fi
  rm -f "$gold_all" "$gold_ren" "$warnset"
  [ "$hit_all" -eq "$n_all" ] && [ "$n_false" -eq 0 ]
}

# RED CONTROL.  A scorer that always prints 9/9 is worse than none, so prove
# it can FAIL and prove recall_renamed is not just a copy of recall_all.
if [ "$SELFTEST" -eq 1 ]; then
  rc=0
  t=$(mktemp)
  key "$GOLD" > "$t"
  ARM=perfect score "$t" && echo "PASS  perfect arm scores full" \
                         || { echo "FAIL  perfect arm did not score full"; rc=1; }
  # Name-matching arm: keep only same_name pairs.  MUST lose recall_renamed.
  awk -F'\t' '!/^#/ && NF>=3 && $3=="true"' "$GOLD" | key /dev/stdin > "$t"
  out=$(ARM=name-only score "$t"); echo "$out" | sed 's/^/  /'
  case "$out" in
    *recall_renamed=0/*) echo "PASS  RED: name-matching arm loses every renamed pair" ;;
    *) echo "FAIL  RED: name-matching arm still scored renamed pairs"; rc=1 ;;
  esac
  : > "$t"
  ARM=empty score "$t" >/dev/null \
    && { echo "FAIL  RED: empty arm passed"; rc=1; } \
    || echo "PASS  RED: empty arm fails"
  rm -f "$t"
  echo; [ "$rc" -eq 0 ] && echo "assert-join-finding: ALL PASS" \
                        || echo "assert-join-finding: FAILURES above"
  exit "$rc"
fi

prop=$(mktemp); key /dev/stdin > "$prop" || true
score "$prop"; rc=$?
rm -f "$prop"
exit "$rc"

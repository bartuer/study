#!/usr/bin/env bash
# assert-sweep-parity.sh — the sort-merge sweep must be an OPTIMISATION,
# not a heuristic (6.12).
#
# THE CONTRACT.  6.12's :decision: draws the line explicitly: capping
# postings buys speed by DISCARDING evidence, sort-merge buys it by NOT
# SQUARING evidence, and "the output is IDENTICAL".  So the only
# acceptance criterion is byte-identity against the pre-change lens at
# every n_shared floor -- a faster run that changes one row is a FAILED
# run, because this plan's named failure mode is silent-but-plausible
# output.
#
# 6.19: WHAT "IDENTICAL" HAD TO BECOME, AND WHY IT IS NOT A WEAKENING.
# The normalised-overlap fix makes the lens strictly ADDITIVE: it emits a
# third verdict, "weak", for pairs that share no EXACT value and were
# previously never ENUMERATED at all (not rejected -- absent).  A literal
# `cmp` therefore fails on a change that cannot, by construction, alter a
# single pre-existing row.
#
# The naive repair -- relax to "old is a subset of new" -- would be a real
# weakening, because it also passes a lens that CORRUPTS an old row and
# re-adds a corrected copy.  So the assertion is split into the two halves
# the original `cmp` was conflating, and BOTH must hold:
#
#   LOST     every old row still appears, byte-identical after the two
#            new keys are stripped.  MUST be 0.  This is the whole of the
#            original contract: no pre-existing row may move.
#   GAINED   new rows are allowed, but ONLY verdict=="weak".  A new
#            "candidate" or "reject" row means the sweep changed what it
#            counts as exact overlap, which is the heuristic drift 6.12
#            banned.  MUST be 0 for the non-weak classes.
#
# Net: strictly stronger than `cmp` on the classes cmp covered, and it
# additionally pins the shape of what may be added.  A lens that quietly
# promoted a weak pair to "candidate" fails the GAINED arm.
#
# WHY A REFERENCE FILE AND NOT A SECOND IMPLEMENTATION.  Parity is
# checked against output captured from the PREVIOUS committed lens
# (git show HEAD:...), so the test compares against what shipped rather
# than against a reimplementation that could share my mistake.
#
# RED CONTROL.  A parity test that cannot fail proves nothing -- this
# segment already produced two green-on-broken tests (6.13's model-only
# arm, 6.15's monotone criterion).  Arm R deliberately perturbs the
# sweep counter and asserts the diff FIRES.
set -u
SKILL_DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$SKILL_DIR" || exit 2
CASE="${CASE:-/workspace/datasets/microcosmo/crossapp-cases-1224/cases/soc-29-2072.00_task-22878_v2/files}"
CV="${CV:-/tmp/parity_cv.jsonl}"
JQF=jq/join-candidates.jq
OLD=/tmp/parity_old.jq
rc=0

[ -s "$CV" ] || ./prg-join.sh colvals "$CASE" > "$CV" 2>/dev/null
echo "colvals rows: $(wc -l < "$CV")"

# the lens as it shipped before this change
# OLD_LENS=<file> overrides (70/A1: proves parity against the ssg fork's lens
# while the merge is uncommitted and HEAD still holds the pre-merge lens).
if [ -n "${OLD_LENS:-}" ]; then cp "$OLD_LENS" "$OLD" || exit 2
else git show HEAD:.github/skills/prg/jq/join-candidates.jq > "$OLD" 2>/dev/null \
  || { echo "FATAL: cannot read baseline lens from HEAD"; exit 2; }; fi

run() {  # run <jqfile> <minshared> <out>
  jq -s -c -f "$1" --arg minshared "$2" --arg top 0 "$CV" 2>/dev/null \
  | sort > "$3"
}

# Strip the keys the fix ADDED, so an old row and its new counterpart are
# comparable byte-for-byte.  Only these two keys may be absent from the
# baseline; anything else differing is a genuine parity break.
strip() { jq -c 'del(.n_shared_norm, .norm_rule)' "$1" | sort; }

for N in 1 5 20; do
  run "$OLD"  "$N" "/tmp/parity_old_$N.jsonl"
  t0=$(date +%s%N); run "$JQF" "$N" "/tmp/parity_new_$N.jsonl"; t1=$(date +%s%N)
  o=$(wc -l < "/tmp/parity_old_$N.jsonl"); n=$(wc -l < "/tmp/parity_new_$N.jsonl")

  strip "/tmp/parity_old_$N.jsonl" > "/tmp/parity_oldS_$N.jsonl"
  strip "/tmp/parity_new_$N.jsonl" > "/tmp/parity_newS_$N.jsonl"

  # LOST: old rows absent from new (after stripping the added keys).
  lost=$(comm -23 "/tmp/parity_oldS_$N.jsonl" "/tmp/parity_newS_$N.jsonl" | wc -l)
  # GAINED, split by verdict: only "weak" may appear.
  comm -13 "/tmp/parity_oldS_$N.jsonl" "/tmp/parity_newS_$N.jsonl" > "/tmp/parity_gain_$N.jsonl"
  gain=$(wc -l < "/tmp/parity_gain_$N.jsonl")
  badgain=$(jq -c 'select(.verdict != "weak")' "/tmp/parity_gain_$N.jsonl" | wc -l)

  if [ "$lost" -eq 0 ] && [ "$badgain" -eq 0 ]; then
    echo "PASS  min-shared=$N  LOST=0  gained=$gain (all weak)  ($n rows, new $(( (t1-t0)/1000000 )) ms)"
  else
    echo "FAIL  min-shared=$N  old=$o new=$n  LOST=$lost  non-weak-gained=$badgain"
    [ "$lost" -gt 0 ] && { echo "  first lost row:";
      comm -23 "/tmp/parity_oldS_$N.jsonl" "/tmp/parity_newS_$N.jsonl" | head -1; }
    [ "$badgain" -gt 0 ] && { echo "  first non-weak gained row:";
      jq -c 'select(.verdict != "weak")' "/tmp/parity_gain_$N.jsonl" | head -1; }
    rc=1
  fi
done

# ---- RED CONTROL -------------------------------------------------------
# Off-by-one the co-occurrence counter.  Every n_shared shifts, so a
# working comparison MUST report a difference here.
#
# THE SABOTAGE MUST BE PROVEN TO APPLY.  This sed used to target
# `(.; .[$k] += 1)`; 6.18's P4 rewrite deleted that line, so the sed
# became a no-op and the arm compared the lens against ITSELF -- a red
# control that can no longer sabotage is exactly the green-on-broken
# test this file was written to catch, one level up.  It is caught here
# only because it happened to fail loudly.  So: assert the perturbed
# file actually DIFFERS from the lens before trusting the arm.
sed 's/n: length/n: (length + 1)/' "$JQF" > /tmp/parity_sab.jq
if cmp -s "$JQF" /tmp/parity_sab.jq; then
  echo "FAIL  RED CONTROL is a no-op -- the sabotage pattern no longer"
  echo "      matches $JQF, so this arm proves nothing.  Fix the sed."
  echo "verdict: FAILURES"
  exit 1
fi
# 6.19: COMPARE THE SABOTAGE AGAINST THE *NEW* LENS, NOT THE OLD ONE.
# This arm used to cmp the sabotaged output against /tmp/parity_old_1.jsonl.
# Once the lens became additive, that comparison differs whether or not the
# sabotage did anything -- the added weak rows alone guarantee a diff, so
# the arm would print PASS while proving nothing.  That is precisely the
# green-on-broken failure this file's own header warns about, and it would
# have been introduced BY the fix that made the header's warning true.
# The sabotage must be measured against the unsabotaged NEW lens.
run /tmp/parity_sab.jq 1 /tmp/parity_sab.jsonl
if cmp -s "/tmp/parity_new_1.jsonl" /tmp/parity_sab.jsonl; then
  echo "FAIL  RED CONTROL did not fire -- this test cannot detect a wrong sweep"
  rc=1
else
  echo "PASS  RED CONTROL fired (sabotaged counter differs from the new lens)"
fi

# ---- RED CONTROL 2: the LOST arm must be able to fail -------------------
# The LOST=0 assertion is the load-bearing half (it carries the whole of
# the original byte-identity contract).  Prove it can fire: drop one old
# row from the new stream and confirm LOST becomes non-zero.
head -1 "/tmp/parity_oldS_1.jsonl" > /tmp/parity_drop.jsonl
grep -Fxv -f /tmp/parity_drop.jsonl "/tmp/parity_newS_1.jsonl" > /tmp/parity_newS_drop.jsonl
lost_sab=$(comm -23 "/tmp/parity_oldS_1.jsonl" /tmp/parity_newS_drop.jsonl | wc -l)
if [ "$lost_sab" -gt 0 ]; then
  echo "PASS  RED CONTROL 2 fired (dropping an old row is detected, LOST=$lost_sab)"
else
  echo "FAIL  RED CONTROL 2 did not fire -- the LOST arm cannot detect a dropped row"
  rc=1
fi

echo "verdict: $([ $rc -eq 0 ] && echo ALL-PASS || echo FAILURES)"
exit $rc

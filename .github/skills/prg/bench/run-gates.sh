#!/usr/bin/env bash
# run-gates.sh -- 264/1.1.  Run every prg gate that emits a VERDICT and exit
# non-zero if any of them fails.
#
# SCOPE (264/1.1 :scope:).  The pass/fail family only: assert-*.sh plus
# case-bench.sh and chain-bench.sh.  The SCORING benches are deliberately
# excluded -- prg-bench.sh, corpus-bench.sh, skew-*.sh, idx-bench.sh,
# minidx-bench.sh, join-rank-bench.sh, parse-ab.sh, jail-bench.sh emit
# MEASUREMENTS, not verdicts, and some call a model.  A gate that needs an
# API key is a gate that gets disabled, and a "failure" that is really a
# slow quarter-second is a gate nobody believes twice.
#
# WHY A MANUAL COMMAND AND NOT A HOOK (264/1.4).  A pre-commit hook is a
# commitment about how every future commit behaves; 264/1.4 warns that a
# slow hook "gets deleted within a day, and then the gate is worse than
# none because it looks present."  This repo has no CI at all, so a
# workflow would be new machinery for a missing-aggregation problem.
# kiss: manual command; upgrade to a hook when it runs green in under ~5s
# and someone has actually run it a week running.
#
# THE PIPE TRAP, which this script exists partly to avoid.  `run-gates.sh |
# tail` reports TAIL's status, so a RED gate reads as green.  That bug has
# already produced one false green here (261 §6.24).  Run this unpiped, or
# read ${PIPESTATUS[0]}.  This script never pipes a gate itself: each one
# runs with its output going to a log file by redirection, and $? is read
# immediately, before any other command can clobber it.
#
# usage:  bash run-gates.sh [-v] [-l]
#   -v  stream each gate's output instead of capturing it
#   -l  list the gates that would run, and exit
set -uo pipefail          # NOT -e: a failing gate must be RECORDED, not fatal

cd "$(dirname "$0")" || exit 2

VERBOSE=0
LIST=0
while [ $# -gt 0 ]; do
  case "$1" in
    -v) VERBOSE=1 ;;
    -l) LIST=1 ;;
    -h|--help) sed -n '1,30p' "$0"; exit 0 ;;
    *) echo "run-gates.sh: unknown option $1" >&2; exit 2 ;;
  esac
  shift
done

# The gate list is DISCOVERED, not hard-coded, so a newly added assert-*.sh
# is picked up without editing this file -- 264/1.3 notes that 17 benches
# had been sitting uncalled, which is exactly what a hard-coded list causes.
# case-bench/chain-bench are named explicitly because they do not match the
# assert-* convention.
GATES=()
for g in assert-*.sh; do
  [ -e "$g" ] || continue
  GATES+=("$g")
done
for g in case-bench.sh chain-bench.sh; do
  [ -e "$g" ] && GATES+=("$g")
done

# assert-join-finding.sh is a SCORER, not a gate: given an arm on stdin it
# prints recall numbers and exits 0 regardless.  Its --self-test IS a
# verdict, so that is the form we run.
declare -A ARGS=( [assert-join-finding.sh]="--self-test" )

if [ "$LIST" = 1 ]; then
  for g in "${GATES[@]}"; do echo "$g ${ARGS[$g]:-}"; done
  exit 0
fi

LOGDIR="${TMPDIR:-/tmp}/prg-gates.$$"
mkdir -p "$LOGDIR" || exit 2

pass=0; fail=0; failed=()
printf '%-32s %-6s %8s\n' GATE VERDICT MS
printf '%s\n' "----------------------------------------------------"

for g in "${GATES[@]}"; do
  log="$LOGDIR/${g%.sh}.log"
  t0=$(date +%s%3N)
  if [ "$VERBOSE" = 1 ]; then
    bash "$g" ${ARGS[$g]:-}
    rc=$?
  else
    bash "$g" ${ARGS[$g]:-} >"$log" 2>&1
    rc=$?
  fi
  t1=$(date +%s%3N)
  if [ "$rc" = 0 ]; then
    verdict=PASS; pass=$((pass+1))
  else
    verdict="FAIL"; fail=$((fail+1)); failed+=("$g rc=$rc $log")
  fi
  printf '%-32s %-6s %8s\n' "$g" "$verdict" "$((t1-t0))"
done

printf '%s\n' "----------------------------------------------------"
echo "gates=${#GATES[@]} pass=$pass fail=$fail"

if [ "$fail" != 0 ]; then
  echo
  echo "FAILED:"
  for f in "${failed[@]}"; do echo "  $f"; done
  [ "$VERBOSE" = 1 ] || echo "(logs in $LOGDIR; re-run with -v to stream)"
  exit 1
fi

# Only remove the logs on a clean run -- on failure they are the evidence.
rm -rf "$LOGDIR"
echo "ALL GATES PASS"
exit 0

#!/usr/bin/env bash
# distill.sh — harvest REACH PROFILES from solve sessions / wpx run logs and
# emit merged candidates with evidence.  Plan 257 G3 (3.1 + 3.2).
#
# WHAT IT IS.  The mechanical half of the `postmortem` prompt: it does the
# counting, so the model does the judging.  It answers "what did the teacher
# actually reach for, and how often, and where is the proof" — deterministic,
# parallel, and cheap.  It does NOT decide what a finding means.
#
# THE ONE RULE THAT SHAPES THE CODE (257 G3 3.2): the join must be
# DETERMINISTIC AND MERGING.  If two workers surface the same pattern it
# becomes ONE candidate carrying n=2, never two lines that a reader scans as
# independent corroboration.  Double-counting is how a fan-out manufactures
# confidence it has not earned.  Hence: workers write one file per unit, the
# join sorts by KEY (never by arrival), and evidence accumulates into a list.
#
# Verbs:
#   distill.sh reach   <events.jsonl|dir>...   per-unit reach profile
#   distill.sh merge   <profile.json>...       deterministic merge -> candidates
#   distill.sh diff    <case-dir> <wpx-case-dir> reach diff: teacher vs candidate
#   distill.sh run     [-j N] <unit>...        reach (parallel) + merge
#
# Exit: 0 ok · 2 bad usage · 3 no units resolved.
set -uo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REACH_LENS="$HERE/jq/session-reach.jq"
REACH_PY="$HERE/reach_profile.py"
MERGE_PY="$HERE/merge_candidates.py"

die() { echo "distill: $*" >&2; exit "${2:-2}"; }
[ -f "$REACH_LENS" ] || die "missing lens: $REACH_LENS" 2
[ -f "$REACH_PY" ]   || die "missing helper: $REACH_PY" 2
[ -f "$MERGE_PY" ]  || die "missing helper: $MERGE_PY" 2

# Resolve a unit argument to an events.jsonl path.
#   - a file            -> itself
#   - a session dir     -> <dir>/events.jsonl
#   - a bare session id -> ~/.copilot/session-state/<id>/events.jsonl
resolve_unit() {
  local u="$1"
  if [ -f "$u" ]; then echo "$u"; return 0; fi
  if [ -f "$u/events.jsonl" ]; then echo "$u/events.jsonl"; return 0; fi
  local s="$HOME/.copilot/session-state/$u/events.jsonl"
  if [ -f "$s" ]; then echo "$s"; return 0; fi
  return 1
}

unit_id() {   # stable identity for evidence + for the merge key
  local p; p="$(readlink -f "$1")"
  local d; d="$(basename "$(dirname "$p")")"
  echo "${d:-$(basename "$p")}"
}

# ---- reach: one unit -> a profile on stdout -------------------------------
# Counts the SUBCOMMAND-level verb (prg-case.sh ls), because that is the
# granularity move 3 of the precedent operates at: "42 silo vs 18 raw rg" is
# a statement about verbs, not about scripts.
do_reach() {
  local ev="$1" id; id="$(unit_id "$ev")"
  jq -c -f "$REACH_LENS" "$ev" 2>/dev/null | python3 "$REACH_PY" "$id" "$ev"
}

# ---- merge: N profiles -> candidate list ----------------------------------
# Merging is a pure function of the SET of profiles, never of their order or
# of how many workers produced them.
do_merge() {
  python3 "$MERGE_PY" "$@"
}

# ---- run: parallel reach + merge ------------------------------------------
do_run() {
  local jobs=4
  if [ "${1:-}" = "-j" ]; then jobs="${2:-4}"; shift 2; fi
  [ "$#" -ge 1 ] || die "run needs at least one unit" 2

  local tmp; tmp="$(mktemp -d)"; trap 'rm -rf "$tmp"' RETURN
  local -a evs=() ; local u ev
  for u in "$@"; do
    if ev="$(resolve_unit "$u")"; then evs+=("$ev")
    else echo "distill: cannot resolve unit: $u" >&2; fi
  done
  [ "${#evs[@]}" -ge 1 ] || die "no units resolved" 3

  # Fan out, capped.  Each worker writes its OWN file named by a zero-padded
  # index, so the merge input list is sorted by construction and completion
  # ORDER cannot leak into the output.
  local i=0 running=0
  for ev in "${evs[@]}"; do
    printf -v idx '%04d' "$i"
    do_reach "$ev" > "$tmp/$idx.json" &
    i=$((i + 1)); running=$((running + 1))
    if [ "$running" -ge "$jobs" ]; then wait -n 2>/dev/null || wait; running=$((running - 1)); fi
  done
  wait

  # Drop empties (a failed worker must not silently become a 0-count witness)
  local -a good=()
  for f in "$tmp"/*.json; do [ -s "$f" ] && good+=("$f"); done
  [ "${#good[@]}" -ge 1 ] || die "all workers produced empty profiles" 3
  do_merge "${good[@]}"
}

case "${1:-}" in
  reach) shift; [ "$#" -ge 1 ] || die "reach needs a unit"
         for u in "$@"; do ev="$(resolve_unit "$u")" || die "cannot resolve: $u" 3
                           do_reach "$ev"; done ;;
  merge) shift; [ "$#" -ge 1 ] || die "merge needs profiles"; do_merge "$@" ;;
  diff)  shift; [ "$#" -eq 2 ] || die "diff needs <case-dir> <wpx-case-dir>"
         python3 "$HERE/reach_diff.py" "$1" "$2" ;;
  run)   shift; do_run "$@" ;;
  *)     sed -n '1,20p' "${BASH_SOURCE[0]}" >&2; exit 2 ;;
esac

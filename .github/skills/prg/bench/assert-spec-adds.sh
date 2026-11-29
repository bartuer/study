#!/usr/bin/env bash
# assert-spec-adds.sh -- plan 117 S.2 (model-free, seconds).  The clean spec only ADDS to the ask input:
#   1. per saved KEEP leg (a dir holding prg/files-*/{join.prg.jsonl,schema.prg.json,plan-cache/*/plan.json} and
#      the spec, <leg>/prg/files-*/clean.prg.json .spec or SPEC_DIRS=d1:d2 with <case>.clean.spec.json): the spec-on graph candidates
#      (graph-partner.jq | spec-gcand.jq, the exact prg-ask path) contain every spec-off candidate, and every spec k
#      table that joins a plan table is a candidate;
#   2. the spec planner hint (jq/spec-hint.jq) never says "only" (117 S.1 spec-prune: "only these" -> on=[]);
#   3. --head CORPUS PLAN Q: spec OFF (PRG_ASK_NO_SPEC=1) answer.json of this tree == that of git HEAD, byte for
#      byte after dropping run paths/timing (the spec code path is the only change).
# usage: assert-spec-adds.sh [--head CORPUS PLAN Q] LEG...      out: one "PASS|FAIL leg ..." line each + a total.
set -uo pipefail
export LC_ALL=C
HERE="$(cd "$(dirname "$0")/.." && pwd)"
HEADARGS=()
[ "${1:-}" = --head ] && { HEADARGS=("$2" "$3" "$4"); shift 4; }
fail=0; n=0; W=$(mktemp -d); trap 'rm -rf "$W"' EXIT
for L in "$@"; do
  P=""; for d in "$L"/prg/files-*; do [ -d "$d" ] && P="$d"; done
  PL=$(ls "$P"/plan-cache/*/plan.json 2>/dev/null | head -1)
  SP=$(jq -r '.spec // empty' "$P/clean.prg.json" 2>/dev/null)
  if [ ! -s "$SP" ]; then   # KEEP copied off the bench box: SPEC_DIRS=d1:d2 holding <case>.clean.spec.json
    c=$(basename "$L"); c=${c#S*__}; IFS=: read -ra SD <<<"${SPEC_DIRS:-}"
    for d in "${SD[@]}"; do [ -s "$d/$c.clean.spec.json" ] && SP="$d/$c.clean.spec.json"; done
  fi
  [ -n "$P" ] && [ -s "$P/join.prg.jsonl" ] && [ -n "$PL" ] && [ -s "$SP" ] || { echo "SKIP $L (no join/plan/spec)"; continue; }
  n=$((n+1))
  jq -c '.tables[].columns[]? |= (if .fk then .fk |= .[:3] else . end)' "$P/schema.prg.json" > "$W/s"
  jq -sc --slurpfile S "$W/s" --slurpfile M "$PL" --arg k 8 -f "$HERE/jq/graph-partner.jq" "$P/join.prg.jsonl" > "$W/off" || : > "$W/off"
  jq -sc --slurpfile S "$W/s" --slurpfile M "$PL" --slurpfile C "$SP" -f "$HERE/jq/spec-gcand.jq" "$W/off" > "$W/on" || { echo "FAIL $L spec-gcand.jq error"; fail=$((fail+1)); continue; }
  miss=$(jq -sr --slurpfile on "$W/on" '[.[]|.table] - [$on[]|.table] | join(",")' "$W/off")
  # k tables that join a plan table (either side) must be candidates unless they are a plan file already
  kmiss=$(jq -nr --slurpfile S "$W/s" --slurpfile M "$PL" --slurpfile C "$SP" --slurpfile on "$W/on" '
    ($S[0].tables|map(select(.sqlname))|map({key:.sqlname,value:.file})|from_entries) as $F
    | [$M[0].tables[].table] as $pt | ([$pt[]|$F[.]|select(.)]|unique) as $pf
    | [($C[0].k//[])[] | [.[0],.[1]|split(".")[0]] | select(any(.[]; IN($pt[]))) | .[] | select(IN($pt[])|not)
       | select($F[.] and ($F[.]|IN($pf[])|not))] | unique - [$on[]|.table] | join(",")')
  hint=$(jq -r -f "$HERE/jq/spec-hint.jq" "$SP")
  if [ -n "$miss" ] || [ -n "$kmiss" ] || grep -qi 'only these\|\bonly\b' <<<"$hint"; then
    echo "FAIL $L off=$(wc -l <"$W/off") on=$(wc -l <"$W/on") dropped=[$miss] k-missing=[$kmiss] hint-only=$(grep -ci 'only' <<<"$hint")"; fail=$((fail+1))
  else
    echo "PASS $L off=$(wc -l <"$W/off") on=$(wc -l <"$W/on") added=$(( $(wc -l <"$W/on") - $(wc -l <"$W/off") ))"
  fi
done
if [ ${#HEADARGS[@]} -eq 3 ]; then
  n=$((n+1)); R="$(git -C "$HERE" rev-parse --show-toplevel)"; git -C "$R" worktree add -q --detach "$W/head" HEAD 2>/dev/null
  norm() { jq -S 'del(.timing_ms, .artifacts_dir, .ask_dir, .session_dir) | walk(if type=="string" then gsub("/[^ \"]*/ask/[^/ \"]+";"ASK") else . end)' "$1"; }
  for t in head work; do
    h="$HERE"; [ $t = head ] && h="$W/head/.github/skills/prg"
    a=$(PRG_ASK_NO_SPEC=1 PRG_ASK_NO_MODEL=1 PRG_ASK_PLAN="${HEADARGS[1]}" "$h/prg-ask.sh" "${HEADARGS[0]}" "${HEADARGS[2]}" 2>/dev/null | jq -r .ask_dir)
    norm "$a/answer.json" > "$W/$t.json"
  done
  git -C "$R" worktree remove --force "$W/head" 2>/dev/null
  if cmp -s "$W/head.json" "$W/work.json" && [ -s "$W/work.json" ]; then echo "PASS spec-off == HEAD ($(wc -c <"$W/work.json") B answer.json)"
  else echo "FAIL spec-off != HEAD"; diff <(head -c 2000 "$W/head.json") <(head -c 2000 "$W/work.json") | head; fail=$((fail+1)); fi
fi
echo "assert-spec-adds: $((n-fail))/$n PASS"
[ $fail -eq 0 ]

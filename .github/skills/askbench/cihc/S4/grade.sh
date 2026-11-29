#!/usr/bin/env bash
# plan 79 S4: gold self-check -- every S4/<case>/gold.json, replayed as an answer
# (cells = its addr[]), must grade PASS with recall 1 under askbench grade-l2.sh
# (the jgold challenge grader; no new grader).  Writes only to a mktemp dir.
# usage: grade.sh   -> one line per case, then "S4 gold: P/N PASS"; exit 0 iff all PASS
set -uo pipefail
H="$(cd "$(dirname "$0")" && pwd)"; AB="$H/../.."
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
. "$AB/lib.sh"; cd "$T"  # ab_case: short id, never the S4/<case> dir
export ASKBENCH_OUT="$T/out" ASKBENCH_RUN="$T/run"; mkdir -p "$ASKBENCH_OUT" "$ASKBENCH_RUN"
for c in "$H"/*/case.json; do
  jq -c --arg g "$(dirname "$c")/gold.json" --arg id "$(ab_id "$(jq -r .case "$c")")" '{id:$id, case:.case, qid:.qid, query:.query, fids:[.qid],
    challenge:true, join:{files:.files, sql:.sql, jgold:$g, class:.class}}' "$c"
done > "$ASKBENCH_OUT/questions.jsonl"
n=0 p=0
for c in "$H"/*/case.json; do
  d=$(dirname "$c"); id=$(ab_id "$(jq -r .case "$c")"); q=$(jq -r .qid "$c")
  jq '{cells:[.[].addr[]]}' "$d/gold.json" > "$T/$id.answer.json"
  r=$(bash "$AB/grade-l2.sh" "$T/$id.answer.json" "$id" "$q" 2>&1 | jq -c '{verdict,recall,why}' 2>/dev/null)
  n=$((n+1)); grep -q '"verdict":"PASS"' <<<"$r" && p=$((p+1))
  echo "$id $r"
done
echo "S4 gold: $p/$n PASS"
[ "$p" -eq "$n" ] && [ "$n" -gt 0 ]

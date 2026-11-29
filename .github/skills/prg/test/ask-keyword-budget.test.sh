#!/usr/bin/env bash
# 81/C.4 gate: the keyword path (PRG_ASK_NO_MODEL=1, no PRG_ASK_PLAN) never returns whole tables
# over PRG_ASK_BUDGET: schema + counts + top rows per table, truncated:true, hint "send PRG_ASK_PLAN".
#  T1 cihc-24 keyword arm (sql-score.py --all --arm keyword --fresh): max_bytes <= PRG_ASK_BUDGET (80000)
#  T2 S3-7371 (64 MB before C.4): meta.truncated, hint names PRG_ASK_PLAN, every cut SQL carries
#     truncated:true + rows_total > rows_returned, the 53568-row csv picks are LIMIT-capped (cap).  119 E: 84 L.5 pin
#     keeps only the Q-named HRW_10min_202408 (>=1 hrw pick, fit fired by cap not bytes); cells may ride as groups
#  T3 CIH-04 (26 KB, under budget): untouched -- no meta (93/C.1: only bigtable:0; 125 E.1 report/fill_rule annotations allowed)/hint, no truncated SQL, recall 1.0
#  T4 jq/ask-fit.jq alone: an under-budget uncapped answer is returned byte-identical
# PRG_ASK_C4_CASES=ID,.. limits T1 to those cases (quick run); default all 24.
set -u
HERE="$(cd "$(dirname "$0")/.." && pwd)"; ROOT="$(cd "$HERE/../../.." && pwd)"
SS="$ROOT/.github/skills/askbench/cihc/sql-score.py"
F="${S3_7371_DIR:-/workspace/datasets/microcosmo/crossapp-cases-1224/cases/soc-15-2021.00_task-7371_v2/files}"
[ -d "$F" ] || { echo "SKIP: corpus dir $F missing"; exit 2; }
BUDGET="${PRG_ASK_BUDGET:-80000}"
T="$(mktemp -d "${TMPDIR:-/workspace}/.c4.XXXXXX")"; trap 'rm -rf "$T"' EXIT
pass=0; fail=0
ok() { local n="$1"; shift; if "$@" >/dev/null 2>&1; then echo "PASS $n"; pass=$((pass+1)); else echo "FAIL $n"; fail=$((fail+1)); fi; }

s=$(date +%s)
SQL_SCORE_OUT="$T" PRG_ASK_BUDGET="$BUDGET" python3 "$SS" --all --arm keyword --fresh \
  ${PRG_ASK_C4_CASES:+--case "$PRG_ASK_C4_CASES"} > "$T/score.jsonl" 2> "$T/score.err"
tail -1 "$T/score.jsonl"; echo "  keyword arm: $(( $(date +%s) - s )) s"
ok T1.n24    jq -se --argjson n "$(tr , '\n' <<<"${PRG_ASK_C4_CASES:-}" | grep -c . || true)" \
  'last|.summary==1 and .n==(if $n>0 then $n else 24 end)' "$T/score.jsonl"
ok T1.budget jq -se --argjson b "$BUDGET" 'last|.max_bytes <= $b' "$T/score.jsonl"

A="$T/keyword/S3-7371-wtg12-outage.json"
if [ -f "$A" ]; then
  ok T2.meta   jq -e '.meta.truncated==true and .meta.fixes==["c4"] and (.meta.bytes_full > .meta.budget or any(.sql[]; (.cap//0) > 0))' "$A"
  ok T2.hint   jq -e '.hint|test("PRG_ASK_PLAN")' "$A"
  ok T2.counts jq -e 'all(.sql[]; .truncated == (.rows_returned < .rows_total)) and any(.sql[]; .truncated)' "$A"
  ok T2.cap    jq -e '[.sql[]|select(.table|test("^hrw_10min_2024"))]|length>=1 and all(.[]; .cap>0 and .truncated and .rows_total>20000)' "$A"
  ok T2.schema jq -e '(.schema.tables|length)>0 and all(.schema.tables[]; has("rows") and (has("join")|not))' "$A"
  ok T2.shape  jq -e 'has("intent") and has("artifacts_dir") and has("ask_dir") and has("schema") and has("sql") and has("token_stream") and has("uncovered") and (has("cells") or has("groups")) and has("timing_ms")' "$A"
fi
C="$T/keyword/CIH-04.json"
if [ -f "$C" ]; then
  ok T3.untouched jq -e '((has("meta")|not) or ((.meta|del(.report,.fill_rule,.write_rules,.ask_log_hit,.ask_log_bytes))=={bigtable:0})) and (has("hint")|not) and all(.sql[]; .truncated==false and (has("cap")|not))' "$C"
  ok T3.recall    jq -se 'map(select(.case=="CIH-04"))[0].recall==1' "$T/score.jsonl"
fi
jq -n '{intent:{}, schema:{tables:[{sqlname:"a",rows:2,join:[]}]}, sql:[{q:0,truncated:false,rows_returned:1,rows_total:1}],
        token_stream:[], uncovered:[], cells:[{q:0,r:2,c:1,v:"1"}], timing_ms:{}}' > "$T/small.json"
ok T4.identity bash -c "jq --argjson budget $BUDGET --argjson full 1 -f '$HERE/jq/ask-fit.jq' '$T/small.json' | cmp -s - <(jq . '$T/small.json')"

echo "  answers fitted (over budget -> truncated): $(cat "$T"/keyword/*.err 2>/dev/null | grep -c 'truncated (send PRG_ASK_PLAN)')"
echo "ask-keyword-budget: $pass pass, $fail fail"
[ "$fail" -eq 0 ] && echo PASS || { echo FAIL; exit 1; }

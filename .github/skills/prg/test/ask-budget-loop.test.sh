#!/usr/bin/env bash
# 81/C.1+C.2 gate: budget-aware plan build (arm: GHCP-direct prg skill, bash over a real folder).
#  U1-U4 model-free (frozen agent plan, PRG_ASK_PLAN):
#   U1 meta: answer.json .meta has {rounds,bytes,budget,rows_total,truncated,dropped,fixes}
#   U2 rung 4 (F1): S4-1520 plan with two <=100-row filtered tables -- the old rule read both whole
#      (307 KB); now each keeps its WHERE when the whole read does not fit -> < budget, filter set, fixes has 4
#   U3 fits: the same plan with PRG_ASK_BUDGET=10000000 -> SQL identical to PRG_ASK_NO_BUDGET=1 (old build)
#   U4 rung 6: tiny budget -> add-stage tables dropped into meta.dropped, truncated:true, fixes has 7
#  M1 (ASK_BUDGET_MODEL=1, needs an LLM): sql-score.py model arm on cihc-24 p95 bytes <= 90000
set -u
HERE="$(cd "$(dirname "$0")/.." && pwd)"; ROOT="$(cd "$HERE/../../.." && pwd)"
CASE="$ROOT/.github/skills/askbench/cihc/S4/soc-19-2041.00_task-1520_v1"
F="${S4_1520_DIR:-/workspace/datasets/microcosmo/crossapp-cases-1224/cases/soc-19-2041.00_task-1520_v1/files}"
[ -d "$F" ] || { echo "SKIP: corpus dir $F missing"; exit 2; }
Q="$(jq -r '.turns[0].query // .query' "$CASE/case.json")"
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
pass=0; fail=0
ok() { local n="$1"; shift; if "$@" >/dev/null 2>&1; then echo "PASS $n"; pass=$((pass+1)); else echo "FAIL $n"; fail=$((fail+1)); fi; }
run() { local o="$1"; shift; env "$@" PRG_ASK_PLAN="$T/p.json" PRG_ASK_OUT="$T/$o.json" "$HERE/prg-ask.sh" "$F" "$Q" >/dev/null 2>"$T/$o.err"; }

A='bearcr_q3_2024_awqms_upload_v3_csv'; N='bearcr_nutrients_q3_2024_working_v4_jt_xlsx_edd_paste'
jq -n --arg a "$A" --arg n "$N" '{terms:["BC-3"],tables:[
  {table:$a, where:"UPPER(TRIM(t.\"monitoringlocationidentifier\")) LIKE '"'"'%BC-3%'"'"' AND date(t.\"activitystartdate\") BETWEEN date('"'"'2024-08-01'"'"') AND date('"'"'2024-09-30'"'"')",
   cols:["monitoringlocationidentifier","activitystartdate","characteristicname","resultmeasurevalue"]},
  {table:$n, where:"UPPER(TRIM(t.\"locid\")) LIKE '"'"'%BC-3%'"'"' AND date(t.\"sampledate\") BETWEEN date('"'"'2024-08-01'"'"') AND date('"'"'2024-09-30'"'"')",
   cols:["lab_sample_id","locid","sampledate","paramname","result"]}]}' > "$T/p.json"

run b PRG_ASK_K=1 PRG_ASK_WIDE_BUDGET=400000   # ladder unit: pin a wide cap (default is unbounded, D-H1)
B=$(wc -c < "$T/b.json" 2>/dev/null || echo 999999999); echo "  S4-1520 budget run: bytes=$B fixes=$(jq -c .meta.fixes "$T/b.json" 2>/dev/null)"
ok U1.meta  jq -e '.meta|has("rounds") and has("bytes") and has("budget") and has("rows_total") and has("truncated") and has("dropped") and has("fixes")' "$T/b.json"
ok U2.bytes test "$B" -lt "${PRG_ASK_BUDGET:-80000}"
ok U2.rung4 jq -e '(.meta.fixes|index(4)) != null and all(.sql[]|select(.table=="'"$A"'" or .table=="'"$N"'"); .filter != null)' "$T/b.json"
ok U2.meta  jq -e '.meta.budget == 80000 and .meta.truncated == false and (.meta.bytes|type)=="number"' "$T/b.json"

run big PRG_ASK_BUDGET=10000000
run old PRG_ASK_NO_BUDGET=1 PRG_ASK_WIDE_BUDGET=10000000   # 113/A.2: wide cap defaults to the answer budget; pin it to the big run's
ok U3.fits  cmp <(jq -S '[.sql[]|{sql,filter}]' "$T/big.json") <(jq -S '[.sql[]|{sql,filter}]' "$T/old.json")
ok U3.nofix jq -e '.meta.fixes == [] and .meta.dropped == []' "$T/big.json"

run tiny PRG_ASK_EXPAND=1 PRG_ASK_BUDGET=1000 PRG_ASK_CUT=1   # 81/C.7: rung 7 is opt-in
ok U4.trunc jq -e '.meta.truncated == true and (.meta.fixes|index(7)) != null' "$T/tiny.json"
ok U4.plan  jq -e 'all(.meta.dropped[]; IN("'"$A"'","'"$N"'")|not) and ([.sql[].table]|index("'"$A"'") != null)' "$T/tiny.json"

if [ "${ASK_BUDGET_MODEL:-0}" = 1 ]; then
  S="$(python3 "$ROOT/.github/skills/askbench/cihc/sql-score.py" --all --arm model ${ASK_BUDGET_FRESH:+--fresh} | tail -1)"; echo "  $S"
  ok M1.p95 jq -e '.p95_bytes <= 90000' <<<"$S"
fi
echo "ask-budget-loop: $pass pass, $fail fail"
[ "$fail" = 0 ]

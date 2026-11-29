#!/usr/bin/env bash
# 81/C.5 gate: rung 7 last resort (jq/ask-cut.jq) -- first-rows cut, flagged, never silent.
#  K1 identity: an answer that fits the budget is returned unchanged
#  K2 cut: a 300-row SQL at budget 3000 -> bytes <= budget, sql.truncated, rows_returned < rows_total, fixes has 7
#  K3 rows: kept data rows are the FIRST rows (header r=1 kept), rows_total unchanged
#  K4 real: S4-1520 frozen plan at PRG_ASK_BUDGET=3000 -> answer bytes <= 3000 + meta.truncated + stderr "rung 7"
set -u
HERE="$(cd "$(dirname "$0")/.." && pwd)"; ROOT="$(cd "$HERE/../../.." && pwd)"
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
pass=0; fail=0
ok() { local n="$1"; shift; if "$@" >/dev/null 2>&1; then echo "PASS $n"; pass=$((pass+1)); else echo "FAIL $n"; fail=$((fail+1)); fi; }
CUT="$HERE/jq/ask-cut.jq"

jq -n '{sql:[{q:"q1",table:"t",rows_total:300,sql:"SELECT ..."}],
  cells:([range(1;302)] | map({q:"q1",r:.,c:1,col:"rowid",v:(.|tostring)},{q:"q1",r:.,c:2,col:"x",v:("value-"+(.|tostring))})),
  meta:{rounds:1,budget:3000,truncated:false,dropped:[],fixes:[4]}}' > "$T/big.json"
jq -n '{sql:[{q:"q1",table:"t",rows_total:2,sql:"SELECT ..."}],cells:[{q:"q1",r:1,c:1,v:"h"},{q:"q1",r:2,c:1,v:"a"}],
  meta:{rounds:1,budget:3000,truncated:false,dropped:[],fixes:[]}}' > "$T/small.json"

jq -c --argjson budget 3000 -f "$CUT" "$T/small.json" > "$T/small.out"
ok K1.identity cmp <(jq -S . "$T/small.json") <(jq -S . "$T/small.out")
jq -c --argjson budget 3000 -f "$CUT" "$T/big.json" > "$T/big.out"
ok K2.fits  jq -e '([.cells,.sql]|tojson|length) <= .meta.budget and .meta.bytes <= .meta.budget' "$T/big.out"
ok K2.flags jq -e '.meta.truncated == true and (.meta.fixes|index(7)) != null and .sql[0].truncated == true and .sql[0].rows_returned < .sql[0].rows_total' "$T/big.out"
ok K3.rows  jq -e '([.cells[].r]|unique) == [range(1; .sql[0].rows_returned + 2)] and .sql[0].rows_total == 300' "$T/big.out"

CASE="$ROOT/.github/skills/askbench/cihc/S4/soc-19-2041.00_task-1520_v1"
F="${S4_1520_DIR:-/workspace/datasets/microcosmo/crossapp-cases-1224/cases/soc-19-2041.00_task-1520_v1/files}"
if [ -d "$F" ]; then
  Q="$(jq -r '.turns[0].query // .query' "$CASE/case.json")"
  A='bearcr_q3_2024_awqms_upload_v3_csv'
  jq -n --arg a "$A" '{terms:["BC-3"],tables:[{table:$a,cols:["monitoringlocationidentifier","activitystartdate","characteristicname","resultmeasurevalue"]}]}' > "$T/p.json"
  PRG_ASK_PLAN="$T/p.json" PRG_ASK_OUT="$T/r.json" PRG_ASK_BUDGET=3000 PRG_ASK_CUT=1 PRG_ASK_CELLS=raw "$HERE/prg-ask.sh" "$F" "$Q" >/dev/null 2>"$T/r.err"
  echo "  S4-1520 budget 3000: file=$(wc -c < "$T/r.json" 2>/dev/null) meta=$(jq -c '.meta|{bytes,truncated,fixes}' "$T/r.json" 2>/dev/null)"
  ok K4.fits  jq -e '.meta.bytes <= 3000 and .meta.truncated == true and (.meta.fixes|index(7)) != null' "$T/r.json"
  ok K4.log   grep -q 'prg-ask rung 7' "$T/r.err"
else echo "SKIP K4: corpus dir $F missing"; fi
echo "ask-cut: $pass/$((pass+fail)) pass"; [ "$fail" = 0 ]

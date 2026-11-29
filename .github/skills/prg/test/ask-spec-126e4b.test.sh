#!/usr/bin/env bash
# plan 126 E4b -- spec dropped at ask (h105 b0: finbench 185 186 227 56 77 + analyze-data_13), 0 model calls.
#   S1 ask-shape units: new generic kinds actual_vs / scenario / extrapolation / leverage / interest + year-range rows
#      + sectioned-sheet rule; negatives keep their old kinds (forecast, calculation, variance-price, ratio)
#   S2 hc3b legs: each case's handoff (.out.task) carries its rubric's core requirement keywords
#   S3 ad13: the Class/Amount rows reach the handoff (FF wins on max 99520 and sum 907700) -> no ask-stage drop
# Corpora absent -> those legs SKIP.
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SUB="${HC3B_SUB:-/workspace/EAEval_Codebase/subset/hc3b.jsonl}"
WBR="${HC3B_WB:-/workspace/datasets/CopilotDatasets/excel-copilot/evaluation/canonical-datasets/workbooks/excel-copilot/shared-tests}"
pass=0; fail=0; skip=0
ok() { local n="$1"; shift; if "$@" >/dev/null 2>&1; then pass=$((pass+1)); echo "ok   $n"; else fail=$((fail+1)); echo "FAIL $n"; fi; }
sk() { skip=$((skip+1)); echo "skip $1"; }
T="$(mktemp -d)"; trap 'rm -rf "$T" "$HOME/.copilot/session-state/$COPILOT_AGENT_SESSION_ID"' EXIT
export COPILOT_AGENT_SESSION_ID="e4b-test-$$" PRG_ASK_NO_MODEL=1 PRG_ASK_PLAN_CACHE=0 PRG_ASK_ANSWER_CACHE=0
mkdir -p "$HOME/.copilot/session-state/$COPILOT_AGENT_SESSION_ID/files"
P="Use ctxcore (ASK, then WRITE) to answer from the attached files."

# --- S1 units ----------------------------------------------------------------------------------------------------
U() { node -e "const m=require('$HERE/ask-shape.js');const S={tables:[{file:'a.xlsx',sheet:'S'}]};const k=(q)=>{const t=m.outTask(q,S);return t&&t.kind};const r=(q)=>(m.outTask(q,S)||{requires:[]}).requires.join(' ');$1"; }
ok "S1 variance actuals vs rolling forecast -> actual_vs (not forecast), Var \$/Var %/margins/drivers" U "const q='Prepare a variance analysis for May actuals vs. the April rolling forecast';process.exit(k(q)==='actual_vs'&&/Var \\\$/.test(r(q))&&/Var %/.test(r(q))&&/margins/.test(r(q))&&/top drivers/.test(r(q))?0:1)"
ok "S1 actual vs budget variance -> actual_vs" U "process.exit(k('Variance analysis comparing Actual vs Budget per subsidiary')==='actual_vs'?0:1)"
ok "S1 impact of FX rate / devaluation -> scenario, baseline vs scenario + impact" U "const q='Calculate the impact of fixing price at 2.7 FX rate and devaluation by 10%';process.exit(k(q)==='scenario'&&/baseline and scenario side by side/.test(r(q))&&/impact = scenario - baseline/.test(r(q))?0:1)"
ok "S1 estimate from base period -> extrapolation, rate + per-period rows + checkpoints" U "const q='calculate estimated liability for 2007-2018 using the base period of 2019-2021';process.exit(k(q)==='extrapolation'&&/derived rate/.test(r(q))&&/checkpoint cells/.test(r(q))&&/every year of 2007-2018, 2019-2021/.test(r(q))?0:1)"
ok "S1 operating leverage -> leverage, YoY + ratio + median + 0.00x" U "const q='Calculate Operating Leverage for Company ABC and Company EFG';process.exit(k(q)==='leverage'&&/YoY/.test(r(q))&&/median/.test(r(q))&&/0\.00x/.test(r(q))?0:1)"
ok "S1 interest assessment -> interest, elapsed time + cap + flag + year rows" U "const q='calculate the interest assessment for the lookback period (2007 - 2021)';process.exit(k(q)==='interest'&&/DATEDIF/.test(r(q))&&/cap/.test(r(q))&&/flag/.test(r(q))&&/every year of 2007-2021/.test(r(q))?0:1)"
ok "S1 derived kinds get the sectioned-sheet rule; pivot/objects do not" U "process.exit(/labelled sections/.test(r('Calculate the margin'))&&!/labelled sections/.test(r('Create a pivot table of sales by region'))?0:1)"
ok "S1 negatives keep old kinds" U "process.exit(k('Forecast monthly revenue for 2025')==='forecast'&&k('Build a 12 month forecast and compare to actuals')==='forecast'&&k('Identify unfavorable price variances vs standard price')==='variance'&&k('Compute cost per unit by plant')==='ratio'&&k('Calculate the interest rate spread')==='calculation'&&k('Calculate total revenue 2019-2021')==='calculation'?0:1)"
ok "S1 descending / single year text adds no year-range rule" U "process.exit(!/every year/.test(r('Calculate revenue for 2021'))&&!/every year/.test(r('Calculate the change 2021-2019'))?0:1)"

# --- S2 hc3b legs ------------------------------------------------------------------------------------------------
hc() { local c="$1" n j wb; n="$(tr ':-' '__' <<<"$c")"
  j="$(jq -c --arg c "$c" 'select(.case_id==$c)' "$SUB" 2>/dev/null | head -1)"; [ -n "$j" ] || return 1
  wb="$(jq -r .workbook <<<"$j")"; [ -f "$WBR/$wb" ] || return 1
  mkdir -p "$T/$n"; cp "$WBR/$wb" "$T/$n/"
  timeout 300 bash "$HERE/prg-ask.sh" "$T/$n" "$P $(jq -r .utterance <<<"$j")" > "$T/$n.json" 2> "$T/$n.err"; }
leg() { local c="$1" kind="$2" re="$3" n; n="$(tr ':-' '__' <<<"$c")"
  if hc "$c"; then ok "S2 $c kind=$kind + requires /$re/" jq -e --arg k "$kind" --arg re "$re" '.out.task.kind==$k and (.out.task.requires|join(" ")|test($re))' "$T/$n.json"
  else sk "S2 $c (no corpus)"; fi; }
leg finbench:185 extrapolation 'derived rate.*every year of 2007-2018.*labelled sections'
leg finbench:186 interest 'cap/limit.*flag.*every year of 2007-2021'
leg finbench:227 scenario 'impact = scenario - baseline'
leg finbench:56 actual_vs 'Var \$.*Var %.*margins.*top drivers'
leg finbench:77 leverage 'YoY.*leverage = % change in profit.*median'

# --- S3 ad13 ------------------------------------------------------------------------------------------------------
if hc analyze-data:13; then
  ok "S3 ad13 Class/Amount rows reach the handoff; FF wins max and sum" bash -c "jq -r '.groups[0].rows[]|[.[4],.[3]]|@tsv' '$T/analyze_data_13.json' | awk -F'\t' '{s[\$1]+=\$2; if(\$2+0>m[\$1]+0)m[\$1]=\$2} END{for(k in s){if(s[k]>bs){bs=s[k];b=k} if(m[k]+0>bm){bm=m[k]+0;c=k}} exit !(b==\"FF\" && c==\"FF\" && bs==907700 && bm==99520)}'"
else sk "S3 ad13 (no corpus)"; fi

echo "pass=$pass fail=$fail skip=$skip"
[ "$fail" = 0 ]

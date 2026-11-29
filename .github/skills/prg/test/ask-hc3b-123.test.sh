#!/usr/bin/env bash
# plan 123 Phase A (live-path deltas, 0 model calls; the model plan is simulated with PRG_ASK_PLAN fixtures in
# fixtures/123/, so every data case asserts intent.by == model-plan).
#  A.1 the 118 B.1 rank pick also runs on the model-plan path: a dump plan on mb138/ad70/mb103 -> GROUP BY/compare/top
#      SQL (no t.*), stderr `prg-ask 123 A.1`.
#  A.2 cached formula values and labeled rows reach the answer/WRITE payload: f77 EBITDA 3808 is in the payload and
#      the commit pages carry it as a VALUE (no B49+B48+B46+B45 formula that WRITE would re-evaluate to 0);
#      f61 "Intrinsic Value" (Calc 1 label, plan on the P&L) and f56 P&L row labels (Net sales, Gross profit) are in
#      the groups; stderr `prg-ask 123 A.2`.
#  A.3 a fill/highlight/color command (collection-coverage_62) -> officejs (`prg-ask 123 A.3`); formula-sof_3,
#      collection-coverage_19, finbench_56 ("highlight the top drivers" + variance) and the 118 B.2 cases untouched.
set -u; H="$(cd "$(dirname "$0")/.." && pwd)"; FX="$H/test/fixtures/123"; pass=0; fail=0
ok(){ if [ "$2" = "$3" ]; then pass=$((pass+1)); echo "PASS $1 ($2)"; else fail=$((fail+1)); echo "FAIL $1 got=$2 want=$3"; fi; }
command -v bin2md >/dev/null || { echo "SKIP no bin2md"; exit 0; }
SUB=/workspace/EAEval_Codebase/subset/hc3b.jsonl
WBR=/workspace/datasets/CopilotDatasets/excel-copilot/evaluation/canonical-datasets/workbooks/excel-copilot/shared-tests
[ -f "$SUB" ] || { echo "SKIP no $SUB"; exit 0; }
W=$(mktemp -d); trap 'rm -rf "$W" "$HOME/.copilot/session-state/$COPILOT_AGENT_SESSION_ID"' EXIT
export COPILOT_AGENT_SESSION_ID=ask123-$$; mkdir -p "$HOME/.copilot/session-state/$COPILOT_AGENT_SESSION_ID/files"
export PRG_ASK_NO_MODEL=1 PRG_ASK_PLAN_CACHE=0
P="Use ctxcore (ASK, then WRITE) to answer from the attached files."
# run case name [plan] [env...] -> $W/<name>.json, $W/<name>.err, $W/<name>.dir (ask dir); 1 = SKIP
run(){
  local c=$1 n=$2 pl=${3:-} j wb u; shift 3 2>/dev/null || shift $#
  j="$(jq -c --arg c "$c" 'select(.case_id==$c)' "$SUB" | head -1)"; wb="$(jq -r '.workbook // empty' <<<"$j")"
  u="$(jq -r '.utterance // empty' <<<"$j")"
  [ -n "$wb" ] && [ -f "$WBR/$wb" ] || { echo "SKIP $c (no workbook)"; return 1; }
  mkdir -p "$W/$n"; cp "$WBR/$wb" "$W/$n/" 2>/dev/null
  if [ -n "$pl" ]; then
    env PRG_ASK_PLAN="$FX/$pl.plan.json" PRG_ASK_PRECISE_FIRST=1 "$@" "$H/prg-ask.sh" "$W/$n" "$P $u" > "$W/$n.json" 2> "$W/$n.err"
  else env "$@" "$H/prg-ask.sh" "$W/$n" "$P $u" > "$W/$n.json" 2> "$W/$n.err"; fi
  ok "rc.$n" $? 0
  jq -r '.ask_dir // empty' "$W/$n.json" > "$W/$n.dir"
  [ -z "$pl" ] || ok "by.$n" "$(jq -r '.intent.by' "$W/$n.json")" model-plan
}
sqls(){ jq -r '[.sql[]?.sql]|join("\n")' "$W/$1.json"; }
vals(){ jq -c '[.groups[]?.rows[]?[]|if type=="object" then .v else . end|tostring]' "$W/$1.json"; }

# ---- A.1 rank pick on the model-plan path ----
if run moonshot-basic:138 mb138 mb138; then n=mb138
  ok "A1.group.$n" "$(sqls $n | grep -cE 'COUNT\(\*\).*GROUP BY t\."[a-z_]*management_level"')" 1
fi
if run analyze-data:70 ad70 ad70; then n=ad70
  ok "A1.cmp.$n" "$(sqls $n | grep -cE '"average_earnings" AS REAL\) > \(SELECT .*LIKE .Snohomish%')" 1
fi
if run moonshot-basic:103 mb103 mb103; then n=mb103
  ok "A1.top.$n" "$(sqls $n | grep -cE 'ORDER BY "total_2024" DESC LIMIT 3')" 1
fi
for n in mb138 ad70 mb103; do
  [ -f "$W/$n.json" ] || continue
  ok "A1.log.$n" "$(grep -c 'prg-ask 123 A.1: model-plan dump -> rank' "$W/$n.err")" 1
  ok "A1.nodump.$n" "$(sqls $n | grep -c 't\.\*')" 0
done
if [ -d "$W/ad70" ]; then   # off switch
  PRG_ASK_RANK=0 PRG_ASK_PLAN="$FX/ad70.plan.json" PRG_ASK_PRECISE_FIRST=1 "$H/prg-ask.sh" "$W/ad70" \
    "$P $(jq -r 'select(.case_id=="analyze-data:70")|.utterance' "$SUB")" >/dev/null 2>"$W/off.err"
  ok "A1.off" "$(grep -c '123 A.1' "$W/off.err")" 0
fi

# ---- A.2 cached formula values reach WRITE as values (finbench_77) ----
if run finbench:77 f77 f77 PRG_ASK_COMMITS_V3=1; then n=f77; D="$(cat "$W/$n.dir")"
  ok "A2.payload.3808.$n" "$(vals $n | jq '[.[]|select(.=="3808")]|length>0')" true
  ok "A2.log.$n" "$(grep -c 'prg-ask 123 A.2: [0-9]* cached formula value' "$W/$n.err")" 1
  pages="$(ls "$D"/answer.*_rows.json 2>/dev/null)"
  ok "A2.pages.$n" "$([ -n "$pages" ] && echo yes)" yes
  # EBITDA = B49+B48+B46+B45 on the source sheet: as a commit formula it reads empty work cells -> 0
  ok "A2.noformula.$n" "$(cat $pages /dev/null | grep -c 'B49+B48+B46+B45')" 0
  ok "A2.value.$n" "$(cat $pages /dev/null | grep -c '"v":"3808"')" 1
  # answer.json keeps the trace (f/fo)
  ok "A2.trace.$n" "$(jq '[.groups[]?.rows[]?[]|objects|select(.f? == "B49+B48+B46+B45")]|length>0' "$W/$n.json")" true
fi

# ---- A.2 labeled rows reach the payload (finbench_61, finbench_56) ----
if run finbench:61 f61 f61; then n=f61   # the case workbook: one P&L sheet, row labels in c2
  for l in "EBITDA" "Operating Profit" "Net Profit after Tax"; do
    ok "A2.rowlabel.$n.${l%% *}" "$(vals $n | jq --arg l "$l" '[.[]|select(.==$l)]|length>0')" true
  done
fi
# f61 output workbook (same task dir): "Intrinsic Value" is a label on Calc 1, the plan reads only the P&L -> the
# 123 A.2 label pick adds the labeled rows (WHERE t.rowid IN (..)) to the payload
F61O="$WBR/finbench/linkedin/d5-t3-valuation/Query1Output.xlsx"; Q61="$(jq -r 'select(.case_id=="finbench:61")|.utterance' "$SUB")"
if [ -f "$F61O" ]; then n=f61o; mkdir -p "$W/$n"; cp "$F61O" "$W/$n/"
  PRG_ASK_PLAN="$FX/f61o.plan.json" PRG_ASK_PRECISE_FIRST=1 "$H/prg-ask.sh" "$W/$n" "$P $Q61" > "$W/$n.json" 2> "$W/$n.err"
  ok "rc.$n" $? 0; ok "by.$n" "$(jq -r '.intent.by' "$W/$n.json")" model-plan
  ok "A2.label.$n" "$(vals $n | jq '[.[]|select(.=="Intrinsic Value")]|length>0')" true
  ok "A2.labellog.$n" "$(grep -c 'prg-ask 123 A.2: label rows -> payload picks: .*intrinsic_value' "$W/$n.err")" 1
  ok "A2.labelsql.$n" "$(sqls $n | grep -c 'intrinsic_value" t WHERE t.rowid IN (')" 1
  PRG_ASK_LABEL_PICK=0 PRG_ASK_PLAN="$FX/f61o.plan.json" PRG_ASK_PRECISE_FIRST=1 "$H/prg-ask.sh" "$W/$n" "$P $Q61" \
    > "$W/off61.json" 2>"$W/off61.err"
  ok "A2.labeloff.$n" "$(grep -c '123 A.2: label rows' "$W/off61.err")" 0
  ok "A2.labeloff.nolabel.$n" "$(vals off61 | jq '[.[]|select(.=="Intrinsic Value")]|length')" 0
else echo "SKIP f61o (no workbook)"; fi
if run finbench:56 f56 f56; then n=f56
  for l in "Net sales" "Gross profit" "Operating income (loss)"; do
    ok "A2.rowlabel.$n.${l%% *}" "$(vals $n | jq --arg l "$l" '[.[]|select(.==$l)]|length>0')" true
  done
  ok "A2.labcollog.$n" "$(grep -c 'prg-ask 123 A.2: row-label cols kept .*+currency,unit,millions' "$W/$n.err")" 1
  ok "A2.notroute.$n" "$(jq -r '.meta.route // "none"' "$W/$n.json")" none
fi

# ---- A.3 fill/highlight/color command -> officejs (keyword path, no plan) ----
if run collection-coverage:62 cc62 ""; then n=cc62
  ok "A3.route.$n" "$(jq -r '.meta.route // empty' "$W/$n.json")" officejs
  ok "A3.nosql.$n" "$(jq '.sql|length' "$W/$n.json")" 0
  ok "A3.log.$n" "$(grep -c 'prg-ask 123 A.3: fill/highlight/color command' "$W/$n.err")" 1
  PRG_ASK_ROUTE=0 "$H/prg-ask.sh" "$W/$n" "$P $(jq -r 'select(.case_id=="collection-coverage:62")|.utterance' "$SUB")" \
    > "$W/off62.json" 2>"$W/off62.err"
  ok "A3.off.$n" "$(grep -c '123 A.3' "$W/off62.err")" 0
fi
for c in formula-sof:3 collection-coverage:19 finbench:56; do
  n=ctl_${c//[:-]/_}; run "$c" "$n" "" || continue
  ok "A3.ctl.route.$n" "$(jq -r '.meta.route // .intent.slots.route // "none"' "$W/$n.json")" none
  ok "A3.ctl.log.$n" "$(grep -c '123 A.3\|not a data ask' "$W/$n.err")" 0
done
for c in collection-coverage:50 collection-coverage:6; do   # 118 B.2 routes keep their own line
  n=b2_${c//[:-]/_}; run "$c" "$n" "" || continue
  ok "A3.b2.$n" "$(grep -c '118 B.2: not a data ask -> officejs' "$W/$n.err")" 1
  ok "A3.b2.no123.$n" "$(grep -c '123 A.3' "$W/$n.err")" 0
done
# ---- 126 E4a: keyword (0-model) pick scores row labels (hc3b Z3 delta 2) ----
#  f93/f94 ask "costs"/"revenue" that live only in LRP row labels (sheet/headers carry FY24..FY30): the keyword pick
#  must reach the LRP block; PRG_ASK_KW_LABELS=0 restores the header-only pick (KPI Dash only).
shs(){ jq -r '[.groups[]?.sheet]|unique|join("|")' "$W/$1.json"; }
if run finbench:93 e4a93 ""; then ok "E4a.f93.lrp" "$(shs e4a93 | grep -c 'LRP')" 1; fi
if run finbench:94 e4a94 ""; then ok "E4a.f94.lrp" "$(shs e4a94 | grep -c 'LRP-BAU')" 1
  ok "E4a.f94.rev" "$(grep -c 'Total Revenue' "$W/e4a94.json")" 1; fi
if run finbench:94 e4a94off "" PRG_ASK_KW_LABELS=0; then ok "E4a.f94.off" "$(shs e4a94off | grep -c 'LRP')" 0; fi
echo "ask-hc3b-123: $pass pass, $fail fail"; [ "$fail" = 0 ]

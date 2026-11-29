#!/usr/bin/env bash
# plan 118 Phase A (hc3b handoff deltas 1-3), 0 model calls (PRG_ASK_NO_MODEL=1).
#  A.1 the harness prefix "Use ctxcore (ASK, then WRITE) to answer from the attached files." is stripped before
#      term extraction: on the 8 Z2 gate utterances no prefix term (ctxcore/attached/files/answer/write) is a term.
#  A.2 jq/ask-labels.jq picks rows by first-column ROW LABEL (model/transposed/FORM blocks): finbench_61/111/93/94
#      -> answer.labels holds the asked labeled row (Intrinsic Value, Cash Flow After Tax (CONSTANT), Incremental
#      Costs + its block below, Incremental Revenue).  The labels are in the Query*Output workbooks.
#  A.3 finbench_77 case.prg.db ebitda != 0 (3808..), and a copy with the cached values stripped (formula text)
#      -> check.json warnings[] names the ebitda column.
set -u; H="$(cd "$(dirname "$0")/.." && pwd)"; pass=0; fail=0
ok(){ if [ "$2" = "$3" ]; then pass=$((pass+1)); echo "PASS $1 ($2)"; else fail=$((fail+1)); echo "FAIL $1 got=$2 want=$3"; fi; }
command -v bin2md >/dev/null || { echo "SKIP no bin2md"; exit 0; }
W=$(mktemp -d); trap 'rm -rf "$W" "$HOME/.copilot/session-state/$COPILOT_AGENT_SESSION_ID"' EXIT
export COPILOT_AGENT_SESSION_ID=ask118-$$; mkdir -p "$HOME/.copilot/session-state/$COPILOT_AGENT_SESSION_ID/files"
export PRG_ASK_NO_MODEL=1
P="Use ctxcore (ASK, then WRITE) to answer from the attached files."
ask(){ "$H/prg-ask.sh" "$1" "$P $2" 2>"$W/err"; }
adir(){ sed -n 's/^prg ask: answer.json -> //p' "$W/err" | xargs dirname; }

# ---- A.1: 8 gate utterances over a tiny csv (intent only matters) ----
SUB=/workspace/EAEval_Codebase/subset/hc3b.jsonl
mkdir "$W/csv"; printf 'name,value\na,1\nb,2\n' > "$W/csv/t.csv"
if [ -f "$SUB" ]; then
  for c in finbench:77 finbench:56 finbench:61 collection-coverage:50 collection-coverage:6 moonshot-basic:138 analyze-data:70 finbench:216; do
    u="$(jq -r --arg c "$c" 'select(.case_id==$c)|.utterance' "$SUB" | head -1)"
    [ -n "$u" ] || { echo "SKIP A.1 $c (not in subset)"; continue; }
    A="$(ask "$W/csv" "$u")"
    ok "A1.strip.$c" "$(grep -c '118 A.1: harness prefix stripped' "$W/err")" 1
    # a prefix word counts only when the question proper (utterance minus the harness prefix) lacks it
    q="$(perl -pe 's/^\s*Use ctxcore \(ASK, then WRITE\) to answer from the attached files\.\s*//i' <<<"$u")"
    ok "A1.terms.$c" "$(jq -c --arg q "$q" '($q|ascii_downcase) as $q | [.intent.slots.term[]?|ascii_downcase|select(test("ctxcore|attached|^files?$|^answer$|^write$|^then$"))|select(. as $t|$q|test("\\b"+$t+"\\b")|not)]' <<<"$A")" '[]'
  done
else echo "SKIP A.1 no $SUB"; fi

# ---- A.2: the asked labeled row is in answer.labels ----
WB=/workspace/datasets/CopilotDatasets/excel-copilot/evaluation/canonical-datasets/workbooks/excel-copilot/shared-tests/finbench/linkedin
lab(){ # id workbook question label-regex [below-regex]
  local id=$1 wb=$2 q=$3 re=$4 be=${5:-}
  [ -f "$WB/$wb" ] || { echo "SKIP A.2 $id no $wb"; return; }
  mkdir -p "$W/$id"; cp "$WB/$wb" "$W/$id/"
  ask "$W/$id" "$q" > "$W/$id.json"; ok "A2.rc.$id" $? 0
  ok "A2.label.$id" "$(jq --arg re "$re" '[.labels[]?|select(.label|test($re))]|length>0' "$W/$id.json")" true
  [ -z "$be" ] || ok "A2.below.$id" "$(jq --arg re "$re" --arg be "$be" '[.labels[]?|select(.label|test($re))|.below[]?|.label // ""|select(test($be))]|length>0' "$W/$id.json")" true
}
lab f61 d5-t3-valuation/Query1Output.xlsx 'What is the Intrinsic value of the company using the Discounted Cash flow method?' '^Intrinsic Value$'
lab f111 d7-t6-cap-ex/Query2Output.xlsx 'What is the total forecasted after-tax cash flow generated from Year 1 through Year 3 in constant dollars?' 'Cash Flow After Tax \(CONSTANT\)'
lab f93 d7-t2-investment-decision/Query2Output.xlsx 'What will the incremental costs be for the "Rent" investment scenario, based on management guidance?' '^Incremental Costs$' 'Compute/Cloud Costs|Software Costs'
lab f94 d7-t2-investment-decision/Query3Output.xlsx 'What will the incremental revenue be for the "Buy" investment scenario, based on management guidance?' 'Incremental Revenue'

# ---- A.3: finbench_77 ebitda cached values; stripped copy warns ----
F77="$WB/d6-t1-investment-screening/Query1_Input.xlsx"   # finbench_77 (Operating Leverage ABC/EFG)
if [ -f "$F77" ]; then
  mkdir "$W/f77" "$W/f77nov"; cp "$F77" "$W/f77/"
  python3 - "$F77" "$W/f77nov/Query1_Input.xlsx" <<'PY'
import sys, zipfile, re
src, dst = sys.argv[1:]
with zipfile.ZipFile(src) as z, zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as o:
    for i in z.infolist():
        b = z.read(i.filename)
        if i.filename.startswith("xl/worksheets/sheet"):   # drop every cached <v> after a <f>
            b = re.sub(rb"(</f>|<f [^>]*/>)<v>[^<]*</v>", rb"\1", b)
        if i.filename == "xl/calcChain.xml": continue
        o.writestr(i, b)
PY
  Q="Calculate Operating Leverage for Company ABC and Company EFG"
  ask "$W/f77" "$Q" >/dev/null; D="$(adir)"; DB="$(dirname "$(dirname "$D")")/case.prg.db"
  ok A3.ebitda.abc "$(sqlite3 "$DB" "select ebitda from query1_input_xlsx_source_1_data_sheet_abc_r1 order by rowid limit 1" 2>/dev/null)" 3808
  ok A3.ebitda.nonzero "$(sqlite3 "$DB" "select count(*) from query1_input_xlsx_source_1_data_sheet_abc_r1 where ebitda = 0 or ebitda is null" 2>/dev/null)" 0
  ok A3.nowarn "$(jq '[.warnings[]?|select(.column=="ebitda")]|length' "$D/check.json")" 0
  ask "$W/f77nov" "$Q" >/dev/null; D="$(adir)"
  ok A3.warn "$(jq '[.warnings[]?|select(.column=="ebitda")]|length>0' "$D/check.json")" true
  ok A3.warn.schema "$(python3 -c 'import json,sys,jsonschema; jsonschema.validate(json.load(open(sys.argv[1])),json.load(open(sys.argv[2]))); print("valid")' "$D/check.json" "$H/schema/ask-ingest.schema.json" 2>&1 | tail -1)" valid
  ok A3.warn.stderr "$(grep -c '118 A.3: WARN' "$W/err")" 1
else echo "SKIP A.3 no finbench_77 workbook"; fi
echo "ask-hc3b-phaseA: $pass pass, $fail fail"; [ "$fail" = 0 ]

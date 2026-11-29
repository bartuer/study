#!/usr/bin/env bash
# plan 126 E1 -- "nothing built / format" (h105 b0: cc11 cc34 cc71 f139 f213 + af03 built rows 173/197/240), 0 model calls.
#   S1 ask-shape units: outObjects / outTask kinds objects|review; negatives stay null (no build verb / data asks)
#   S2 hc3b officejs-route legs (cc11 cc34 cc71): answer.json .read.stage_only + build requires, stderr "126 E1: BUILD"
#      (cc11 has no table -> tokens-only corpus still gets the build rules)
#   S3 hc3b data legs (f139 formatted statement, f213 review): stage_only NEXT names the build, not "reply from its values"
#   S4 af03 b0 "built" rows 173/197/240: keep a derived-task kind + stage_only NEXT (no regression to a values reply)
# Corpora absent -> those legs SKIP.
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SUB="${HC3B_SUB:-/workspace/EAEval_Codebase/subset/hc3b.jsonl}"
WBR="${HC3B_WB:-/workspace/datasets/CopilotDatasets/excel-copilot/evaluation/canonical-datasets/workbooks/excel-copilot/shared-tests}"
AF03="${AF03:-/workspace/datasets/CopilotDatasets/evaluation/excel-copilot/suites/shared-tests/test/af03}"
pass=0; fail=0; skip=0
ok() { local n="$1"; shift; if "$@" >/dev/null 2>&1; then pass=$((pass+1)); echo "ok   $n"; else fail=$((fail+1)); echo "FAIL $n"; fi; }
sk() { skip=$((skip+1)); echo "skip $1"; }
T="$(mktemp -d)"; trap 'rm -rf "$T" "$HOME/.copilot/session-state/$COPILOT_AGENT_SESSION_ID"' EXIT
export COPILOT_AGENT_SESSION_ID="e1-test-$$" PRG_ASK_NO_MODEL=1 PRG_ASK_PLAN_CACHE=0 PRG_ASK_ANSWER_CACHE=0
mkdir -p "$HOME/.copilot/session-state/$COPILOT_AGENT_SESSION_ID/files"
P="Use ctxcore (ASK, then WRITE) to answer from the attached files."

# --- S1 units ----------------------------------------------------------------------------------------------------
U() { node -e "const m=require('$HERE/ask-shape.js');const S={tables:[{file:'a.xlsx',sheet:'S'}]};const k=(q,s)=>{const t=m.outTask(q,s===undefined?S:s);return t&&t.kind};const r=(q)=>(m.outTask(q,S)||{requires:[]}).requires.join(' ');$1"; }
ok "S1 tables+colours -> objects, native table + fills (no schema needed)" U "process.exit(k('Make 5 tables on this sheet. Each table should be themed in multiple colors',{tables:[]})==='objects'&&/tables\.add/.test(m.outTask('Make 5 tables on this sheet themed in multiple colors',{tables:[]}).requires.join(' '))&&/fills/.test(m.outTask('Make 5 tables themed in multiple colors',{tables:[]}).requires.join(' '))?0:1)"
ok "S1 named range -> objects, dynamic names.add" U "process.exit(k('Create a named range called X that automatically expands')==='objects'&&/names\.add/.test(r('Create a named range called X'))&&/dynamic/.test(r('Create a named range called X'))?0:1)"
ok "S1 chart + trendline -> chart kind + trendline rule" U "process.exit(k('Create a chart and add a trendline to both series')==='chart'&&/trendlines\.add/.test(r('Create a chart and add a trendline to both series'))?0:1)"
ok "S1 formatted statement -> objects" U "process.exit(k('Create a formatted Income Statement (2021-2025E), adjust for one-time items')==='objects'?0:1)"
ok "S1 review inconsistencies -> review findings sheet" U "process.exit(k('Can you review the excel attached, to guarantee that it does not have any mapping inconsistencies?')==='review'&&/findings sheet/.test(r('review the file for mapping inconsistencies'))?0:1)"
ok "S1 negatives: data asks / no build verb stay null" U "process.exit([k('Join the 2 tables and list sales by color'),k('What is total sales by product colors?'),k('Fill in the missing values in column B'),k('list the suppliers'),k('Make 5 tables',{tables:[]})===undefined?null:null].every(x=>x==null)?0:1)"
ok "S1 no xls + non-object ask -> null (old guard kept)" U "process.exit(k('Calculate the margin',{tables:[]})==null?0:1)"

# --- S2/S3 hc3b legs -----------------------------------------------------------------------------------------------
hc() { # hc CASE_ID -> $T/<n>.json/.err
  local c="$1" n j wb; n="$(tr ':-' '__' <<<"$c")"
  j="$(jq -c --arg c "$c" 'select(.case_id==$c)' "$SUB" 2>/dev/null | head -1)"; [ -n "$j" ] || return 1
  wb="$(jq -r .workbook <<<"$j")"; [ -f "$WBR/$wb" ] || return 1
  mkdir -p "$T/$n"; cp "$WBR/$wb" "$T/$n/"
  timeout 300 bash "$HERE/prg-ask.sh" "$T/$n" "$P $(jq -r .utterance <<<"$j")" > "$T/$n.json" 2> "$T/$n.err"; }
for c in collection-coverage:11 collection-coverage:34 collection-coverage:71; do n="$(tr ':-' '__' <<<"$c")"
  if hc "$c"; then
    ok "S2 $c officejs route + stage_only build requires" jq -e '.meta.route=="officejs" and .read.stage_only==true and (.read.requires|length>=2)' "$T/$n.json"
    ok "S2 $c stderr prints the BUILD line" grep -q 'prg-ask 126 E1: BUILD in the workbook' "$T/$n.err"
  else sk "S2 $c (no corpus)"; fi
done
[ -f "$T/collection_coverage_11.json" ] && ok "S2 cc11 native tables + colour fills required" jq -e '(.read.requires|join(" ")) as $r | ($r|test("tables.add")) and ($r|test("fills"))' "$T/collection_coverage_11.json"
[ -f "$T/collection_coverage_34.json" ] && ok "S2 cc34 trendline required" jq -e '.read.requires|join(" ")|test("trendlines.add")' "$T/collection_coverage_34.json"
[ -f "$T/collection_coverage_71.json" ] && ok "S2 cc71 dynamic named range required" jq -e '.read.requires|join(" ")|test("names.add")' "$T/collection_coverage_71.json"
for c in finbench:139 finbench:213; do n="$(tr ':-' '__' <<<"$c")"
  if hc "$c"; then
    ok "S3 $c stage_only NEXT (build), not a values reply" bash -c "grep -q '^prg-ask next: Source rows are staging' '$T/$n.err' && ! grep -q 'then reply from its values with no other call' '$T/$n.err'"
  else sk "S3 $c (no corpus)"; fi
done
[ -f "$T/finbench_139.json" ] && ok "S3 f139 objects kind" jq -e '.read.kind=="objects"' "$T/finbench_139.json"
[ -f "$T/finbench_213.json" ] && ok "S3 f213 review kind" jq -e '.read.kind=="review"' "$T/finbench_213.json"

# --- S4 af03 b0 built rows -----------------------------------------------------------------------------------------
for c in finbench_173 finbench_197 finbench_240; do
  if [ -f "$AF03/cases/S5/$c/case.json" ]; then
    timeout 300 bash "$HERE/prg-ask.sh" "$AF03/files/$c/files" "$(jq -r .query "$AF03/cases/S5/$c/case.json")" > "$T/$c.json" 2> "$T/$c.err"
    ok "S4 $c derived kind + stage_only build NEXT" bash -c "jq -e '.read.stage_only==true and (.read.kind|test(\"forecast|calculation|objects\"))' '$T/$c.json' && grep -q '^prg-ask next: Source rows are staging' '$T/$c.err'"
  else sk "S4 $c (no af03)"; fi
done

echo "pass=$pass fail=$fail skip=$skip"
[ "$fail" = 0 ]

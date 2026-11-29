#!/usr/bin/env bash
# plan 126 E5b (writer side, desire 1d13e6) -- the asked block per handoff kind (TASK_KIND in ctxcore-officejs planAnswer),
# 0 model calls. hc3b: finbench 56 actual_vs, finbench 227 scenario, analyze-data_13 top (no out.task; TOP_RE on the intent).
#   S1 each case: kind + its labelled sections + live formulas + numFmt on every numeric/formula cell of the block
#   S2 per-kind content: Var $/Var %/margins/top drivers; FX inputs + SUMIFS + fixed flag on sales + impact; ad13 group + INDEX/MATCH winner
#   S3 opts.task=false leaves the old layout byte-identical above the block; an answer with no kind gets no block
# Corpora absent -> those legs SKIP.
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OA="${OA:-/workspace/OfficeAgent}"
W="$OA/agents/excel-agent/src/prompts/1.0.0/scripts/ctxcore-officejs.js"
SUB="${HC3B_SUB:-/workspace/EAEval_Codebase/subset/hc3b.jsonl}"
WBR="${HC3B_WB:-/workspace/datasets/CopilotDatasets/excel-copilot/evaluation/canonical-datasets/workbooks/excel-copilot/shared-tests}"
pass=0; fail=0; skip=0
ok() { local n="$1"; shift; if "$@" >/dev/null 2>&1; then pass=$((pass+1)); echo "ok   $n"; else fail=$((fail+1)); echo "FAIL $n"; fi; }
sk() { skip=$((skip+1)); echo "skip $1"; }
T="$(mktemp -d)"; trap 'rm -rf "$T" "$HOME/.copilot/session-state/$COPILOT_AGENT_SESSION_ID"' EXIT
export COPILOT_AGENT_SESSION_ID="e5b-test-$$" PRG_ASK_NO_MODEL=1 PRG_ASK_PLAN_CACHE=0 PRG_ASK_ANSWER_CACHE=0
mkdir -p "$HOME/.copilot/session-state/$COPILOT_AGENT_SESSION_ID/files"
P="Use ctxcore (ASK, then WRITE) to answer from the attached files."
hc() { local c="$1" n j wb; n="$(tr ':-' '__' <<<"$c")"
  j="$(jq -c --arg c "$c" 'select(.case_id==$c)' "$SUB" 2>/dev/null | head -1)"; [ -n "$j" ] || return 1
  wb="$(jq -r .workbook <<<"$j")"; [ -f "$WBR/$wb" ] || return 1
  mkdir -p "$T/$n"; cp "$WBR/$wb" "$T/$n/"
  timeout 300 bash "$HERE/prg-ask.sh" "$T/$n" "$P $(jq -r .utterance <<<"$j")" > "$T/$n.json" 2> "$T/$n.err"; }
# B <json> <js>: p = planAnswer, t = stats.out.task, blk = block rows [{r, cells:[{v,f}]}], all = joined block text
B() { node -e "
const W=require('$W');const a=JSON.parse(require('fs').readFileSync('$1','utf8'));
const p=W.planAnswer(a,{sheet:a.out&&a.out.sheet});const t=p.stats.out.task||{};
const r0=t.at?Number(/\d+\$/.exec(t.at)[0])-1:0;
const blk=t.at?p.rows.slice(r0,r0+t.rows).map((r,i)=>({r:r0+i,bold:(p.bold||[]).includes(r0+i),cells:r.map((v,j)=>({v:String(v),f:p.dates[r0+i][j]}))})):[];
const all=blk.map(b=>b.cells.map(c=>c.v).join('|')).join('\n');
const fmtAll=blk.every(b=>b.cells.every(c=>!(c.v.startsWith('=')||(c.v!==''&&Number.isFinite(Number(c.v))))||c.f||/^=(A\d+|INDEX)/.test(c.v)));
const secOk=(t.sections||[]).every(s=>blk.some(b=>b.bold&&b.cells[0].v===s));
$2"; }
for c in finbench:56 finbench:227 analyze-data:13; do
  n="$(tr ':-' '__' <<<"$c")"
  if ! hc "$c"; then sk "S1/S2 $c (no corpus)"; continue; fi
  J="$T/$n.json"
  case "$c" in
  finbench:56)
    ok "S1 f56 actual_vs block: 4 sections bold, formulas, numFmt everywhere" B "$J" "process.exit(t.kind==='actual_vs'&&t.sections.join()==='Inputs,Line items,Margins,Top drivers'&&secOk&&fmtAll&&t.rows>20?0:1)"
    ok "S2 f56 Var \$ = Actual - Reference, Var % IFERROR, margin % of sales, top 3 drivers" B "$J" "process.exit(/Line item\|Actual \(May \d+\)\|Reference \(May \d+\)\|Var \\\$\|Var %/.test(all)&&/=B\d+-C\d+/.test(all)&&/IFERROR\(D\d+\/ABS\(C\d+\),0\)/.test(all)&&/Gross profit margin\|=IFERROR\(B\d+\/B\d+,0\)/.test(all)&&/\n3\|=A\d+\|=D\d+/.test(all)?0:1)"
    ok "S2 f56 cf scale on Var \$" B "$J" "process.exit(p.cf.some(x=>x.range==='D'+(r0+7)+':D'+(r0+23))?0:1)"
    ok "S3 f56 opts.task=false: same rows above the block, no block" node -e "
const W=require('$W');const a=JSON.parse(require('fs').readFileSync('$J','utf8'));
const p=W.planAnswer(a,{sheet:'Forecast'}),q=W.planAnswer(a,{sheet:'Forecast',task:false});const n=q.rows.length;
process.exit(!q.stats.out.task&&p.rows.length>n&&JSON.stringify(p.rows.slice(0,n).map(r=>r.slice(0,q.rows[0].length)))===JSON.stringify(q.rows)?0:1)" ;;
  finbench:227)
    ok "S1 f227 scenario block: 3 sections bold, formulas, numFmt everywhere" B "$J" "process.exit(t.kind==='scenario'&&t.sections.join()==='Assumptions,Baseline vs scenario,Totals'&&secOk&&fmtAll?0:1)"
    ok "S2 f227 FX 2.7 + devaluation 10% + scenario rate, SUMIFS per account, Gross Sales fixed=1, impact" B "$J" "process.exit(/FX rate[^|]*\|2\.7\b/.test(all)&&/devaluation\|0\.1\b/.test(all)&&/=B\d+\*\(1\+B\d+\)/.test(all)&&/SUMIFS\('Database'/.test(all)&&/Gross Sales\|[^\n]*\|1\|/.test(all)&&/=F\d+-E\d+/.test(all)&&/Total\|=SUM\(/.test(all)?0:1)" ;;
  analyze-data:13)
    ok "S1 ad13 top block (no out.task): sections bold, formulas, numFmt" B "$J" "process.exit(t.kind==='top'&&secOk&&fmtAll?0:1)"
    ok "S2 ad13 per-class SUMIFS/MAXIFS incl FF + INDEX/MATCH winner" B "$J" "process.exit(/\nFF\|=SUMIFS\(/.test(all)&&/MAXIFS/.test(all)&&/=INDEX\(A\d+:A\d+,MATCH\(MAX\(B/.test(all)?0:1)" ;;
  esac
done
ok "S3 no kind (plain listing intent, no task) -> taskKindOf null" node -e "const W=require('$W');process.exit(W.taskKindOf({intent:{text:'List the sales rows'},out:{}})===null&&W.taskKindOf({intent:{text:'What class has the biggest amount?'},out:{}})==='top'&&W.taskKindOf({intent:{text:'x'},out:{task:{kind:'forecast'}}})===null?0:1)"
echo "pass=$pass fail=$fail skip=$skip"
[ "$fail" = 0 ]

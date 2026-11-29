#!/usr/bin/env bash
# plan 126 Phase E5a (room e317bd, desire 174c65) -- derived-block handoff reaches the writer, 0 model calls:
#   U  ask-shape outTask: the asked wording -> kind + sections (valuation / cashflow; cj04 legs: f127 / f93)
#   A  prg-ask (PRG_ASK_NO_MODEL=1) on the hc3b case -> answer.json out.task {kind, requires, sections}, out.sheet
#   W  OA writer taskBlockJs on a fake workbook: sections laid out on out.sheet, idempotent, finalArtifactJs reports
#      each empty section, clears once each holds a figure
#   M  mainApply (mock /excelRunJs): sections just laid out -> apply incomplete, readback.ok false (task_block),
#      next = TASK <kind> naming every section + the requires; sections already on the sheet -> pass
# Needs EAEval hc3b subset + workbooks at $EAEVAL / $WB and OfficeAgent at $OA; absent -> corpus legs SKIP.
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OA="${OA:-/workspace/OfficeAgent}"
W="$OA/agents/excel-agent/src/prompts/1.0.0/scripts/ctxcore-officejs.js"
HC3B="${HC3B:-/workspace/EAEval_Codebase/subset/hc3b.jsonl}"
WB="${WB:-/workspace/datasets/CopilotDatasets/excel-copilot/evaluation/canonical-datasets/workbooks/excel-copilot/shared-tests}"
pass=0; fail=0; skip=0
ok() { local n="$1"; shift; if "$@" >/dev/null 2>&1; then pass=$((pass+1)); echo "ok   $n"; else fail=$((fail+1)); echo "FAIL $n"; fi; }
sk() { skip=$((skip+1)); echo "SKIP $1"; }
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
export COPILOT_AGENT_SESSION_ID="ask-write-126e5-$$" PRG_ASK_NO_MODEL=1 PRG_ASK_PLAN_CACHE=0 PRG_ASK_ANSWER_CACHE=0
mkdir -p "$HOME/.copilot/session-state/$COPILOT_AGENT_SESSION_ID/files"
trap 'rm -rf "$T" "$HOME/.copilot/session-state/$COPILOT_AGENT_SESSION_ID"' EXIT

# case -> kind | sections (the TASK_SECTIONS entry the writer lays out)
CASES="f61:valuation f111:cashflow"

# --- U outTask units (always run) ------------------------------------------------------------------------------
U() { node -e "const m=require('$HERE/ask-shape.js'),S={tables:[{file:'Query1Input.xlsx'}]};$1"; }
ok "U valuation: intrinsic value via DCF"   U "const t=m.outTask('Calculate the intrinsic value of the company using a discounted cash flow model',S);process.exit(t&&t.kind==='valuation'&&t.sections.includes('Terminal value')?0:1)"
ok "U cashflow: after-tax constant dollars" U "const t=m.outTask('Compute the after-tax cash flow generated in constant dollars',S);process.exit(t&&t.kind==='cashflow'&&t.sections.includes('Constant-dollar cash flow')?0:1)"
ok "U forecast stays forecast"              U "const t=m.outTask('Forecast next year sales by month',S);process.exit(!t||t.kind!=='valuation'&&t.kind!=='cashflow'?0:1)"
ok "U plain lookup -> no sections"          U "const t=m.outTask('What is the total revenue in 2025?',S);process.exit(!t||!Array.isArray(t.sections)?0:1)"

# --- A / W / M per hc3b case -------------------------------------------------------------------------------------
cat > "$T/mock.js" <<'MOCK_END'
// mock /excelRunJs (af03 S7 style) + task/final lines; mode: new (sections laid out now) | had (already on the sheet)
const m=require(process.env.W);const [ask,mode]=process.argv.slice(2);let posts=0;
const post=async(p)=>{posts++;let ex={};try{ex=JSON.parse(require('fs').readFileSync(ask+'/officejs/stats.json','utf8')).expect||{}}catch(_){}
 const out=[JSON.stringify({verify:{errors:0,sheets:{}}})];const rx=/const RX=(\{[^}]*\})/.exec(p);
 if(rx){const X=JSON.parse(rx[1]);out.push(JSON.stringify({readback:{sheet:X.sheet,at:X.at,rows:Number.isInteger(ex.rows)?ex.rows:X.h-1,extra:0,sums:ex.sums||{},formulas:(ex.fp||[]).map(([i,j])=>i+','+j)}}))}
 const sec=/,SEC=(\[[^\]]*\]),TI=/.exec(p);
 if(sec){const S=JSON.parse(sec[1]);out.push(JSON.stringify({task:{sheet:'x',at:mode==='had'?null:'F3',wrote:mode==='had'?[]:S,had:mode==='had'?S:[]}}))}
 if(p.includes('{final:F}'))out.push(JSON.stringify({final:{sheet:'x',ok:true,miss:[],fixed:[]}}));
 return {success:true,consoleOutput:out};};
const w=process.stdout.write.bind(process.stdout);process.stdout.write=()=>true;
m.mainApply({apply:ask},post).then(r=>{process.stdout.write=w;const j=JSON.parse(require('fs').readFileSync(ask+'/apply.json','utf8'));
 console.log(JSON.stringify({apply:r.apply,task_block:!!r.task_block,task:r.task||null,next:r.next,file:{apply:j.apply,readback:j.readback,task:j.task||null}}));});
MOCK_END
for ck in $CASES; do
  c="${ck%%:*}"; k="${ck#*:}"; n="${c#f}"
  row="$(jq -c --arg id "finbench:$n" 'select(.case_id==$id)' "$HC3B" 2>/dev/null | head -1)"
  [ -n "$row" ] && [ -f "$WB/$(jq -r .workbook <<<"$row")" ] || { sk "$c corpus absent"; continue; }
  d="$T/$c"; mkdir -p "$d"; cp "$WB/$(jq -r .workbook <<<"$row")" "$d/"
  bash "$HERE/prg-ask.sh" "$d" "Use ctxcore (ASK, then WRITE) to answer from the attached files. $(jq -r .utterance <<<"$row")" > "$T/$c.json" 2>"$T/$c.err"
  A="$(jq -r '.ask_dir // empty' "$T/$c.json" 2>/dev/null)"
  ok "A $c out.task.kind=$k with sections + requires, out.sheet set" jq -e --arg k "$k" '.out.task.kind==$k and (.out.task.sections|length)>=4 and (.out.task.requires|length)>=1 and (.out.sheet|type)=="string" and (.out.sheet|test("^ctxcore";"i")|not)' "$A/answer.json"
  [ -f "$W" ] || { sk "$c W/M (no writer)"; continue; }
  node "$HERE/test/task-block-run.js" "$W" "$A/answer.json" > "$T/$c.w" 2>&1
  ok "W $c sections laid out on out.sheet (bold labels, in order)" jq -e --slurpfile a "$A/answer.json" '.tj and .t1.sheet==$a[0].out.sheet and .t1.wrote==$a[0].out.task.sections and ([.sheet[]|select(.!=null)|.[]|select(type=="string")] as $v | all($a[0].out.task.sections[]; . as $s | $v|index($s)!=null))' "$T/$c.w"
  ok "W $c lay-out is idempotent (2nd run writes 0, has all)" jq -e '.t2.wrote==[] and (.t2.had|length)==(.t1.wrote|length)' "$T/$c.w"
  ok "W $c final: every empty section is a miss"   jq -e '(.t1.wrote|length)==([.f1.miss[]|select(startswith("section empty: "))]|length)' "$T/$c.w"
  ok "W $c final: a figure under each section clears the section misses" jq -e '[.f2.miss[]|select(startswith("section "))]==[]' "$T/$c.w"
  for md in new had; do W="$W" node "$T/mock.js" "$A" "$md" > "$T/$c.m.$md" 2>"$T/$c.m.$md.err"; done
  [ -n "${KEEP:-}" ] && cp "$T/$c".m.* /tmp/e5a2/
  ok "M $c sections laid out -> apply incomplete, readback.ok false (task_block)" jq -e --arg k "$k" '.apply=="incomplete" and .task_block and .task.kind==$k and .file.apply=="incomplete" and .file.readback.ok==false and (.file.readback.why|test("task_block"))' "$T/$c.m.new"
  ok "M $c next = TASK $k quoting every section and every requires sentence" node -e "const r=JSON.parse(require('fs').readFileSync('$T/$c.m.new','utf8')),a=JSON.parse(require('fs').readFileSync('$A/answer.json','utf8')).out.task;process.exit(r.next.startsWith('TASK $k')&&a.sections.every((x)=>r.next.includes('\"'+x+'\"'))&&[].concat(a.requires).every((x)=>r.next.includes(x))?0:1)"
  ok "M $c sections already on the sheet -> no task_block (finalArtifactJs judges)" jq -e '.task_block==false and .file.task.kind!=null and (.next|startswith("TASK")|not)' "$T/$c.m.had"
done
echo "== ask-write-126e5: pass=$pass fail=$fail skip=$skip"
[ "$fail" = 0 ]

#!/usr/bin/env bash
# plan 126 E5a (f127 + f93, writer side, 0 model calls): the handed-off block on out.sheet is LIVE formulas over the
# source ranges of the same workbook, not output-only values and not `'=...` literal text.
#  W1 f93  (finbench:93, Rent): formula-text cells (bin2md block without a cell map, `LRP "Buy"__b1`) and cross-sheet
#     refs ('LRP "Buy"'!B4, 'KPI Dash "Buy"'!E20) go live on the real sheet names; 0 `'=` literal cells.
#  W2 f127 (finbench:127, Sales -> Gross Revenue): refs to unwritten source cells ('Source 1 | Web Site Data'!C82,
#     'Source 2 | Financial Data'!K5) keep the formula live (sheet-qualified) instead of freezing the cached value.
#  W3 both: numFmt on the value cells, title/header rows bold, sheet = out.sheet (block built when the input lacks it).
#  W4 both: mock /excelRunJs apply -> the written chunks carry the live formulas (g.formulas) and apply passes.
#  W5 controls: CTXCORE_SRC_REFS=0 -> old behaviour (fewer live); rebaseFormula keeps "..." literals and quoted
#     sheet names holding `"` apart.
set -u; H="$(cd "$(dirname "$0")/.." && pwd)"; pass=0; fail=0
OA="${OA:-/workspace/OfficeAgent}"; M="$OA/agents/excel-agent/src/prompts/1.0.0/scripts/ctxcore-officejs.js"
ok(){ if [ "$2" = "$3" ]; then pass=$((pass+1)); echo "PASS $1 ($2)"; else fail=$((fail+1)); echo "FAIL $1 got=$2 want=$3"; fi; }
[ -f "$M" ] || { echo "SKIP no $M"; exit 0; }
command -v bin2md >/dev/null || { echo "SKIP no bin2md"; exit 0; }
SUB=/workspace/EAEval_Codebase/subset/hc3b.jsonl
WBR=/workspace/datasets/CopilotDatasets/excel-copilot/evaluation/canonical-datasets/workbooks/excel-copilot/shared-tests
[ -f "$SUB" ] || { echo "SKIP no $SUB"; exit 0; }
W=$(mktemp -d); trap 'rm -rf "$W" "$HOME/.copilot/session-state/$COPILOT_AGENT_SESSION_ID"' EXIT
export COPILOT_AGENT_SESSION_ID=ask126e5-$$; mkdir -p "$HOME/.copilot/session-state/$COPILOT_AGENT_SESSION_ID/files"
export PRG_ASK_NO_MODEL=1 PRG_ASK_PLAN_CACHE=0
P="Use ctxcore (ASK, then WRITE) to answer from the attached files."
run(){ # run case name -> $W/<name>.json ; 1 = SKIP
  local c=$1 n=$2 j wb u
  j="$(jq -c --arg c "$c" 'select(.case_id==$c)' "$SUB" | head -1)"; wb="$(jq -r '.workbook // empty' <<<"$j")"
  u="$(jq -r '.utterance // empty' <<<"$j")"
  [ -n "$wb" ] && [ -f "$WBR/$wb" ] || { echo "SKIP $c (no workbook)"; return 1; }
  mkdir -p "$W/$n"; cp "$WBR/$wb" "$W/$n/"
  "$H/prg-ask.sh" "$W/$n" "$P $u" > "$W/$n.json" 2> "$W/$n.err"; ok "rc.$n" $? 0
}
# stat name [env] -> JSON {sheet,want,live,lit,fmt,bold,src,rows}
stat(){ env "${@:2}" node -e '
const m=require(process.argv[1]);const fs=require("fs");const s=JSON.parse(fs.readFileSync(process.argv[2]));
const a=JSON.parse(fs.readFileSync(s.ask_dir+"/answer.json"));for(const q of a.sql||[])if(q&&typeof q==="object")q.truncated=false;
const p=m.planAnswer(a,{maxRows:-1,artifacts:a.artifacts_dir});const fl=p.rows.flat().filter(v=>typeof v==="string");
const live=fl.filter(v=>v[0]==="=");
console.log(JSON.stringify({sheet:p.sheet,want:(a.out||{}).sheet||null,live:live.length,lit:fl.filter(v=>v.startsWith("\x27=")).length,
 xs:live.filter(v=>/!\$?[A-Z]+\$?\d/.test(v)).length,bad:live.filter(v=>/__b\d+/.test(v)).length,
 fmt:p.stats.out?p.stats.out.fmt:0,bold:(p.bold||[]).length,src:p.stats.src||0,rows:p.stats.rows}))' "$M" "$W/$1.json"; }
# mock apply name -> JSON {apply,formulas}: count live formulas in the posted chunks
# (a copy of the ask dir with the cap flags cleared = what the one re-ask the writer asks for returns)
apply(){ local d; d="$W/$1.apply"; rm -rf "$d"; cp -r "$(jq -r .ask_dir "$W/$1.json")" "$d"
  jq '(.sql[]? | select(type=="object")) |= (.truncated=false)' "$d/answer.json" > "$d/a.tmp" && mv "$d/a.tmp" "$d/answer.json"
  node -e '
const m=require(process.argv[1]);const fs=require("fs");const ask=process.argv[2];
let ex={};let nf=0,posts=0;
const post=async(js)=>{posts++;try{ex=JSON.parse(fs.readFileSync(ask+"/officejs/stats.json","utf8")).expect||{}}catch(_){}
 for(const mm of js.matchAll(/"=(?:[^"\\]|\\.)*"/g))nf++;
 const rx=/const RX=(\{[^}]*\})/.exec(js);const out=[JSON.stringify({verify:{errors:0,sheets:{}}})];
 if(rx){const X=JSON.parse(rx[1]);out.push(JSON.stringify({readback:{sheet:X.sheet,at:X.at,rows:Number.isInteger(ex.rows)?ex.rows:X.h-1,extra:0,sums:ex.sums||{},formulas:(ex.fp||[]).map(([i,j])=>i+","+j)}}));}
 return {success:true,consoleOutput:out};};
const w=process.stdout.write.bind(process.stdout);process.stdout.write=()=>true;
m.mainApply({apply:ask},post).then(r=>{process.stdout.write=w;console.log(JSON.stringify({apply:r.apply,formulas:nf,posts}))})
 .catch(e=>{process.stdout.write=w;console.log(JSON.stringify({apply:"err:"+e.message.slice(0,80),formulas:nf}))});' "$M" "$d"; }

for cn in finbench:93=f93 finbench:127=f127; do c=${cn%=*}; n=${cn#*=}
  run "$c" "$n" || continue
  S=$(stat $n); O=$(stat $n CTXCORE_SRC_REFS=0); echo "     $n new=$S"; echo "     $n off=$O"
  ok "W3.sheet.$n" "$(jq -r '.sheet==.want and .want!=null' <<<"$S")" true
  ok "W1W2.lit0.$n" "$(jq -r .lit <<<"$S")" 0
  ok "W1W2.src.$n" "$(jq -r '.src>0 and .xs>0' <<<"$S")" true
  ok "W1W2.realsheet.$n" "$(jq -r .bad <<<"$S")" 0
  ok "W1W2.more_live.$n" "$(jq -n --argjson a "$S" --argjson b "$O" '$a.live>$b.live')" true
  ok "W3.fmt_bold.$n" "$(jq -r '.fmt>0 and .bold>=2' <<<"$S")" true
  ok "W5.off.$n" "$(jq -r '.src' <<<"$O")" 0
  A=$(apply $n); echo "     $n apply=$A"
  ok "W4.apply.$n" "$(jq -r .apply <<<"$A")" pass
  ok "W4.live_written.$n" "$(jq -n --argjson a "$A" --argjson s "$S" '$a.formulas>=$s.live')" true
done
# W1 f93 specifics: 'KPI Dash "Buy"' and 'LRP "Buy"' refs survive live
if [ -s "$W/f93.json" ]; then
  ok "W1.kpi_buy.f93" "$(node -e '
const m=require(process.argv[1]);const fs=require("fs");const s=JSON.parse(fs.readFileSync(process.argv[2]));
const a=JSON.parse(fs.readFileSync(s.ask_dir+"/answer.json"));for(const q of a.sql||[])if(q&&typeof q==="object")q.truncated=false;const p=m.planAnswer(a,{maxRows:-1,artifacts:a.artifacts_dir});
const fl=p.rows.flat().filter(v=>typeof v==="string"&&v[0]==="=");
console.log(fl.some(v=>v.includes("\x27KPI Dash \"Buy\"\x27!"))&&fl.some(v=>v.includes("\x27LRP \"Buy\"\x27!")))' "$M" "$W/f93.json")" true
fi
# W5 rebaseFormula tokenizer units
ok "W5.quoted_sheet" "$(node -e 'const m=require(process.argv[1]);const r=m.rebaseFormula(`\x27KPI Dash "Buy"\x27!E20/1000000`,(s,a)=>`\x27${s}\x27!${a}`);console.log(r.ok&&r.refs===1)' "$M")" true
ok "W5.string_lit" "$(node -e 'const m=require(process.argv[1]);const r=m.rebaseFormula(`IF(A1="x",B2,"it\x27s A1")`,{dr:1});console.log(r.f)' "$M")" 'IF(A2="x",B3,"it'"'"'s A1")'
echo "ask-write-126e5-src: $pass pass, $fail fail"; [ "$fail" = 0 ]

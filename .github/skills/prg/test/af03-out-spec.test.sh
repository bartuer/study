#!/usr/bin/env bash
# plan 121 Phase A -- the output spec (answer.json .out, ask-shape.js --out, 0 model calls) end to end on the af03 legs:
#   S1 extractor units: outTitle / outFmt / fxKinds on the asked wording (always runs)
#   S2 prg-ask (PRG_ASK_NO_MODEL=1) on every af03 leg -> answer.json has .out, and the OA writer (planAnswer) targets
#      out.sheet: 0 legs land on a sheet named ctxcore*                                             (A.1)
#   S3 184 / 1 (money): value cells carry a numFmt; header row bold                                    (A.2)
#   S4 112 / 113 IRR+NPV, 173 SUMIFS: live formulas over the source range, @{i,j} resolved            (A.3)
#   S5 positive controls: --sheet X wins; the same answer without .out -> ctxcore (the old behavior); PRG_ASK_OUTSPEC=0 -> no .out
#   S6 121 E.1: 112 IRR+NPV / 113 NPV live in the WRITTEN chunks with the WACC assumption 0.057 (not 0.1) on every
#      write path c1 took: v3 commits dir (no shape + shaped) and the answer path
#   S7 121 E.2: 224 apply (mock /excelRunJs): block present on readback -> pass; lost once -> rewritten -> pass;
#      absent -> retry once, then apply fail + lost 'no block on readback' in apply.json (loud)
#   S8 121 D: 234/193 carry cf, 155/mfg2_114 a PivotTable, 220/23/78/36 numFmt on >=50% of the written numeric cells
#      (rule03 numfmt) -- normal ask AND all-tables replay; the v3 commits path formats its visible tables too
#   S9 124 A: seven real asks retain derived-task handoff, source boundaries and complete pivot/lookup specs.
#   S10 124 P: 224 contribution / 36 chart / 59 drivers tasks; P.2 flip cases keep their named step (163/193/31/mfg42 kinds,
#      132/112 cached fo -> values)
# Needs the af03 suite at $AF03 and OfficeAgent at $OA; absent -> corpus legs SKIP.
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
AF03="${AF03:-/workspace/datasets/CopilotDatasets/evaluation/excel-copilot/suites/shared-tests/test/af03}"
OA="${OA:-/workspace/OfficeAgent}"
W="$OA/agents/excel-agent/src/prompts/1.0.0/scripts/ctxcore-officejs.js"
pass=0; fail=0; skip=0
ok() { local n="$1"; shift; if "$@" >/dev/null 2>&1; then pass=$((pass+1)); echo "ok   $n"; else fail=$((fail+1)); echo "FAIL $n"; fi; }
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
export COPILOT_AGENT_SESSION_ID="af03-out-test-$$" PRG_ASK_NO_MODEL=1

# --- S1 units ---------------------------------------------------------------------------------------------------
U() { node -e "const m=require('$HERE/ask-shape.js');$1"; }
ok "S1 title: tab named X"      U "process.exit(m.outTitle('Create a new tab named Cycle Time in the workbook',{tables:[]})==='Cycle Time'?0:1)"
ok "S1 fmt: dollars -> currency" U "process.exit(JSON.stringify(m.outFmt('total dollar amount owed')).includes('\$#,##0')?0:1)"
ok "S1 fmt: integers/codes -> non-General (121 D.3)" U "const f=m.outFmt('count of orders per year');process.exit(f.some(r=>r.f==='0'&&new RegExp(r.re).test('year'))&&f.some(r=>r.re==='.'&&!r.frac&&r.f==='#,##0')?0:1)"
ok "S1 fmt: N decimals"           U "process.exit(JSON.stringify(m.outFmt('round to 1 decimal')).includes('#,##0.0\"')?0:1)"
ok "S1 cf: highlight -> scale"    U "process.exit(m.outCf('highlight suppliers that exceed the threshold')&&!m.outCf('list the suppliers')?0:1)"
ok "S1 pivot: X as rows"          U "const p=m.outPivot('Build a pivot with Region as rows and Year as columns, average Sales',{tables:[{columns:[{name:'Region'},{name:'Year'},{name:'Sales'}]}]});process.exit(p&&p.rows[0]==='Region'&&p.cols[0]==='Year'&&p.label==='PivotTable'?0:1)"
ok "S1 fx kinds: IRR+NPV"        U "const k=m.fxKinds('What is the project IRR and NPV?');process.exit(k.has('IRR')&&k.has('NPV')?0:1)"
ok "S1 word-frequency handoff keeps tokenization and ranked output refreshable" U "
const assert=require('node:assert/strict'), schema={tables:[{file:'data.xlsx',sheet:'Input'}]};
for(const q of ['Create a bar chart of the frequency of the top ten most used words in Feedback Text','Show the most common words in Notes','Calculate frequencies of individual tokens']) {
 const task=m.outTask(q,schema), rule=task.requires.find(r=>r.includes('word-frequency pipeline'));
 assert.ok(rule); assert.match(rule,/source-linked Excel formulas/); assert.match(rule,/TEXTSPLIT\\/TOCOL/);
 assert.match(rule,/UNIQUE\\/MAP/); assert.match(rule,/SORTBY\\/TAKE/); assert.match(rule,/do not freeze tokens, vocabulary or ranked labels/);
 assert.equal(task.kind,q.startsWith('Create')?'chart':'calculation');
}
for(const q of ['Create a bar chart of sales frequency by customer','Count words per document']) {
 assert.ok(!(m.outTask(q,schema)||{requires:[]}).requires.some(r=>r.includes('word-frequency pipeline')));
}
assert.equal(m.outTask('Show word frequencies',{tables:[]}),null);
"
ok "S1 163 scope: workbook pin defeats decoy, ambiguous hint fails, unhinted ranking unchanged" python3 - "$HERE" "$T" <<'PY'
import contextlib, hashlib, importlib.util, io, json, os, sqlite3, sys
from pathlib import Path
h, tmp = sys.argv[1:]
s = importlib.util.spec_from_file_location("scope", h + "/prg-scope.py")
m = importlib.util.module_from_spec(s); s.loader.exec_module(m)
p = Path(tmp) / "scopetest"; (p / "scope").mkdir(parents=True)
c = sqlite3.connect(p / "scope/units.db")
c.executescript("CREATE TABLE unit(id INTEGER,name TEXT,nlen REAL,files TEXT);"
                "CREATE TABLE post(term TEXT,unit INTEGER,tf INTEGER,idf REAL);"
                "CREATE TABLE fpost(term TEXT,unit INTEGER,idf REAL);")
c.executemany("INSERT INTO unit VALUES(?,?,1,?)", [
    (0, "finance", json.dumps(["finance__files__Unit3_Query5_Input.xlsx"])),
    (1, "decoy", json.dumps(["decoy__files__ExTable.xlsx"]))])
c.execute("INSERT INTO post VALUES('kpis',1,10,10)"); c.commit(); c.close()
paths = []
for i in (0, 1):
    d = p / "scope/q" / hashlib.sha256(json.dumps([i]).encode()).hexdigest()[:16]
    d.mkdir(parents=True); (d / ".built").touch()
    paths.append(str(d))
def pick(q):
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        rc = m.pick(str(p), tmp, q, 1)
    return rc, output.getvalue().strip()
os.environ["PRG_ASK_WORKBOOK"] = "Unit3_Query5_Input.xlsx"
os.environ.pop("PRG_SCOPE_HINT", None)
assert pick("kpis") == (0, paths[0])
os.environ["PRG_ASK_WORKBOOK"] = "missing.xlsx"
assert pick("kpis") == (4, "")
del os.environ["PRG_ASK_WORKBOOK"]
assert pick("kpis") == (0, paths[1])
assert pick("kpis Unit3_Query5_Input.xlsx") == (0, paths[0])
c = sqlite3.connect(p / "scope/units.db")
c.execute("INSERT INTO unit VALUES(2,'duplicate',1,?)", (json.dumps(["duplicate__files__Unit3_Query5_Input.xlsx"]),))
c.commit(); c.close()
assert pick("kpis Unit3_Query5_Input.xlsx") == (4, "")
os.environ["PRG_SCOPE_HINT"] = "Unit3_Query5_Input.xlsx"
assert pick("kpis") == (4, "")
PY

if [ ! -d "$AF03/cases/S5" ] || [ ! -f "$W" ]; then echo "SKIP S2-S5: no af03 suite ($AF03) or writer ($W)"; echo "pass=$pass fail=$fail skip=4"; [ "$fail" = 0 ]; exit; fi

LEGS="${AF03_LEGS:-finbench_1 finbench_107 finbench_112 finbench_113 finbench_155 finbench_156 finbench_163 finbench_173 finbench_176 finbench_184 finbench_185 finbench_193 finbench_197 finbench_201 finbench_220 finbench_31 finbench_234 finbench_78 manufacturing-bench-dataset_42 manufacturing-bench-dataset_1 manufacturing-bench-dataset_6 moonshot-basic_129}"
ask() { # ask CID [plan] -> $T/CID.json (prg-ask stdout)
  local c="$1" q; q="$(jq -r .query "$AF03/cases/S5/$c/case.json")"
  if [ -n "${2:-}" ]; then PRG_ASK_PLAN_MINROWS=0 PRG_ASK_ANSWER_CACHE=0 PRG_ASK_PLAN="$2" bash "$HERE/prg-ask.sh" "$AF03/files/$c/files" "$q" 2>"$T/$c.err" > "$T/$c.json"
  else PRG_ASK_ANSWER_CACHE=0 bash "$HERE/prg-ask.sh" "$AF03/files/$c/files" "$q" 2>"$T/$c.err" > "$T/$c.json"; fi
}
# replay: all tables (rowid<=40) so the answer has the source rows the writer places (frozen plan, 0 model calls)
replay() { local c="$1" A; A="$(jq -r .artifacts_dir "$T/$c.json")"
  jq '{tables:[.tables[]|select(.sqlname and (.columns|length>0))|{table:.sqlname, where:"t.rowid <= 40"}]}' "$A/schema.prg.json" > "$T/$c.plan"
  ask "$c" "$T/$c.plan"; }
plan() { node -e "const m=require('$W');const fs=require('fs');const a=JSON.parse(fs.readFileSync('$1','utf8'));$2"; }

# --- S2 every leg: .out + writer sheet != ctxcore --------------------------------------------------------------
n=0; bad=""; noout=""
for c in $LEGS; do
  ask "$c"; a="$(jq -r '.ask_dir // empty' "$T/$c.json" 2>/dev/null)/answer.json"
  [ -s "$a" ] || { noout="$noout $c(no-answer)"; continue; }
  jq -e '.out.sheet' "$a" >/dev/null || noout="$noout $c"
  if jq -e '.meta.route == "officejs"' "$a" >/dev/null; then
    echo "     $c -> $(jq -r .out.sheet "$a") (native Office.js)"
    n=$((n+1)); continue
  fi
  # a no-model answer may hold a guard-capped raw pick (plan 51 Y1 refuses it: TRUNCATED) -- the sheet the writer
  # would target is the question here, so un-cap and re-plan, and say so ("capped").
  s="$(plan "$a" "let t='';try{m.planAnswer(a,{maxRows:-1})}catch(e){if(!/cap /.test(e.message))throw e;(a.sql||[]).forEach(x=>{if(x&&typeof x==='object')x.truncated=false});t=' (capped)'}process.stdout.write(m.planAnswer(a,{maxRows:-1}).sheet+t)" 2>"$T/$c.plan.err")" || { echo "     $c plan error: $(head -c 300 "$T/$c.plan.err")"; s=""; }
  echo "     $c -> $s"; n=$((n+1)); case "$s" in ctxcore*|"") bad="$bad $c";; esac
done
echo "     legs=$n ctxcore=[${bad# }] no-out=[${noout# }]"
ok "S2 every leg answer has .out ($n legs)" test -z "$noout"
ok "S2 0 legs target a ctxcore sheet"       test -z "$bad" -a "$n" -gt 0

# --- S3/S4 replays (all tables) -----------------------------------------------------------------------------------
for c in finbench_184 finbench_1 finbench_112 finbench_113 finbench_173; do [ -s "$T/$c.json" ] || ask "$c"; replay "$c"; done
A() { echo "$(jq -r .ask_dir "$T/$1.json")/answer.json"; }
for c in finbench_184 finbench_1; do
  ok "S3 $c numeric value cells carry a numFmt" plan "$(A $c)" "const p=m.planAnswer(a,{});process.exit(p.dates.flat().filter(v=>typeof v==='string'&&!/yy/.test(v)).length>0?0:1)"
  ok "S3 $c header row bold in the write"       plan "$(A $c)" "const p=m.planAnswer(a,{});process.exit(p.bold&&p.bold.includes(1)&&m.buildAnswerChunks(p).join('').includes('font.bold=true')?0:1)"
done
for c in finbench_112:IRR finbench_112:NPV finbench_113:NPV finbench_173:SUMIFS; do
  id="${c%%:*}" f="${c##*:}"
  ok "S4 $id live =$f( in the write, no @{ left" plan "$(A $id)" "const p=m.planAnswer(a,{});const v=p.rows.flat().map(String);process.exit(v.some(x=>x.startsWith('=$f('))&&!v.join('').includes('@{')?0:1)"
done
ok "S4 173 SUMIFS reads SOURCE_DATA, SQL check 118460 beside it" plan "$(A finbench_173)" "const p=m.planAnswer(a,{});const r=p.rows.find(r=>String(r[2]).startsWith('=SUMIFS('));process.exit(r&&/SOURCE_DATA/.test(r[2])&&r[3]===118460?0:1)"

# --- S5 positive controls ------------------------------------------------------------------------------------------
ok "S5 --sheet X wins over out.sheet"         plan "$(A finbench_184)" "process.exit(m.planAnswer(a,{sheet:'X'}).sheet==='X'?0:1)"
ok "S5 same answer without .out -> ctxcore"   plan "$(A finbench_184)" "delete a.out;process.exit(m.planAnswer(a,{}).sheet==='ctxcore'?0:1)"
q="$(jq -r .query "$AF03/cases/S5/finbench_184/case.json")"
PRG_ASK_OUTSPEC=0 PRG_ASK_ANSWER_CACHE=0 bash "$HERE/prg-ask.sh" "$AF03/files/finbench_184/files" "$q" 2>/dev/null > "$T/off.json"
ok "S5 PRG_ASK_OUTSPEC=0 -> answer without .out" bash -c "jq -e '.ask_dir' '$T/off.json' && ! jq -e '.out' \"\$(jq -r .ask_dir '$T/off.json')/answer.json\""

# --- S6 121 E.1: live IRR/NPV + 0.057 reach the written workbook --------------------------------------------------
V3FIX="$OA/agents/excel-agent/tests/fixtures/v3shape4031"
for c in finbench_112 finbench_113; do
  ok "S6 $c out.fx WACC cell = labelled assumption 0.057 (no 0.1)" plan "$(A $c)" "const g=a.out.fx.grid;const w=g.find(r=>/WACC/.test(String(r[0])));process.exit(w&&w[1]===0.057&&/assumption/.test(w[0])&&!g.some(r=>r[1]===0.1)?0:1)"
  fs="IRR NPV"; [ "$c" = finbench_113 ] && fs="NPV"
  for v in noshape shaped; do  # the c1 path: a v3 commits dir + this answer.json -> the fx block is written too
    d="$T/$c.v3$v"; rm -rf "$d"; cp -r "$V3FIX" "$d"
    if [ "$v" = noshape ]; then jq --slurpfile a "$(A $c)" '.out=$a[0].out|del(.shape)' "$V3FIX/answer.json" > "$d/answer.json"
    else jq --slurpfile a "$(A $c)" '.out=$a[0].out' "$V3FIX/answer.json" > "$d/answer.json"; fi
    for f in $fs; do
      ok "S6 $c v3 commits ($v) written chunks: live =$f( + 0.057, no @{" node -e "const m=require('$W');const r=m.buildV3Dir('$d',{});const j=r.scripts.join('');process.exit(j.includes('=$f(')&&j.includes('0.057')&&!j.includes('@{')?0:1)"
    done
  done
  ok "S6 $c v3 (noshape) fx block on out.sheet is the readback target" node -e "const m=require('$W');const r=m.buildV3Dir('$d'.replace(/shaped\$/,'noshape'),{});const a=require('$(A $c)');const e=r.stats.expect;process.exit(r.stats.fx>0&&e&&e.sheet===a.out.sheet?0:1)"
  ok "S6 $c answer path: 0.057 + live =NPV( in the write" plan "$(A $c)" "const p=m.planAnswer(a,{});const v=p.rows.flat();process.exit(v.includes(0.057)&&!v.includes(0.1)&&v.some(x=>String(x).startsWith('=NPV('))?0:1)"
done

# --- S7 121 E.2: 224 block present on readback, else retry once + fail loud ---------------------------------------
ask finbench_224; replay finbench_224
cat > "$T/mock.js" <<'MOCK_END'
// mock /excelRunJs: verify clean; readback = the block (ok) / sheet missing (lost) / missing on the 1st post only (once)
const m=require(process.env.W);const [ask,mode]=process.argv.slice(2);let posts=0;
// (lost runs first: its apply mirrors officejs/stats.json, the expectation 'present' echoes)
// 'present' = the block the writer expects (its rows, formula cells, control totals) -- a real readback.ok
let ex={};try{ex=JSON.parse(require('fs').readFileSync(ask+'/officejs/stats.json','utf8')).expect||{}}catch(_){}
const post=async(js)=>{posts++;const rx=/const RX=(\{[^}]*\})/.exec(js);const out=[JSON.stringify({verify:{errors:0,sheets:{}}})];
 if(rx){const X=JSON.parse(rx[1]);const bad=mode==='lost'||(mode==='once'&&posts<=1);
  out.push(JSON.stringify({readback:bad?{sheet:X.sheet,missing:true}:{sheet:X.sheet,at:X.at,rows:Number.isInteger(ex.rows)?ex.rows:X.h-1,extra:0,sums:ex.sums||{},formulas:(ex.fp||[]).map(([i,j])=>i+','+j)}}));}
 return {success:true,consoleOutput:out};};
const w=process.stdout.write.bind(process.stdout);process.stdout.write=()=>true;
m.mainApply({apply:ask},post).then(r=>{process.stdout.write=w;const j=JSON.parse(require('fs').readFileSync(ask+'/apply.json','utf8'));
 console.log(JSON.stringify({apply:r.apply,lost:r.lost||null,retry:!!r.retry,posts,next:r.next,file:j}));});
MOCK_END
A224="$(jq -r .ask_dir "$T/finbench_224.json")"
for md in lost ok once; do W="$W" node "$T/mock.js" "$A224" "$md" > "$T/m.$md" 2>"$T/m.$md.err"; echo "     224 $md: $(jq -c '{apply,lost,retry,posts}' "$T/m.$md" 2>/dev/null)"; done
ok "S7 224 block present on readback -> apply pass, on out.sheet" jq -e --arg s "$(jq -r .out.sheet "$A224/answer.json")" '.apply=="pass" and .lost==null and .file.readback.ok==true and (.file.sheets|index($s)!=null)' "$T/m.ok"
ok "S7 224 block lost on 1st readback -> rewritten, present -> pass" jq -e '.apply=="pass" and .lost==null and .retry and .file.readback.ok==true' "$T/m.once"
ok "S7 224 block absent -> fail loud (apply.json lost 'no block on readback', next says so)" jq -e '.apply=="fail" and (.lost|test("no block on readback")) and .file.apply=="fail" and (.file.lost|test("no block")) and .file.readback.ok==false and (.next|test("lost"))' "$T/m.lost"

# --- S8 121 D: cf / PivotTable / numFmt on every leg (normal ask + all-tables replay) -------------------------------
RATIO="const p=m.planAnswer(a,{maxRows:-1});let n=0,f=0;p.rows.forEach((r,i)=>{if(i===0||(p.bold||[]).includes(i+1))return;r.forEach((v,j)=>{if(typeof v==='number'||(typeof v==='string'&&v.startsWith('='))){n++;const d=p.dates[i]&&p.dates[i][j];if(typeof d==='string'&&d!=='General')f++}})});"
uncap="(a.sql||[]).forEach(x=>{if(x&&typeof x==='object')x.truncated=false});"
for c in finbench_234 finbench_193 finbench_155 manufacturing-bench-dataset2_114 finbench_220 finbench_23 finbench_78 finbench_36; do
  ask "$c"; cp "$T/$c.json" "$T/$c.n.json"; replay "$c"; cp "$T/$c.json" "$T/$c.r.json"
  for v in n r; do
    a="$(jq -r .ask_dir "$T/$c.$v.json")/answer.json"
    case "$c" in
      finbench_234|finbench_193)
        ok "S8 $c($v) cf in .out and the write (conditionalFormats.add)" plan "$a" "$uncap const p=m.planAnswer(a,{maxRows:-1});process.exit(a.out&&a.out.cf&&p.cf&&p.cf.length&&m.buildAnswerChunks(p).join('').includes('conditionalFormats.add')?0:1)";;
      finbench_155|manufacturing-bench-dataset2_114)
        ok "S8 $c($v) PivotTable in .out and the write (pivotTables.add)" plan "$a" "$uncap const p=m.planAnswer(a,{maxRows:-1});process.exit(a.out&&a.out.pivot&&p.pivot&&p.pivot.label==='PivotTable'&&m.buildAnswerChunks(p).join('').includes('pivotTables.add')?0:1)";;
      *)
        r="$(plan "$a" "$uncap $RATIO process.stdout.write(n?(f/n).toFixed(2):'0')" 2>/dev/null)"; echo "     $c($v) numFmt ratio=$r"
        ok "S8 $c($v) numFmt on >=50% of numeric value cells" awk -v r="${r:-0}" 'BEGIN{exit !(r>=0.5)}';;
    esac
  done
done
ok "S8 v3 commits path: visible table gets numFmt + bold + cf" node -e "const m=require('$W');const s=m.v3OutScripts({out:{sheet:'Out',fmt:[{re:'.',f:'#,##0'}],cf:{kind:'scale'}}},[{type:'table',sheet:'Out',a:'A1',values:[['k','amount'],['a',1],['b',2]]}]).join('');process.exit(s.includes('numberFormat')&&s.includes('font.bold=true')&&s.includes('conditionalFormats.add')?0:1)"
ok "S8 control: no .out -> no extras" node -e "const m=require('$W');process.exit(m.v3OutScripts({},[{type:'table',sheet:'Out',a:'A1',values:[['k'],[1]]}]).length===0&&!m.extrasScript({sheet:'X'})?0:1)"

# --- S9 124 A: all seven actual asks retain their requested task, not a completed source dump ----------------------
for c in finbench_163 finbench_193 finbench_220 finbench_31 finbench_234 manufacturing-bench-dataset_42 finbench_78; do
  ask "$c"
  ok "S9 $c source staging cannot be the completed answer" jq -e '.read.stage_only and .out.task.kind==.read.kind and (.read.requires|length>0)' "$T/$c.json"
  if [ "$c" != finbench_31 ]; then
    ok "S9 $c handoff requires requested computation after staging" grep -q 'Do not stop after applying a source dump' "$T/$c.err"
  fi
done
ok "S9 193 forecast, not avg/dump" jq -e '.read.kind=="forecast" and (.read.requires|join(" ")|contains("future periods"))' "$T/finbench_193.json"
ok "S9 78 capex intensity is a derived ratio" jq -e '.read.kind=="ratio"' "$T/finbench_78.json"
ok "S9 220 ratio covers asked population and every group" jq -e '.read.kind=="ratio" and (.read.requires|join(" ")|contains("asked population"))' "$T/finbench_220.json"
ok "S9 31 native pivot, Account/Date and both summed amounts" jq -e '.out.pivot.rows==["Account","Date"] and .out.pivot.values==["Budgeted Amount","Actual Amount"] and .out.pivot.agg=="Sum"' "$T/finbench_31.json"
ok "S9 234 named sources, target and cf retained" jq -e '.out.sheet=="02 ABC" and .out.cf.kind=="scale" and (.out.task.source_sheets|sort)==["01 PL 2025","Retrieve (Inv)"]' "$T/finbench_234.json"
ok "S9 mfg42 Assumptions stays input; lookup methods any-of" jq -e '.out.sheet!="Assumptions" and (.shape.sheet//"")!="Assumptions" and .out.lookup.any_of==[["XLOOKUP"],["VLOOKUP"],["INDEX","MATCH"]] and .out.lookup.equivalent_join' "$T/manufacturing-bench-dataset_42.json"
ok "S9 source Assumptions template is not implicit output" U "const s={tables:[{file:'x.xlsx',sheet:'Assumptions',template:true,columns:[{name:'Note'}],shape:{rows:0}}]};process.exit(!m.extractShape('Compare actual purchase prices against budgeted prices',s).sheet&&m.extractShape('Write in sheet Assumptions',s).sheet==='Assumptions'?0:1)"
ok "S9 control: scalar lookup has no derived-analysis task" U "process.exit(m.outTask('What is the total revenue in 2025?',{tables:[{file:'x.xlsx'}]})===null?0:1)"
ok "S9 control: explicit lookup method is not broadened to alternatives" U "process.exit(!m.extractOut('Compare price variance using XLOOKUP',{tables:[{file:'x.xlsx'}]},null,'/nonexistent').lookup?0:1)"
q="Create a pivot table. The categories should be Account and Date. The values should be sums of Actual Amount and Budgeted Amount."
PRG_ASK_ANSWER_CACHE=0 bash "$HERE/prg-ask.sh" "$AF03/files/finbench_31/files" "$q" > "$T/native.json" 2>"$T/native.err"
ok "S9 early Office.js route retains full native pivot contract" jq -e '.meta.route=="officejs" and .read.stage_only and .out.pivot.rows==["Account","Date"] and .out.pivot.values==["Actual Amount","Budgeted Amount"]' "$T/native.json"
PRG_ASK_OUTSPEC=0 PRG_ASK_ANSWER_CACHE=0 bash "$HERE/prg-ask.sh" "$AF03/files/finbench_31/files" "$q" > "$T/native-off.json" 2>/dev/null
ok "S9 early Office.js route respects output-spec opt-out" jq -e '.meta.route=="officejs" and (has("out")|not) and (has("read")|not)' "$T/native-off.json"

# --- S10 124 P: onx > offp -- P.1 the two onx regressions (224, 36) + one leg per P.2 flip case with a named step -----
# P.1 224 contribution/top performer: own kind, Contribution header, exclusions, SUMIFS, top flag, fmt + highlight
ok "S10 224 unit: contribution kind + Contribution/SUMIFS/top/format requires" U "const t=m.outTask('Calculate brand Contribution of each of company brands (profit centers), without considering management allocation P&L lines, and identify top performer',{tables:[{file:'x.xlsx'}]});const r=t.requires.join(' ');process.exit(t.kind==='contribution'&&/Contribution/.test(r)&&/SUMIFS/.test(r)&&/top performer/.test(r)&&/number formats/.test(r)&&/Bold/.test(r)?0:1)"
ok "S10 224 unit: top performer asks for a highlight (cf)" U "process.exit(m.outCf('identify top performer')?0:1)"
ok "S10 control: contribution without a ranking stays calculation" U "process.exit(m.outTask('Calculate the contribution margin by product',{tables:[{file:'x.xlsx'}]}).kind==='calculation'?0:1)"
# P.1 36 pie charts: a data block per chart under a metric header + native titled charts + numFmt (no General staging)
ok "S10 36 unit: chart requires block per chart, metric header, native chart, numFmt" U "const t=m.outTask('create a new tab titled \"Pie Charts\", and create pie charts for the four segments showing Customers 1-5 2024E revenue',{tables:[{file:'x.xlsx'}]});const r=t.requires.join(' ');process.exit(t.kind==='chart'&&/one labelled block per chart/.test(r)&&/metric header/.test(r)&&/native chart/.test(r)&&/number formats/.test(r)?0:1)"
# P.2 59 (c2 lost chart/numfmt/cf with no task): key-driver analysis is a derived task with fmt + cf + chart
ok "S10 59 unit: key drivers -> drivers kind with format/highlight/chart requires" U "const t=m.outTask('dig into the Segment sales results and identify the key drivers of the Sales increase',{tables:[{file:'x.xlsx'}]});const r=t.requires.join(' ');process.exit(t.kind==='drivers'&&/formats/.test(r)&&/conditional format/.test(r)&&/chart/.test(r)&&m.outCf('identify the key drivers')?0:1)"
ok "S10 control: plain find has no drivers task" U "process.exit(m.outTask('Find the revenue of the North segment',{tables:[{file:'x.xlsx'}]})===null?0:1)"
# P.3 234 cf x2: the ABC task names the summary/class highlight
ok "S10 234 unit: abc requires the summary/class highlight" U "process.exit(/highlight the summary/.test(m.outTask('Perform an ABC analysis of products',{tables:[{file:'x.xlsx'}]}).requires.join(' '))?0:1)"
for c in finbench_224 finbench_36 finbench_59; do
  ask "$c"
  ok "S10 $c real ask: staged source + derived task handed off" jq -e '.read.stage_only and .out.task.kind==.read.kind and (.read.requires|length>=2)' "$T/$c.json"
  ok "S10 $c handoff names the requirements" grep -q 'Do not stop after applying a source dump' "$T/$c.err"
done
ok "S10 224 real ask: contribution on Brand Contribution with cf" jq -e '.read.kind=="contribution" and .out.sheet=="Brand Contribution" and .out.cf.kind=="scale" and (.read.requires|join(" ")|test("SUMIFS"))' "$T/finbench_224.json"
ok "S10 36 real ask: chart on Pie Charts, block per chart + numFmt" jq -e '.read.kind=="chart" and .out.sheet=="Pie Charts" and (.out.fmt|length>0) and (.read.requires|join(" ")|test("block per chart"))' "$T/finbench_36.json"
ok "S10 59 real ask: drivers task with cf (was no task)" jq -e '.read.kind=="drivers" and .out.cf.kind=="scale"' "$T/finbench_59.json"
# P.2 named steps already pinned by 124 A (S9) -- assert the flip cases keep their kinds
ok "S10 163 flip: ratio kind (decoy scope pinned in S1 163)" jq -e '.read.kind=="ratio"' "$T/finbench_163.json"
ok "S10 193 flip: forecast kind" jq -e '.read.kind=="forecast"' "$T/finbench_193.json"
ok "S10 31 flip: native pivot kind" jq -e '.read.kind=="pivot"' "$T/finbench_31.json"
ok "S10 mfg42 flip: Assumptions input + lookup any-of" jq -e '.out.sheet!="Assumptions" and (.out.lookup.any_of|length==3)' "$T/manufacturing-bench-dataset_42.json"
# P.2 132 / 112 flip: c1 shipped fo formula cells that evaluated #VALUE!/0; 123 A.2 commits their cached values
for c in finbench_132 finbench_112; do
  ask "$c"; A="$(jq -r .artifacts_dir "$T/$c.json")"
  jq '{tables:[.tables[]|select(.sqlname and (.columns|length>0))|{table:.sqlname, where:"t.rowid <= 40"}]}' "$A/schema.prg.json" > "$T/$c.plan"
  PRG_ASK_COMMITS_V3=1 ask "$c" "$T/$c.plan"
  ok "S10 $c flip: cached fo formulas committed as values (123 A.2)" grep -Eq 'prg-ask 123 A\.2: [1-9][0-9]* cached formula value' "$T/$c.err"
done

echo "pass=$pass fail=$fail"
[ "$fail" = 0 ]

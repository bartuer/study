#!/usr/bin/env bash
# plan 125 Phase A (apply-pass gate, 0 model calls; the model plan is simulated with PRG_ASK_PLAN fixtures).
#  A.1 a model-plan answer that is ONE raw-row projection of the source (no WHERE/GROUP BY/agg, all rows) for an ask that
#      names a BUILT artifact (f125 "Create a KPI dashboard", f174 "Compute and compare ... key statistics") ->
#      meta.raw_projection, stderr `prg-ask 125 A.1`, NEXT/summary.md says build (never "reply from its values"), and
#      OA ctxcore --apply (mainApply, stub Excel post) -> apply incomplete, next not "reply now".
#  A.2 controls: the 12 r0 onx PASS cases (keyword path, as run in r0) and model-plan replays of the look-alikes
#      (ad86 "Compare wordcount", cc2 "Consolidate ... calculate total", fb32 "create an income statement") -> no
#      flag, no A.1 line, default NEXT, apply pass.  PRG_ASK_RAWPROJ=0 = off.
# plan 125 Phase D (officejs route is never "reply now"): cc11/cc50/cc62 (118 B.2 / 123 A.3 commanding asks, keyword path)
#  -> meta.route officejs; OA --apply posts 0 scripts (no ask text in A1), apply incomplete, officejs:true, stderr
#  `prg-ask 125 D.1`, next = "not a data ask: build the asked artifact with Office.js ..." (+ real PivotTable line for
#  cc50 only).  Controls formula-sof_3 / cc19: not routed, still write, verdict unchanged.
# plan 125 Phase E (0 model calls): E.1 cc11 officejs route -> summary.md/stderr/OA next carry the FILL rule (the asked
#  lists are the answer; once the "never call it illustrative ..." clause is cut, no "illustrative"/"sample data" remains);
#  E.2 fb57 / fb205 (report asks) -> meta.report, stderr `prg-ask 125 E.2`, NEXT + summary.md line 3 + OA --apply next
#  name the visible Commentary / Summary sheet (all margins, $ and %, one-page print area); no report flag on the
#  12 r0 PASS controls; PRG_ASK_REPORT=0 = off.  (E.3 = bin/h4-wide.sh H4W_STAGGER, checked by its dry-run.)
set -u; H="$(cd "$(dirname "$0")/.." && pwd)"; FX3="$H/test/fixtures/123"; FX="$H/test/fixtures/125"; pass=0; fail=0
ok(){ if [ "$2" = "$3" ]; then pass=$((pass+1)); echo "PASS $1 ($2)"; else fail=$((fail+1)); echo "FAIL $1 got=$2 want=$3"; fi; }
command -v bin2md >/dev/null || { echo "SKIP no bin2md"; exit 0; }
SUB=/workspace/EAEval_Codebase/subset/hc3b.jsonl
WBR=/workspace/datasets/CopilotDatasets/excel-copilot/evaluation/canonical-datasets/workbooks/excel-copilot/shared-tests
OA_JS="${OA_JS:-/workspace/OfficeAgent/agents/excel-agent/src/prompts/1.0.0/scripts/ctxcore-officejs.js}"
[ -f "$SUB" ] || { echo "SKIP no $SUB"; exit 0; }
W=$(mktemp -d); trap 'rm -rf "$W" "$HOME/.copilot/session-state/$COPILOT_AGENT_SESSION_ID"' EXIT
export COPILOT_AGENT_SESSION_ID=ask125-$$; mkdir -p "$HOME/.copilot/session-state/$COPILOT_AGENT_SESSION_ID/files"
export PRG_ASK_NO_MODEL=1 PRG_ASK_PLAN_CACHE=0 PRG_ASK_ANSWER_CACHE=0
P="Use ctxcore (ASK, then WRITE) to answer from the attached files."
# run case name [planfile] [env...] -> $W/<name>.json/.err/.dir; 1 = SKIP
run(){
  local c=$1 n=$2 pl=${3:-} j wb u; shift 3 2>/dev/null || shift $#
  j="$(jq -c --arg c "$c" 'select(.case_id==$c)' "$SUB" | head -1)"; wb="$(jq -r '.workbook // empty' <<<"$j")"
  u="$(jq -r '.utterance // empty' <<<"$j")"
  [ -n "$wb" ] && [ -f "$WBR/$wb" ] || { echo "SKIP $c (no workbook)"; return 1; }
  mkdir -p "$W/$n"; cp "$WBR/$wb" "$W/$n/" 2>/dev/null
  if [ -n "$pl" ]; then
    env PRG_ASK_PLAN="$pl" PRG_ASK_PRECISE_FIRST=1 "$@" "$H/prg-ask.sh" "$W/$n" "$P $u" > "$W/$n.json" 2> "$W/$n.err"
  else env "$@" "$H/prg-ask.sh" "$W/$n" "$P $u" > "$W/$n.json" 2> "$W/$n.err"; fi
  ok "rc.$n" $? 0
  jq -r '.ask_dir // empty' "$W/$n.json" > "$W/$n.dir"
  [ -z "$pl" ] || ok "by.$n" "$(jq -r '.intent.by' "$W/$n.json")" model-plan
}
flag(){ jq -r 'if .meta.raw_projection then "set" else "none" end' "$W/$1.json"; }
a1(){ grep -c 'prg-ask 125 A.1: raw-row projection for a build ask' "$W/$1.err"; }
reply(){ grep -c '^prg-ask next: .*then reply from its values with no other call' "$W/$1.err"; }
# 124 A (read.stage_only) may own NEXT first; either way the 125 raw-projection NEXT is absent off/controls:
rawnext(){ grep -c '^prg-ask next: .*raw projection, apply incomplete' "$W/$1.err"; }
summ(){ local d; d="$(cat "$W/$1.dir")"; [ -s "$d/summary.md" ] && sed -n 3p "$d/summary.md" | grep -Ec 'BUILD the asked|Build the requested' || echo 0; }
# OA mainApply over the real ask dir with a stub Excel post (clean verify + readback of every written row)
APPLY_JS='const k=require(process.argv[1]);process.stdout.write=()=>true;
k.mainApply({apply:process.argv[2],at:"A1",atGiven:false},async(p)=>{const m=/rows:(\d+)/.exec(p);
 return {success:true,consoleOutput:[JSON.stringify({readback:{rows:9999,extra:0,sums:{},formulas:[]}}),JSON.stringify({verify:{errors:0}})]};})
 .then(r=>{require("fs").writeSync(2,JSON.stringify({apply:r.apply,next:r.next,rp:!!r.raw_projection})+"\n")})
 .catch(e=>{require("fs").writeSync(2,JSON.stringify({apply:"throw",next:String(e)})+"\n")});'
apply(){ local d; d="$(cat "$W/$1.dir")"; node -e "$APPLY_JS" "$OA_JS" "$d" 2>&1 >/dev/null | tail -1; }
HAVE_OA=0; [ -f "$OA_JS" ] && command -v node >/dev/null && grep -q raw_projection "$OA_JS" && HAVE_OA=1
[ $HAVE_OA = 1 ] || echo "skip OA apply checks (no raw_projection-aware ctxcore at $OA_JS)"

# ---- A.1: f125 / f174 model-plan raw projections ----
for n in f125 f174; do
  c=finbench:${n#f}
  run "$c" "$n" "$FX3/$n.plan.json" || continue
  ok "A1.flag.$n" "$(flag $n)" set
  ok "A1.log.$n" "$(a1 $n)" 1
  ok "A1.noreply.$n" "$(reply $n)" 0
  ok "A1.summary.$n" "$(summ $n)" 1
  ok "A1.schema.$n" "$(jq -c '.meta.schema_err // []' "$W/$n.json")" '[]'
  if [ $HAVE_OA = 1 ]; then
    A="$(apply $n)"; echo "  apply.$n: $(jq -c '{apply,rp}' <<<"$A")"
    ok "A1.apply.$n" "$(jq -r '.apply' <<<"$A")" incomplete
    ok "A1.nextnotreply.$n" "$(jq -r '.next|test("reply now from `values`")' <<<"$A")" false
  fi
done
ok "A1.verb.f125" "$(jq -r '.meta.raw_projection.verb // empty' "$W/f125.json" 2>/dev/null)" "kpi"
if [ -f "$W/f125.json" ]; then   # off switch
  run finbench:125 off "$FX3/f125.plan.json" PRG_ASK_RAWPROJ=0 && { ok "A1.off.flag" "$(flag off)" none; ok "A1.off.log" "$(a1 off)" 0; ok "A1.off.rawnext" "$(rawnext off)" 0; }
fi

# ---- A.2 controls: model-plan look-alikes (raw projections, but no built-artifact noun / multi-table) ----
for p in ad86:analyze-data:86 cc2:collection-coverage:2 fb32:finbench:32; do
  n=${p%%:*}; c=${p#*:}
  run "$c" "$n" "$FX/$n.plan.json" || continue
  ok "A2.flag.$n" "$(flag $n)" none; ok "A2.log.$n" "$(a1 $n)" 0; ok "A2.rawnext.$n" "$(rawnext $n)" 0
  [ $HAVE_OA = 1 ] && ok "A2.apply.$n" "$(apply $n | jq -r .apply)" pass
done

# ---- A.2 controls: the 12 r0 onx PASS cases as r0 ran them (keyword path) -> untouched ----
for c in finbench:32 analyze-data:86 collection-coverage:62 collection-coverage:2 analyze-data:13 analyze-data:42 \
         analyze-data:385 analyze-data:242 collection-coverage:19 formula-sof:3 finbench:125 finbench:174; do
  n=r0_$(tr ':-' '__' <<<"$c")
  run "$c" "$n" "" || continue
  ok "A2.flag.$n" "$(flag $n)" none; ok "A2.log.$n" "$(a1 $n)" 0
done

# ---- D.1/D.2: officejs-routed commands (118 B.2 / 123 A.3) -> --apply writes nothing, apply != pass, build next ----
# Stub post records every script it is handed: an officejs ask must reach Excel with 0 scripts (no A1 ask-text write).
D_JS='const k=require(process.argv[1]),fs=require("fs"),log=process.argv[3];process.stdout.write=()=>true;
k.mainApply({apply:process.argv[2],at:"A1",atGiven:false},async(p)=>{fs.appendFileSync(log,p+"\n");
 return {success:true,consoleOutput:[JSON.stringify({readback:{rows:9999,extra:0,sums:{},formulas:[]}}),JSON.stringify({verify:{errors:0}})]};})
 .then(r=>{fs.writeSync(2,"\nAPPLY "+JSON.stringify({apply:r.apply,officejs:!!r.officejs,pivot:!!r.pivot,posts:r.posts||0,next:r.next})+"\n")})
 .catch(e=>{fs.writeSync(2,"\nAPPLY "+JSON.stringify({apply:"throw",next:String(e)})+"\n")});'
dapply(){ local d; d="$(cat "$W/$1.dir")"; : > "$W/$1.posts"; node -e "$D_JS" "$OA_JS" "$d" "$W/$1.posts" 2> "$W/$1.aerr" >/dev/null; grep '^APPLY ' "$W/$1.aerr" | tail -1 | cut -c7-; }
HAVE_D=0; [ -f "$OA_JS" ] && command -v node >/dev/null && grep -q 'cluster 125 D.1' "$OA_JS" && HAVE_D=1
[ $HAVE_D = 1 ] || echo "skip D checks (no 125 D.1-aware ctxcore at $OA_JS)"
if [ $HAVE_D = 1 ]; then
  for p in cc11:collection-coverage:11:0 cc50:collection-coverage:50:1 cc62:collection-coverage:62:0; do
    n=d_${p%%:*}; r=${p#*:}; c=${r%:*}; pv=${r##*:}
    run "$c" "$n" "" || continue
    ok "D2.route.$n" "$(jq -r '.meta.route // "-"' "$W/$n.json")" officejs
    A="$(dapply $n)"; echo "  apply.$n: $(jq -c '{apply,officejs,pivot,posts}' <<<"$A")"
    ok "D2.apply.$n" "$(jq -r '.apply' <<<"$A")" incomplete
    ok "D2.officejs.$n" "$(jq -r '.officejs' <<<"$A")" true
    ok "D2.posts.$n" "$(jq -r '.posts' <<<"$A")" 0
    ok "D2.noA1ask.$n" "$(grep -c 'Use ctxcore\|"Make 5\|FilterPivotHierarchy\|Create a rainbow' "$W/$n.posts")" 0
    ok "D2.applyjson.$n" "$(jq -r '.apply' "$(cat "$W/$n.dir")/apply.json")" incomplete
    ok "D2.nextnotreply.$n" "$(jq -r '.next|test("reply now")' <<<"$A")" false
    ok "D2.buildline.$n" "$(jq -r '.next|test("^not a data ask: build the asked artifact with Office\\.js on the source sheet.*self-check each is visible")' <<<"$A")" true
    want=false; [ "$pv" = 1 ] && want=true
    ok "D2.pivotline.$n" "$(jq -r '.next|test("worksheet\\.pivotTables\\.add.*never substitute SUMIFS")' <<<"$A")" $want
    ok "D1.log.$n" "$(grep -c 'prg-ask 125 D.1: officejs route' "$W/$n.aerr")" 1
  done
  # data-ask controls: formula-sof_3 + cc19 are not routed; they still write and their --apply verdict is unchanged
  for p in dsof3:formula-sof:3 dcc19:collection-coverage:19; do
    n=${p%%:*}; c=${p#*:}
    run "$c" "$n" "" || continue
    ok "D2.ctl.route.$n" "$(jq -r '.meta.route // "-"' "$W/$n.json")" -
    A="$(dapply $n)"; echo "  apply.$n: $(jq -c '{apply,officejs,posts}' <<<"$A")"
    # unchanged = same verdict + next as with the D.1 branch disabled (cc19 is incomplete via 124 H, sof3 passes)
    B="$(CTXCORE_OFFICEJS_PASS=1 dapply $n)"
    ok "D2.ctl.apply.$n" "$(jq -r '.apply' <<<"$A")" "$(jq -r '.apply' <<<"$B")"
    [ "$n" = dsof3 ] && ok "D2.ctl.pass.$n" "$(jq -r '.apply' <<<"$A")" pass
    ok "D2.ctl.next.$n" "$(jq -r '.next' <<<"$A")" "$(jq -r '.next' <<<"$B")"
    ok "D2.ctl.officejs.$n" "$(jq -r '.officejs' <<<"$A")" false
    ok "D2.ctl.posted.$n" "$([ "$(jq -r '.posts' <<<"$A")" -ge 1 ] && echo y || echo n)" y
    ok "D2.ctl.nobuild.$n" "$(jq -r '.next|test("not a data ask")' <<<"$A")" false
    ok "D2.ctl.nolog.$n" "$(grep -c 'prg-ask 125 D.1' "$W/$n.aerr")" 0
  done
fi
# ---- E.1: cc11 never hedges the asked lists as illustrative ----
hedge(){ sed 's/never call it[^.]*\.//g' | grep -Eic 'illustrative|sample data|example data|placeholder'; }
fillrule(){ grep -c 'never call it illustrative, sample, example, placeholder or hypothetical'; }
if run collection-coverage:11 e_cc11 ""; then
  d="$(cat "$W/e_cc11.dir")"
  ok "E1.route.cc11" "$(jq -r '.meta.route // "-"' "$W/e_cc11.json")" officejs
  ok "E1.rule.summary.cc11" "$(fillrule < "$d/summary.md")" 1
  ok "E1.rule.log.cc11" "$(grep '^prg-ask 125 E.1' "$W/e_cc11.err" | fillrule)" 1
  ok "E1.nohedge.summary.cc11" "$(hedge < "$d/summary.md")" 0
  ok "E1.nohedge.err.cc11" "$(hedge < "$W/e_cc11.err")" 0
  ok "E1.visible.cc11" "$(grep -c 'Every filled table must be visible' "$d/summary.md")" 1
  if [ $HAVE_D = 1 ] && grep -q 'cluster 125 E.1' "$OA_JS"; then
    A="$(dapply e_cc11)"
    ok "E1.oa.rule.cc11" "$(jq -r .next <<<"$A" | fillrule)" 1
    ok "E1.oa.nohedge.cc11" "$(jq -r .next <<<"$A" | hedge)" 0
    ok "E1.oa.buildline.cc11" "$(jq -r '.next|test("^not a data ask: build the asked artifact with Office\\.js on the source sheet.*self-check each is visible")' <<<"$A")" true
  else echo "skip E1 OA checks (no 125 E.1-aware ctxcore at $OA_JS)"; fi
fi
# ---- E.2: fb57 / fb205 report asks -> the next names a visible summary/commentary sheet ----
rnext(){ grep '^prg-ask next: ' "$W/$1.err" | grep -Ec "REPORT \(125 E.2\): the deliverable is a visible \"$2\" sheet.*ALL margins.*BOTH \\\$ and % columns.*one-page print area"; }
for p in fb57:finbench:57:Commentary fb205:finbench:205:Summary; do
  n=e_${p%%:*}; r=${p#*:}; c=${r%:*}; sh=${r##*:}
  run "$c" "$n" "" || continue
  ok "E2.flag.$n" "$(jq -r '.meta.report.sheet // "none"' "$W/$n.json")" "$sh"
  ok "E2.log.$n" "$(grep -c "^prg-ask 125 E.2: report ask: .* -> build a visible $sh sheet" "$W/$n.err")" 1
  ok "E2.next.$n" "$(rnext $n "$sh")" 1
  ok "E2.noreply.$n" "$(reply $n)" 0
  ok "E2.summary.$n" "$(sed -n 3p "$(cat "$W/$n.dir")/summary.md" | grep -c "visible \"$sh\" sheet")" 1
  # meta.report adds no schema violation (fb205's 124 A stage_only answer has 5 pre-existing sql/hdr_row ones, E.2 off too)
  ok "E2.schema.$n" "$(jq -c '[.meta.schema_err // [] | .[] | select(.path|test("^/meta"))]' "$W/$n.json")" '[]'
  if [ $HAVE_D = 1 ] && grep -q 'cluster 125 E.2' "$OA_JS"; then
    A="$(dapply $n)"; echo "  apply.$n: $(jq -c '{apply,posts}' <<<"$A")"
    ok "E2.oa.next.$n" "$(jq -r '.next|test("REPORT \\(125 E\\.2\\): the deliverable is a visible \"'"$sh"'\" sheet.*one-page print area")' <<<"$A")" true
    ok "E2.oa.notreplynow.$n" "$(jq -r '.next|test("reply now from `values`")' <<<"$A")" false
  else echo "skip E2 OA checks (no 125 E.2-aware ctxcore at $OA_JS)"; fi
done
[ -f "$W/e_fb57.json" ] && run finbench:57 e_off "" PRG_ASK_REPORT=0 && {
  ok "E2.off.flag" "$(jq -r '.meta.report // "none"' "$W/e_off.json")" none; ok "E2.off.log" "$(grep -c 'prg-ask 125 E.2' "$W/e_off.err")" 0; }
# controls: the 12 r0 PASS cases (A.2 above) and the D.2 data-ask controls carry no report flag / REPORT next
for n in $(cd "$W" && ls r0_*.json d_*.json dsof3.json dcc19.json 2>/dev/null | sed 's/\.json$//'); do
  ok "E2.ctl.$n" "$(jq -r '.meta.report // "none"' "$W/$n.json")/$(grep -c 'REPORT (125 E.2)' "$W/$n.err")" none/0
done
echo "ask-hc3b-125: pass=$pass fail=$fail"
[ "$fail" = 0 ]

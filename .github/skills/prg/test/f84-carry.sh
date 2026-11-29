#!/usr/bin/env bash
# plan 84 A.2 gate: a source formula's `f` survives every prg-ask path (model-free, fixed agent plan).
#   fixture fixtures/f84.xlsx (A.1, built by fixtures/f84.mk.py); truth = the 7 formula cells the plan returns
#   (T!D2:D4 shared B*C fill-down, T!F2 cross-sheet, T!F3 structured+name, S!D2:D3 [#This Row]) and the
#   text cell T!A4 "=fig" (no f).  RED until 54 B (bin2md --query f, ask-groups f) and 84 B.0 (shared children f).
#  T1 cells   PRG_ASK_CELLS=flat: every formula cell has its exact f (no leading =)
#  T2 groups  PRG_ASK_CELLS=groups | ask-groups.js --expand: same
#  T3 text    T!A4 "=fig" carries no f, in both modes
#  T4 seam    fixtures/f84.answer.json (OA 54 C / 84 E.3 contract) == this run's cells  (F84_REGEN=1 rewrites it)
# 84 C (jq/ask-refs.jq), one mode per done_when:
#  f84-carry.sh refs  R1 flat+groups .refs = table Sales + name Rate, nothing else (Rate needs bin2md 84 B.1 k=name)
#                     R2 the same jq over a synthetic k=name row (logic, independent of B.1)
#  f84-carry.sh fo    O1 T!D2..D4 (B*C, carried) no fo; T!F2 S!D5 (S!D5 not carried) fo:1; T!F3 (Rate not carried) fo:1
#                     O2 S!D5 carried (synthetic cell) -> T!F2 no fo;  O3 fo survives groups --expand
#  both also diff the seam's fo/refs against fixtures/f84.answer.json
MODE="${1:-carry}"
set -u
HERE="$(cd "$(dirname "$0")/.." && pwd)"; FX="$HERE/test/fixtures"
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
mkdir "$T/d"; cp "$FX/f84.xlsx" "$T/d/"
jq -n '{terms:[],tables:[{table:"f84_xlsx_t",where:""},{table:"f84_xlsx_s",where:""}]}' > "$T/p.json"
TRUTH='{"T!D2":"B2*C2","T!D3":"B3*C3","T!D4":"B4*C4","T!F2":"S!D5","T!F3":"SUM(Sales[amt])*Rate",
 "S!D2":"Sales[[#This Row],[qty]]*Sales[[#This Row],[px]]","S!D3":"Sales[[#This Row],[qty]]*Sales[[#This Row],[px]]"}'
ask() { PRG_ASK_CELLS="$1" PRG_ASK_NO_MODEL=1 PRG_ASK_NO_BUDGET=1 PRG_ASK_PLAN="$T/p.json" PRG_ASK_OUT="$T/a.$1.json" \
          COPILOT_AGENT_SESSION_ID= "$HERE/prg-ask.sh" "$T/d" "amt total" >/dev/null 2>"$T/e.$1"; }
ask flat; ask groups
node "$HERE/ask-groups.js" --expand < "$T/a.groups.json" > "$T/a.exp.json" 2>>"$T/e.groups"
pass=0; fail=0
ok() { local n="$1"; shift; if "$@" >/dev/null 2>&1; then echo "PASS $n"; pass=$((pass+1)); else echo "FAIL $n"; fail=$((fail+1)); fi; }
# per-mode report of what is missing, so a red gate names the culprit
miss() { jq -r --argjson t "$TRUTH" '[.cells[]|{k:"\(.sheet)!\(.a)",f}] as $c | $t|to_entries[]
  | .key as $k | .value as $f | ([$c[]|select(.k==$k)][0].f // "MISSING") as $g | select($g!=$f) | "  \($k): want \($f) got \($g)"' "$1"; }
carries() { jq -e --argjson t "$TRUTH" '[.cells[]|{k:"\(.sheet)!\(.a)",f}] as $c
  | all($t|to_entries[]; .key as $k | .value as $f | any($c[]; .k==$k and .f==$f))' "$1"; }
SEAM='{cells:[.cells[]|{q,sheet,a,src,col,v}+(if .f then {f} else {} end)+(if .fo then {fo} else {} end)]}+(if .refs then {refs:(.refs|{names:[.names[]|{name,ref}],tables:[.tables[]|{name,ref,cols}]})} else {} end)'
if [ "$MODE" = refs ] || [ "$MODE" = fo ]; then
  REFS="$HERE/jq/ask-refs.jq"; O="$(jq -r .artifacts_dir "$T/a.flat.json")"
  jq -c '(select(.k=="table" or .k=="name"))+{file:"f84.xlsx"}' "$O/f84.xlsx.prg.jsonl" > "$T/meta"
  if [ "$MODE" = refs ]; then
    names() { jq -ce '[.refs.tables[].name]==["Sales"] and [.refs.names[].name]==["Rate"]' "$1"; }
    ok R1.flat   names "$T/a.flat.json"
    ok R1.groups names "$T/a.groups.json"
    echo "  got $(jq -c '{t:[.refs.tables[]?.name],n:[.refs.names[]?.name]}' "$T/a.flat.json")  (k=name rows in sidecar: $(jq -s 'map(select(.k=="name"))|length' "$T/meta"))"
    jq -nc '{k:"name",name:"Rate",ref:"S!$G$1",file:"f84.xlsx"}, {k:"name",name:"Unused",ref:"T!$A$1",file:"f84.xlsx"}' > "$T/meta.n"
    jq 'del(.refs)|.cells|=map(del(.fo))' "$T/a.flat.json" > "$T/bare.json"
    ok R2.synth  names <(jq -c --slurpfile meta <(cat "$T/meta" "$T/meta.n") -f "$REFS" "$T/bare.json")
    ok R3.nof    jq -e 'has("refs")|not' <(jq -c 'del(.refs)|.cells|=map(del(.f,.fo))' "$T/a.flat.json" | jq -c --slurpfile meta "$T/meta" -f "$REFS")
  else
    fo() { jq -r '[.cells[]|select(.sheet=="T" and (.a|IN("D2","D3","D4","F2","F3")))|"\(.a)=\(.fo//0)"]|sort|join(" ")' "$1"; }
    ok O1.flat   test "$(fo "$T/a.flat.json")" = "D2=0 D3=0 D4=0 F2=1 F3=1"
    ok O3.groups test "$(fo "$T/a.exp.json")" = "D2=0 D3=0 D4=0 F2=1 F3=1"
    echo "  got $(fo "$T/a.flat.json")"
    jq '.cells += [{q:9,r:2,c:1,v:"50",a:"D5",f:"SUM(D2:D3)",src:"x",col:"amt",file:"f84.xlsx",sheet:"S"}] | del(.refs)|.cells|=map(del(.fo))' "$T/a.flat.json" > "$T/s.json"
    ok O2.Scarry jq -e '[.cells[]|select(.sheet=="T" and .a=="F2")][0]|has("fo")|not' <(jq -c --slurpfile meta "$T/meta" -f "$REFS" "$T/s.json")
  fi
  # seam: the contract's fo per formula address (or its refs) == this run's (address-keyed, so 84 B.0's D3/D4 f do not matter here)
  if [ "$MODE" = fo ]; then K='[.cells[]|select(.f)|"\(.sheet)!\(.a)"]'
    ok FO.seam diff <(jq -c '[.cells[]|select(.f)|{k:"\(.sheet)!\(.a)",fo}]|sort_by(.k)' "$FX/f84.answer.json") \
      <(jq -c --argjson k "$(jq -c "$K" "$FX/f84.answer.json")" '[.cells[]|"\(.sheet)!\(.a)" as $a|select($k|index($a))|{k:$a,fo}]|sort_by(.k)' "$T/a.flat.json")
  else ok REFS.seam diff <(jq -S "$SEAM|.refs" "$FX/f84.answer.json") <(jq -S "$SEAM|.refs" "$T/a.flat.json"); fi
  echo "f84-carry $MODE: PASS $pass/$((pass+fail))"; [ "$fail" = 0 ]; exit
fi
ok T1.cells  carries "$T/a.flat.json";  miss "$T/a.flat.json"
ok T2.groups carries "$T/a.exp.json";   miss "$T/a.exp.json"
ok T3.text   jq -se 'all(.[]; any(.cells[]; .sheet=="T" and .a=="A4" and .v=="=fig") and all(.cells[]; .v!="=fig" or (has("f")|not) or .f==null))' "$T/a.flat.json" "$T/a.exp.json"
[ "${F84_REGEN:-}" = 1 ] && jq "{file:\"f84.xlsx\",plan:$(cat "$T/p.json")} + ($SEAM)" "$T/a.flat.json" > "$FX/f84.answer.json"
ok T4.seam   diff <(jq -S "$SEAM" "$FX/f84.answer.json") <(jq -S "$SEAM" "$T/a.flat.json")
echo "f84-carry: PASS $pass/$((pass+fail))"
[ "$fail" = 0 ]

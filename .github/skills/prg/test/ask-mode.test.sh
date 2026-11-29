#!/usr/bin/env bash
# 109 E.5.1 gate: ask output mode (jq/ask-mode.jq + CTXCORE_ASK_MODE in prg-ask.sh).  Offline, no model.
#  M1 rule: the 22 S5 queries match S5.shape.tsv (skipped when the CD dataset is absent)
#  M2 switch unset: answer.json == the answer with CTXCORE_ASK_MODE=answer (no slot, stability rule 2026-10-19c)
#  M3 auto on 1 workbook + build verb -> intent.slots.mode = "read", stderr "mode read (DIRECT)"
#  M4 auto on a QA question -> no mode slot (answer), same bytes as unset
#  M5 read forces the slot; the intent still validates against ask-intent.schema.json
set -u
HERE="$(cd "$(dirname "$0")/.." && pwd)"
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
pass=0; fail=0
ok() { local n="$1"; shift; if "$@" >/dev/null 2>&1; then echo "PASS $n"; pass=$((pass+1)); else echo "FAIL $n"; fail=$((fail+1)); fi; }
TSV=/workspace/askbench-eval/h30.case/109/S5.shape.tsv
CD=/workspace/datasets/CopilotDatasets/evaluation/excel-copilot/suites/shared-tests/test/h30c/cases/S5
if [ -r "$TSV" ] && [ -d "$CD" ]; then
  ok M1.s5_22   bash -c "python3 '$HERE/../askbench/cihc/ask-route.py' --check '$TSV' '$CD' | grep -qx 'agree 22/22'"
else echo "SKIP M1 (no $TSV or $CD)"; fi
mkdir -p "$T/wb"
cp "$HERE/test/fixtures/f84.xlsx" "$T/wb/Book.xlsx"
export PRG_ASK_NO_MODEL=1 PRG_ASK_SCHEMA=off PRG_ASK_INTENT=0
unset CTXCORE_ASK_MODE CTXCORE_POINTER
norm() { jq -S 'del(.ask_dir, .timing_ms, .artifacts_dir, .meta.cache)' "$1"; }
QB="Create a new sheet named Summary with a ranking of each item using SUMIFS formulas"
QA="what is the total amount?"
"$HERE/prg-ask.sh" "$T/wb" "$QB" > "$T/b.unset.json" 2>/dev/null
CTXCORE_ASK_MODE=answer "$HERE/prg-ask.sh" "$T/wb" "$QB" > "$T/b.answer.json" 2>/dev/null
ok M2.same    cmp <(norm "$T/b.unset.json") <(norm "$T/b.answer.json")
ok M2.noslot  bash -c "jq -e '.intent.slots|has(\"mode\")|not' '$T/b.unset.json'"
CTXCORE_ASK_MODE=auto "$HERE/prg-ask.sh" "$T/wb" "$QB" > "$T/b.auto.json" 2> "$T/e3"
ok M3.slot    bash -c "jq -e '.intent.slots.mode==\"read\"' '$T/b.auto.json'"
ok M3.stderr  grep -q "prg-ask: mode read (DIRECT)" "$T/e3"
"$HERE/prg-ask.sh" "$T/wb" "$QA" > "$T/a.unset.json" 2>/dev/null
CTXCORE_ASK_MODE=auto "$HERE/prg-ask.sh" "$T/wb" "$QA" > "$T/a.auto.json" 2>/dev/null
ok M4.same    cmp <(norm "$T/a.unset.json") <(norm "$T/a.auto.json")
CTXCORE_ASK_MODE=read "$HERE/prg-ask.sh" "$T/wb" "$QA" > "$T/a.read.json" 2>/dev/null
ok M5.slot    bash -c "jq -e '.intent.slots.mode==\"read\"' '$T/a.read.json'"
jq '.intent' "$T/a.read.json" > "$T/intent.json"
ok M5.valid   bash -c "[ \"\$(python3 '$HERE/schema/validate.py' intent '$T/intent.json')\" = '[]' ]"
# M6 116 C.2: cluster hint c3/f4/f157/f170 -> DIRECT even for a QA question; no cluster = unchanged
for c in c3 f4 f157 f170; do
  ok M6.$c    bash -c "jq -nec --arg q '$QA' --argjson files '[\"a.xlsx\"]' --arg cluster $c -f '$HERE/jq/ask-mode.jq' | jq -e '.route==\"DIRECT\"'"
done
ok M6.none    bash -c "jq -nec --arg q '$QA' --argjson files '[\"a.xlsx\"]' -f '$HERE/jq/ask-mode.jq' | jq -e '.route==\"ASK\"'"
ok M6.other   bash -c "jq -nec --arg q '$QA' --argjson files '[\"a.xlsx\"]' --arg cluster c7 -f '$HERE/jq/ask-mode.jq' | jq -e '.route==\"ASK\"'"
echo "ask-mode.test: $pass PASS, $fail FAIL"; [ $fail = 0 ]

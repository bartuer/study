#!/usr/bin/env bash
# plan 139 B.2: the SIMPLE bypass (prg-ask 139 B.1, PRG_ASK_BYPASS=1) routes a 1-file / 1-small-table case to
# meta.route=prg-only (sql:[], prg.md inlined, 0 model calls) and every FULL shape (2 files, 2 tables in one file,
# wide table, big prg.md) to the full ask; off = PRG_ASK_BYPASS=0, or unset with no CTXCORE_POINTER (141 F: unset in a
# lane = on).  0 FULL misrouted.
# With the 139 A.3 labels (EAEval report/w7.139.classify.tsv: case<TAB>class...) and the rbcb09 suite on this box,
# CLASSIFY_TSV=... SUITE_FILES=... also routes each labelled case and reports the classifier accuracy vs A.3.
set -u; H="$(cd "$(dirname "$0")/.." && pwd)"; pass=0; fail=0
ok(){ if [ "$2" = "$3" ]; then pass=$((pass+1)); echo "PASS $1 ($2)"; else fail=$((fail+1)); echo "FAIL $1 got=$2 want=$3"; fi; }
command -v bin2md >/dev/null || { echo "SKIP no bin2md"; exit 0; }
W=$(mktemp -d); trap 'rm -rf "$W"' EXIT
export COPILOT_AGENT_SESSION_ID=ask139-$$; mkdir -p "$HOME/.copilot/session-state/$COPILOT_AGENT_SESSION_ID/files"
export PRG_ASK_NO_MODEL=1 PRG_ASK_PLAN_CACHE=0 PRG_ASK_ANSWER_CACHE=0; unset CTXCORE_POINTER PRG_ASK_BYPASS
mk(){ mkdir -p "$W/$1"; }
mk simple; printf 'region,sales\nEast,10\nWest,20\nNorth,5\n' > "$W/simple/sales.csv"
mk twofiles; cp "$W/simple/sales.csv" "$W/twofiles/"; printf 'name,age\nA,3\nB,4\n' > "$W/twofiles/people.csv"
mk wide; { seq -s, 1 40 | sed 's/[0-9]\+/c&/g'; seq -s, 1 40; seq -s, 41 80; } > "$W/wide/wide.csv"
mk cells; { echo 'a,b,c'; for i in $(seq 1 25); do echo "$i,$((i*2)),x$i"; done; } > "$W/cells/cells.csv"  # 26x3=78 > 60
mk big; { echo 'id,txt'; for i in $(seq 1 3000); do echo "$i,row $i of a long table with enough text"; done; } > "$W/big/big.csv"
WB=/workspace/datasets/CopilotDatasets/excel-copilot/evaluation/canonical-datasets/workbooks/excel-copilot/shared-tests/mmqa/1245.xlsx
[ -f "$WB" ] && { mk twotables; cp "$WB" "$W/twotables/"; }
run(){ # dir flag -> route
  PRG_ASK_BYPASS=$2 "$H/prg-ask.sh" "$W/$1" "What is the total?" > "$W/$1.$2.json" 2> "$W/$1.$2.err"
  jq -r '.meta.route // "full"' "$W/$1.$2.json" 2>/dev/null || echo error; }
ok simple.on "$(run simple 1)" prg-only
ok simple.off "$(run simple 0)" full
ok simple.sql "$(jq '.sql|length' "$W/simple.1.json")" 0
ok simple.md "$(jq -r '.meta.prg_md_text|test("East \\| 10")' "$W/simple.1.json")" true
ok simple.summary "$(grep -c 'prg-ask summary:' "$W/simple.1.err")" 1
ok simple.log "$(grep -c '139 B.1: SIMPLE -> prg-only' "$W/simple.1.err")" 1
# 145 C.2: a query that names a formula takes the full ask
r="$(PRG_ASK_BYPASS=1 "$H/prg-ask.sh" "$W/simple" "Create a formula column with the total" 2>"$W/simple.f.err" | jq -r '.meta.route // "full"')"
ok simple.formula "$r" full; ok simple.formula.why "$(grep -c 'not SIMPLE (query names a formula)' "$W/simple.f.err")" 1
for d in twofiles wide cells big ${WB:+twotables}; do [ -d "$W/$d" ] || continue
  ok "$d.on" "$(run "$d" 1)" full; ok "$d.why" "$(grep -c '139 B.1: not SIMPLE' "$W/$d.1.err")" 1; done
# 141 F: PRG_ASK_BYPASS unset in a lane (CTXCORE_POINTER set, no lane file) -> on; unset off-lane -> off
CTXCORE_POINTER="$W/ptr" "$H/prg-ask.sh" "$W/simple" "What is the total?" > "$W/lane.json" 2>/dev/null
ok lane "$(jq -r '.meta.route // "full"' "$W/lane.json")" prg-only
"$H/prg-ask.sh" "$W/simple" "What is the total?" > "$W/nolane.json" 2>/dev/null
ok nolane "$(jq -r '.meta.route // "full"' "$W/nolane.json")" full
# A.3 labels (optional): SIMPLE -> prg-only, FULL -> full; FULL misrouted must be 0
if [ -n "${CLASSIFY_TSV:-}" ] && [ -r "$CLASSIFY_TSV" ] && [ -d "${SUITE_FILES:-}" ]; then
  n=0; agree=0; mis=0; hit=0
  # TSV (EAEval report/w7.139.classify.tsv): bench class set case ...; SUITE_FILES = <suite>/files (case dir = basename)
  while IFS=$'\t' read -r _ cls set c _; do [ "$set" = "${SUITE_SET:-rbcb09}" ] || continue; c=${c##*/}
    cd_="$SUITE_FILES/$c"; [ -d "$cd_/files" ] && cd_="$cd_/files"; [ -d "$cd_" ] || continue; n=$((n+1))
    r="$(PRG_ASK_BYPASS=1 "$H/prg-ask.sh" "$cd_" "What is the total?" 2>/dev/null | jq -r '.meta.route // "full"')"
    { [ "$cls" = SIMPLE ] && [ "$r" = prg-only ]; } || { [ "$cls" = FULL ] && [ "$r" != prg-only ]; } && agree=$((agree+1))
    [ "$cls" = SIMPLE ] && [ "$r" = prg-only ] && { hit=$((hit+1)); [ -n "${BYPASS_LIST:-}" ] && echo "$c" >> "$BYPASS_LIST"; }
    [ "$cls" = FULL ] && [ "$r" = prg-only ] && { mis=$((mis+1)); echo "MISROUTED FULL $c"; }
  done < <(tail -n +2 "$CLASSIFY_TSV")
  echo "A.3 agreement $agree/$n; SIMPLE bypassed $hit"; ok a3.full_misrouted "$mis" 0
fi
echo "ask-139-bypass: $pass pass, $fail fail"; [ "$fail" = 0 ]

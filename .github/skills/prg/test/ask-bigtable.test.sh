#!/usr/bin/env bash
# 93/C gate test: ONE big-table gate (prg-ask.sh BIGTABLE: a workbook sheet with rows*cols > PRG_BIGTABLE_CELLS,
# default 100000; csv/txt tables excluded) over h4-28 (24 non-p54 cases, z-bench.py cases()) + the 4 p54 cases.
#  per case: prg-ask.sh model-free (PRG_ASK_NO_MODEL=1, deterministic) twice -- default and gate forced off
#  (PRG_ASK_BIGTABLE=0).  non-p54: meta.bigtable==0, no sqlite-route line, answer == forced-off answer
#  (minus ask_dir/timing_ms/meta.bigtable).  p54: meta.bigtable==1 + one "prg-ask bigtable:" stderr line.
#  FILL MAP tables (the planner-prompt branch, not reached model-free): the gate's table list is empty on
#  non-p54 and names the big xlsx sheet(s) on p54.
# BIGTABLE_CASES=ID,.. limits the run; prints one TSV row per case.
set -u
export LC_ALL=C
HERE="$(cd "$(dirname "$0")/.." && pwd)"; ROOT="$(cd "$HERE/../../.." && pwd)"
H4="${CIHC_CASES:-/workspace/datasets/CopilotDatasets/evaluation/excel-copilot/suites/shared-tests/test/h4-28/cases}"
[ -d "$H4" ] || { echo "SKIP: $H4 missing"; exit 2; }
T="$(mktemp -d "${TMPDIR:-/tmp}/.bt.XXXXXX")"; trap 'rm -rf "$T"' EXIT
Z_OUT="$T/z" CIHC_CASES="$H4" python3 - "$ROOT/.github/skills/askbench/cihc" > "$T/cases.tsv" <<'EOF'
import sys, importlib.util
spec = importlib.util.spec_from_file_location("zb", sys.argv[1] + "/z-bench.py"); zb = importlib.util.module_from_spec(spec); spec.loader.exec_module(zb)
for c in zb.cases():
    print(f"{c['id']}\t{c['corpus']}")
EOF
for p in p54-consulting-bench-65 p54-finbench-169 p54-finbench-170 p54-supply-chain-bench-123; do
  printf '%s\t%s\n' "$p" "$H4/S4/$p/files" >> "$T/cases.tsv"
done
[ -n "${BIGTABLE_CASES:-}" ] && grep -F -f <(tr , '\n' <<<"$BIGTABLE_CASES") "$T/cases.tsv" > "$T/c" && mv "$T/c" "$T/cases.tsv"
GATE='.tables[]|select(.sqlname and ((.file//"")|test("\\.(xlsx|xlsm|xlsb|xls)$";"i")) and ((.shape.rows//0)*(.columns|length)) > $m)|.sqlname'
N='del(.meta.bigtable,.meta.bytes_full,.ask_dir,.timing_ms)'  # bytes_full counts timing_ms digits (99 Z.fix-a)
pass=0; fail=0; Q="What is the total of the largest numeric column?"
printf 'case\tbigtable\toff\tsame_as_off\troute_line\tfillmap_tables\tverdict\n'
while IFS=$'\t' read -r id dir; do
  [ -d "$dir" ] || { printf '%s\tmissing\n' "$id"; fail=$((fail+1)); continue; }
  PRG_ASK_NO_MODEL=1 PRG_ASK_ANSWER_CACHE=0 PRG_ASK_OUT="$T/on.json" "$HERE/prg-ask.sh" "$dir" "$Q" >/dev/null 2>"$T/on.err"
  PRG_ASK_NO_MODEL=1 PRG_ASK_ANSWER_CACHE=0 PRG_ASK_BIGTABLE=0 PRG_ASK_OUT="$T/off.json" "$HERE/prg-ask.sh" "$dir" "$Q" >/dev/null 2>"$T/off.err"
  b=$(jq '.meta.bigtable' "$T/on.json" 2>/dev/null); bo=$(jq '.meta.bigtable' "$T/off.json" 2>/dev/null)
  if cmp -s <(jq -S "$N" "$T/on.json") <(jq -S "$N" "$T/off.json"); then same=1; else same=0; fi
  rl=$(grep -c '^prg-ask bigtable:' "$T/on.err"); rlo=$(grep -c '^prg-ask bigtable:' "$T/off.err")
  sch="$(jq -r .artifacts_dir "$T/on.json")/schema.prg.json"
  fm=$(jq -r --argjson m "${PRG_BIGTABLE_CELLS:-100000}" "$GATE" "$sch" 2>/dev/null | paste -sd, -)
  case "$id" in
    p54-*) [ "$b" = 1 ] && [ "$bo" = 0 ] && [ "$rl" = 1 ] && [ "$rlo" = 0 ] && [ -n "$fm" ] && v=PASS || v=FAIL ;;
    *)     [ "$b" = 0 ] && [ "$bo" = 0 ] && [ "$same" = 1 ] && [ "$rl" = 0 ] && [ -z "$fm" ] && v=PASS || v=FAIL ;;
  esac
  [ "$v" = PASS ] && pass=$((pass+1)) || fail=$((fail+1))
  printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\n' "$id" "$b" "$bo" "$same" "$rl" "${fm:--}" "$v"
done < "$T/cases.tsv"
echo "ask-bigtable: $pass pass, $fail fail"
[ "$fail" = 0 ]

#!/usr/bin/env bash
# assert-ask-summary.sh -- plan 11 U.1 :test_tool:.  One model-free fixture ask (the soc-17-2111 join fixture of
# test/ask-join-skip.test.sh: FY25 incident log x Origami export, joined on Case # = EventID) and assert the
# $ASK/summary.md it writes:
#   S1 stderr names it: `prg-ask summary: <path>` and the file exists
#   S2 exactly 6 `### ` sections, in order: source intent ingest query answer commits (170 A: source = stage 0)
#   S3 every section carries a pipe table (header + |---| rule)
#   S4 the query section has a `semantic join` row (the join fixture's join_tbl pick)
#   S5 one fenced sql block, and no raw `<` from cell text escaped into a heading (md is plain text)
# plan 11 V.1 -- the same ask again with PRG_STAGE_DIR set:
#   V1 stage.0.source .. stage.5.commits exist, one `prg-ask stage: <name> <path>` stderr line each, in that order
#   V2 their mtimes are in order (each written when its stage finished, not all at the end)
#   V3 "## prg-ask summary\n\n" + their concatenation == summary.md minus its line-3 next step, byte for byte
#   N1 (97 H.1) summary.md line 3 = `**next:** ... --apply <ask dir> ..., then reply`; stderr `prg-ask next: ` the same
# Exit 0 all pass · 1 a check failed · 2 fixture corpus missing.
set -u
HERE="$(cd "$(dirname "$0")/.." && pwd)"; ROOT="$(cd "$HERE/../../.." && pwd)"
CASE="$ROOT/.github/skills/askbench/cihc/S4/soc-17-2111.00_task-21880_v2/case.json"
F="${S4_2111_DIR:-/workspace/datasets/microcosmo/crossapp-cases-1224/cases/soc-17-2111.00_task-21880_v2/files}"
[ -d "$F" ] && [ -f "$CASE" ] || { echo "SKIP: fixture corpus $F or $CASE missing"; exit 2; }
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
pass=0; fail=0
ok() { local n="$1"; shift; if "$@" >/dev/null 2>&1; then echo "PASS $n"; pass=$((pass+1)); else echo "FAIL $n"; fail=$((fail+1)); fi; }

PRG_ASK_NO_MODEL=1 "$HERE/prg-ask.sh" "$F" "$(jq -r .query "$CASE")" > "$T/a.json" 2> "$T/e"
S="$(sed -n 's/^prg-ask summary: //p' "$T/e" | tail -1)"
ok S1.path test -n "$S" -a -s "$S"
[ -s "$S" ] || S=/dev/null
# section name -> its body (until the next ### or EOF)
awk '/^### /{n=$2; print n > "'"$T"'/order"; next} n{print > ("'"$T"'/sec." n)}' "$S"
ok S2.six test "$(paste -sd' ' "$T/order" 2>/dev/null)" = "source intent ingest query answer commits"
ok S3.table.source bash -c "grep -q '^| dir | how | origin | files |\$' '$T/sec.source'"
for s in intent ingest query answer commits; do
  ok "S3.table.$s" bash -c "grep -q '^| stat | value |\$' '$T/sec.$s' && grep -q '^|---|---|\$' '$T/sec.$s' && [ \$(grep -c '^| ' '$T/sec.$s') -ge 3 ]"
done
ok S4.join grep -q '^| semantic join q[0-9]* | .*incidents_fy25.case = origami_export_incidents_20250908_csv.eventid' "$T/sec.query"
ok S5.sqlfence test "$(grep -c '^```sql$' "$S")" = 1
ok S5.nohtml bash -c "! grep -q '^#.*<' '$S'"
# ---- V: PRG_STAGE_DIR (plan 11 V.1) ----
SD="$T/stages"
PRG_STAGE_DIR="$SD" PRG_ASK_NO_MODEL=1 "$HERE/prg-ask.sh" "$F" "$(jq -r .query "$CASE")" > "$T/a2.json" 2> "$T/e2"
S2="$(sed -n 's/^prg-ask summary: //p' "$T/e2" | tail -1)"; [ -s "$S2" ] || S2=/dev/null
NAMES="source intent ingest query answer commits"
ok V1.files bash -c "cd '$SD' && ls stage.0.source.md stage.1.intent.md stage.2.ingest.md stage.3.query.md stage.4.answer.md stage.5.commits.md"
ok V1.stderr test "$(sed -n 's/^prg-ask stage: \([a-z]*\) .*/\1/p' "$T/e2" | paste -sd' ')" = "$NAMES"
ok V1.notmp bash -c "! ls -A '$SD' | grep -q '^\.'"
MT="$(cd "$SD" 2>/dev/null && stat -c '%.9Y' stage.0.source.md stage.1.intent.md stage.2.ingest.md stage.3.query.md stage.4.answer.md stage.5.commits.md 2>/dev/null | paste -sd' ')"
ok V2.mtime_order awk -v m="$MT" 'BEGIN{n=split(m,a," "); if(n!=6) exit 1; for(i=2;i<=6;i++) if(a[i]<a[i-1]) exit 1; exit !(a[1]<a[6])}'
ok V3.concat bash -c "{ printf '## prg-ask summary\n\n'; cat '$SD'/stage.[0-5].*.md; } | cmp -s - <(sed '3,4d' '$S2')"
ok N1.top bash -c "sed -n 3p '$S2' | grep -q '^\*\*next:\*\* node .*ctxcore-officejs.js --apply /.*, then reply\$'"
ok N1.stderr grep -q '^prg-ask next: node .*--apply .*then reply$' "$T/e2"
ok V3.sections test "$(grep '^### ' "$S2" | cut -c5- | paste -sd' ')" = "$NAMES"
echo "--- stage mtimes: $MT"
echo "--- $S"; sed -n '1,12p' "$S"
echo "assert-ask-summary: $pass pass, $fail fail"
[ "$fail" = 0 ]

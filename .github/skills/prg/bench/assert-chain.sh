#!/usr/bin/env bash
# assert-chain.sh -- prg-chain.sh contract (arm 1: host bash, no model).
# Builds a 3-file fixture (csv + xlsx-free, so rows carry no `a`), then:
#   C1 link0 = sql over staff, rows keyed by header col, rowid split out
#   C2 link1 = sql IN @dept --from link0: flow.upstream = [link0.id], rows match
#   C3 NAIVE BASELINE arm: the same question answered by raw bin2md --query
#      with the dept list hand-substituted -> values must be identical
#   C4 JOIN with a same-named key on both sides keeps BOTH ("<src>.dept")
#   C5 @col absent upstream -> exit 6 (never an empty IN ())
#   C6 conservation: every r>=2 cell of the raw stream lands in exactly one row slot
#   C7 ask: an answer.json (optional ARG, else synthesized) -> link, cells conserved
# usage: assert-chain.sh [ANSWER.json]
# Exit: 0 all pass · 1 any FAIL · 2 deps
set -uo pipefail
export LC_ALL=C
HERE="$(cd "$(dirname "$0")/.." && pwd)"; P="$HERE/prg-chain.sh"
for c in jq bin2md; do command -v $c >/dev/null || { echo "need $c"; exit 2; }; done
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
F="$T/fx"; mkdir -p "$F"
printf 'name,dept,qty\nann,ops,10\nbo,eng,20\ncy,ops,30\n' > "$F/staff.csv"
printf 'dept,lead,floor\nops,dana,1\neng,eli,2\nhr,hal,3\n'> "$F/depts.csv"
fail=0; pass=0
ok() { if eval "$2"; then pass=$((pass+1)); echo "PASS $1"; else fail=$((fail+1)); echo "FAIL $1"; fi; }

"$P" sql "$F" "SELECT t.rowid AS _row, t.name, t.dept FROM staff_csv t WHERE t.qty < 25" > "$T/l0" 2>"$T/e0"
ok C1 '[ "$(jq -c "[.rows[]|[.rowid.staff_csv,.row.name.v,.row.dept.v]]" "$T/l0")" = "[[\"1\",\"ann\",\"ops\"],[\"2\",\"bo\",\"eng\"]]" ]'

"$P" sql "$F" "SELECT d.dept, d.lead FROM depts_csv d WHERE d.dept IN @dept ORDER BY d.dept" --from "$T/l0" > "$T/l1" 2>"$T/e1"
ok C2 '[ "$(jq -c "[.flow.upstream[0]==\$id, [.rows[].row.lead.v]]" --arg id "$(jq -r .id "$T/l0")" "$T/l1")" = "[true,[\"eli\",\"dana\"]]" ]'

# naive baseline: a human pastes the list; must give the same values
bin2md --query "$("$HERE/prg-silo.sh" corpus "$F")/case.prg.db" \
  "SELECT d.dept, d.lead FROM depts_csv d WHERE d.dept IN ('eng','ops') ORDER BY d.dept" > "$T/naive"
ok C3 '[ "$(jq -s -c "[.[]|select(.r>=2)|.v]" "$T/naive")" = "$(jq -c "[.rows[]|.row.dept.v,.row.lead.v]" "$T/l1")" ]'

"$P" sql "$F" "SELECT s.rowid AS _a, d.rowid AS _b, s.dept, d.dept FROM staff_csv s JOIN depts_csv d ON s.dept=d.dept WHERE s.name='ann'" > "$T/l2" 2>"$T/e2"
ok C4 '[ "$(jq -c ".rows[0]|[(.rowid|keys), (.row|keys)]" "$T/l2")" = "[[\"depts_csv\",\"staff_csv\"],[\"depts_csv.dept\",\"staff_csv.dept\"]]" ]'

"$P" sql "$F" "SELECT 1 FROM staff_csv WHERE name IN @nope" --from "$T/l0" >/dev/null 2>&1; rc=$?
ok C5 '[ $rc -eq 6 ]'

bin2md --query "$("$HERE/prg-silo.sh" corpus "$F")/case.prg.db" "SELECT s.rowid AS _a, d.rowid AS _b, s.dept, d.dept FROM staff_csv s JOIN depts_csv d ON s.dept=d.dept" > "$T/raw2"
"$P" sql "$F" "SELECT s.rowid AS _a, d.rowid AS _b, s.dept, d.dept FROM staff_csv s JOIN depts_csv d ON s.dept=d.dept" > "$T/l3"
ok C6 '[ "$(jq -s "[.[]|select(.r>=2)]|length" "$T/raw2")" = "$(jq "[.rows[]|(.row|length)+(.rowid|length)]|add" "$T/l3")" ]'

A="${1:-}"
if [ -z "$A" ]; then   # synthesize the answer.json shape prg-ask.sh emits (.cells carry col/src)
  A="$T/answer.json"
  jq -s '{intent:{text:"who is in ops",by:"keyword",slots:{source:"'"$F"'",term:["ops"],task:["find"]}},
          sql:[{q:0,sql:"x",table:"staff_csv"}],
          cells:[.[]|select(.r>=2)|. + {q:0,src:"staff_csv",file:"staff.csv",sheet:null,
                  col:(["rowid","name","dept"][.c-1])}]}' \
    <(bin2md --query "$("$HERE/prg-silo.sh" corpus "$F")/case.prg.db" "SELECT rowid AS _row, name, dept FROM staff_csv WHERE dept='ops'") > "$A"
fi
"$P" ask "$A" > "$T/la" 2>"$T/ea"
ok C7 '[ "$(jq "[.cells[]|select(.r>=2)]|length" "$A")" = "$(jq "[.rows[]|(.row|length)+(.rowid|length)]|add" "$T/la")" ] && [ "$(jq -r .slots.source "$T/la")" = "$(jq -r .intent.slots.source "$A")" ]'

echo "assert-chain: $pass pass, $fail fail"
[ $fail -eq 0 ]

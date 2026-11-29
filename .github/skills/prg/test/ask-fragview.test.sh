#!/usr/bin/env bash
# 117 A.1: a plan that picks a 2-fragment `<stem>__all` VIEW (115 D cd06) -- the name is known (names from
# the db, not the schema) and vexp rewrites the pick to its fragment tables, because a view has no rowid
# (bin2md --query: "no such column: t.rowid") -> hard error -> plan round 2.
set -u
D=$(cd "$(dirname "$0")/.." && pwd); T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
pass=0; fail=0
ok() { echo "ok   $1"; pass=$((pass+1)); }; no() { echo "FAIL $1: $2"; fail=$((fail+1)); }
mkdir -p "$T/in" "$T/mp"
printf 'id,amt\n1,10\n2,20\n' > "$T/in/ledger_a.csv"; printf 'id,amt\n3,30\n4,40\n' > "$T/in/ledger_b.csv"
( cd "$T/in" && B2M_SCOPE_SEP=__ bin2md --corpus "$T/in" >/dev/null 2>&1 )
DB="$T/in/case.prg.db"
sqlite3 "$DB" "select name from sqlite_master where type='view'" | grep -qx 'ledger__all' && ok fixture.view || no fixture.view "no ledger__all"
bin2md --query "$DB" 'SELECT t.rowid AS _row, t.* FROM "ledger__all" t' >/dev/null 2>&1 && no view.rowid "view rowid now works (vexp may be moot)" || ok view.rowid.fails
# run the prg-ask block (names + views + vexp) as-is
MP="$T/mp"; OUT="$T/in"; echo '{"tables":[]}' > "$T/s.json"; MSCH="$T/s.json"
# 117 S.4 it2: vexp spans several lines now -> the block ends at its closing `mv "$1.v" "$1"; }` line
eval "$(sed -n '/^  jq -r .\.tables\[\]\.sqlname \/\/ empty. "\$MSCH" > "\$MP\/names"$/,/"\$1\.v" "\$1"; }$/p' "$D/prg-ask.sh")"
grep -qx 'ledger__all' "$MP/names" && ok names.view || no names.view "$(cat "$MP/names")"
echo '{"tables":[{"table":"ledger__all","where":"t.\"amt\" > 15","cols":["amt"]},{"table":"ledger_a_csv","where":""}]}' > "$MP/plan.1.json"
vexp "$MP/plan.1.json"
got=$(jq -c '[.tables[]|[.table,.where]]' "$MP/plan.1.json")
[ "$got" = '[["ledger_a_csv","t.\"amt\" > 15"],["ledger_b_csv","t.\"amt\" > 15"],["ledger_a_csv",""]]' ] && ok vexp.frags || no vexp.frags "$got"
n=0; for tb in $(jq -r '.tables[].table' "$MP/plan.1.json"); do bin2md --query "$DB" "SELECT t.rowid AS _row, t.* FROM \"$tb\" t" >/dev/null 2>&1 || n=$((n+1)); done
[ "$n" = 0 ] && ok vexp.sql || no vexp.sql "$n failed"
echo "ask-fragview: $pass pass, $fail fail"; [ "$fail" = 0 ]

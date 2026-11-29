#!/usr/bin/env bash
# 141D gate: jq/agg-sql.jq -- a plan agg that carries its own GROUP BY / ORDER BY / LIMIT tail (6/6 replayed
# w6final hard-error retries) builds valid SQL (tail after FROM/WHERE); quoted/parenthesised keywords stay put;
# prg-ask.sh uses agg_sql at the round check and in every model-agg pick.  No model, no net.
set -u
HERE="$(cd "$(dirname "$0")/.." && pwd)"
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
pass=0; fail=0
ok() { local n="$1"; shift; if "$@" >/dev/null 2>&1; then echo "PASS $n"; pass=$((pass+1)); else echo "FAIL $n"; fail=$((fail+1)); fi; }
A() { jq -nr -L "$HERE/jq" --arg a "$1" --arg w "$2" 'include "agg-sql"; agg_sql($a; "x"; $w)'; }
eqs() { [ "$(A "$1" "$2")" = "$3" ]; }
ok G1-tail  eqs 't."c", SUM(t."a") AS s GROUP BY t."c" ORDER BY s DESC LIMIT 3' '' \
  'SELECT MIN(t.rowid) AS _row, t."c", SUM(t."a") AS s FROM "x" t GROUP BY t."c" ORDER BY s DESC LIMIT 3'
ok G2-where eqs 't."c", AVG(t."a") AS m GROUP BY t."c"' ' WHERE t."y" > 1' \
  'SELECT MIN(t.rowid) AS _row, t."c", AVG(t."a") AS m FROM "x" t WHERE t."y" > 1 GROUP BY t."c"'
ok G3-plain eqs 'COUNT(*) AS n' '' 'SELECT MIN(t.rowid) AS _row, COUNT(*) AS n FROM "x" t'
ok G4-quote eqs "SUM(CASE WHEN t.\"k\" = ' ORDER BY' THEN 1 END) AS g" '' \
  "SELECT MIN(t.rowid) AS _row, SUM(CASE WHEN t.\"k\" = ' ORDER BY' THEN 1 END) AS g FROM \"x\" t"
ok G5-paren eqs '(SELECT MAX(s.v) FROM "x" s GROUP BY s.k LIMIT 1) AS top' '' \
  'SELECT MIN(t.rowid) AS _row, (SELECT MAX(s.v) FROM "x" s GROUP BY s.k LIMIT 1) AS top FROM "x" t'
ok G6-colname eqs 't."order_by_date", t."limit_x" AS l' '' 'SELECT MIN(t.rowid) AS _row, t."order_by_date", t."limit_x" AS l FROM "x" t'
# G7: the built SQL runs on a real SQLite (bin2md when present, else python sqlite3)
python3 - "$T/d.db" <<'PY'
import sqlite3,sys; c=sqlite3.connect(sys.argv[1]); c.execute('create table x(c,a)'); c.executemany('insert into x values(?,?)',[('p',1),('q',5),('p',2),('r',4)]); c.commit()
PY
S="$(A 't."c", SUM(t."a") AS s GROUP BY t."c" ORDER BY s DESC LIMIT 2' '')"
run() { python3 -c 'import sqlite3,sys; print(sqlite3.connect(sys.argv[1]).execute(sys.argv[2]).fetchall())' "$T/d.db" "$1"; }
ok G7-runs  test "$(run "$S" | tr -d ' ')" = "[(2,'q',5),(4,'r',4)]"
ok G7-old-failed bash -c "! python3 -c 'import sqlite3,sys; sqlite3.connect(sys.argv[1]).execute(sys.argv[2])' '$T/d.db' 'SELECT MIN(t.rowid) AS _row, t.\"c\", SUM(t.\"a\") AS s GROUP BY t.\"c\" FROM \"x\" t'"
# G8: wired -- no raw "+ .agg + \" FROM" concatenation left in prg-ask.sh model-agg picks / round check
ok G8-wired bash -c "[ \$(grep -c 'agg_sql(' '$HERE/prg-ask.sh') -ge 4 ] && ! grep -q '_row, \" + \\(\\.agg\\|\\.wagg\\|\\\$ga\\) + \" FROM' '$HERE/prg-ask.sh'"
echo "ask-agg-tail-141d: $pass pass, $fail fail"; [ "$fail" = 0 ]

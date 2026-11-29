#!/usr/bin/env bash
# 107/A.1 gate: prg-ask.sh --lint-sql (jq/sql-lint.jq) -- one fixture SQL per rule -> exactly that flag.  No model, no net.
#  L0 clean      : __num aggregate, NUM column compare, '*[0-9]*' guard, TEXT key equality, _row -> no flag, rc 0
#  L1 NUMTEXT    : SUM(CAST(refused col AS REAL)), AVG(TEXT col), TEXT col > 5   (no twin)
#  L2 NUMTWIN    : CAST(amt AS REAL) > 100 when amt__num exists
#  L3 GLOB09     : id GLOB '[0-9]*'
#  L4 KEYCAST    : JOIN ON CAST(a.id AS INTEGER) = CAST(b.code AS INTEGER); CAST(..) IN (SELECT CAST(..))
#  L5 DATETXT    : "when" >= '2024-01-01' when when__dt exists; ISO literal on TEXT w/o __dt is clean, '500' is NUMTEXT
#  L6 NOROW      : SELECT without _row / _row_<x>
#  L7 answer-dir : <OUT>/ask/<qid>.<run>/NN.sql -> schema found at <OUT>/schema.prg.sql; stmt id = NN; rc 1
set -u
HERE="$(cd "$(dirname "$0")/.." && pwd)"
T="$(mktemp -d)"; trap "${KEEP:+:} rm -rf $T" EXIT
pass=0; fail=0
ok() { local n="$1"; shift; if "$@" >/dev/null 2>&1; then echo "PASS $n"; pass=$((pass+1)); else echo "FAIL $n"; fail=$((fail+1)); fi; }
ASK="$HERE/prg-ask.sh"
cat > "$T/schema.prg.sql" <<'EOF'
-- t.xlsx [k]  hdr_row=1 rows=4
CREATE TABLE "t_xlsx_k" (
  "code" TEXT,
  "qty" NUM,
  "label" TEXT
);

-- t.xlsx [m]  hdr_row=1 rows=6
CREATE TABLE "t_xlsx_m" (
  "id" TEXT,
  "amt" TEXT,
  "amt__num" REAL,
  "mixed" TEXT,  --refused: mixed units in one column
  "when" TEXT,
  "when__dt" TEXT,
  "note" TEXT
);
EOF
# lint NAME SQL -> $T/NAME.out (sorted TSV), $T/NAME.rc
lint() { printf '%s\n' "$2" > "$T/$1.sql"; bash "$ASK" --lint-sql "$T/$1.sql" "$T" > "$T/$1.raw" 2>"$T/$1.err"; echo $? > "$T/$1.rc"; sort -u "$T/$1.raw" > "$T/$1.out"; }
# only NAME RULE -> every line has rule RULE, at least one line, rc 1
only() { [ -s "$T/$1.out" ] && [ "$(cut -f1 "$T/$1.out" | sort -u)" = "$2" ] && [ "$(cat "$T/$1.rc")" = 1 ]; }
has() { grep -qxF "$(printf '%s\t%s\t%s\t%s' "$2" "$3" "$4" "${5:-$1}")" "$T/$1.out"; }

lint clean 'SELECT MIN(t.rowid) AS _row, SUM(t."amt__num"), MAX(k."qty") FROM "t_xlsx_m" t JOIN "t_xlsx_k" k ON t."id" = k."code" WHERE k."qty" > 2 AND t."note" GLOB '"'"'*[0-9]*'"'"' AND t."when__dt" >= '"'"'2024-01-01'"'"''
ok L0.clean      bash -c "[ ! -s '$T/clean.out' ] && [ \$(cat '$T/clean.rc') = 0 ]"

lint numtext 'SELECT MIN(t.rowid) AS _row, SUM(CAST(t."mixed" AS REAL)), AVG(k."label") FROM "t_xlsx_m" t, "t_xlsx_k" k WHERE k."label" > 5'
ok L1.only       only numtext NUMTEXT
ok L1.refused    has numtext NUMTEXT t_xlsx_m mixed
ok L1.textagg    has numtext NUMTEXT t_xlsx_k label

lint numtwin 'SELECT t.rowid AS _row, t.* FROM "t_xlsx_m" t WHERE CAST(t."amt" AS REAL) > 100'
ok L2.only       only numtwin NUMTWIN
ok L2.col        has numtwin NUMTWIN t_xlsx_m amt

lint glob09 'SELECT t.rowid AS _row, t."id" FROM "t_xlsx_m" t WHERE t."id" GLOB '"'"'[0-9]*'"'"''
ok L3.only       only glob09 GLOB09
ok L3.col        has glob09 GLOB09 t_xlsx_m id

lint keycast 'SELECT a.rowid AS _row_a, b.rowid AS _row_b FROM "t_xlsx_m" a JOIN "t_xlsx_k" b ON CAST(a."id" AS INTEGER) = CAST(b."code" AS INTEGER)'
ok L4.only       only keycast KEYCAST
ok L4.both       bash -c "grep -q 't_xlsx_m	id' '$T/keycast.out' && grep -q 't_xlsx_k	code' '$T/keycast.out'"
lint keyin 'SELECT t.rowid AS _row FROM "t_xlsx_m" t WHERE CAST(t."id" AS INTEGER) IN (SELECT CAST(k."code" AS INTEGER) FROM "t_xlsx_k" k)'
ok L4.in         only keyin KEYCAST

lint datetxt 'SELECT t.rowid AS _row, t."when" FROM "t_xlsx_m" t WHERE t."when" >= '"'"'2024-01-01'"'"''
ok L5.only       only datetxt DATETXT
ok L5.col        has datetxt DATETXT t_xlsx_m when
# ISO-date literal on a TEXT column without __dt: lexical = chronological (GUIDE 1b), not NUMTEXT; '5' literal still is
lint isotext 'SELECT t.rowid AS _row FROM "t_xlsx_m" t WHERE t."note" BETWEEN '"'"'2025-01-01'"'"' AND '"'"'2025-12-31'"'"' OR '"'"'2024-01-01'"'"' < t."id"'
ok L5.isoclean   bash -c "[ ! -s '$T/isotext.out' ] && [ \$(cat '$T/isotext.rc') = 0 ]"
lint numlit 'SELECT t.rowid AS _row FROM "t_xlsx_m" t WHERE t."note" > '"'"'500'"'"''
ok L5.numlit     has numlit NUMTEXT t_xlsx_m note

lint norow 'SELECT t."id", t."note" FROM "t_xlsx_m" t'
ok L6.only       only norow NOROW
ok L6.tbl        has norow NOROW t_xlsx_m -

mkdir -p "$T/ask/q1.abc"
cp "$T/numtwin.sql" "$T/ask/q1.abc/01.sql"; cp "$T/clean.sql" "$T/ask/q1.abc/02.sql"; cp "$T/norow.sql" "$T/ask/q1.abc/03.sql"
bash "$ASK" --lint-sql "$T/ask/q1.abc" > "$T/dir.out" 2>/dev/null; echo $? > "$T/dir.rc"
ok L7.dir        bash -c "[ \$(cat '$T/dir.rc') = 1 ] && [ \$(wc -l < '$T/dir.out') = 2 ] && grep -qx 'NUMTWIN	t_xlsx_m	amt	01' '$T/dir.out' && grep -qx 'NOROW	t_xlsx_m	-	03' '$T/dir.out'"
ok L7.usage      bash -c "bash '$ASK' --lint-sql '$T/nope' >/dev/null 2>&1; [ \$? = 2 ]"

echo "ask-sql-lint: $pass pass, $fail fail"
[ "$fail" = 0 ]

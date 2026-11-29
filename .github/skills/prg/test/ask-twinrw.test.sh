#!/usr/bin/env bash
# bin2md 15 C.1 gate (117 Z.1 RC1): ask-twinrw.js rewrites a plan filter on a twinned column to the twin
# (model-free).  K1 UPPER(TRIM(c))='C-0007' -> c__key='C7'; K2 LIKE '%c0042%' -> c__key='C42';
# D1 raw date BETWEEN -> c__dt; D2 date(c) >= -> c__dt; S1 correlated EXISTS on a key -> IN (uncorrelated);
# N1 no twin -> untouched; N2 non-canonical literal (a name) -> untouched; N3 EXISTS still correlated -> untouched;
# A1 a "-- clean spec added (tbl): col__dt" line makes the spec-added twin visible (C.3, RC2).
set -u
HERE="$(cd "$(dirname "$0")/.." && pwd)"
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
pass=0; fail=0
ok() { local n="$1"; shift; if "$@" >/dev/null 2>&1; then echo "PASS $n"; pass=$((pass+1)); else echo "FAIL $n"; fail=$((fail+1)); fi; }
cat > "$T/sql" <<'S'
CREATE TABLE "o" (
  "customer" TEXT,
  "customer__key" TEXT GENERATED ALWAYS AS (x),
  "order_date" TEXT,
  "ship_date" TEXT,
  "ship_date__dt" TEXT GENERATED ALWAYS AS (x),
  "name" TEXT
);
CREATE TABLE "c" (
  "customer" TEXT,
  "customer__key" TEXT GENERATED ALWAYS AS (x),
  "region" TEXT
);
-- clean spec added (o): order_date__dt
S
rw() { jq -nc --arg w "$1" '{tables:[{table:"o",where:$w}]}' | node "$HERE/ask-twinrw.js" "$T/sql" | jq -r '.plan.tables[0].where'; }
eqw() { [ "$(rw "$1")" = "$2" ]; }
ok K1 eqw "UPPER(TRIM(t.\"customer\")) = 'C-0007'" "t.\"customer__key\" = 'C7'"
ok K2 eqw "t.customer LIKE '%c0042%'" "t.\"customer__key\" = 'C42'"
ok D1 eqw "t.\"ship_date\" BETWEEN '2024-09-01' AND '2024-09-30'" "t.\"ship_date__dt\" BETWEEN '2024-09-01' AND '2024-09-30'"
ok A1 eqw "date(t.\"order_date\") >= '2024-11-04'" "t.\"order_date__dt\" >= '2024-11-04'"
ok N1 eqw "UPPER(t.\"name\") = 'C-0007'" "UPPER(t.\"name\") = 'C-0007'"
ok N2 eqw "UPPER(TRIM(t.\"customer\")) = 'ACME CORP'" "UPPER(TRIM(t.\"customer\")) = 'ACME CORP'"
S1W=$(rw "EXISTS (SELECT 1 FROM \"c\" b WHERE b.\"customer__key\" = t.\"customer__key\" AND b.\"region\" = 'West')")
ok S1 [ "$S1W" = "t.\"customer__key\" IN (SELECT b.\"customer__key\" FROM \"c\" b WHERE b.\"region\" = 'West')" ]
N3="EXISTS (SELECT 1 FROM \"c\" b WHERE b.\"customer__key\" = t.\"customer__key\" AND b.\"region\" = t.\"name\")"
ok N3 eqw "$N3" "$N3"
ok RW jq -e '.rw|length>=1' <(jq -nc '{tables:[{table:"o",where:"UPPER(TRIM(t.\"customer\")) = '"'"'C-0007'"'"'"}]}' | node "$HERE/ask-twinrw.js" "$T/sql")
echo "ask-twinrw: $pass pass, $fail fail"
[ "$fail" -eq 0 ]

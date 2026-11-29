#!/usr/bin/env bash
# 99 F.1 gate: typed ingest for dates + identifiers, as the ask reads it (model-free, deterministic).
#  D1 COI (S1 soc-43-6014): "expired before the letter date" -> the letter date (November 28, 2023, from the
#     quoted 'COI reminder letter - MERGE MASTER.docx') binds ONE WHERE t."coi_exp__dt" < '2023-11-28' on the
#     Vendors pick; it returns exactly the gold rows A3 A6 A10 A14 (Buckeye, Hartman, Quality Pest, Vertex)
#  D2 PRG_ASK_DATEBOUND=0 -> the old whole-table read (14 rows, no WHERE)
#  D3 no compare word -> no date bound
#  I1 fac1050 (S3-7380): store_id keeps its leading zeros end to end (db TEXT, ask cells '0xxxx')
set -u
HERE="$(cd "$(dirname "$0")/.." && pwd)"
C="/workspace/datasets/microcosmo/crossapp-cases-1224/cases"
F="${COI_DIR:-$C/soc-43-6014.00_task-20280_v1/files}"
G="${FAC_DIR:-$C/soc-15-2031.00_task-7380_v2/files}"
[ -d "$F" ] || { echo "SKIP: corpus dir $F missing"; exit 2; }
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
pass=0; fail=0
ok() { local n="$1"; shift; if "$@" >/dev/null 2>&1; then echo "PASS $n"; pass=$((pass+1)); else echo "FAIL $n"; fail=$((fail+1)); fi; }
export PRG_ASK_CELLS=flat PRG_ASK_NO_MODEL=1
V=vendor_coi_tracking_2023_2024_working_xlsx_vendors
Q="Using the as-of date and merge fields in 'COI reminder letter - MERGE MASTER.docx', put every vendor on the Vendors tab whose COI expired before the letter date onto a 'Merge_Output' sheet: Vendor, First Name, Last Name (split from Contact), Email, COI Exp, and the Source row (Vendors!A<r>:J<r>) each row came from."

PRG_ASK_OUT="$T/a.json" "$HERE/prg-ask.sh" "$F" "$Q" >/dev/null 2>"$T/e"
grep '99F date bound' "$T/e" | sed 's/^/  /'
ok D1.one   jq -e --arg v "$V" '[.sql[]|select(.table==$v)]|length==1' "$T/a.json"
ok D1.where jq -e --arg v "$V" '.sql[]|select(.table==$v)|.sql|endswith(" WHERE t.\"coi_exp__dt\" < '"'"'2023-11-28'"'"'")' "$T/a.json"
ok D1.rows  jq -e --arg v "$V" '(.sql|map(.table)|index($v)) as $q | [.cells[]|select(.q==$q and .col=="vendor" and .r>1)|.a]==["A3","A6","A10","A14"]' "$T/a.json"
ok D1.names jq -e --arg v "$V" '(.sql|map(.table)|index($v)) as $q | [.cells[]|select(.q==$q and .col=="vendor" and .r>1)|.v]==["Buckeye Fire & Safety","Hartman Plumbing","Quality Pest Control","Vertex Electric"]' "$T/a.json"
jq -r --arg v "$V" '.sql[]|select(.table==$v)|"  \(.sql) -> \(.rows_returned)/\(.rows_total) rows"' "$T/a.json"

PRG_ASK_DATEBOUND=0 PRG_ASK_OUT="$T/b.json" "$HERE/prg-ask.sh" "$F" "$Q" >/dev/null 2>/dev/null
ok D2.off   jq -e --arg v "$V" '.sql[]|select(.table==$v)|.filter==null and .rows_returned==14' "$T/b.json"

PRG_ASK_OUT="$T/c.json" "$HERE/prg-ask.sh" "$F" "List every vendor on the Vendors tab with COI Exp and Email." >/dev/null 2>"$T/ce"
ok D3.noword bash -c "! grep -q '99F date bound' '$T/ce'"

if [ -d "$G" ]; then
  ok I1.db jq -se '[.[]|select(.r>1)|.v]==["text","04102"]' <(bin2md --query "$G/case.prg.db" "SELECT typeof(store_id), store_id FROM network_model_validation_v12_km_xlsx_fixed_stores WHERE store_id LIKE '0%' LIMIT 1")
  jq -n '{terms:["1050","W44"],tables:[{table:"backtest_detail_csv",where:"t.\"facility_id\"=1050 AND t.\"week\"='"'"'W44'"'"'",cols:["store_id","day","act_cases"]}]}' > "$T/p.json"
  PRG_ASK_NO_GRAPH=1 PRG_ASK_NO_WIDEN=1 PRG_ASK_TERMS=0 PRG_ASK_NO_JOIN=1 PRG_ASK_NO_WCLOSE=1 \
    PRG_ASK_PLAN="$T/p.json" PRG_ASK_OUT="$T/f.json" "$HERE/prg-ask.sh" "$G" "facility 1050 W44 store-day rows" >/dev/null 2>/dev/null
  ok I1.cells jq -e '[.cells[]|select(.col=="store_id" and .r>1)|.v] as $s | ($s|length)>0 and all($s[]; type=="string" and test("^0[0-9]{4}$"))' "$T/f.json"
else echo "SKIP I1 (no $G)"; fi
echo "datebound: $pass pass, $fail fail"; [ "$fail" = 0 ]

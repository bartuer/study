#!/usr/bin/env bash
# 84 L.9 + J.1 model-free twin check: per ops.json op, sqlite(sql) == expected AND node(js) == expected.
# js runs through the producer's runner ../../../jstwin.js on the CSV rows (numbers typed, header first).
set -u; H="$(cd "$(dirname "$0")" && pwd)"; RUN="$H/../../../jstwin.js"; db="$(mktemp)"; trap 'rm -f "$db"' EXIT
sqlite3 "$db" "CREATE TABLE sales(id INTEGER, region TEXT, product TEXT, qty INTEGER, amount INTEGER);
               CREATE TABLE regions(region TEXT, manager TEXT);"
sqlite3 "$db" ".mode csv" ".import --skip 1 $H/sales.csv sales" ".import --skip 1 $H/regions.csv regions"
csv2rows() { jq -Rsc 'split("\n")|map(select(length>0)|split(",")|map(tonumber? // .))' "$1"; }
input=$(jq -nc --argjson s "$(csv2rows "$H/sales.csv")" --argjson r "$(csv2rows "$H/regions.csv")" '{sales:$s,regions:$r}')
pass=0; fail=0
for i in $(seq 0 $(( $(jq '.ops|length' "$H/ops.json") - 1 ))); do
  n=$(jq -r ".ops[$i].name" "$H/ops.json"); q=$(jq -r ".ops[$i].sql" "$H/ops.json"); want=$(jq -c ".ops[$i].expected" "$H/ops.json")
  got=$(sqlite3 -json "$db" "$q" | jq -c '[.[]?|[.[]]]')
  if [ "$got" = "$want" ]; then echo "PASS sql $n"; pass=$((pass+1)); else echo "FAIL sql $n got=$got want=$want"; fail=$((fail+1)); fi
  if [ "$(jq -r ".ops[$i].js // empty" "$H/ops.json")" = "" ]; then echo "FAIL js $n missing"; fail=$((fail+1)); continue; fi
  got=$(jq -c --argjson in "$input" "{js:.ops[$i].js,input:\$in}" "$H/ops.json" | node "$RUN" | jq -c '.[1:]')
  if [ "$got" = "$want" ]; then echo "PASS js  $n"; pass=$((pass+1)); else echo "FAIL js  $n got=$got want=$want"; fail=$((fail+1)); fi
done
echo "ops84: $pass pass, $fail fail"; [ $fail -eq 0 ]

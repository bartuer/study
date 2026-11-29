#!/usr/bin/env bash
# 113 A.9: plan-on-agg dimhit binding + 2-D "by X and Y" GROUP BY (h113g3 cd24 fixture: sku_master x counts x locations)
cd "$(dirname "$0")/.." || exit 1
F=test/fixtures/plan-on-agg-a9; p=0; f=0
g() { jq -r --slurpfile S $F/schema.prg.json --argjson fn '["sum"]' --argjson gd '{}' --argjson rmax 200 --arg q "$1" -f jq/plan-on-agg.jq $F/plan.in \
      | grep -o 'GROUP BY [rj][0-9]*\.[^ ]*\( *, *[a-z0-9]*\.[^ ]*\)*' | sort -u | tr -d '\\"'; }
t() { local got; got=$(g "$1"); if [ "$got" = "$2" ]; then p=$((p+1)); echo "PASS $1"; else f=$((f+1)); echo "FAIL $1 -> [$got] want [$2]"; fi; }
t "Total book value by ABC class"                              "GROUP BY r.abc_class"
t "Total book value by ABC class and by location"              "GROUP BY r.abc_class, j1.location_ref"
t "variance by ABC_Class (rows) and Location_ID (columns)"     "GROUP BY r.abc_class, j1.location_ref"
t "Total counted amount by location"                           "GROUP BY r.location_ref"
t "sum of book value by abc class and total count"             "GROUP BY r.abc_class"
echo "plan-on-agg-2d: $p pass, $f fail"; [ $f -eq 0 ]

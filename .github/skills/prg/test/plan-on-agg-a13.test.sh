#!/usr/bin/env bash
# 113 A.13: the staged GROUP BY block's cells are Excel formulas over the agg's SOURCE rows.  plan-on-agg.jq stages
# each side (by=plan-on-agg-src, stage_of=<side>, plain x."col" refs so provenance resolves) and gives the agg pick
# fx {alias:{fn,m,crit,t,k}}.  ask-commits.js then sets c.f = COUNTIFS/SUMIFS/AVERAGEIFS/.. (t_join[_seq][col],[@key]).
# Fixtures: h113e1 cd04 (plan) + h113 A.13 cd21 answer.json (Satisfaction Drivers: AVERAGEIFS/COUNTIFS asked).
cd "$(dirname "$0")/.." || exit 1
p=0; f=0
ok() { p=$((p+1)); echo "PASS $1"; }; ko() { f=$((f+1)); echo "FAIL $1"; }
t() { if grep -q -- "$2" <<<"$S"; then ok "$1"; else ko "$1 (no $2)"; fi; }
H=test/fixtures/plan-on-agg-a12-cd04
run() { jq -c --slurpfile S $H/schema.prg.json --argjson fn "$(cat $H/fn.json)" --argjson gd "$(cat $H/gd.json)" --argjson rmax 200 \
    --arg q "$(cat $H/q.txt)" "$@" -f jq/plan-on-agg.jq $H/plan.in; }
O=$(run)
S=$(jq -r '.pick[]|select(.by=="plan-on-agg-src")|.sql' <<<"$O")
t "source rows staged"        'WHERE x.rowid IS NOT NULL'
t "stage keyed by group col"  'SELECT x.rowid AS _row, r."site_name"'
if grep -q 'TRIM(x\."[a-z_]*") AS' <<<"$S"; then ko "stage cols are plain refs (TRIM -> null provenance col)"; else ok "stage cols are plain refs"; fi
S=$(jq -r '[.pick[]|select(.by=="plan-on-agg-src")|.stage_of]|join(" ")' <<<"$O")
t "stage_of per side"         'contact_volume_records_csv'
S=$(jq -r '.pick[]|select(.by=="plan-on-agg")|.fx|to_entries[]|"\(.key)=\(.value.fn):\(.value.m):\(.value.crit|tostring):\(.value.k|join(","))"' <<<"$O")
t "fx count"                  '^n=count:null:\[\]:site_name$'
t "fx sum"                    '^sum_contacts_handled=sum:contacts_handled:'
t "fx year crit"              '^sum_contacts_handled_2024=sum:contacts_handled:\[\["fiscal_yr",2024\]\]'
S=$(run --argjson smax 0 | jq -r '[.pick[]|.by]|join(" ")')
if [ "$S" = plan-on-agg ]; then ok "smax=0 -> no stage"; else ko "smax=0 staged: $S"; fi
# ask-commits.js on the cd21 answer (model-free): agg cells get f, staged tables named t_join_<seq>
X=test/fixtures/plan-on-agg-a13-cd21; T=$(mktemp -d); trap 'rm -rf "$T"' EXIT; cp $X/answer.json "$T/"
E=$(PRG_ASK_COMMITS_V3=1 PRG_ASK_JS=0 node ask-commits.js "$T/answer.json" "$T" 2>&1 >/dev/null)
S=$E; t "twins logged"            'agg twins (113 A.13): 575 cell formula'
S=$(jq -r '[.[]|.name]|join(" ")' "$T/commits.json" 2>/dev/null); t "staged names" 't_join_1 .*t_join_3 .*t_join_5 .*t_group'
G=$(ls "$T"/answer.*_group.json 2>/dev/null | head -1)
S=$(cat "$G" 2>/dev/null)
t "COUNTIFS on complaints"    'COUNTIFS(t_join_1\[storeref\],\[@storeref\])'
t "AVERAGEIFS per criterion"  'IFERROR(AVERAGEIFS(t_join_3\[criterion_mark\],t_join_3\[storeref\],\[@storeref\],t_join_3\[crit\],\\"=Cleanliness\\"'
t "AVERAGEIFS rating"         'AVERAGEIFS(t_join_5\[rating\],t_join_5\[storeref\],\[@storeref\])'
echo "plan-on-agg-a13: $p pass, $f fail"; [ $f -eq 0 ]

#!/usr/bin/env bash
# 113 A.12: plan-on-agg carries the dimension root's plan TEXT cols (carrier_label) and, in pivot mode, COUNTs every
# low-card flag value (on_time_flag/damage_flag Yes/No per carrier).  h113g4 cd19 fixture.
cd "$(dirname "$0")/.." || exit 1
F=test/fixtures/plan-on-agg-a12; p=0; f=0
S=$(jq -r --slurpfile S $F/schema.prg.json --argjson fn '["sum"]' --argjson gd "$(cat $F/gd.json)" --argjson rmax 200 --arg q "$(cat $F/q.txt)" \
    -f jq/plan-on-agg.jq $F/plan.in | jq -r '.pick[]|select(.by=="plan-on-agg")|.sql')
t() { if grep -q -- "$2" <<<"$S"; then p=$((p+1)); echo "PASS $1"; else f=$((f+1)); echo "FAIL $1 (no $2)"; fi; }
t "root name carried"   'MIN(r."carrier_label")'
t "on-time yes count"   'AS n_on_time_flag_yes'
t "damage yes count"    'AS n_damage_flag_yes'
t "pivot sum kept"      'AS sum_billed_amount_yes'
# cd10: a month col (2025-01..12) is not pivoted unless the ask says "by month"
G=test/fixtures/plan-on-agg-a12-cd10
c10() { jq -r --slurpfile S $G/schema.prg.json --argjson fn '["sum","avg"]' --argjson gd "$(cat $G/gd.json)" --argjson rmax 200 --arg q "$1" \
    -f jq/plan-on-agg.jq $G/plan.in | jq -r '.pick[]|select(.by=="plan-on-agg")|.sql'; }
S=$(c10 "$(cat $G/q.txt)"); t "period not pivoted" 'AS sum_monthly_active_users[^_]'
if grep -q 'sum_monthly_active_users_2025_12' <<<"$S"; then f=$((f+1)); echo "FAIL month pivot fired"; else p=$((p+1)); echo "PASS no month pivot"; fi
S=$(c10 "$(cat $G/q.txt) Show usage by month."); t "by month pivots" 'sum_monthly_active_users_2025_12'
# cd04 (h113e1): "site-level ... rankings" -> site dim root (no fact x fact fan-out), spend_class pivot x fiscal year,
# the filtered plain listings of the joined sides dropped (1 pick)
H=test/fixtures/plan-on-agg-a12-cd04
O=$(jq -c --slurpfile S $H/schema.prg.json --argjson fn "$(cat $H/fn.json)" --argjson gd "$(cat $H/gd.json)" --argjson rmax 200 --arg q "$(cat $H/q.txt)" \
    -f jq/plan-on-agg.jq $H/plan.in); S=$(jq -r '.pick[]|select(.by=="plan-on-agg")|.sql' <<<"$O")
t "site dim root"        'GROUP BY t."site_name"'
t "category x year"      'AS sum_amt_usd_training_qa_2025'
t "contacts per year"    'AS sum_contacts_handled_2025'
if [ "$(jq '[.pick[]|select(.by != "plan-on-agg-src")]|length' <<<"$O")" = 1 ]; then p=$((p+1)); echo "PASS listings dropped"; else f=$((f+1)); echo "FAIL listings kept: $(jq -c '[.pick[]|.sqlname]' <<<"$O")"; fi
# cd12 (h113e1): "for each included KPI" -> kpiref root (not the incl_in_prop_coo_dash filter col: 1 row, recall 0.04);
# and a col the WHERE pins to one value is never the GROUP BY key
K=test/fixtures/plan-on-agg-a12-cd12
k12() { jq -c --slurpfile S $K/schema.prg.json --argjson fn "$(cat $K/fn.json)" --argjson gd "$(cat $K/gd.json)" --argjson rmax 200 --arg q "$2" \
    -f jq/plan-on-agg.jq "$1" | jq -r '.pick[]|select(.by=="plan-on-agg")|.sql'; }
S=$(k12 $K/plan.in "$(cat $K/q.txt)"); t "each included KPI -> kpi dim" 'GROUP BY t."kpiref"'
S=$(jq '(.pick[]|select(.sqlname=="kpi_master_ledger_figures_pptx_slide_1" and .by=="model")).filter = "incl_in_prop_coo_dash = '"'"'YES'"'"'"' $K/plan.in | k12 /dev/stdin "Average target for each incl dash flag")
if grep -q 'GROUP BY t."incl_in_prop_coo_dash"' <<<"$S"; then f=$((f+1)); echo "FAIL WHERE-pinned col grouped"; else p=$((p+1)); echo "PASS WHERE-pinned col not a dim"; fi
# cd27 (h113e1): a plan join key "_row" is the rowid (docx core/details split row-aligned) -- "r._row" was "no such column",
# the run fell to keyword (recall 0.30) or exit 5.  Same rule in plan-on-agg (qa) and the prg-ask plan-on JOIN (qc).
D="$(grep -E '^def (q|qa)\(' jq/plan-on-agg.jq)"; S=$(jq -nr "$D [qa(\"r\";\"_row\"), qa(\"r\";\"id\")]|join(\" \")")
t "agg _row -> rowid" '^r.rowid r."id"$'
D="$(grep -E '^ *def qc\(' prg-ask.sh | sed 's/; *#.*$/;/')"; S=$(jq -nr "$D [qc(\"a\";\"_row\"), qc(\"b\";\"ROWID\"), qc(\"a\";\"k\")]|join(\" \")")
t "plan-on JOIN _row -> rowid" '^a.rowid b.rowid a."k"$'
echo "plan-on-agg-a12: $p pass, $f fail"; [ $f -eq 0 ]

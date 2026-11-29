#!/usr/bin/env bash
# 93 Z.1d gate (p54-finbench-169, h4.93z4 FAIL recall 0.778): a big-table model-plan WHERE that samples one row per
# key (t.rowid = (SELECT MIN(n.rowid) ... n.k = t.k)) is rewritten to keep every row (jq/ask-unsample.jq, prg-ask.sh).
#  1. unit: correlated MIN/MAX(rowid) terms -> 1=1; uncorrelated first-row lookups and plain WHEREs unchanged.
#  2. replay (model-free, PRG_ASK_PLAN = the 93z4 plan): the 4 gold refs the sample dropped are in answer.json;
#     PRG_ASK_UNSAMPLE=0 reproduces the drop.  Needs the p54 case (H4); else step 2 SKIPs.
set -u
export LC_ALL=C
HERE="$(cd "$(dirname "$0")/.." && pwd)"; J="$HERE/jq/ask-unsample.jq"; fail=0
ck() { local got; got="$(jq -Rr -f "$J" <<<"$1")"; [ "$got" = "$2" ] && echo "PASS unit: ${3}" || { echo "FAIL unit: $3: got $got"; fail=1; }; }
ck '(t.rowid >= 9 AND (t.rowid = (SELECT MIN(n.rowid) FROM "x" n WHERE n.rowid >= 9 AND CAST(n."a" AS TEXT) = CAST(t."a" AS TEXT)) OR t.rowid = (SELECT MAX(n.rowid) FROM "x" n WHERE (n.b = t.b)))) OR (t.rowid <= 15)' \
   '(t.rowid >= 9 AND (1=1 OR 1=1)) OR (t.rowid <= 15)' "per-key MIN/MAX -> 1=1"
ck 't.rowid = (SELECT MIN(rowid) FROM y)' 't.rowid = (SELECT MIN(rowid) FROM y)' "uncorrelated kept"
ck 't."loc" IS NULL AND t.rowid >= 12835' 't."loc" IS NULL AND t.rowid >= 12835' "plain kept"
ck '' '' "empty"
H4="${CIHC_CASES:-/workspace/.h4/h4/cases}"; F="$H4/S4/p54-finbench-169/files"
if [ ! -d "$F" ]; then echo "SKIP replay: $F missing"; else
  T="$(mktemp -d "${TMPDIR:-/tmp}/.us.XXXXXX")"; trap 'rm -rf "$T"' EXIT; TB=unit5_query1_input_xlsx_source_data_b1
  W="(t.rowid >= 12835 AND (t.rowid = (SELECT MIN(n.rowid) FROM \"$TB\" n WHERE n.rowid >= 12835 AND CAST(n.\"cost_element\" AS TEXT) = CAST(t.\"cost_element\" AS TEXT) AND CAST(n.\"cost_center\" AS TEXT) = CAST(t.\"cost_center\" AS TEXT)) OR t.rowid = (SELECT MIN(n.rowid) FROM \"$TB\" n WHERE n.rowid >= 12835 AND CAST(n.\"business_area\" AS TEXT) = CAST(t.\"business_area\" AS TEXT))))"
  jq -nc --arg t "$TB" --arg w "$W" '{tables:[{table:$t,where:$w}]}' > "$T/plan.json"
  Q="Transform the new GL lines in order to transfer them into the forecast data sheet and compare actuals to forecast and budget. Assign a P&L category to all GL lines as well as a location."
  # 95/B.1 (e27d0ead, later) caps a bigtable pick to a column-map cite (3 rows) -> the rows are measured uncapped
  for u in 1 0; do PRG_ASK_BIGTABLE_CITE=0 PRG_ASK_UNSAMPLE=$u PRG_ASK_PLAN="$T/plan.json" PRG_ASK_OUT="$T/a$u.json" "$HERE/prg-ask.sh" "$F" "$Q" >/dev/null 2>"$T/e$u"; done
  n1=0; n0=0; for r in 5000007413 5000008323 101459057 101462240; do grep -q "$r" "$T/a1.json" && n1=$((n1+1)); grep -q "$r" "$T/a0.json" && n0=$((n0+1)); done
  b=$(jq .meta.bigtable "$T/a1.json"); l=$(grep -c '^prg-ask unsample:' "$T/e1")
  [ "$n1" = 4 ] && [ "$n0" -lt 4 ] && [ "$b" = 1 ] && [ "$l" = 1 ] && echo "PASS replay: gold refs on=$n1/4 off=$n0/4 bigtable=$b" \
    || { echo "FAIL replay: on=$n1/4 off=$n0/4 bigtable=$b unsample_lines=$l"; fail=1; }
fi
[ "$fail" = 0 ] && echo "ask-unsample: PASS" || { echo "ask-unsample: FAIL"; exit 1; }

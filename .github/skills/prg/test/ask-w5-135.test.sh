#!/usr/bin/env bash
# plan 135 B.1: an EDIT of an existing workbook object (shapes/logo, CF/highlight rule, trendline, "the chart ... red")
# with no measure term -> officejs route + the IN PLACE rule (no staging sheet), English and Japanese (rbcb09 S5),
# '?' allowed (soylent-v1_502).  Data asks and formula-column asks stay data asks.  0 model calls.
# 135 B.2: footnote-strip / selection-sheet / in-table-column write rules on the data path (meta.write_rules).
set -u; H="$(cd "$(dirname "$0")/.." && pwd)"; pass=0; fail=0
ok(){ if [ "$2" = "$3" ]; then pass=$((pass+1)); echo "PASS $1 ($2)"; else fail=$((fail+1)); echo "FAIL $1 got=$2 want=$3"; fi; }
command -v bin2md >/dev/null || { echo "SKIP no bin2md"; exit 0; }
WBR=/workspace/datasets/CopilotDatasets/excel-copilot/evaluation/canonical-datasets/workbooks/excel-copilot/shared-tests
WB="$WBR/commanding-vnext/collection-coverage/initial/GroupShapesEdit.xlsx"
[ -f "$WB" ] || { echo "SKIP no $WB"; exit 0; }
W=$(mktemp -d); trap 'rm -rf "$W"' EXIT
export COPILOT_AGENT_SESSION_ID=ask135-$$; mkdir -p "$HOME/.copilot/session-state/$COPILOT_AGENT_SESSION_ID/files"
export PRG_ASK_NO_MODEL=1 PRG_ASK_PLAN_CACHE=0
P="Use ctxcore (ASK, then WRITE) to answer from the attached files."
mkdir -p "$W/d"; cp "$WB" "$W/d/"
i=0
while IFS='|' read -r want q; do i=$((i+1))
  "$H/prg-ask.sh" "$W/d" "$P $q" > "$W/$i.json" 2> "$W/$i.err"
  r="$(jq -r '.meta.route // "none"' "$W/$i.json" 2>/dev/null)"; ok "route.$i" "$r" "$want"
  if [ "$want" = officejs ]; then
    ok "inplace.$i" "$(jq -r '.meta.inplace_rule // "" | test("no new or staging sheet")' "$W/$i.json")" true
    ok "log.$i" "$(grep -c '135 B.1: Edit IN PLACE' "$W/$i.err")" 1
  fi
done <<'Q'
officejs|can you make the trendline on that chart dashed and red? it's hard to see right now
officejs|Update the grouped shapes in each worksheet of the workbook so that each shape changes fill color based on the value in cell E1 of the worksheet it is on.
officejs|Take the updated logo designed in the "Logo" sheet, add a line above and below, create a group of shapes with them and place it in the top left corner of each page of the workbook.
officejs|Update the rule that highlights rows in the "Projects" table to now additionally highlight cells green if "Priority" contains "Low".
officejs|ワークブック内の各ワークシートにあるグループ化された図形を更新し、各図形の塗りつぶし色がその図形のあるワークシートのセル E1 の値に基づいて変わるようにしてください。
officejs|「プロジェクト」テーブルの行を強調表示するルールを更新し、優先度が「低」を含む場合に該当セルを緑色で強調表示するようにしてください。
none|What is the total value in column E across all sheets?
none|Create a formula column that makes the text in the rationale column look better by removing the trailing footnotes.
Q
# 135 B.2: data-shaped asks stay data asks and carry generic write rules (bc13 text, cc5 target, fhb61 column)
while IFS='|' read -r tag want q; do i=$((i+1))
  "$H/prg-ask.sh" "$W/d" "$P $q" > "$W/$i.json" 2> "$W/$i.err"
  ok "b2.$tag.route.$i" "$(jq -r '.meta.route // "none"' "$W/$i.json" 2>/dev/null)" none
  ok "b2.$tag.$i" "$(jq -r --arg t "$tag" '[.meta.write_rules[]? | startswith($t + ":")] | any' "$W/$i.json" 2>/dev/null)" "$want"
  [ "$want" = true ] && ok "b2.$tag.log.$i" "$(grep -c "135 B.2: $tag:" "$W/$i.err")" 1
done <<'Q'
text|true|Create a formula column that makes the text in the rationale column look better by removing the trailing footnotes.
column|true|Create a formula column that makes the text in the rationale column look better by removing the trailing footnotes.
target|true|Sum the visible rows for each month into the selected row.
column|true|Add a column to the table with the incentive percent for each employee based on the tiers.
text|false|What is the total value in column E across all sheets?
column|false|What is the total value in column E across all sheets?
column|true|Look at work time in column A and use the table in columns G, H, I to identify the incentive % based on where the time sits in the range
column|true|Use the lookup table in columns D:F to determine the price band for each product.
column|false|Use the table in columns D:F to summarize total sales by region.
band|true|Look at work time in column A and use the table in columns G, H, I to identify the incentive % based on where the time sits in the range
band|false|What is the total value in column E across all sheets?
Q
ok "b2.text.keep" "$(jq -r '.meta.write_rules[]? | select(startswith("text:")) | test("never cut the text at the marker")' "$W/9.json")" true
PRG_ASK_ROUTE=0 "$H/prg-ask.sh" "$W/d" "$P can you make the trendline on that chart dashed and red?" > "$W/off.json" 2> "$W/off.err"
ok "off" "$(grep -c '135 B.1' "$W/off.err")" 0
echo "ask-w5-135: $pass pass, $fail fail"; [ "$fail" = 0 ]

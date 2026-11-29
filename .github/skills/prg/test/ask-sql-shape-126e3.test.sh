#!/usr/bin/env bash
# plan 126 E3 (SQL shape), 0 model calls (PRG_ASK_NO_MODEL=1).
#  E3.rank  moonshot-basic_103 "top performers in 2024": the ask-rank.py SQL (direct call since 145 A.2) groups/filters on the hidden
#           business_id__key twin (L11, bin2md 15 gate (p)), ORDER BY DESC LIMIT 3, returns 3 ranked rows (was 1 row).
#  E3.rule  the plan prompt rules (sql/SKILL.md prg-ask:rules) carry the shape contract: __key grouping, top-N,
#           per-period GROUP BY on __dt, banded tiers, threshold value -- the finbench 181/198/218 causes.
set -u; H="$(cd "$(dirname "$0")/.." && pwd)"; pass=0; fail=0
ok(){ if [ "$2" = "$3" ]; then pass=$((pass+1)); echo "PASS $1 ($2)"; else fail=$((fail+1)); echo "FAIL $1 got=$2 want=$3"; fi; }
R="$(awk '/<!-- \/prg-ask:rules -->/{f=0} f; /<!-- prg-ask:rules -->/{f=1}' "$H/../sql/SKILL.md")"
for w in '__key' 'LIMIT N' 'strftime' 'band' 'threshold'; do ok "rule.$w" "$(grep -Fc -- "$w" <<<"$R")" 1; done
command -v bin2md >/dev/null || { echo "SKIP no bin2md"; echo "ask-sql-shape-126e3: $pass pass, $fail fail"; [ $fail = 0 ]; exit; }
F=/workspace/datasets/CopilotDatasets/evaluation/excel-copilot/suites/shared-tests/test/h105/files/hc3b/moonshot-basic_103/files
if [ -d "$F" ]; then
  W=$(mktemp -d); trap 'rm -rf "$W" "$HOME/.copilot/session-state/$COPILOT_AGENT_SESSION_ID"' EXIT
  export COPILOT_AGENT_SESSION_ID=ask126e3-$$; mkdir -p "$HOME/.copilot/session-state/$COPILOT_AGENT_SESSION_ID/files"
  export PRG_ASK_NO_MODEL=1 PRG_ASK_ANSWER_CACHE=0
  cp -r "$F/." "$W/"
  "$H/prg-ask.sh" "$W" "What were the top performers in 2024?" > "$W/a.json" 2> "$W/a.err"; ok rc $? 0
  DB="$(grep -oE "/[^ ]*/case.prg.db" "$W/a.err" | head -1)"
  # 145 A.2: the keyword-path 118 B.1 branch is gone; ask-rank.py (kept for 123 A.1) is called directly.
  S="$(python3 "$H/ask-rank.py" "$(dirname "$DB")" "What were the top performers in 2024?" | jq -r 'map(.sql)|join("\n")')"
  ok rank.key "$(grep -c 'GROUP BY t."business_id__key"' <<<"$S")" 1
  ok rank.order "$(grep -cE 'ORDER BY "total_2024" DESC LIMIT 3' <<<"$S")" 1
  ok rank.rows "$(sqlite3 "$DB" "SELECT COUNT(*) FROM ($(head -1 <<<"$S"))")" 3
else echo "SKIP mb103 (no files)"; fi
echo "ask-sql-shape-126e3: $pass pass, $fail fail"; [ $fail = 0 ]

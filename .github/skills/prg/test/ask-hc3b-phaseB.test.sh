#!/usr/bin/env bash
# plan 118 Phase B (hc3b handoff deltas 4-5), 0 model calls (PRG_ASK_NO_MODEL=1).
#  B.1 (keyword-path ask-rank) rows removed by 145 A.2: the 118 B.1 branch had 0 fires in 780 ledger rows
#      (fix.archive/145.fire.census.md); ask-rank.py lives on via 123 A.1 (test/ask-hc3b-123.test.sh).
#  B.2 a commanding ask ("create a pivot/chart/trendline/...") exits early: meta.route=officejs, sql=[], rc 0;
#      the controls (formula-sof_3, collection-coverage_19) are untouched.
set -u; H="$(cd "$(dirname "$0")/.." && pwd)"; pass=0; fail=0
ok(){ if [ "$2" = "$3" ]; then pass=$((pass+1)); echo "PASS $1 ($2)"; else fail=$((fail+1)); echo "FAIL $1 got=$2 want=$3"; fi; }
command -v bin2md >/dev/null || { echo "SKIP no bin2md"; exit 0; }
SUB=/workspace/EAEval_Codebase/subset/hc3b.jsonl
WBR=/workspace/datasets/CopilotDatasets/excel-copilot/evaluation/canonical-datasets/workbooks/excel-copilot/shared-tests
[ -f "$SUB" ] || { echo "SKIP no $SUB"; exit 0; }
W=$(mktemp -d); trap 'rm -rf "$W" "$HOME/.copilot/session-state/$COPILOT_AGENT_SESSION_ID"' EXIT
export COPILOT_AGENT_SESSION_ID=ask118b-$$; mkdir -p "$HOME/.copilot/session-state/$COPILOT_AGENT_SESSION_ID/files"
export PRG_ASK_NO_MODEL=1
P="Use ctxcore (ASK, then WRITE) to answer from the attached files."
run(){ # case -> $W/<n>.json, $W/<n>.err; returns 1 (SKIP) when the workbook is missing
  local c=$1 n=${1//:/_} j wb u
  j="$(jq -c --arg c "$c" 'select(.case_id==$c)' "$SUB" | head -1)"; wb="$(jq -r '.workbook // empty' <<<"$j")"
  u="$(jq -r '.utterance // empty' <<<"$j")"
  [ -n "$wb" ] && [ -f "$WBR/$wb" ] || { echo "SKIP $c (no workbook)"; return 1; }
  mkdir -p "$W/$n"; cp "$WBR/$wb" "$W/$n/"
  "$H/prg-ask.sh" "$W/$n" "$P $u" > "$W/$n.json" 2> "$W/$n.err"; ok "rc.$n" $? 0
  ok "by.$n" "$(jq -r '.intent.by' "$W/$n.json")" keyword
}
sqls(){ jq -r '[.sql[]?.sql]|join("\n")' "$W/$1.json"; }
rows(){ jq -c '[.groups[]?.rows[]?]' "$W/$1.json"; }

# ---- B.2 commanding -> officejs ----
for c in collection-coverage:50 collection-coverage:6 collection-coverage:34 collection-coverage:71 collection-coverage:8; do
  n=${c//:/_}; run "$c" || continue
  ok "B2.route.$n" "$(jq -r '.meta.route // empty' "$W/$n.json")" officejs
  ok "B2.nosql.$n" "$(jq '.sql|length' "$W/$n.json")" 0
  ok "B2.log.$n" "$(grep -c '118 B.2: not a data ask -> officejs' "$W/$n.err")" 1
done
for c in formula-sof:3 collection-coverage:19; do
  n=${c//:/_}; run "$c" || continue
  ok "B2.ctl.route.$n" "$(jq -r '.meta.route // .intent.slots.route // "none"' "$W/$n.json")" none
  ok "B2.ctl.log.$n" "$(grep -c 'not a data ask' "$W/$n.err")" 0
done

echo "ask-hc3b-phaseB: $pass pass, $fail fail"; [ "$fail" = 0 ]

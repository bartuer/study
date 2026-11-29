#!/usr/bin/env bash
# 87 Phase B gate (query, model-free): soc-19-2041 (AWQMS upload ~ nutrients EDD, station + sample-day match).
#  B1  the plan's `on` keys emit a JOIN pick (join_tbl) even in the precise fallback; 72 rowid pairs
#  B1w a small table read whole (<= MINROWS) still JOINs when the plan filtered it (plan_where, no 81/C.3 skip)
#  B2  terms-e4h does not admit the "MASTER ... - Copy (JT desktop)" twin (tedit_copy) -- the question names 2 other files
#  B3  finite wide budget (opt-in PRG_ASK_WIDE_BUDGET=400000; default unbounded per D-H1): t.* + widen over it -> precise fallback, meta.over_budget == false
#  S2.9072 e4h relative term floor: no t=1 Activity partner beside t=4 PACE picks; 3 PACE pdfs kept
#  B3a the wide plan keeps the plan agg as an extra model-agg pick (7371 re-ask lost SUM/MIN)
# usage: PRG_ASK_NO_MODEL=1 [PRG_ASK_PLAN=fixture] bash test/ask-query.test.sh
set -u
HERE="$(cd "$(dirname "$0")/.." && pwd)"
F="${S4_2041_DIR:-/workspace/datasets/microcosmo/crossapp-cases-1224/cases/soc-19-2041.00_task-1520_v1/files}"
[ -d "$F" ] || { echo "SKIP: corpus dir $F missing"; exit 2; }
export PRG_ASK_NO_MODEL=1
P="${PRG_ASK_PLAN:-$HERE/test/fixtures/ask-query-2041.plan.json}"
Q='Which samples were taken at station BC-3 between 2024-08-01 and 2024-09-30, matched by sample day between the AWQMS upload and the nutrients working EDD?'
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
pass=0; fail=0
ok() { local n="$1"; shift; if "$@" >/dev/null 2>&1; then echo "PASS $n"; pass=$((pass+1)); else echo "FAIL $n"; fail=$((fail+1)); fi; }
unset PRG_ASK_WIDE_BUDGET PRG_ASK_BUDGET PRG_ASK_KEEPW
PRG_ASK_WIDE_BUDGET=400000 PRG_ASK_PLAN="$P" PRG_ASK_OUT="$T/a.json" "$HERE/prg-ask.sh" "$F" "$Q" >/dev/null 2>"$T/e"
ok B1.join    jq -e '[.sql[]|select(.join_tbl)]|length >= 1' "$T/a.json"
# 115/B.2: sampledate ("2024-07-16 09:35") ~ activitystartdate ("2024-07-16") has zero exact overlap (72 came from the
# removed LIKE "<key> %" prefix); B.4 swaps in the join.prg.jsonl value edge activitystartdate ~ analysisdate -> 12 pairs
ok B1.pairs   jq -e '[.sql[]|select(.join_tbl == "bearcr_q3_2024_awqms_upload_v3_csv")][0].rows_returned == 12' "$T/a.json"
ok B2.nocopy  jq -e '[.sql[]|select(.table|test("tedit_copy"))]|length == 0' "$T/a.json"
ok B3.budget  jq -e '.meta.over_budget == false' "$T/a.json"
# whole-read path: the same plan without cols (wide fits under an unbounded budget) -> both small tables
# are read whole (filter null) but carry plan_where -> the probe JOIN is not skipped
jq '.tables|=map(del(.cols))|del(.on)' "$P" > "$T/w.json"
PRG_ASK_WIDE_BUDGET=inf PRG_ASK_PLAN="$T/w.json" PRG_ASK_OUT="$T/w.out.json" "$HERE/prg-ask.sh" "$F" "$Q" >/dev/null 2>"$T/we"
ok B1w.noskip bash -c "! grep -q '~ bearcr_q3_2024_awqms_upload_v3_csv both picked whole' '$T/we'"
ok B1w.join   jq -e '[.sql[]|select(.join_tbl == "bearcr_q3_2024_awqms_upload_v3_csv")]|length >= 1' "$T/w.out.json"
ok B2w.nocopy jq -e '[.sql[]|select(.table|test("tedit_copy"))]|length == 0' "$T/w.out.json"
jq '.tables[0].agg = "COUNT(*) AS n"' "$T/w.json" > "$T/g.json"
PRG_ASK_WIDE_BUDGET=inf PRG_ASK_PLAN="$T/g.json" PRG_ASK_OUT="$T/g.out.json" "$HERE/prg-ask.sh" "$F" "$Q" >/dev/null 2>/dev/null
ok B3a.agg    jq -e '.meta.precise == "wide" and any(.sql[]; .sql|test("^SELECT MIN\\(t\\.rowid\\) AS _row, COUNT\\(\\*\\) AS n FROM"))' "$T/g.out.json"
# 90 D.fix3 soc-11-9072 (h4 canary F,F at 062bb36): e4h admitted 9 "Activity Participation Master" sheets (t=1 term
# hit beside PACE picks at t=4) -> 33 tables 2.6 MB wide, z9k5 commit RichApi InvalidArgument.  Relative term floor drops
# them; all 3 PACE pdfs (incl. the gold "(1)" twin) stay.  Slots + plan pinned = the model run's.
F9="${S2_9072_DIR:-/workspace/datasets/microcosmo/crossapp-cases-1224/cases/soc-11-9072.00_task-21415_cv-be521f30/files}"
if [ -d "$F9" ]; then
  Q9='Use ctxcore (ASK, then WRITE) to answer from the attached files. Build one sheet comparing OCCUPANCY % (actual, last year, budget) across the PACE summaries across all documents. Sheet name "Comparison": one row per document, column "Document" = the PDF file name, then columns "Actual", "Last year", "Budget".'
  PRG_ASK_SLOTS="$HERE/test/fixtures/ask-query-9072.slots.json" PRG_ASK_PLAN="$HERE/test/fixtures/ask-query-9072.plan.json" \
    PRG_ASK_OUT="$T/n.json" "$HERE/prg-ask.sh" "$F9" "$Q9" >/dev/null 2>/dev/null
  ok S2.9072.noactivity jq -e '[.sql[]|select(.file|test("^Activity Participation"))]|length == 0' "$T/n.json"
  ok S2.9072.pace3      jq -e '[.sql[]|.file|select(test("^PACE Summary"))]|unique|length == 3' "$T/n.json"
fi
echo "ask-query: $pass pass, $fail fail"
[ "$fail" = 0 ]

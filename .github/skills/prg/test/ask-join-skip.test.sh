#!/usr/bin/env bash
# 81/C.3 gate: join partner dedupe/restrict (audit F6, rung 3).  Model-free (keyword arm + agent plans).
#  T1 soc-17-2112 keyword (no ID in the query): the 5 home_pump/notes ~ appendix_a JOINs read both sides
#     whole -> skipped, no JOIN sql; soc-17-2111 (IDs: the cell loop filters the picks) keeps its JOINs
#  T2 filtered plan (K. Ramsey, widen off): the JOIN to the added partner is restricted to P's WHERE rows
#     (a.rowid IN (...)) and carries rowids only (_row_a/_row_b, no value cells)
#  T5 113/A.1 planned JOIN (cd21 h20, plan `on` store ~ complaint, "number of complaints per store"): ONE GROUP BY
#     JOIN SQL (25 store rows, COUNT), no whole-table `t.*` read of either side, 0 "JOIN skipped"
#  T4 cihc-24 keyword arm (sql-score.py): 0 duplicate join cells in every answer; recall per case
#     >= 81.baseline.md keyword column.  ASK_JOIN_CASES=id,id limits it (default: all 24).
set -u
# C.3 is measured on the full cell stream, as 81.baseline.md was: no C.4 keyword budget cut, flat cells[]
export PRG_ASK_ANSWER_CACHE=0  # 97 E memo hit replays no stderr -> the log asserts (T1.log, T5.log) need a real run
export PRG_ASK_BUDGET="${PRG_ASK_BUDGET:-1000000000}" PRG_ASK_CELLS="${PRG_ASK_CELLS:-flat}"
HERE="$(cd "$(dirname "$0")/.." && pwd)"; ROOT="$(cd "$HERE/../../.." && pwd)"
CIHC="$ROOT/.github/skills/askbench/cihc"
F="${S4_2111_DIR:-/workspace/datasets/microcosmo/crossapp-cases-1224/cases/soc-17-2111.00_task-21880_v2/files}"
[ -d "$F" ] || { echo "SKIP: corpus dir $F missing"; exit 2; }
Q="$(jq -r '.query' "$CIHC/S4/soc-17-2111.00_task-21880_v2/case.json")"
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
# 151 D.2: T4's cihc-24 answers are warmed in the background NOW (one sql-score --case each, longest corpus first,
# xargs -P, into the same $O) so they overlap T1-T6; T4 below waits, then its --all pass scores the cached answers
# (same nodup/cases/recall asserts).  Wall on cj05 (16 cores, loaded): was >600 s serial (cj08 rc=124), 151 D run (load 2-5): T1-T6 overlap the warm, but T4 is bound by S3-19573-fl-hotel ~345-400 s alone (prg-ask jq/validate over a 328 MB answer) -> still rc=124 at 400 s.
# 151 D ruling (cj08 orch, measured 2026-11-01): cj08 load 4-5 ask-check 411 s / ask-join-skip 433 s rc=0; hotel alone =
# 86 s query (timing_ms.total) + ~10 jq passes over the 328 MB answer (~400 s wall) -> gate budget 600 s, asserts and coverage unchanged.
# 151 D eb51aae7 (validate cells fast path, merged meta jq passes): hotel solo 330->220 s; cj11 load 2-6 ask-check 319 s / ask-join-skip 357 s rc=0 (<400 s).
O="${SQL_SCORE_OUT:-/workspace/.sqlscore/c3test}"; rm -rf "$O/keyword"
python3 - "$CIHC/sql-score.py" <<'EOF' > "$T/ids"
import importlib.util as u, os, sys
s = u.spec_from_file_location("s", sys.argv[1]); m = u.module_from_spec(s); sys.argv = ["x"]; s.loader.exec_module(m)
def sz(k):
    try: return os.path.getsize(os.path.join(m.corpus(k), "case.prg.db"))
    except Exception: return 0
print("\n".join(k["id"] for k in sorted(m.cases(), key=sz, reverse=True)))
EOF
[ -n "${ASK_JOIN_CASES:-}" ] && tr ',' '\n' <<<"$ASK_JOIN_CASES" > "$T/ids"
PRG_ASK_MAX_PICKS=0 SQL_SCORE_OUT="$O" xargs -a "$T/ids" -P "${ASK_JOIN_J:-$(n=$(nproc); echo $((n > 8 ? 8 : n)))}" -I{} \
  python3 "$CIHC/sql-score.py" --all --arm keyword --case {} >/dev/null 2>"$T/warm.err" &
WARM=$!; trap 'kill $WARM 2>/dev/null; rm -rf "$T"' EXIT
pass=0; fail=0
ok() { local n="$1"; shift; if "$@" >/dev/null 2>&1; then echo "PASS $n"; pass=$((pass+1)); else echo "FAIL $n"; fail=$((fail+1)); fi; }
# join cells whose (file, sheet, address) a plain pick of the same answer also returns
cat > "$T/dup.jq" <<'EOF'
([.sql|to_entries[]|select(.value.join_tbl != null)|.key]) as $jq
| [.cells[]|select(.col != "rowid")|{j:(.q|IN($jq[])), k:([.file, .sheet, (.a // (.at|tostring))]|tostring)}] as $c
| ([$c[]|select(.j|not)|.k]|unique) as $plain
| [$c[]|select(.j)|.k|select(IN($plain[]))]|length
EOF

C2="$CIHC/S1/soc-17-2112.01_task-16378_v1/case.json"; F2="$(jq -r '.case_dir' "$C2")/files"
[ -d "$F2" ] || { echo "SKIP: corpus dir $F2 missing"; exit 2; }
PRG_ASK_NO_MODEL=1 PRG_ASK_OUT="$T/k.json" "$HERE/prg-ask.sh" "$F2" "$(jq -r '.questions[0].query' "$C2")" >/dev/null 2>"$T/ke"
ok T1.skip   jq -e '[.sql[]|select(.join_tbl == "hf_2431_formative2_report_signed_docx_appendix_a_participants")]|length==0' "$T/k.json"
ok T1.log    test "$(grep -c 'appendix_a_participants both picked whole -- JOIN skipped (81/C.3)' "$T/ke")" -ge 5
ok T1.nodup  test "$(jq -f "$T/dup.jq" "$T/k.json")" = 0
PRG_ASK_NO_MODEL=1 PRG_ASK_OUT="$T/k1.json" "$HERE/prg-ask.sh" "$F" "$Q" >/dev/null 2>/dev/null
ok T1.ids    jq -e '[.sql[]|select(.join_tbl)]|length==2 and all(.[]; .sql|test("^SELECT a\\.rowid AS _row_a, b\\.rowid AS _row_b FROM "))' "$T/k1.json"

jq -n '{terms:["K. Ramsey"],tables:[{table:"incident_log_fy25_working_copy_xlsx_incidents_fy25",where:"t.employee = '"'"'K. Ramsey'"'"'"}]}' > "$T/p.json"
for v in ""; do
  PRG_ASK_NO_GRAPH=1 PRG_ASK_NO_WIDEN=1 PRG_ASK_TERMS=0 PRG_ASK_NO_WCLOSE=1 PRG_ASK_NO_COVER=1 PRG_ASK_PLAN_MINROWS=0 \
    PRG_ASK_PLAN="$T/p.json" PRG_ASK_OUT="$T/a$v.json" "$HERE/prg-ask.sh" "$F" "$Q" >/dev/null 2>"$T/pe$v"
done
ok T2.restrict jq -e '[.sql[]|select(.join_tbl=="origami_export_incidents_20250908_csv")][0]
  | (.sql|test("WHERE a\\.rowid IN \\(SELECT t\\.rowid FROM \"incident_log_fy25_working_copy_xlsx_incidents_fy25\" t WHERE \\(t\\.employee = .K\\. Ramsey.\\)\\)"))
    and (.sql|test("^SELECT a\\.rowid AS _row_a, b\\.rowid AS _row_b FROM ")) and .rows_returned <= 5' "$T/a.json"
ok T2.nodup  test "$(jq -f "$T/dup.jq" "$T/a.json")" = 0
ok T2.vals   jq -e '[.sql|to_entries[]|select(.value.join_tbl)|.key] as $j | all(.cells[]|select(.q|IN($j[])); .col=="rowid")' "$T/a.json"

# T5 (113/A.1): a planned JOIN + a count -> one GROUP BY JOIN SQL, the C.3 skip never fires for the pair
F5="${H20_CD21_DIR:-/workspace/datasets/CopilotDatasets/evaluation/excel-copilot/suites/shared-tests/test/h20/files/j20/cd21_office-retail-bench_76/files}"
if [ -d "$F5" ]; then
  jq -n '{terms:[],tables:[{table:"store_master_register_core_pdf",cols:["storeref"]},{table:"complaint_log_log_core_md",cols:["complaint_id","storeref"]}],
         on:[{a:"store_master_register_core_pdf.storeref",b:"complaint_log_log_core_md.storeref"}]}' > "$T/p5.json"
  for v in ""; do
    PRG_ASK_BUDGET=80000 PRG_ASK_CELLS= PRG_ASK_PLAN="$T/p5.json" PRG_ASK_OUT="$T/j$v.json" \
      "$HERE/prg-ask.sh" "$F5" "Number of complaints per store" >/dev/null 2>"$T/je$v"
  done
  # 113/A.13 (b17b5e9a) adds staged source rows (stage_of, plan-on-agg-src) next to the GROUP BY pick: not counted
  ok T5.one    jq -e '[.sql[]|select(.stage_of|not)] as $s | ($s|length) == 1 and ($s[0] | .table == "store_master_register_core_pdf" and .join_tbl == "complaint_log_log_core_md"
    and (.sql|test(" LEFT JOIN \"complaint_log_log_core_md\" x ON ")) and (.sql|test(" GROUP BY r\\.\"storeref\""))
    and (.sql|test("COUNT\\(x\\.rowid\\)")) and .rows_returned == 25)' "$T/j.json"
  ok T5.nowhole jq -e 'all(.sql[]; (.sql|test("^SELECT t\\.\\*")|not))' "$T/j.json"
  ok T5.noskip test "$(grep -c 'JOIN skipped' "$T/je")" = 0
  ok T5.log    grep -q 'plan-on GROUP BY JOIN: store_master_register_core_pdf ~ complaint_log_log_core_md (113/A.1)' "$T/je"
  ok T5.check  grep -q 'prg-ask self-check: ok' "$T/je"
else echo "SKIP T5: $F5 missing"; fi

# T6 (113/A.4, h113g cd10): the asked dimension ("for each department") is the GROUP BY key -- not the join key
# app_id -- and the per-side aggregates come as ONE pick (one row per dept), so the commit is not op:batch
F6="${H20_CD10_DIR:-/workspace/datasets/CopilotDatasets/evaluation/excel-copilot/suites/shared-tests/test/h20/files/j20/cd10_itbench_133/files}"
if [ -d "$F6" ]; then
  jq -n '{terms:[],tables:[{table:"application_register_core_pdf",cols:["app_id","annual_subscription_cost"]},
           {table:"application_division_ledger_md",cols:["app_id","dept"]},{table:"division_log_core_pptx_slide_1",cols:["dept","headcount"]},
           {table:"monthlyusagelisting_docx_monthly_usage_listing",cols:["app_id","monthly_active_users"]}],
         on:[{a:"application_register_core_pdf.app_id",b:"application_division_ledger_md.app_id"},
             {a:"application_division_ledger_md.dept",b:"division_log_core_pptx_slide_1.dept"},
             {a:"monthlyusagelisting_docx_monthly_usage_listing.app_id",b:"application_register_core_pdf.app_id"}]}' > "$T/p6.json"
  PRG_ASK_BUDGET=80000 PRG_ASK_CELLS= PRG_ASK_PLAN="$T/p6.json" PRG_ASK_OUT="$T/d.json" \
    "$HERE/prg-ask.sh" "$F6" "For each department, total annual SaaS spend, number of unique applications and spend per employee" >/dev/null 2>"$T/de"
  ok T6.dim    jq -e '[.sql[]|select(.join_tbl and (.stage_of|not))] | length == 1 and (.[0] | .table == "division_log_core_pptx_slide_1"
    and (.sql|test("GROUP BY r\\.\"dept\"")) and (.sql|test("GROUP BY r\\.\"app_id\"")|not)
    and (.sql|test("COUNT\\(DISTINCT")) and (.sql|test("sum_annual_subscription_cost")) and .rows_returned == 10)' "$T/d.json"
  ok T6.check  grep -q 'prg-ask self-check: ok' "$T/de"
else echo "SKIP T6: $F6 missing"; fi

# T4: cihc-24 keyword arm vs 81.baseline.md (keyword column = tables/rows/bytes/recall)
wait "$WARM"
# 84 L.6 pick cap (2bbd7ae1, after 81.baseline) cuts 2043-18618 wl_clean_2022 (16 > 12 tables) -> cap off like the budget
PRG_ASK_MAX_PICKS=0 SQL_SCORE_OUT="$O" python3 "$CIHC/sql-score.py" --all --arm keyword ${ASK_JOIN_CASES:+--case "$ASK_JOIN_CASES"} > "$T/s.jsonl" 2>"$T/se"
echo "  $(tail -1 "$T/s.jsonl")"
# 151 D.2: same per-answer dup check, xargs -P (largest first) instead of a serial loop over ~1 GB of answers
ls -S "$O"/keyword/*.json | grep -v '\.meta\.json$' | xargs -P "${ASK_JOIN_J:-$(n=$(nproc); echo $((n > 8 ? 8 : n)))}" -I{} \
  sh -c 'n="$(jq -f "$1" "$2" 2>/dev/null || echo X)"; [ "$n" = 0 ] || echo "  dup $n $(basename "$2")"' _ "$T/dup.jq" {} > "$T/dup.out"
cat "$T/dup.out"; D=$(wc -l < "$T/dup.out")
ok T4.nodup test "$D" = 0
sed -n 's/^| \([^ ]*\) | S[1-4] | [0-9]*\/[0-9]*\/[0-9,]*\/\([0-9.Nonea-z]*\) |.*/\1 \2/p' "$ROOT/.github/REPL/fix.archive/81.baseline.md" > "$T/base"
jq -r 'select(.case)|"\(.case) \(.recall)"' "$T/s.jsonl" > "$T/now"
ok T4.cases test "$(wc -l < "$T/now")" = "$(echo "${ASK_JOIN_CASES:-$(cut -d' ' -f1 "$T/base"|paste -sd,)}" | tr ',' '\n' | wc -l)"
ok T4.recall awk 'NR==FNR{b[$1]=$2; next} {r=$2; if (r=="null") r="None"; if (b[$1]=="None" && r=="None") next;
  if (!($1 in b) || r+0 < b[$1]-1e-9) {print "  recall " $1 " " b[$1] " -> " r; bad=1}} END{exit bad}' "$T/base" "$T/now"

echo "ask-join-skip: $pass pass, $fail fail"
[ "$fail" = 0 ]

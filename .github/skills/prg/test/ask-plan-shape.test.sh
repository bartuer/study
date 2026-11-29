#!/usr/bin/env bash
# 81/B gate: ask_plan cols / agg (arm: GHCP-direct prg skill, bash over a real folder).
# Model-free: every plan here is an agent plan (PRG_ASK_PLAN), so the run is deterministic.
#  T1 schema: cols/agg optional, no shape field (audit 6.3), NOT required (old plans stay valid)
#  T2 S3-7371 precise plan: answer.json < 21000 B; agg = 2428 + 2024-08-03 07:20:00 at rowid 3996 (file row 3997);
#     cite sql truncated:true rows_total:2428; every cell has src/col
#  T3 old plan (no cols/agg): SQL byte-identical to the pre-81 build (t.*, no LIMIT, no kind); 84 L.8 push-down
#     (later, on by default) is off for it
#  T4 xlsx table with cols/agg: every pick keeps rowid AS _row; cite cells keep A1 addresses; unknown col dropped
set -u
HERE="$(cd "$(dirname "$0")/.." && pwd)"; ROOT="$(cd "$HERE/../../.." && pwd)"
CASE="$ROOT/.github/skills/askbench/cihc/S3/S3-7371-wtg12-outage"
F="${S3_7371_DIR:-/workspace/datasets/microcosmo/crossapp-cases-1224/cases/soc-15-2021.00_task-7371_v2/files}"
[ -d "$F" ] || { echo "SKIP: corpus dir $F missing"; exit 2; }
Q="$(jq -r '.turns[0].query' "$CASE/case.json")"
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
pass=0; fail=0
ok() { local n="$1"; shift; if "$@" >/dev/null 2>&1; then echo "PASS $n"; pass=$((pass+1)); else echo "FAIL $n"; fail=$((fail+1)); fi; }

S="$HERE/schema/ask-plan.schema.json"
ok T1.optional jq -e '(.properties|has("shape")|not)
  and (.properties.tables.items.properties|has("cols") and has("agg"))
  and ((.properties.tables.items.required//[])|(index("cols")==null and index("agg")==null))' "$S"
ok T1.answer jq -e '.properties.sql.items.properties.kind.enum==["agg","cite","cols"]' "$HERE/schema/answer.schema.json"

W="t.\"asset_id__key\" = 'WTG12' AND CAST(t.p_avg_mw AS REAL)<=0"
jq -n --arg w "$W" '{terms:["WTG-12"],tables:[{table:"hrw_10min_202408_csv",where:$w,cols:["ts_local","p_avg_mw"],agg:"COUNT(*) AS n, MIN(t.ts_local) AS first_ts"}]}' > "$T/p.json"
export PRG_ASK_CELLS=flat  # 53/M.5: asserts read raw .cells
export PRG_ASK_WIDE_BUDGET="${PRG_ASK_WIDE_BUDGET:-80000}"  # 81/C.9: default is unbounded (147a0c); T2/T4 assert the precise fallback path
s=$(date +%s%N); PRG_ASK_PLAN="$T/p.json" PRG_ASK_OUT="$T/a.json" "$HERE/prg-ask.sh" "$F" "$Q" >/dev/null 2>"$T/e"; e=$(date +%s%N)
B=$(jq -c "del(.token_stream,.labels,.earlier)" "$T/a.json" 2>/dev/null | wc -c); [ "$B" -gt 0 ] || B=999999999   # 119 E: minus the 84 L.2 token_stream (top-50 evidence, bounded on its own); 118 A.2: minus .labels (top-K row labels, bounded on its own)
echo "  S3-7371 precise plan: bytes=$B ms=$(( (e-s)/1000000 ))"
ok T2.bytes test "$B" -lt 21000  # 141 F: was 20000 before .intent (139B) + .write_rules (135 B2); .earlier = session history, excluded
ok T2.agg   jq -e '[.cells[]|select(.q==0 and .r==2)|.v]==["3996","2428","2024-08-03 07:20:00"]' "$T/a.json"
ok T2.aggm  jq -e '.sql|map(select(.kind=="agg"))[0]|.truncated==false and .rows_total==2428 and .rows_returned==1' "$T/a.json"
ok T2.cite  jq -e '.sql|map(select(.kind=="cite"))[0]|.truncated==true and .rows_total==2428 and .rows_returned==20 and (.sql|test("rowid AS _row"))' "$T/a.json"
ok T2.keep  jq -e '.sql|map(select(.kind=="cite"))[0].sql|test("t\\.\"asset_id\"") and test("t\\.\"ts_local\"")' "$T/a.json"
ok T2.key   jq -e 'all(.sql[]; .sql|test("t\\.\"asset_id__key\" = .WTG12."))' "$T/a.json"
ok T2.srccol jq -e 'all(.cells[]; (.src|type)=="string" and (.col|type)=="string")' "$T/a.json"
ok T2.addr  jq -e 'any(.cells[]; .q==1 and .v=="2024-08-03 07:20:00" and .at.r==3997)' "$T/a.json"

# Canonical predicates stay byte-identical; the caller supplies the typed key.
WK="t.\"asset_id__key\" = 'WTG12' AND CAST(t.p_avg_mw AS REAL)<=0"
jq -n --arg w "$WK" '{terms:["WTG-12"],tables:[{table:"hrw_10min_202408_csv",where:$w}]}' > "$T/o.json"
# 81/C.5: the 2428-row t.* answer is over budget -> rung 7 would cut it; B.3 identity is about the build, so budget off
PRG_ASK_PUSH=0 PRG_ASK_NO_BUDGET=1 PRG_ASK_NO_GRAPH=1 PRG_ASK_NO_WIDEN=1 PRG_ASK_TERMS=0 PRG_ASK_NO_JOIN=1 PRG_ASK_NO_WCLOSE=1 \
  PRG_ASK_PLAN="$T/o.json" PRG_ASK_OUT="$T/o.a.json" "$HERE/prg-ask.sh" "$F" "$Q" >/dev/null 2>"$T/oe"
ok T3.oldsql jq -e --arg w "$WK" '[.sql[]|{sql,kind}]==[{sql:("SELECT t.rowid AS _row, t.* FROM \"hrw_10min_202408_csv\" t WHERE " + $w), kind:null}] and .sql[0].rows_returned==2428 and .sql[0].truncated==false' "$T/o.a.json"
ok T3.notprecise grep -q 'plan: precise' "$T/oe" -v
# B.3: the same no-cols/agg plan through the pre-81 build (71a1d85) -> answer.json identical minus run meta
B3="${PRG_ASK_B3_REF:-71a1d85}"
if git -C "$ROOT" worktree add -q --detach "$T/wt" "$B3" 2>/dev/null; then
  # 120 Z.1: the pre-120 prg-silo in the worktree takes this session's view files/prg/<name>/ (.built -> store link) for
  # a built OUT and finds no schema there -> run the old build outside the session, in its own PURL_HOME.
  COPILOT_AGENT_SESSION_ID= PURL_HOME="$T/purl" \
  PRG_ASK_NO_GRAPH=1 PRG_ASK_NO_WIDEN=1 PRG_ASK_TERMS=0 PRG_ASK_NO_JOIN=1 PRG_ASK_NO_WCLOSE=1 \
    PRG_ASK_PLAN="$T/o.json" PRG_ASK_OUT="$T/o.b.json" "$T/wt/.github/skills/prg/prg-ask.sh" "$F" "$Q" >/dev/null 2>"$T/be"
  strip='del(.timing_ms,.ask_dir,.artifacts_dir,.session_dir,.meta,.shape,.intent.slots.shape,.token_stream,.labels,.out,.earlier)|.sql|=map(del(.op))|walk(if type=="object" then del(.kind,.ms,.timing_ms) else . end)'
  # 119 E: later additions not in the build -- shape (93), sql[].op (84 L.7), token_stream top-K (84 L.2), labels (118 A.2), out (121 A)
  ok T3.b3ident cmp <(jq -S "$strip" "$T/o.a.json") <(jq -S "$strip" "$T/o.b.json")
  git -C "$ROOT" worktree remove --force "$T/wt" 2>/dev/null
else echo "FAIL T3.b3ident (no worktree at $B3)"; fail=$((fail+1)); fi

jq -n '{terms:["WTG"],tables:[{table:"outage_log_2024_xlsx_outage_log",where:"",cols:["date","turbine","hrs","no_such_col"],agg:"COUNT(*) AS n, SUM(CAST(t.hrs AS REAL)) AS hrs_total"}]}' > "$T/x.json"
PRG_ASK_PLAN="$T/x.json" PRG_ASK_OUT="$T/x.a.json" "$HERE/prg-ask.sh" "$F" "outage hours" >/dev/null 2>"$T/xe"; rc=$?
ok T4.rc test "$rc" = 0
ok T4.rowid jq -e '(.sql|length)==2 and all(.sql[]; .sql|test("rowid\\)? AS _row"))' "$T/x.a.json"
ok T4.a1    jq -e 'any(.cells[]; .q==1 and (.a|type)=="string" and (.a|test("^[A-Z]+[0-9]+$"))) and ([.cells[]|select(.q==0 and .col=="n")|.v]==["8"])' "$T/x.a.json"
ok T4.dropcol jq -e '(.sql|map(.sql)|join(" ")|test("no_such_col"))|not' "$T/x.a.json"

echo "ask-plan-shape: $pass pass, $fail fail"
[ "$fail" = 0 ]

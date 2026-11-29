#!/usr/bin/env bash
# agent-contract-test.sh -- plan 76 C3: the agent-arm answer/replay contract through the REAL
# eval-run.sh + grade-l2.sh + ledger.sh + prg/bench/assert-ask-replay.sh, offline, model-free.
# Fixture = the 76 C1 evidence (hc.sol32 t13003cv c1, Sol full recall but "replay FAIL no
# /tmp/eval-run.*/answer.json"): a fake `copilot` answers with the agent's own two SQLs, cells
# rebuilt by jq/ask-cells.jq into a durable bundle.  Must PASS after scratch cleanup; missing
# replay (scratch / no ask_dir), broken address, unrelated source and missing required source
# must FAIL; github/custom + prompt/interactive metadata; cancelled vs unattempted counted apart.
# Needs the real case dir (crossapp-cases-1224 t13003cv: case.prg.db) and bin2md.
set -u
HERE=$(cd "$(dirname "$0")/.." && pwd)
CASE=${ASKBENCH_CASES:-/workspace/datasets/microcosmo/crossapp-cases-1224/cases}/soc-23-1022.00_task-13003_cv-be521f30
[ -s "$CASE/files/case.prg.db" ] && command -v bin2md >/dev/null || { echo "FAIL fixture: need $CASE/files/case.prg.db + bin2md"; exit 1; }
T=$(mktemp -d /tmp/agentc.XXXXXX); [ -n "${KEEP:-}" ] || trap 'rm -rf "$T"' EXIT
PASS=0 FAIL=0
ok()  { PASS=$((PASS + 1)); echo "PASS $*"; }
bad() { FAIL=$((FAIL + 1)); echo "FAIL $*"; }
check() { local n=$1; shift; if "$@" >/dev/null 2>&1; then ok "$n"; else bad "$n"; fi; }

A=$T/.github/skills/askbench; mkdir -p "$A" "$T/.github/skills/prg/bench" "$T/.github/skills/prg/jq" "$T/bin" "$T/cases" "$T/asks"
cp "$HERE/eval-run.sh" "$HERE/grade-l2.sh" "$HERE/ledger.sh" "$HERE/lib.sh" "$HERE/agent-interactive.py" "$HERE/loop-report.sh" "$A/"
cp "$HERE/../prg/bench/assert-ask-replay.sh" "$T/.github/skills/prg/bench/"; cp "$HERE/../prg/jq/ask-cells.jq" "$T/.github/skills/prg/jq/"
cp -r "$CASE" "$T/cases/"
printf '#!/bin/sh\nexit 0\n' > "$T/bin/room"
printf '#!/bin/sh\nexit 0\n' > "$T/bin/bench-gate.sh"
cat > "$T/bin/sleep" <<'EOF'
#!/usr/bin/env bash
if [ -n "${FAKE_SLEEP_LOG:-}" ]; then printf '%s\n' "$1" >> "$FAKE_SLEEP_LOG"; exit 0; fi
exec /usr/bin/sleep "$@"
EOF
# fake agent: FAKE_MODE valid|scratch|noask|addr|unrelated|onesrc|hang; -p or -i (interactive PTY)
cat > "$T/bin/copilot" <<'EOF'
#!/usr/bin/env bash
set -u; mode=-p; P=""; SID=""
while [ $# -gt 0 ]; do case $1 in -p|-i) mode=$1; P=$2; shift 2;; --session-id) SID=$2; shift 2;; *) shift;; esac; done
echo "$mode ${COPILOT_PROVIDER_TYPE:-}" >> "$FAKE_LOG"
if [ "$FAKE_MODE" = startup429 ] && [ "$(wc -l < "$FAKE_LOG")" -le "${FAKE_STARTUP_FAILURES:-1}" ]; then
  echo "Failed to load models: 429 too many requests" >&2
  echo "retry-after: ${FAKE_RETRY_AFTER:-2}" >&2
  mkdir -p "$HOME/.copilot/session-state/$SID"   # as CLI 1.0.98: start+shutdown events even on a startup 429
  printf '{"type":"session.start"}\n{"type":"session.shutdown"}\n' > "$HOME/.copilot/session-state/$SID/events.jsonl"
  exit 1
fi
[ "$FAKE_MODE" = startup401 ] && { echo "Failed to load models: 401 Unauthorized" >&2; exit 1; }
OUT=${PRG_ASK_OUT:?eval must export PRG_ASK_OUT}; DIR=$(sed -n 's:^/prg ask \([^ ]*/files\) .*:\1:p' <<<"$P")
[ "$P" = "/prg ask $DIR \"${P#*\"}" ] || { echo "prompt is not a bare /prg ask: $P" >&2; exit 9; }
EV=$HOME/.copilot/session-state/$SID; mkdir -p "$EV"
[ "$FAKE_MODE" = session429 ] && {
  echo '{"type":"session.error","data":{"errorType":"rate_limit"}}' > "$EV/events.jsonl"
  echo "Failed to load models: 429 too many requests" >&2
  exit 1
}
[ "$FAKE_MODE" = hang ] && exec sleep 60
D=$FAKE_ASK/$SID; mkdir -p "$D"; : > "$D/cells"; : > "$D/sql"; i=0
q() { local s=$1 f=$2 sh=$3 nn; nn=$(printf %02d $i); printf '%s\n' "$s" > "$D/$nn.sql"
  bin2md --query "$DIR/case.prg.db" "$s" > "$D/q" 2>/dev/null
  jq -sc --argjson q $i --arg file "$f" --argjson sheet "$sh" --argjson at null --argjson srcs null -f "$FAKE_JQ" "$D/q" >> "$D/cells"
  jq -nc --argjson q $i --arg s "$s" --arg f "$f" --argjson sh "$sh" --arg nn "$nn.sql" '{q:$q,sql:$s,file:$f,sheet:$sh,sql_file:$nn,at:null}' >> "$D/sql"
  i=$((i+1)); }
[ "$FAKE_MODE" = onesrc ] || q 'SELECT rowid AS _row, * FROM "_1294_1158_okonkwo_award_docx"' "1294-1158 Okonkwo award.docx" null
q "SELECT rowid AS _row, * FROM \"case_tracking_2025_xlsx_2025\" WHERE \"case\" = '17-25-1294-1158'" "case tracking 2025.xlsx" '"2025"'
[ "$FAKE_MODE" = unrelated ] && q 'SELECT rowid AS _row, * FROM "_1166_9931_guzman_anesthesia_award_docx"' "1166-9931 Guzman anesthesia award.docx" null
ad=$D; [ "$FAKE_MODE" = scratch ] && ad=$ASKBENCH_OUT
jq -n --arg ad "$ad" --arg o "$DIR" --slurpfile s "$D/sql" --slurpfile c "$D/cells" \
  '{artifacts_dir:$o, ask_dir:$ad, sql:$s, token_stream:[], cells:$c}' > "$D/answer.json"
[ "$FAKE_MODE" = addr ] && jq '(.cells|map(.a!=null)|index(true)) as $k | .cells[$k].a="ZZ999"' "$D/answer.json" > "$D/a" && mv "$D/a" "$D/answer.json"
if [ "$FAKE_MODE" = noask ]; then jq 'del(.ask_dir)' "$D/answer.json" > "$OUT"; rm -rf "$D"; else cp "$D/answer.json" "$OUT"; fi
[ "$FAKE_MODE" = scratch ] && rm -rf "$D"
if [ $mode = -i ]; then
  stty raw 2>/dev/null
  for e in '{"type":"assistant.turn_start","data":{"turnId":"0"}}' '{"type":"assistant.message","data":{"turnId":"0","content":"Done","phase":"final"}}' '{"type":"assistant.turn_end","data":{"turnId":"0"}}'; do echo "$e" >> "$EV/events.jsonl"; done
  head -c1 >/dev/null
fi
echo '{"type":"session.shutdown","data":{"totalPremiumRequests":1,"modelMetrics":{"m":{"requests":{"count":2}}}}}' >> "$EV/events.jsonl"
EOF
chmod +x "$A"/*.sh "$T/.github/skills/prg/bench/assert-ask-replay.sh" "$T/bin/"*
jq -c --arg g "$HERE/bench/fixtures/agent-t13003cv.jgold.json" '{id:"t13003cvbe521f30",qid:"c1",fids:["j1"],challenge:true,
  query:"Pull up the Okonkwo award doc line items next to the 2025 sheet row for 17-25-1294-1158 so I can fill in the award.",
  join:{jgold:$g,files:["1294-1158 Okonkwo award.docx","case tracking 2025.xlsx"]}}' -n > "$T/qs.jsonl"
export PATH="$T/bin:$PATH" HOME=$T/home ASKBENCH_EVAL=$T/ev ASKBENCH_CASES=$T/cases EVAL_SRC=$T/qs.jsonl EVAL_NO_POST=1 EVAL_NO_GIT=1 \
       PRG_SHA=p GRADE_SHA=g FLEET_BOX=tbox FAKE_LOG=$T/calls FAKE_ASK=$T/asks FAKE_JQ=$T/.github/skills/prg/jq/ask-cells.jq ASKBENCH_ARM=agent EVAL_LAUNCH_JITTER=0
unset ASKBENCH_AGENT_PROVIDER ASKBENCH_AGENT_MODE ASKBENCH_MODEL COPILOT_PROVIDER_TYPE COPILOT_PROVIDER_BASE_URL
R() { local it=$1; shift; env "$@" bash "$A/eval-run.sh" "$it" --shard 1/1 -P 1 >"$T/out" 2>"$T/err"; }
run() { ls -d "$T/ev/$1"/shard.1/*/c1/run.* | tail -1; }
g() { jq -r "$2" "$(run "$1")/grade.l2.json"; }

# valid full recall: PASS, replay PASS, durable bundle survives scratch cleanup
R ok1 FAKE_MODE=valid; RD=$(run ok1)
check "valid: PASS recall=1 replay=PASS ($(g ok1 '"\(.verdict) \(.recall) \(.replay) \(.why)"'))" jq -e '.verdict=="PASS" and .recall==1 and .replay=="PASS"' "$RD/grade.l2.json"
check "valid: graded ask_dir is the durable run bundle" [ "$(jq -r .ask_dir "$RD/answer.json")" = "$RD/ask" ]
find "$T/asks" -mindepth 1 -maxdepth 1 -exec rm -rf -- {} +   # the agent's own dir goes too: the run bundle must be self-contained
check "valid: bundle replays after scratch + agent dir cleanup" bash "$T/.github/skills/prg/bench/assert-ask-replay.sh" "$RD/ask"
check "valid: no evaluator scratch copied into the bundle" [ ! -e "$RD/ask/cases.by-id" -a ! -e "$RD/ask/questions.jsonl" -a ! -e "$RD/ask/run" ]
check "valid: ledger row PASS" jq -e '.verdict=="PASS"' "$T/ev/ok1/shard.1/ledger.jsonl"
check "default meta: github + prompt" jq -e '.arm=="agent" and .provider=="github" and .agent_mode=="prompt"' "$T/ev/ok1/meta.json"
check "default launch: -p, provider env cleared" grep -qx -- '-p ' "$FAKE_LOG"
check "arm.json from session shutdown (calls=2)" jq -e '.arm=="agent" and .calls==2 and .rc==0' "$RD/arm.json"
check "summary: cancelled=0 unattempted=0" grep -q 'qs=1 pass=1 cancelled=0 unattempted=0' "$T/out"

# mutations that must FAIL
for m in scratch:replay noask:replay addr:replay unrelated:unrelated onesrc:single-source; do
  R "m${m%%:*}" FAKE_MODE=${m%%:*} >/dev/null; RD=$(run "m${m%%:*}"); w=$(g "m${m%%:*}" .why)
  check "${m%%:*} -> FAIL ($w)" jq -e --arg k "${m#*:}" '.verdict=="FAIL" and (.why|startswith($k))' "$RD/grade.l2.json"
done

# metadata: custom provider + interactive mode
: > "$FAKE_LOG"
R cu1 FAKE_MODE=valid ASKBENCH_AGENT_PROVIDER=custom ASKBENCH_AGENT_MODE=interactive COPILOT_PROVIDER_TYPE=openai COPILOT_PROVIDER_BASE_URL=http://l/v1
check "custom+interactive meta" jq -e '.provider=="custom" and .agent_mode=="interactive"' "$T/ev/cu1/meta.json"
check "interactive launch: -i, custom route kept" grep -qx -- '-i openai' "$FAKE_LOG"
check "interactive answer PASS" jq -e '.verdict=="PASS" and .replay=="PASS"' "$(run cu1)/grade.l2.json"

# 76 Z1: model-free regrade of retained answers into a NEW iter at another grade_sha
: > "$FAKE_LOG"
R rg1 EVAL_REGRADE=ok1 GRADE_SHA=g2 ASKBENCH_ARM=keyword
check "regrade: no model call" [ ! -s "$FAKE_LOG" ]
check "regrade meta: source identity, new grade, regraded_from" jq -e '.arm=="agent" and .provider=="github" and .prg_sha=="p" and .grade_sha=="g2" and .regraded_from.iter=="ok1" and .regraded_from.grade_sha=="g"' "$T/ev/rg1/meta.json"
check "regrade: verdict kept PASS + replay ($(g rg1 '"\(.verdict) \(.replay)"'))" jq -e '.verdict=="PASS" and .replay=="PASS"' "$(run rg1)/grade.l2.json"
cp -r "$T/ev/ok1" "$T/ev/okd"; mkdir -p "$T/drift"; echo 'SELECT 1;' > "$T/drift/00.sql"   # live ask_dir drifted after grading
for f in "$T"/ev/okd/shard.1/*/c1/run.*/answer.json; do jq --arg d "$T/drift" '.ask_dir=$d' "$f" > "$f.t" && mv "$f.t" "$f"; done
R rg3 EVAL_REGRADE=okd GRADE_SHA=g3
check "regrade ignores a drifted live ask_dir" jq -e '.verdict=="PASS" and .replay=="PASS"' "$(run rg3)/grade.l2.json"
R rg2 EVAL_REGRADE=mscratch GRADE_SHA=g2
check "regrade: FAIL stays FAIL ($(g rg2 .why))" jq -e '.verdict=="FAIL"' "$(run rg2)/grade.l2.json"
check "regrade into the source iter refused" bash -c '! env EVAL_REGRADE=ok1 bash "$0/eval-run.sh" ok1 --shard 1/1 -P 1' "$A"

# Startup discovery failures are not in-session rate limits or changed verdicts.
: > "$FAKE_LOG"
R sr1 FAKE_MODE=startup429 FAKE_SLEEP_LOG="$T/sleeps" FAKE_RETRY_AFTER=7 EVAL_LAUNCH_JITTER=2 EVAL_STALL_FIRST=0
RD=$(run sr1)
check "startup429 recovered by actual second launch" jq -e '.verdict=="PASS" and .replay=="PASS"' "$RD/grade.l2.json"
check "startup429 counted separately from session errors" jq -e '.s429==1 and .e429==0 and .stall_retry==0' "$RD/arm.json"
check "startup jitter and visible retry-after honored" awk 'NR==1||NR==3{if($1<0||$1>2)exit 1} NR==2{if($1<7||$1>10)exit 1} END{if(NR!=3)exit 1}' "$T/sleeps"
check "startup failure diagnostics retained" grep -q 'Failed to load models' "$RD/startup.1.err"
check "ledger retains startup telemetry" jq -e '.s429==1 and .e429==0 and .verdict=="PASS"' "$T/ev/sr1/shard.1/ledger.jsonl"
bash "$A/loop-report.sh" sr1 > "$T/report"
check "loop report separates startup and session 429s" grep -q '429 startup_failures=1 session_errors=0' "$T/report"
: > "$FAKE_LOG"
R sr2 FAKE_MODE=startup429 FAKE_STARTUP_FAILURES=99 FAKE_SLEEP_LOG="$T/sleeps" EVAL_STALL_FIRST=0
check "persistent startup429 stops after three actual attempts" [ "$(wc -l < "$FAKE_LOG")" = 3 ]
check "persistent startup429 retains ERROR provenance" jq -e '.verdict=="ERROR" and .why=="startup429"' "$(run sr2)/grade.l2.json"
check "persistent startup429 counts all three failures" jq -e '.s429==3 and .e429==0' "$(run sr2)/arm.json"
: > "$FAKE_LOG"
R sr3 FAKE_MODE=startup429 FAKE_RETRY_AFTER=7 EVAL_TIMEOUT=2 EVAL_STALL_FIRST=0
check "startup retry never extends the question timeout" jq -e '.rc==124 and .s429==1' "$(run sr3)/arm.json"
check "startup deadline exhaustion stays cancelled ERROR" jq -e '.verdict=="ERROR" and (.why|startswith("cancelled:"))' "$(run sr3)/grade.l2.json"
: > "$FAKE_LOG"
R sr4 FAKE_MODE=session429 EVAL_STALL_FIRST=0
check "in-session failure is not retried as startup" [ "$(wc -l < "$FAKE_LOG")" = 1 ]
check "in-session and startup counters remain separate" jq -e '.s429==0 and .e429==1' "$(run sr4)/arm.json"
: > "$FAKE_LOG"
R sr5 FAKE_MODE=startup401 EVAL_STALL_FIRST=0
check "startup authentication error is not retried" [ "$(wc -l < "$FAKE_LOG")" = 1 ]
check "startup authentication error retains original cause" jq -e '.verdict=="ERROR" and .why=="prg-ask exit=1 (prg-ask.err)"' "$(run sr5)/grade.l2.json"

pids=()
for i in 1 2 3 4; do
  env FAKE_MODE=startup429 FAKE_STARTUP_FAILURES=1 FAKE_LOG="$T/fleet.$i.calls" FAKE_SLEEP_LOG="$T/fleet.$i.sleeps" EVAL_STALL_FIRST=0 \
    bash "$A/eval-run.sh" "fleet$i" --shard 1/1 -P 1 > "$T/fleet.$i.out" 2> "$T/fleet.$i.err" &
  pids+=("$!")
done
for pid in "${pids[@]}"; do wait "$pid" || bad "simultaneous startup fixture runner"; done
check "four simultaneous runs recover startup429 without ERROR rows" jq -se 'length==4 and all(.verdict=="PASS" and .s429==1 and .e429==0)' "$T"/ev/fleet*/shard.1/ledger.jsonl

# cancelled (timeout) vs unattempted (no case dir -> no row) are counted apart
jq -c '.id="tMISSING"' "$T/qs.jsonl" >> "$T/qs.jsonl"
R ca1 FAKE_MODE=hang EVAL_TIMEOUT=2
check "cancelled row: ERROR why=cancelled" jq -e '.verdict=="ERROR" and (.why|startswith("cancelled"))' "$(run ca1)/grade.l2.json"
check "summary: cancelled=1 unattempted=1 ($(grep -o 'cancelled=[0-9]* unattempted=[0-9]*' "$T/out"))" grep -q 'qs=1 pass=0 cancelled=1 unattempted=1' "$T/out"

# 76: the skill route's builder -- a caller plan through prg-ask.sh (no model) = schema-valid, replaying, both sources
PD=$(mktemp -d); cp -r "$CASE/files" "$PD/f"
jq -n '{terms:["17-25-1294-1158"],tables:[{table:"_1294_1158_okonkwo_award_docx",where:""},
  {table:"case_tracking_2025_xlsx_2025",where:"CAST(t.\"case\" AS TEXT) LIKE '"'"'%1294-1158%'"'"'"},{table:"no_such"}]}' > "$PD/plan.json"
PRG_ASK_CELLS=flat PRG_ASK_PLAN=$PD/plan.json PRG_ASK_OUT=$PD/out.json "$HERE/../prg/prg-ask.sh" "$PD/f" "Okonkwo award vs 2025 row 17-25-1294-1158" > "$PD/ans.json" 2>"$PD/err"
check "PRG_ASK_PLAN: answer is model-plan, 2 sources, PRG_ASK_OUT = stdout" jq -e --slurpfile o "$PD/out.json" '.intent.by=="model-plan" and ([.cells[].file]|unique|length)==2 and . == $o[0]' "$PD/ans.json"
check "PRG_ASK_PLAN: unknown table reported on stderr" grep -q 'no_such: no such table' "$PD/err"
check "PRG_ASK_PLAN: bundle replays" bash "$HERE/../prg/bench/assert-ask-replay.sh" "$(jq -r .ask_dir "$PD/ans.json")"
echo '{"tables":[]}' > "$PD/bad.json"
check "PRG_ASK_PLAN: empty plan exits 2" bash -c 'PRG_ASK_PLAN=$1 "$2" "$3" q >/dev/null 2>&1; [ $? = 2 ]' _ "$PD/bad.json" "$HERE/../prg/prg-ask.sh" "$PD/f"
rm -rf "$PD"

echo "== agent-contract: $PASS pass, $FAIL fail"
[ "$FAIL" = 0 ]

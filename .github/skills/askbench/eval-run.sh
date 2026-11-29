#!/usr/bin/env bash
# eval-run.sh -- plan 74 C1/C2: RUN one eval shard -> kept run dirs + ledger rows.
# usage: eval-run.sh ITER --shard i/N [-P J] [--no-post]   |   eval-run.sh ITER --merge
#   --merge: pull each shard ledger named by its RUN finding (ledger=path@box), cat -> <ITER>/ledger.jsonl, loop-report
#   ITER   name (or abs dir) under ${ASKBENCH_EVAL:-/workspace/askbench-eval}/
#   source questions (first that exists; override with EVAL_SRC=FILE|DIR; a missing shard
#   is first rsynced from \$EVAL_HUB (c13) <eval>/e1224/shard.<i>/):
#     $EVAL_SRC  |  <eval>/e1224/shard.<i>/questions.jsonl (B1 shard, used whole)
#     |  <eval>/e1224/questions.jsonl (merged; cases split round-robin i/N by sorted id)
#     A DIR source = every <DIR>/*/questions.jsonl (an askbench-review/iterN folder).
#   EVAL_ORDER=LEDGER[,..]: dispatch cases slowest-first by that ledger's wall_s (75 G4; default: sorted id)
#   per question (each step capped at EVAL_TIMEOUT=600s -> verdict ERROR + why; cases in parallel, -P default nproc; questions of one case serial):
#     prg-ask.sh (PRG_ASK_NO_MODEL=1 only on ARM=keyword; lserver|ghe call the model) -> grade-l2.sh -> keep
#     ASKBENCH_ARM=agent (plan 76 B1): the producer is `copilot --model ${ASKBENCH_AGENT_MODEL:-gpt-6.1-sol}
#       -p "/prg ask DIR \"Q\" ..."` (provider env unset = stock GitHub account) writing answer.json;
#       run dir gets arm.json {arm,model,session,rc,wall_s,calls,premium,nano_aiu}; grade unchanged.
#       ASKBENCH_AGENT_PROVIDER=custom preserves the configured h/L-server provider.
#       ASKBENCH_AGENT_MODE=interactive uses a clean PTY with -i instead of -p.
#       EVAL_LAUNCH_JITTER=2 spreads CLI startup bursts; startup /models 429s get
#       at most two retries within EVAL_TIMEOUT, recorded separately as s429.
#       Backoff honors a visible numeric retry-after (minimum 2s), plus jitter.
#       s429/e429 are SDK counters, not lserver inference 429s; launch jitter
#       mitigates per-account discovery bursts, not a hard fleet-wide RPM cap.
#     <ITER>/shard.<i>/<id>/<qid>/run.<ts>/{ask/,answer.json,grade.l2.json}
#     beside <id>/questions.jsonl + jgold.json (the review-folder layout, so
#     prg-ask-why.sh and ledger.sh read it unchanged) -> ledger.sh row.
#   end: <ITER>/shard.<i>/ledger.jsonl (rewritten from this run's dirs), one summary
#     line, and the 74 Context RUN finding in room core unless --no-post / EVAL_NO_POST=1:
#     run iter=<it> shard=<i>/<n> qs=<k> pass=<p> ledger=<path>@<box>
#   sync (plan 75 D2): the shard ledger is committed+pushed to askbench-eval via ae-sync.sh
#     (EVAL_NO_GIT=1 skips); --merge pulls git first, rsyncs only shards not in git.
#   --merge (C2): cat <ITER>/shard.*/ledger.jsonl > <ITER>/ledger.jsonl; loop-report.sh it.
# plan 77 telemetry (model-free bookkeeping, no prompts/answers/credentials):
#   meta  <ITER>/meta.json (first shard creates) + <ITER>/shard.<i>/meta.json, schema 1
#         {schema,iter,arm,provider,model,prg_sha,grade_sha,source,started_utc};
#         arm=$ASKBENCH_ARM keyword|lserver|ghe (default keyword) -> provider none|custom|github,
#         model=$ASKBENCH_MODEL (lserver defaults to the effective PRG model, keyword "none").  Identity (all but started_utc) mismatch vs the
#         iter meta -> exit 3 before any question runs; --merge refuses mixed shard metas (exit 3).
#   events <ITER>/shard.<i>/progress.jsonl, schema 1 {schema,ts,iter,shard,box,seq,event,case,
#         qid,verdict,wall_ms,calls}; event start (before xargs; +total, +pid = this runner, for the watcher's writer-exit check, +owner 75 L5) | question (after its ledger row)
#         | done (after the row-count check); seq allocated under flock(progress.lock).
#         start also carries total = planned questions (the watcher's graded/total).
#         calls = model HTTP requests per question (keyword/regrade 0; lserver/ghe = wc -l llm.calls; agent = modelMetrics).
#         backends = counts of the fifth llm.calls column (older four-column rows = substrate). Watch: fleet.py eval-watch.
# plan 99 A: model-calling runs pass bin/bench-gate.sh auto ITER first (EVAL_RELEASE=1 for an e1224
#   release); EVAL_BASE=<iter> arms the 250-row prefix abort (EVAL_PREFIX, EVAL_NOISE) -> STOP.
#   plan 100 A: a shard judges only at >= 50 graded; <ITER>/STOP (pooled, bench-gate.sh pool) stops every shard.
#   plan 100 B: an e1224/shard.<i> source needs N = its shard count (else exit 3 "e1224 has K source
#   shards; run --shard i/K"); --merge of an e1224 iter exits 3 on MISSING/EXTRA qids vs e1224/questions.jsonl
#   (EVAL_MERGE_PARTIAL=1 or <ITER>/STOP: report only).
# Exit 0 = every question produced a ledger row; 1 = some missing; 2 = usage/no questions; 3 = meta, gate or shard count.
set -uo pipefail
H="$(cd "$(dirname "$0")" && pwd)"; . "$H/lib.sh"; PRG="$H/../prg"
EV="${ASKBENCH_EVAL:-/workspace/askbench-eval}"; BOX="${FLEET_BOX:-$(hostname -s)}"
usage() { sed -n '2,35p' "$0" >&2; exit 2; }
# ---- plan 77 telemetry ------------------------------------------------------------
# event SD EVENT [CASE QID VERDICT WALL_MS]: append one schema-1 progress event to
#   SD/progress.jsonl; seq = line count + 1, allocated and written under one flock.
event() {
  local sd=$1 ev=$2 c=${3:-} q=${4:-} v=${5:-} w=${6:-0} k=0 x=${EVENT_TOTAL:-}
  local backends='{}'
  [ "$ev" = question ] && k=${EVAL_CALLS:-0}
  [ "$ev" = question ] && backends=${EVAL_BACKENDS:-'{}'}
  ( flock 9; n=$(( $(wc -l 2>/dev/null < "$sd/progress.jsonl" || echo 0) + 1 ))
    jq -nc --arg ts "$(date -u +%Y-%m-%dT%H:%M:%SZ)" --arg it "$IT" --arg sh "${sd##*.}" --arg b "$BOX" \
      --argjson n "$n" --arg e "$ev" --arg c "$c" --arg q "$q" --arg v "$v" --argjson w "$w" --argjson k "$k" --argjson backends "$backends" \
      '{schema:1,ts:$ts,iter:$it,shard:($sh|tonumber),box:$b,seq:$n,event:$e,
        case:(if $c=="" then null else $c end),qid:(if $q=="" then null else $q end),
        verdict:(if $v=="" then null else $v end),wall_ms:$w,calls:$k}
       + (if $e=="start" then {total:('"${x:-null}"'),pid:('"${EVENT_PID:-null}"'),owner:$ENV.EVAL_OWNER} else {} end)
       + (if $backends!={} then {backends:$backends} else {} end)
       + (if $e=="stop" then {why:$ENV.EVENT_WHY} else {} end)' >> "$sd/progress.jsonl"
  ) 9>> "$sd/progress.lock"; }
# meta_id FILE: the identity fields (all of schema 1 but started_utc and the 75 L5 who-fields
#   owner/topic: two owners' shards of one iter still merge; source with its /shard.<i>/ folded:
#   two shards of one iter on one box share the iter meta -- c10 iter1g 5+11), compact
meta_id() { jq -cS 'del(.started_utc, .owner, .topic, .runs, .status, .n_rows, .aborted_why, .aborted_utc) | if .source then .source |= sub("/shard\\.[0-9]+/"; "/") else . end
  | (.prg_sha, .grade_sha) |= (if type=="string" then .[0:7] else . end)' "$1" 2>/dev/null; }  # 75 Y2: %h is 7 or 8 chars by box
if [ "${1:-}" = --event ]; then shift; IT=${IT:-$(basename "$(dirname "$1")")}; EVAL_CALLS=${EVAL_CALLS:-0}; event "$@"; exit; fi
# ---- internal: one case (called by xargs) ------------------------------------
if [ "${1:-}" = --case ]; then
  GIT="$H/../../.."
  CD=$2; ID=$(basename "$CD"); C=$(cat "$CD/case.dir" 2>/dev/null)
  [ -d "$C/files" ] || { echo "eval-run: no case dir for $ID" >&2; exit 1; }
  S=$(mktemp -d /tmp/eval-run.XXXXXX); trap 'rm -rf "$S"' EXIT
  for f in cases.tsv utter.tsv traps.txt gold qcache jgold-cache; do
    [ -e "$H/out/$f" ] && ln -s "$H/out/$f" "$S/$f"; done
  mkdir -p "$S/cases.by-id"; ln -s "$C" "$S/cases.by-id/$ID"   # B ids may be short (t15283cv)
  cp "$CD/questions.jsonl" "$S/questions.jsonl"
  TO=${EVAL_TIMEOUT:-600}
  # 75 Y1e (hc.sibling_pick): model-free only on the keyword arm.  The old blanket default 1
  # made every ASKBENCH_ARM=lserver|ghe round a keyword round (r0: 30/30 rows calls=0, intent.by=keyword).
  [ "${ASKBENCH_ARM:-keyword}" = keyword ] && : "${PRG_ASK_NO_MODEL:=1}"
  export ASKBENCH_OUT=$S ASKBENCH_RUN=$S/run PRG_ASK_NO_MODEL=${PRG_ASK_NO_MODEL:-}
  SDIR=$(dirname "$CD")
  while IFS= read -r row; do
    # plan 100 A.2: the fleet pool (bench-gate.sh pool) writes <ITER>/STOP; honor it when newer than this shard's meta
    [ -e "$SDIR/STOP" ] || { [ "${SDIR%/*}/STOP" -nt "$SDIR/meta.json" ] && cp "${SDIR%/*}/STOP" "$SDIR/STOP"; }
    [ -e "$SDIR/STOP" ] && break   # early stop: no new question once the shard is ruled hopeless
    QID=$(jq -r .qid <<<"$row"); Q=$(jq -r .query <<<"$row"); q0=${EPOCHREALTIME/./}; EVAL_BACKENDS='{}'
    RD="$CD/$QID/run.$(date -u +%Y%m%dT%H%M%SZ)"; mkdir -p "$RD/ask"
    A="$S/$QID.answer.json"
    RW=""
    if [ -n "${EVAL_REGRADE:-}" ]; then   # plan 76 Z1: producer = the retained answer of EVAL_REGRADE (no model call)
      SRD=$(ls -d "$EVAL_REGRADE"/shard.*/"$ID"/"$QID"/run.* 2>/dev/null | sort | tail -1); rm -f "$A"
      [ -n "$SRD" ] && [ -s "$SRD/arm.json" ] && cp "$SRD/arm.json" "$RD/"
      if [ -n "$SRD" ] && [ -s "$SRD/answer.json" ] && jq -e '.verdict!="ERROR" or (.why|tostring|startswith("grade-l2"))' "$SRD/grade.l2.json" >/dev/null 2>&1; then
        cp -r "$SRD/ask/." "$RD/ask/" 2>/dev/null; rm -rf "$RD/ask/cases.by-id" "$RD/ask/questions.jsonl" "$RD/ask/run"
        cp "$SRD/answer.json" "$A"; rc=0   # artifacts_dir absent on this box -> the case's own case.prg.db
        [ -s "$(jq -r '.artifacts_dir // ""' "$A")/case.prg.db" ] || { jq --arg f "$C/files" '.artifacts_dir=$f' "$A" > "$A.t" && mv -f "$A.t" "$A"; }
      else rc=6; RW=$(jq -r '.why // "no grade"' "$SRD/grade.l2.json" 2>/dev/null); RW="${RW:-no retained run} (regrade: source row kept)"; fi
      EVAL_CALLS=0
    elif [ "${ASKBENCH_ARM:-script}" = agent ]; then   # plan 76 B1: the answer producer is the agent
      SID=$(cat /proc/sys/kernel/random/uuid); t0q=$(date +%s); rm -f "$A"
      # 76: bare skill call.  The skill route plans tables and prg-ask.sh (PRG_ASK_PLAN) builds
      # SQL/cells/answer.json/bundle -- the L-server builder, so no answer is hand-written.
      P="/prg ask $C/files \"$Q\""; export PRG_ASK_OUT="$A"
      # 75 G5.gold_sibling: the user's open workbook (product context, emit.py) -> prg-ask.sh near-copy pin;
      # not in the prompt (cj01 r1: a prompt hint gained 19 / lost 19 on gold250).  EVAL_NO_WORKBOOK=1 = off.
      export PRG_ASK_WORKBOOK=""; [ "${EVAL_NO_WORKBOOK:-0}" = 1 ] || PRG_ASK_WORKBOOK=$(jq -r '.workbook // ""' <<<"$row")
      LAUNCH=(copilot)
      [ "${ASKBENCH_AGENT_MODE:-prompt}" = interactive ] && LAUNCH=(python3 "$H/agent-interactive.py")
      # 90 G4: lean startup (EVAL_AGENT_LEAN=1 default): no builtin/cserver MCP, no remote, no update
      # check -- copilot init start->user.message 3.5s -> 1.8s, ~2-3s/q off the wall.
      [ "${EVAL_AGENT_LEAN:-1}" = 1 ] && [ "${LAUNCH[0]}" = copilot ] &&
        LAUNCH+=(--disable-builtin-mcps --disable-mcp-server cserver --no-remote --no-auto-update)
      PROVIDER_ENV=(env -u COPILOT_MODEL -u COPILOT_PROVIDER_MODEL_ID -u COPILOT_PROVIDER_WIRE_MODEL)
      [ "${ASKBENCH_AGENT_PROVIDER:-github}" = github ] &&
        PROVIDER_ENV+=(-u COPILOT_PROVIDER_TYPE -u COPILOT_PROVIDER_BASE_URL -u COPILOT_PROVIDER_API_KEY)
      # 75 G4: stall watchdog.  The gold tail (g4.r0 t20729v1, g4.r1 t5666v1) is ONE model turn silent
      # 120+ s (events.jsonl idle) then the cap; the max idle gap of every rc=0 run was <=65 s (213 runs).
      # EVAL_STALL=S: stop a session idle S s and relaunch it ONCE (new session id, remaining budget).
      launch_jitter=${EVAL_LAUNCH_JITTER:-2}
      [[ "$launch_jitter" =~ ^[0-9]+([.][0-9]+)?$ ]] ||
        { echo "eval-run: EVAL_LAUNCH_JITTER must be nonnegative seconds" >&2; exit 2; }
      try=0; s429=0; tq=$TO
      while :; do
        jitter=$(awk -v j="$launch_jitter" -v r="$RANDOM" 'BEGIN{printf "%.3f", j*r/32768}')
        tq=$(( TO - ($(date +%s) - t0q) ))
        awk -v d="$jitter" -v t="$tq" 'BEGIN{exit !(d<t)}' || { rc=124; break; }
        sleep "$jitter" || exit 2
        tq=$(( TO - ($(date +%s) - t0q) )); [ "$tq" -gt 0 ] || { rc=124; break; }
        EVJ="$HOME/.copilot/session-state/$SID/events.jsonl"
        ( cd "$GIT" && exec timeout -k 30 "$tq" "${PROVIDER_ENV[@]}" \
            "${LAUNCH[@]}" -p "$P" --model "${ASKBENCH_AGENT_MODEL:-gpt-6.1-sol}" --session-id "$SID" $(bash /workspace/cluster/bin/copilot-allow-args.sh) -s ) \
            > "$RD/agent.out" 2> "$RD/prg-ask.err" </dev/null &
        apid=$!; stalled=0
        # 90 D.fix: EVAL_STALL_FIRST=S (default 180, 0=off) = the same relaunch, but only while NO tool
        # has started: the s90 D.r2/D.r3 600 s timeouts (9 qs) were all a first model turn that never
        # returned (0 tool calls, events idle after assistant.turn_start); healthy first-turn max was
        # 139 s over 991 runs, while later idle gaps reach ~320 s -- so a global EVAL_STALL default would cut good runs.
        SF=${EVAL_STALL_FIRST:-180}
        if { [ -n "${EVAL_STALL:-}" ] || [ "$SF" -gt 0 ]; } && [ $try = 0 ]; then
          while kill -0 "$apid" 2>/dev/null; do sleep 5
            [ -f "$EVJ" ] || continue
            idle=$(( $(date +%s) - $(stat -c %Y "$EVJ") ))
            if { [ -n "${EVAL_STALL:-}" ] && [ $idle -ge "$EVAL_STALL" ]; } ||
               { [ "$SF" -gt 0 ] && [ $idle -ge "$SF" ] && ! grep -q '"type":"tool.execution_start"' "$EVJ"; }; then
              stalled=1; kill -TERM "$apid" 2>/dev/null; break; fi   # timeout forwards TERM to copilot
          done
        fi
        wait "$apid"; rc=$?
        # 100 E: "before session events" = nothing past session.start/shutdown -- CLI 1.0.98 writes both
        # even when /models 429s (live 4x30 burst: all 4 startup 429s had a 2-line events.jsonl).
        if [ "$stalled" = 0 ] && [ "$rc" = 1 ] &&
           ! grep -qvE '"type":"session\.(start|shutdown)"' "$EVJ" 2>/dev/null &&
           grep -qi 'Failed to load models' "$RD/agent.out" "$RD/prg-ask.err" &&
           grep -qE '(^|[^0-9])429([^0-9]|$)' "$RD/agent.out" "$RD/prg-ask.err"; then
          s429=$((s429 + 1))
          [ "$s429" -lt 3 ] || { RW="startup429"; break; }
          retry_after=$(sed -nE 's/.*[Rr]etry-[Aa]fter[": =]+([0-9]+).*/\1/p' "$RD/agent.out" "$RD/prg-ask.err" | sort -n | tail -1)
          backoff=$(awk -v a="${retry_after:-2}" -v r="$RANDOM" 'BEGIN{printf "%.3f", (a>2?a:2)+3*r/32768}')
          tq=$(( TO - ($(date +%s) - t0q) ))
          awk -v d="$backoff" -v t="$tq" 'BEGIN{exit !(d<t)}' || { rc=124; break; }
          printf 'startup429 session=%s retry=%s wait=%ss\n' "$SID" "$s429" "$backoff" >> "$RD/startup.log"
          mv "$RD/agent.out" "$RD/startup.$s429.out"
          mv "$RD/prg-ask.err" "$RD/startup.$s429.err"
          sleep "$backoff" || exit 2
          SID=$(cat /proc/sys/kernel/random/uuid); rm -f "$A"
          continue
        fi
        [ $stalled = 1 ] || break
        try=1; tq=$(( TO - ($(date +%s) - t0q) )); [ $tq -ge 30 ] || { rc=124; break; }
        echo "75 G4 stall ${EVAL_STALL:-first-turn ${SF}}s: relaunch after session $SID" >> "$RD/stall.log"
        SID=$(cat /proc/sys/kernel/random/uuid); rm -f "$A"
      done
      jq -e 'type=="object" and (has("cells") or has("groups"))' "$A" >/dev/null 2>&1 || { [ $rc = 0 ] && rc=5; }
      jq -c --arg sid "$SID" --arg m "${ASKBENCH_AGENT_MODEL:-gpt-6.1-sol}" --argjson w $(( $(date +%s) - t0q )) --argjson rc $rc \
        'select(.type=="session.shutdown")|.data|{arm:"agent",model:$m,session:$sid,rc:$rc,wall_s:$w,
          calls:([.modelMetrics[]?.requests.count]|add // 0),premium:.totalPremiumRequests,nano_aiu:.totalNanoAiu}' \
        "$HOME/.copilot/session-state/$SID/events.jsonl" 2>/dev/null | tail -1 > "$RD/arm.json"
      [ -s "$RD/arm.json" ] || jq -nc --arg sid "$SID" --argjson w $(( $(date +%s) - t0q )) --argjson rc $rc \
        '{arm:"agent",session:$sid,rc:$rc,wall_s:$w,calls:null}' > "$RD/arm.json"
      jq -c --argjson r "$try" --argjson s "$s429" '.stall_retry=$r | .s429=$s' "$RD/arm.json" > "$RD/arm.json.t" && mv "$RD/arm.json.t" "$RD/arm.json"
      # 75 G4: GHE throttle = session.error "429 Too Many Requests" (after 5 retries) -> arm.json e429
      e429=$(grep -c '"type":"session.error".*"errorType":"rate_limit"' "$HOME/.copilot/session-state/$SID/events.jsonl" 2>/dev/null); e429=${e429:-0}
      jq -c --argjson e "$e429" '.e429=$e' "$RD/arm.json" > "$RD/arm.json.t" && mv "$RD/arm.json.t" "$RD/arm.json"
      EVAL_CALLS=$(jq '.calls // 0' "$RD/arm.json")   # 77 event: the agent's measured calls
      # 76 C2: replay reads a durable bundle, never evaluator scratch ($S held gold symlinks
      # + run/ and no answer.json: "replay FAIL" while $S lived, n/a once it was removed).
      # $RD/ask gets the agent's NN.sql files plus THE GRADED answer, so the cells that are graded
      # are the cells that are replayed. A missing or scratch bundle therefore FAILs replay.
    fi
    if [ "${ASKBENCH_ARM:-script}" = agent ] || [ -n "${EVAL_REGRADE:-}" ]; then
      if [ $rc = 0 ]; then
        AD=$(jq -r '.ask_dir // empty' "$A"); ADR=""; [ -n "$AD" ] && ADR=$(readlink -f "$AD" 2>/dev/null); SR=$(readlink -f "$S")
        [ -n "${EVAL_REGRADE:-}" ] && ADR=""   # regrade: the retained ask/ IS the graded bundle; a live ask_dir may have drifted
        # never snapshot a repo: readlink -f "" = cwd = /workspace/cluster put 18 cluster checkouts (11G) in cj01 hc.agent.1.rg194
        case "$ADR" in ""|"$SR"|"$SR"/*|/tmp/eval-run.*) ;; *) [ -d "$ADR" ] && [ ! -e "$ADR/.git" ] && cp -r "$ADR"/. "$RD/ask/";; esac
        jq --arg d "$RD/ask" --arg f "$C/files" '.ask_dir=$d | .artifacts_dir //= $f' "$A" > "$RD/ask/answer.json" &&
          cp "$RD/ask/answer.json" "$A"
      fi
    else
    : > "$RD/llm.calls"   # 76 Z: every HTTP request prg-llm sends (retries + resends included)
    PRG_LLM_CALLS_LOG="$RD/llm.calls" timeout -k 30 "$TO" "$PRG/prg-ask.sh" "$C/files" "$Q" > "$A" 2> "$RD/prg-ask.err" </dev/null; rc=$?
    [ "${ASKBENCH_ARM:-keyword}" = keyword ] || EVAL_CALLS=$(wc -l < "$RD/llm.calls")
    if [ "${ASKBENCH_ARM:-keyword}" != keyword ]; then
      EVAL_BACKENDS=$(awk '{print $5 ? $5 : "substrate"}' "$RD/llm.calls" |
        jq -Rn 'reduce inputs as $b ({}; .[$b] = ((.[$b] // 0) + 1))')
    fi
    fi
    if [ $rc -ne 0 ]; then
      w=${RW:-"prg-ask exit=$rc (prg-ask.err)"}; [ $rc = 124 ] && w="prg-ask timeout ${TO}s"
      case $rc in 124|130|137|143) w="cancelled: $w";; esac   # 76 C3: cancelled != unattempted (no row)
      jq -n --arg id "$ID" --arg q "$QID" --arg w "$w" '{id:$id,qid:$q,verdict:"ERROR",recall:0,why:$w}' > "$RD/grade.l2.json"
    else
      timeout -k 30 "$TO" "$H/grade-l2.sh" "$A" "$ID" "$QID" > /dev/null 2> "$RD/l2.err"; rc=$?
      G="$S/run/$ID.$QID"
      if [ $rc = 124 ]; then
        cp "$A" "$RD/answer.json"
        jq -n --arg id "$ID" --arg q "$QID" --arg w "grade-l2 timeout ${TO}s (answer cells=$(python3 "$PRG/answer-cells.py" "$A" | jq '.cells|length'), $(du -m "$A" | cut -f1)MB)" \
          '{id:$id,qid:$q,verdict:"ERROR",recall:0,why:$w}' > "$RD/grade.l2.json"
      elif jq -e '.verdict' "$G/grade.l2.json" >/dev/null 2>&1; then
        AD=$(jq -r '.ask_dir // empty' "$G/answer.json")
        case "$(readlink -f "$AD" 2>/dev/null)" in "$(readlink -f "$S")"|"$(readlink -f "$S")"/*|"$(readlink -f "$RD/ask")") ;;
          *) [ -n "$AD" ] && [ -d "$AD" ] && [ ! -e "$AD/.git" ] && cp -r "$AD"/. "$RD/ask/";; esac
        cp "$G/grade.l2.json" "$G/answer.json" "$RD/"
      else
        cp "$A" "$RD/answer.json"
        jq -n --arg id "$ID" --arg q "$QID" --arg e "$(tail -n 1 "$RD/l2.err" | cut -c1-160)" '{id:$id,qid:$q,verdict:"ERROR",recall:0,why:("grade-l2 wrote no grade: "+$e)}' > "$RD/grade.l2.json"
      fi
    fi
    "$H/ledger.sh" --iter "$IT" --box "$BOX" "$RD" >> "$CD/ledger.part" &&
      event "$SDIR" question "$ID" "$QID" "$(jq -r '.verdict // "ERROR"' "$RD/grade.l2.json")" $(( (${EPOCHREALTIME/./} - q0) / 1000 ))
    # early stop (EVAL_STOP_MIN graded since the latest start, PASS still 0 -> STOP; 0 = off).
    # 76: an agent arm burned 563 calls on 40 questions at 1 PASS; the first 12 already said so.
    # 75 D.radius: a regrade makes 0 model calls, so there is nothing to save -- never early-stop it.
    # Free runs (keyword arm, EVAL_REGRADE: EVAL_FREE=1) never stop -- cj10 iter1g s6 stopped at 0/12.
    if [ "${EVAL_FREE:-0}" = 0 ] && [ "${EVAL_STOP_MIN:-12}" -gt 0 ] && [ ! -e "$SDIR/STOP" ]; then
      read -r gn gp < <(awk '/"event":"start"/{n=0;p=0} /"event":"question"/{n++} /"event":"question".*"verdict":"PASS"/{p++} END{print n+0, p+0}' "$SDIR/progress.jsonl")
      [ "$gn" -ge "${EVAL_STOP_MIN:-12}" ] && [ "$gp" = 0 ] &&
        { set -o noclobber; echo "0 PASS after $gn graded (EVAL_STOP_MIN=${EVAL_STOP_MIN:-12})" > "$SDIR/STOP"; set +o noclobber; } 2>/dev/null
    fi
    # plan 99 A.3 prefix abort: once this shard graded its share of the EVAL_PREFIX-row prefix
    # (ceil(EVAL_PREFIX/N)), stop when its pass rate < EVAL_PREFIX_MIN (= EVAL_BASE rate - 14/250).
    # plan 100 A.1: never judge below 50 graded (iter7: 21 rows/shard, +-0.10 binomial noise > the margin,
    # all 12 shards STOPped); ERROR rows excluded like the base rate.  EVAL_POOL=1: the fleet pool decides.
    if [ "${EVAL_FREE:-0}" = 0 ] && [ -n "${EVAL_PREFIX_MIN:-}" ] && [ "${EVAL_POOL:-0}" = 0 ] && [ ! -e "$SDIR/STOP" ] && [ ! -e "$SDIR/PREFIX.ok" ]; then
      read -r gn gp < <(awk '/"event":"start"/{n=0;p=0} /"event":"question"/ && !/"verdict":"ERROR"/{n++} /"event":"question".*"verdict":"PASS"/{p++} END{print n+0, p+0}' "$SDIR/progress.jsonl")
      if [ "$gn" -ge "${EVAL_PREFIX_N:-250}" ] && [ "$gn" -ge "${EVAL_PREFIX_FLOOR:-50}" ]; then
        if awk -v p="$gp" -v n="$gn" -v m="$EVAL_PREFIX_MIN" 'BEGIN{exit !(p/n < m)}'; then
          { set -o noclobber; echo "prefix $gp/$gn PASS < base-noise $EVAL_PREFIX_MIN (plan 99 A.3)" > "$SDIR/STOP"; set +o noclobber; } 2>/dev/null
        else echo "$gp/$gn" > "$SDIR/PREFIX.ok"; fi
      fi
    fi
  done < <(jq -c . "$CD/questions.jsonl")
  exit 0
fi
# ---- args --------------------------------------------------------------------
[ $# -ge 2 ] || usage
IT=$1; shift; case $IT in /*) D=$IT; IT=$(basename "$IT");; *) D="$EV/$IT";; esac
SH=""; J=$(nproc); POST=${EVAL_NO_POST:+0}; POST=${POST:-1}; MERGE=0
while [ $# -gt 0 ]; do case $1 in
  --shard) SH=$2; shift 2;; -P) J=$2; shift 2;; --no-post) POST=0; shift;; --merge) MERGE=1; shift;; *) usage;; esac; done
if [ $MERGE = 1 ]; then
  # C2: pull each shard ledger from the box its RUN finding names (latest per shard wins)
  IT=$(basename "$D"); me=$(hostname | tr A-Z a-z)
  # plan 75 D2: git first -- every shard run pushed its ledger; rsync below only fills the gaps
  "$H/ae-sync.sh" pull >&2 || echo "eval-run: merge: git pull failed, rsync only" >&2
  room -c core read --peek --all 2>/dev/null | jq -r --arg it "$IT" 'select(.kind=="finding")|.body
    | select(startswith("run iter=\($it) shard="))' | while read -r ln; do
    s=$(sed -n 's/.* shard=\([0-9]*\)\/.*/\1/p' <<<"$ln"); lb=$(sed -n 's/.* ledger=\([^ ]*\).*/\1/p' <<<"$ln")
    echo "$s ${lb%@*} ${lb##*@}"; done | awk '{l[$1]=$0} END{for(k in l) print l[k]}' |
  while read -r s p b; do
    [ "$b" = "${FLEET_BOX:-}" ] || [[ "$me" == "$b"* ]] && continue
    [ -s "$D/shard.$s/ledger.jsonl" ] && git -C "$EV" ls-files --error-unmatch "$D/shard.$s/ledger.jsonl" >/dev/null 2>&1 && continue
    mkdir -p "$D/shard.$s"
    rsync -a -e "ssh -o BatchMode=yes -o ConnectTimeout=20" "$b:$p" "$D/shard.$s/ledger.jsonl" 2>/dev/null \
      || rsync -a -e "ssh -o BatchMode=yes -o ConnectTimeout=20" "${b}wsl:$p" "$D/shard.$s/ledger.jsonl" 2>/dev/null \
      || echo "eval-run: merge: shard $s ledger unreachable on $b" >&2
    for h in "$b" "${b}wsl"; do rsync -a -e "ssh -o BatchMode=yes -o ConnectTimeout=20" "$h:$(dirname "$p")/meta.json" "$D/shard.$s/meta.json" 2>/dev/null && break; done
  done
  ls "$D"/shard.*/ledger.jsonl >/dev/null 2>&1 || { echo "eval-run: no shard ledgers in $D" >&2; exit 2; }
  # 77 A3: every shard meta must match the iter meta (adopt the first shard's when absent here)
  ms=$(ls "$D"/shard.*/meta.json 2>/dev/null)
  if [ -n "$ms" ] || [ -s "$D/meta.json" ]; then
    [ -s "$D/meta.json" ] || cp "$(head -1 <<<"$ms")" "$D/meta.json"
    ref=$(meta_id "$D/meta.json")
    for x in "$D"/shard.*/; do [ "$(meta_id "$x/meta.json")" = "$ref" ] ||
      { echo "eval-run: merge: ${x%/} meta mismatch/absent vs $D/meta.json ($ref)" >&2; exit 3; }; done
  fi
  # plan 100 B.2: an e1224 iter must cover every e1224 question -- a shard never run/pulled (iter8 at
  # 10 shards left e1224/shard.11+12 out) is MISSING k, never a silently short report.  EVAL_MERGE_PARTIAL=1
  # (or a pooled <ITER>/STOP) reports the gap but goes on.
  srcm=$(jq -r '.source // ""' "$D/meta.json" 2>/dev/null)
  if [[ "$srcm" == e1224 || "$srcm" == */e1224/* ]] && [ -s "$EV/e1224/questions.jsonl" ]; then
    gap=$(comm -3 <(jq -r '[.id,.qid]|@tsv' "$EV/e1224/questions.jsonl" | sort -u) \
                  <(cat "$D"/shard.*/ledger.jsonl | jq -r '[.case,.q]|@tsv' | sort -u))
    miss=$(grep -c $'^[^\t]' <<<"$gap"); extra=$(grep -c $'^\t' <<<"$gap")
    if [ "$miss" -gt 0 ] || [ "$extra" -gt 0 ]; then
      echo "eval-run: merge: MISSING $miss EXTRA $extra vs $EV/e1224/questions.jsonl ($(ls -d "$D"/shard.*/ | wc -l) shard dirs)" >&2
      grep $'^[^\t]' <<<"$gap" | head -5 | sed 's/^/  missing /' >&2
      [ "${EVAL_MERGE_PARTIAL:-0}" = 1 ] || [ -e "$D/STOP" ] || exit 3
    fi
  fi
  cat "$D"/shard.*/ledger.jsonl > "$D/ledger.jsonl"; exec "$H/loop-report.sh" "$D"
fi
[[ $SH =~ ^([0-9]+)/([0-9]+)$ ]] && [ "${BASH_REMATCH[1]}" -ge 1 ] && [ "${BASH_REMATCH[1]}" -le "${BASH_REMATCH[2]}" ] || usage
I=${BASH_REMATCH[1]}; N=${BASH_REMATCH[2]}
# ---- questions for this shard --------------------------------------------------
SRC=${EVAL_SRC:-}; WHOLE=0
# bencher box without the B output: pull e1224/shard.<i>/ from the hub (EVAL_HUB, default c13)
if [ -z "$SRC" ] && ! [ -s "$EV/e1224/shard.$I/questions.jsonl" ] && ! [ -s "$EV/e1224/questions.jsonl" ]; then
  mkdir -p "$EV/e1224/shard.$I"
  rsync -a -e "ssh -o BatchMode=yes -o ConnectTimeout=20" "${EVAL_HUB:-c13}:$EV/e1224/shard.$I/" "$EV/e1224/shard.$I/" 2>/dev/null \
    || echo "eval-run: hub pull ${EVAL_HUB:-c13}:$EV/e1224/shard.$I failed" >&2
fi
if [ -z "$SRC" ]; then
  if [ -s "$EV/e1224/shard.$I/questions.jsonl" ]; then SRC="$EV/e1224/shard.$I/questions.jsonl"; WHOLE=1
  else SRC="$EV/e1224/questions.jsonl"; fi
fi
# plan 100 B.1: an e1224/shard.<i> source is a fixed B1 split -- N must equal its shard count, else
# shards past N are never run (iter8 ran --shard i/10 on 12 source shards: 2 shards, ~525 qs, lost).
if [[ "$SRC" =~ ^(.*/e1224)/shard\.[0-9]+(/questions\.jsonl)?/?$ ]]; then
  ED=${BASH_REMATCH[1]}; K=$(ls -d "$ED"/shard.[0-9]*/ 2>/dev/null | wc -l)
  # a hub-pulled box may hold only its own shard: ask the hub for the count
  if [ "$K" -le 1 ] && [ "$N" -gt 1 ]; then
    K=$(timeout 30 ssh -o BatchMode=yes -o ConnectTimeout=20 "${EVAL_HUB:-c13}" "ls -d $ED/shard.[0-9]*/ | wc -l" 2>/dev/null)
    [[ "$K" =~ ^[1-9][0-9]*$ ]] || { echo "eval-run: e1224 shard count unknown (hub ${EVAL_HUB:-c13} unreachable), not checked" >&2; K=$N; }
  fi
  [ "$K" = "$N" ] || { echo "eval-run: e1224 has $K source shards; run --shard $I/$K (got --shard $I/$N)" >&2; exit 3; }
fi
if [ -d "$SRC" ]; then QS=$(cat "$SRC"/*/questions.jsonl 2>/dev/null); else QS=$(cat "$SRC" 2>/dev/null); fi
[ -n "$QS" ] || { echo "eval-run: no questions at $SRC" >&2; exit 2; }
SD="$D/shard.$I"; mkdir -p "$SD"; rm -f "$SD"/*/ledger.part "$SD/STOP" "$SD/PREFIX.ok"
mapfile -t IDS < <(jq -r .id <<<"$QS" | sort -u | awk -v i="$I" -v n="$N" -v w="$WHOLE" 'w==1 || (NR-1)%n==i-1')
[ ${#IDS[@]} -gt 0 ] || { echo "eval-run: shard $I/$N has no cases" >&2; exit 2; }
# 75 G4: EVAL_ORDER=LEDGER[,LEDGER..] -> dispatch slowest case first (LPT: sum wall_s per case, last row wins per q;
# unknown cases first) so the 125s tail case does not start last; default order is sorted id
if [ -n "${EVAL_ORDER:-}" ]; then
  mapfile -t IDS < <(printf '%s\n' "${IDS[@]}" | awk -v L="$(tr ',' ' ' <<<"$EVAL_ORDER")" '
    BEGIN{ n=split(L,f," "); for(k=1;k<=n;k++){ cmd="jq -r \"[.case,.q,(.wall_s//0)]|@tsv\" " f[k]; while((cmd|getline r)>0){ split(r,a,"\t"); w[a[1]"\t"a[2]]=a[3] } close(cmd) }
           for(x in w){ split(x,b,"\t"); c[b[1]]+=w[x] } }
    { print ($1 in c ? c[$1] : 1e9) "\t" $1 }' | sort -t$'\t' -k1,1gr -k2,2 | cut -f2)
fi
# stage each case: questions (jgold path rewritten to the staged copy) + jgold.json
for id in "${IDS[@]}"; do
  cd_="$SD/$id"; mkdir -p "$cd_"
  # id -> case dir: ab_case, else the unique task-<n> dir whose ab_id starts with id
  cdir=$(ab_case "$id" 2>/dev/null) || cdir=""
  if [ -z "$cdir" ]; then t=$(sed -E 's/^t([0-9]+).*/\1/' <<<"$id")
    for d in "$AB_CASES"/*_task-"$t"_*; do [[ "$(ab_id "$(basename "$d")")" == "$id"* ]] && cdir=$d; done; fi
  [ -n "$cdir" ] && echo "$cdir" > "$cd_/case.dir" || echo "eval-run: no case dir for $id" >&2
  jq -c --arg i "$id" 'select(.id==$i)' <<<"$QS" > "$cd_/questions.jsonl.src"
  g=$(jq -r '.join.jgold // empty' "$cd_/questions.jsonl.src" | head -1)
  case "$g" in /*|"") ;; *) g="$H/$g";; esac
  [ -s "$g" ] || { [ -d "$SRC" ] && g="$SRC/$id/jgold.json"; }
  [ -s "$g" ] || g="$(dirname "$SRC")/jgold/$id.json"
  [ -s "$g" ] || g=$(ls "$EV"/e1224/shard.*/jgold/"$id".json 2>/dev/null | head -1)
  [ -s "$g" ] && cp "$g" "$cd_/jgold.json"
  if [ -s "$cd_/jgold.json" ]; then
    jq -c --arg g "$cd_/jgold.json" 'if .join then .join.jgold=$g else . end' "$cd_/questions.jsonl.src" > "$cd_/questions.jsonl"
  else mv "$cd_/questions.jsonl.src" "$cd_/questions.jsonl"; fi
  rm -f "$cd_/questions.jsonl.src"
done
# ---- run -----------------------------------------------------------------------
GIT="$H/../../.."
export IT BOX PRG_SHA=${PRG_SHA:-$(git -C "$GIT" log -1 --abbrev=7 --format=%h -- .github/skills/prg)} \
       GRADE_SHA=${GRADE_SHA:-$(git -C "$GIT" log -1 --abbrev=7 --format=%h -- .github/skills/askbench)}
nq=$(jq -s length <<<"$(cat "$SD"/*/questions.jsonl)")
# 77 A1/A2: iteration metadata, checked before any question (= any model call) runs
ARM=${ASKBENCH_ARM:-keyword}; RG='{}'
if [ -n "${EVAL_REGRADE:-}" ]; then   # 76 Z1: identity (arm/provider/model/prg) = the source iter's; grade = HEAD
  case $EVAL_REGRADE in /*) ;; *) EVAL_REGRADE="$EV/$EVAL_REGRADE";; esac; export EVAL_REGRADE
  [ -s "$EVAL_REGRADE/meta.json" ] || { echo "eval-run: EVAL_REGRADE $EVAL_REGRADE has no meta.json" >&2; exit 2; }
  [ "$(readlink -f "$EVAL_REGRADE")" != "$(readlink -f "$D")" ] || { echo "eval-run: regrade into a NEW iter" >&2; exit 2; }
  ARM=$(jq -r .arm "$EVAL_REGRADE/meta.json"); ASKBENCH_MODEL=$(jq -r .model "$EVAL_REGRADE/meta.json")
  PRG_SHA=$(jq -r .prg_sha "$EVAL_REGRADE/meta.json"); export ASKBENCH_AGENT_MODE=$(jq -r '.agent_mode // "prompt"' "$EVAL_REGRADE/meta.json")
  RG=$(jq -c '{regraded_from:{iter, grade_sha, source, started_utc}}' "$EVAL_REGRADE/meta.json")
  ASKBENCH_AGENT_PROVIDER=$(jq -r .provider "$EVAL_REGRADE/meta.json"); export COPILOT_PROVIDER_TYPE=${COPILOT_PROVIDER_TYPE:-regrade} COPILOT_PROVIDER_BASE_URL=${COPILOT_PROVIDER_BASE_URL:-regrade}
fi
case $ARM in keyword) PV=none;;
  lserver) PV=custom   # 75 L7 (D8): lserver rounds spread over every live L-server (owner sessions set their own)
    ASKBENCH_MODEL=${ASKBENCH_MODEL:-${PRG_ASK_MODEL:-${PRG_LLM_MODEL:-gpt-6.1-sol}}}   # 2026-10-20: gpt-6.1-sol default (was dev-gpt56-sol)
    # 11 E.2: the producer calls the model meta.json records (was: meta said gpt-5.6-luna, prg-llm
    # used its dev-gpt56-sol default -- every call went to sol).  Not on regrade (no model calls).
    [ -n "${EVAL_REGRADE:-}" ] || export PRG_ASK_MODEL=$ASKBENCH_MODEL PRG_LLM_MODEL=$ASKBENCH_MODEL
    [ -n "${PRG_LLM_URLS:-}" ] || [ -n "${EVAL_REGRADE:-}" ] ||
      export PRG_LLM_URLS="$("$(dirname "$0")/../../../bin/lserver-urls.sh" 2>/dev/null | tr '\n' ' ')";;
  ghe) PV=github;;
  agent)
    PV=${ASKBENCH_AGENT_PROVIDER:-github}
    case $PV in
      github) ;;
      custom)
        [ -n "${COPILOT_PROVIDER_TYPE:-}" ] && [ -n "${COPILOT_PROVIDER_BASE_URL:-}" ] ||
          { echo "eval-run: custom agent requires configured provider type and base URL" >&2; exit 2; };;
      *) echo "eval-run: ASKBENCH_AGENT_PROVIDER must be github|custom" >&2; exit 2;;
    esac
    case ${ASKBENCH_AGENT_MODE:-prompt} in prompt|interactive) ;;
      *) echo "eval-run: ASKBENCH_AGENT_MODE must be prompt|interactive" >&2; exit 2;; esac
    ASKBENCH_MODEL=${ASKBENCH_MODEL:-${ASKBENCH_AGENT_MODEL:-gpt-6.1-sol}};;
  *) echo "eval-run: ASKBENCH_ARM=$ARM not keyword|lserver|ghe|agent" >&2; exit 2;; esac
export EVAL_CALLS=$([ "$ARM" = keyword ] || [ -n "${EVAL_REGRADE:-}" ] && echo 0 || echo 1)
export EVAL_FREE=${EVAL_FREE:-$((1 - EVAL_CALLS))}   # no model call: the early stop (a cost guard) is off
# plan 99 A.2: the spend gate, before any model call (0-call runs -- keyword, regrade -- skip it).
# gold-bench.sh gates once for all its shards (BENCH_GATE_DONE=<iter>); EVAL_RELEASE=1 = --release.
if [ "$EVAL_FREE" = 0 ] && [ "${BENCH_GATE_DONE:-}" != "$IT" ]; then
  BENCH_GATE_MODEL=$ASKBENCH_MODEL bash "$H/../../../bin/bench-gate.sh" auto "$IT" ${EVAL_RELEASE:+--release} || exit 3
fi
# plan 99 A.3: EVAL_BASE=<iter> -> prefix abort at EVAL_PREFIX rows (default 250, this shard's
# share ceil(EVAL_PREFIX/N), plan 100 A.1: never below EVAL_PREFIX_FLOOR=50) when pass rate < base rate -
# EVAL_NOISE (default 14/250 rows).  plan 100 A.2: EVAL_POOL=1 -> no per-shard decision; the pooled fleet
# prefix (bin/bench-gate.sh pool, run by gold-bench.sh) writes <ITER>/STOP, which every shard honors.
if [ "$EVAL_FREE" = 0 ] && [ -n "${EVAL_BASE:-}" ] && [ -s "$EV/$EVAL_BASE/ledger.jsonl" ]; then
  export EVAL_PREFIX_N=$(( (${EVAL_PREFIX:-250} + N - 1) / N ))
  export EVAL_PREFIX_MIN=$(jq -s --argjson z "${EVAL_NOISE:-0.056}" 'map(select(.verdict!="ERROR"))
    | (map(select(.verdict=="PASS"))|length) / ([length,1]|max) - $z' "$EV/$EVAL_BASE/ledger.jsonl")
  [ "$EVAL_PREFIX_N" -ge "${EVAL_PREFIX_FLOOR:-50}" ] || EVAL_PREFIX_N=${EVAL_PREFIX_FLOOR:-50}
  [ "${EVAL_POOL:-0}" = 0 ] || echo "eval-run: EVAL_POOL=1: the pooled prefix ($D/STOP) decides, not this shard" >&2
  echo "eval-run: prefix abort at $EVAL_PREFIX_N graded if pass rate < $EVAL_PREFIX_MIN (base $EVAL_BASE)" >&2
fi
# 75 L5 (D10): who runs this iter -- EVAL_OWNER (default: this tmux session's name) and
# EVAL_TOPIC (null when unset); recorded in meta.json + the start event, not identity.
EVAL_OWNER=${EVAL_OWNER:-$( [ -n "${TMUX:-}" ] && tmux display-message -p '#S' 2>/dev/null)}
export EVAL_OWNER=${EVAL_OWNER:-${USER:-unknown}@$BOX}
# 75 D10: every bench run is a topic -- EVAL_TOPIC, else <topic> of hc.<topic>.r<n>[.guard], else
# the iter name (iter1g).  The tmux session running it joins room `topic` (once, best effort) so
# `cli topic` shows every bench owner -- spawned/sentinel sessions never did (cj07 iter1g 2026-10-04).
case $IT in hc.*.r[0-9]*) EVAL_TOPIC=${EVAL_TOPIC:-$(echo "$IT" | sed -E 's/^hc\.(.*)\.r[0-9]+.*$/\1/')};; esac
EVAL_TOPIC=${EVAL_TOPIC:-$IT}
export EVAL_TOPIC
if [ -n "${EVAL_TOPIC:-}" ] && [ -n "${TMUX:-}" ] && [ "$POST" = 1 ] && command -v room >/dev/null; then
  timeout 20 room in -n 2>/dev/null | grep -qx topic ||
    timeout 20 room -c topic post join "$EVAL_TOPIC bench owner ($IT)" --repos cluster >/dev/null 2>&1 || true
fi
jq -n --arg it "$IT" --arg a "$ARM" --arg p "$PV" --arg m "${ASKBENCH_MODEL:-none}" --arg ps "$PRG_SHA" \
  --arg gs "$GRADE_SHA" --arg s "$SRC" --arg t "$(date -u +%Y-%m-%dT%H:%M:%SZ)" --arg mode "${ASKBENCH_AGENT_MODE:-prompt}" \
  '{schema:1,iter:$it,arm:$a,provider:$p,model:$m,prg_sha:$ps,grade_sha:$gs,source:$s,started_utc:$t,
    owner:$ENV.EVAL_OWNER,topic:($ENV.EVAL_TOPIC // "" | if .=="" then null else . end)}
    + (if $a=="agent" then {agent_mode:$mode} else {} end) + '"$RG" > "$SD/meta.json.new"
( flock 9; [ -s "$D/meta.json" ] || cp "$SD/meta.json.new" "$D/meta.json"
  [ "$(meta_id "$D/meta.json")" = "$(meta_id "$SD/meta.json.new")" ] ) 9>> "$D/meta.lock" ||
  { echo "eval-run: meta mismatch: shard $(meta_id "$SD/meta.json.new") vs iter $(meta_id "$D/meta.json")" >&2; rm -f "$SD/meta.json.new"; exit 3; }
mv "$SD/meta.json.new" "$SD/meta.json"
EVENT_TOTAL=$nq EVENT_PID=$$ event "$SD" start   # append-only: a re-run continues seq; readers count from the latest start
t0=$(date +%s)
echo "== eval-run iter=$IT shard=$I/$N cases=${#IDS[@]} qs=$nq -P $J src=$SRC prg=$PRG_SHA grade=$GRADE_SHA" >&2
printf '%s\n' "${IDS[@]}" | sed "s:^:$SD/:" | xargs -P "$J" -I{} bash "$H/eval-run.sh" --case {}
cat "$SD"/*/ledger.part > "$SD/ledger.jsonl" 2>/dev/null; rm -f "$SD"/*/ledger.part
k=$(wc -l < "$SD/ledger.jsonl"); p=$(jq -s 'map(select(.verdict=="PASS"))|length' "$SD/ledger.jsonl")
c=$(jq -s 'map(select((.why_grade // .why // "")|tostring|startswith("cancelled")))|length' "$SD/ledger.jsonl")
LINE="run iter=$IT shard=$I/$N qs=$k pass=$p cancelled=$c unattempted=$((nq - k)) ledger=$SD/ledger.jsonl@$BOX"
[ -s "$SD/STOP" ] && LINE="$LINE stopped=\"$(cat "$SD/STOP")\""
echo "$LINE wall=$(( $(date +%s) - t0 ))s"
# plan 75 D2: the shard ledger rides git (askbench-eval), so --merge on any box is a pull.
case "$SD" in "$EV"/*) [ "${EVAL_NO_GIT:-0}" = 1 ] || { r=${SD#"$EV"/}; set -- "$r/ledger.jsonl"; for m in "$r/meta.json" "${r%/*}/meta.json"; do [ -s "$EV/$m" ] && set -- "$@" "$m"; done
    "$H/ae-sync.sh" push "eval $IT shard $I/$N qs=$k pass=$p" "$@" >&2; };; esac
[ "$POST" = 1 ] && command -v room >/dev/null && room -c core post finding "$LINE" --wi 74/C >/dev/null
if [ -s "$SD/STOP" ]; then EVENT_WHY=$(cat "$SD/STOP") event "$SD" stop
  echo "eval-run: STOPPED early: $(cat "$SD/STOP")" >&2; exit 4; fi
[ "$k" -eq "$nq" ] || { echo "eval-run: $k ledger rows for $nq questions" >&2; exit 1; }
event "$SD" done

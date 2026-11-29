#!/usr/bin/env bash
# eval-telemetry-test.sh -- plan 77 A/B fixtures for eval-run.sh telemetry, offline + model-free.
#   bash eval-telemetry-test.sh metadata   # A: iter/shard meta.json, mismatch refusal, merge check, loop-report line
#   bash eval-telemetry-test.sh events     # B: start/question/done events, flock seq, calls, interruption
#   bash eval-telemetry-test.sh            # both
# The real eval-run.sh + loop-report.sh run in a private tree whose prg-ask.sh / grade-l2.sh /
# ledger.sh / lib.sh are stubs (PASS on odd qid), so no model, no room post, no network.
set -u
HERE=$(cd "$(dirname "$0")/.." && pwd)
T=$(mktemp -d /tmp/evtel.XXXXXX); trap 'rm -rf "$T"' EXIT
PASS=0 FAIL=0
ok()  { PASS=$((PASS + 1)); echo "PASS $*"; }
bad() { FAIL=$((FAIL + 1)); echo "FAIL $*"; }
check() { local n=$1; shift; if "$@" >/dev/null; then ok "$n"; else bad "$n"; fi; }
none() { ! grep -rq "$@"; }

A=$T/.github/skills/askbench; mkdir -p "$A" "$T/.github/skills/prg" "$T/bin" "$T/cases"
cp "$HERE/eval-run.sh" "$HERE/loop-report.sh" "$A/"
cat > "$A/lib.sh" <<EOF
AB_CASES=$T/cases
ab_case() { [ -d "\$AB_CASES/\$1" ] && echo "\$AB_CASES/\$1"; }
ab_id() { echo "\$1"; }
EOF
cat > "$T/.github/skills/prg/prg-ask.sh" <<'EOF'
#!/usr/bin/env bash
echo x >> "$FAKE_LOG"; n=$(wc -l < "$FAKE_LOG")
[ -n "${PRG_LLM_CALLS_LOG:-}" ] && [ "${ASKBENCH_ARM:-keyword}" != keyword ] && printf '1 m ok local ghe\n1 m tool_choice400 local ghe\n1 m ok local substrate\n' >> "$PRG_LLM_CALLS_LOG"   # 3 HTTP requests
if [ -n "${FAKE_BLOCK_AT:-}" ] && [ "$n" -ge "$FAKE_BLOCK_AT" ]; then echo > "$FAKE_FIFO"; exec sleep 300; fi
echo '{"cells":[]}'
EOF
cat > "$A/grade-l2.sh" <<'EOF'
#!/usr/bin/env bash
G=$ASKBENCH_RUN/$2.$3; mkdir -p "$G"; v=FAIL; [ $(( ${3#c} % 2 )) = 1 ] && [ -z "${FAKE_ALLFAIL:-}" ] && v=PASS
jq -n --arg i "$2" --arg q "$3" --arg v "$v" '{id:$i,qid:$q,verdict:$v,recall:1}' > "$G/grade.l2.json"; cp "$1" "$G/answer.json"
EOF
cat > "$A/ledger.sh" <<'EOF'
#!/usr/bin/env bash
while [ "${1#--}" != "$1" ]; do case $1 in --iter) it=$2;; --box) b=$2;; esac; shift 2; done
jq -c --arg it "$it" --arg b "$b" --arg r "$1" '{iter:$it,case:.id,q:.qid,class:"x",verdict,why:"w",prg_sha:"p",grade_sha:"g",box:$b,run:$r}' "$1/grade.l2.json"
EOF
printf '#!/bin/sh\nexit 0\n' > "$T/bin/room"
printf '#!/bin/sh\nexit 0\n' > "$T/bin/bench-gate.sh"
cat > "$T/bin/copilot" <<'EOF'
#!/usr/bin/env python3
import json, os, pathlib, re, sys
args=sys.argv[1:]; prompt=args[args.index("-p")+1]; sid=args[args.index("--session-id")+1]
path=pathlib.Path(os.environ["PRG_ASK_OUT"])
path.write_text('{"cells":[]}')
env={k:os.environ.get(k) for k in ("COPILOT_PROVIDER_TYPE","COPILOT_PROVIDER_BASE_URL","COPILOT_MODEL","COPILOT_PROVIDER_MODEL_ID","COPILOT_PROVIDER_WIRE_MODEL")}
pathlib.Path(os.environ["FAKE_AGENT"]).write_text(json.dumps(env))
log=pathlib.Path.home()/".copilot/session-state"/sid/"events.jsonl"
log.parent.mkdir(parents=True); log.write_text(json.dumps({"type":"session.shutdown","data":{}})+"\n")
EOF
chmod +x "$A"/*.sh "$T/.github/skills/prg/prg-ask.sh" "$T/bin/room"
chmod +x "$T/bin/copilot"
# 3 cases x 2 questions; the query text is a canary that must never reach an event/meta file
for id in ca cb cc; do mkdir -p "$T/cases/$id/files"
  for q in c1 c2; do jq -nc --arg i "$id" --arg q "$q" '{id:$i,qid:$q,query:"SECRET-QUERY-TEXT"}'; done; done > "$T/qs.jsonl"
export PATH="$T/bin:$PATH" ASKBENCH_EVAL=$T/ev EVAL_SRC=$T/qs.jsonl EVAL_NO_POST=1 PRG_SHA=p1 GRADE_SHA=g1 \
       FLEET_BOX=tbox FAKE_LOG=$T/calls
unset ASKBENCH_ARM ASKBENCH_MODEL
R() { bash "$A/eval-run.sh" "$@" >"$T/out" 2>"$T/err"; }
idf() { jq -cS 'del(.started_utc)' "$1"; }

metadata() {
  echo "== metadata"
  R it1 --shard 1/2 -P 2; check "A1 shard 1 runs (rc=$?)" [ $? = 0 ]
  check "A1 iter meta created, schema 1 keys" jq -e 'keys==["arm","grade_sha","iter","model","owner","prg_sha","provider","schema","source","started_utc","topic"] and .schema==1' "$T/ev/it1/meta.json"
  check "A2 keyword -> provider none, model \"none\"" jq -e '.arm=="keyword" and .provider=="none" and .model=="none" and .source!=""' "$T/ev/it1/meta.json"
  check "A2 shard meta written and matches iter" [ "$(idf "$T/ev/it1/shard.1/meta.json")" = "$(idf "$T/ev/it1/meta.json")" ]
  : > "$FAKE_LOG"
  ASKBENCH_ARM=ghe ASKBENCH_MODEL=gpt-5.6-luna R it1 --shard 2/2; rc=$?
  check "A1 mismatched shard 2 refused rc=3 (got $rc)" [ $rc = 3 ]
  check "A1 refusal before any model call ($(wc -l < "$FAKE_LOG") calls)" [ ! -s "$FAKE_LOG" ]
  check "A1 refusal names the mismatch" grep -q 'meta mismatch' "$T/err"
  check "A1 iter meta untouched by the refused shard" jq -e '.arm=="keyword"' "$T/ev/it1/meta.json"
  EVAL_OWNER=cj08_neg_owner EVAL_TOPIC=negative R it5 --shard 1/1
  check "L5 meta.owner/topic from EVAL_OWNER/EVAL_TOPIC" jq -e '.owner=="cj08_neg_owner" and .topic=="negative"' "$T/ev/it5/meta.json"
  check "L5 start event carries owner" jq -se 'map(select(.event=="start"))|.[0].owner=="cj08_neg_owner"' "$T/ev/it5/shard.1/progress.jsonl"
  check "L5 default owner non-empty, topic = iter name" jq -e '(.owner|length)>0 and .topic=="it1"' "$T/ev/it1/meta.json"
  ASKBENCH_ARM=bogus R it2 --shard 1/1; check "A2 unknown arm refused rc=2" [ $? = 2 ]
  ASKBENCH_ARM=ghe ASKBENCH_MODEL=gpt-5.6-luna R it3 --shard 1/1
  check "A2 ghe -> github + exact model" jq -e '.arm=="ghe" and .provider=="github" and .model=="gpt-5.6-luna"' "$T/ev/it3/meta.json"
  ASKBENCH_ARM=lserver R it4 --shard 1/1
  check "E1 lserver -> custom + effective default model" jq -e '.provider=="custom" and .model=="gpt-6.1-sol"' "$T/ev/it4/meta.json"
  ASKBENCH_ARM=lserver PRG_ASK_MODEL=gpt-6-luna R it4ask --shard 1/1
  check "E1 lserver -> PRG_ASK_MODEL" jq -e '.provider=="custom" and .model=="gpt-6-luna"' "$T/ev/it4ask/meta.json"
  ASKBENCH_ARM=lserver PRG_LLM_MODEL=llm-fixture R it4llm --shard 1/1
  check "E1 lserver -> PRG_LLM_MODEL fallback" jq -e '.model=="llm-fixture"' "$T/ev/it4llm/meta.json"
  EVAL_OWNER=other_owner R it1 --shard 2/2; check "A1 matching shard 2 runs (other owner: not identity)" [ $? = 0 ]
  R it1 --merge; rc=$?
  check "A3 merge of matching shards ok (rc=$rc)" [ $rc = 0 ]
  check "A4 loop-report meta line" grep -qx 'meta arm=keyword provider=none model=none source=.*' "$T/out"
  jq -c '.model="other"' "$T/ev/it1/shard.2/meta.json" > "$T/m" && mv "$T/m" "$T/ev/it1/shard.2/meta.json"
  rm -f "$T/ev/it1/ledger.jsonl"; R it1 --merge; rc=$?
  check "A3 merge refuses mixed shard meta rc=3 (got $rc)" [ $rc = 3 ]
  check "A3 nothing concatenated on refusal" [ ! -e "$T/ev/it1/ledger.jsonl" ]
  mkdir -p "$T/ev/old"; cp "$T/ev/it3/shard.1/ledger.jsonl" "$T/ev/old/ledger.jsonl"
  bash "$A/loop-report.sh" "$T/ev/old" > "$T/out"
  check "A4 old iter prints meta=absent" grep -qx 'meta=absent' "$T/out"
  check "A4 meta line is line 3" [ "$(sed -n 3p "$T/out")" = meta=absent ]
  check "no query text in any meta" none SECRET-QUERY-TEXT --include=meta.json "$T/ev"
  HOME="$T/home" FAKE_AGENT="$T/agent-env" COPILOT_PROVIDER_TYPE=openai COPILOT_PROVIDER_BASE_URL=http://local/v1 \
    COPILOT_MODEL=stale COPILOT_PROVIDER_MODEL_ID=stale COPILOT_PROVIDER_WIRE_MODEL=stale \
    ASKBENCH_ARM=agent ASKBENCH_AGENT_MODEL=fixture R ag1 --shard 1/1 -P 1
  check "agent defaults to github, clearing provider and model overrides" jq -e 'all(.[]; .==null)' "$T/agent-env"
  HOME="$T/home" FAKE_AGENT="$T/agent-env" COPILOT_PROVIDER_TYPE=openai COPILOT_PROVIDER_BASE_URL=http://local/v1 \
    COPILOT_MODEL=stale COPILOT_PROVIDER_MODEL_ID=stale COPILOT_PROVIDER_WIRE_MODEL=stale \
    ASKBENCH_ARM=agent ASKBENCH_AGENT_PROVIDER=custom ASKBENCH_AGENT_MODEL=fixture R ag2 --shard 1/1 -P 1
  check "custom agent retains route, clears model overrides" jq -e '.COPILOT_PROVIDER_TYPE=="openai" and .COPILOT_PROVIDER_BASE_URL=="http://local/v1" and .COPILOT_MODEL==null and .COPILOT_PROVIDER_MODEL_ID==null and .COPILOT_PROVIDER_WIRE_MODEL==null' "$T/agent-env"
  check "agent metadata records provider and mode" jq -e '.provider=="custom" and .agent_mode=="prompt" and .model=="fixture"' "$T/ev/ag2/meta.json"
  ASKBENCH_ARM=agent ASKBENCH_AGENT_PROVIDER=custom COPILOT_PROVIDER_TYPE= COPILOT_PROVIDER_BASE_URL= R ag3 --shard 1/1
  check "custom agent refuses missing configuration" [ $? = 2 ]
  ASKBENCH_ARM=agent ASKBENCH_AGENT_MODE=invalid R ag4 --shard 1/1
  check "agent refuses unknown mode" [ $? = 2 ]
}

events() {
  echo "== events"
  ASKBENCH_ARM=ghe ASKBENCH_MODEL=m R ev1 --shard 1/1 -P 3; check "B run ok" [ $? = 0 ]
  P=$T/ev/ev1/shard.1/progress.jsonl
  check "B valid JSONL" jq -e . "$P" >/dev/null
  check "B schema-1 keys on every event" jq -se 'all((keys-["total","pid","owner","backends"])==["box","calls","case","event","iter","qid","schema","seq","shard","ts","verdict","wall_ms"] and .schema==1) and .[0].total==6 and (map(select(.event!="start" and (has("total") or has("owner"))))|length)==0 and (.[0].owner|length)>0' "$P"
  check "B1 first start, last done" jq -se '.[0].event=="start" and .[-1].event=="done" and (map(select(.event=="done"))|length)==1' "$P"
  check "B2 seq 1..N unique+contiguous under -P 3" jq -se '[.[].seq]==[range(1;length+1)]' "$P"
  check "B2 question events = ledger rows = 6" [ "$(jq -s 'map(select(.event=="question"))|length' "$P")/$(wc -l < "$T/ev/ev1/shard.1/ledger.jsonl")" = 6/6 ]
  check "B2 verdicts carried (3 PASS)" [ "$(jq -s 'map(select(.verdict=="PASS"))|length' "$P")" = 3 ]
  check "B3 ghe calls = measured HTTP requests (3) per question, wall_ms in [0,600s)" jq -se 'map(select(.event=="question"))|all(.calls==3 and .wall_ms>=0 and .wall_ms<600000)' "$P"
  check "E2 question backend counts = 2 ghe + 1 substrate" jq -se 'map(select(.event=="question"))|all(.backends=={ghe:2,substrate:1})' "$P"
  R ev2 --shard 1/1 -P 3
  check "B3 keyword calls=0" jq -se 'all(.calls==0)' "$T/ev/ev2/shard.1/progress.jsonl"
  check "B3 no query text in events" none SECRET-QUERY-TEXT --include=progress.jsonl "$T/ev"
  # B4 interruption: -P 1, the 4th prg-ask call blocks after 3 question events; kill the shard
  mkfifo "$T/fifo"; : > "$FAKE_LOG"
  FAKE_BLOCK_AT=4 FAKE_FIFO=$T/fifo setsid bash "$A/eval-run.sh" ev3 --shard 1/1 -P 1 >/dev/null 2>&1 &
  pid=$!; read -r _ < "$T/fifo"; kill -TERM -- -"$pid" 2>/dev/null; wait "$pid" 2>/dev/null
  P=$T/ev/ev3/shard.1/progress.jsonl
  check "B4 killed log still valid JSONL" jq -e . "$P" >/dev/null
  check "B4 no done event" [ "$(jq -s 'map(select(.event=="done"))|length' "$P")" = 0 ]
  check "B4 reports N=3 questions (not 0, not 6)" [ "$(jq -s 'map(select(.event=="question"))|length' "$P")" = 3 ]
  # B5 early stop (a cost guard: paid runs only, EVAL_FREE=0): grade-l2 stub FAILs everything;
  # EVAL_STOP_MIN=2 at -P 1 -> stop after 2, rc 4
  : > "$FAKE_LOG"; FAKE_ALLFAIL=1 EVAL_STOP_MIN=2 R ev7 --shard 1/1 -P 1
  check "B5 free run (keyword/regrade) never early-stops" [ "$(wc -l < "$FAKE_LOG")" = 6 ]
  : > "$FAKE_LOG"; FAKE_ALLFAIL=1 EVAL_FREE=0 ASKBENCH_MODEL=none EVAL_STOP_MIN=2 R ev4 --shard 1/1 -P 1; rc=$?
  P=$T/ev/ev4/shard.1/progress.jsonl
  check "B5 0-PASS shard stops early rc=4 (rc=$rc)" [ $rc = 4 ]
  check "B5 2 questions run, not 6" [ "$(wc -l < "$FAKE_LOG")" = 2 ]
  check "B5 last event = stop with why, no done" jq -se '.[-1].event=="stop" and (.[-1].why|test("0 PASS after 2")) and (map(select(.event=="done"))|length)==0' "$P"
  check "B5 RUN line says stopped" grep -q 'stopped="0 PASS' "$T/out"
  : > "$FAKE_LOG"; EVAL_FREE=0 ASKBENCH_MODEL=none EVAL_STOP_MIN=2 R ev5 --shard 1/1 -P 1
  check "B5 a shard with a PASS runs to done" [ $? = 0 ]
  : > "$FAKE_LOG"; FAKE_ALLFAIL=1 EVAL_FREE=0 ASKBENCH_MODEL=none EVAL_STOP_MIN=0 R ev6 --shard 1/1 -P 1
  check "B5 EVAL_STOP_MIN=0 disables the stop" [ "$(wc -l < "$FAKE_LOG")" = 6 ]
}

headers() {
  echo "== response headers"
  python3 - "$HERE/../prg/prg-llm.sh" "$T" <<'PY'
import http.server, json, os, pathlib, subprocess, sys, threading
script, root = sys.argv[1], pathlib.Path(sys.argv[2])
class Handler(http.server.BaseHTTPRequestHandler):
    backend = None
    def log_message(self, *_):
        pass
    def do_GET(self):
        self.send_response(200); self.end_headers(); self.wfile.write(b'{"data":[]}')
    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        self.send_response(200)
        if self.backend:
            self.send_header("X-LServer-Backend", self.backend)
        self.end_headers()
        self.wfile.write(b'{"choices":[{"message":{"content":"unchanged body"}}]}')
server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
thread = threading.Thread(target=server.serve_forever)
thread.start()
try:
    url = f"http://127.0.0.1:{server.server_port}"
    log = root / "headers.calls"
    env = dict(os.environ, PRG_LLM_URLS=url, PRG_LLM_CALLS_LOG=str(log))
    for backend in ("ghe", "substrate", None):
        Handler.backend = backend
        result = subprocess.run(["bash", script, "fixture"], env=env, text=True, capture_output=True)
        assert result.returncode == 0 and result.stdout.strip() == "unchanged body", result
    assert [line.split()[4] for line in log.read_text().splitlines()] == ["ghe", "substrate", "substrate"]
finally:
    server.shutdown(); server.server_close(); thread.join()
PY
  check "E2 real curl records case-insensitive header, legacy default, unchanged body" [ $? = 0 ]
}

case ${1:-all} in
  metadata) metadata;; events) events;; headers) headers;; all) metadata; events; headers;;
  *) sed -n '2,7p' "$0"; exit 2;; esac
echo "== eval-telemetry-test: $PASS pass, $FAIL fail"
[ "$FAIL" = 0 ]

#!/usr/bin/env bash
# plan 128 cross-turn memory gate.  Offline (PRG_ASK_NO_MODEL=1 keyword route; no network).
#  A  (A.1/A.2) prg-ask.sh appends ONE line per ask to the store's asks.jsonl:
#     sid a -> 1 line {sid:a, sql non-empty, built set}; sid b -> 2 lines; PRG_ASK_LOG=0 / PRG_CACHE=0 -> no line;
#     249 lines + 1 ask -> <= 200 lines; the append itself < 50 ms (median of 5).
#  C  (C.1-C.3) stub plan model (mock relay) saves the ask_plan prompts: sid b sees sid a's q+sql, .earlier, hit 1;
#     PRG_ASK_LOG=0 = byte-identical prompt; same sid / rebuilt folder -> no block; events.jsonl digest rides along.
#  B  (B.1/B.2) jq/turn-digest.jq on 2 real 120.Z wide100k turns (fixtures/turn-digest): q = the user's
#     question (preamble cut), 1 error (excel_interact_document), answer carries the number, <= 1 KB, < 20 ms/file.
#  D  run/case scope isolates bench memory; unset preserves folder-wide follow-ups.
set -u
H="$(cd "$(dirname "$0")/.." && pwd)"
MODE="${1:-A}"; pass=0; fail=0
ok() { if [ "$2" = "$3" ]; then echo "PASS $1"; pass=$((pass+1)); else echo "FAIL $1: got '$2' want '$3'"; fail=$((fail+1)); fi; }
if [ "$MODE" = B ]; then
  FX="$H/test/fixtures/turn-digest"; D() { jq -s -c -f "$H/jq/turn-digest.jq" "$1"; }
  T2="$(D "$FX/wide100k.t2.events.jsonl")"; T1="$(D "$FX/wide100k.t1.events.jsonl")"
  ok B.sid "$(jq -r .sid <<<"$T2")" 6d3d1d92-a21b-4c72-a29a-255a85feed1e
  ok B.q "$(jq -r '.q|startswith("Follow-up on the same files. Q2")' <<<"$T2")" true
  ok B.q1 "$(jq -r '.q|startswith("Q1: For customer C-0007")' <<<"$T1")" true
  ok B.err.n "$(jq -r '.errors|length' <<<"$T2")" 1
  ok B.err.tool "$(jq -r '.errors[0]|tostring|test("excel_interact_document")' <<<"$T2")" true
  ok B.ans2 "$(jq -r '.answer|test("676")' <<<"$T2")" true
  ok B.ans1 "$(jq -r '.answer|test("829,?850\\.99")' <<<"$T1")" true
  ok B.chain "$(jq -r '.chain|length>0' <<<"$T2")" true
  ok B.small "$( [ "${#T1}" -le 1024 ] && [ "${#T2}" -le 1024 ] && echo y)" y
  T="$(for i in 1 2 3 4 5; do a=$(date +%s%N); D "$FX/wide100k.t2.events.jsonl" >/dev/null; echo $(( ($(date +%s%N)-a)/1000000 )); done | sort -n | sed -n 3p)"
  echo "turn-digest median ${T} ms (253 KB)"; ok B.fast "$( [ "$T" -lt 20 ] && echo y)" y
  echo "ask-log $MODE: $pass pass, $fail fail"; [ "$fail" = 0 ]; exit
fi
command -v bin2md >/dev/null || { echo "SKIP no bin2md"; exit 0; }
W="$(mktemp -d)"; SA=al-a-$$; SB=al-b-$$
trap 'rm -rf "$W" "$HOME/.copilot/session-state/"{$SA,$SB}' EXIT
for s in $SA $SB; do mkdir -p "$HOME/.copilot/session-state/$s/files"; done
export PRG_CACHE_HOME="$W/store" PRG_ASK_NO_MODEL=1 PRG_ASK_SCHEMA=off; unset PRG_CACHE PRG_ASK_LOG PRG_ASK_SCOPE
mkdir -p "$W/d"; printf 'customer,amount,order_date\nC-0007,10,2024-01-02\nC-0042,32,2024-02-03\nC-0007,5,2024-03-04\n' > "$W/d/sales.csv"
ask() { COPILOT_AGENT_SESSION_ID="$1" "$H/prg-ask.sh" "$W/d" "$2" > "$W/last.json" 2>"$W/last.err"; }
LOG() { ls "$W"/store/*/asks.jsonl 2>/dev/null | head -1; }
n() { local f; f="$(LOG)"; [ -n "$f" ] && wc -l < "$f" || echo 0; }

if [ "$MODE" = A ]; then
  ask $SA "total amount for C-0007"; ok A.rc $? 0
  ok A.one "$(n)" 1
  F="$(LOG)"
  ok A.sid "$(jq -r .sid "$F")" "$SA"
  ok A.sql "$(jq -r '.sql|length>0 and (.[0]|length>0)' "$F")" true
  ok A.built "$(jq -r '.built|type' "$F")" number
  ok A.q "$(jq -r .q "$F")" "total amount for C-0007"
  ok A.small "$(awk 'length > 4000' "$F" | wc -l)" 0
  ask $SB "total amount for C-0042"; ok A.b.rc $? 0
  ok A.two "$(n)" 2
  ok A.b.sid "$(tail -n 1 "$F" | jq -r .sid)" "$SB"
  PRG_ASK_LOG=0 ask $SB "count of orders"; ok A.off "$(n)" 2
  # cap: 249 lines + 1 ask = 250 > 200 -> the last 100 are kept
  L1="$(head -n 1 "$F")"; for i in $(seq 247); do printf '%s\n' "$L1"; done >> "$F"; ok A.pre "$(n)" 249
  ask $SA "total amount for C-0007"; ask $SA "total amount for C-0042"
  ok A.cap "$( [ "$(n)" -le 200 ] && echo y)" y
  ok A.cap.last "$(tail -n 1 "$F" | jq -r .q)" "total amount for C-0042"
  # the append alone (the same function prg-ask runs), median of 5, on the last answer
  sed -n '/^ask_log() {/,/^}/p' "$H/prg-ask.sh" > "$W/fn.sh"
  T="$(OUT0="$(dirname "$F")" ASK="$(jq -r .ask_dir "$W/last.json")" Q=x BY=keyword COPILOT_AGENT_SESSION_ID=$SA bash -c '
    source "'"$W/fn.sh"'"; for i in 1 2 3 4 5; do a=$(date +%s%N); ask_log; echo $(( ($(date +%s%N)-a)/1000000 )); done' | sort -n | sed -n 3p)"
  echo "ask_log median ${T} ms"; ok A.fast "$( [ "$T" -lt 50 ] && echo y)" y
fi
if [ "$MODE" = D ]; then
  export PRG_ASK_PLAN_CACHE=0 PRG_ASK_ANSWER_CACHE=0
  PRG_ASK_SCOPE=w5z134/x ask "$SA" "total amount for C-0007"; ok D.seed.rc $? 0
  F="$(LOG)"
  ok D.scope "$(jq -r .scope "$F")" w5z134/x
  L="$(cat "$F")"; printf '%s\n%s\n' "$L" "$L" >> "$F"
  cp "$F" "$W/seed.jsonl"
  PRG_ASK_SCOPE=w6/x ask "$SB" "total amount for C-0042"; ok D.new.rc $? 0
  ok D.new.hit "$(jq -r .meta.ask_log_hit "$W/last.json")" 0
  ok D.new.earlier "$(jq -r 'has("earlier")' "$W/last.json")" false
  ok D.new.scope "$(tail -n 1 "$F" | jq -r .scope)" w6/x
  cp "$W/seed.jsonl" "$F"
  PRG_ASK_SCOPE=w5z134/x ask "$SB" "total amount for C-0042"; ok D.same.rc $? 0
  ok D.same.hit "$(jq -r .meta.ask_log_hit "$W/last.json")" 3
  cp "$W/seed.jsonl" "$F"
  PRG_ASK_SCOPE=w5z134/y ask "$SB" "total amount for C-0042"
  ok D.other.case "$(jq -r .meta.ask_log_hit "$W/last.json")" 0
  cp "$W/seed.jsonl" "$F"
  ask "$SB" "total amount for C-0042"; ok D.unset.rc $? 0
  ok D.unset.hit "$(jq -r .meta.ask_log_hit "$W/last.json")" 3
  ok D.unset.scope "$(tail -n 1 "$F" | jq -r .scope)" ""
  jq -c 'del(.scope)' "$W/seed.jsonl" > "$F"
  PRG_ASK_SCOPE=w6/x ask "$SB" "total amount for C-0042"
  ok D.legacy.hit "$(jq -r .meta.ask_log_hit "$W/last.json")" 0
  jq -c 'del(.scope)' "$W/seed.jsonl" > "$F"
  ask "$SB" "total amount for C-0042"
  ok D.legacy.unset "$(jq -r .meta.ask_log_hit "$W/last.json")" 3
  cp "$W/seed.jsonl" "$F"
  PRG_ASK_LOG=0 PRG_ASK_SCOPE=w6/x ask "$SB" "total amount for C-0042"
  cp "$W/last.json" "$W/off.json"
  ok D.off.noappend "$(n)" 3
  PRG_ASK_LOG=0 ask "$SB" "total amount for C-0042"
  ok D.off.meta "$(jq -r '(.meta|has("ask_log_hit")) or has("earlier")' "$W/last.json")" false
  # Per-run addresses and timings vary; all answer content must remain identical.
  jq -S 'del(.ask_dir, .timing_ms)' "$W/off.json" > "$W/off-scoped.json"
  jq -S 'del(.ask_dir, .timing_ms)' "$W/last.json" > "$W/off-unset.json"
  ok D.off.same "$(cmp -s "$W/off-scoped.json" "$W/off-unset.json" && echo y)" y
fi

if [ "$MODE" = C ]; then
  # 128 C: a stub plan model (mock OA relay, prg-llm relay mode) saves every ask_plan prompt; the plan it returns is fixed.
  PORT=$(( 20000 + RANDOM % 20000 ))
  cat > "$W/mock.py" <<'PY'
import http.server, json, sys, os
T=sys.argv[2]
class H(http.server.BaseHTTPRequestHandler):
    def log_message(self,*a): pass
    def do_GET(self): self.send_response(404); self.send_header('content-length','0'); self.end_headers()
    def do_POST(self):
        b=json.loads(self.rfile.read(int(self.headers['content-length'])))
        tn=((b.get('tool_choice') or {}).get('function') or {}).get('name','')
        msg={'content':'ok'}
        if tn=='ask_plan':
            n=len([f for f in os.listdir(T) if f.startswith('prompt.')])
            open(os.path.join(T,'prompt.%d'%n),'w').write(b['messages'][-1]['content'])
            plan={'terms':['C-0007'],'tables':[{'table':os.environ.get('TB','sales'),'where':"customer = 'C-0007'"}]}
            msg={'content':None,'tool_calls':[{'id':'1','type':'function','function':{'name':'ask_plan','arguments':json.dumps(plan)}}]}
        o=json.dumps({'choices':[{'message':msg}]}).encode()
        self.send_response(200); self.send_header('content-type','application/json'); self.send_header('content-length',str(len(o)))
        self.end_headers(); self.wfile.write(o)
http.server.ThreadingHTTPServer(('127.0.0.1',int(sys.argv[1])),H).serve_forever()
PY
  mkdir -p "$W/p"; python3 "$W/mock.py" $PORT "$W/p" & SP=$!; trap 'kill $SP 2>/dev/null; rm -rf "$W" "$HOME/.copilot/session-state/"{$SA,$SB}' EXIT
  for _ in $(seq 50); do curl -s -o /dev/null "http://127.0.0.1:$PORT/" && break; sleep 0.1; done
  unset PRG_ASK_NO_MODEL PRG_LLM_URLS PRG_LLM_MODEL; export PRG_LLM_URL="http://127.0.0.1:$PORT/v1/openai"
  P() { ls -1v "$W"/p/prompt.* 2>/dev/null | tail -n 1; }
  Q1="total amount for C-0007 in 2024"; Q2="same total for C-0007 but only March 2024"
  ask $SA "$Q1"; ok C.a.rc $? 0
  PA="$(P)"; ok C.a.prompt "$( [ -n "$PA" ] && echo y)" y
  ok C.a.none "$(grep -c 'EARLIER ON THIS FOLDER' "$PA")" 0
  ok C.a.hit "$(jq -r .meta.ask_log_hit "$W/last.json")" 0
  ok C.a.noearlier "$(jq -r 'has("earlier")' "$W/last.json")" false
  SQL1="$(jq -r '.sql[0].sql // empty' "$W/last.json" | head -c 60)"
  # sid b, a follow-up: the plan prompt carries sid a's q + sql (C.1), answer.json .earlier (C.2)
  ask $SB "$Q2"; ok C.b.rc $? 0
  PB="$(P)"; ok C.b.new "$( [ "$PB" != "$PA" ] && echo y)" y
  ok C.b.block "$(grep -c 'EARLIER ON THIS FOLDER' "$PB")" 1
  ok C.b.q "$(grep -cF "Q: $Q1" "$PB")" 1
  ok C.b.sql "$(grep -cF "SQL: $SQL1" "$PB")" 1
  ok C.b.hit "$(jq -r .meta.ask_log_hit "$W/last.json")" 1
  ok C.b.earlier "$(jq -r '.earlier | test("C-0007")' "$W/last.json")" true
  G=$(( $(wc -c < "$PB") - $(wc -c < "$PA") )); echo "prompt growth $G B"
  ok C.b.cap "$( [ "$(jq -r .meta.ask_log_bytes "$W/last.json")" -le 3000 ] && echo y)" y
  # off: PRG_ASK_LOG=0 -> the prompt equals a no-log run of the same q, answer.json has no earlier/ask_log_*
  PRG_ASK_LOG=0 PRG_ASK_PLAN_CACHE=0 ask $SB "$Q2"; P0="$(P)"
  ok C.off.block "$(grep -c 'EARLIER ON THIS FOLDER' "$P0")" 0
  ok C.off.meta "$(jq -r '(.meta|has("ask_log_hit")) or has("earlier")' "$W/last.json")" false
  F="$(LOG)"; mv "$F" "$F.bak"; PRG_ASK_PLAN_CACHE=0 ask $SB "$Q2"; P1="$(P)"; mv "$F.bak" "$F"
  ok C.off.same "$(cmp -s "$P0" "$P1" && echo y)" y
  # the same sid never reads its own lines
  PRG_ASK_PLAN_CACHE=0 ask $SA "$Q2"; ok C.self "$(jq -r .meta.ask_log_hit "$W/last.json")" 1
  # a source edit -> rebuild -> new .built -> earlier lines are of another build -> hit 0
  sleep 1; printf 'C-0007,7,2024-03-09\n' >> "$W/d/sales.csv"
  PRG_ASK_PLAN_CACHE=0 ask $SB "$Q2"; ok C.rebuild "$(jq -r .meta.ask_log_hit "$W/last.json")" 0
  # the session digest rides along when the earlier sid's events.jsonl is on disk
  cp "$H/test/fixtures/turn-digest/wide100k.t1.events.jsonl" "$HOME/.copilot/session-state/$SA/events.jsonl"
  PRG_ASK_PLAN_CACHE=0 ask $SA "x $Q1"; PRG_ASK_PLAN_CACHE=0 ask $SB "$Q2"
  ok C.digest "$(grep -c '  DID: skill ctxcore' "$(P)")" 1
  ok C.digest.cap "$( [ "$(jq -r .meta.ask_log_bytes "$W/last.json")" -le 3000 ] && echo y)" y
  F="$(LOG)"; STORE="$(dirname "$F")"; MEMO="$STORE/ask-digests.json"
  ok C.digest.cached "$(jq -r --arg sid "$SA" 'has($sid)' "$MEMO")" true
  jq --arg sid "$SA" 'del(.[$sid])' "$MEMO" > "$W/cache.json"; cp "$W/cache.json" "$MEMO"
  jq -c 'select(.type != "session.shutdown")' "$H/test/fixtures/turn-digest/wide100k.t1.events.jsonl" \
    > "$HOME/.copilot/session-state/$SA/events.jsonl"
  PRG_ASK_PLAN_CACHE=0 ask $SB "$Q2"
  ok C.active.notcached "$(jq -r --arg sid "$SA" 'has($sid)' "$MEMO")" false
  printf '%s\n' '{"type":"assistant.message","data":{"content":"ACTIVE_NEW_ANSWER"}}' >> "$HOME/.copilot/session-state/$SA/events.jsonl"
  PRG_ASK_PLAN_CACHE=0 ask $SB "$Q2"
  ok C.active.updated "$(jq -r '.earlier|contains("ACTIVE_NEW_ANSWER")' "$W/last.json")" true
  printf '%s\n' '{"type":"session.shutdown","data":{}}' >> "$HOME/.copilot/session-state/$SA/events.jsonl"
  PRG_ASK_PLAN_CACHE=0 ask $SB "$Q2"
  ok C.ended.cached "$(jq -r --arg sid "$SA" 'has($sid)' "$MEMO")" true
  printf '%s\n' 'invalid event stream' > "$HOME/.copilot/session-state/$SA/events.jsonl"
  PRG_ASK_PLAN_CACHE=0 ask $SB "$Q2"
  ok C.ended.immutable "$(jq -r '.earlier|contains("ACTIVE_NEW_ANSWER")' "$W/last.json")" true
  jq -cn --arg sid "$SA" --argjson built "$(stat -c %Y "$STORE/.built")" \
    '{sid:$sid,built:$built,q:("界"*200),sql:[("SELECT \""+("界"*400)+"\""),("界"*400)],cells:[("界"*300)]}' > "$W/unicode.jsonl"
  cp "$W/unicode.jsonl" "$F"; PRG_ASK_PLAN_CACHE=0 ask $SB "$Q2"
  N="$(jq -jr .earlier "$W/last.json" | wc -c)"
  ok C.utf8.cap "$( [ "$N" -le 3000 ] && echo y)" y
  ok C.utf8.metadata "$(jq -r .meta.ask_log_bytes "$W/last.json")" "$N"
  ok C.quoted.sql "$(jq -r '.earlier|contains("SELECT \"")' "$W/last.json")" true
  jq -cn --arg sid "$SA" --argjson built "$(stat -c %Y "$STORE/.built")" \
    '{sid:$sid,built:$built,q:"Earlier total\t",sql:["SELECT 1\t"]}' > "$F"
  PRG_ASK_PLAN_CACHE=0 ask $SB "$Q2"
  ok C.whitespace.sql "$(jq -r '.earlier|contains("SELECT 1\t")' "$W/last.json")" true
  ok C.whitespace.metadata "$(jq -r .meta.ask_log_bytes "$W/last.json")" "$(jq -jr .earlier "$W/last.json" | wc -c)"
  for i in 1 2 3 4 5; do
    mkdir -p "$W/five-home/.copilot/session-state/five-$i"
    cp "$H/test/fixtures/turn-digest/wide100k.t2.events.jsonl" "$W/five-home/.copilot/session-state/five-$i/events.jsonl"
    jq -cn --arg sid "five-$i" --argjson built "$(stat -c %Y "$STORE/.built")" \
      '{sid:$sid,built:$built,q:"Earlier total",sql:["SELECT SUM(amount) FROM orders"],cells:["829850.99"]}'
  done > "$W/five.jsonl"
  { sed -n '/^earlier_block() {/,/^}/p' "$H/prg-ask.sh"; sed -n '/^ask_log() {/,/^}/p' "$H/prg-ask.sh"; } > "$W/fn.sh"
  T="$(set -o pipefail; HOME="$W/five-home" HERE="$H" OUT0="$STORE" ASK="$(jq -r .ask_dir "$W/last.json")" Q=x BY=keyword COPILOT_AGENT_SESSION_ID=$SB bash -eu -c '
    source "'"$W/fn.sh"'"
    cp "'"$W/five.jsonl"'" "$OUT0/asks.jsonl"
    earlier_block
    for i in 1 2 3 4 5; do
      cp "'"$W/five.jsonl"'" "$OUT0/asks.jsonl"
      a=${EPOCHREALTIME/./}; earlier_block; ask_log; b=${EPOCHREALTIME/./}
      [ "$ALHIT" -gt 0 ] || exit 1
      echo $((b-a))
    done' | sort -n | sed -n 3p)"
  ok C.five.samples $? 0
  ok C.five.cached "$(jq 'length' "$MEMO")" 5
  echo "earlier_block+ask_log five-line median $((T/1000)).$(printf '%03d' "$((T%1000))") ms"
  ok C.five.fast "$( [[ "$T" =~ ^[0-9]+$ ]] && [ "$T" -le 50000 ] && echo y)" y
  printf '{}\n' > "$MEMO"; cp "$W/five.jsonl" "$F"
  PRG_ASK_PLAN_CACHE=0 ask $SB "$Q2"; ok C.broken.rc $? 0
  ok C.broken.history "$(jq -r '.earlier|contains("Earlier total")' "$W/last.json")" true
fi
echo "ask-log $MODE: $pass pass, $fail fail"; [ "$fail" = 0 ]

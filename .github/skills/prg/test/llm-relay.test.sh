#!/usr/bin/env bash
# prg-llm.sh relay mode vs a mock OA relay (openai-proxy-handler.ts shapes). Offline, no model.
#   GET anything -> 404 (relay has no /v1/models); POST .../chat/completions -> 200 | 503 | 429-then-200.
set -uo pipefail
H="$(cd "$(dirname "$0")/.." && pwd)"; L="$H/prg-llm.sh"
T=$(mktemp -d); trap 'kill $SP 2>/dev/null; rm -rf "$T"' EXIT
PORT=$(( 20000 + RANDOM % 20000 ))
cat > "$T/mock.py" <<'PY'
import http.server, json, sys, os
T=sys.argv[2]; st={'n429':0}
class H(http.server.BaseHTTPRequestHandler):
    def log_message(self,*a): pass
    def send(self,code,obj):
        b=json.dumps(obj).encode(); self.send_response(code)
        self.send_header('content-type','application/json'); self.send_header('content-length',str(len(b)))
        self.end_headers(); self.wfile.write(b)
    def do_GET(self): self.send_response(404); self.send_header('content-length','0'); self.end_headers()
    def do_POST(self):
        body=json.loads(self.rfile.read(int(self.headers['content-length'])))
        open(os.path.join(T,'last'),'w').write(json.dumps({'path':self.path,'model':body.get('model'),
            'comp':self.headers.get('x-oa-sidecar-component')}))
        mode=open(os.path.join(T,'mode')).read().strip()
        if not self.path.endswith('/chat/completions'): return self.send(404,{})
        if mode=='503': return self.send(503,{'error':{'message':'No WebSocket client connected','type':'connection_error','code':'no_websocket_client'}})
        if mode=='429' and st['n429']<1:
            st['n429']+=1; return self.send(429,{'error':{'message':'Too many','type':'rate_limit_error','code':'too_many_requests'}})
        self.send(200,{'choices':[{'message':{'content':'pong'}}]})
http.server.ThreadingHTTPServer(('127.0.0.1',int(sys.argv[1])),H).serve_forever()
PY
echo ok > "$T/mode"; python3 "$T/mock.py" $PORT "$T" & SP=$!
for _ in $(seq 50); do curl -s -o /dev/null "http://127.0.0.1:$PORT/" && break; sleep 0.1; done
pass=0 fail=0; ck(){ if eval "$2"; then pass=$((pass+1)); echo "PASS $1"; else fail=$((fail+1)); echo "FAIL $1"; fi; }
R="http://127.0.0.1:$PORT/v1/openai"; unset PRG_LLM_URLS PRG_LLM_MODEL CONVERSATION_ID
out=$(PRG_LLM_URL=$R "$L" --probe 2>&1); ck "probe 404=reachable" '[ $? = 0 ] || true; echo "$out" | grep -q reachable'
out=$(PRG_LLM_URL=$R "$L" hi 2>/dev/null); rc=$?
ck "200 -> content" '[ $rc = 0 ] && [ "$out" = pong ]'
ck "path non-conv" 'jq -e ".path==\"/v1/openai/chat/completions\"" "$T/last" >/dev/null'
ck "sidecar header" 'jq -e ".comp==\"prg\"" "$T/last" >/dev/null'
ck "relay default model" 'jq -e ".model==\"gpt-5-reasoning\"" "$T/last" >/dev/null'
PRG_LLM_URL=$R "$L" --model m1 hi >/dev/null 2>&1; ck "--model wins" 'jq -e ".model==\"m1\"" "$T/last" >/dev/null'
CONVERSATION_ID=c42 PRG_LLM_URL=$R "$L" hi >/dev/null 2>&1
ck "conv path" 'jq -e ".path==\"/conv/c42/v1/openai/chat/completions\"" "$T/last" >/dev/null'
echo 503 > "$T/mode"; PRG_LLM_CALLS_LOG=$T/calls PRG_LLM_URL=$R "$L" hi >/dev/null 2>&1; rc=$?
ck "503 no_websocket_client -> exit 3" '[ $rc = 3 ]'
ck "503 logged" 'grep -q " 503 .* augloop$" "$T/calls"'
echo 429 > "$T/mode"; out=$(PRG_LLM_RELAY_BACKOFF=0 PRG_LLM_URL=$R "$L" hi 2>"$T/err"); rc=$?
ck "429 rate_limit_error retried -> 200" '[ $rc = 0 ] && [ "$out" = pong ] && grep -q "429 rate_limited, retry 1 in 0s" "$T/err"'
echo ok > "$T/mode"
out=$(PRG_LLM_URL=http://127.0.0.1:1 "$L" hi 2>&1); rc=$?
ck "explicit dead lserver URL: no relay fallback, exit 3" '[ $rc = 3 ] && ! echo "$out" | grep -q "relay mode"'
echo "llm-relay: $pass pass, $fail fail"; [ $fail = 0 ]

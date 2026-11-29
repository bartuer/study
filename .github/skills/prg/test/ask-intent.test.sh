#!/usr/bin/env bash
# 106 T.3 gate: prg-ask.sh fetches a source named in the QUESTION (purl intent | purl each) before asking. Offline.
#  I1 1-arg form: `prg-ask.sh "Q with http://127.0.0.1:P/sales.csv"` -> stderr "intent -> purl", file lands in PURL_HOME, rc 0
#  I2 the answer reads the fetched table (a file under PURL_HOME is in the answer)
#  I3 no-intent question: answer == PRG_ASK_INTENT=0 answer (same DIR, same bytes minus timings)
#  I4 explicit DIR + URL in Q: DIR is mirrored into PURL_HOME -> both files in one corpus
#  I5/I6 158 B.2 (below)
set -u
HERE="$(cd "$(dirname "$0")/.." && pwd)"
T="$(mktemp -d)"; spid=""; trap '[ -n "$spid" ] && kill $spid 2>/dev/null; rm -rf "$T"' EXIT
pass=0; fail=0
ok() { local n="$1"; shift; if "$@" >/dev/null 2>&1; then echo "PASS $n"; pass=$((pass+1)); else echo "FAIL $n"; fail=$((fail+1)); fi; }
command -v python3 >/dev/null || { echo "SKIP no python3"; exit 0; }
mkdir -p "$T/www" "$T/local"
printf 'region,amount\nnorth,10\nsouth,32\n' > "$T/www/sales.csv"
printf 'item,qty\nwidget,7\n' > "$T/local/stock.csv"
( cd "$T/www" && exec python3 -c 'import http.server,functools,sys
s=http.server.ThreadingHTTPServer(("127.0.0.1",0),functools.partial(http.server.SimpleHTTPRequestHandler,directory="."))
s.RequestHandlerClass.log_message=lambda *a:None
print(s.server_address[1],flush=True); s.serve_forever()' > "$T/port" ) & spid=$!
for _ in $(seq 20); do [ -s "$T/port" ] && break; sleep 0.3; done; P="$(cat "$T/port")"
export PURL_HOME="$T/home" PRG_ASK_NO_MODEL=1 PRG_ASK_SCHEMA=off
norm() { jq -S 'del(.ask_dir, .timing_ms)' "$1"; }

"$HERE/prg-ask.sh" "what is the amount for south in http://127.0.0.1:$P/sales.csv ?" > "$T/a1.json" 2> "$T/e1"; rc=$?
ok I1.rc        [ $rc = 0 ]
ok I1.stderr    grep -q "prg-ask: intent -> purl http://127.0.0.1:$P/sales.csv" "$T/e1"
ok I1.landed    test -n "$(find "$T/home" -name 'sales*.csv' -print -quit)"
ok I2.answer    grep -q south "$T/a1.json"

Q="what is the qty of widget?"
"$HERE/prg-ask.sh" "$T/local" "$Q" > "$T/a3.json" 2> "$T/e3"
PRG_ASK_INTENT=0 "$HERE/prg-ask.sh" "$T/local" "$Q" > "$T/a3.off.json" 2>/dev/null
ok I3.noFetch   bash -c "! grep -q 'intent ->' '$T/e3'"
ok I3.same      cmp <(norm "$T/a3.json") <(norm "$T/a3.off.json")

"$HERE/prg-ask.sh" "$T/local" "compare widget qty with south amount in http://127.0.0.1:$P/sales.csv" > "$T/a4.json" 2> "$T/e4"; rc=$?
ok I4.rc        [ $rc = 0 ]
ok I4.mirrored  test -n "$(find "$T/home" -name 'stock.csv' -print -quit)"
ok I4.both      bash -c "grep -q stock '$T/a4.json' && grep -q sales '$T/a4.json'"
# 158 B.2: ONE expanded term list.  Fixture says "停车位配建比例 1.0", the question says "车位配比" (no shared word).
#  I5 a fake prg-llm (skill copy) returns alias 停车位配建比例 -> it is in intent slots.term and prg-raw hits the line
#  I6 PRG_ASK_NO_MODEL=1 -> keyword fallback CJK 2-grams (车位 ...) -> prg-raw still hits (was: 0 terms, raw skipped)
mkdir -p "$T/cjk"; printf '# 规划指标\n\n停车位配建比例 1.0\n' > "$T/cjk/plan.md"
cp -a "$HERE" "$T/skill"
printf '#!/usr/bin/env bash\ncat >/dev/null; echo %s\n' "'{\"term\":[\"车位配比\"],\"alias\":[\"停车位配建比例\"],\"task\":[\"find\"]}'" > "$T/skill/prg-llm.sh"
hit() { jq -e '[.token_stream[]?|select(.file=="plan.md.prg.md" and (.text|contains("停车位配建比例 1.0")))]|length>0' "$1"; }
PRG_ASK_NO_MODEL=0 PRG_ASK_ONECALL=0 PRG_ASK_INTENT=0 "$T/skill/prg-ask.sh" "$T/cjk" "车位配比是多少?" > "$T/a5.json" 2> "$T/e5"
ok I5.alias     jq -e '.intent.by=="model" and (.intent.slots.term|index("停车位配建比例")!=null)' "$T/a5.json"
ok I5.rawhit    hit "$T/a5.json"
PRG_ASK_INTENT=0 "$HERE/prg-ask.sh" "$T/cjk" "车位配比是多少?" > "$T/a6.json" 2> "$T/e6"
ok I6.2gram     jq -e '.intent.by=="keyword" and (.intent.slots.term|index("车位")!=null)' "$T/a6.json"
ok I6.rawhit    hit "$T/a6.json"
echo "ask-intent.test: $pass PASS, $fail FAIL"; [ $fail = 0 ]

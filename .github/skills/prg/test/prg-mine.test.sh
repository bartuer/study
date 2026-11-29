#!/usr/bin/env bash
# 157 A.3: prg-mine.sh DIR -> DIR/facts/facts.csv + DIR/facts/.mine.json.  Offline: a fake prg-llm (PRG_LLM_CMD)
# answers from a fixed table, so no model and no network; the sidecars come from the real prg-silo corpus (bin2md).
#   1. 2 small .md with 5 known numbers; the fake returns 6 rows, one with a made-up quote -> 5 rows kept,
#      sources = DIR-relative paths, header = the garage facts.csv columns (source_id -> source), .mine.json shas
#   2. 2nd run, shas unchanged -> stderr `mine: cached`, 0 calls, facts.csv unchanged
#   3. edit one file -> only that file re-mined (1 call), the other file's rows kept
#   4. no model (fake rc 3) on a fresh DIR -> rc 0, no facts.csv, nothing cached
set -u; H="$(cd "$(dirname "$0")/.." && pwd)"; pass=0; fail=0
ok(){ if [ "$2" = "$3" ]; then pass=$((pass+1)); echo "PASS $1 ($2)"; else fail=$((fail+1)); echo "FAIL $1 got=$2 want=$3"; fi; }
W=$(mktemp -d); trap 'rm -rf "$W"' EXIT
export PRG_CACHE_HOME="$W/cache" PRG_CACHE=1 PRG_ASK_MINE=1; unset COPILOT_AGENT_SESSION_ID
D="$W/case"; mkdir -p "$D/sub"
printf '# Parking\n\nThe city requires 1.2 spaces per household in zone A.\n\nZone B needs 0.8 to 1.0 spaces per household (2024).\n' > "$D/a.md"
printf 'Report\n\nIn 2023 the garage held 450 cars. Fees rose 12 percent. Occupancy was 87 percent.\n' > "$D/sub/b.md"

# fake prg-llm: logs one line per call, answers by the "Source file:" line of the prompt; FAKE_RC overrides
cat > "$W/fake-llm" <<'EOF'
#!/usr/bin/env bash
p="$(cat)"; echo call >> "$FAKE_LOG"
[ -n "${FAKE_RC:-}" ] && exit "$FAKE_RC"
case "$p" in
  *"Source file: a.md"*) cat <<'J'
{"rows":[
 {"topic":"parking","subject":"zone A","metric":"spaces per household","value":1.2,"unit":"spaces/household","period":"","quote":"The city requires 1.2 spaces per household in zone A."},
 {"topic":"parking","subject":"zone B","metric":"spaces per household","value":0.8,"value_hi":1.0,"unit":"spaces/household","period":"2024","quote":"Zone B needs 0.8 to 1.0 spaces per household (2024)."},
 {"topic":"parking","subject":"zone C","metric":"spaces per household","value":2.5,"unit":"spaces/household","period":"","quote":"Zone C needs 2.5 spaces per household."}]}
J
  ;;
  *"Source file: sub/b.md"*) cat <<'J'
{"rows":[
 {"topic":"garage","subject":"garage","metric":"cars held","value":450,"unit":"cars","period":"2023","quote":"In 2023 the garage held 450 cars."},
 {"topic":"garage","subject":"garage","metric":"fee change","value":12,"unit":"%","period":"","quote":"Fees rose 12 percent."},
 {"topic":"garage","subject":"garage","metric":"occupancy","value":87,"unit":"%","period":"","quote":"Occupancy was 87 percent."}]}
J
  ;;
  *) echo '{"rows":[]}';;
esac
EOF
chmod +x "$W/fake-llm"; export PRG_LLM_CMD="$W/fake-llm" FAKE_LOG="$W/calls"
calls(){ [ -f "$FAKE_LOG" ] && wc -l < "$FAKE_LOG" | tr -d ' ' || echo 0; }

# 157 C.3 `prg-mine.test.sh gap`: prg-ask thin evidence -> ONE purl round (fake purl + fake prg-llm, no network/model).
#   G1 the ask's term "bicycle" has 0 facts rows -> purl intent called with "search the web for bicycle ..." ONCE,
#      purl each lands c.md into the asked DIR, prg-ask re-runs once, the re-run mines ONLY c.md (1 call),
#      answer.json .grounding = {rows>0, sources has c.md, fetched 1, gaps []}
#   G2 a term no fetch can cover ("unicorn"; slot fixtures = the model's intent terms) -> still ONE purl round (never 2), .grounding.gaps = ["unicorn"]
#   G3 PRG_ASK_INTENT=0 -> no purl call, .grounding.fetched 0, gaps ["bicycle"]
if [ "${1:-}" = gap ]; then
  cat > "$W/fake-purl" <<'EOF2'
#!/usr/bin/env bash
echo "$*" >> "$PURL_LOG"
case "$1" in
  home) echo "${PURL_HOME:-$PURL_DEF}";;
  intent) case "$2" in "search the web for "*) printf 'web\t%s\n' "${2#search the web for }";; *) exit 1;; esac;;
  each) cat > /dev/null; d="${PURL_HOME:?}/web_0001"; mkdir -p "$d"
        printf 'Bike survey\n\nThe garage has 40 bicycle spaces on level 1.\n' > "$d/c.md"; echo '{"src":"web","files":1}';;
  *) exit 1;;
esac
EOF2
  chmod +x "$W/fake-purl"
  # the fake model also answers the fetched file
  sed -i 's|^  \*) echo .{"rows":\[\]}.;;|  *"Source file: web_0001/c.md"*) echo '"'"'{"rows":[{"topic":"parking","subject":"bicycle parking","metric":"bicycle spaces","value":40,"unit":"spaces","period":"","quote":"The garage has 40 bicycle spaces on level 1."}]}'"'"';;\n&|' "$W/fake-llm"
  export PRG_ASK_PURL="$W/fake-purl" PURL_LOG="$W/purl.log" PURL_DEF="$W/purlhome" PRG_ASK_NO_PLAN=1 PRG_ASK_KEEP=0
  printf '{"term":["bicycle"],"task":"count"}' > "$W/s1.json"; printf '{"term":["unicorn"],"task":"count"}' > "$W/s2.json"
  ask(){ # $1 tag, $2 question, rest env
    local g="$1" q="$2"; shift 2; : > "$FAKE_LOG"; : > "$PURL_LOG"; rm -rf "$W/g"; mkdir -p "$W/g"; cp "$D/a.md" "$D/sub/b.md" "$W/g/"
    env "$@" PRG_ASK_OUT="$W/$g.json" timeout 300 bash "$H/prg-ask.sh" "$W/g" "$q" >/dev/null 2>"$W/$g.err"; echo $?; }
  ok "G1 rc" "$(ask g1 'how many bicycle spaces does the garage have?' PRG_ASK_SLOTS="$W/s1.json")" 0
  ok "G1 purl intent once" "$(grep -c '^intent search the web for bicycle' "$PURL_LOG")" 1
  ok "G1 purl each once" "$(grep -c '^each' "$PURL_LOG")" 1
  ok "G1 re-run once" "$(grep -c '157 C: fetched 1 file' "$W/g1.err")" 1
  ok "G1 calls (a+b, then c only)" "$(calls)" 3
  ok "G1 landed in DIR" "$([ -f "$W/g/web_0001/c.md" ] && echo yes)" yes
  ok "G1 grounding" "$(jq -c '.grounding|{f:.fetched,g:.gaps,c:(.sources|index("web_0001/c.md")!=null),r:(.rows>0)}' "$W/g1.json")" '{"f":1,"g":[],"c":true,"r":true}'
  ok "G2 rc" "$(ask g2 'how many unicorn stalls does the garage have?' PRG_ASK_SLOTS="$W/s2.json")" 0
  ok "G2 one purl round only" "$(grep -c '^intent search the web' "$PURL_LOG")" 1
  ok "G2 gaps" "$(jq -c '.grounding|{f:.fetched,g:.gaps}' "$W/g2.json")" '{"f":1,"g":["unicorn"]}'
  ok "G3 rc" "$(ask g3 'how many bicycle spaces does the garage have?' PRG_ASK_SLOTS="$W/s1.json" PRG_ASK_INTENT=0)" 0
  ok "G3 no purl" "$(grep -c . "$PURL_LOG")" 0
  ok "G3 grounding" "$(jq -c '.grounding|{f:.fetched,g:.gaps}' "$W/g3.json")" '{"f":0,"g":["bicycle"]}'
  echo "prg-mine gap: $pass pass, $fail fail"; [ "$fail" = 0 ]; exit
fi

# 1
: > "$FAKE_LOG"; out="$(bash "$H/prg-mine.sh" "$D" 2>"$W/err1")"; rc=$?
ok "1 rc" "$rc" 0
ok "1 stdout = facts.csv" "$out" "$D/facts/facts.csv"
ok "1 calls" "$(calls)" 2
ok "1 header" "$(head -1 "$D/facts/facts.csv" | tr -d '\r')" "fact_id,source,topic,subject,metric,value,value_hi,unit,period,quote"
n=$(python3 -c 'import csv,sys;print(len(list(csv.DictReader(open(sys.argv[1])))))' "$D/facts/facts.csv")
ok "1 rows kept (6 returned, 1 made-up quote)" "$n" 5
ok "1 made-up 2.5 dropped" "$(grep -c 'Zone C' "$D/facts/facts.csv")" 0
ok "1 sources" "$(python3 -c 'import csv,sys;print(",".join(sorted({r["source"] for r in csv.DictReader(open(sys.argv[1]))})))' "$D/facts/facts.csv")" "a.md,sub/b.md"
ok "1 range value_hi" "$(python3 -c 'import csv,sys;print([r["value_hi"] for r in csv.DictReader(open(sys.argv[1])) if r["value"]=="0.8"][0])' "$D/facts/facts.csv")" "1.0"
ok "1 stderr line" "$(grep -c '^mine: 5 rows (2 new files, 1 dropped' "$W/err1")" 1
ok "1 .mine.json shas" "$(jq -r '.files["a.md"] == ("'"$(sha256sum "$D/a.md" | cut -d' ' -f1)"'") and (.built|length>0) and (.files|length==2)' "$D/facts/.mine.json")" true
sum1=$(md5sum < "$D/facts/facts.csv")

# 2
: > "$FAKE_LOG"; bash "$H/prg-mine.sh" "$D" >/dev/null 2>"$W/err2"; rc=$?
ok "2 rc" "$rc" 0
ok "2 mine: cached" "$(grep -c '^mine: cached$' "$W/err2")" 1
ok "2 calls" "$(calls)" 0
ok "2 csv unchanged" "$(md5sum < "$D/facts/facts.csv")" "$sum1"

# 3
printf '\nParking fees are reviewed yearly.\n' >> "$D/a.md"
: > "$FAKE_LOG"; bash "$H/prg-mine.sh" "$D" >/dev/null 2>"$W/err3"; rc=$?
ok "3 rc" "$rc" 0
ok "3 calls (only a.md)" "$(calls)" 1
n=$(python3 -c 'import csv,sys;print(len(list(csv.DictReader(open(sys.argv[1])))))' "$D/facts/facts.csv")
ok "3 rows" "$n" 5

# 4
D2="$W/case2"; mkdir -p "$D2"; cp "$D/sub/b.md" "$D2/"
: > "$FAKE_LOG"; FAKE_RC=3 bash "$H/prg-mine.sh" "$D2" >/dev/null 2>"$W/err4"; rc=$?
ok "4 rc (no model)" "$rc" 0
ok "4 no facts.csv" "$([ -e "$D2/facts/facts.csv" ] && echo yes || echo no)" no
ok "4 skipped line" "$(grep -c '^mine: skipped' "$W/err4")" 1

echo "prg-mine: $pass pass, $fail fail"; [ "$fail" = 0 ]

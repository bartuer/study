#!/usr/bin/env bash
# ask-link (2026-10-08): an agent-built folder of SYMLINKS must build a corpus.
# Before: corpus_find used `find -type f`, skipped every link, OUT empty, bin2md exit 5
# (h4.28 r2 onx: 10/28 cases hit it, 4 of 8 ERRORs).  Fixture: 2061 case files.
set -u; H="$(cd "$(dirname "$0")/.." && pwd)"; pass=0; fail=0
ok(){ if [ "$2" = "$3" ]; then pass=$((pass+1)); echo "PASS $1 ($2)"; else fail=$((fail+1)); echo "FAIL $1 got=$2 want=$3"; fi; }
SRC=/workspace/datasets/microcosmo/crossapp-cases-1224/cases/soc-17-2061.00_task-7393_v1/files
command -v bin2md >/dev/null || { echo "SKIP no bin2md"; exit 0; }
[ -d "$SRC" ] || { echo "SKIP no fixture $SRC"; exit 0; }
W=$(mktemp -d); trap 'rm -rf "$W" "$HOME/.copilot/session-state/$COPILOT_AGENT_SESSION_ID"' EXIT
export PRG_CACHE_HOME="$W/prg-cache" COPILOT_AGENT_SESSION_ID=asklink-$$; mkdir -p "$HOME/.copilot/session-state/$COPILOT_AGENT_SESSION_ID/files"
pdf=Kestrel_RevA_sch_draft3.pdf; [ -f "$SRC/$pdf" ] || pdf=$(cd "$SRC" && ls *.pdf | head -1)
# 1. file symlinks only -- the agent's `ln -s "$D/x.pdf" /tmp/x_docs/`
mkdir "$W/links"; ln -s "$SRC/$pdf" "$W/links/"
#    81 K.2: a pdf-only folder has no table -> no case.prg.db; that is a token-only corpus, rc 0 (was exit 5)
O=$("$H/prg-silo.sh" corpus "$W/links" 2>/dev/null); ok links.rc $? 0; ok links.nodb "$( [ -f "$O/case.prg.db" ] && echo y || echo n)" n
ok links.md "$(ls "$O" | grep -c '\.prg\.md$')" 1; ok links.built "$(grep -cx nodb=1 "$O/.built")" 1
# 1b. an xlsx link -> a table -> case.prg.db
xl=$(cd "$SRC" && ls *.xlsx | head -1); mkdir "$W/xl"; ln -s "$SRC/$xl" "$W/xl/"
O=$("$H/prg-silo.sh" corpus "$W/xl" 2>/dev/null); ok xl.rc $? 0; ok xl.db "$( [ -f "$O/case.prg.db" ] && echo y)" y
ok xl.ledger "$("$H/prg-raw.sh" --ledger "$W/xl" "$O" | jq -r .covered_by)" artifact   # K.3: find -L
# 2. dir symlink + a loop + a dangling link: build, loop/dangling skipped
mkdir "$W/mixed"; ln -s "$SRC" "$W/mixed/sub"; ln -s "$W/mixed" "$W/mixed/loop"; ln -s /nonexistent "$W/mixed/dangle"
O=$("$H/prg-silo.sh" corpus "$W/mixed" 2>/dev/null); ok mixed.rc $? 0
ok mixed.n "$(ls "$O" | grep -c '^sub__' | sed 's/^0$/0/' | awk '{print ($1>0)?"y":"n"}')" y
ok mixed.noloop "$(ls "$O" | grep -c '^loop__')" 0
# 3. only a dangling link: explicit error, not "bin2md --corpus failed"
mkdir "$W/dead"; ln -s /nonexistent "$W/dead/x.pdf"
"$H/prg-silo.sh" corpus "$W/dead" >/dev/null 2>"$W/err"; ok dead.rc $? 5
ok dead.msg "$(grep -c 'no regular file' "$W/err")" 1
# 4. 81 K.4: prg-ask on the no-db folder answers from tokens (rc 0, not 5)
export PRG_ASK_NO_MODEL=1 PRG_ASK_BUDGET=10000000
A=$("$H/prg-ask.sh" "$W/links" "VDD_CORE rail" 2>"$W/err"); ok ask.nodb.rc $? 0
ok ask.nodb.mode "$(jq -r .meta.mode <<<"$A")" tokens-only
ok ask.nodb.ts "$(jq '.token_stream|length>0' <<<"$A")" true
# 5. 81 K.5: precise on a db folder: token stream started before the SQL arm ended, and is in the answer
A=$(PRG_ASK_PRECISE=1 "$H/prg-ask.sh" "$W/xl" "power rail voltage" 2>"$W/err"); ok ask.precise.rc $? 0
ok ask.precise.ts "$(jq '.token_stream|length>0' <<<"$A")" true
ok ask.precise.concurrent "$(jq '.timing_ms.raw_start < .timing_ms.sql_end' <<<"$A")" true
# 6. K.5: a token stream timeout is not fatal
A=$(PRG_ASK_RAW_S=0.001 "$H/prg-ask.sh" "$W/xl" "power rail voltage" 2>"$W/err"); ok ask.rawto.rc $? 0
ok ask.rawto.flag "$(jq -r '.meta.token_stream_timeout // 0' <<<"$A")" 1
echo "ask-link: $pass pass, $fail fail"; [ "$fail" = 0 ]

#!/usr/bin/env bash
# plan 141 D.1: the labels prefilter (prg-ask 141 D.1, PRG_ASK_LABEL_PREFILTER default on) skips the ask-labels.jq scan
# of a sidecar only when no cell line holds >= 2 distinct label terms -- the scan would return [] anyway.
# Checks: a hit question still yields answer.labels (same as prefilter off), a no-hit question logs the skip and
# yields the same (empty) labels as prefilter off, and the prefilter never skips a file the full scan has labels in.
set -u; H="$(cd "$(dirname "$0")/.." && pwd)"; pass=0; fail=0
ok(){ if [ "$2" = "$3" ]; then pass=$((pass+1)); echo "PASS $1 ($2)"; else fail=$((fail+1)); echo "FAIL $1 got=$2 want=$3"; fi; }
command -v bin2md >/dev/null || { echo "SKIP no bin2md"; exit 0; }
W=$(mktemp -d); trap 'rm -rf "$W" "$HOME/.copilot/session-state/$COPILOT_AGENT_SESSION_ID"' EXIT
export COPILOT_AGENT_SESSION_ID=ask141d-$$; mkdir -p "$HOME/.copilot/session-state/$COPILOT_AGENT_SESSION_ID/files"
export PRG_ASK_NO_MODEL=1 PRG_ASK_PLAN_CACHE=0 PRG_ASK_ANSWER_CACHE=0; unset CTXCORE_POINTER PRG_ASK_BYPASS
WB=/workspace/datasets/CopilotDatasets/excel-copilot/evaluation/canonical-datasets/workbooks/excel-copilot/shared-tests/finbench/linkedin/d5-t3-valuation/Query1Output.xlsx
[ -f "$WB" ] || { echo "SKIP no $WB"; exit 0; }   # labels need an xlsx with a SQL table (a FORM-less csv/tokens-only ask skips the block)
mkdir -p "$W/d"; cp "$WB" "$W/d/"
run(){ # tag prefilter question
  PRG_ASK_LABEL_PREFILTER=$2 "$H/prg-ask.sh" "$W/d" "$3" > "$W/$1.$2.json" 2> "$W/$1.$2.err"; }
lab(){ jq -c '[.labels[]?|.label]|sort' "$W/$1.json" 2>/dev/null || echo error; }
QH="What is the Intrinsic value of the company using the Discounted Cash flow method?"; QN="How many giraffes were zebras?"
run hit 1 "$QH"; run hit 0 "$QH"; run no 1 "$QN"; run no 0 "$QN"
ok hit.labels "$(lab hit.1 | jq 'map(select(test("^Intrinsic Value$")))|length>0')" true
ok hit.same "$(lab hit.1)" "$(lab hit.0)"
ok hit.noskip "$(grep -c '141 D.1: labels skip' "$W/hit.1.err")" 0
ok no.skip "$(grep -c '141 D.1: labels skip' "$W/no.1.err")" 1
ok no.same "$(lab no.1)" "$(lab no.0)"
ok no.off.noskip "$(grep -c '141 D.1: labels skip' "$W/no.0.err")" 0
# equivalence on any sidecar: skip => full scan is [] (non-ASCII / '/' terms never prefilter)
eq(){ local J="$1" T="$2" F L
  F="$(jq -r 'if all(.[]; test("^[a-z0-9 _.%&-]+$")) then .[] else error end' <<<"$T" 2>/dev/null)" || { echo na; return; }
  L="$(grep -F '"k":"cell"' "$J" | grep -iF -- "$F" | LTF="$F" awk 'BEGIN{n=split(ENVIRON["LTF"],T,"\n")} {l=tolower($0); h=0; for(i=1;i<=n;i++) if(index(l,T[i])) h++; if(h>=2){print 1; exit}}')"
  [ -n "$L" ] && { echo scan; return; }
  jq -nc --argjson terms "$T" --arg file f --argjson min 2 --argjson k 8 -f "$H/jq/ask-labels.jq" "$J" | jq -r 'if length==0 then "skip-ok" else "BAD" end'; }
J="$(ls -t "$HOME"/.copilot/prg-cache/*/Query1Output.xlsx.prg.jsonl 2>/dev/null | head -1)"
if [ -n "$J" ]; then
  ok eq.hit "$(eq "$J" '["intrinsic","value"]')" scan
  ok eq.miss "$(eq "$J" '["giraffe","zebra"]')" skip-ok
  ok eq.split "$(eq "$J" '["giraffe","intrinsic"]')" skip-ok
  ok eq.nonascii "$(eq "$J" '["umsätze","value"]')" na
fi
echo "ask-141d-labels: pass=$pass fail=$fail"; [ "$fail" = 0 ]

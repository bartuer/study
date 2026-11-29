#!/usr/bin/env bash
# 115 R.1 (119 G.3 G-06): a REJECTed clean spec is surfaced, not reports-only.
#   1. clean-spec.sh --force with a stub model whose spec fails the gate (n > maxLength) -> exit 6, REJECT line,
#      DIR/.clean-spec.meta.jsonl rejected:true, no clean.spec.json.
#   2. prg-ask (model-free plan) -> answer.json meta.spec_rejected {why, prompt_sha} == the meta record + stderr line.
#   3. OA ctxcore-officejs --summary -> spec_rejected "spec rejected: <why>; deterministic build stands" (when OA present).
#   4. control: a later accepted record (no rejected) -> no meta.spec_rejected; no meta file -> none either.
set -u
export LC_ALL=C
HERE="$(cd "$(dirname "$0")/.." && pwd)"
OA_JS="${OA_JS:-/workspace/OfficeAgent/agents/excel-agent/src/prompts/1.0.0/scripts/ctxcore-officejs.js}"
T="$(mktemp -d "${TMPDIR:-/tmp}/.sr.XXXXXX")"; trap 'rm -rf "$T"' EXIT
export PURL_HOME="$T/purl"; unset COPILOT_AGENT_SESSION_ID
python3 -c 'import openpyxl' 2>/dev/null || { echo "SKIP: python3 openpyxl missing"; exit 2; }
pass=0; fail=0
ok() { if eval "$2"; then pass=$((pass+1)); printf 'ok   %s\n' "$1"; else fail=$((fail+1)); printf 'FAIL %s\n' "$1"; fi; }
mkdir -p "$T/c"
python3 - "$T/c" <<'PY'
import sys, openpyxl
wb = openpyxl.Workbook(); ws = wb.active; ws.title = "Sales"; ws.append(["Region", "Amount"])
for i in range(40): ws.append([["North", "South", "East"][i % 3], 100 + i])
wb.save(sys.argv[1] + "/sales.xlsx")
PY
# 1. stub model: a spec whose n is 400 chars (schema maxLength) -> the gate rejects it
printf '#!/bin/sh\ncat >/dev/null; echo %s\n' "'{\"n\":\"$(printf 'x%.0s' $(seq 400))\"}'" > "$T/fake-llm"; chmod +x "$T/fake-llm"
L=$(CLEAN_SPEC_LLM="$T/fake-llm" "$HERE/clean-spec.sh" "$T/c" --force 2>/dev/null); rc=$?
ok "clean-spec stub: exit 6 + REJECT line" "[ $rc = 6 ] && case \"\$L\" in 'clean-spec: REJECT'*) true;; *) false;; esac"
ok "clean-spec stub: meta rejected:true, spec not written" "tail -1 '$T/c/.clean-spec.meta.jsonl' | jq -e '.rejected==true and (.why|length)>0 and (.prompt_sha|length)>0' >/dev/null && [ ! -e '$T/c/clean.spec.json' ]"
# 2. prg-ask carries the REJECT into answer.json meta.spec_rejected
echo '{"terms":[],"tables":[{"table":"sales_xlsx_sales","where":"","cols":["region","amount"]}]}' > "$T/plan.json"
ask() { PRG_ASK_NO_MODEL=1 PRG_ASK_ANSWER_CACHE=0 PRG_ASK_PLAN_CACHE=0 PRG_ASK_PLAN="$T/plan.json" PRG_ASK_OUT="$T/$1.json" \
  "$HERE/prg-ask.sh" "$T/c" "total Amount by Region" >/dev/null 2>"$T/$1.err"; }
ask rej
ok "prg-ask: answer.json written" "[ -s '$T/rej.json' ]"
ok "prg-ask: meta.spec_rejected.why/prompt_sha == the meta record" \
   "jq -e --slurpfile m <(tail -1 '$T/c/.clean-spec.meta.jsonl') '.meta.spec_rejected.why == (\$m[0].why|.[:300]) and .meta.spec_rejected.prompt_sha == \$m[0].prompt_sha' '$T/rej.json' >/dev/null"
ok "prg-ask: stderr says spec rejected; deterministic build stands" "grep -q 'spec rejected: .*deterministic build stands' '$T/rej.err'"
ok "prg-ask: answer.json validates (answer schema)" "[ \"\$(python3 '$HERE/schema/validate.py' answer '$T/rej.json' 2>/dev/null)\" = '[]' ]"
# 3. ctxcore surfaces it
if [ -f "$OA_JS" ] && command -v node >/dev/null; then
  node "$OA_JS" --answer "$T/rej.json" --summary > "$T/sum.json" 2>/dev/null
  ok "ctxcore --summary: spec_rejected line" "jq -e '.spec_rejected | test(\"^spec rejected: .+; deterministic build stands$\")' '$T/sum.json' >/dev/null"
  node -e 'const m=require(process.argv[1]); process.exit(m.specRejectedNote({meta:{}})===null?0:1)' "$OA_JS"
  ok "ctxcore: no record -> no note" "[ $? = 0 ]"
else echo "skip ctxcore (no OA at $OA_JS)"; fi
# 4. control: a later accepted record clears it; no meta file -> nothing
echo '{"h":"x","prompt_sha":"y","repair":0,"dropped":[]}' >> "$T/c/.clean-spec.meta.jsonl"; ask acc
ok "accepted after reject: no meta.spec_rejected" "jq -e '.meta.spec_rejected == null' '$T/acc.json' >/dev/null"
rm -f "$T/c/.clean-spec.meta.jsonl"; ask none
ok "no meta file: no meta.spec_rejected" "jq -e '.meta.spec_rejected == null' '$T/none.json' >/dev/null && ! grep -q 'spec rejected' '$T/none.err'"
echo "ask-spec-reject: pass=$pass fail=$fail"
[ "$fail" = 0 ]

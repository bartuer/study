#!/usr/bin/env bash
# grade-l3.sh ANSWER.json WORKBOOK ID [QID] -- plan 73 G.1: L3 (ctxcore Office.js) grader.
#   prg-ask answer -> OfficeAgent ctxcore-officejs.js --answer --workbook WORKBOOK -> w.js
#   -> tests/helpers/ctxcore-excel-mock.js (l3-grid.js) -> grade-l3.py (model-free).
#   stdout: grade.l3.json {id,qid,written,cited,uncited[{cell,v,why}],links,f_shown,verdict,...}
#   files : $ASKBENCH_RUN/ID/{w.js,mock.json,grade.l3.json} (default: next to ANSWER.json).
#   exit  : 0 = graded (PASS or FAIL is in .verdict); 2 = usage/deps.
# env: OA (OfficeAgent checkout, default /workspace/OfficeAgent),
#      OA_REF (default origin/dki_research/excel_agent_ghcp_container).
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
[ $# -ge 3 ] || { echo "usage: grade-l3.sh ANSWER.json WORKBOOK ID [QID]" >&2; exit 2; }
A="$1" WB="$2" ID="$3" QID="${4:-}"
[ -f "$A" ] || { echo "grade-l3: no answer $A" >&2; exit 2; }
for c in node python3 git; do command -v $c >/dev/null || { echo "grade-l3: $c required" >&2; exit 2; }; done
OA="${OA:-/workspace/OfficeAgent}"
OA_REF="${OA_REF:-origin/dki_research/excel_agent_ghcp_container}"
REL_W=agents/excel-agent/src/prompts/1.0.0/scripts/ctxcore-officejs.js
REL_M=agents/excel-agent/tests/helpers/ctxcore-excel-mock.js
OUT="${ASKBENCH_RUN:+$ASKBENCH_RUN/$ID}"; OUT="${OUT:-$(cd "$(dirname "$A")" && pwd)}"
mkdir -p "$OUT"
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT

# writer + mock: the worktree when it carries planAnswer, else the pinned ref via git show.
oa_file() { # REL -> path on stdout
  if [ -f "$OA/$1" ] && grep -q planAnswer "$OA/$REL_W" 2>/dev/null; then echo "$OA/$1"; return; fi
  git -C "$OA" rev-parse -q --verify "$OA_REF^{commit}" >/dev/null \
    || git -C "$OA" fetch -q origin "${OA_REF#origin/}" >&2 || return 1
  mkdir -p "$TMP/oa/$(dirname "$1")"
  git -C "$OA" show "$OA_REF:$1" > "$TMP/oa/$1" || return 1
  echo "$TMP/oa/$1"
}
W="$(oa_file "$REL_W")" && M="$(oa_file "$REL_M")" \
  || { echo "grade-l3: OfficeAgent writer/mock unavailable ($OA @ $OA_REF)" >&2; exit 2; }

if ! node "$W" --answer "$A" --workbook "$WB" > "$OUT/w.js" 2> "$TMP/w.err"; then
  echo "grade-l3: writer failed: $(tail -1 "$TMP/w.err")" >&2
  : > "$OUT/w.js"
fi
node "$HERE/l3-grid.js" "$M" "$OUT/w.js" > "$OUT/mock.json"
python3 "$HERE/grade-l3.py" "$A" "$OUT/mock.json" "$WB" "$ID" $QID | tee "$OUT/grade.l3.json"

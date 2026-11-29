#!/usr/bin/env bash
# plan 74 debug-grd, grader issues 04e0bb + 04e0ca (wrong-verdict, iter1 70/Y2 run @cj08).
#  04e0bb t16378v1 c1,c2: recall=1 on both join files but FAIL 'starting=0' -- the case's
#    starting material (a docx report) is not a join file; a CHALLENGE row is grounded by
#    .join.files (per_file_recall>0 each), so the case-level starting/refs rules skip it.
#  04e0ca t15619v1 c2: 'X - Copy.xlsx' is byte-identical to the join file 'X.xlsx' (meta
#    marks the copy unrelated); cells read from the copy count as the canonical join file,
#    not as unrelated -- but only where the SAME sheet+A1 holds the gold (no value fuzz).
# Synthetic case in a temp dir; no model, no data box.
set -euo pipefail
H="$(cd "$(dirname "$0")/.." && pwd)"
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
C=$T/case; mkdir -p "$C/files" "$T/out/cases.by-id"
ln -s "$C" "$T/out/cases.by-id/tFIX"
printf 'PK-same-bytes' > "$C/files/M.xlsx"; cp "$C/files/M.xlsx" "$C/files/M - Copy.xlsx"
printf 'other' > "$C/files/A.xlsx"; printf 'doc' > "$C/files/S.docx"
jq -n '{files:[{filename:"S.docx",role:"starting material",present:true},
  {filename:"M.xlsx",role:"reference",present:true},{filename:"A.xlsx",role:"reference",present:true},
  {filename:"M - Copy.xlsx",role:"unrelated",present:true}]}' > "$C/meta.json"
jq -n '[{qid:"j1",addr:[{file:"M.xlsx",sheet:"W",a:"B2",v:"x"},{file:"A.xlsx",sheet:"S",a:"C3",v:"y"}]}]' > "$T/jgold.json"
jq -nc --arg g "$T/jgold.json" '{id:"tFIX",qid:"c1",fids:["j1"],challenge:true,join:{files:["M.xlsx","A.xlsx"],jgold:$g}}' > "$T/out/questions.jsonl"
g() { jq -n --argjson c "$1" '{cells:$c,sql:["s"]}' > "$T/a.json"
      ASKBENCH_OUT=$T/out ASKBENCH_RUN=$T/run bash "$H/grade-l2.sh" "$T/a.json" tFIX c1 2>/dev/null || true; }
a='{"file":"A.xlsx","sheet":"S","a":"C3","v":"y"}'
# 04e0bb: both join files hit, starting docx unread -> PASS
r=$(g "[{\"file\":\"M.xlsx\",\"sheet\":\"W\",\"a\":\"B2\",\"v\":\"x\"},$a]")
[ "$(jq -r .verdict <<<"$r")" = PASS ] || { echo "FAIL 04e0bb: $(jq -c '{verdict,why}' <<<"$r")"; exit 1; }
# 04e0ca: same cell read from the byte-dup copy -> canonical, unrelated=0, PASS
r=$(g "[{\"file\":\"M - Copy.xlsx\",\"sheet\":\"W\",\"a\":\"B2\",\"v\":\"x\"},$a]")
jq -e '.verdict=="PASS" and .unrelated==0 and .dups["M - Copy.xlsx"]=="M.xlsx"' <<<"$r" >/dev/null \
  || { echo "FAIL 04e0ca: $(jq -c '{verdict,why,unrelated,dups}' <<<"$r")"; exit 1; }
# guard: the copy read on a different sheet is still a miss (no value-only credit)
r=$(g "[{\"file\":\"M - Copy.xlsx\",\"sheet\":\"Other\",\"a\":\"B2\",\"v\":\"x\"},$a]")
jq -e '.verdict=="FAIL" and (.why|test("per-file recall 0 on M.xlsx"))' <<<"$r" >/dev/null \
  || { echo "FAIL guard: $(jq -c '{verdict,why}' <<<"$r")"; exit 1; }
# guard: a NON-challenge row still needs starting>0
jq -nc '{id:"tFIX",qid:"q1",fids:["j1"]}' > "$T/out/questions.jsonl"; mkdir -p "$T/out/gold"
jq -n '[{fid:"j1",addr:[{file:"M.xlsx",sheet:"W",a:"B2",v:"x"}]}]' > "$T/out/gold/tFIX.json"
r=$(jq -n '{cells:[{file:"M.xlsx",sheet:"W",a:"B2",v:"x"}],sql:["s"]}' > "$T/a.json"; ASKBENCH_OUT=$T/out ASKBENCH_RUN=$T/run bash "$H/grade-l2.sh" "$T/a.json" tFIX q1 2>/dev/null || true)
jq -e '.verdict=="FAIL" and (.why|startswith("starting=0"))' <<<"$r" >/dev/null \
  || { echo "FAIL guard plain: $(jq -c '{verdict,why}' <<<"$r")"; exit 1; }
echo "PASS assert-grader-challenge-roles: challenge rows skip starting/refs (04e0bb); byte-dup copy -> canonical join file (04e0ca); sheet+A1 still exact; plain rows keep starting>0"

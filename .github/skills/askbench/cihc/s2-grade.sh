#!/usr/bin/env bash
# s2-grade.sh [S2_DIR] -- plan 79 S2: prove every S2 gold grades 100%, two graders, no model.
#   a) CIH graders/grade_case.py (CIH_GRADER, default the CIH set on c13) on a gold xlsx written
#      from gold.json rows (sheet "Comparison") against case.json .ground_truth -> passed:true
#   b) askbench grade-l2.sh on answer cells = gold addr, questions row = case.json .questions_row
#      -> verdict PASS, recall 1, per-file recall 1 on every PDF.
# One JSON line per case; exit 0 iff all pass.
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; S2="${1:-$HERE/S2}"
G="${CIH_GRADER:-/workspace/datasets/Context_Intelligence_Harness_Eval_Set_-_10_Cases/graders/grade_case.py}"
[ -s "$G" ] || { echo "s2-grade: no CIH grader at $G (set CIH_GRADER)" >&2; exit 4; }
T=$(mktemp -d /tmp/s2-grade.XXXXXX); trap 'rm -rf "$T"' EXIT
bad=0
for d in "$S2"/*/; do
  c=$(basename "$d"); w="$T/$c"; mkdir -p "$w/out"
  jq '.ground_truth' "$d/case.json" > "$w/gt.json"
  python3 - "$d" "$w/gold.xlsx" <<'PY'
import json, sys, openpyxl
d, out = sys.argv[1], sys.argv[2]
cj = json.load(open(d + "/case.json")); g = json.load(open(d + "/gold.json"))[0]
wb = openpyxl.Workbook(); ws = wb.active; ws.title = "Comparison"
ws.append(["Document"] + cj["fields"])
for r in g["rows"]:
    ws.append([r["document"]] + [r[f] for f in cj["fields"]])
wb.save(out)
PY
  cih=$(python3 "$G" --ground-truth "$w/gt.json" --phase final --artifact primary="$w/gold.xlsx" 2>&1 | jq -c '{passed, score:(.score // null)}' 2>/dev/null || echo '{"passed":false}')
  jq -c '{cells:[.[0].addr[]]}' "$d/gold.json" > "$w/ans.json"
  jq -c '.questions_row' "$d/case.json" > "$w/out/questions.jsonl"
  l2=$(ASKBENCH_OUT="$w/out" ASKBENCH_RUN="$w/run" bash "$HERE/../grade-l2.sh" "$w/ans.json" "$(jq -r .case_dir "$d/case.json")" s2 2>/dev/null \
       | jq -c '{verdict:.verdict, why:.why, recall:.recall, per_file_recall:(.per_file_recall // null)}')
  ok=$(jq -n --argjson a "$cih" --argjson b "${l2:-{\}}" '$a.passed==true and $b.verdict=="PASS" and $b.recall==1')
  [ "$ok" = true ] || bad=$((bad+1))
  jq -nc --arg c "$c" --argjson a "$cih" --argjson b "${l2:-{\}}" --argjson ok "$ok" '{case:$c, cih:$a, l2:$b, ok:$ok}'
done
exit $((bad>0))

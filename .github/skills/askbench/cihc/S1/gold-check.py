#!/usr/bin/env python3
"""Plan 79 S1 -- grade every S1/<case>/gold.json with the UNCHANGED CIH grader.

native : grade_case.py on the pinned golden xlsx per phase (sha256 checked).
derived: render gold.expected_table into /tmp/cihc-S1/<case>.xlsx, then grade.
Prints one line per (case, phase): PASS/FAIL passed/total.  Exit 0 iff all pass.
"""
import glob, hashlib, json, os, subprocess, sys
from openpyxl import Workbook

HERE = os.path.dirname(os.path.abspath(__file__))
CIH = "/workspace/datasets/Context_Intelligence_Harness_Eval_Set_-_10_Cases"
GRADER = f"{CIH}/graders/grade_case.py"
TMP = "/tmp/cihc-S1"; os.makedirs(TMP, exist_ok=True)


def grade(gt, phase, xlsx):
    p = subprocess.run([sys.executable, GRADER, "--ground-truth", gt, "--phase", phase,
                        "--artifact", f"primary={xlsx}"], capture_output=True, text=True)
    try:
        j = json.loads(p.stdout)
    except ValueError:
        return False, f"grader error: {p.stderr.strip()[-300:]}"
    return bool(j.get("passed")), f"{j.get('passedChecks')}/{j.get('totalChecks')}"


ok_all = True
for d in sorted(glob.glob(f"{HERE}/*/")):
    case = os.path.basename(d.rstrip("/")); g = json.load(open(f"{d}gold.json"))
    runs = []
    if g["kind"] == "pointer":
        if hashlib.sha256(open(g["ground_truth"], "rb").read()).hexdigest() != g["sha256"]:
            runs.append(("gt", False, "ground_truth sha256 drift"))
        for ph, a in g["golden"].items():
            if hashlib.sha256(open(a["artifact"], "rb").read()).hexdigest() != a["sha256"]:
                runs.append((ph, False, "golden sha256 drift")); continue
            runs.append((ph, *grade(g["ground_truth"], ph, a["artifact"])))
    else:
        t = g["expected_table"]; wb = Workbook(); ws = wb.active; ws.title = t["sheet"]
        ws.append(t["fields"])
        for r in t["rows"]:
            ws.append([r.get(f) for f in t["fields"]])
        x = f"{TMP}/{case}.xlsx"; wb.save(x)
        gt = f"{TMP}/{case}.gt.json"; json.dump(g, open(gt, "w"))
        runs.append(("final", *grade(gt, "final", x)))
    for ph, ok, msg in runs:
        ok_all &= ok
        print(f"{'PASS' if ok else 'FAIL'} {case} {ph} {msg}")
sys.exit(0 if ok_all else 1)

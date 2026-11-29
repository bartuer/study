#!/usr/bin/env python3
"""rbcb-regrade.py --tag sw01 --arms mai,mai2luna,mai2astra -- automode 01 H.2: regrade the box-local
rbcb09.debug/<tag>.d.<arm>.offp.r1/S5__<cid>/final.xlsx legs with the AL excel-cihc-grader (default evnlocal,
the same grade path as the ledger l3_grade) and compare to $EV/rbcb.<tag>.<arm>/shard.*/ledger.jsonl.
Prints one TSV row per leg and `REGRADE n/m same`; exit 0 iff every leg agrees.
Note: kind=plan cases use the evnlocal agentic grading_plan (pinned LLM judge) -- not model-free."""
import argparse, glob, json, os, subprocess, sys

EV = os.environ.get("ASKBENCH_EVAL", "/workspace/askbench-eval")
GRADE = os.environ.get("CIHC_GRADER", "/workspace/augloop-workflows/utils/eval-vnext/src/eval-packages/excel-cihc-grader/grade.py")
CASES = os.environ.get("RBCB_CASES", "/workspace/datasets/CopilotDatasets/evaluation/excel-copilot/suites/shared-tests/test/rbcb09/cases")


def ledger(tag, arm):
    rows = {}
    for f in glob.glob(f"{EV}/rbcb.{tag}.{arm}/shard.*/ledger.jsonl"):
        for l in open(f):
            r = json.loads(l); rows[r["case"]] = r
    return rows


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--tag", default="sw01")
    ap.add_argument("--arms", default="mai,mai2luna,mai2astra"); a = ap.parse_args()
    n = same = 0
    for arm in a.arms.split(","):
        L = ledger(a.tag, arm)
        for leg in sorted(glob.glob(f"{EV}/rbcb09.debug/{a.tag}.d.{arm}.offp.r1/S5__*")):
            cid = os.path.basename(leg).split("__", 1)[1]
            want = (L.get(f"S5/{cid}", {}).get("l3_grade") or {}).get("verdict", "?")
            p = subprocess.run([sys.executable, GRADE, "--case", f"{CASES}/S5/{cid}", "--xlsx", f"{leg}/final.xlsx"],
                               capture_output=True, text=True)
            try:
                j = json.loads(p.stdout.strip().splitlines()[-1])
            except Exception:
                j = {"verdict": "ERROR", "why": p.stderr.strip()[-120:]}
            n += 1; ok = j.get("verdict") == want; same += ok
            print("\t".join([arm, cid, j.get("verdict", "?"), want, "same" if ok else "DIFF",
                             str(j.get("kind", "")), str(j.get("evn_score", "")), j.get("why", "")]), flush=True)
    print(f"REGRADE {same}/{n} same")
    sys.exit(0 if n and same == n else 1)


if __name__ == "__main__":
    main()

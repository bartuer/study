#!/usr/bin/env python3
"""z1-regrade.py [--out TSV] -- plan 109 Z.1: model-free regrade of the h30r2 offp/onx pair over all
34 h30c cases with the promoted gold (CD h30c S5 gold.af.json, D.2/H.1) and the AL excel-cihc-grader.

Reads ledger rows from $EV/h30c.h30r2.<arm>.r1/shard.*/ledger.jsonl and finals from
$EV/h30.debug/h30r2.<arm>.r1/<S>__<cid>/final.xlsx (missing final => FAIL, why=no-final).
Prints per-scenario counts and the S5 check vs the rubric reference $EV/h30.case/109/S5.ref.tsv.
Exit 0 iff every S5 row agrees with the rubric verdict and S1-S4 agrees with the regraded ledger
(rows without a final excepted -- they are reported, not hidden).
"""
import argparse, collections, glob, json, os, subprocess, sys

EV = os.environ.get("ASKBENCH_EVAL", "/workspace/askbench-eval")
GRADE = os.environ.get("CIHC_GRADER", "/workspace/augloop-workflows/utils/eval-vnext/src/eval-packages/excel-cihc-grader/grade.py")
CASES = os.environ.get("H30C_CASES", "/workspace/datasets/CopilotDatasets/evaluation/excel-copilot/suites/shared-tests/test/h30c/cases")
ARMS = ("offp", "onx")


def ledger(arm):
    rows = {}
    for f in glob.glob(f"{EV}/h30c.h30r2.{arm}.r1/shard.*/ledger.jsonl"):
        for l in open(f):
            r = json.loads(l); rows[r["case"]] = r
    return rows


def grade(case, final):
    if not os.path.exists(final):
        return "FAIL", None, "no-final"
    p = subprocess.run([sys.executable, GRADE, "--case", f"{CASES}/{case}", "--xlsx", final],
                       capture_output=True, text=True)
    try:
        j = json.loads(p.stdout.strip().splitlines()[-1])
    except Exception:
        return "FAIL", None, "grader-error:" + p.stderr.strip()[-120:]
    return j.get("verdict", "FAIL"), j.get("recall"), ""


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--out", default=f"{EV}/h30.case/109/Z1.regrade34.tsv")
    a = ap.parse_args()
    ref = {}
    for l in open(f"{EV}/h30.case/109/S5.ref.tsv"):
        c, arm, v, *_ = l.rstrip("\n").split("\t"); ref[(c, arm)] = v
    out, cnt, bad = [], collections.Counter(), []
    for arm in ARMS:
        for case, L in sorted(ledger(arm).items()):
            s, cid = case.split("/", 1)
            v, rec, why = grade(case, f"{EV}/h30.debug/h30r2.{arm}.r1/{s}__{cid}/final.xlsx")
            cmp = ref.get((cid[:4], arm)) if s == "S5" else L["verdict"]
            ok = cmp == v
            if not ok and why != "no-final":
                bad.append(f"{arm} {case} z={v} cmp={cmp}")
            cnt[(arm, s == "S5", v)] += 1
            out.append([arm, case, v, "" if rec is None else str(rec), "rubric" if s == "S5" else "ledger",
                        cmp or "", "agree" if ok else "DIFF", why])
    with open(a.out, "w") as f:
        f.write("arm\tcase\tz1\trecall\tcmp_src\tcmp\tagree\twhy\n")
        for r in out: f.write("\t".join(r) + "\n")
    for arm in ARMS:
        p5, p14 = cnt[(arm, True, "PASS")], cnt[(arm, False, "PASS")]
        print(f"{arm}: S5 {p5}/22 rubric {sum(1 for (c, x), v in ref.items() if x == arm and v == 'PASS')}/22 ; S1-S4 {p14}/12 ; all {p5 + p14}/34")
    nf = [f"{r[0]} {r[1]}" for r in out if r[7] == "no-final"]
    print("no-final:", len(nf), "; ".join(nf))
    print("disagree:", len(bad), "; ".join(bad))
    print("wrote", a.out)
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()

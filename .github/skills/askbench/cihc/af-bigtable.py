#!/usr/bin/env python3
"""plan 109 W.B.2 :test_tool: (model-free) -- AF-regrade the h30r2 p54 bigtable pair (offp vs onx).

  af-bigtable.py [--finals DIR] [--out DIR]

Finals: DIR/{offp,onx}.{consulting,finbench,supply}.xlsx (scp'd from the odsp box that ran each case:
/mnt/c/temp/wserver-leg/S4__<case>-<id>-final.xlsx; row.json "run"@box names the box).
Gold: h30c/cases/S6/bt0{1,2,3}_*/gold.af.json (af-gold.py bt01..bt03, from the INPUT workbook).
Writes OUT/S6.bigtable.agree.tsv: case arm old_verdict af_verdict af_recall format cause.
cause (for FAIL) = one of: read truncated | formula wrong | timeout | (other, stated), with the top misses.
"""
import argparse, glob, importlib.util, json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
S6 = "/workspace/datasets/CopilotDatasets/evaluation/excel-copilot/suites/shared-tests/test/h30c/cases/S6"
DBG = "/workspace/askbench-eval/h30.debug"
OUT = "/workspace/askbench-eval/h30.case/109"
CASES = {"bt01": "consulting", "bt02": "finbench", "bt03": "supply"}
_s = importlib.util.spec_from_file_location("zb", f"{HERE}/z-bench.py"); zb = importlib.util.module_from_spec(_s)
_argv, sys.argv = sys.argv, ["z-bench"]; _s.loader.exec_module(zb); sys.argv = _argv
_t = importlib.util.spec_from_file_location("aa", f"{HERE}/af-agree.py"); aa = importlib.util.module_from_spec(_t)
_argv, sys.argv = sys.argv, ["af-agree"]; _t.loader.exec_module(aa); sys.argv = _argv
# one-line cause per old-gold offp FAIL, read off row.json formula.miss + the final (109 W.B.2 asks: read truncated |
# formula wrong | timeout); both h30r2 offp FAILs are none of the three -- the old gold pinned a cell the query never asked.
CAUSE = {("p54-consulting-bench-65", "offp"): "old-gold artifact: C9/AN9/AU9 = Revenue Type(Detail) rows (Handling/Inbound); "
         "query asks the CONSOLIDATED schedule, which offp built (Consolidated Sales sheet, AF recall .987) -- not read truncated/formula wrong/timeout",
         ("p54-supply-chain-bench-123", "offp"): "old-gold artifact: Sensitivity!B3 empty (offp put the scenario list at D3:E5 and the "
         "2-way table at B9:H12); every asked value is on Lane Assignment with live formulas -- not read truncated/formula wrong/timeout"}


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--finals", default="/tmp/p54f"); ap.add_argument("--out", default=OUT)
    ap.add_argument("--no-perturb", action="store_true")
    a = ap.parse_args(); rows = [["case", "arm", "old_verdict", "af_verdict", "af_recall", "format", "x1.1", "drop", "cause", "miss_head"]]
    ok = True
    for cid, short in CASES.items():
        d = glob.glob(f"{S6}/{cid}_*")[0]; c = json.load(open(f"{d}/case.json")); af = json.load(open(f"{d}/gold.af.json"))
        wb = os.path.normpath(os.path.join(d, "../../..", c["case_dir"], "files", c["files"][0]))
        for arm in ("offp", "onx"):
            r = json.load(open(f"{DBG}/h30r2.{arm}.r1/S4__{c['case']}/row.json"))
            old = "PASS" if (r.get("formula") or {}).get("passed") else "FAIL"
            x = f"{a.finals}/{arm}.{short}.xlsx"; g = zb.af_grade(af, x, wb); pt = ["-", "-"]
            if g["pass"] and not a.no_perturb:  # the gold must FAIL a wrong / hidden answer (af-agree D.1 rule)
                pt = ["FAIL" if not zb.af_grade(af, aa.perturb(x, wb, m), wb)["pass"] else "PASS!" for m in ("x11", "drop")]
                ok &= pt == ["FAIL", "FAIL"]
            cause = CAUSE.get((c["case"], arm), "" if old == "PASS" or g["pass"] else "?")
            rows.append([c["case"], arm, old, "PASS" if g["pass"] else "FAIL", g["af_recall"], json.dumps(g["format"]),
                         *pt, cause, "; ".join(g["miss"][:4])])
            print(*rows[-1], sep="\t", flush=True)
    af = {arm: sum(r[3] == "PASS" for r in rows[1:] if r[1] == arm) for arm in ("offp", "onx")}
    old = {arm: sum(r[2] == "PASS" for r in rows[1:] if r[1] == arm) for arm in ("offp", "onx")}
    verdict = (f"# old gold offp {old['offp']}/3 vs onx {old['onx']}/3 ; AF offp {af['offp']}/3 vs onx {af['onx']}/3 ; "
               f"gap holds: {'yes' if af['onx'] - af['offp'] == old['onx'] - old['offp'] else 'NO'} ; perturb all FAIL: {ok}")
    print(verdict)
    with open(f"{a.out}/S6.bigtable.agree.tsv", "w") as f:
        f.writelines("\t".join(map(str, r)) + "\n" for r in rows); f.write(verdict + "\n")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()

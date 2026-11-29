#!/usr/bin/env python3
"""plan 109 D.1 :test_tool: (model-free) -- AF gold vs rubric reference agreement + perturbation, on the h30r2 finals.

  af-agree.py [--out DIR] [cid ...]     default cids = the 7 non-DIRECT S5 cases (109 W rule)
  af-agree.py --all [--out DIR]          plan 109 F.1: all 22 S5 cases x {offp,onx} = 44 rows -> DIRECT/S5.agree.tsv
      ref verdict = <cid>/ref.fixed.<arm>.json (rubric.fixed.json, CD bug / ambiguity corrected, lineage kept)
      else <cid>/ref.<arm>.json; label = agree | agree:fixed(<bug kinds>) | judge-noise | DISAGREE.
      Exit 0 iff every row agrees or is labelled judge-noise.

Writes DIR/S5.agree7.tsv (case arm af_verdict af_recall format ref_verdict agree) and DIR/S5.perturb7.tsv.
  agree   : af_grade(gold.af.json, final.xlsx) verdict == S5.ref.tsv rubric verdict (agentic-judge, 3 votes).
  perturb : on every AF-PASS final: x1.1 = every number in NEW/CHANGED visible cells (incl. digits in text) x1.1;
            drop = every visible sheet absent from the input workbook hidden.  Both must FAIL.
            Case with no passing final -> positive control: a visible 'Answer' sheet of the gold values PASSes,
            and the same + gold 'neg' values (or numbers x1.1 when gold has no neg) FAILs.
Exit 0 iff agree >= 90% and every perturbation FAILs.
"""
import argparse, glob, importlib.util, json, os, re, sys, tempfile
import openpyxl

HERE = os.path.dirname(os.path.abspath(__file__))
S5 = "/workspace/datasets/CopilotDatasets/evaluation/excel-copilot/suites/shared-tests/test/h30c/cases/S5"
DBG = "/workspace/askbench-eval/h30.debug"
OUT = "/workspace/askbench-eval/h30.case/109"
NONDIRECT = "cd10 cd39 mc06 mc23 mc33 mc36 mc37".split()
_s = importlib.util.spec_from_file_location("zb", f"{HERE}/z-bench.py"); zb = importlib.util.module_from_spec(_s)
_argv, sys.argv = sys.argv, ["z-bench"]; _s.loader.exec_module(zb); sys.argv = _argv


def case(cid):
    d = glob.glob(f"{S5}/{cid}_*")[0]; c = json.load(open(f"{d}/case.json"))
    root = os.path.normpath(os.path.join(d, "../../..", c["case_dir"]))
    xl = [f for f in c["files"] if f.lower().endswith(".xlsx")]
    return d, json.load(open(f"{d}/gold.af.json")), (os.path.join(root, "files", xl[0]) if xl else None)


def _x11(m):
    try: return repr(round(float(m.group(0).replace(",", "")) * 1.1, 6))
    except ValueError: return m.group(0)


def perturb(src, wb, mode):
    w, wv = openpyxl.load_workbook(src), openpyxl.load_workbook(src, data_only=True)
    bw = openpyxl.load_workbook(wb) if wb else None
    base = set(bw.sheetnames) if bw else set()
    for ws in w.worksheets:
        if ws.sheet_state != "visible": continue
        if mode == "drop":
            if ws.title not in base: ws.sheet_state = "hidden"
            continue
        for row in ws.iter_rows():
            for c in row:
                v = wv[ws.title][c.coordinate].value
                if v is None or isinstance(v, bool): continue
                if ws.title in base and bw[ws.title][c.coordinate].value == c.value: continue  # input cell
                if isinstance(v, (int, float)) and v: c.value = v * 1.1
                elif isinstance(v, str) and re.search(r"\d", v): c.value = re.sub(r"\d[\d,]*\.?\d*", _x11, v)
    if not any(s.sheet_state == "visible" for s in w.worksheets): w.worksheets[0].sheet_state = "visible"
    t = tempfile.mktemp(suffix=".xlsx"); w.save(t); return t


def control(af, wb, bad):
    w = openpyxl.load_workbook(wb); ws = w.create_sheet("Answer")
    for i, a in enumerate(af["answer"], 1):
        v = a["v"]; ws.cell(i, 1, a["label"])
        ws.cell(i, 2, v * 1.1 if bad and not af.get("neg") and isinstance(v, (int, float)) else v)
    if bad:
        for j, n in enumerate(af.get("neg") or [], len(af["answer"]) + 1): ws.cell(j, 2, n["v"])
    t = tempfile.mktemp(suffix=".xlsx"); w.save(t); return t


def _ref(cid, arm):
    d = glob.glob(f"{OUT}/{cid}_*")[0]
    for fx in (True, False):
        p = f"{d}/ref.{'fixed.' if fx else ''}{arm}.json"
        if os.path.exists(p) and os.path.getsize(p):
            r = json.load(open(p)); kinds = ""
            if fx:
                b = json.load(open(f"{d}/rubric.fixed.json")).get("fixes", [])
                kinds = ",".join(sorted({k for x in b for k in ("CD reference bug", "rubric ambiguity",
                                         "rubric over-specification") if k in x.get("bug", "")}))
            return r["verdict"], r["score"], fx, kinds, r.get("split_checks", 0)
    raise SystemExit(f"no ref verdict for {cid} {arm}")


def main_all(out):
    cids = [l.split("\t")[0] for l in open(f"{OUT}/S5.af22.tsv").read().splitlines()[1:] if l.strip()]
    rows = []
    for cid in cids:
        d, af, wb = case(cid)
        for arm in ("offp", "onx"):
            x = f"{DBG}/h30r2.{arm}.r1/S5__{os.path.basename(d)}/final.xlsx"
            g = zb.af_grade(af, x, wb); v = "PASS" if g["pass"] else "FAIL"
            rv, rs, fx, kinds, split = _ref(cid, arm); ok = v == rv
            lab = ("agree:fixed(" + kinds + ")" if fx else "agree") if ok else ("judge-noise" if split else "DISAGREE")
            rows.append([cid, arm, v, g["af_recall"], json.dumps(g["format"]), rv, rs,
                         "rubric.fixed" if fx else "rubric", int(ok), lab])
    hdr = "case arm af_verdict af_recall format ref_verdict ref_score ref_rubric agree label".split()
    with open(f"{out}/S5.agree.tsv", "w") as f:
        f.write("\t".join(hdr) + "\n" + "".join("\t".join(map(str, r)) + "\n" for r in rows))
    print(open(f"{out}/S5.agree.tsv").read(), end="")
    n, k = len(rows), sum(r[8] for r in rows); res = [r for r in rows if not r[8]]
    print(f"agree {k}/{n} ({k / n:.0%}); residual {len(res)} (judge-noise {sum(r[9] == 'judge-noise' for r in res)})")
    sys.exit(0 if all(r[9] != "DISAGREE" for r in rows) else 1)


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--out", default=OUT); ap.add_argument("--all", action="store_true")
    ap.add_argument("cids", nargs="*")
    a = ap.parse_args()
    if a.all: return main_all(a.out)
    cids = a.cids or NONDIRECT
    ref = {(r[0], r[1]): r[2] for r in (l.rstrip("\n").split("\t") for l in open(f"{OUT}/S5.ref.tsv")) if len(r) > 2}
    ag, pt, ok_p = [], [], True
    for cid in cids:
        d, af, wb = case(cid); npass = 0
        for arm in ("offp", "onx"):
            x = f"{DBG}/h30r2.{arm}.r1/S5__{os.path.basename(d)}/final.xlsx"
            g = zb.af_grade(af, x, wb); v = "PASS" if g["pass"] else "FAIL"
            ag.append([cid, arm, v, g["af_recall"], json.dumps(g["format"]), ref[(cid, arm)], int(v == ref[(cid, arm)])])
            if not g["pass"]: continue
            npass += 1
            for m in ("x1.1", "drop"):
                p = zb.af_grade(af, perturb(x, wb, m), wb)
                pt.append([cid, arm, m, "PASS" if p["pass"] else "FAIL", p["af_recall"], int(not p["pass"])])
        if not npass:
            for bad, m in ((False, "control:gold"), (True, "control:neg" if af.get("neg") else "control:x1.1")):
                p = zb.af_grade(af, control(af, wb, bad), wb)
                pt.append([cid, "-", m, "PASS" if p["pass"] else "FAIL", p["af_recall"], int(p["pass"] != bad)])
    ok_p = all(r[-1] for r in pt)
    for name, hdr, rows in (("S5.agree7.tsv", "case arm af_verdict af_recall format ref_verdict agree", ag),
                            ("S5.perturb7.tsv", "case arm mode verdict af_recall ok", pt)):
        with open(f"{a.out}/{name}", "w") as f:
            f.write("\t".join(hdr.split()) + "\n" + "".join("\t".join(map(str, r)) + "\n" for r in rows))
        print(f"== {a.out}/{name}"); print(open(f"{a.out}/{name}").read(), end="")
    n, k = len(ag), sum(r[-1] for r in ag)
    print(f"agree {k}/{n} ({k / n:.0%}); perturbation all FAIL (controls as expected): {ok_p}")
    sys.exit(0 if k / n >= 0.9 and ok_p else 1)


if __name__ == "__main__":
    main()

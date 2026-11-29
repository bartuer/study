#!/usr/bin/env python3
"""cdhard lane J (cluster plan 101 Phase J): CD questions that NEED A JOIN to resolve.
  build.py --corpus SUITE#ID WB CID   copy the CD workbook WB (path under shared-tests/data) to CID/files/,
                                      run bin2md --corpus, write meta.json (query VERBATIM from the CD suite json).
                                      Then read CID/files/schema.prg.json + case.prg.db and write CID/spec.json:
                                      [{"qid","jclass","sql"}]   (jclass J1..J5, see taxonomy.md "lane J")
  build.py --prep CID                 J.3 worker: CID from J3.cd.tsv / J3.mc.tsv -> --corpus or --mc into $J_OUT/CID
                                      (default /workspace/.h4/j24); copies j24/CID.spec.json there if committed.
  build.py CID [CID..]                judge each spec with join_gold._judge, join gate: the _row_* columns span
                                      >= 2 TABLES (sheets or files; >= 1 file).
  build.py --mc MCCASE CID            microcosmo e1224 source (plan 101 J.2b RANK.MC): no copy, bin2md artifacts are
                                      already in $MC_ROOT/MCCASE/files; meta.json points there (case_dir).  The
                                      question is AUTHORED: spec.json [{"qid","jclass","query","sql"}] -- its "query"
                                      overrides meta (one an analyst would ask that only the join answers).  Rows 1-200, id_anchor, Addresser
                                      pinning unchanged.  Writes case.json + gold.json, or prints DROP <why>.
Exit 0 iff every CID given was kept.  DATA = $CD_DATA or the main CD checkout (the worktree is sparse)."""
import inspect, json, os, shutil, subprocess, sys

HERE = os.environ.get("J_OUT", "/workspace/.h4/j24")       # built cases; cdhard cases/J is the CD-only original
LISTS = os.path.dirname(os.path.abspath(__file__))           # J3.cd.tsv, J3.mc.tsv, j24/<cid>.spec.json
AB = os.environ.get("ASKBENCH_HOME", "/workspace/cluster/.github/skills/askbench")
sys.path.insert(0, AB)
import join_gold as jg  # noqa: E402

MC_ROOT = os.environ.get("MC_ROOT", "/workspace/datasets/microcosmo/crossapp-cases-1224/cases")
DATA = os.environ.get("CD_DATA", "/workspace/datasets/CopilotDatasets/evaluation/excel-copilot/suites/shared-tests/data")
GATE = "if len(tables) < 2 or len(files) < 2:"
_src = inspect.getsource(jg._judge)
assert GATE in _src, "join_gold._judge changed: single_file gate not found"
_ns = dict(vars(jg))
exec(_src.replace("def _judge(", "def _judge_j(").replace(GATE, "if len(tables) < 2:"), _ns)
judge_j = _ns["_judge_j"]


def cd_query(cd_case, wb):
    suite, cid = cd_case.split("#")
    import glob
    for f in sorted(glob.glob(os.path.join(DATA, "..", "test", suite, "**", "*.json"), recursive=True)):
        try:
            d = json.load(open(f))
        except Exception:
            continue
        d = d.get("tests", []) if isinstance(d, dict) else d
        for i, c in enumerate(d if isinstance(d, list) else []):
            p = (c.get("properties") or {}) if isinstance(c, dict) else {}
            if str(c.get("id", i)) == cid and p.get("workbook") == wb:
                return p.get("query", "")
    raise SystemExit("cd case not found: %s %s" % (cd_case, wb))


def corpus(cd_case, wb, cid):
    d = os.path.join(HERE, cid); fdir = os.path.join(d, "files"); os.makedirs(fdir, exist_ok=True)
    name = os.path.basename(wb)
    shutil.copyfile(os.path.join(DATA, wb), os.path.join(fdir, name))
    subprocess.run(["bin2md", "--corpus", "."], cwd=fdir, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    json.dump({"case_id": cid, "query": cd_query(cd_case, wb), "cd_case": cd_case, "wb": wb, "lane": "J",
               "files": [{"filename": name, "name": name, "role": "starting material"}]},
              open(os.path.join(d, "meta.json"), "w"), indent=1)
    print("corpus %s -> %s (write %s/spec.json next)" % (cd_case, fdir, cid))


def mc(mccase, cid):
    d = os.path.join(HERE, cid); os.makedirs(d, exist_ok=True)
    src = os.path.join(MC_ROOT, mccase)
    meta = json.load(open(os.path.join(src, "meta.json")))
    json.dump({"case_id": cid, "query": "", "mc_case": mccase, "case_dir": src, "lane": "J", "source": "microcosmo",
               "files": meta.get("files", [])}, open(os.path.join(d, "meta.json"), "w"), indent=1)
    print("mc %s -> %s/files (write %s/spec.json with an authored query next)" % (mccase, src, cid))


def judge(cid):
    d = os.path.join(HERE, cid)
    m = json.load(open(os.path.join(d, "meta.json"))); s = json.load(open(os.path.join(d, "spec.json")))[0]
    fdir = os.path.join(m["case_dir"], "files") if m.get("case_dir") else os.path.join(d, "files")
    if s.get("query"):
        m["query"] = s["query"]
    addr = jg.Addresser(fdir, jg.load_schema(fdir))
    g, why, err = judge_j({"sql": s["sql"], "query": m["query"]}, os.path.join(fdir, "case.prg.db"), addr, [])
    if g is None:
        print("DROP %s %s %s" % (cid, why, err)); return False
    gold = [{"qid": s["qid"], "query": m["query"], "why": "lane J %s: rows joined across %d tables" % (s["jclass"], len(g["tables"])),
             "sql": g["sql"], "files": g["files"], "tables": g["tables"], "rows": g["rows"], "addr": g["addr"]}]
    case = {"case": cid, "cd_case": m.get("cd_case"), "mc_case": m.get("mc_case"), "case_dir": m.get("case_dir", d), "lane": "J", "class": s["jclass"], "qid": s["qid"], "query": m["query"],
            "sql": g["sql"], "files": g["files"], "tables": g["tables"], "rows": g["rows"], "cells": len(g["addr"])}
    json.dump(gold, open(os.path.join(d, "gold.json"), "w"), indent=1)
    json.dump(case, open(os.path.join(d, "case.json"), "w"), indent=1)
    print("OK   %s %s rows=%d cells=%d tables=%s" % (cid, s["jclass"], g["rows"], len(g["addr"]), "|".join(g["tables"])))
    return True


def prep(cid):
    """plan 101 J.3 worker step 1: look CID up in J3.{cd,mc}.tsv and run --corpus / --mc; seed spec.json from j24/."""
    import csv
    for src in ("cd", "mc"):
        for r in csv.DictReader(open(os.path.join(LISTS, "J3.%s.tsv" % src)), delimiter="\t"):
            if r["cid"] == cid:
                corpus("%s#%s" % (r["suite"], r["id"]), r["xlsx"], cid) if src == "cd" else mc(r["case"], cid)
                sp = os.path.join(LISTS, "j24", cid + ".spec.json")
                if os.path.exists(sp):
                    shutil.copyfile(sp, os.path.join(HERE, cid, "spec.json"))
                return
    raise SystemExit("cid not in J3 lists: " + cid)


def main(a):
    if a[:1] == ["--corpus"] and len(a) == 4:
        corpus(*a[1:]); return 0
    if a[:1] == ["--prep"] and len(a) == 2:
        prep(a[1]); return 0
    if a[:1] == ["--mc"] and len(a) == 3:
        mc(*a[1:]); return 0
    if not a or a[0].startswith("-"):
        print(__doc__); return 2
    return 0 if all([judge(c) for c in a]) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

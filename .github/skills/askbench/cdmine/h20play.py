#!/usr/bin/env python3
"""h20play.py -- plan 112 B.1/C.1: lay split CD cases (cdsplit.py output) as an h4 suite in the h30c shape.

usage: h20play.py [--keep H30C_ID,...] OUT_SUITE_DIR SPLIT_DIR [SPLIT_DIR ...]
  --keep: h30c tests copied unchanged first (C.2: S1 CIH-04/07 + S4 p54 x3 controls), with their cases/ and files/.
  SPLIT_DIR = cdsplit.py out dir (<case>/{files/,split.json,<target>.xlsx}); its basename is the case name.
  Writes OUT/{<basename OUT>.json, cases/S5/<c>/{case.json,gold.json,gold.af.json}, files/j20/<c>/files/}:
  case_dir ./files/j20/<c>, files = [target xlsx, split files...], query rewritten by rule 7 (QUERY_REWRITE,
  then a generic drop of 'X tab' / Table[Col] refs for the split sheet names), gold copied unchanged.
  The suite test is the h30c test with query/workbook/groundingFiles swapped.  0 model calls.
  Exit 1 if a rewritten query still names a split sheet as a tab or holds a Table[Col] ref.
usage: h20play.py --grade SUITE_DIR ITER [ITER ...]   (B.2: AF-grade an h4-wide run, 0 model calls)
  For each ledger row of <eval>/<ITER>/shard.*/ledger.jsonl: cihc-bench.py --cases-from SUITE_DIR --grade on the
  <eval>/<set>.debug/<tag>.<arm>.r<n>/<case>/final.xlsx dump (FAIL rows; PASS rows are not dumped -> the bench's
  own AF verdict/recall is kept, src=ledger).  Writes <eval>/<ITER>/af_grade.jsonl, one row per ledger row.
"""
import copy, json, os, re, shutil, sys

H30C = os.environ.get("H30C", "/workspace/datasets/CopilotDatasets/evaluation/excel-copilot/suites/"
                      "shared-tests/test/h30c")

# rule 7: per-case exact rewrites (drop tab names and Table[Col] refs, every other word kept)
QUERY_REWRITE = {
    "cd16_manufacturing-bench_144": [
        ("from the Inspections tab", "from the inspection records"),
        ("on Inspections[Defect_Rate_Pct]", "on the inspection Defect_Rate_Pct"),
    ],
    "cd10_itbench_133": [
        ("Use the Applications, Application_Departments, Departments, Monthly_Usage, and Assumptions tabs",
         "Use the application, application-department, department and monthly usage records and the Assumptions tab"),
        ("Use the Application_Departments tab as the application-to-department mapping table and the Departments tab "
         "for headcount", "Use the application-department records as the application-to-department mapping table "
         "and the department records for headcount"),
    ],
    "cd03_biz-ops-bench_38": [
        ("Using the Site Directory, Expense Actuals, Contact Volume, and Operational Metrics tabs",
         "Using the site directory, expense actuals, contact volume, and operational metrics records"),
    ],
    "cd04_biz-ops-bench_37": [
        ("Using the Site Directory, Expense Actuals, Expense Budget, and Contact Volume tabs",
         "Using the site directory, expense actuals, expense budget, and contact volume records"),
    ],
    "cd05_office-retail-bench_78": [
        ("Using the Mystery_Shop, Customer_Survey, Complaint_Log, Store_Master, and Assumptions tables",
         "Using the mystery shop, customer survey, complaint log and store master records and the Assumptions table"),
    ],
    "cd06_finbench-ext_649": [
        ("Using the existing CapitalPolicy, QuarterlyOperatingModel, MarketExecutionData, EquityDilutionSchedule, "
         "and DebtServiceSchedule worksheets", "Using the existing CapitalPolicy worksheet and the quarterly operating "
         "model, market execution data, equity dilution schedule, and debt service schedule records"),
        ("Do not modify the source worksheets.", "Do not modify the CapitalPolicy worksheet."),
        ("from QuarterlyOperatingModel", "from the quarterly operating model"),
        ("from EquityDilutionSchedule", "from the equity dilution schedule"),
        ("from MarketExecutionData", "from the market execution data"),
        ("in DebtServiceSchedule", "in the debt service schedule"),
    ],
    "cd12_consulting-bench_153": [
        ("Using the KPI Master and Monthly KPI Actuals sheets", "Using the KPI master and monthly KPI actuals records"),
        ("where KPI Master", "where the KPI master record"),
    ],
    "cd13_consulting-bench_157": [
        ("Using the Dashboard Performance Summary, Strategic KPI Drilldown, and Action Roadmap sheets",
         "Using the dashboard performance summary, strategic KPI drilldown, and action roadmap records"),
        ("from Strategic KPI Drilldown where available or Action Roadmap where",
         "from the strategic KPI drilldown where available or the action roadmap where"),
        ("from the Action Roadmap by", "from the action roadmap by"),
    ],
    "cd18_supply-chain-bench_127": [
        ("Using the Shipments, Claims, Carriers and Assumptions tables",
         "Using the shipment, claim and carrier records and the Assumptions table"),
        ("from the Carriers table", "from the carrier records"),
    ],
    "cd19_supply-chain-bench_128": [
        ("Using the Shipments, Claims and Assumptions tables (and Carriers for the carrier name)",
         "Using the shipment and claim records and the Assumptions table (and the carrier records for the carrier "
         "name)"),
    ],
    "cd21_office-retail-bench_76": [
        ("Using the Mystery_Shop, Customer_Survey, and Complaint_Log tables",
         "Using the mystery shop, customer survey, and complaint log records"),
        ("(AVERAGEIFS on Mystery_Shop)", "(AVERAGEIFS on the mystery shop records)"),
        ("(AVERAGEIFS on Customer_Survey)", "(AVERAGEIFS on the customer survey records)"),
        ("(COUNTIFS on Complaint_Log)", "(COUNTIFS on the complaint log records)"),
    ],
    "cd23_biz-ops-bench_110": [
        ("from ResourceDemand", "from the resource demand records"),
        ("on ProjectMaster Status", "on the project master Status"),
        ("from ResourceCapacity", "from the resource capacity records"),
    ],
    "cd24_manufacturing-bench_174": [
        ("Using Count_Records (joined to SKU_Master and Location_Master)",
         "Using the count records (joined to the SKU master and location master records)"),
    ],
    "cd25_healthcare-bench_229": [
        ("from the Staffing_Log as a baseline", "from the staffing log as a baseline"),
        ("in the Unit_Month_FTE table", "in the unit month FTE records"),
        ("across all Staffing_Log rows", "across all staffing log rows"),
        ("from the Units table", "from the unit records"),
    ],
    "cd27_finance_103": [
        ("from the 'Peoples Baseload Sale' and 'Transport' sheets", "from the Peoples baseload sale and transport records"),
        ("from the 'PERC' sheet", "from the records for PERC"),
    ],
}


def rewrite(case, query, sheets, keep):
    q = query
    bad = []
    for a, b in QUERY_REWRITE.get(case, []):
        if a not in q:
            bad.append("rewrite-miss:" + a[:40])
        q = q.replace(a, b)
    for s in sheets:
        if s in keep:
            continue
        e = re.escape(s)
        if re.search(r"\b%s'?\s+(tab|table|sheet|worksheet)s?\b" % e, q) or re.search(r"\b%s\[" % e, q) or \
                re.search(r"\b(from|on|in)\s+(the\s+)?'?%s\b(?!_)" % e, q):
            bad.append(s)
    return q, bad


def lay(out, sd):
    c = os.path.basename(os.path.normpath(sd))
    src = os.path.join(H30C, "cases", "S5", c)
    cj = json.load(open(os.path.join(src, "case.json")))
    sp = json.load(open(os.path.join(sd, "split.json")))
    tgt = cj["files"][0]
    split_files = sorted(os.listdir(os.path.join(sd, "files")))
    fdir = os.path.join(out, "files", "j20", c, "files")
    if os.path.isdir(fdir):
        shutil.rmtree(fdir)
    os.makedirs(fdir)
    for f in split_files:
        shutil.copy2(os.path.join(sd, "files", f), fdir)
    shutil.copy2(os.path.join(sd, tgt), fdir)
    sheets = sorted({f["sheet"] for f in sp["files"]})
    keep = set(sp.get("target_sheets") or [])  # split sheets never stay in the target
    q, bad = rewrite(c, cj["query"], sheets, keep)
    nc = dict(cj, query=q, case_dir="./files/j20/%s" % c, files=[tgt] + split_files, phase=PHASE)
    cd = os.path.join(out, "cases", "S5", c)
    os.makedirs(cd, exist_ok=True)
    json.dump(nc, open(os.path.join(cd, "case.json"), "w"), indent=1)
    for g in ("gold.json", "gold.af.json"):
        if os.path.exists(os.path.join(src, g)):
            shutil.copy2(os.path.join(src, g), cd)
    t = None
    for x in json.load(open(os.path.join(H30C, "h30c.json")))["tests"]:
        if x["id"] == "S5.%s.q1" % c:
            t = copy.deepcopy(x)
    if t is None:
        raise SystemExit("h20play: no h30c test for %s" % c)
    p = t["properties"]
    p["query"] = q
    p["workbook"] = "./files/j20/%s/files/%s" % (c, tgt)
    p["groundingFiles"] = list(split_files)
    print("LAY %s: %d split files + %s; query %s" % (c, len(split_files), tgt,
                                                    "REWRITTEN" if q != cj["query"] else "UNCHANGED"))
    for s in bad:
        print("  BAD %s: %r (split sheet still named, or rewrite did not match)" % (c, s))
    return t, bad


PHASE = os.environ.get("H20_PHASE", "112/C")


def keep_h30c(out, ids):
    """--keep: copy h30c tests (S1/S4 controls) unchanged with their cases/<S>/<c> dir and files/<root> tree."""
    src = {x["id"]: x for x in json.load(open(os.path.join(H30C, "h30c.json")))["tests"]}
    tests = []
    for i in ids:
        t = copy.deepcopy(src[i])
        s, c = i.split(".")[0], i.split(".")[1]
        d = os.path.join(out, "cases", s, c)
        if os.path.isdir(d):
            shutil.rmtree(d)
        shutil.copytree(os.path.join(H30C, "cases", s, c), d)
        root = t["properties"]["workbook"].split("/")[2]  # ./files/<root>/...
        fd = os.path.join(out, "files", root)
        if not os.path.isdir(fd):
            shutil.copytree(os.path.join(H30C, "files", root), fd)
        if not os.path.exists(os.path.join(out, t["properties"]["workbook"])):
            raise SystemExit("h20play: keep %s: workbook %s missing" % (i, t["properties"]["workbook"]))
        print("KEEP %s (files/%s)" % (i, root))
        tests.append(t)
    return tests


EVAL = os.environ.get("ASKBENCH_EVAL", "/workspace/askbench-eval")
CIHC = os.environ.get("CIHC_BENCH", "/workspace/OfficeAgent/agents/excel-agent/eval/cihc/cihc-bench.py")


def grade(suite, iters):
    import glob, subprocess
    for it in iters:
        st, rest = it.split(".", 1)  # h20p.h112p.off.r1 -> debug h20p.debug/h112p.off.r1
        out = []
        for lf in sorted(glob.glob(os.path.join(EVAL, it, "shard.*", "ledger.jsonl"))):
            for ln in open(lf):
                r = json.loads(ln)
                x = os.path.join(EVAL, st + ".debug", rest, r["case"].replace("/", "__"), "final.xlsx")
                row = {"iter": it, "case": r["case"], "arm": r.get("arm"), "ledger_verdict": r.get("verdict"),
                       "ledger_recall": r.get("recall")}
                if os.path.exists(x):
                    p = subprocess.run([sys.executable, CIHC, "--cases-from", suite, "--grade", r["case"], x],
                                       capture_output=True, text=True)
                    g = json.loads(p.stdout.strip().splitlines()[-1])["grade"]
                    af = g.get("af") or {}
                    row.update(src="regrade", af_grade={"pass": af.get("pass"), "af_recall": af.get("af_recall"),
                                                        "format": af.get("format"), "miss": af.get("miss", [])[:8]})
                else:
                    row.update(src="ledger", af_grade={"pass": r.get("verdict") == "PASS",
                                                       "af_recall": r.get("recall")})
                out.append(row)
                print("%s %s %s af_pass=%s recall=%s (%s)" % (it, r["case"], r.get("verdict"), row["af_grade"]["pass"],
                                                            row["af_grade"]["af_recall"], row["src"]))
        with open(os.path.join(EVAL, it, "af_grade.jsonl"), "w") as f:
            for row in out:
                f.write(json.dumps(row) + "\n")
    return 0


def main():
    if len(sys.argv) > 3 and sys.argv[1] == "--grade":
        return grade(sys.argv[2], sys.argv[3:])
    if len(sys.argv) < 3:
        print(__doc__)
        return 2
    args = sys.argv[1:]
    ids = []
    if args[0] == "--keep":
        ids, args = args[1].split(","), args[2:]
    out = args[0]
    os.makedirs(out, exist_ok=True)
    tests, bad = keep_h30c(out, ids), []
    for sd in args[1:]:
        t, b = lay(out, sd)
        tests.append(t)
        bad += b
    name = os.path.basename(os.path.normpath(out))
    json.dump({"tags": ["cihc-24", "cihc", name], "tests": tests},
              open(os.path.join(out, name + ".json"), "w"), indent=1)
    print("SUITE %s: %d tests -> %s.json" % (out, len(tests), name))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())

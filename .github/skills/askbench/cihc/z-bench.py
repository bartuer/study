#!/usr/bin/env python3
"""z-bench.py ARM REPEAT [--only ID,..] [--set cihc|stream82] -- plan 79 Z.1: one pairwise leg per CIHC case.

ARM off = CtxCore flight OFF, WSERVER_CTX=plain (the pane sees only the open workbook).
ARM on  = CtxCore flight ON,  WSERVER_CTX=prg, pointer -> the case's corpus dir.
Drives the UNCHANGED ssg-sim wserver leg (wserver_leg.run_leg, plan 51 Y3 / ssg 265),
one case at a time (the ctxcore pointer is one-per-aserver), then grades final.xlsx
with the existing graders: CIH graders/grade_case.py (S1/S2/S3) and askbench
officejs-check.py (gold A1 addrs, sheet ctxcore); S4 + S2 also get value recall over
the gold addr[] values (pdf/csv addrs carry no A1).  No new grader (plan 79 Decisions).
Appends one JSON line per case to $Z_OUT/<arm>-r<repeat>.jsonl; skips ids already there.

82 D.1: ARM onx = lane on (officeagent-on :6030, its own pointer) + the OA cihc-bench --invoke ctxcore
prefix (ssg pair_bench ARMS onx); runs beside an `off` process on the same box (separate lanes).
--set stream82 = askbench/stream82/cases.jsonl (82 A.2): CD prompt = suite properties.query over a
corpus holding the input workbook only; S3-derived = a list-every prompt over the csv folder.  Grade =
stream82/score.py rows_measure (gold SQL rows found in final.xlsx).  --ledger EVDIR also writes
EVDIR/stream82.<arm>.r<N>/shard.<box>/ledger.jsonl (+ meta.json) for debug-collect.py.
"""
import argparse, glob, json, os, re, shutil, subprocess, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
AB = HERE.parent
CIH = Path("/workspace/datasets/Context_Intelligence_Harness_Eval_Set_-_10_Cases")
SSG = Path(os.environ.get("SSG_SIM", "/workspace/ssg_agent/.github/skills/ssg-sim"))
OUT = Path(os.environ.get("Z_OUT", "/workspace/.cihc79"))
sys.path.insert(0, str(SSG))
import wserver_leg  # noqa: E402
import openpyxl  # noqa: E402


def corpus_copy(case_id, files):
    """CIH inputs/ holds all 10 cases: give the pointer a folder with this case's files only."""
    d = OUT / "corpus" / case_id
    shutil.rmtree(d, ignore_errors=True); d.mkdir(parents=True)
    for f in files:
        shutil.copy2(f, d / Path(f).name)
    return d


# CIHC_CASES = a case tree S1..S4/<id>/{case,gold}.json.  Default: this dir.  Central store (92/h4.28):
# CD users/cih/cihc-28 .../test/h4-28/cases -- its paths are "./files/..." relative to the suite root.
CASES = Path(os.environ.get("CIHC_CASES", str(HERE)))


def rp(p):  # "./x" -> suite root (CASES.parent) / x; absolute paths unchanged
    return str(CASES.parent / p[2:]) if isinstance(p, str) and p.startswith("./") else p


def cases():
    out = []
    for cj in sorted(glob.glob(str(CASES / "S[1-4]/*/case.json"))):
        d = Path(cj).parent; s = d.parent.name; c = json.load(open(cj)); g = json.load(open(d / "gold.json"))
        if d.name.startswith("p54-"):
            continue  # p54 formula/value gold: graded by OA cihc-bench (ctxcore54), not z-bench
        for k_ in ("case_dir",):
            if k_ in c: c[k_] = rp(c[k_])
        if isinstance(c.get("inputs"), list): c["inputs"] = [rp(f) for f in c["inputs"]]
        elif isinstance(c.get("inputs"), dict): c["inputs"] = {k_: [rp(f) for f in v] for k_, v in c["inputs"].items()}
        if isinstance(g, dict) and "ground_truth" in g: g["ground_truth"] = rp(g["ground_truth"])
        k = {"scen": s, "id": d.name, "dir": str(d)}
        if s == "S1":
            q = c["questions"][0]  # CIH-07: turn1 (run_leg is one turn; BoL stays restricted)
            k["query"] = q["query"]; k["phase"] = q.get("phase", "final")
            if isinstance(c["inputs"], dict):  # CIH native
                nat = [f for f in c["inputs"]["nativeContext"] if "Restricted" not in f]
                corp = corpus_copy(d.name, nat)
                wb = {"CIH-04": "CIH-04-Claims-Report-Template.xlsx",
                      "CIH-07": "CIH-07-Inbound-Containers.xlsx"}[d.name]
                k["workbook"] = str(corp / wb); k["corpus"] = str(corp)
                k["gt"] = g["ground_truth"]
            else:
                k["workbook"] = str(Path(c["case_dir"]) / "files" / q["workbook"])
                k["corpus"] = str(Path(c["case_dir"]) / "files")
                k["gt"] = str(d / "gold.json")
        elif s == "S2":
            k["query"] = c["prompt"]; k["phase"] = "final"; k["workbook"] = None
            k["corpus"] = str(Path(c["case_dir"]) / "files")
            gt = OUT / "gt" / f"{d.name}.json"; gt.parent.mkdir(parents=True, exist_ok=True)
            gt.write_text(json.dumps(c["ground_truth"])); k["gt"] = str(gt)
            k["addr"] = [a for f in g for a in f.get("addr") or []]
            k["join_files"] = sorted({Path(p).name for p in c["inputs"]})
        elif s == "S3":
            k["query"] = c["turns"][0]["query"]; k["phase"] = "final"; k["workbook"] = None
            k["corpus"] = str(Path(c["inputs"][0]).parent); k["gt"] = str(d / "gold.json")
            k["corpus_file"] = Path(c["inputs"][0]).name
        else:  # S4
            k["query"] = c["query"]; k["phase"] = None
            files = Path(c["case_dir"]) / "files"
            xl = [f for f in c["files"] if f.lower().endswith(".xlsx")]
            k["workbook"] = str(files / xl[0]) if xl else None
            k["corpus"] = str(files)
            k["addr"] = [a for f in g for a in f.get("addr") or []]
            k["join_files"] = c["files"]
            if s == "S5" and (d / "gold.af.json").is_file():
                k["af"] = json.load(open(d / "gold.af.json"))  # cluster 109 B.2 answer-first gold
        out.append(k)
    return out


CD = Path("/workspace/datasets/CopilotDatasets/evaluation/excel-copilot/suites/shared-tests/test")
S82 = AB / "stream82"
INVOKE = "Use ctxcore (ASK, then WRITE) to answer from the attached files. "  # OA cihc-bench.py:51
S82_PROMPT = {  # derived S3 cases (cases.jsonl src "derived: list every ... into a new sheet")
    "s3-3508": "In {f}, list every Texas (TX) HAIL claim with accident year 2023 -- every column -- "
               "into a new sheet named Claims.",
    "s3-7371": "In {f}, list every 10-minute interval for asset WTG-12 -- every column -- into a new "
               "sheet named WTG12.",
}


def cases_s82(arm):
    """corpus copies per arm: an off and an onx process run side by side on one box."""
    out = []
    for c in map(json.loads, open(S82 / "cases.jsonl")):
        k = {"scen": "S82", "id": c["id"], "s82": c}
        if c.get("xlsx"):
            fn = re.search(r"([\w-]+(?:/[\w.-]+)+\.json)#(\d+)", c["src"])
            tests = json.load(open(CD / fn.group(1)))["tests"]
            t = next(t for t in tests if str(t["id"]) == fn.group(2))
            k["query"] = t["properties"]["query"]
            corp = corpus_copy(f"{arm}/{c['id']}", [c["xlsx"]])
            k["workbook"] = str(corp / Path(c["xlsx"]).name); k["corpus"] = str(corp)
        else:
            k["query"] = S82_PROMPT[c["id"]].format(f=Path(c["csv"]).name)
            k["workbook"] = None; k["corpus"] = str(corpus_copy(f"{arm}/{c['id']}", [c["csv"]]))
        out.append(k)
    return out


def cell_texts(xlsx):
    wb = openpyxl.load_workbook(xlsx, data_only=False)
    out = {}
    for ws in wb.worksheets:
        out[ws.title] = [[("" if v is None else str(v)) for v in row] for row in ws.iter_rows(values_only=True)]
    return out


def norm_num(s):
    s = str(s).strip().replace(",", "").replace("$", "")
    try:
        f = float(s)
        return [str(int(f))] if f == int(f) else [str(f), f"{f:.2f}", f"{f:.1f}"]
    except ValueError:
        return [s]


def hidden_sheets(xlsx):
    """cluster 109 (user 2026-10-19f "data in hidden sheet does not count"): titles of hidden/veryHidden sheets."""
    return {ws.title for ws in openpyxl.load_workbook(xlsx, read_only=True).worksheets if ws.sheet_state != "visible"}


def _num(v):
    try:
        return float(str(v).strip().replace(",", "").replace("$", ""))
    except (TypeError, ValueError):
        return None

_PROV = re.compile(r"\.(xlsx|xlsm|xls|csv|tsv|pdf|txt|md)[^|]*![A-Z]+\d+|\.prg\.md:\d+", re.I)
_NUM_IN_TXT = re.compile(r"(?<![\w.])-?\d[\d,]*(?:\.\d+)?(?![\w.])")


def af_grade(af, xlsx, workbook):
    """cluster 109 B.2 answer-first gold (gold.af.json): tier 1 = asked answer values over VISIBLE new/changed
    cells (numbers within 0.5% rel, percent x100 variant; text case-free); tier 2 = format items the query names
    (sheet, headers, live formulas).  PASS = recall >= 0.9 AND every non-null format item = 1.  0 model calls."""
    import openpyxl
    wf = openpyxl.load_workbook(xlsx, data_only=False); wv = openpyxl.load_workbook(xlsx, data_only=True)
    base = {}
    if workbook and Path(workbook).is_file():
        for ws in openpyxl.load_workbook(workbook, data_only=False).worksheets:
            base[ws.title] = {c.coordinate: c.value for r in ws.iter_rows() for c in r if c.value is not None}
    cells = []  # (sheet, value, is_formula) of visible new/changed cells
    for ws in wf.worksheets:
        if ws.sheet_state != "visible":
            continue
        old = base.get(ws.title)
        for r in ws.iter_rows():
            prov = any(isinstance(c.value, str) and _PROV.search(c.value) for c in r)
            for c in r:
                if c.value is None or (old is not None and old.get(c.coordinate) == c.value):
                    continue
                f = (isinstance(c.value, str) and c.value.startswith("=")) or type(c.value).__name__ in ("ArrayFormula", "DataTableFormula")  # 109 H.1
                if prov and not f:
                    continue  # 109 D.1: source-dump row (provenance tag) constants are evidence, not an answer; 109 H.3: live formulas on that row are computed answers (cd39 h109c2 M3:O5)
                v = wv[ws.title][c.coordinate].value if f else c.value
                if v is not None:
                    cells.append((ws.title, v, f))
    nums = [(_num(v), f, sh) for sh, v, f in cells if _num(v) is not None]
    txt = [(str(v).strip().lower(), sh) for sh, v, f in cells if isinstance(v, str)]
    nums += [(float(m.replace(",", "")), False, sh) for sh, v, f in cells if isinstance(v, str) and _num(v) is None
             for m in _NUM_IN_TXT.findall(v)]  # 109 D.1: 'QUICK-Stop: 28' carries the count in text

    # 109 W.B.2: bigtable finals carry ~10^4 new numbers; at 0.5% x {x, /100, x100, -x} a x1.1-perturbed final still
    # hits >90% of gold values by chance.  gold "strict": 1 -> rel tol 1e-4 and only {x, -x} (sums are exact aggregates).
    strict = bool(af.get("strict")); tol = 1e-4 if strict else 0.005

    def hit(want):
        w = _num(want)
        if w is None:
            w = str(want).strip().lower()
            return next(((sh, False) for t, sh in txt if t == w or w in t), None)
        for x, f, sh in nums:
            for cand in ((x, -x) if strict else (x, x / 100, x * 100, -x)):  # sign convention (signed vs magnitude) is format, not answer
                if abs(cand - w) <= max(1e-9, tol * abs(w)):
                    return sh, f
        return None
    hits = [hit(a["v"]) for a in g_answer(af)]
    rec = round(sum(h is not None for h in hits) / len(hits), 3) if hits else None
    neg = sum(hit(n["v"]) is not None for n in af.get("neg") or [])  # 109 D.1: values the answer must NOT present
    fmt, spec = {}, af.get("format") or {}
    names = {ws.title.strip().lower(): ws.title for ws in wf.worksheets if ws.sheet_state == "visible"}
    if spec.get("sheet"):
        fmt["sheet"] = int(spec["sheet"].strip().lower() in names)
    if spec.get("headers"):
        on = names.get((spec.get("sheet") or "").strip().lower())
        pool = [t for t, sh in txt if on is None or sh == on]
        fmt["headers"] = int(all(any(all(k in t for k in ks) for t in pool) for ks in spec["headers"]))
    if spec.get("formulas"):
        nh = [h for h, a in zip(hits, g_answer(af)) if h is not None and _num(a["v"]) is not None]
        fmt["formulas"] = int(bool(nh) and sum(f for _, f in nh) / len(nh) >= 0.5)
    ok = rec is not None and rec >= 0.9 and all(fmt.values()) and not neg
    miss = [f'{a.get("label", "")}={a["v"]}' for h, a in zip(hits, g_answer(af)) if h is None][:20]  # 109 H.1: FAIL cause
    return {"af_recall": rec, "format": fmt, "pass": ok, "miss": miss} | ({"neg": neg} if af.get("neg") else {})


def g_answer(af):
    return af.get("answer") or []


def value_recall(addrs, sheets, join_files):
    """Gold addr[] values found in the final workbook (any NEW sheet cell), per join file."""
    cells = set()
    for name, grid in sheets.items():
        for row in grid:
            for v in row:
                if v:
                    cells.update(norm_num(v)); cells.add(v.strip())
    hit, per = 0, {f: [0, 0] for f in join_files}
    seen = set()
    for a in addrs:
        key = (a.get("file"), a.get("sheet"), a.get("a"), a.get("tbl"), a.get("r"), a.get("c"))
        if key in seen:
            continue
        seen.add(key)
        ok = any(x in cells for x in norm_num(a.get("v", "")))
        hit += ok
        if a.get("file") in per:
            per[a["file"]][0] += ok; per[a["file"]][1] += 1
    n = len(seen)
    return (round(hit / n, 3) if n else None), {f: (round(h / t, 3) if t else None) for f, (h, t) in per.items()}


def officejs_check(case, xlsx_sheets):
    """askbench officejs-check.py + officejs-check-run.js on the ctxcore sheet grid."""
    gold = Path(case["dir"]) / "gold.json"
    wbname = Path(case["workbook"]).name if case.get("workbook") else None
    body = subprocess.run([sys.executable, str(AB / "officejs-check.py"), str(gold)]
                          + (["--workbook", wbname] if wbname else []), capture_output=True, text=True).stdout
    if "const GOLD = []" in body:
        return None  # no A1 gold addr (pdf / csv only)
    tmp = OUT / "ojs"; tmp.mkdir(parents=True, exist_ok=True)
    (tmp / "chk.js").write_text(body)
    (tmp / "mock.json").write_text(json.dumps({"sheet": "ctxcore", "grid": xlsx_sheets.get("ctxcore", [])}))
    r = subprocess.run(["node", str(AB / "officejs-check-run.js"), str(tmp / "chk.js"), str(tmp / "mock.json")],
                       capture_output=True, text=True)
    try:
        j = json.loads(r.stdout)
    except ValueError:
        return {"passed": False, "error": r.stderr[-200:]}
    if "ctxcore" not in xlsx_sheets:
        j["why"] = "no sheet ctxcore"
    c, i = len(j.get("correct") or []), len(j.get("incorrect") or [])
    return {"passed": j.get("passed"), "recall": round(c / (c + i), 3) if c + i else None}


def grade_cih(gt, phase, xlsx):
    p = subprocess.run([sys.executable, str(CIH / "graders/grade_case.py"), "--ground-truth", gt,
                        "--phase", phase, "--artifact", f"primary={xlsx}"], capture_output=True, text=True)
    try:
        j = json.loads(p.stdout)
    except ValueError:
        return {"passed": False, "error": p.stderr.strip()[-200:]}
    return {"passed": bool(j.get("passed")), "checks": f"{j.get('passedChecks')}/{j.get('totalChecks')}",
            "fail": [r["message"][:160] for r in j.get("results", []) if not r.get("passed")][:3]}


TOK_RE = re.compile(r'"inputTokens":(\d+),"outputTokens":(\d+),"totalTokens":(\d+)')


def tokens(traffic, stem):
    tin = tout = 0; convs = 0
    for log in glob.glob(str(traffic / "traces" / stem / "aserver" / "*" / "**" / "officeagent.log"), recursive=True):
        found = TOK_RE.findall(Path(log).read_text(errors="replace"))
        if found:
            convs += 1
            tin += sum(int(a) for a, _, _ in found); tout += sum(int(b) for _, b, _ in found)
    return {"in": tin, "out": tout, "convs": convs} if convs else None


def prg_calls(traffic, stem):
    """prg-ask.sh bash calls in the aserver events (wserver ctx_ok does not count them):
    {calls, ok} -- ok = exit 0 and no jq/compile error in the result."""
    calls = ok = 0
    for ev in glob.glob(str(traffic / "traces" / stem / "aserver" / "*" / "events.jsonl")):
        pend = set()
        for line in open(ev, errors="replace"):
            try:
                j = json.loads(line)
            except ValueError:
                continue
            d = j.get("data") or {}
            if j.get("type") == "tool.execution_start" and "prg-ask.sh" in json.dumps(d.get("arguments") or {}):
                pend.add(d.get("toolCallId")); calls += 1
            elif j.get("type") == "tool.execution_complete" and d.get("toolCallId") in pend:
                txt = json.dumps(d.get("result") or {})
                ok += bool(d.get("success")) and "compile error" not in txt and "exit code 0" in txt
    return {"calls": calls, "ok": ok}


def grade_s82(case, rec):
    sys.path.insert(0, str(S82)); import score  # noqa: E402
    c = case["s82"]; x = rec.get("final_xlsx")
    m = score.rows_measure(c, x, c.get("xlsx"))
    m["pass"] = m["rows_written"] == c["rows_total"]
    return m


def grade(case, rec):
    if case["scen"] == "S82":
        return grade_s82(case, rec)
    g = {"pass": False}
    x = rec.get("final_xlsx")
    if not x or not Path(x).is_file():
        g["why"] = rec.get("error") or rec.get("save_error") or "no final xlsx"
        return g
    sheets = cell_texts(x)
    g["sheets"] = list(sheets)
    if case["scen"] in ("S1", "S2", "S3"):
        g["cih"] = grade_cih(case["gt"], case["phase"], x)
        g["pass"] = g["cih"]["passed"]
    if case["scen"] == "S3":
        # strict CIH keys rows by gold ids (row_count..) the prompt never names; also score the
        # gold row Values order-free in sheet Answer (thousands separators stripped) + file cited
        chk = json.load(open(case["gt"]))["phases"]["final"]["artifacts"]["primary"]["checks"][0]
        grid = sheets.get("Answer", [])
        cells = {x for r in grid for v in r if v for x in norm_num(v) + [v.strip()]}
        want = [v["Value"]["equals"] if isinstance(v["Value"], dict) else v["Value"] for v in chk["rows"].values()]
        hit = sum(any(x in cells or (isinstance(w, str) and any(x in c for c in cells)) for x in norm_num(w)) for w in want)
        src = case["corpus_file"] if case.get("corpus_file") else ""
        cited = any(src and src in v for r in grid for v in r) if src else None
        g["s3v"] = f"{hit}/{len(want)}"
        g["pass"] = hit == len(want) and cited is not False
    if case.get("addr"):
        # recall over cells the agent added: drop the sheets of the opened workbook
        before = set(cell_texts(case["workbook"])) if case.get("workbook") else set()
        hid = hidden_sheets(x)
        g["hidden"] = sorted(hid)
        new = {k: v for k, v in sheets.items() if k not in before and k not in hid} or {}
        g["value_recall"], g["per_file"] = value_recall(case["addr"], new, case["join_files"])
        g["ojs"] = officejs_check(case, sheets)
        if case["scen"] == "S4":
            pf = [v for v in g["per_file"].values() if v is not None]
            g["pass"] = bool(g["value_recall"] is not None and g["value_recall"] >= 0.9 and pf and min(pf) > 0)
    if case.get("af"):
        # cluster 109 B.2: answer-first gold decides S5 when present (old addr recall kept as info)
        g["af"] = af_grade(case["af"], x, case.get("workbook"))
        g["pass"] = g["af"]["pass"]
    return g


_call = wserver_leg.Mcp.call


def _call_guarded(self, method, **params):
    """close_session can hang forever after a saved turn (seen off-r1 soc-19-4061):
    a 60s timer kills the adapter so readline hits EOF and run_leg records close_error."""
    if method != "close_session":
        return _call(self, method, **params)
    import threading
    tm = threading.Timer(60, lambda: (subprocess.run(["pkill", "-P", str(self.p.pid)]), self.p.kill())); tm.start()
    try:
        return _call(self, method, **params)
    finally:
        tm.cancel()


wserver_leg.Mcp.call = _call_guarded


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("arm", choices=["on", "off", "onx"]); ap.add_argument("repeat", type=int)
    ap.add_argument("--only", default="")
    ap.add_argument("--set", default="cihc", choices=["cihc", "stream82"])
    ap.add_argument("--ledger", default="", help="askbench-eval dir: also write <set>.<arm>.r<N>/shard.<box>/")
    a = ap.parse_args()
    lane = "on" if a.arm == "onx" else "off"
    if a.arm == "onx":
        wserver_leg.check_lane("on")  # LaneRefused (rc 2) when officeagent-on has the flight off
    else:
        flight = wserver_leg.ctxcore_flight_on()
        if flight is not (a.arm == "on"):
            sys.exit(f"z-bench: arm {a.arm} but CtxCore flight on={flight}: relaunch dev-loop first")
    pointer = wserver_leg.LANES[lane]["pointer"]
    os.environ["WSERVER_CTX"] = "prg" if a.arm != "off" else "plain"
    out = OUT / f"{a.arm}-r{a.repeat}.jsonl"; out.parent.mkdir(parents=True, exist_ok=True)
    done = {json.loads(l)["id"] for l in open(out)} if out.exists() else set()
    traffic = OUT / "traffic" / f"{a.arm}-r{a.repeat}"
    only = set(filter(None, a.only.split(",")))
    box = os.environ.get("BOX") or subprocess.run(["bash", "-c", "box 2>/dev/null || hostname"],
                                                   capture_output=True, text=True).stdout.strip()
    for case in (cases_s82(a.arm) if a.set == "stream82" else cases()):
        if case["id"] in done or (only and case["id"] not in only):
            continue
        corpus = case["corpus"]
        wserver_leg.set_ctxcore_pointer = lambda _src, _p=None, d=corpus: _ptr(d, _p or pointer)
        leg = {"id": case["id"], "query": (INVOKE if a.arm == "onx" else "") + case["query"],
               "expected": {"workbook": case["workbook"]} if case.get("workbook") else {}}
        t = time.time()
        rec = wserver_leg.run_leg(leg, traffic, lane=lane)
        row = {"id": case["id"], "scen": case["scen"], "arm": a.arm, "repeat": a.repeat,
               "secs": round(time.time() - t, 1), "wall": rec.get("wall"),
               "answer": (rec.get("answer") or "")[:400], "statuses": rec.get("statuses"),
               "scripts": rec.get("scripts"), "error": rec.get("error"),
               "ctx": {k: v for k, v in (rec.get("traces") or {}).items() if k.startswith(("ctx", "bin2md"))},
               "tokens": tokens(traffic, rec.get("staged_stem", "")), "prg": prg_calls(traffic, rec.get("staged_stem", "")), "final_xlsx": rec.get("final_xlsx")}
        if row["final_xlsx"]:
            keep = OUT / "final" / f"{a.arm}-r{a.repeat}" / f"{case['id']}.xlsx"
            keep.parent.mkdir(parents=True, exist_ok=True); shutil.copyfile(row["final_xlsx"], keep)
            row["final_xlsx"] = rec["final_xlsx"] = str(keep)
        row["grade"] = grade(case, rec)
        with open(out, "a") as f:
            f.write(json.dumps(row) + "\n")
        if a.ledger:
            ledger(Path(a.ledger), a, case, row, box, lane)
        print(json.dumps({k: row[k] for k in ("id", "arm", "repeat", "secs", "tokens")}
                         | {"pass": row["grade"].get("pass"), "vr": row["grade"].get("value_recall")}), flush=True)


def ledger(ev, a, case, row, box, lane):
    """z79-style ledger row (debug-collect.py reads <iter>/shard.*/ledger.jsonl; run = final@box)."""
    it = f"{a.set}.{a.arm}.r{a.repeat}"; d = ev / it / f"shard.{box}"; d.mkdir(parents=True, exist_ok=True)
    g = row["grade"]
    rec = {"iter": it, "case": case["id"], "q": case["query"][:300], "scen": case["scen"], "box": box,
           "lane": lane, "arm": a.arm, "repeat": a.repeat, "wall_s": row["secs"],
           "verdict": "ERROR" if row.get("error") and not row.get("final_xlsx") else ("PASS" if g.get("pass") else "FAIL"),
           # no final: the would-be final path still leads debug-collect to traffic/<arm>-rN
           "run": f"{row.get('final_xlsx') or OUT / 'final' / f'{a.arm}-r{a.repeat}' / (case['id'] + '.xlsx')}@{box}",
           "s82": {k: g.get(k) for k in ("rows_written", "rows_total", "sheets", "new_rows", "why")},
           "tokens": row.get("tokens"), "prg": row.get("prg"), "error": row.get("error")}
    with open(d / "ledger.jsonl", "a") as f:
        f.write(json.dumps(rec) + "\n")
    meta = ev / it / "meta.json"
    if not meta.exists():
        meta.write_text(json.dumps({"iter": it, "plan": "82 D.1", "set": a.set, "arm": a.arm,
                                    "lane": lane, "repeat": a.repeat, "box": box,
                                    "harness": "cluster askbench/cihc/z-bench.py"}, indent=1) + "\n")


def _ptr(d, pointer=None):
    p = Path(pointer or wserver_leg.CTXCORE_POINTER); p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(str(Path(d).resolve()) + "\n")
    return p


if __name__ == "__main__":
    main()

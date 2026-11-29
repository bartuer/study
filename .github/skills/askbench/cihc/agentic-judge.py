#!/usr/bin/env python3
"""plan 109 A: CD agentic rubric judge for h30c S5, Substrate gpt-6.1-sol only (no GHE budget, user 2026-10-19).

  agentic-judge.py rubric CASE_DIR            -> writes CASE_DIR/rubric.json (CD grading_plan or authored-109)
  agentic-judge.py judge  CASE_DIR FINAL.xlsx [--votes 3] [--rubric PATH]  -> one JSON line {id, verdict, score, checks, backend}
                   --rubric: e.g. .../<cid>/rubric.fixed.json (plan 109 F: CD reference bug corrected, lineage kept)

score = sum(weight*pass)/sum(weight) over majority-vote checks; PASS iff score >= 0.8 (plan 109 Context).
Only VISIBLE sheets count; hidden scratch (ctxcore_work) is shown to the judge as hidden and may not carry the answer.
Every call sends x-lserver-backend: substrate; a ghe response marks the row ERROR.
"""
import glob, json, os, re, sys, urllib.request
from collections import Counter

import openpyxl

SUITE = "/workspace/datasets/CopilotDatasets/evaluation/excel-copilot/suites/shared-tests"
URL = os.environ.get("JUDGE_URL", "http://localhost:11434/v1/chat/completions")
MODEL = os.environ.get("JUDGE_MODEL", "gpt-6.1-sol")
OUT = os.environ.get("JUDGE_OUT", "/workspace/askbench-eval/h30.case/109")
MAXC = int(os.environ.get("JUDGE_MAX_CELLS", "4000"))


def cd_test(cd_case):
    suite, cid = cd_case.split("#")
    for f in sorted(glob.glob(f"{SUITE}/test/{suite}/**/*.json", recursive=True)):
        try:
            d = json.load(open(f))
        except Exception:
            continue
        for t in (d.get("tests", []) if isinstance(d, dict) else d) or []:
            if isinstance(t, dict) and str(t.get("id")) == cid:
                return t
    return None


def llm(messages, tries=8):
    import time, urllib.error
    for k in range(tries):
        try:
            return _llm(messages)
        except urllib.error.HTTPError as e:
            if e.code not in (429, 500, 502, 503, 504) or k == tries - 1:
                raise
            time.sleep(min(30 * (k + 1), 180))


def _llm(messages):
    body = json.dumps({"model": MODEL, "messages": messages, "reasoning_effort": "medium"}).encode()
    req = urllib.request.Request(URL, body, {"content-type": "application/json", "x-lserver-backend": "substrate"})
    with urllib.request.urlopen(req, timeout=900) as r:
        be = r.headers.get("x-lserver-backend", "?")
        j = json.load(r)
    return j["choices"][0]["message"]["content"], be


def jparse(s):
    m = re.search(r"\{.*\}|\[.*\]", s, re.S)
    return json.loads(m.group(0))


def rpath(case_dir):
    return f"{OUT}/{os.path.basename(case_dir.rstrip('/'))}/rubric.json"


def rubric(case_dir):
    c = json.load(open(f"{case_dir}/case.json"))
    t = cd_test(c["cd_case"]) if c.get("cd_case") else None
    p = (t or {}).get("properties", {})
    gp = (t or {}).get("grading_plan") or p.get("grading_plan")
    md = p.get("metadata", {})
    if gp:
        # grouped schema {evaluator, summary, checks:[...]} or flat {evaluator, summary, details, weight} (cd13)
        checks = [dict(ck, group=g.get("summary", "")) for g in gp["checks"] if g.get("evaluator") == "agentic"
                  for ck in (g["checks"] if "checks" in g else [{k: v for k, v in g.items() if k in ("details", "weight")}])]
        r = {"source": "cd", "checks": checks, "metadata": md}
    else:
        prompt = ("Write an Excel task grading rubric in the CopilotDatasets agentic schema for this user query. "
                  "Return JSON {\"checks\":[{\"details\":str,\"weight\":number}]} with 3-6 checks: weights 1.5-2 for "
                  "the asked answer values (correct rows/numbers, nothing missing or extra), 0.5 for presentation "
                  "(labels, sheet). Judge only what the query asks; do not require a specific layout.\n\nQUERY:\n" + c["query"]
                  + ("\n\nREFERENCE ANSWER NOTES:\n" + json.dumps(md)[:4000] if md else ""))
        out, be = llm([{"role": "user", "content": prompt}])
        r = {"source": "authored-109", "checks": jparse(out)["checks"], "metadata": md, "backend": be}
    r["query"] = c["query"]
    r["answer_workbook"] = md.get("answer_workbook")
    os.makedirs(f"{OUT}/{os.path.basename(case_dir.rstrip('/'))}", exist_ok=True)
    json.dump(r, open(rpath(case_dir), "w"), indent=1)
    return r


def _rgb(*cols):
    """First real rgb str among openpyxl Color objects (125 B.1).  A theme/indexed color makes `.rgb` openpyxl's
    descriptor-error str "Values must be of type <class 'str'>" -- the judge read that as an invalid fill (cc62 0).
    Theme/indexed only -> '-'."""
    for c in cols:
        if c is None:
            continue
        v = getattr(c, "rgb", None)
        if isinstance(v, str) and not v.startswith("Values must be of type"):
            return v
    return "-"


def _cf(fws):
    out = []
    for rng in fws.conditional_formatting:
        for r in rng.rules:
            st = ""
            dx = getattr(r, "dxf", None)
            if dx is not None:
                if dx.font is not None:
                    st += f" font(bold={dx.font.b},color={_rgb(dx.font.color) if dx.font.color is not None else None})"
                if dx.fill is not None and (dx.fill.fgColor is not None or dx.fill.bgColor is not None):
                    st += f" fill={_rgb(dx.fill.fgColor, dx.fill.bgColor)}"
            out.append(f"  CF {rng.sqref}: type={r.type} op={r.operator} formula={r.formula}{st}"
                       + (" colorScale" if r.colorScale is not None else ""))
    return out


def _charts(ws):
    """CHART lines: type/grouping/title/series refs (109 F: charts were invisible to the judge -> false 'no chart')."""
    out = []
    for c in getattr(ws, "_charts", []):
        t = None
        try:
            t = "".join(r.t for p in c.title.tx.rich.p for r in (p.r or []))
        except Exception:
            pass
        ser = []
        for s in c.series:
            v = s.val.numRef.f if s.val is not None and s.val.numRef is not None else None
            k = None
            if s.cat is not None:
                k = (s.cat.strRef or s.cat.numRef).f if (s.cat.strRef or s.cat.numRef) else None
            ser.append(f"val={v} cat={k}")
        out.append(f"  CHART {type(c).__name__} type={getattr(c, 'type', None)} grouping={getattr(c, 'grouping', None)}"
                   f" title={t!r} series=[{'; '.join(ser)}]")
    return out


def render(xlsx, base=None):
    """Text dump of the user-visible result: visible sheets first; on sheets that exist in the INPUT workbook only
    cells the agent changed/added; hidden sheets listed but not shown.  Formula in [..], number format in {..},
    conditional-format rules as CF lines."""
    wv = openpyxl.load_workbook(xlsx, data_only=True)
    wf = openpyxl.load_workbook(xlsx, data_only=False)
    out, n = [], 0
    for ws in sorted(wv.worksheets, key=lambda w: (w.sheet_state != "visible", (base or {}).get(w.title) is not None)):
        old = (base or {}).get(ws.title)
        state = ws.sheet_state
        out.append(f"=== sheet '{ws.title}' ({state}){' [input sheet: only agent changes shown]' if old is not None else ' [new]'} dims={ws.dimensions}")
        if state != "visible":
            continue
        fws = wf[ws.title]
        out += _cf(fws)
        out += _charts(fws)
        for row in fws.iter_rows():
            cells = []
            for cl in row:
                f = cl.value
                if f is None:
                    continue
                if hasattr(f, "text") and not isinstance(f, str):  # ArrayFormula (109 F: was shown as a bare constant)
                    f = f.text if str(f.text).startswith("=") else "=" + str(f.text)
                if old is not None and old.get(cl.coordinate) == f:
                    continue
                v = ws[cl.coordinate].value
                fmt = cl.number_format if cl.number_format not in ("General",) else ""
                cells.append(f"{cl.coordinate}={v!r}" + (f" [{f}]" if isinstance(f, str) and f.startswith("=") else "")
                             + (f" {{{fmt}}}" if fmt else ""))
            if cells:
                out.append(" | ".join(cells)); n += len(cells)
            if n > MAXC:
                out.append("... (truncated)"); break
        if n > MAXC:
            break
    return "\n".join(out)


def base_cells(case_dir):
    """{sheet: {coord: raw value}} of the case input workbooks."""
    c = json.load(open(f"{case_dir}/case.json"))
    root = os.path.normpath(os.path.join(case_dir, "../../..", c["case_dir"]))
    b = {}
    for f in c.get("files", []):
        p = os.path.join(root, "files", f)
        if os.path.exists(p) and p.endswith("xlsx"):
            for ws in openpyxl.load_workbook(p, data_only=False).worksheets:
                b[ws.title] = {cl.coordinate: cl.value for row in ws.iter_rows() for cl in row if cl.value is not None}
    return b


def input_sheets(case_dir):
    c = json.load(open(f"{case_dir}/case.json"))
    root = os.path.normpath(os.path.join(case_dir, "../../..", c["case_dir"]))
    names = set()
    for f in c.get("files", []):
        p = os.path.join(root, "files", f)
        if os.path.exists(p) and p.endswith("xlsx"):
            try:
                names |= set(openpyxl.load_workbook(p, read_only=True).sheetnames)
            except Exception:
                pass
    return names


def judge(case_dir, xlsx, votes=3, rub=None):
    """rub: explicit rubric path (109 F: rubric.fixed.json beside rubric.json, CD reference bug corrected)."""
    rp = rub or rpath(case_dir)
    r = json.load(open(rp)) if os.path.exists(rp) else rubric(case_dir)
    cid = os.path.basename(case_dir.rstrip("/"))
    wb = render(xlsx, base_cells(case_dir))
    checks = [dict(c, weight=float(c.get("weight", 1) or 1)) for c in r["checks"]]  # cd10: some CD checks carry no weight -> 1
    md = {k: r["metadata"].get(k) for k in ("answer", "good_answer_criteria_5_10", "key_pitfalls", "acceptable_deviations") if r["metadata"].get(k)}
    prompt = ("You grade an Excel agent's FINAL workbook against a rubric. On input sheets only the cells the agent changed or added are "
              "shown (unchanged source data omitted). Judge only what a user SEES: an answer that exists only on a hidden sheet does NOT count, "
              "but visible cells may reference hidden sheets. Values may be shown with formulas in [..]; when a check "
              "requires a live formula, a pasted constant fails that check. Be strict on numbers, lenient on layout "
              "unless the check names it.\n\nQUERY:\n" + r["query"] + "\n\nREFERENCE NOTES:\n" + json.dumps(md)[:6000]
              + "\n\nCHECKS:\n" + "\n".join(f"{i}. (w={c['weight']}) {c['details']}" for i, c in enumerate(checks))
              + "\n\nWORKBOOK:\n" + wb
              + "\n\nReturn ONLY JSON {\"checks\":[{\"i\":int,\"pass\":0|1,\"why\":\"<=25 words\"}]} covering every check.")
    runs, bes = [], set()
    for _ in range(votes):
        try:
            out, be = llm([{"role": "user", "content": prompt}])
            bes.add(be)
            runs.append({int(x["i"]): int(x["pass"]) for x in jparse(out)["checks"]} | {"_why": {int(x["i"]): x.get("why", "") for x in jparse(out)["checks"]}})
        except Exception as e:
            runs.append({"_err": str(e)[:200]})
    ok = [x for x in runs if "_err" not in x]
    if not ok or "ghe" in bes:
        return {"id": cid, "verdict": "ERROR", "backend": sorted(bes), "err": [x.get("_err") for x in runs]}
    res, tw, sw, split = [], 0, 0, 0
    for i, c in enumerate(checks):
        vs = [x.get(i, 0) for x in ok]
        p = int(Counter(vs).most_common(1)[0][0]) if vs else 0
        split += len(set(vs)) > 1
        tw += c["weight"]; sw += c["weight"] * p
        res.append({"i": i, "w": c["weight"], "pass": p, "votes": vs, "why": ok[0]["_why"].get(i, "")})
    score = round(sw / tw, 3) if tw else 0
    return {"id": cid, "verdict": "PASS" if score >= 0.8 else "FAIL", "score": score, "split_checks": split,
            "votes": len(ok), "backend": sorted(bes), "source": r["source"], "xlsx": xlsx, "checks": res}


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[0] == "rubric":
        r = rubric(a[1]); print(json.dumps({"id": os.path.basename(a[1]), "source": r["source"], "n": len(r["checks"])}))
    elif a[0] == "judge":
        v = int(a[a.index("--votes") + 1]) if "--votes" in a else 3
        rub = a[a.index("--rubric") + 1] if "--rubric" in a else None
        print(json.dumps(judge(a[1], a[2], v, rub) | ({"rubric": rub} if rub else {})), flush=True)

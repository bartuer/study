#!/usr/bin/env python3
"""mine.py -- plan 82 Phase M: CopilotDatasets (CD) hard-case mine, model-free.

  mine.py [CD_ROOT] [--out askbench-eval/cdmine/catalog.jsonl] [--sets] [--md FILE] [-j N]
  mine.py --selftest

M.1  one row per DEDUPED case of shared-tests/test/**/*.json (drop localized, rai, experimental; keep only
     cases whose workbook exists; the canonical-datasets mirror is never read):
       {cd_sha, suite, file, id, aliases, query, xlsx, sheets[[name,rows,cols]], complexity, steps,
        user_level, action, cells_bucket, rubric_pts, classes[], hard_score}
     Dedup key = (normalised query, xlsx sha1); the richest copy is canonical, the rest are `aliases`.
     Sheet sizes come from openpyxl read_only, cached by xlsx sha1 in <out dir>/sheets.cache.json.
     classes[] = keyword rules (no model) over query + taxonomy.query.* tags + rubric check text +
     metadata.key_pitfalls/good_answer_criteria_5_10:
       C1 formula/link, C2 transfer (row count > 1,000 stated/implied AND max input sheet > 5k rows),
       C3 Office.js gap, C4 precision, C0 ask-answerable (action ask + closed-form grader/answer).
     hard_score = complexity rank + steps + log10(max input rows) + rubric points on checks hitting C1-C4.
M.2  --sets: <out dir>/hard-<class>.jsonl = top 20 by hard_score, at most 5 per suite;
     --md FILE: class x suite counts, top-20 per class, the A.3 four.
Exit: 0 ok, 1 selftest failed, 2 usage.
"""
import argparse, glob, hashlib, json, math, os, re, subprocess, sys
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor

CD_DEFAULT = "/workspace/datasets/CopilotDatasets"
ST = "evaluation/excel-copilot/suites/shared-tests"
OUT_DEFAULT = os.path.join(os.environ.get("ASKBENCH_EVAL", "/workspace/askbench-eval"), "cdmine/catalog.jsonl")
DROP = {"localized", "rai", "experimental"}
AGGREGATOR = {"uxbench", "skillbench", "samples", "baseline-compete", "common", "holdout-fundamentals"}
XLS = (".xlsx", ".xlsm")
CLASSES = ["C0", "C1", "C2", "C3", "C4"]
TOP, PER_SUITE = 20, 5
CRANK = {"low": 1, "easy": 1, "medium": 2, "hard": 3, "high": 4}
# the A.3 four: (suite, id) -> classes the 82.cd-difficulty.md report expects
A3 = {("finbench", 169): {"C2", "C4"}, ("finbench", 170): {"C2", "C4"},
      ("supply-chain-bench", 123): {"C1", "C2", "C3"}, ("consulting-bench", 65): {"C1", "C4"}}

I = re.I
RX = {
    "C1": re.compile(r"live formula|formula-driven|dynamic formula|linked to|link(?:ed|s)? (?:back )?to (?:the )?source"
                     r"|formulas? (?:that )?account|not (?:pasted|hard-?coded|typed)|\b(?:SUMIFS?|SUMPRODUCT|INDEX\s*[/-]\s*MATCH"
                     r"|XLOOKUP|VLOOKUP|COUNTIFS?|AVERAGEIFS?|MINIFS|MAXIFS)\b", I),
    "C3": re.compile(r"scenario manager|goal seek|\bsolver\b|pivot ?tables?|conditional[- ]format|\bslicers?\b|\bmacros?\b"
                     r"|\bvba\b|what[- ]if|(?:one|two)[- ]variable data table|\bdata table\b", I),
    "C4": re.compile(r"reconcil|\btie[sd]? (?:out|back)|\bties? to\b|checks? to (?:the )?\w+|\bLTM\b|\bYTD\b|trailing twelve"
                     r"|month/key|key mismatch|wrong month|duplicate or missing|no duplicates?|no (?:orphan|missing)"
                     r"|left behind|totals? (?:match|agree)", I),
}
# C2: an output row count over 1,000 stated or implied
C2_STATED = re.compile(r"(\d{1,3}(?:,\d{3})+|\d{4,})\s*(?:rows|records|lines|entries|combinations)", I)
C2_PRODUCT = re.compile(r"\d+\s*[x\u00d7*]\s*\d+(?:\s*[x\u00d7*]\s*\d+)*\s*=\s*(\d{1,3}(?:,\d{3})+|\d{4,})", I)
C2_IMPLIED = re.compile(r"one row (?:per|for each)|\b(?:all|every|each)\s+(?:of the\s+)?(?:\w+\s+){0,3}?"
                        r"(?:lines?|records?|rows?|entries|transactions?)\b"
                        r"|\b(?:transfer|copy|move|append|consolidate|list)\w*\b.{0,60}?\b(?:lines|records|rows|data|transactions)\b", I)
CLOSED = {"QA", "AnswerMatch", "Equals", "ContainsAnswer"}


def sh(cmd, cwd):
    try:
        return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=30).stdout.strip()
    except Exception:
        return ""


def sha1(path):
    h = hashlib.sha1()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def sheet_sizes(path):
    try:
        import openpyxl
        wb = openpyxl.load_workbook(path, read_only=True)
        out = []
        for ws in wb.worksheets:
            r, c = ws.max_row, ws.max_column
            if r is None or c is None:  # no <dimension>: count
                r = c = 0
                for row in ws.iter_rows(values_only=True):
                    r += 1
                    c = max(c, len(row))
            out.append([ws.title, int(r or 0), int(c or 0)])
        wb.close()
        return out
    except Exception as e:
        return [["!err", 0, 0, type(e).__name__]]


def _probe(path):
    return path, sha1(path)


def tag(tags, key):
    for t in tags:
        if t.startswith(key):
            return t.split(":", 1)[1]
    return None


def rubric_checks(gp):
    """flat list of (text, weight) from properties.grading_plan."""
    out = []
    if not isinstance(gp, dict):
        return out
    for ch in gp.get("checks", []) or []:
        if not isinstance(ch, dict):
            continue
        inner = ch.get("checks")
        if isinstance(inner, list) and inner:
            for x in inner:
                if isinstance(x, dict):
                    out.append((" ".join(str(x.get(k) or "") for k in ("summary", "details")), float(x.get("weight") or 0)))
        else:
            out.append((" ".join(str(ch.get(k) or "") for k in ("summary", "details")), float(ch.get("weight") or 0)))
    return out


def c2_hit(text, max_rows):
    if max_rows <= 5000:
        return False
    for rx in (C2_STATED, C2_PRODUCT):
        for m in rx.finditer(text):
            if int(m.group(1).replace(",", "")) > 1000:
                return True
    return bool(C2_IMPLIED.search(text))


def classify(c, max_rows):
    p = c.get("properties", {}) or {}
    m = p.get("metadata") if isinstance(p.get("metadata"), dict) else {}
    tags = [t for t in (c.get("tags") or []) if isinstance(t, str)]
    qtags = " ".join(t for t in tags if t.startswith("taxonomy.query."))
    checks = rubric_checks(p.get("grading_plan"))
    meta = " ".join(str(m.get(k) or "") for k in ("key_pitfalls", "good_answer_criteria_5_10"))
    query = p.get("query") or ""
    text = "\n".join([query, meta] + [t for t, _ in checks])
    cls = set()
    if "computation.use_formulas" in qtags or RX["C1"].search(text):
        cls.add("C1")
    if c2_hit(text, max_rows):
        cls.add("C2")
    for k in ("C3", "C4"):
        if RX[k].search(text):
            cls.add(k)
    action = tag(tags, "taxonomy.query.action:")
    g = p.get("grader")
    funcs = {a.get("function") for a in ((g or {}).get("assertions") or {}).values()
             if isinstance(a, dict)} if isinstance(g, dict) else set()
    if action == "ask" and (funcs & CLOSED or p.get("answer") not in (None, "") or p.get("ground_truth")):
        cls.add("C0")
    pts = 0.0  # rubric points on checks hitting C1-C4
    for t, w in checks:
        if RX["C1"].search(t) or RX["C3"].search(t) or RX["C4"].search(t) or c2_hit(t, max_rows):
            pts += w
    return sorted(cls), pts, sum(w for _, w in checks), action, tags, m


def load_cases(cd):
    root = os.path.join(cd, ST)
    files = sorted(glob.glob(os.path.join(root, "test/**/*.json"), recursive=True))
    nfiles = Counter(os.path.relpath(f, root).split("/")[1] for f in files)
    for f in files:
        rel = os.path.relpath(f, root)
        suite = rel.split("/")[1]
        if suite in DROP:
            continue
        try:
            d = json.load(open(f))
        except Exception:
            continue
        d = d.get("tests", []) if isinstance(d, dict) else d
        if not isinstance(d, list):
            continue
        stem = os.path.splitext(os.path.basename(f))[0]
        for i, c in enumerate(d):
            if not isinstance(c, dict):
                continue
            w = (c.get("properties", {}) or {}).get("workbook")
            if not isinstance(w, str) or not w.lower().endswith(XLS):
                continue
            x = os.path.join(root, "data", w)
            if not os.path.isfile(x):
                continue
            cid = c.get("id", i)
            alias = f"{suite}#{cid}" if nfiles[suite] == 1 else f"{suite}:{stem}#{cid}"
            yield suite, rel, cid, alias, w, x, c


def mine(cd, out, jobs):
    cd_sha = sh(["git", "rev-parse", "--short=10", "HEAD"], cd) or "nogit"
    cases = list(load_cases(cd))
    odir = os.path.dirname(os.path.abspath(out))
    os.makedirs(odir, exist_ok=True)
    cpath = os.path.join(odir, "sheets.cache.json")
    cache = json.load(open(cpath)) if os.path.exists(cpath) else {}
    paths = sorted({case[5] for case in cases})
    with ProcessPoolExecutor(jobs) as ex:
        shas = dict(ex.map(_probe, paths, chunksize=16))
        first = {}
        for pth in paths:
            first.setdefault(shas[pth], pth)
        todo = sorted(s for s in first if s not in cache)
        for s, sz in zip(todo, ex.map(sheet_sizes, [first[s] for s in todo], chunksize=4)):
            cache[s] = sz
    if todo:
        json.dump(cache, open(cpath + ".tmp", "w"), sort_keys=True, separators=(",", ":"))
        os.replace(cpath + ".tmp", cpath)
    groups = defaultdict(list)
    for case in cases:
        q = re.sub(r"\s+", " ", (case[6].get("properties", {}).get("query") or "").strip().lower())
        groups[(q, shas[case[5]])].append(case)

    def rich(cs):
        suite, rel, cid, alias, w, x, c = cs
        p = c.get("properties", {})
        return (-(bool(p.get("grading_plan")) + isinstance(p.get("metadata"), dict)),
                suite in AGGREGATOR, suite, rel, str(cid))

    rows = []
    for (q, s), grp in groups.items():
        grp.sort(key=rich)
        suite, rel, cid, alias, w, x, c = grp[0]
        sheets = [z[:3] for z in cache.get(s, [])]
        max_rows = max([z[1] for z in sheets] or [0])
        cls, pts, rpts, action, tags, m = classify(c, max_rows)
        steps_t = tag(tags, "taxonomy.query.steps_implied_category:")
        steps = 6 if steps_t == "6+" else int(steps_t) if (steps_t or "").isdigit() else 0
        cx = m.get("complexity_level") if m else None
        hard = CRANK.get(str(cx).lower(), 0) + steps + (math.log10(max_rows) if max_rows > 0 else 0) + pts
        rows.append({
            "cd_sha": cd_sha, "suite": suite, "file": rel, "id": cid,
            "aliases": sorted({g[3] for g in grp[1:]} - {alias}),
            "query": c.get("properties", {}).get("query"), "xlsx": w, "xlsx_sha": s, "sheets": sheets,
            "complexity": cx, "steps": steps_t, "user_level": tag(tags, "taxonomy.query.user_level:"),
            "action": action, "cells_bucket": tag(tags, "taxonomy.workbook.size.cells:"),
            "rubric_pts": round(rpts, 3), "class_pts": round(pts, 3), "classes": cls, "hard_score": round(hard, 3),
        })
    rows.sort(key=lambda r: (r["suite"], r["file"], str(r["id"])))
    with open(out + ".tmp", "w") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n")
    os.replace(out + ".tmp", out)
    return rows


def find_a3(rows):
    got = {}
    for r in rows:
        keys = [(r["suite"], r["id"])]
        for a in r["aliases"]:
            s, _, i = a.partition("#")
            if i.isdigit():
                keys.append((s.split(":")[0], int(i)))
        for k in keys:
            if k in A3:
                got[k] = r
    return got


def hard_sets(rows, odir):
    sets = {}
    for k in CLASSES:
        pool = sorted((r for r in rows if k in r["classes"]),
                      key=lambda r: (-r["hard_score"], r["suite"], r["file"], str(r["id"])))
        per, pick = Counter(), []
        for r in pool:
            if per[r["suite"]] >= PER_SUITE:
                continue
            per[r["suite"]] += 1
            pick.append(r)
            if len(pick) == TOP:
                break
        sets[k] = pick
        with open(os.path.join(odir, f"hard-{k}.jsonl"), "w") as f:
            for r in pick:
                f.write(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n")
    return sets


NAMES = {"C0": "ask-answerable (-> plan 81)", "C1": "formula/link (-> OA 54)", "C2": "transfer (-> plan 82)",
         "C3": "Office.js gap (-> OA 54)", "C4": "precision (-> plan 81)"}


def write_md(rows, sets, md):
    a3 = find_a3(rows)
    cs = Counter((k, r["suite"]) for r in rows for k in r["classes"])
    tot = Counter(k for r in rows for k in r["classes"])
    suites = sorted({s for _, s in cs}, key=lambda s: (-sum(cs[(k, s)] for k in CLASSES), s))
    L = ["# 82 Phase M -- CD hard-case mine (catalog by failure class)", "",
         "Plan: (link \"../82.stream.sql.oj.org.txt\") Phase M.  Generator (model-free): "
         "`python3 .github/skills/askbench/cdmine/mine.py --sets --md .github/REPL/fix.archive/82.cd-mine.md`.",
         f"CD @{rows[0]['cd_sha'] if rows else '?'}, shared-tests minus localized/rai/experimental, workbook present.",
         f"Catalog: `askbench-eval/cdmine/catalog.jsonl` = **{len(rows)}** deduped cases (key = query + xlsx sha1).",
         "Classes are keyword rules (see mine.py RX); a case can carry several.", "",
         "## Totals", "", "| class | meaning | cases | hard set |", "|---|---|---|---|"]
    for k in CLASSES:
        L.append(f"| {k} | {NAMES[k]} | {tot[k]} | {len(sets[k])} |")
    L += ["", "## Class x suite counts", "", "| suite | " + " | ".join(CLASSES) + " |", "|---|" + "---|" * len(CLASSES)]
    for s in suites:
        L.append(f"| {s} | " + " | ".join(str(cs[(k, s)]) for k in CLASSES) + " |")
    L += ["", "## A.3 four -- hand-picked, confirmed by the mine", "",
          "| case | aliases | expected (report) | mined classes | confirmed | hard_score |", "|---|---|---|---|---|---|"]
    for k, exp in A3.items():
        r = a3.get(k)
        if r:
            ok = "hand-picked, confirmed by the mine" if exp <= set(r["classes"]) else "NOT confirmed"
            L.append(f"| {k[0]}#{k[1]} | {', '.join(r['aliases']) or '-'} | {','.join(sorted(exp))} | "
                     f"{','.join(r['classes'])} | {ok} | {r['hard_score']} |")
        else:
            L.append(f"| {k[0]}#{k[1]} | - | {','.join(sorted(exp))} | MISSING | NOT confirmed | - |")
    for k in CLASSES:
        L += ["", f"## Top {TOP} {k} -- {NAMES[k]} (max {PER_SUITE} per suite) -> `askbench-eval/cdmine/hard-{k}.jsonl`", "",
              "| # | case | complexity | steps | max rows | classes | hard | query |", "|---|---|---|---|---|---|---|---|"]
        for i, r in enumerate(sets[k], 1):
            mr = max([z[1] for z in r["sheets"]] or [0])
            q = re.sub(r"\s+", " ", r["query"] or "")[:90].replace("|", "/")
            L.append(f"| {i} | {r['suite']}#{r['id']} | {r['complexity']} | {r['steps']} | {mr} | "
                     f"{','.join(r['classes'])} | {r['hard_score']} | {q} |")
    open(md, "w").write("\n".join(L) + "\n")


def selftest(cd, out, jobs):
    fails = []
    r1 = mine(cd, out, jobs)
    r2 = mine(cd, out, jobs)
    if len(r1) != len(r2):
        fails.append(f"rerun row count {len(r1)} != {len(r2)}")
    a3 = find_a3(r2)
    for k, exp in A3.items():
        r = a3.get(k)
        if not r:
            fails.append(f"{k[0]}#{k[1]} missing")
        elif not exp <= set(r["classes"]):
            fails.append(f"{k[0]}#{k[1]} classes {r['classes']} lack {sorted(exp - set(r['classes']))}")
        else:
            print(f"ok {k[0]}#{k[1]} classes={r['classes']} aliases={r['aliases']} hard={r['hard_score']}")
    print(f"rows={len(r1)} rerun={len(r2)} classes={dict(sorted(Counter(k for r in r2 for k in r['classes']).items()))}")
    for f in fails:
        print("FAIL", f)
    print("SELFTEST", "FAIL" if fails else "PASS")
    return 1 if fails else 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cd_root", nargs="?", default=CD_DEFAULT)
    ap.add_argument("--out", default=OUT_DEFAULT)
    ap.add_argument("--sets", action="store_true", help="write hard-<class>.jsonl beside --out")
    ap.add_argument("--md", help="write the M.2 summary markdown")
    ap.add_argument("-j", type=int, default=os.cpu_count() or 4)
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    if not os.path.isdir(os.path.join(a.cd_root, ST)):
        print(f"mine.py: no {ST} under {a.cd_root}", file=sys.stderr)
        return 2
    if a.selftest:
        return selftest(a.cd_root, a.out, a.j)
    rows = mine(a.cd_root, a.out, a.j)
    print(f"catalog {a.out}: {len(rows)} rows")
    if a.sets or a.md:
        sets = hard_sets(rows, os.path.dirname(os.path.abspath(a.out)))
        for k in CLASSES:
            print(f"hard-{k}.jsonl {len(sets[k])}")
        if a.md:
            write_md(rows, sets, a.md)
            print("md", a.md)
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""rankjoin.py -- plan 101 K.1: rank the lane-J pool by MEASURED join complexity (model-free).

  rankjoin.py [--pool cdhard/shards/joinpool.tsv] [--out cdhard/shards/RANK.J.tsv] [-j 16] [--top 20]

For every pool row: copy the workbook to a cache dir, run `bin2md --corpus .` once per workbook,
read join.prg.jsonl and keep KEY edges (verdict candidate, contain >= 0.9, n_shared >= 5, sheets differ).
Per row:
  nedge    key edges between DISTINCT sheets anywhere in the workbook (sheet pairs, deduped)
  conn     sheets in the largest key-connected component of the workbook
  qconn    sheets the QUERY names that sit in one key-connected component (the join the ask needs)
  qedge    key sheet-pairs whose BOTH ends are named in the query
score = 100*qconn + 10*qedge + conn + nedge/10 + hard_score/100  (named+connected first).
Writes RANK.J.tsv (all rows, best first) and prints the --top rows with at most 2 per suite and 1
per workbook (diversity).  Exit 0 ok.
"""
import argparse, csv, json, os, shutil, subprocess, sys
from concurrent.futures import ThreadPoolExecutor

CDH = "/workspace/.cdwt/evaluation/excel-copilot/suites/shared-tests/test/cdhard"
DATA = os.environ.get("CD_DATA", "/workspace/datasets/CopilotDatasets/evaluation/excel-copilot/suites/shared-tests/data")
CACHE = os.environ.get("RANKJOIN_CACHE", "/tmp/rankjoin")


def edges(xlsx):
    """-> set of frozenset({sheetA, sheetB}) key pairs, or None if bin2md failed."""
    d = os.path.join(CACHE, xlsx.replace("/", "__"))
    j = os.path.join(d, "join.prg.jsonl")
    if not os.path.exists(j):
        os.makedirs(d, exist_ok=True)
        src = os.path.join(DATA, xlsx)
        if not os.path.exists(src):
            return None
        shutil.copy(src, d)
        subprocess.run(["bin2md", "--corpus", "."], cwd=d, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=300)
        if not os.path.exists(j):
            return None
    out = set()
    for line in open(j):
        r = json.loads(line)
        if "k" in r or r.get("verdict") != "candidate":
            continue
        a, b = r["l"]["sheet"], r["r"]["sheet"]
        if a != b and r.get("contain", 0) >= 0.9 and r.get("n_shared", 0) >= 5:
            out.add(frozenset((a, b)))
    return out


def comps(pairs):
    par = {}
    def f(x):
        par.setdefault(x, x)
        while par[x] != x:
            par[x] = par[par[x]]; x = par[x]
        return x
    for p in pairs:
        a, b = tuple(p)
        par[f(a)] = f(b)
    g = {}
    for x in list(par):
        g.setdefault(f(x), set()).add(x)
    return list(g.values())


def score(row, pairs):
    named = {s.lower() for s in row["named_sheets"].split("|") if s}
    cs = comps(pairs)
    low = [{s.lower() for s in c} for c in cs]
    conn = max((len(c) for c in cs), default=0)
    qconn = max((len(c & named) for c in low), default=0)
    qconn = qconn if qconn >= 2 else 0
    qedge = sum(1 for p in pairs if {s.lower() for s in p} <= named)
    s = 100 * qconn + 10 * qedge + conn + len(pairs) / 10 + float(row["hard_score"] or 0) / 100
    return dict(nedge=len(pairs), conn=conn, qconn=qconn, qedge=qedge, score=round(s, 3))


def selftest():
    p = {frozenset(("A", "B")), frozenset(("B", "C")), frozenset(("X", "Y"))}
    r = score({"named_sheets": "A|C|X", "hard_score": "0"}, p)
    return r["qconn"] == 2 and r["qedge"] == 0 and r["conn"] == 3 and r["nedge"] == 3


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--pool", default=os.path.join(CDH, "shards", "joinpool.tsv"))
    a.add_argument("--out", default=os.path.join(CDH, "shards", "RANK.J.tsv"))
    a.add_argument("-j", type=int, default=16)
    a.add_argument("--top", type=int, default=20)
    a.add_argument("--selftest", action="store_true")
    o = a.parse_args()
    if o.selftest:
        ok = selftest(); print("selftest", "PASS" if ok else "FAIL"); return 0 if ok else 1
    rows = list(csv.DictReader(open(o.pool), delimiter="\t"))
    books = sorted({r["xlsx"] for r in rows})
    with ThreadPoolExecutor(o.j) as ex:
        E = dict(zip(books, ex.map(edges, books)))
    out, bad = [], 0
    for r in rows:
        if E[r["xlsx"]] is None:
            bad += 1; continue
        r.update(score(r, E[r["xlsx"]])); out.append(r)
    out.sort(key=lambda r: (-r["score"], r["suite"], r["id"]))
    cols = ["score", "qconn", "qedge", "conn", "nedge", "suite", "id", "xlsx", "sig", "named_sheets", "nsheets", "hard_score", "query"]
    with open(o.out, "w", newline="") as f:
        w = csv.writer(f, delimiter="\t", lineterminator="\n"); w.writerow(cols)
        for r in out:
            w.writerow([r[c] for c in cols])
    print("rows %d books %d bin2md-fail %d; qconn>=2: %d, qconn>=3: %d" % (
        len(out), len(books), bad, sum(r["qconn"] >= 2 for r in out), sum(r["qconn"] >= 3 for r in out)))
    per_suite, per_book, seenq, top = {}, set(), set(), []
    for r in out:
        if len(top) >= o.top:
            break
        qk = " ".join(r["query"].lower().split())[:120]       # repbench == repbench-rule, #1112 == #1113
        if per_suite.get(r["suite"].split("-")[0], 0) >= 2 or r["xlsx"] in per_book or qk in seenq:
            continue
        seenq.add(qk)
        per_suite[r["suite"].split("-")[0]] = per_suite.get(r["suite"].split("-")[0], 0) + 1; per_book.add(r["xlsx"]); top.append(r)
    for i, r in enumerate(top, 1):
        print("%2d %7.2f q%d e%d c%d n%d %s#%s %s | %s" % (i, r["score"], r["qconn"], r["qedge"], r["conn"], r["nedge"],
              r["suite"], r["id"], r["named_sheets"], r["query"][:90].replace("\n", " ")))
    return 0


if __name__ == "__main__":
    sys.exit(main())

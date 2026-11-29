#!/usr/bin/env python3
"""mcrank.py -- plan 101 J.2b: rank microcosmo e1224 cases by bin2md join complexity (model-free).

  mcrank.py [--root CASES] [--out RANK.MC.tsv] [--top 10] [--selftest]

Every case already carries files/schema.prg.json (bin2md --corpus).  Its column fk lists are
bin2md's semantic join discovery (value overlap with a jaccard floor, never header names).
Per case, a JOIN edge is a fk between two tables (>= 5 rows each) whose column-name sets DIFFER,
so a copy/version pair (X.xlsx vs X - Copy.xlsx, same sheet) is not a join.  Per case:
  ntab    tables in the largest join-connected component
  nfile   distinct files in that component (cross-file = S4-like)
  nedge   table pairs joined
  rows    rows of the component (min table rows >= 5)
Tables are grouped into schema KINDS (col-name jaccard >= 0.5) so weekly/daily copies of one
sheet (an N-way union, class J4) count once; only edges between different kinds are joins.
  nkind distinct schema kinds in the component; nedge kind pairs joined.
score = 100*nkind + 10*nedge + min(nfile, 9).  Cases already in h4 (S1..S4) or cihc S4 are skipped.
"""
import argparse, csv, glob, json, os, sys

ROOT = "/workspace/datasets/microcosmo/crossapp-cases-1224/cases"
CDH = "/workspace/.cdwt/evaluation/excel-copilot/suites/shared-tests/test/cdhard"
USED = set(os.path.basename(p) for p in glob.glob("/workspace/.h4/h4/cases/S*/*")
           + glob.glob(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "cihc", "S4", "soc-*")))


def graph(tables, jfloor=0.3):
    """tables = schema.prg.json .tables -> (pairs set of (i,j), names list)."""
    cols = [frozenset(c["name"].strip().lower() for c in t.get("columns", [])) for t in tables]
    rows = [t.get("shape", {}).get("rows", 0) for t in tables]
    idx = {}
    for i, t in enumerate(tables):
        idx[".tables[%d]" % i] = i
    kind = []                                   # schema kind: greedy cluster, col-name jaccard >= 0.5
    reps = []
    for i, c in enumerate(cols):
        for k, r in enumerate(reps):
            if c and r and len(c & r) / len(c | r) >= 0.5:
                kind.append(k); break
        else:
            kind.append(len(reps)); reps.append(c)
    pairs = set()
    for i, t in enumerate(tables):
        for c in t.get("columns", []):
            for fk in c.get("fk") or []:
                j = idx.get((fk.get("column") or "").split(".columns")[0])
                if j is None or j == i or fk.get("jaccard", 0) < jfloor:
                    continue
                if rows[i] < 5 or rows[j] < 5 or kind[i] == kind[j]:
                    continue
                pairs.add((min(i, j), max(i, j)))
    return pairs, kind


def comp(pairs):
    par = {}
    def f(x):
        par.setdefault(x, x)
        while par[x] != x:
            par[x] = par[par[x]]; x = par[x]
        return x
    for a, b in pairs:
        par[f(a)] = f(b)
    g = {}
    for x in list(par):
        g.setdefault(f(x), set()).add(x)
    return max(g.values(), key=len) if g else set()


def score(tables):
    p, kind = graph(tables)
    c = comp(p)
    nfile = len({tables[i]["file"] for i in c})
    nk = len({kind[i] for i in c})
    kp = {(min(kind[a], kind[b]), max(kind[a], kind[b])) for a, b in p if a in c}
    return dict(nkind=nk, ntab=len(c), nfile=nfile, nedge=len(kp), score=100 * nk + 10 * len(kp) + min(nfile, 9),
                comp="|".join("%s!%s" % (tables[i]["file"], tables[i].get("sheet", "")) for i in sorted(c)))


def selftest():
    T = [{"file": "a.xlsx", "sheet": "S", "shape": {"rows": 9}, "columns": [{"name": "id", "fk": [{"column": ".tables[1].columns[0]", "jaccard": 1}]}]},
         {"file": "b.csv", "sheet": "", "shape": {"rows": 9}, "columns": [{"name": "cust", "fk": []}, {"name": "x"}]},
         {"file": "a - Copy.xlsx", "sheet": "S", "shape": {"rows": 9}, "columns": [{"name": "id", "fk": [{"column": ".tables[0].columns[0]", "jaccard": 1}]}]}]
    r = score(T)
    return r["nkind"] == 2 and r["nfile"] == 2 and r["nedge"] == 1     # the copy pair is not a join


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--root", default=ROOT)
    a.add_argument("--out", default=os.path.join(CDH, "shards", "RANK.MC.tsv"))
    a.add_argument("--top", type=int, default=10)
    a.add_argument("--selftest", action="store_true")
    o = a.parse_args()
    if o.selftest:
        ok = selftest(); print("selftest", "PASS" if ok else "FAIL"); return 0 if ok else 1
    out, bad = [], 0
    for d in sorted(glob.glob(os.path.join(o.root, "*"))):
        case = os.path.basename(d)
        s = os.path.join(d, "files", "schema.prg.json")
        if case in USED:
            continue
        try:
            T = [t for t in json.load(open(s))["tables"]          # sheets only: slide/doc/pdf tables are not join keys
                 if os.path.splitext(t["file"])[1].lower() in (".xlsx", ".xlsm", ".xls", ".csv", ".txt", ".tsv")]
        except Exception:
            bad += 1; continue
        r = score(T)
        try:
            q = json.load(open(os.path.join(d, "meta.json"))).get("query") or ""
        except Exception:
            q = ""
        r.update(case=case, query=" ".join(str(q).split())[:300])
        out.append(r)
    out.sort(key=lambda r: (-r["score"], r["case"]))
    cols = ["score", "nkind", "nfile", "ntab", "nedge", "case", "comp", "query"]
    with open(o.out, "w", newline="") as f:
        w = csv.writer(f, delimiter="\t", lineterminator="\n"); w.writerow(cols)
        for r in out:
            w.writerow([r[c] for c in cols])
    print("cases %d (skip used %d, no schema %d); nkind>=2: %d, >=3: %d, >=4: %d" % (
        len(out), len(USED), bad, sum(r["nkind"] >= 2 for r in out), sum(r["nkind"] >= 3 for r in out),
        sum(r["nkind"] >= 4 for r in out)))
    for i, r in enumerate(out[:o.top], 1):
        print("%2d %5d k%d f%d t%d e%d %s | %s" % (i, r["score"], r["nkind"], r["nfile"], r["ntab"], r["nedge"], r["case"], r["comp"][:160]))
    return 0


if __name__ == "__main__":
    sys.exit(main())

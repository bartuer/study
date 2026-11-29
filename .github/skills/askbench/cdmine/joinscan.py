#!/usr/bin/env python3
"""joinscan.py -- plan 101 Phase J.1: model-free pool of CD cases that MAY need a join to resolve.

  joinscan.py [--catalog askbench-eval/cdmine/catalog.jsonl] [--cdhard DIR] [--shards N] [--per K]
  joinscan.py --selftest

Pool = deduped catalog rows whose workbook has >= 2 data sheets (>= 5 rows) AND whose query carries a
join signal, strongest first:
  named2  the query names >= 2 of the workbook's sheet names   (p54 "Using the Shipments and Lane_Master tabs")
  verb    match/reconcile/lookup/cross-reference/join/merge/combine/consolidate/against/for each/per <entity>
  tabword the query says tab/sheet/worksheet
Rows already KEPT in cdhard (pick.tsv or shards/*.result.tsv) are excluded: they are judged already.
Writes <cdhard>/shards/joinpool.tsv (every candidate, ranked) and <cdhard>/shards/J01..JNN.tsv
(the top N*K, grouped by workbook so one bin2md --corpus serves several rows).
Columns: suite id xlsx sig named_sheets nsheets hard_score query.   Exit 0 ok, 1 selftest failed.
"""
import argparse, csv, glob, json, os, re, sys

EVAL = os.environ.get("ASKBENCH_EVAL", "/workspace/askbench-eval")
CDH = "/workspace/.cdwt/evaluation/excel-copilot/suites/shared-tests/test/cdhard"
TABW = re.compile(r"\b(tabs?|sheets?|worksheets?)\b", re.I)
VERB = re.compile(r"\b(match\w*|reconcil\w*|look ?ups?|[vx]lookup|cross[- ]referenc\w*|join\w*|merg\w*|combin\w*|"
                  r"consolidat\w*|against|for each|per (customer|product|employee|region|vendor|supplier|account|"
                  r"store|item|sku|lane|project|department))\b", re.I)
RANK = {"named2": 0, "verb": 1, "tabword": 2}


def signal(q, sheets):
    """-> (sig or None, named sheet list)."""
    data = [s for s in sheets if s[1] >= 5]
    if len(data) < 2:
        return None, []
    ql = q.lower()
    named = [s[0] for s in sheets if len(s[0]) > 2 and s[0].lower() in ql]
    if len(named) >= 2:
        return "named2", named
    if VERB.search(q):
        return "verb", named
    if TABW.search(q):
        return "tabword", named
    return None, named


def judged(cdh):
    kept = set()
    for f in glob.glob(os.path.join(cdh, "shards", "*.result.tsv")) + [os.path.join(cdh, "pick.tsv")]:
        if os.path.exists(f):
            for r in csv.reader(open(f), delimiter="\t"):
                if len(r) >= 3 and (r[2] == "kept" or f.endswith("pick.tsv")):
                    kept.add((r[0], r[1]))
    return kept


def pool(rows, kept):
    seen, out = set(), []
    for r in rows:
        k = (r["suite"], str(r["id"]))
        if k in seen or k in kept:
            continue
        seen.add(k)
        q = (r.get("query") or "").replace("\t", " ").replace("\n", " ")
        sig, named = signal(q, r.get("sheets") or [])
        if sig:
            out.append([r["suite"], str(r["id"]), r.get("xlsx") or "", sig, "|".join(named),
                        str(len([s for s in r["sheets"] if s[1] >= 5])), "%.3f" % (r.get("hard_score") or 0), q[:300]])
    out.sort(key=lambda x: (RANK[x[3]], -float(x[6]), x[0], int(x[1]) if x[1].isdigit() else 0))
    return out


def shard(cands, n, per):
    top = sorted(cands[: n * per], key=lambda x: (x[0], x[2], x[1]))   # same workbook -> same shard
    return [top[i * per:(i + 1) * per] for i in range(n)]


def selftest():
    sh = [["Shipments", 50, 6], ["Lane_Master", 12, 4], ["Notes", 2, 1]]
    ok = signal("Using the Shipments and Lane_Master tabs in this workbook, flag lanes", sh)[0] == "named2"
    ok &= signal("Reconcile the invoice totals", sh)[0] == "verb"
    ok &= signal("Make a new worksheet with totals", sh)[0] == "tabword"
    ok &= signal("Sum the column", sh)[0] is None
    ok &= signal("Using Shipments and Lane_Master", [["Shipments", 50, 6], ["Lane_Master", 3, 4]])[0] is None
    rows = [{"suite": "s", "id": i, "xlsx": "w%d" % (i % 3), "query": "match Alpha and Beta", "hard_score": i,
             "sheets": [["Alpha", 9, 2], ["Beta", 9, 2]]} for i in range(10)]
    p = pool(rows + rows[:1], {("s", "3")})
    ok &= len(p) == 9 and p[0][3] == "named2" and "3" not in [x[1] for x in p]
    s = shard(p, 2, 4)
    ok &= [len(x) for x in s] == [4, 4] and len({x[2] for x in s[0]}) <= 2
    print("selftest", "PASS" if ok else "FAIL")
    return 0 if ok else 1


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--catalog", default=os.path.join(EVAL, "cdmine/catalog.jsonl"))
    a.add_argument("--cdhard", default=CDH)
    a.add_argument("--shards", type=int, default=80)
    a.add_argument("--per", type=int, default=16)
    a.add_argument("--selftest", action="store_true")
    o = a.parse_args()
    if o.selftest:
        return selftest()
    cands = pool((json.loads(l) for l in open(o.catalog)), judged(o.cdhard))
    d = os.path.join(o.cdhard, "shards")
    hdr = ["suite", "id", "xlsx", "sig", "named_sheets", "nsheets", "hard_score", "query"]
    with open(os.path.join(d, "joinpool.tsv"), "w") as f:
        csv.writer(f, delimiter="\t", lineterminator="\n").writerows([hdr] + cands)
    for i, s in enumerate(shard(cands, o.shards, o.per), 1):
        with open(os.path.join(d, "J%02d.tsv" % i), "w") as f:
            csv.writer(f, delimiter="\t", lineterminator="\n").writerows(s)
    by = {}
    for c in cands:
        by[c[3]] = by.get(c[3], 0) + 1
    print("pool %d %s; shards %d x %d" % (len(cands), json.dumps(by), o.shards, o.per))
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""scout-metrics.py DIR -- plan 160 Phase C: metrics, ranking and correlation as an EXCEL workbook.

Input: a scout case DIR built by scout-merge.py + `bin2md --corpus DIR` (case.prg.db tables facts, links)
plus the github purl front matter (created_at, pushed_at, license are not numeric facts).
Output: DIR/scout.xlsx, where python writes ONLY raw inputs and every derived cell is an Excel formula,
recalculated headless by LibreOffice so the cached values are Excel's own (G2: computed in Excel).
bin/scout-check.sh DIR recomputes the same metrics in SQL and diffs them against the cached values.

Definitions (same in bin/scout_check.py; change both together):
  asof        = max(pushed_at) over the github repos (data-derived, so reruns are reproducible)
  C.1 repos   = github shard items (one per repo).  age_months = max(1, (asof - created_at) days / 30.4375);
                stars_month = stars / age_months; issues_ratio = open_issues / max(1, stars);
                hn_points_sum = sum(points) of HN items linking the repo key;
                paper_link = y when any item links the repo key together with an arxiv:/doi: key.
                maturity = z(ln1p stars_month) + z(ln1p commits_90d) + z(ln1p forks) + z(ln1p hn_points_sum)
                           - z(issues_ratio); z = population z-score, a missing input scores z=0 (neutral).
  C.2 ideas   = papers: each arxiv shard item (arxiv:<id>) and each openalex item (its arxiv: key, else doi:).
                year = publication_year (openalex) else 20YY from the arxiv id; citations = cited_by_count
                (blank when not in openalex); cit_year = citations / max(1, year(asof) - year + 1);
                hn_points = sum(points) of HN items linking the paper key; n_impl = distinct gh: keys that
                share an item with the paper key.  interest = z(ln1p cit_year) + z(ln1p hn_points) + z(ln1p n_impl).
                Top 10 ideas by interest; top 10 applications = top 10 repos by maturity (ties: key order).
  C.3 pairs   = (idea, repo) with the repo in C.1 and both keys in one item.  spearman = CORREL of RANK.AVG
                ranks of (interest, maturity) over the pairs.  Quadrant per idea, split at the medians of
                interest (ideas) and maturity (repos), best = max maturity of its paired repos:
                hot & best>=med -> leader; hot & (no pair or best<med) -> opportunity;
                cold & best>=med -> commodity; cold otherwise -> niche.
Stdout: one JSON summary.
"""
import csv, datetime, glob, json, os, re, shutil, sqlite3, subprocess, sys, tempfile

import openpyxl
from openpyxl.chart import Reference, ScatterChart, Series
from openpyxl.utils import get_column_letter as L

D = sys.argv[1].rstrip("/")


def fm(path):
    t = open(path, encoding="utf-8", errors="replace").read()
    end = t.find("\n---", 4)
    out = {}
    for ln in t[4:end].splitlines():
        if ":" in ln:
            k, v = ln.split(":", 1)
            try:
                out[k.strip()] = json.loads(v.strip())
            except ValueError:
                out[k.strip()] = v.strip()
    return out


def ts(s):
    return datetime.datetime.strptime(s[:19], "%Y-%m-%dT%H:%M:%S")


db = sqlite3.connect(os.path.join(D, "case.prg.db"))
q = lambda s, *a: db.execute(s, a).fetchall()
fact = {}   # (source, metric) -> value
for src, m, v in q("select source, metric, value from facts"):
    fact[(src, m)] = v
links = q("select item, shard, title, join_key from links")
item_keys, item_shard, item_title = {}, {}, {}
for it, sh, ti, k in links:
    item_keys.setdefault(it, set()).add(k)
    item_shard[it], item_title[it] = sh, ti
hn_pts = {it: fact.get(("hackernews/hn_%s.md" % it[3:], "points"), 0) for it in item_keys if it.startswith("hn:")}


def cooc(key, pred):
    return {k for ks in item_keys.values() if key in ks for k in ks if pred(k)}


def hn_sum(key):
    return sum(p for it, p in hn_pts.items() if key in item_keys[it])


# ---- C.1 inputs
repos = []
for p in sorted(glob.glob(D + "/github/*__purl.md")):
    d = fm(p)
    src = os.path.relpath(p, D)
    key = "gh:" + d["full_name"].lower()
    g = lambda m: fact.get((src, m))
    repos.append({"key": key, "name": d["full_name"], "stars": g("stars"), "forks": g("forks"),
                  "open_issues": g("open_issues"), "commits_90d": g("commits_90d"),
                  "created": ts(d["created_at"]), "pushed": ts(d["pushed_at"]), "license": d.get("license") or "",
                  "hn": hn_sum(key),
                  "paper": "y" if cooc(key, lambda k: k.startswith(("arxiv:", "doi:"))) else "n"})
repos.sort(key=lambda r: r["key"])
asof = max(r["pushed"] for r in repos)
rkeys = {r["key"] for r in repos}

# ---- C.2 inputs
ideas = {}
for it, ks in item_keys.items():
    sh = item_shard[it]
    if sh == "arxiv":
        key = it
        e = ideas.setdefault(key, {"key": key, "title": "", "year": None, "cit": None})
        e["title"] = e["title"] or item_title[it]
    elif sh == "openalex":
        ax = sorted(k for k in ks if k.startswith("arxiv:"))
        dk = sorted(k for k in ks if k.startswith("doi:"))
        key = (ax or dk or [None])[0]
        if not key:
            continue
        src = "openalex/oa_%s.md" % it[3:]
        e = ideas.setdefault(key, {"key": key, "title": "", "year": None, "cit": None})
        e["title"] = item_title[it]          # openalex title wins over the pdf's first line
        e["year"] = fact.get((src, "publication_year"))
        e["cit"] = fact.get((src, "cited_by_count"))
for e in ideas.values():
    if e["year"] is None and e["key"].startswith("arxiv:"):
        e["year"] = 2000 + int(e["key"][6:8])
    e["hn"] = hn_sum(e["key"])
    e["impl"] = cooc(e["key"], lambda k: k.startswith("gh:"))
ideas = sorted(ideas.values(), key=lambda e: e["key"])
pairs = sorted((e["key"], r) for e in ideas for r in e["impl"] if r in rkeys)

# ---- workbook: raw inputs as values, everything derived as formulas
wb = openpyxl.Workbook()
P = wb.active
P.title = "params"
P.append(["asof", asof])
P.append(["asof_year", "=YEAR(B1)"])
P.append(["repos", len(repos)])
P.append(["ideas", len(ideas)])
P.append(["pairs", len(pairs)])
P.append(["spearman", "=CORREL(pairs!G2:G%d,pairs!H2:H%d)" % (len(pairs) + 1, len(pairs) + 1)])
P.append(["median_interest", "=MEDIAN(ideas!Q2:Q%d)" % (len(ideas) + 1)])
P.append(["median_maturity", "=MEDIAN(repos!X2:X%d)" % (len(repos) + 1)])
P.append(["definitions", "see .github/skills/purl/scout-metrics.py docstring (plan 160 C)"])

R = wb.create_sheet("repos")
hdr = ["key", "repo", "stars", "forks", "open_issues", "commits_90d", "created_at", "license", "hn_points_sum",
       "paper_link", "age_months", "stars_month", "issues_ratio",
       "ln_stars_month", "ln_commits_90d", "ln_forks", "ln_hn",
       "z_stars_month", "z_commits_90d", "z_forks", "z_hn", "z_issues_ratio", "unused", "maturity", "rank"]
R.append(hdr)
n = len(repos) + 1
for i, r in enumerate(repos, 2):
    rng = lambda c: "%s$2:%s$%d" % (c, c, n)
    z = lambda c: '=IF(%s%d="",0,(%s%d-AVERAGE(%s))/_xlfn.STDEV.P(%s))' % (c, i, c, i, rng(c), rng(c))
    R.append([r["key"], r["name"], r["stars"], r["forks"], r["open_issues"], r["commits_90d"], r["created"],
              r["license"], r["hn"], r["paper"],
              "=MAX(1,(params!$B$1-G%d)/30.4375)" % i, "=C%d/K%d" % (i, i), "=E%d/MAX(1,C%d)" % (i, i),
              "=LN(1+L%d)" % i, '=IF(F%d="","",LN(1+F%d))' % (i, i), "=LN(1+D%d)" % i, "=LN(1+I%d)" % i,
              z("N"), z("O"), z("P"), z("Q"), z("M"), "",
              "=R%d+S%d+T%d+U%d-V%d" % (i, i, i, i, i),
              "=_xlfn.RANK.EQ(X%d,%s,0)+COUNTIF(X$2:X%d,X%d)-1" % (i, rng("X"), i, i)])
    R.cell(i, 7).number_format = "yyyy-mm-dd hh:mm:ss"

I = wb.create_sheet("ideas")
I.append(["key", "title", "year", "citations", "hn_points", "n_impl", "cit_year",
          "ln_cit_year", "ln_hn", "ln_impl", "z_cit_year", "z_hn", "z_impl", "n_pairs", "best_maturity", "unused",
          "interest", "rank", "quadrant"])
m = len(ideas) + 1
np_ = len(pairs) + 1
for i, e in enumerate(ideas, 2):
    rng = lambda c: "%s$2:%s$%d" % (c, c, m)
    z = lambda c: '=IF(%s%d="",0,(%s%d-AVERAGE(%s))/_xlfn.STDEV.P(%s))' % (c, i, c, i, rng(c), rng(c))
    I.append([e["key"], e["title"], e["year"], e["cit"], e["hn"], len(e["impl"]),
              '=IF(D%d="","",D%d/MAX(1,params!$B$2-C%d+1))' % (i, i, i),
              '=IF(G%d="","",LN(1+G%d))' % (i, i), "=LN(1+E%d)" % i, "=LN(1+F%d)" % i,
              z("H"), z("I"), z("J"),
              "=COUNTIF(pairs!$A$2:$A$%d,A%d)" % (np_, i),
              '=IF(N%d=0,"",_xlfn.MAXIFS(pairs!$D$2:$D$%d,pairs!$A$2:$A$%d,A%d))' % (i, np_, np_, i), "",
              "=K%d+L%d+M%d" % (i, i, i),
              "=_xlfn.RANK.EQ(Q%d,%s,0)+COUNTIF(Q$2:Q%d,Q%d)-1" % (i, rng("Q"), i, i),
              '=IF(Q{i}>=params!$B$7,IF(AND(N{i}>0,O{i}>=params!$B$8),"leader","opportunity"),'
              'IF(AND(N{i}>0,O{i}>=params!$B$8),"commodity","niche"))'.format(i=i)])

PR = wb.create_sheet("pairs")
PR.append(["idea", "repo", "interest", "maturity", "quadrant", "unused", "rank_interest", "rank_maturity"])
for i, (a, b) in enumerate(pairs, 2):
    PR.append([a, b, "=INDEX(ideas!$Q$2:$Q$%d,MATCH(A%d,ideas!$A$2:$A$%d,0))" % (m, i, m),
               "=INDEX(repos!$X$2:$X$%d,MATCH(B%d,repos!$A$2:$A$%d,0))" % (n, i, n),
               "=INDEX(ideas!$S$2:$S$%d,MATCH(A%d,ideas!$A$2:$A$%d,0))" % (m, i, m), "",
               "=_xlfn.RANK.AVG(C%d,C$2:C$%d,1)" % (i, np_), "=_xlfn.RANK.AVG(D%d,D$2:D$%d,1)" % (i, np_)])

T = wb.create_sheet("top10")
T.append(["rank", "idea", "title", "interest", "quadrant", "application", "maturity", "stars_month"])
for k in range(1, 11):
    i = k + 1
    T.append([k, "=INDEX(ideas!$A$2:$A$%d,MATCH(A%d,ideas!$R$2:$R$%d,0))" % (m, i, m),
              "=INDEX(ideas!$B$2:$B$%d,MATCH(A%d,ideas!$R$2:$R$%d,0))" % (m, i, m),
              "=INDEX(ideas!$Q$2:$Q$%d,MATCH(A%d,ideas!$R$2:$R$%d,0))" % (m, i, m),
              "=INDEX(ideas!$S$2:$S$%d,MATCH(A%d,ideas!$R$2:$R$%d,0))" % (m, i, m),
              "=INDEX(repos!$A$2:$A$%d,MATCH(A%d,repos!$Y$2:$Y$%d,0))" % (n, i, n),
              "=INDEX(repos!$X$2:$X$%d,MATCH(A%d,repos!$Y$2:$Y$%d,0))" % (n, i, n),
              "=INDEX(repos!$L$2:$L$%d,MATCH(A%d,repos!$Y$2:$Y$%d,0))" % (n, i, n)])

ch = ScatterChart()
ch.title = "C.3 interest (idea) vs maturity (repo), per link; medians split the quadrants"
ch.x_axis.title, ch.y_axis.title = "interest", "maturity"
ch.style = 13
s = Series(Reference(PR, min_col=4, min_row=2, max_row=np_), Reference(PR, min_col=3, min_row=2, max_row=np_),
           title="idea-repo links")
s.marker.symbol, s.graphicalProperties.line.noFill = "circle", True
ch.series.append(s)
wb.create_sheet("quadrant").add_chart(ch, "A1")

# ---- recalc headless (LibreOffice): the cached values become Excel-engine values
tmp = tempfile.mkdtemp(prefix="scout_")
raw = os.path.join(tmp, "scout.xlsx")
wb.save(raw)
out = os.path.join(tmp, "out")
subprocess.run(["soffice", "-env:UserInstallation=file://%s/lo" % tmp, "--headless", "--calc",
                "--convert-to", "xlsx", "--outdir", out, raw], check=True, capture_output=True, timeout=300)
shutil.move(os.path.join(out, "scout.xlsx"), os.path.join(D, "scout.xlsx"))
shutil.rmtree(tmp, ignore_errors=True)

v = openpyxl.load_workbook(os.path.join(D, "scout.xlsx"), data_only=True)
print(json.dumps({"xlsx": os.path.join(D, "scout.xlsx"), "asof": str(asof), "repos": len(repos),
                  "ideas": len(ideas), "pairs": len(pairs), "spearman": v["params"]["B6"].value,
                  "top_idea": v["top10"]["B2"].value, "top_app": v["top10"]["F2"].value}))

#!/usr/bin/env python3
"""scout-merge.py DIR -- plan 160 B.5: merge purl shard dirs DIR/<shard>/ into one case.

Reads every shard (github, hackernews, openalex, arxiv, web, ...) that purl wrote under DIR,
pulls numeric front-matter fields as facts (quote = the verbatim front-matter line), extracts
join keys (gh:owner/repo, arxiv:<id>, doi:<doi>) from front matter + body links, and writes
  DIR/facts           facts.schema.json columns (+ shard, join_key)  -> table `facts`
  DIR/links           item, shard, join_key (one row per item x key)  -> table `links`
  DIR/candidates      join_key, n_sources, shards, items, + best metrics -> table `candidates`
  DIR/shards          shard, items, numeric_fields, filled, fill_pct, wall_s -> table `shards`
then the caller runs `bin2md --corpus DIR`.  Stdout: one JSON summary (join rate, per shard).
Model-free; prose numbers (web, arxiv) come from prg-mine (plan 157): DIR/<shard>/facts/facts.csv rows are
appended to `facts` with source DIR-relative and the item's join_key (160 B.4).
"""
import csv, glob, hashlib, json, os, re, sys

D = sys.argv[1].rstrip("/")
GH = re.compile(r"github\.com/([A-Za-z0-9][A-Za-z0-9-]{0,38})/([A-Za-z0-9._-]{1,100})")
AX = re.compile(r"arxiv\.org/(?:abs|pdf)/(\d{4}\.\d{4,5})|arXiv:\s?(\d{4}\.\d{4,5})|10\.48550/arxiv\.(\d{4}\.\d{4,5})", re.I)
DOI = re.compile(r"\b(10\.\d{4,9}/[^\s\"'<>)\]]+)", re.I)
GH_SKIP = {"features", "topics", "orgs", "settings", "login", "about", "pricing", "sponsors", "marketplace",
           "collections", "trending", "apps", "site", "contact", "security", "enterprise", "readme", "search"}
NUM = {"github": ["stars", "forks", "open_issues", "commits_90d"],
       "hackernews": ["points", "num_comments"],
       "openalex": ["cited_by_count", "publication_year"],
       "arxiv": [], "web": []}


def fm(path):
    """front matter dict + raw lines {key: line} of a purl .md (None when no front matter)."""
    try:
        t = open(path, encoding="utf-8", errors="replace").read()
    except OSError:
        return None, {}, ""
    if not t.startswith("---\n"):
        return None, {}, t
    end = t.find("\n---", 4)
    if end < 0:
        return None, {}, t
    d, raw = {}, {}
    for ln in t[4:end].splitlines():
        if ":" not in ln:
            continue
        k, v = ln.split(":", 1)
        k, v = k.strip(), v.strip()
        raw[k] = ln
        try:
            d[k] = json.loads(v)
        except ValueError:
            d[k] = v
    return d, raw, t[end + 4:]


def gh_key(o, r):
    r = re.sub(r"\.git$", "", r).rstrip(".")
    if o.lower() in GH_SKIP or not r:
        return None
    return "gh:%s/%s" % (o.lower(), r.lower())


def keys_in(text):
    ks = set()
    for o, r in GH.findall(text):
        k = gh_key(o, r)
        if k:
            ks.add(k)
    for m in AX.findall(text):
        a = next(x for x in m if x)
        ks.add("arxiv:" + a)
    return ks


def doi_key(v):
    if not v:
        return None
    v = str(v).lower().replace("https://doi.org/", "")
    m = re.match(r"10\.48550/arxiv\.(\d{4}\.\d{4,5})", v)
    return "arxiv:" + m.group(1) if m else "doi:" + v


items = {}   # item_id -> {shard, title, url, keys:set, metrics:{k:(v,line)}, src}


def add(shard, iid, src, title="", url="", keys=(), metrics=None):
    it = items.setdefault(iid, {"shard": shard, "title": title, "url": url, "keys": set(),
                                "metrics": {}, "src": src})
    it["keys"].update(k for k in keys if k)
    it["metrics"].update(metrics or {})
    return it


def metrics_of(shard, d, raw):
    out = {}
    for k in NUM.get(shard, []):
        v = d.get(k)
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            out[k] = (v, raw[k])
    return out


rel = lambda p: os.path.relpath(p, D)
shards = sorted(s for s in os.listdir(D) if os.path.isdir(os.path.join(D, s)) and not s.startswith(("_", ".")))

for shard in shards:
    sd = os.path.join(D, shard)
    if shard == "github":
        for p in glob.glob(sd + "/*__purl.md"):
            d, raw, body = fm(p)
            if not d:
                continue
            o, r = d["full_name"].split("/", 1)
            k = gh_key(o, r)
            readme = ""
            for rp in glob.glob(sd + "/%s__%s__README*.md" % (o, r)):
                readme += open(rp, encoding="utf-8", errors="replace").read()
            ks = {k} | {x for x in keys_in(readme + body) if x.startswith("arxiv:")}
            add(shard, k, rel(p), d["full_name"], d.get("html_url", ""), ks, metrics_of(shard, d, raw))
    elif shard == "hackernews":
        for p in glob.glob(sd + "/hn_*.md"):
            d, raw, body = fm(p)
            if not d:
                continue
            ks = keys_in(str(d.get("url", "")) + "\n" + body)
            add(shard, "hn:" + str(d.get("objectID")), rel(p), d.get("title", ""), d.get("url", ""), ks,
                metrics_of(shard, d, raw))
    elif shard == "openalex":
        for p in glob.glob(sd + "/oa_*.md"):
            d, raw, body = fm(p)
            if not d:
                continue
            ks = keys_in(body) | {doi_key(d.get("doi"))}
            if d.get("arxiv"):
                ks.add("arxiv:" + re.sub(r"v\d+$", "", str(d["arxiv"])))
            add(shard, "oa:" + d["openalex"], rel(p), d.get("title", ""), d.get("doi") or "", ks,
                metrics_of(shard, d, raw))
    else:   # arxiv pdfs, web pages, any other shard: one item per fetched file, keys from its sidecar text
        man = {}
        for ln in open(os.path.join(sd, "purl.prg.jsonl")) if os.path.exists(os.path.join(sd, "purl.prg.jsonl")) else []:
            j = json.loads(ln)
            if j.get("url"):
                man[os.path.basename(j["file"])] = j["url"]
        for f, url in man.items():
            p = os.path.join(sd, f)
            side = p + ".prg.md"
            text = open(side, encoding="utf-8", errors="replace").read() if os.path.exists(side) else ""
            title = next((l.strip() for l in text.splitlines()[1:] if l.strip()), "")[:200]
            if shard == "arxiv":
                aid = re.sub(r"v\d+$", "", re.sub(r"\.pdf$", "", f))
                # the paper's own key + code repos it links (not other arxiv ids it cites)
                ks = {"arxiv:" + aid} | {k for k in keys_in(text) if k.startswith("gh:")}
                add(shard, "arxiv:" + aid, rel(side if text else p), title, url, ks)
            else:
                add(shard, "%s:%s" % (shard, f), rel(side if text else p), title, url, keys_in(url + "\n" + text))

# ---- facts.csv (facts.schema.json columns + shard, join_key)
cols = ["fact_id", "source", "topic", "subject", "metric", "value", "value_hi", "unit", "period", "quote",
        "shard", "join_key"]
with open(os.path.join(D, "facts"), "w", newline="") as fh:
    w = csv.writer(fh)
    w.writerow(cols)
    n_facts = 0
    for iid, it in sorted(items.items()):
        jk = iid if iid.startswith(("gh:", "arxiv:")) else (sorted(it["keys"])[0] if it["keys"] else "")
        for m, (v, line) in sorted(it["metrics"].items()):
            fid = hashlib.sha1(("%s|%s|%s|%s" % (it["src"], m, v, line)).encode()).hexdigest()[:12]
            unit = "year" if m.endswith("year") else ("count")
            w.writerow([fid, it["src"], "jev " + it["shard"], it["title"] or iid, m, v, "", unit, "", line.strip(),
                        it["shard"], jk])
            n_facts += 1
    # 160 B.4: prose numbers prg-mine wrote to DIR/<shard>/facts/facts.csv (web pages, arxiv pdfs) -> same table,
    # source made DIR-relative, join_key = the item's key (by its fetched file)
    n_mined = {}
    byfile = {os.path.join(it["shard"], os.path.basename(it["src"])[:-len(".prg.md")] if it["src"].endswith(".prg.md")
                           else os.path.basename(it["src"])): iid for iid, it in items.items()}
    for s in shards:
        mp = os.path.join(D, s, "facts", "facts.csv")
        if not os.path.isfile(mp):
            continue
        for r in csv.DictReader(open(mp, encoding="utf-8", newline="")):
            src = os.path.join(s, r.get("source", ""))
            iid = byfile.get(src, "")
            it = items.get(iid)
            jk = iid if iid.startswith(("gh:", "arxiv:")) else (sorted(it["keys"])[0] if it and it["keys"] else "")
            w.writerow([r.get(c, "") for c in cols[:1]] + [src] + [r.get(c, "") for c in cols[2:10]] + [s, jk])
            n_facts += 1
            n_mined[s] = n_mined.get(s, 0) + 1

# ---- links.csv + candidates.csv: join rate
by_key = {}
with open(os.path.join(D, "links"), "w", newline="") as fh:
    w = csv.writer(fh)
    w.writerow(["item", "shard", "title", "join_key"])
    for iid, it in sorted(items.items()):
        for k in sorted(it["keys"]):
            w.writerow([iid, it["shard"], it["title"], k])
            by_key.setdefault(k, {}).setdefault(it["shard"], set()).add(iid)

linked = {k: v for k, v in by_key.items() if len(v) >= 2}
with open(os.path.join(D, "candidates"), "w", newline="") as fh:
    w = csv.writer(fh)
    w.writerow(["join_key", "n_sources", "shards", "n_items", "stars", "commits_90d", "hn_points",
                "hn_comments", "cited_by_count"])
    for k, v in sorted(by_key.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        ids = set().union(*v.values())
        best = lambda m: max((items[i]["metrics"][m][0] for i in ids if m in items[i]["metrics"]), default="")
        w.writerow([k, len(v), "|".join(sorted(v)), len(ids), best("stars"), best("commits_90d"), best("points"),
                    best("num_comments"), best("cited_by_count")])

# ---- shards.csv: items, numeric fill, wall seconds (DIR/_run/wall.txt lines "shard rc=N wall=S")
wall = {}
wp = os.path.join(D, "_run", "wall.txt")
for ln in open(wp) if os.path.exists(wp) else []:
    m = re.match(r"(\S+) rc=\d+ wall=(\d+)", ln)
    if m:
        wall[m.group(1)] = int(m.group(2))
per = []
with open(os.path.join(D, "shards"), "w", newline="") as fh:
    w = csv.writer(fh)
    w.writerow(["shard", "items", "numeric_fields", "filled", "fill_pct", "items_with_key", "wall_s", "mined"])
    for s in shards:
        its = [it for it in items.values() if it["shard"] == s]
        nf = len(NUM.get(s, [])) * len(its)
        filled = sum(len(it["metrics"]) for it in its)
        pct = round(100.0 * filled / nf, 1) if nf else ""
        wk = sum(1 for it in its if it["keys"])
        w.writerow([s, len(its), nf, filled, pct, wk, wall.get(s, ""), n_mined.get(s, 0)])
        per.append({"shard": s, "items": len(its), "fill_pct": pct, "with_key": wk, "wall_s": wall.get(s), "mined": n_mined.get(s, 0)})

print(json.dumps({"dir": D, "items": len(items), "facts": n_facts, "keys": len(by_key),
                  "linked_ge2": len(linked),
                  "join_rate_items": round(sum(1 for it in items.values()
                                               if any(len(by_key[k]) >= 2 for k in it["keys"])) / max(len(items), 1), 3),
                  "shards": per,
                  "top_linked": sorted(linked, key=lambda k: -len(linked[k]))[:20]}))

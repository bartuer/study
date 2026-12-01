#!/usr/bin/env python3
"""kb_harvest -- Phase C.4 of plans 06-11 (owner 2026-12-01T10:37Z, translated from Chinese: "the files may also
contain valuable links, so the crawl will grow"): pull every URL out of each fetched source, keep the in-scope ones,
fetch them as new sources (C.1-C.3 rules: sha256, LFS path, rank by origin, dedupe by url and sha256), harvest the
new files again; stop at a fixed point (a round adds no new in-scope source) or depth 3.

    python3 bin/kb_harvest.py <subject> [--max-depth 3] [--dry-run]

Where links come from, per source row:
  pdf   -- link annotations (pdfinfo -url) + URLs in the text layer (pdftotext)
  text  -- URLs in .tex / .json / .md / .html files under raw/<id>/
  page  -- the page the source came from: for a github.com / raw.githubusercontent.com url, the repo's README and
           its file tree (a repo is a directory of candidate sources); release assets of that repo
Every link -> kb/<subject>/links.jsonl {url, from_source, anchor, kind_guess, depth, status: queued|fetched|skipped,
reason, source_id}.  One report line per round: links found / kept / fetched / new sources.
Scope (SCOPE dict below, per subject): exam papers / answers / textbooks / question banks of this subject, Beijing or
national, inside the owner's 10-year window (2016-2026); everything else is skipped with a reason.
"""
import argparse
import hashlib
import json
import re
import subprocess
import sys
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "bin"))
import kb_fetch  # noqa: E402

KB = ROOT / "kb"
URL_RE = re.compile(r"(?:https?://|www\.)[A-Za-z0-9][A-Za-z0-9./?=_%&#:~+\-@!$,;]*[A-Za-z0-9/=_%&#~+\-]")
YEARS = range(2016, 2027)          # owner: 10 years (2016-2025); a newer published paper is in scope too
SUBJECT_WORDS = {"math": ("数学", "math"), "physics": ("物理", "physics"), "chemtry": ("化学", "chemistry"),
                 "biology": ("生物", "biology"), "chinese": ("语文", "chinese"), "english": ("英语", "english")}
NOISE = ("creativecommons.org", "doi.org", "arxiv.org/abs", "wanfangdata", "cdn.mathpix.com", "seeusercontent",
         "edu.sina.com.cn", "www.edu.cn", "www.eol.cn", "trgroup.com.cn", "zqy.com", "zxxk.com", "pep.com.cn")


def gh(url):
    """-> (owner/repo, ref, path) for github.com / raw.githubusercontent.com urls, else None"""
    u = urllib.parse.urlparse(url)
    p = [urllib.parse.unquote(x) for x in u.path.strip("/").split("/")]
    if u.netloc == "raw.githubusercontent.com" and len(p) >= 3:
        return "/".join(p[:2]), p[2], "/".join(p[3:])
    if u.netloc == "github.com" and len(p) >= 2:
        if len(p) >= 4 and p[2] in ("blob", "tree"):
            return "/".join(p[:2]), p[3], "/".join(p[4:])
        return "/".join(p[:2]), None, "/".join(p[2:])
    return None


def api(path):
    rq = urllib.request.Request("https://api.github.com/" + path, headers={"User-Agent": "kb-harvest",
                                                                          "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(rq, timeout=60) as r:
        return json.loads(r.read())


def links_of(subject, row):
    """[(url, anchor)] found in one source"""
    out = []
    d = KB / subject / "raw" / row["id"]
    files = [f for f in d.rglob("*") if f.is_file()] if d.exists() else []
    for f in files:
        if f.suffix.lower() == ".pdf":
            ann = subprocess.run(["pdfinfo", "-url", str(f)], capture_output=True, text=True).stdout.splitlines()[1:]
            out += [(l.split()[-1], "pdf link annotation") for l in ann if l.split()]
            txt = subprocess.run(["pdftotext", str(f), "-"], capture_output=True, text=True).stdout
            out += [(u, "pdf text") for u in URL_RE.findall(txt)]
        elif f.suffix.lower() in (".tex", ".json", ".md", ".html", ".htm", ".txt"):
            out += [(u, f"text of {f.name}") for u in URL_RE.findall(f.read_text(encoding="utf-8", errors="ignore"))]
    g = gh(row.get("url") or "")
    if g:
        repo = g[0]
        try:
            md = urllib.request.urlopen(f"https://raw.githubusercontent.com/{repo}/HEAD/README.md", timeout=60).read().decode("utf-8", "ignore")
            out += [(u, f"README of {repo}") for u in URL_RE.findall(md)]
        except Exception:  # noqa: BLE001 -- repo without README
            pass
        out.append((f"https://github.com/{repo}", "origin repo of the source"))
    return [(u.rstrip(".,;)"), a) for u, a in out]


def expand_repo(repo):
    """a github repo -> its candidate files (tree) + release assets, as urls"""
    urls = []
    try:
        meta = api(f"repos/{repo}")
        tree = api(f"repos/{repo}/git/trees/{meta['default_branch']}?recursive=1")
        urls += [(f"https://raw.githubusercontent.com/{repo}/{meta['default_branch']}/" + urllib.parse.quote(x["path"]),
                  f"file of {repo}") for x in tree.get("tree", []) if x["type"] == "blob"]
        rel = api(f"repos/{repo}/releases")
        if rel:
            urls += [(a["browser_download_url"], f"release {rel[0]['tag_name']} of {repo}") for a in rel[0]["assets"]]
    except Exception as e:  # noqa: BLE001
        urls.append((f"https://github.com/{repo}", f"expand failed: {e}"))
    return urls, (meta.get("license") or {}).get("spdx_id") if "meta" in dir() else None


def norm(url):
    """github blob / tree / raw urls of one file -> one key (dedupe by url)"""
    g = gh(url or "")
    if g and g[2]:
        return f"gh:{g[0]}/{g[2]}".lower()
    return urllib.parse.unquote(url or "").rstrip("/").lower()


def classify(subject, url, known_urls):
    """-> (kind_guess, keep, reason)"""
    low = urllib.parse.unquote(url).lower()
    known_urls = {norm(u) for u in known_urls}
    url_n = norm(url)
    words = SUBJECT_WORDS[subject]
    if "/results/" in low or "gpt-4" in low or "gpt_4" in low:
        return "model-output", False, "a model's answers to the questions (evaluation output), not a question source"
    if url_n in known_urls:
        return "known", False, "already a source (dedupe by url)"
    g0 = gh(url)
    if g0 and g0[0].lower() == "dxathing/gaokao-math-problems-compilation" and g0[2]:
        path = g0[2].lower()
        if "/releases/download/" in low:
            pass   # the compiled pdfs (all papers + answers) -> judged below
        elif re.match(r"content/20\d\d/beijing[^/]*\.tex$", path):
            pass
        elif path.startswith("content/"):
            return "paper", False, "other province's / national paper (Beijing only for rank-1 papers; national practice comes from GAOKAO-Bench/MM db)"
        else:
            return "meta", False, "typesetting source (figure redraws, templates, indexes, styles): not a question source"
    if any(n in low for n in NOISE):
        return "reference", False, "licence / citation / publisher homepage / image cdn: no questions"
    if low.rstrip("/").count("/") <= 2 and not gh(url):
        return "homepage", False, "site homepage: no document"
    g = gh(url)
    if g and not g[2]:
        return "repo", True, None
    name = low.rsplit("/", 1)[-1]
    years = [int(y) for y in re.findall(r"(?<!\d)(19[5-9]\d|20[0-4]\d)(?!\d)", low)]
    if name.endswith((".png", ".jpg", ".jpeg", ".gif", ".svg")):
        return "image", False, "image file: belongs to a document, not a source"
    if name in ("license", "readme.md", "readme_en.md", "readme_ja.md") or name.endswith((".py", ".sh", ".yml", ".toml", ".css", ".js")):
        return "meta", False, "repository metadata / code, no questions"
    is_doc = name.endswith((".pdf", ".json", ".tex", ".jsonl", ".md", ".html"))
    if not is_doc:
        return "page", False, "not a document link"
    subj_hit = any(w in low for w in words) or subject == "math" and ("compilation" in low or "gaokao-math" in low)
    if not subj_hit and not (g and g[0] == "deekur/gaokaomath"):
        return "other-subject", False, f"not {subject}"
    if years and not any(y in YEARS for y in years):
        return "paper", False, f"year {years[0]} outside the 10-year window 2016-2026 (owner ruling 2026-11-30)"
    if "春季" in low:
        return "paper", False, "spring gaokao (Beijing stopped it after 2005; not the paper the student sits)"
    if "北京" in low or "beijing" in low:
        return "paper", True, None
    if "/releases/download/" in low and "compilation" in low:
        return "answers", True, None
    if name.endswith(".json") and ("gaokao" in low or "bench" in low):
        return "db", True, None
    if g and g[0] == "deekur/gaokaomath":
        return "paper", False, "other province's paper (Beijing only for rank-1 papers)"
    return "other", False, "no subject/region/exam marker"


def sid_for(kind, url, subject):
    name = urllib.parse.unquote(url).rsplit("/", 1)[-1]
    y = re.search(r"(20\d\d)", url)
    if kind == "paper" and name.endswith(".tex") and y:
        return f"dx-bjgk-{y.group(1)}" + ("-li" if "science" in name else "-wen" if "liberal" in name else "")
    if kind == "paper":
        tail = "-li" if "理" in name else "-wen" if "文" in name else ""
        return f"bjgk-{y.group(1)}{tail}" if y else "h-" + hashlib.sha1(url.encode()).hexdigest()[:8]
    if kind == "answers":
        return "h-" + re.sub(r"[^a-z0-9]+", "-", name.lower().rsplit(".", 1)[0]).strip("-")[:40]
    return "h-" + re.sub(r"[^a-z0-9]+", "-", (name.lower().rsplit(".", 1)[0] + "-" + (y.group(1) if y else ""))).strip("-")[:40]


def fetch(subject, link, rows, shas, lic):
    kind = link["kind_guess"]
    sid = sid_for(kind, link["url"], subject)
    if sid in rows:
        sid += "-h"
    name = urllib.parse.unquote(link["url"]).rsplit("/", 1)[-1]
    ext = name.rsplit(".", 1)[-1].lower()
    meta = dict(title=f"harvested: {name} ({link['anchor']})", kind="db" if ext in ("json", "tex") else "pdf-digital",
                rank={"paper": 1, "answers": 2, "db": 5}.get(kind, 6), year=None, region="beijing" if kind == "paper" else "national",
                url=link["url"], license=lic or "personal study (hskb); see origin", note=f"C.4 harvest depth {link['depth']} from {link['from_source']}")
    y = re.search(r"(20\d\d)", link["url"])
    if y and kind == "paper":
        meta["year"] = int(y.group(1))
    row = kb_fetch.add_file(subject, sid, link["url"], name="paper." + ext if kind == "paper" else name.replace(" ", "_"), **meta)
    if row["sha256"] in shas:   # dedupe by content
        src = shas[row["sha256"]]
        subprocess.run(["rm", "-rf", str(KB / subject / "raw" / sid)])
        drop(subject, sid)
        return None, f"same sha256 as source {src}"
    if ext == "pdf" and not kb_fetch.has_text(KB / subject / row["path"]):
        row["kind"] = "pdf-scan"
        kb_fetch.upsert(subject, row)
    return row, None


def drop(subject, sid):
    f = KB / subject / "sources.jsonl"
    rs = [json.loads(l) for l in f.read_text().splitlines() if l.strip()]
    f.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rs if r["id"] != sid), encoding="utf-8")


def harvest(subject, max_depth=3, dry=False):
    lf = KB / subject / "links.jsonl"
    links = {json.loads(l)["url"]: json.loads(l) for l in lf.read_text().splitlines() if l.strip()} if lf.exists() else {}
    rows = {json.loads(l)["id"]: json.loads(l) for l in (KB / subject / "sources.jsonl").read_text().splitlines() if l.strip()}
    todo = [r for r in rows.values() if r.get("status") == "fetched"]
    harvested = {l["from_source"] for l in links.values()}
    todo = [r for r in todo if r["id"] not in harvested]
    report = []
    for depth in range(1, max_depth + 1):
        if not todo:
            break
        known = {r.get("url") for r in rows.values() if r.get("url")}
        shas = {r["sha256"]: r["id"] for r in rows.values() if r.get("sha256")}
        for r in rows.values():   # every stored file counts (db sources keep several files under raw/<id>/)
            d = KB / subject / "raw" / r["id"]
            if r.get("status") == "fetched" and d.exists():
                for f in d.rglob("*"):
                    if f.is_file() and f.stat().st_size < 200_000_000:
                        shas.setdefault(hashlib.sha256(f.read_bytes()).hexdigest(), r["id"])
        found, new_links = 0, []
        for r in todo:
            for u, anchor in links_of(subject, r):
                found += 1
                if u in links:
                    continue
                kg, keep, why = classify(subject, u, known)
                links[u] = {"url": u, "from_source": r["id"], "anchor": anchor, "kind_guess": kg, "depth": depth,
                            "status": "queued" if keep else "skipped", "reason": why}
                if keep:
                    new_links.append(links[u])
        # a repo is a directory: expand it into its files (same depth), classify those
        for l in [l for l in new_links if l["kind_guess"] == "repo"]:
            files, lic = expand_repo(gh(l["url"])[0])
            l.update(status="skipped", reason=f"repository expanded into {len(files)} file links (licence {lic})")
            for u, anchor in files:
                if u in links:
                    continue
                kg, keep, why = classify(subject, u, known)
                links[u] = {"url": u, "from_source": l["from_source"], "anchor": anchor, "kind_guess": kg, "depth": depth,
                            "status": "queued" if keep else "skipped", "reason": why, "license": lic}
                if keep:
                    new_links.append(links[u])
        kept = [l for l in new_links if l["status"] == "queued"]
        fetched, new_rows = 0, []
        for l in kept:
            if dry:
                continue
            try:
                row, why = fetch(subject, l, rows, shas, l.get("license"))
            except SystemExit as e:
                l.update(status="skipped", reason=f"download failed: {e}")
                continue
            if row is None:
                l.update(status="skipped", reason=why)
                continue
            l.update(status="fetched", source_id=row["id"], reason=None)
            rows[row["id"]] = row; shas[row["sha256"]] = row["id"]
            fetched += 1; new_rows.append(row)
        line = f"round {depth}: links found {found} / kept {len(kept)} / fetched {fetched} / new sources {len(new_rows)}"
        print(line); report.append(line)
        lf.write_text("".join(json.dumps({k: v for k, v in x.items() if v is not None}, ensure_ascii=False) + "\n"
                              for x in links.values()), encoding="utf-8")
        todo = new_rows
    stop = "fixed point (last round added 0 in-scope sources)" if not todo else f"depth {max_depth} reached"
    print("stop:", stop)
    rf = KB / subject / "harvest.md"
    rf.write_text("# C.4 link harvest -- " + subject + "\n\n" + "\n".join(f"- {x}" for x in report) + f"\n- stop: {stop}\n",
                  encoding="utf-8")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("subject")
    ap.add_argument("--max-depth", type=int, default=3)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    harvest(a.subject, a.max_depth, a.dry_run)

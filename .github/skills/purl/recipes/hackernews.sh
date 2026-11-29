#!/usr/bin/env bash
# hackernews.sh items|text -- plan 160 A.1.
#   items          stdin = Algolia /search body -> JSONL per story {url: items/<id>, name: hn_<id>, meta: {...}};
#                  a story linking a github repo / arxiv paper is followed by {url: <link>, name: github_<o>__<r> |
#                  arxiv_<id>, ext: html} (the join key: same stem as the github / arxiv recipes).
#   text FILE      FILE = DIR/hn_<id>.prg.json (Algolia /items/<id>: story + nested comments) -> DIR/hn_<id>.md =
#                  YAML front matter (numbers from the item, else the search hit in $PURL_ITEM .meta) + comments.
set -euo pipefail
case "${1:-}" in
  items) exec python3 -c '
import sys, json, re
body = sys.stdin.read().strip()
hits = json.loads(body).get("hits", []) if body else []
gh = re.compile(r"^https?://(?:www\.)?github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?(?:[/?#]|$)")
ax = re.compile(r"^https?://(?:www\.|export\.)?arxiv\.org/(?:abs|pdf|html)/([a-z-]*/?\d{4}\.\d{4,5}|[a-z-]+/\d{7})(?:v\d+)?")
seen = set()
for h in hits:
    oid = str(h.get("objectID") or "")
    if not oid: continue
    url = h.get("url") or ""
    meta = {k: h.get(k) for k in ("title", "url", "points", "num_comments", "created_at", "objectID")}
    link = None
    m = gh.match(url)
    if m and m.group(1).lower() not in ("orgs", "topics", "features", "sponsors"):
        meta["github"] = m.group(1) + "/" + m.group(2)
        link = {"url": "https://github.com/" + meta["github"], "name": "github_" + m.group(1) + "__" + m.group(2), "ext": "html"}
    m = ax.match(url)
    if m:
        meta["arxiv"] = m.group(1)
        link = {"url": "https://arxiv.org/abs/" + m.group(1), "name": "arxiv_" + m.group(1).replace("/", "_"), "ext": "html"}
    print(json.dumps({"url": "https://hn.algolia.com/api/v1/items/" + oid, "name": "hn_" + oid, "meta": meta}))
    if link and link["url"] not in seen:
        seen.add(link["url"]); print(json.dumps(link))
' ;;
  text) [ -s "${2:-}" ] || { echo "usage: hackernews.sh text FILE.prg.json" >&2; exit 2; }
    case "$2" in *.prg.json) ;; *) exit 0 ;; esac   # a joined github/arxiv page: bin2md reads it as is
    exec python3 - "$2" <<'PY'
import sys, json, os, re, html
f = sys.argv[1]; out = f[:-len(".prg.json")] + ".md" if f.endswith(".prg.json") else f + ".md"
try: it = json.load(open(f, encoding="utf-8"))
except Exception as e: sys.exit(f"hackernews.sh: not JSON: {f}: {e}")
if not isinstance(it, dict) or it.get("id") is None: sys.exit(f"hackernews.sh: no story in {f}")
meta = (json.loads(os.environ.get("PURL_ITEM") or "{}").get("meta") or {})
def text(h): return html.unescape(re.sub(r"<[^>]+>", "", re.sub(r"<p>", "\n\n", h or ""))).strip()
comments = []
def walk(n, d):
    for c in n.get("children") or []:
        if c.get("type") == "comment" and c.get("text"):
            comments.append(f"{'  ' * d}- {c.get('author') or '?'}: " + text(c["text"]).replace("\n", "\n" + "  " * (d + 1)))
        walk(c, d + 1)
walk(it, 0)
oid = str(it.get("id"))
fm = {"title": it.get("title") or meta.get("title"), "url": it.get("url") or meta.get("url"),
      "points": it.get("points") if it.get("points") is not None else meta.get("points"),
      # num_comments: the search hit's count (HN's own); else the comments in this tree
      "num_comments": meta.get("num_comments") if meta.get("num_comments") is not None else len(comments),
      "created_at": it.get("created_at") or meta.get("created_at"), "objectID": oid,
      "hn": f"https://news.ycombinator.com/item?id={oid}", "source": "hackernews"}
for k in ("github", "arxiv"):
    if meta.get(k): fm[k] = meta[k]
lines = ["---"] + [f"{k}: {json.dumps(v, ensure_ascii=False)}" for k, v in fm.items()] + ["---", "", f"# {fm['title']}", ""]
if fm["url"]: lines += [f"Link: {fm['url']}", ""]
if it.get("text"): lines += [text(it["text"]), ""]
lines += [f"## Comments ({len(comments)})", ""] + comments
open(out + ".tmp", "w", encoding="utf-8").write("\n".join(lines) + "\n"); os.replace(out + ".tmp", out)
PY
  ;;
  *) echo "usage: hackernews.sh items < search.json | hackernews.sh text FILE.prg.json" >&2; exit 2 ;;
esac

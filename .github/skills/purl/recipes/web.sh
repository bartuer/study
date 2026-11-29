#!/usr/bin/env bash
# web.sh items -- Bing RSS (stdin) -> JSONL {url,name,title} per <item> (plan 106 G.2).
# jq cannot read XML, so this is the recipe's one shell file; python3 stdlib (xml.etree) parses it,
# which decodes entities and CDATA that a sed pass would get wrong.  The channel's own <link>
# (bing.com/search) is not an <item>, so it is never emitted.  Duplicate urls are dropped.
set -euo pipefail
[ "${1:-}" = items ] || { echo "usage: web.sh items < rss.xml" >&2; exit 2; }
exec python3 -c '
import sys, json, re, xml.etree.ElementTree as ET
from urllib.parse import urlsplit
root = ET.fromstring(sys.stdin.buffer.read())
seen = set()
for it in root.iter("item"):
    url = (it.findtext("link") or "").strip()
    if not url.startswith(("http://", "https://")) or url in seen:
        continue
    seen.add(url)
    u = urlsplit(url)
    stem = re.sub(r"[^A-Za-z0-9._-]+", "_", (u.netloc + u.path).rstrip("/")).strip("._")
    print(json.dumps({"url": url, "name": stem or u.netloc, "title": (it.findtext("title") or "").strip()}))
'

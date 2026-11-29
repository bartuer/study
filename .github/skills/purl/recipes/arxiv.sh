#!/usr/bin/env bash
# arxiv.sh items -- arXiv API Atom feed (stdin) -> JSONL {url,name,title} per <entry> (plan 106 C.2).
# jq cannot read XML, so this is the recipe's one shell file; python3 stdlib (xml.etree) parses it.
# pdf link = the entry's <link title="pdf"> (arxiv.py Result._get_pdf_url); name = the arXiv id with
# version (abs/<id> of <id>), old-style ids keep their archive (quant-ph/0201082v1 -> quant-ph_0201082v1
# after purl's name normalisation).  Entries without a pdf link are dropped.
set -euo pipefail
[ "${1:-}" = items ] || { echo "usage: arxiv.sh items < atom.xml" >&2; exit 2; }
exec python3 -c '
import sys, json, xml.etree.ElementTree as ET
A = "{http://www.w3.org/2005/Atom}"
root = ET.fromstring(sys.stdin.buffer.read())
seen = set()
for e in root.iter(A + "entry"):
    pdf = [l.get("href") for l in e.findall(A + "link") if l.get("title") == "pdf" and l.get("href")]
    if not pdf:
        continue
    url = pdf[0].replace("http://", "https://", 1)
    if url in seen:
        continue
    seen.add(url)
    eid = (e.findtext(A + "id") or "").strip()
    name = eid.split("/abs/", 1)[1] if "/abs/" in eid else url.rsplit("/pdf/", 1)[-1]
    title = " ".join((e.findtext(A + "title") or "").split())
    print(json.dumps({"url": url, "name": name, "title": title}))
'

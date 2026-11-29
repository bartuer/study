#!/usr/bin/env bash
# openalex.sh text FILE -- plan 160 A.2. FILE = DIR/oa_<W>.prg.json (an OpenAlex work) -> DIR/oa_<W>.md =
# YAML front matter (cited_by_count, year, concepts, topics, doi, arxiv join key) + the abstract rebuilt
# from abstract_inverted_index.
set -euo pipefail
[ "${1:-}" = text ] && [ -s "${2:-}" ] || { echo "usage: openalex.sh text FILE.prg.json" >&2; exit 2; }
exec python3 - "$2" <<'PY'
import sys, json, os, re
f = sys.argv[1]; out = f[:-len(".prg.json")] + ".md" if f.endswith(".prg.json") else f + ".md"
try: w = json.load(open(f, encoding="utf-8"))
except Exception as e: sys.exit(f"openalex.sh: not JSON: {f}: {e}")
if not isinstance(w, dict) or not w.get("id"): sys.exit(f"openalex.sh: no work in {f}")
inv = w.get("abstract_inverted_index") or {}
abstract = " ".join(t for _, t in sorted((p, t) for t, ps in inv.items() for p in ps))
doi = re.sub(r"^https?://doi\.org/", "", w.get("doi") or "") or None
arxiv = None
m = re.match(r"10\.48550/arxiv\.(.+)$", doi or "", re.I)
if m: arxiv = m.group(1)
for loc in w.get("locations") or []:
    if arxiv: break
    m = re.match(r"https?://(?:www\.)?arxiv\.org/(?:abs|pdf)/(.+?)(?:v\d+)?(?:\.pdf)?$", (loc or {}).get("landing_page_url") or "")
    if m: arxiv = m.group(1)
fm = {"title": w.get("title"), "openalex": w["id"].rsplit("/", 1)[-1], "doi": doi,
      "publication_year": w.get("publication_year"), "cited_by_count": w.get("cited_by_count"),
      "concepts": [c.get("display_name") for c in (w.get("concepts") or [])][:8],
      "topics": [t.get("display_name") for t in (w.get("topics") or [])][:3],
      "arxiv": arxiv, "source": "openalex"}
lines = ["---"] + [f"{k}: {json.dumps(v, ensure_ascii=False)}" for k, v in fm.items()] + ["---", "", f"# {fm['title']}", ""]
lines += [abstract or "(no abstract)"]
open(out + ".tmp", "w", encoding="utf-8").write("\n".join(lines) + "\n"); os.replace(out + ".tmp", out)
PY

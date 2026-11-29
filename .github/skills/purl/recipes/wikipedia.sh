#!/usr/bin/env bash
# wikipedia.sh text FILE -- fetch.post (106 Z fixup): FILE = DIR/<title>.prg.json (the TextExtracts JSON,
# kept under a .prg. name so bin2md skips it and the sha256 re-run skip still holds); writes DIR/<title>.md =
# "# Title", the article URL, then the plain-text extract.  prg ask reads that .md, not the JSON wrapper.
set -euo pipefail
[ "${1:-}" = text ] && [ -s "${2:-}" ] || { echo "usage: wikipedia.sh text FILE.prg.json" >&2; exit 2; }
out="${2%.prg.json}.md"
jq -er '.query.pages[0] | select(.extract != null and .extract != "")
  | "# \(.title)\n\nSource: https://en.wikipedia.org/wiki/\(.title | gsub(" "; "_") | @uri)\n\n\(.extract)"' "$2" > "$out.tmp" \
  || { rm -f "$out.tmp"; echo "wikipedia.sh: no extract in $2" >&2; exit 1; }
mv "$out.tmp" "$out"

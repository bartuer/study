#!/usr/bin/env bash
# ado.sh unpack FILE -- DIR/<artifact>.prg.zip -> DIR/.purl/<artifact>/ tree + flat links (plan 106 I.2),
# run by purl as fetch.post.
# - python3 -m zipfile -e, not unzip (absent on the boxes).
# - The tree is replaced, so a re-fetched zip never leaves stale files.
# - bin2md --corpus DIR does NOT recurse, so every non-empty document file of the tree is hard-linked flat as
#   DIR/<artifact>__<path__with__dunders> -- what bin2md reads. Only text/office kinds (DOC_RE): others
#   would be UnsupportedFormat ok:false rows in bin2md's output.
# - The .prg. infix on the zip keeps bin2md from reading it.
set -euo pipefail
[ "${1:-}" = unpack ] && [ -s "${2:-}" ] || { echo "usage: ado.sh unpack FILE.prg.zip" >&2; exit 2; }
f="$2"; d="${f%.zip}"; d="${d%.prg}"; dir="$(dirname "$d")"; stem="$(basename "$d")"
# 106 Q.2: the tree lives in DIR/.purl/<stem>/ (a dot-path: prg-silo and bin2md skip it), so DIR holds only the flat
# links -- a tree beside them was walked by prg-silo too and every link "collided" with its tree twin.
rm -rf "$d"; d="$dir/.purl/$stem"; mkdir -p "$dir/.purl"   # rm: a pre-Q.2 tree at DIR/<stem>/
DOC_RE='\.(md|markdown|txt|log|rst|csv|tsv|json|jsonl|html|htm|xml|yaml|yml|pdf|docx|pptx|xlsx|doc|xls|ppt|rtf|odt)$'
rm -rf "$d.tmp"; mkdir -p "$d.tmp"
python3 -m zipfile -e "$f" "$d.tmp"
rm -rf "$d"; mv "$d.tmp" "$d"
find "$dir" -maxdepth 1 -type f -name "${stem}__*" ! -name '*.prg.*' -delete   # links from a previous zip
n=0
while IFS= read -r p; do
  n=$((n + 1)); ln -f "$d/$p" "$dir/${stem}__$(printf '%s' "$p" | sed 's#/#__#g; s#[^A-Za-z0-9._-]#_#g; :p; s#\.prg\.#_prg.#; tp')"   # .prg. = bin2md's own outputs, skipped
done < <(cd "$d" && find . -type f -size +0 | sed 's#^\./##' | grep -iE "$DOC_RE" || true)
# 106 Q.4: a tree with 0 docs adds nothing prg can read -> drop it; rc 3 makes purl write the fail row "... 0 docs"
[ "$n" -gt 0 ] || { rm -rf "$d"; echo "0 docs" >&2; exit 3; }

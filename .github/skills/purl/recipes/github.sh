#!/usr/bin/env bash
# github.sh unpack FILE -- DIR/<o>__<r>.prg.tar.gz -> DIR/.purl/<o>__<r>/ tree + flat doc links (plan 106 E.2),
# run by purl as fetch.post.
# - tar xz, not unzip (absent on the boxes); --strip-components=1 drops GitHub's <o>-<r>-<sha>/ prefix.
# - The tree is replaced, so a re-fetched tarball never leaves files the new one deleted.
# - bin2md --corpus DIR does NOT recurse (measured: DIR/sub/x.md is not read), so every document file of
#   the tree is also hard-linked flat as DIR/<o>__<r>__<path__with__dunders>.<ext> -- what bin2md reads.
#   Docs only (DOC_RE below = the kinds bin2md converts); source code stays in the tree.
# - The .prg. infix on the tarball keeps bin2md from reading it (UnsupportedFormat otherwise).
set -euo pipefail
[ "${1:-}" = unpack ] && [ -s "${2:-}" ] || { echo "usage: github.sh unpack FILE.prg.tar.gz" >&2; exit 2; }
f="$2"; d="${f%.tar.gz}"; d="${d%.prg}"; dir="$(dirname "$d")"; stem="$(basename "$d")"
# 106 Q.2: the tree lives in DIR/.purl/<stem>/ (a dot-path: prg-silo and bin2md skip it), so DIR holds only the flat
# links -- a tree beside them was walked by prg-silo too and every link "collided" with its tree twin.
rm -rf "$d"; d="$dir/.purl/$stem"; mkdir -p "$dir/.purl"   # rm: a pre-Q.2 tree at DIR/<stem>/
DOC_RE='\.(md|markdown|txt|rst|adoc|org|csv|pdf|docx|pptx|xlsx|doc|xls|ppt|rtf|odt)$'
rm -rf "$d.tmp"; mkdir -p "$d.tmp"
tar xzf "$f" -C "$d.tmp" --strip-components=1 --no-same-owner
rm -rf "$d"; mv "$d.tmp" "$d"
find "$dir" -maxdepth 1 -type f -name "${stem}__*" ! -name '*.prg.*' -delete   # links from a previous tarball
n=0
while IFS= read -r p; do
  n=$((n + 1)); ln -f "$d/$p" "$dir/${stem}__$(printf '%s' "$p" | sed 's#/#__#g; s#[^A-Za-z0-9._-]#_#g; :p; s#\.prg\.#_prg.#; tp')"   # .prg. = bin2md's own outputs, skipped
done < <(cd "$d" && find . -type f -size +0 | sed 's#^\./##' | grep -iE "$DOC_RE" || true)
# 106 Q.4: a tree with 0 docs adds nothing prg can read -> drop it; rc 3 makes purl write the fail row "... 0 docs"
[ "$n" -gt 0 ] || { rm -rf "$d"; echo "0 docs" >&2; exit 3; }
# 160 A.3: the search hit's numbers (PURL_ITEM .meta from the items jq) -> DIR/<stem>__purl.md front matter, written
# after the link loop (which deletes ${stem}__* first). commits_90d only with PURL_GH_COMMITS=1 (1 core request).
meta="$(jq -c '.meta // empty' <<<"${PURL_ITEM:-{\}}" 2>/dev/null || true)"
if [ -n "$meta" ]; then
  c90=null
  if [ "${PURL_GH_COMMITS:-}" = 1 ]; then
    fn="$(jq -r '.full_name // empty' <<<"$meta")"; since="$(date -u -d '90 days ago' +%Y-%m-%dT%H:%M:%SZ)"
    h="$(mktemp)"; b="$(curl -sS --fail -D "$h" -H 'Accept: application/vnd.github+json' -H 'User-Agent: purl' \
          ${GITHUB_TOKEN:+-H "Authorization: Bearer $GITHUB_TOKEN"} \
          "https://api.github.com/repos/$fn/commits?since=$since&per_page=1" 2>/dev/null)" && {
      last="$(grep -i '^link:' "$h" | grep -o 'page=[0-9]*>; rel="last"' | grep -o '[0-9]*' || true)"
      c90="${last:-$(jq 'length' <<<"$b" 2>/dev/null || echo null)}"; }
    rm -f "$h"
  fi
  jq -r --argjson c "$c90" '
    def y: tojson;
    "---", (to_entries[] | select(.key != "description") | "\(.key): \(.value | y)"),
    (if $c != null then "commits_90d: \($c)" else empty end), "source: \"github\"", "---", "",
    "# \(.full_name)", "", (.description // "")' <<<"$meta" > "$dir/${stem}__purl.md.tmp"
  mv "$dir/${stem}__purl.md.tmp" "$dir/${stem}__purl.md"
fi

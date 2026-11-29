#!/usr/bin/env bash
# onedrive.sh items -- plan 106 J: OneDrive files whose NAME contains QUERY, mount first, MS Graph second.
# Run by purl as search.items (stdin = GET /me/drive?$select=webUrl body, env PURL_Q = query); stdout JSONL {url,name,ext}.
# 106 R(a): the mount path never reads stdin, so a failed Graph GET (PURL_SEARCH_RC != 0, empty body) still finds files.
# - Mount: PURL_ONEDRIVE_MOUNT, else the first /mnt/c/Users/*/OneDrive - Microsoft (WSL).  find -iname '*Q*' (MEASURED
#   ~3 s over the drive); urls are file:// -- curl reads them in the same one-config fetch, the Bearer header is ignored.
# - Graph (no mount): POST /v1.0/search/query driveItem with KQL `Q path:"<my drive webUrl>"`.  MEASURED: the
#   /me/drive/root/search(q=) index MISSES files that search/query finds; path: keeps hits on MY drive (others' shared
#   files rank in otherwise).  Hits are filtered to files whose name contains Q (search/query also matches content:
#   json/zip/log rows), the same predicate as the mount find -> the same files either way.  url = /drives/{d}/items/{i}/content
#   (302 to a pre-authed download; curl -L, the Bearer goes only to graph.microsoft.com -- MEASURED byte-identical to the mount).
# - Token: the same fleet-token.sh graph verb purl used (PURL_TOKEN_CMD overrides), never written anywhere.
# - Both modes sort by name, so -n N picks the same N.
set -euo pipefail
[ "${1:-}" = items ] || { echo "usage: onedrive.sh items  (stdin: /me/drive body, env PURL_Q)" >&2; exit 2; }
Q="${PURL_Q:?PURL_Q unset}"
body="$(cat)"
M="${PURL_ONEDRIVE_MOUNT:-}"
if [ -z "$M" ]; then
  for d in /mnt/c/[Uu]sers/*/"OneDrive - Microsoft"; do [ -d "$d" ] && { M="$d"; break; }; done
fi
if [ -n "$M" ] && [ -d "$M" ]; then
  echo "onedrive: mount $M" >&2
  find "$M" -type f -iname "*$Q*" ! -name '~$*' -print0 2>/dev/null | sort -z \
    | jq -Rrs --arg m "$M" 'split("\u0000")[] | select(. != "")
        | (split("/") | last) as $b
        | {url: ("file://" + (split("/") | map(@uri) | join("/"))),
           name: ($b | sub("\\.[^.]*$"; "")),
           ext: ($b | if test("\\.[A-Za-z0-9]+$") then capture("\\.(?<e>[A-Za-z0-9]+)$").e | ascii_downcase else "bin" end)}
        | tojson'
  exit 0
fi
echo "onedrive: no mount (${PURL_ONEDRIVE_MOUNT:-auto}); MS Graph search/query" >&2
[ "${PURL_SEARCH_RC:-0}" = 0 ] || { echo "onedrive: no mount and GET /me/drive failed (curl ${PURL_SEARCH_RC}) -- check the graph token (fleet-token.sh graph --decode: appid d3590ed6, Files.Read.All)" >&2; exit 1; }
W="$(jq -r '.webUrl // empty' <<<"$body" 2>/dev/null)"
[ -n "$W" ] || { echo "onedrive: /me/drive returned no webUrl" >&2; exit 1; }
BIN="$(cd "$(dirname "$0")/../bin" && pwd)"   # recipes/ -> purl/bin (vendored, self-contained)
TOK="$(${PURL_TOKEN_CMD:-$BIN/fleet-token.sh} graph 2>/dev/null | tr -d '\r\n')"
[ -n "$TOK" ] || { echo "onedrive: empty graph token" >&2; exit 1; }
req="$(jq -nc --arg q "$Q path:\"$W\"" \
  '{requests: [{entityTypes: ["driveItem"], query: {queryString: $q}, from: 0, size: 200,
                fields: ["id", "name", "size", "file", "parentReference"]}]}')"
printf 'header = "Authorization: Bearer %s"\n' "$TOK" \
  | curl -sS --fail --retry 3 -K - -H 'Content-Type: application/json' --data-binary "$req" \
      https://graph.microsoft.com/v1.0/search/query \
  | jq -c --arg q "$Q" '[.value[]?.hitsContainers[]?.hits[]?.resource
        | select(.file != null and .id != null and .parentReference.driveId != null)
        | select(.name | ascii_downcase | contains($q | ascii_downcase))]
      | unique_by(.parentReference.driveId + "/" + .id) | sort_by(.name)[]
      | {url: "https://graph.microsoft.com/v1.0/drives/\(.parentReference.driveId)/items/\(.id)/content",
         name: (.name | sub("\\.[^.]*$"; "")),
         ext: (.name | if test("\\.[A-Za-z0-9]+$") then capture("\\.(?<e>[A-Za-z0-9]+)$").e | ascii_downcase else "bin" end),
         size: .size}'

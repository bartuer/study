#!/usr/bin/env bash
# loc.sh -- plan 106 R.1/R.2: mirror ONE local path or OneDrive/SharePoint URL into TARGET (purl.sh's
# <short>_<hex8> dir).  Called by purl.sh as `loc.sh path|url SRC TARGET` (SRC canonical: /mnt/<d>/.. or the URL).
#   path  rsync -a --delete SRC TARGET (a folder mirrors its tree; a file lands as TARGET/<name>).  No local
#         /mnt/<d> (a container) -> rsync over ssh from $PURL_HOST (default `host`, MEASURED: officeagent-dev
#         `ssh host` = the WSL distro, which has /mnt/c).  A rerun copies only changed files (rsync quick check).
#   url   (a) a personal OneDrive URL .../personal/<u>/Documents/<rel> whose <rel> is under a synced mount
#         /mnt/c/users/*/OneDrive - Microsoft (local, or on $PURL_HOST) -> `path` on it.  PURL_SHARE_MOUNT=0 skips (a).
#         (b) MS Graph: GET /shares/u!<base64url(URL)>/driveItem (+ /children, recursive, @odata.nextLink) ->
#         @microsoft.graph.downloadUrl per file; a file whose size+mtime equal the remote's is skipped; a local
#         file the remote no longer has is removed (the same mirror as rsync --delete).
#         from: https://learn.microsoft.com/graph/api/shares-get (encoding: "u!" + base64url, no padding),
#         https://learn.microsoft.com/graph/api/driveitem-list-children ; token = fleet-token.sh graph (as onedrive.sh).
#         (c) any other http(s) URL (not sharepoint/1drv.ms/onedrive.live.com) -> do_page: that ONE page/file.
# Never touches *.prg.* (purl.prg.jsonl and prg's sidecars) nor dot-files in TARGET.
# Stdout: purl's summary JSON {src,query,dir,items,fetched,skipped,files}; TARGET/purl.prg.jsonl one row per file.
# Exit 0 >= 1 file, 1 none / source missing, 3 empty token.
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"; BIN="$HERE/../bin"
MODE="$1" SRC="$2" TGT="$3" ORIG="${4:-$2}"
H="${PURL_HOST:-host}"
die() { echo "loc: $2" >&2; exit "$1"; }
mkdir -p "$TGT" || die 1 "cannot create $TGT"
now="$(date -u +%FT%TZ)"

manifest() {  # SRCKIND URLBASE FETCHED -> rewrite TARGET/purl.prg.jsonl, print summary, exit
  local kind="$1" base="$2" fetched="$3" n
  ( cd "$TGT" && find . -type f ! -name '*.prg.*' ! -path '*/.*' -print0 | sort -z | while IFS= read -r -d '' f; do
      f="${f#./}"; enc=false
      # an Office file that is an OLE2 container (D0CF11E0) is a sensitivity-label / IRM encrypted package (MEASURED
      # 2026-10-18: every xlsx/docx/pptx in a OneDrive-synced folder of this tenant, via mount AND via Graph) -> bin2md
      # cannot read it; say so per file instead of a silent empty corpus.
      case "${f,,}" in *.xlsx|*.xlsm|*.docx|*.pptx) [ "$(head -c4 "$f" | od -An -tx1 | tr -d ' \n')" = d0cf11e0 ] && enc=true ;; esac
      $enc && echo "loc: WARN encrypted Office file (sensitivity label / IRM), prg cannot read it: $f" >&2
      jq -nc --argjson enc $enc --arg src "$kind" --arg q "$ORIG" --arg u "$base/$f" --arg f "$f" --argjson b "$(stat -c %s "$f")" \
         --arg s "$(sha256sum "$f" | cut -d' ' -f1)" --arg t "$now" \
         '{src: $src, query: $q, url: $u, file: $f, bytes: $b, http: 200, sha256: $s, t: $t} + (if $enc then {fail: "encrypted (sensitivity label / IRM)"} else {} end)'
    done ) > "$TGT/purl.prg.jsonl.tmp" && mv "$TGT/purl.prg.jsonl.tmp" "$TGT/purl.prg.jsonl"
  n="$(wc -l < "$TGT/purl.prg.jsonl")"
  # a changed tree bumps TARGET's mtime: rsync -a keeps the source mtimes, and prg-silo rebuilds on `-newer .built`
  [ "$fetched" -gt 0 ] && touch "$TGT"
  jq -nc --arg src "$kind" --arg q "$ORIG" --arg dir "$TGT" --argjson n "$n" --argjson f "$fetched" \
     '{src: $src, query: $q, dir: $dir, items: $n, fetched: $f, skipped: ($n - $f), files: $n}'
  echo "purl $kind done $n files, $fetched fetched -> $TGT" >&2
  [ "$n" -gt 0 ]; exit $?
}

do_path() {  # P (canonical) -> rsync into TGT
  local P="$1" rem="" isdir=0 out
  if [ -e "$P" ]; then [ -d "$P" ] && isdir=1
  elif [[ "$P" == /mnt/[a-z]/* ]] && [ ! -d "${P:0:6}" ]; then
    rem="$H:"; command -v ssh >/dev/null || die 1 "no /mnt/${P:5:1} here and no ssh for $H"
    ssh -o BatchMode=yes -o ConnectTimeout=10 "$H" "test -e $(printf %q "$P")" || die 1 "no such path on $H: $P"
    ssh -o BatchMode=yes -o ConnectTimeout=10 "$H" "test -d $(printf %q "$P")" && isdir=1
    echo "loc: no ${P:0:6} here; rsync from $H:$P" >&2
  else die 1 "no such path: $P"; fi
  [ $isdir = 1 ] && P="$P/"
  out="$(rsync -a -s --delete --exclude='*.prg.*' --exclude='.*' --itemize-changes ${rem:+-e "ssh -o BatchMode=yes"} \
         "$rem$P" "$TGT/")" || die 1 "rsync $rem$P failed"
  manifest path "file://${rem:+$H}${1}" "$(grep -c '^>f' <<<"$out" || true)"
}

do_page() {  # U: any http(s) URL that is not SharePoint/OneDrive -> ONE file in TGT (plan 106 T.2)
  # name = last URL path segment (else index.html); no extension -> from Content-Type; a rerun whose bytes hash
  # the same as the file already there counts fetched 0 (the file and its mtime are left alone).
  local U="$1" nm ct ext T; T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
  ct="$(curl -sS -L --fail --retry 3 --max-time 300 -A "${PURL_UA:-purl/1.0}" -o "$T/body" -w '%{content_type}' "$U")" \
    || die 1 "fetch failed: $U"
  nm="${U%%[?#]*}"; nm="${nm#*://}"; [[ "$nm" == */* ]] && nm="${nm##*/}" || nm=""
  nm="$(printf '%b' "${nm//%/\\x}" | tr -c 'A-Za-z0-9._+-' _)"; [ -n "$nm" ] || nm=index.html
  if [[ "$nm" != *.* ]]; then
    case "${ct,,}" in text/html*) ext=html ;; application/pdf*) ext=pdf ;; text/plain*) ext=txt ;; application/json*) ext=json ;;
      text/markdown*) ext=md ;; text/csv*) ext=csv ;; application/xml*|text/xml*) ext=xml ;; *) ext=bin ;; esac
    nm="$nm.$ext"
  fi
  nm="${nm//.prg./_prg.}"
  local fetched=1
  if [ -f "$TGT/$nm" ] && [ "$(sha256sum < "$TGT/$nm")" = "$(sha256sum < "$T/body")" ]; then fetched=0
  else mv "$T/body" "$TGT/$nm"; fi
  manifest page "${U%/*}" "$fetched"
}

do_url() {
  local U="$1" rel m
  [[ "$U" =~ ^https?://([^/]+\.)?(sharepoint(-df)?\.com|1drv\.ms|onedrive\.live\.com)(/|$) ]] || do_page "$U"
  if [ "${PURL_SHARE_MOUNT:-1}" != 0 ] && [[ "$U" =~ ^https://[^/]+-my\.sharepoint(-df)?\.com/personal/[^/]+/Documents/([^?#]+) ]]; then
    rel="$(printf '%b' "${BASH_REMATCH[2]//%/\\x}")"; rel="${rel%/}"
    for m in /mnt/c/[Uu]sers/*/"OneDrive - Microsoft"; do [ -e "$m/$rel" ] && do_path "$m/$rel"; done
    if [ ! -d /mnt/c ] && command -v ssh >/dev/null; then
      m="$(ssh -o BatchMode=yes -o ConnectTimeout=10 "$H" bash -s -- "$(printf %q "$rel")" <<'EOS' 2>/dev/null
for m in /mnt/c/[Uu]sers/*/"OneDrive - Microsoft"; do [ -e "$m/$1" ] && { echo "$m/$1"; break; }; done
EOS
)"
      [ -n "$m" ] && { echo "loc: OneDrive URL -> synced mount $H:$m" >&2; do_path "$m"; }
    fi
    echo "loc: '$rel' not under a synced OneDrive mount; MS Graph /shares" >&2
  fi
  local TOK G=https://graph.microsoft.com/v1.0 E T
  TOK="$(${PURL_TOKEN_CMD:-$BIN/fleet-token.sh} graph 2>/dev/null | tr -d '\r\n')"
  [ -n "$TOK" ] || die 3 "empty graph token (${PURL_TOKEN_CMD:-bin/fleet-token.sh} graph)"
  E="u!$(printf %s "$U" | base64 -w0 | tr '+/' '-_' | tr -d '=')"
  T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
  gget() { curl -sS --fail-with-body --retry 3 --max-time 60 -H "Authorization: Bearer $TOK" "$1"; }
  gget "$G/shares/$E/driveItem" > "$T/root" || die 1 "graph /shares failed: $(head -c 300 "$T/root")"
  # walk: one TSV row per file  relpath \t downloadUrl \t size \t lastModified
  walk() {  # DRIVE ITEM PREFIX
    local url="$G/drives/$1/items/$2/children?\$top=200"
    while [ -n "$url" ]; do
      gget "$url" > "$T/page" || die 1 "graph children failed: $(head -c 300 "$T/page")"
      jq -r --arg p "$3" --arg g "$G/drives/$1/items/" '.value[] | select(.file) | [$p + .name, (.["@microsoft.graph.downloadUrl"] // ($g + .id + "/content")), .size, .lastModifiedDateTime] | join("\u001f")' "$T/page"
      # this level's own sub list: a glob over "$T"/sub.* also re-read the PARENT's open list -> endless
      # recursion, "Too many open files" (MEASURED c01, chiz share with 2 subfolders)
      local s; s="$(mktemp "$T/sub.XXXXXX")"
      jq -r '.value[] | select(.folder) | [.id, .name] | @tsv' "$T/page" > "$s"
      url="$(jq -r '.["@odata.nextLink"] // empty' "$T/page")"
      while IFS=$'\t' read -r id nm; do walk "$1" "$id" "$3$nm/"; done < "$s"; rm -f "$s"
    done
  }
  local drv id
  drv="$(jq -r .parentReference.driveId "$T/root")" id="$(jq -r .id "$T/root")"
  if jq -e .folder "$T/root" >/dev/null; then walk "$drv" "$id" "" > "$T/files"
  else gget "$G/drives/$drv/items/$id" \
       | jq -r --arg g "$G/drives/$drv/items/" '[.name, (.["@microsoft.graph.downloadUrl"] // ($g + .id + "/content")), .size, .lastModifiedDateTime] | join("\u001f")' > "$T/files"; fi
  # skip key = the REMOTE size+mtime recorded at the last fetch (dot-file TGT/.purl.share.tsv), not the local
  # size: a labelled Office file downloads IRM-wrapped, so its bytes != the listed size (MEASURED: 38/49 refetched).
  local fetched=0 rp du sz lm L="$TGT/.purl.share.tsv"; touch "$L"
  while IFS=$'\x1f' read -r rp du sz lm; do
    [[ "$du" == https://* ]] || { echo "loc: no download url for $rp" >&2; continue; }
    local auth=(); [[ "$du" == "$G"/* ]] && auth=(-H "Authorization: Bearer $TOK")
    rp="${rp//.prg./_prg.}"
    if [ -f "$TGT/$rp" ] && grep -qxF "$rp"$'\t'"$sz"$'\t'"$lm" "$L"; then continue; fi
    mkdir -p "$TGT/$(dirname "$rp")"
    if curl -sS -L --fail --retry 3 --max-time "${PURL_MAX_TIME:-300}" "${auth[@]}" -o "$TGT/$rp.part" "$du" && mv "$TGT/$rp.part" "$TGT/$rp"; then
      touch -d "$lm" "$TGT/$rp"; fetched=$((fetched+1))
      { awk -F'\t' -v r="$rp" '$1 != r' "$L"; printf '%s\t%s\t%s\n' "$rp" "$sz" "$lm"; } > "$L.tmp"; mv "$L.tmp" "$L"
    else echo "loc: fetch failed: $rp" >&2; fi
  done < "$T/files"
  # mirror: drop local files the remote no longer has
  ( cd "$TGT" && find . -type f ! -name '*.prg.*' ! -path '*/.*' | sed 's#^\./##' ) | sort > "$T/have"
  cut -d$'\x1f' -f1 "$T/files" | sed 's#\.prg\.#_prg.#g' | sort > "$T/want"
  comm -23 "$T/have" "$T/want" | while IFS= read -r f; do rm -f "$TGT/$f"; echo "loc: removed (gone remote) $f" >&2; done
  manifest share "$U" "$fetched"
}

case "$MODE" in
  path) do_path "$SRC" ;;
  url)  do_url "$SRC" ;;
  *) die 1 "usage: loc.sh path|url SRC TARGET [ORIG]" ;;
esac

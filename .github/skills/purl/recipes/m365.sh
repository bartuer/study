#!/usr/bin/env bash
# m365.sh -- plan 106 W: mail + Teams search over MS Graph POST /v1.0/search/query (one entityType per request).
#   m365.sh items message|chatMessage   run by purl as search.items (stdin = the cheap /me GET body, ignored; env PURL_Q,
#                                       PURL_N) -> JSONL {url, name, ext:"prg.json"}; name = <yyyy-mm-dd>_<subject>_<id6>.
#                                       url: mail  /me/messages/{hitId}?$select=..body (fetch header Prefer text body)
#                                            teams /teams/{t}/channels/{c}/messages/{id} | /chats/{c}/messages/{id}
#   m365.sh md FILE.prg.json            purl fetch.post.  MAIL (106 Y2): FILE.eml (GET {msg}/$value) + FILE.att/<name> per
#                                       fileAttachment ({msg}/attachments/{id}/$value), no .md; a re-run skips an .eml
#                                       that exists and an attachment of the right size.  TEAMS (or PURL_MAIL_EML=0):
#                                       FILE.md beside it: "# subject", from/to/date/link, body text (chat html -> text by
#                                       python3 html.parser).  bin2md skips the .prg.json and reads .eml + .att/ files.
# Paging: from/size, size <= 25 (the documented message page cap), pages while moreResultsAvailable and < PURL_N.
# Token: the same fleet-token.sh graph verb purl used (PURL_TOKEN_CMD overrides).  M365_SEARCH_FIXTURE=FILE replaces
# the POST with FILE (offline test).  Private data: the files stay in the purl DIR (session files), never a room.
set -euo pipefail
cmd="${1:-}"
case "$cmd" in
  send|messages|request|redact|chat|sanitize-report|share-report|members|attendees)
    exec python3 "$(dirname "$0")/m365.py" "$@" ;;
esac
G=https://graph.microsoft.com/v1.0
tok() {
  [ -n "${TOK:-}" ] && return 0
  local bin; bin="$(cd "$(dirname "$0")/../bin" && pwd)"
  TOK="$(${PURL_TOKEN_CMD:-$bin/fleet-token.sh} graph 2>/dev/null | tr -d '\r\n')"
  [ -n "$TOK" ] || { echo "m365: empty graph token" >&2; exit 1; }
}
get() {  # URL OUT -- GET to a file; M365_GET_FIXTURE=DIR reads DIR/<url path after /v1.0/, '/' -> '_', no query>
  if [ -n "${M365_GET_FIXTURE:-}" ]; then
    local k="${1#"$G"/}"; k="${k%%\?*}"; cp "$M365_GET_FIXTURE/${k//\//_}" "$2"; return
  fi
  tok; printf 'header = "Authorization: Bearer %s"\n' "$TOK" | curl -sS --fail --retry 3 -K - -o "$2" "$1"
}
if [ "$cmd" = md ]; then
  f="${2:?usage: m365.sh md FILE.prg.json}"; out="${f%.prg.json}.md"
  # 106 Y2: a MAIL message lands as <name>.eml (Graph $value, RFC 822 -- bin2md reads it) + <name>.att/<file> per
  # fileAttachment, and NO <name>.md, so the corpus holds each body once.  Teams/chat keep .md.  PURL_MAIL_EML=0 = old.
  u="$(jq -r '.url // empty' <<<"${PURL_ITEM:-{\}}" 2>/dev/null || true)"
  [ -n "$u" ] || u="$(jq -r --arg g "$G" 'select((."@odata.context" // "") | test("/messages\\(")) | "\($g)/me/messages/\(.id // empty)"' "$f" 2>/dev/null || true)"
  if [ "${PURL_MAIL_EML:-1}" != 0 ] && [[ "$u" == */me/messages/?* ]]; then
    m="${u%%\?*}"; eml="${f%.prg.json}.eml"; att="${f%.prg.json}.att"
    if [ ! -s "$eml" ]; then get "$m/\$value" "$eml.part" && mv "$eml.part" "$eml"; fi
    get "$m/attachments?\$select=id,name,contentType,size" "$eml.atts"
    jq -r '.value[]? | select(."@odata.type" == "#microsoft.graph.fileAttachment") | [.id, (.size // -1), .name] | @tsv' \
      "$eml.atts" | while IFS=$'\t' read -r aid sz an; do
      an="$(printf '%s' "${an##*/}" | tr -d '\000-\037')"; [ -n "$an" ] && [ "$an" != . ] && [ "$an" != .. ] || an="$aid"
      mkdir -p "$att"
      [ -f "$att/$an" ] && [ "$(stat -c %s "$att/$an")" = "$sz" ] && continue
      get "$m/attachments/$aid/\$value" "$att/$an.part" && mv "$att/$an.part" "$att/$an"
    done
    rm -f "$eml.atts"
    exit 0
  fi
  python3 - "$f" "$out" <<'PY'
import json, sys, html.parser
src, out = sys.argv[1], sys.argv[2]
m = json.load(open(src, encoding="utf-8"))
class T(html.parser.HTMLParser):
    def __init__(s): super().__init__(); s.o = []
    def handle_starttag(s, t, a):
        if t in ("br", "p", "div", "li", "tr"): s.o.append("\n")
    def handle_data(s, d): s.o.append(d)
def text(b):
    c = (b or {}).get("content") or ""
    if (b or {}).get("contentType", "").lower() == "html":
        p = T(); p.feed(c); c = "".join(p.o)
    return "\n".join(l.rstrip() for l in c.replace("\r", "").split("\n")).strip()
def who(x):
    x = x or {}
    e = x.get("emailAddress") or {}
    if e: return (e.get("name") or "") + (f" <{e['address']}>" if e.get("address") else "")
    u = x.get("user") or x.get("application") or {}
    return u.get("displayName") or ""
body = text(m.get("body"))
subj = m.get("subject") or (body.split("\n")[0][:80] if body else "(no subject)")
lines = [f"# {subj}", ""]
lines.append(f"- from: {who(m.get('from'))}")
to = ", ".join(who(r) for r in m.get("toRecipients") or [])
if to: lines.append(f"- to: {to}")
lines.append(f"- date: {m.get('receivedDateTime') or m.get('createdDateTime') or ''}")
if m.get("webLink"): lines.append(f"- link: {m['webLink']}")
lines += ["", body, ""]
open(out, "w", encoding="utf-8").write("\n".join(lines))
PY
  exit 0
fi
[ "$cmd" = items ] || { echo "usage: m365.sh items message|chatMessage  |  m365.sh md FILE.prg.json" >&2; exit 2; }
et="${2:-}"; case "$et" in message|chatMessage) ;; *) echo "m365: entityType must be message|chatMessage" >&2; exit 2 ;; esac
Q="${PURL_Q:?PURL_Q unset}" N="${PURL_N:-10}"
cat > /dev/null   # the /me GET body (token check only)
post() {  # FROM SIZE -> search/query body (curl -K - owns stdin, so the request body goes via a file)

  if [ -n "${M365_SEARCH_FIXTURE:-}" ]; then cat "$M365_SEARCH_FIXTURE"; return; fi
  tok
  local b; b="$(mktemp)"; trap 'rm -f "$b"' RETURN
  jq -nc --arg et "$et" --arg q "$Q" --argjson f "$1" --argjson s "$2" \
     '{requests: [{entityTypes: [$et], query: {queryString: $q}, from: $f, size: $s, enableTopResults: true}]}' > "$b"
  printf 'header = "Authorization: Bearer %s"\n' "$TOK" \
    | curl -sS --fail --retry 3 -K - -H 'Content-Type: application/json' --data-binary "@$b" "$G/search/query"
}
from=0 got=0
while [ "$got" -lt "$N" ]; do
  size=$(( N - got )); [ "$size" -le 25 ] || size=25
  r="$(post "$from" "$size")"
  jq -c --arg et "$et" --arg g "$G" '.value[]?.hitsContainers[]?.hits[]? | . as $h | (.resource // {}) as $r
      | (($r.receivedDateTime // $r.createdDateTime // "") | .[0:10]) as $d
      | (($r.id // $h.hitId // "") | gsub("[^A-Za-z0-9]"; "") | sub("A+$"; "") | .[-6:]) as $id
      | ($r.subject // "" | if . == "" then (($h.summary // "") | gsub("<[^>]*>"; "") | .[0:60]) else . end) as $s
      | (if $et == "message" then
           "\($g)/me/messages/\(.hitId|@uri)?$select=subject,from,toRecipients,receivedDateTime,webLink,body"
         elif $r.channelIdentity.teamId then
           "\($g)/teams/\($r.channelIdentity.teamId)/channels/\($r.channelIdentity.channelId | @uri)/messages/\($r.id)"
         else "\($g)/chats/\($r.chatId | @uri)/messages/\($r.id)" end) as $u
      | {url: $u, name: "\($d)_\($s | .[0:80])_\($id)", ext: "prg.json"}' <<<"$r"
  n="$(jq '[.value[]?.hitsContainers[]?.hits[]?] | length' <<<"$r")"
  more="$(jq -r '[.value[]?.hitsContainers[]?.moreResultsAvailable] | any' <<<"$r")"
  got=$(( got + n )); from=$(( from + n ))
  [ "$n" -gt 0 ] && [ "$more" = true ] && [ -z "${M365_SEARCH_FIXTURE:-}" ] || break
done

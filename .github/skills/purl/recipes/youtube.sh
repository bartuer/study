#!/usr/bin/env bash
# youtube.sh items | transcript FILE | install -- plan 106 F.2 (+ R(c): install yt-dlp per box; missing -> fail row).
#   items       stdin = youtube.com/results HTML; JSONL {url: oEmbed, name: <videoId>, ext: meta.json, title}
#               per videoRenderer in `var ytInitialData = {...};` (yt-dlp _search.py walks the same object).
#   transcript  fetch.post on DIR/<id>.meta.json: yt-dlp -J lists the caption tracks, curl fetches the
#               chosen .vtt, which is flattened to DIR/<id>.transcript.md (header + deduplicated text).
# MEASURED (F.1, 2026-10-17): curl alone gets 0/3 transcripts -- from every Azure fleet egress the watch
# page / youtubei player answer LOGIN_REQUIRED "Sign in to confirm you're not a bot" (20/20 ids, clients
# WEB ANDROID_VR IOS MWEB TV, yt-dlp too); get_transcript -> 400; the watch page's captionTracks carry
# exp=xpe (needs a PO token).  yt-dlp from a non-flagged egress (the dev box's Windows side) returns signed
# timedtext urls (ip=0.0.0.0) that then fetch 200 from ANY egress; the same egress fetching timedtext itself
# hit 429 after the probing.  So: player via yt-dlp, caption bytes via curl here.
# yt-dlp: $PURL_YTDLP, else yt-dlp on PATH, else %LOCALAPPDATA%\purl\ytd\yt-dlp.exe (onedir build of
# yt-dlp_win.zip -- the onefile exe fails "Failed to load Python DLL" from WSL).  $PURL_YTDLP_ARGS adds args
# (e.g. --js-runtimes node:PATH, --cookies FILE).  No cookies are used by default.
# 106 U.1 LEARNED (throw-away clone yt-dlp 897341241f2bfb2439fe0367f4c7c9ccd29a3828, deleted; files under
# yt_dlp/extractor/youtube/), MEASURED 2026-10-19T05:40Z:
#   request  POST https://www.youtube.com/youtubei/v1/player?prettyPrint=false, JSON {context:{client:{...}},
#            videoId, playbackContext:{contentPlaybackContext:{html5Preference:HTML5_PREF_WANTS[,signatureTimestamp]}},
#            contentCheckOk:true, racyCheckOk:true}  (_base.py:847-865 _call_api; _video.py:2692-2711, 2914-2945)
#   headers  X-YouTube-Client-Name (numeric), X-YouTube-Client-Version, Origin https://www.youtube.com,
#            X-Goog-Visitor-Id (visitorData from ytcfg / responseContext), User-Agent of the client (_base.py:975-994, 936-945)
#   clients  default ('tv_samsung','visionos','web'); JS-less default ('visionos') (_video.py:143-144):
#            VISIONOS 1.02 name 101 REQUIRE_JS_PLAYER False (_base.py:296-310); TVHTML5 5.20260707 Samsung
#            name 7 (_base.py:367-381).  SUBS_PO_TOKEN_POLICY required=False by default (_base.py:67, 93, 439).
#   captions playerCaptionsTracklistRenderer.captionTracks[].baseUrl + fmt=json3|srv1..|vtt, xosf dropped
#            (_video.py:142, 4206-4218); a baseUrl with exp=xpe|xpv REQUIRES a subs PO token (pot/potc/c params),
#            else that client's subs are skipped (_video.py:4259-4281, 3208-3214).  The n/sig JS challenge (jsc/)
#            applies to stream format urls only (_video.py:3376, 3572), not to timedtext.
#   PO token yt-dlp ships NO minting provider -- only a memory cache + webpo cache spec (pot/_builtin/); a token
#            comes from --extractor-args po_token=... or a plugin (pot/README.md, PO-Token-Guide: BotGuard/JS).
#   measure  curl/python3 stdlib, 4 search ids (Rm4y5UqauRw PX2ERkzhIpQ cGxjWOY8h98 zVyJCCk0sTY): VISIONOS and
#            TVHTML5 player -> LOGIN_REQUIRED "Sign in to confirm you're not a bot", 0 captionTracks, 16/16, from
#            WSL (104.43.2.79), the Windows side (128.94.15.135), and officeagent-dev cj08c + c10c; with visitorData
#            too; the WEB watch page ytInitialPlayerResponse -> LOGIN_REQUIRED 4/4.  yt-dlp HEAD itself from WSL:
#            same warning, 0 automatic_captions (_video.py:3186 "Your IP is likely being blocked").
#   verdict  no unauthenticated request yields a caption baseUrl from any fleet egress; clearing the bot check
#            needs cookies or a BotGuard-minted PO token (a JS runtime) -> plan U.2 :interrupt: (hitl, not ported).
set -euo pipefail
# %LOCALAPPDATA%\purl\ytd as a WSL path; rc 1 off WSL
ytd_dir() {
  local la; la="$(/mnt/c/Windows/System32/cmd.exe /c 'echo %LOCALAPPDATA%' 2>/dev/null < /dev/null | tr -d '\r')" || return 1
  [ -n "$la" ] && [ "$la" != '%LOCALAPPDATA%' ] || return 1
  echo "$(wslpath -u "$la")/purl/ytd"
}
case "${1:-}" in
items)
  exec python3 -c '
import sys, json, re
from urllib.parse import quote
h = sys.stdin.buffer.read().decode("utf-8", "replace")
m = re.search(r"var ytInitialData = (\{.*?\});</script>", h, re.S)
if not m: sys.exit("youtube.sh: no ytInitialData in the search page")
def walk(o):
    if isinstance(o, dict):
        if "videoRenderer" in o: yield o["videoRenderer"]
        for v in o.values(): yield from walk(v)
    elif isinstance(o, list):
        for v in o: yield from walk(v)
seen = set()
for v in walk(json.loads(m.group(1))):
    vid = v.get("videoId")
    if not vid or vid in seen: continue
    seen.add(vid)
    watch = "https://www.youtube.com/watch?v=" + vid
    title = "".join(r.get("text", "") for r in v.get("title", {}).get("runs", []))
    print(json.dumps({"url": "https://www.youtube.com/oembed?format=json&url=" + quote(watch, safe=""),
                      "name": vid, "ext": "meta.json", "title": title}))
' ;;
install)
  # 106 R(c): per-box install of the onedir yt-dlp_win.zip into %LOCALAPPDATA%\purl\ytd (unzip is absent on the
  # fleet: python3 zipfile).  Idempotent: an existing yt-dlp.exe that answers --version is kept.
  exec < /dev/null
  d="$(ytd_dir)" || { echo "youtube.sh: install: no Windows side (%LOCALAPPDATA% unreadable) -- yt-dlp missing; set PURL_YTDLP" >&2; exit 3; }
  if [ -x "$d/yt-dlp.exe" ] && v="$("$d/yt-dlp.exe" --version 2>/dev/null | tr -d '\r')" && [ -n "$v" ]; then
    echo "youtube.sh: yt-dlp $v at $d (kept)" >&2; exit 0; fi
  U="${PURL_YTDLP_URL:-https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp_win.zip}"
  T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
  curl -sS --fail -L --retry 2 --connect-timeout 20 --max-time 300 -o "$T/z" "$U" \
    || { echo "youtube.sh: install: yt-dlp download failed: $U" >&2; exit 3; }
  # extract IN PLACE under a lock: MEASURED on cj08 a rename of the fresh dir on /mnt/c fails "Permission denied"
  # (Windows still holds the new exe), so no stage+mv; a half-extracted dir fails --version above and is redone.
  mkdir -p "$d" && exec 9> "${TMPDIR:-/tmp}/purl-ytd.lock" && flock -w 600 9 \
    && python3 -c 'import sys, zipfile; zipfile.ZipFile(sys.argv[1]).extractall(sys.argv[2])' "$T/z" "$d" \
    || { echo "youtube.sh: install: yt-dlp unzip into $d failed" >&2; exit 3; }
  [ -f "$d/yt-dlp.exe" ] || { echo "youtube.sh: install: no yt-dlp.exe in $U" >&2; exit 3; }
  chmod +x "$d/yt-dlp.exe" 2>/dev/null || true
  v="$("$d/yt-dlp.exe" --version 2>/dev/null | tr -d '\r')"
  [ -n "$v" ] || { echo "youtube.sh: install: yt-dlp.exe at $d does not run" >&2; exit 3; }
  echo "youtube.sh: yt-dlp $v installed at $d" >&2 ;;
transcript)
  exec < /dev/null   # purl runs fetch.post inside `while read`; cmd.exe/yt-dlp.exe would eat its stdin
  f="${2:-}"; [ -s "$f" ] || { echo "usage: youtube.sh transcript DIR/<id>.meta.json" >&2; exit 2; }
  id="$(basename "$f" .meta.json)"; out="$(dirname "$f")/$id.transcript.md"
  Y="${PURL_YTDLP:-}"
  if [ -z "$Y" ]; then
    if command -v yt-dlp >/dev/null; then Y=yt-dlp
    elif d="$(ytd_dir)"; then
      Y="$d/yt-dlp.exe"
      # missing -> install once per box (PURL_YTDLP_INSTALL=0 opts out); purl records any failure as a fail row
      [ -x "$Y" ] || [ "${PURL_YTDLP_INSTALL:-1}" = 0 ] || "$0" install || true
    fi
  fi
  [ -n "$Y" ] && { [ -x "$Y" ] || command -v "$Y" >/dev/null; } \
    || { echo "youtube.sh: $id: transcript needs yt-dlp -- not found (PURL_YTDLP, PATH, %LOCALAPPDATA%/purl/ytd/yt-dlp.exe); run recipes/youtube.sh install" >&2; exit 3; }
  T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
  # shellcheck disable=SC2086
  "$Y" --no-plugin-dirs --skip-download --ignore-no-formats-error -J ${PURL_YTDLP_ARGS:-} \
       "https://www.youtube.com/watch?v=$id" > "$T/info.json" 2> "$T/err" \
    || { echo "youtube.sh: $id: yt-dlp: $(grep -m1 ERROR "$T/err" || tail -1 "$T/err")" >&2; exit 1; }
  # track: manual subs in the video language / en first, else the ASR original (<lang>-orig), else ASR en
  python3 - "$T/info.json" > "$T/pick" <<'PY'
import sys, json
i = json.load(open(sys.argv[1], encoding="utf-8"))
lang = (i.get("language") or "en").split("-")[0]
def vtt(tracks, keys):
    for k in keys:
        for t in tracks.get(k) or []:
            if t.get("ext") == "vtt": return k, t["url"]
subs, auto = i.get("subtitles") or {}, i.get("automatic_captions") or {}
pref = [lang] + [k for k in subs if k.split("-")[0] == lang] + ["en"] + [k for k in subs if k.startswith("en")]
orig = [k for k in auto if k.endswith("-orig")]
hit = vtt(subs, pref)
hit = ("manual",) + hit if hit else None
if not hit:
    a = vtt(auto, orig + [lang, "en"])
    hit = ("auto",) + a if a else None
if not hit: sys.exit("no vtt caption track")
print(json.dumps({"kind": hit[0], "lang": hit[1], "url": hit[2], "title": i.get("title"), "channel": i.get("channel"),
                  "upload_date": i.get("upload_date"), "duration": i.get("duration"), "webpage_url": i.get("webpage_url")}))
PY
  curl -sS --fail -L --retry 2 -A 'Mozilla/5.0' -o "$T/c.vtt" "$(jq -r .url "$T/pick")"
  # vtt -> text: drop header/cue timings/inline <c> tags; ASR cues repeat the previous line, keep each once
  python3 - "$T/c.vtt" "$T/pick" > "$T/out.md" <<'PY'
import sys, json, re, html
p = json.load(open(sys.argv[2]))
lines, last = [], None
for l in open(sys.argv[1], encoding="utf-8"):
    l = l.strip()
    if not l or "-->" in l or l == "WEBVTT" or re.match(r"^(Kind|Language|NOTE|STYLE)\b", l) or l.isdigit(): continue
    t = html.unescape(re.sub(r"<[^>]+>", "", l)).strip()
    if t and t != last and (not lines or t != lines[-1]): lines.append(t)
    last = t
d = p.get("duration") or 0
print(f"# {p.get('title')}\n\n- channel: {p.get('channel')}\n- url: {p.get('webpage_url')}\n"
      f"- uploaded: {p.get('upload_date')}\n- duration: {d//60}:{d%60:02d}\n- captions: {p['kind']} {p['lang']}\n")
print("\n".join(lines))
PY
  [ "$(grep -vc '^\(#\|-\|$\)' "$T/out.md")" -gt 0 ] || { echo "youtube.sh: $id: empty transcript" >&2; exit 1; }
  mv "$T/out.md" "$out" ;;
*) echo "usage: youtube.sh items < results.html | youtube.sh transcript DIR/<id>.meta.json | youtube.sh install" >&2; exit 2 ;;
esac

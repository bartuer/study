#!/usr/bin/env python3
"""Serve the study lab and collect browser measurements."""

import argparse
from datetime import datetime, timezone
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import urllib.error
import urllib.request
from urllib.parse import unquote, quote, parse_qs
from pathlib import Path
import re
import sys
import threading
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
REPORT_LOCK = threading.Lock()
# owner 11-29T13:39Z: handwritten formula -> LaTeX runs on the c16 CPU (lab/hwsrv/server.mjs on 127.0.0.1:8089);
# POST /hw2tex is proxied there so the page reaches it through the same devtunnel origin.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bin"))
from record import validate_event  # noqa: E402  (plan 05 B.2: one schema for page events and yqe)

YQE = os.environ.get("YQE_REPO", str(__import__("pathlib").Path(__file__).resolve().parents[1] / "yqe"))
HW2TEX_URL = os.environ.get("HW2TEX_URL", "http://127.0.0.1:8089/hw2tex")
HW2TEX_MAX = 8 * 1024 * 1024



# owner 12-04 15:27Z 'the table at the top of the page has not been updated' (translated): the shared c16 kb checkout is
# never pulled (MEASURED 45 commits behind origin, 24 dirty files), so /xkw-status read stale item files.  Count from
# origin/main instead: `git fetch` at most once a minute, then `git cat-file --batch` over the items/*.jsonl blobs of
# origin/main, cached by blob sha (~50 ms warm).  The working tree is the fallback when git fails.
_KBC = {"t": 0.0, "lines": {}, "tree": None}


def _kb_origin_counts(kb):
    import subprocess
    import time
    try:
        now = time.time()
        if now - _KBC["t"] > 60:
            _KBC["t"] = now
            subprocess.run(["git", "-C", str(kb), "fetch", "-q", "origin", "main"], timeout=20, capture_output=True)
        ls = subprocess.run(["git", "-C", str(kb), "ls-tree", "-r", "origin/main", "--", "chinese/items", "english/items",
                             "math/items", "physics/items", "chemtry/items", "biology/items"],
                            capture_output=True, text=True, timeout=20, check=True).stdout
        rows = [(ln.split()[2], ln.split("\t", 1)[1]) for ln in ls.splitlines() if ln.endswith(".jsonl")]
        miss = [sha for sha, _ in rows if sha not in _KBC["lines"]]
        if miss:
            p = subprocess.run(["git", "-C", str(kb), "cat-file", "--batch"], input=("\n".join(miss) + "\n").encode(),
                               capture_output=True, timeout=60, check=True).stdout
            i = 0
            while i < len(p):
                j = p.index(b"\n", i)
                sha, _, size = p[i:j].decode().split()
                body = p[j + 1:j + 1 + int(size)]
                _KBC["lines"][sha] = sum(1 for x in body.split(b"\n") if x.strip())
                i = j + 1 + int(size) + 1
        return {path: _KBC["lines"].get(sha, 0) for sha, path in rows}
    except Exception:
        return None


class Handler(SimpleHTTPRequestHandler):
    # LDraw scenes (lab/lego/*.mpd, owner 11-30 04:30Z/06:06Z LEGO scenes) are plain text: serve them as text so they gzip
    # (band.mpd 694 KB -> 118 KB); Python's default maps .mpd to application/dash+xml (MPEG-DASH), which is not gzipped.
    extensions_map = {**SimpleHTTPRequestHandler.extensions_map, ".mpd": "text/plain", ".ldr": "text/plain", ".glb": "model/gltf-binary"}
    def list_directory(self, path):
        self.send_error(404)
        return None

    # owner 11-30T03:43Z (translated): "it did not render; pages must be simple and load fast".  MEASURED before: every
    # response no-store + uncompressed, so each visit re-downloaded ~1.4 MB (three.js 675 KB, tts/index.json 605 KB)
    # through the devtunnel.  Now: versioned/immutable files (vendor/, tts/*.m4a, icons, models) are cached for a day,
    # everything else must revalidate (no-cache + Last-Modified -> 304); text is gzipped when the client accepts it.
    CACHE_LONG = ("/lab/vendor/", "/lab/tts/", "/lab/icon/", "/lab/models/", "/lab/video/")
    GZIP_TYPES = ("text/", "application/javascript", "application/json", "image/svg+xml")

    def end_headers(self):
        self.send_header("Cross-Origin-Opener-Policy", "same-origin")
        self.send_header("Cross-Origin-Embedder-Policy", "require-corp")
        path = urlsplit(self.path).path
        long = path.startswith(self.CACHE_LONG) and not path.endswith("index.json")
        self.send_header("Cache-Control", "public, max-age=86400" if long else "no-cache")
        super().end_headers()

    def send_head(self):
        if urlsplit(self.path).path == "/progress":
            return self.get_progress()
        if urlsplit(self.path).path == "/kbnext":
            return self.get_kbnext()
        if urlsplit(self.path).path == "/xkw-status":
            return self.get_xkw_status()
        # chat clients glue the Chinese text that follows a link into it (MEASURED 12-27 11:12Z: Feishu opened
        # "/lab/play/kaoshi/index.html%EF%BC%88%E5%A6%82..." = "index.html(fullwidth paren + Chinese)" -> 404).  If the path
        # has non-ASCII text after an existing file, redirect to the clean path.
        raw = unquote(urlsplit(self.path).path)
        cut = next((i for i, ch in enumerate(raw) if ord(ch) > 127), -1)
        if cut > 0 and not Path(self.translate_path(quote(raw))).exists() and Path(self.translate_path(raw[:cut])).is_file():
            q = urlsplit(self.path).query
            self.send_response(302)
            self.send_header("Location", raw[:cut] + ("?" + q if q else ""))
            self.send_header("Content-Length", "0")
            self.end_headers()
            return None
        f = self._send_head()
        return f

    # owner 12-01 02:26Z (translated): "in the list, besides the word count, mark the words answered right in green and
    # wrong in red; ... every record, from WeChat, Lark, iPhone, iPad, anywhere, goes into one backend DuckDB".
    # GET /progress?u=<user> -> {decks: {<deck file>: {right: [...], wrong: [...]}}}: DuckDB over every event of that user
    # (study/yqe events/<user>/*.jsonl + the not yet synced lab/attempts/*.jsonl), deduplicated by id; a word's
    # state = the outcome of its LATEST finished attempt (answer right -> right; a wrong tap / timeout / skip -> wrong).
    # ~0.1 s; no row content leaves the box except the user's own word lists.
    def get_progress(self):
        import glob
        user = parse_qs(urlsplit(self.path).query).get("u", [""])[0]
        if not re.match(r"^[A-Za-z0-9_][A-Za-z0-9_.-]{0,63}$", user):
            self.send_error(400); return None
        root = Path(__file__).resolve().parents[1]
        files = sorted(glob.glob(str(root / "lab/attempts/*.jsonl")) + glob.glob(os.path.join(YQE, "events", user, "*.jsonl")))
        out = {"user": user, "decks": {}}
        if files:
            import duckdb
            con = duckdb.connect()
            q = """WITH e AS (SELECT DISTINCT ON (id) id, ts, "user", deck, card, event, outcome
                              FROM read_json(?, format='newline_delimited', union_by_name=true, ignore_errors=true,
                                             columns={'id':'VARCHAR','ts':'VARCHAR','user':'VARCHAR','deck':'VARCHAR','card':'VARCHAR',
                                                      'event':'VARCHAR','outcome':'VARCHAR'})
                              WHERE "user" = ? AND card IS NOT NULL AND event IN ('answer','reveal','skip','tap')),
                        f AS (SELECT deck, card, CASE WHEN event = 'answer' AND outcome = 'right' THEN 'right' ELSE 'wrong' END AS st,
                                     row_number() OVER (PARTITION BY deck, card ORDER BY ts DESC,
                                                        CASE WHEN event = 'tap' THEN 1 ELSE 0 END) AS rn
                              FROM e)
                   SELECT deck, card, st FROM f WHERE rn = 1 ORDER BY deck, card"""
            for deck, card, st in con.execute(q, [files, user]).fetchall():
                out["decks"].setdefault(deck, {"right": [], "wrong": []})[st].append(card)
        body = json.dumps(out, ensure_ascii=False).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        import io
        return io.BytesIO(body)

    # owner 12-03 14:01Z (translated): "does this page update automatically? -- still no new 已入库".  The zxxk checklists
    # (lab/xkw*.html) carried a hand-edited INKB set; GET /xkw-status?s=<subj,..>&k=<base,..> now answers from the kb
    # itself: for each <subject>:<source base> (e.g. chemtry:hd-ym-2024) the item count of that source and its -li/-wen
    # variants.  The page asks for its rows' keys and greys a row whose every subject has items.  ~10 ms, no row content.
    def get_xkw_status(self):
        import io
        q = parse_qs(urlsplit(self.path).query)
        keys = [k for k in q.get("k", [""])[0].split(",") if re.match(r"^[a-z]{4,8}:(hd|xc|cy|dc)-(em|ym|qm)-20\d\d$", k)][:400]
        kb = Path(__file__).resolve().parents[1] / "kb"
        counts = _kb_origin_counts(kb)
        out = {}
        for k in keys:
            subj, base = k.split(":")
            n = 0
            for sid in (base, base + "-li", base + "-wen"):
                rel = f"{subj}/items/{sid}.jsonl"
                if counts is not None:
                    n += counts.get(rel, 0)
                else:
                    f = kb / rel
                    if f.exists():
                        n += sum(1 for line in f.open() if line.strip())
            out[k] = n
        # owner 2027-01-02T10:03Z (translated) "after filing, update the download list": a paper the owner uploaded is
        # filed (raw/<id>/paper.pdf on origin) minutes after it arrives, but its items exist only after OCR + split
        # (~10 min per paper) -- report the filed raw papers too, so the list greys them as "received, splitting".
        fetched = {}
        try:
            import subprocess
            ls = subprocess.run(["git", "-C", str(kb), "ls-tree", "-r", "--name-only", "origin/main", "--",
                                 *{k.split(":")[0] + "/raw" for k in keys}], capture_output=True, text=True, timeout=20).stdout
            have = {ln.split("/")[0] + ":" + ln.split("/")[2] for ln in ls.splitlines() if ln.endswith("/paper.pdf")}
            fetched = {k: 1 for k in keys if k in have}
        except Exception:
            pass
        body = json.dumps({"items": out, "fetched": fetched}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        return io.BytesIO(body)

    # plan 09 F.1 (and 06-11 F.1): lab/item.html asks for the NEXT kb item of a sitting.
    # GET /kbnext?u=<user>&s=<subject>&left=<minutes left>&seen=<id,id..> -> {item, weak, names} | {item: null}.
    # The model is refit on every call from yqe events + the unsynced lab/attempts (bin/mastery.py kb_model), so the
    # next item depends on the last answer (an adaptive group test; kb.py simulate measures the same loop).
    # `seen` carries the ids answered in this sitting whose beacons may not have landed yet.
    def get_kbnext(self):
        import io
        q = parse_qs(urlsplit(self.path).query)
        user, subject = q.get("u", [""])[0], q.get("s", [""])[0]
        if not re.match(r"^[A-Za-z0-9_][A-Za-z0-9_.-]{0,63}$", user) or not re.match(r"^[a-z]{2,16}$", subject):
            self.send_error(400); return None
        try:
            left = max(0.0, min(240.0, float(q.get("left", ["30"])[0])))
        except ValueError:
            self.send_error(400); return None
        seen = [x for x in q.get("seen", [""])[0].split(",") if x][:500]
        import mastery
        try:
            it, weak = mastery.next_item(user, subject, left, seen)
        except FileNotFoundError:
            self.send_error(404); return None
        names = {}
        sys.path.insert(0, str(ROOT / "bin")); import kb
        for k in kb.read_knowledge(subject):
            names[k["id"]] = k.get("name") or k["id"]
        out = {"item": it, "weak": [{**w, "name": names.get(w["point"], w["point"])} for w in weak],
               "names": {x: names.get(x, x) for x in (it or {}).get("knowledge", [])}}
        if it and it.get("passage"):
            for _, r in kb.jsonl(kb.KB / subject / "passages.jsonl"):
                if r.get("id") == it["passage"]:
                    out["passage"] = r; break
        body = json.dumps(out, ensure_ascii=False).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        return io.BytesIO(body)

    def _gzip_ok(self, ctype):
        return "gzip" in (self.headers.get("Accept-Encoding") or "") and ctype.startswith(self.GZIP_TYPES)

    def _send_head(self):
        path = unquote(urlsplit(self.path).path)
        target = (Path(self.directory) / path.lstrip("/")).resolve()
        root = Path(self.directory).resolve()
        if (not target.is_relative_to(root)
                or any(part.startswith(".") for part in Path(path).parts)
                or target.is_relative_to(root / "lab" / "reports")):
            self.send_error(404)
            return None
        rng = self.headers.get("Range")
        if rng and target.is_file():
            return self.send_range(target, rng)
        # owner 12-15T10:34Z (translated): "a link the browser downloads as soon as it opens it" -- ?download on any file
        # = Content-Disposition: attachment, raw bytes (no gzip), so e.g. a standalone .html saves as .html instead of
        # rendering (and a chat app does not turn the file card into a PDF preview).
        if target.is_file() and "download" in parse_qs(urlsplit(self.path).query, keep_blank_values=True):
            from email.utils import quote as _q
            st = target.stat()
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Disposition", f'attachment; filename="{_q(target.name)}"')
            self.send_header("Content-Length", str(st.st_size))
            self.send_header("Last-Modified", self.date_time_string(st.st_mtime))
            self.end_headers()
            return target.open("rb")
        if target.is_file():
            ctype = self.guess_type(str(target))
            st = target.stat()
            lm = self.date_time_string(st.st_mtime)
            if self.headers.get("If-Modified-Since") == lm:
                self.send_response(304)
                self.send_header("Last-Modified", lm)
                self.end_headers()
                return None
            if self._gzip_ok(ctype) and st.st_size > 1024:
                import gzip
                import io
                body = gzip.compress(target.read_bytes(), 6)
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Encoding", "gzip")
                self.send_header("Vary", "Accept-Encoding")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("X-Raw-Length", str(st.st_size))   # decoded size: lab/loadbar.js fetchText progress
                self.send_header("Access-Control-Expose-Headers", "X-Raw-Length")
                self.send_header("Last-Modified", lm)
                self.end_headers()
                return io.BytesIO(body)
        return super().send_head()

    # iOS Safari plays <video> only from servers that answer byte ranges (206); the grenade clip on explain.html
    # (owner 15:44Z) is the first video the lab serves.  One range "bytes=a-b" / "a-" / "-n"; anything else -> 416.
    def send_range(self, target, rng):
        size = target.stat().st_size
        m = re.fullmatch(r"bytes=(\d*)-(\d*)", rng.strip())
        if not m or (m.group(1) == "" and m.group(2) == ""):
            self.send_error(416)
            return None
        a, b = m.group(1), m.group(2)
        if a == "":
            start, end = max(0, size - int(b)), size - 1
        else:
            start, end = int(a), min(size - 1, int(b) if b else size - 1)
        if start >= size or start > end:
            self.send_response(416)
            self.send_header("Content-Range", f"bytes */{size}")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return None
        f = target.open("rb")
        f.seek(start)
        self.send_response(206)
        self.send_header("Content-Type", self.guess_type(str(target)))
        self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.send_header("Content-Length", str(end - start + 1))
        self.send_header("Accept-Ranges", "bytes")
        self.end_headers()
        self._range_left = end - start + 1
        return f

    def copyfile(self, source, outputfile):
        left = getattr(self, "_range_left", None)
        if left is None:
            return super().copyfile(source, outputfile)
        self._range_left = None
        while left > 0:
            chunk = source.read(min(65536, left))
            if not chunk:
                break
            outputfile.write(chunk)
            left -= len(chunk)

    def do_POST(self):
        if urlsplit(self.path).path == "/hw2tex":
            self.proxy_hw2tex()
            return
        if urlsplit(self.path).path == "/attempt":
            self.post_attempt()
            return
        if urlsplit(self.path).path != "/report":
            self.send_error(404)
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 1024 * 1024:
                self.send_error(413)
                return
            report = json.loads(self.rfile.read(length))
            if not isinstance(report, dict):
                raise ValueError("report must be an object")
        except (ValueError, UnicodeDecodeError):
            self.send_error(400)
            return
        now = datetime.now(timezone.utc)
        row = {"received_at": now.isoformat(), "report": report}
        folder = Path(self.directory) / "lab" / "reports"
        with REPORT_LOCK:
            folder.mkdir(parents=True, exist_ok=True)
            with (folder / f"{now:%Y-%m-%d}.jsonl").open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(row, ensure_ascii=True) + "\n")
        body = b'{"ok":true}\n'
        self.send_response(201)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    # plan 05 B.2: card events from lab/who.js (sendBeacon, a batch {events:[...]} or one event) -> validated by
    # bin/record.py validate_event -> lab/attempts/<day>.jsonl (gitignored: the study repo is public; bin/attempts.py
    # sync moves rows to study/yqe).  64 KB per request, same lock as /report.
    def post_attempt(self):
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 64 * 1024:
                self.send_error(413)
                return
            body = json.loads(self.rfile.read(length))
            rows = body.get("events") if isinstance(body, dict) and "events" in body else [body]
            if not isinstance(rows, list) or not rows:
                raise ValueError("events must be a list")
        except (ValueError, UnicodeDecodeError, AttributeError):
            self.send_error(400)
            return
        ok, bad = [], []
        ua = self.headers.get("User-Agent", "")[:200]
        for r in rows:
            if isinstance(r, dict):
                r = {**r, "kind": "event"}; r.setdefault("ua", ua)
            rec, err = validate_event(r) if isinstance(r, dict) else (None, "not an object")
            (ok.append(rec) if rec else bad.append(err))
        now = datetime.now(timezone.utc)
        if ok:
            folder = Path(self.directory) / "lab" / "attempts"
            with REPORT_LOCK:
                folder.mkdir(parents=True, exist_ok=True)
                with (folder / f"{now:%Y-%m-%d}.jsonl").open("a", encoding="utf-8") as stream:
                    for rec in ok:
                        stream.write(json.dumps({**rec, "received_at": now.isoformat()}, ensure_ascii=False) + "\n")
        out = json.dumps({"ok": len(ok), "rejected": bad[:5]}).encode() + b"\n"
        self.send_response(201 if ok else 400)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    def proxy_hw2tex(self):
        length = int(self.headers.get("Content-Length", "0") or 0)
        if not 0 < length <= HW2TEX_MAX:
            self.send_error(413 if length else 400)
            return
        data = self.rfile.read(length)
        request = urllib.request.Request(HW2TEX_URL, data=data, method="POST",
                                         headers={"Content-Type": "application/octet-stream"})
        try:
            with urllib.request.urlopen(request, timeout=120) as upstream:
                status, body = upstream.status, upstream.read()
        except urllib.error.HTTPError as error:
            status, body = error.code, error.read()
        except OSError:
            status, body = 503, b'{"error":"hw2tex backend not running"}'
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8088)
    args = parser.parse_args()
    server = ThreadingHTTPServer(
        ("127.0.0.1", args.port), partial(Handler, directory=str(ROOT)))
    print(f"Study lab: http://127.0.0.1:{args.port}/lab/", flush=True)
    server.serve_forever()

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
from pathlib import Path
import re
import threading
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
REPORT_LOCK = threading.Lock()
# owner 11-29T13:39Z: handwritten formula -> LaTeX runs on the c16 CPU (lab/hwsrv/server.mjs on 127.0.0.1:8089);
# POST /hw2tex is proxied there so the page reaches it through the same devtunnel origin.
HW2TEX_URL = os.environ.get("HW2TEX_URL", "http://127.0.0.1:8089/hw2tex")
HW2TEX_MAX = 8 * 1024 * 1024


class Handler(SimpleHTTPRequestHandler):
    def list_directory(self, path):
        self.send_error(404)
        return None

    def end_headers(self):
        self.send_header("Cross-Origin-Opener-Policy", "same-origin")
        self.send_header("Cross-Origin-Embedder-Policy", "require-corp")
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def send_head(self):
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

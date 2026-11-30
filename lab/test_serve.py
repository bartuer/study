import http.client
from functools import partial
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import tempfile
import threading
import unittest

from serve import Handler


class ServerTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "lab").mkdir()
        (self.root / "lab" / "index.html").write_text("lab", encoding="utf-8")
        (self.root / ".git").mkdir()
        (self.root / ".git" / "config").write_text("private", encoding="utf-8")
        self.server = ThreadingHTTPServer(
            ("127.0.0.1", 0), partial(Handler, directory=str(self.root)))
        self.thread = threading.Thread(target=self.server.serve_forever)
        self.thread.start()
        self.client = http.client.HTTPConnection(*self.server.server_address)

    def tearDown(self):
        self.client.close()
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        self.temp.cleanup()

    def request(self, method, path, body=None):
        self.client.request(method, path, body)
        response = self.client.getresponse()
        content = response.read()
        self.assertEqual(response.getheader("Cross-Origin-Opener-Policy"), "same-origin")
        self.assertEqual(response.getheader("Cross-Origin-Embedder-Policy"), "require-corp")
        return response.status, content

    def test_page_and_report(self):
        self.assertEqual(self.request("GET", "/lab/"), (200, b"lab"))
        report = {"crossOriginIsolated": True, "userAgent": "test"}
        self.assertEqual(self.request("POST", "/report", json.dumps(report))[0], 201)
        rows = list((self.root / "lab" / "reports").glob("*.jsonl"))
        self.assertEqual(len(rows), 1)
        self.assertEqual(json.loads(rows[0].read_text())["report"], report)
        self.assertEqual(self.request("GET", "/lab/reports/" + rows[0].name)[0], 404)

    def test_invalid_report(self):
        for body in ("invalid", "[]", '{"bad":'):
            with self.subTest(body=body):
                self.assertEqual(self.request("POST", "/report", body)[0], 400)
        self.assertFalse((self.root / "lab" / "reports").exists())
        self.assertEqual(self.request("POST", "/other", "{}")[0], 404)

    def test_private_paths(self):
        for path in ("/", "/.git/config", "/%2egit/config", "/lab/../.git/config"):
            with self.subTest(path=path):
                self.assertEqual(self.request("GET", path)[0], 404)
        outside = self.root.parent / (self.root.name + "-private")
        outside.write_text("private", encoding="utf-8")
        try:
            (self.root / "linked").symlink_to(outside)
            self.assertEqual(self.request("GET", "/linked")[0], 404)
        finally:
            outside.unlink()

    def test_hw2tex_proxy(self):
        import serve
        from http.server import BaseHTTPRequestHandler
        seen = {}

        class Fake(BaseHTTPRequestHandler):
            def do_POST(self):
                seen["path"], seen["body"] = self.path, self.rfile.read(int(self.headers["Content-Length"]))
                body = b'{"latex":"x^{2}","ms":1}'
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        backend = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
        thread = threading.Thread(target=backend.serve_forever)
        thread.start()
        old = serve.HW2TEX_URL
        serve.HW2TEX_URL = "http://127.0.0.1:%d/hw2tex" % backend.server_address[1]
        try:
            status, content = self.request("POST", "/hw2tex", b"PNGBYTES")
            self.assertEqual(status, 200)
            self.assertEqual(json.loads(content)["latex"], "x^{2}")
            self.assertEqual((seen["path"], seen["body"]), ("/hw2tex", b"PNGBYTES"))
            backend.shutdown()
            backend.server_close()
            status, content = self.request("POST", "/hw2tex", b"PNGBYTES")
            self.assertEqual(status, 503)
            status, _ = self.request("POST", "/hw2tex", b"")
            self.assertEqual(status, 400)
        finally:
            serve.HW2TEX_URL = old
            thread.join()



class RangeTest(ServerTest):
    def test_byte_ranges(self):
        (self.root / "lab" / "v.mp4").write_bytes(bytes(range(256)) * 4)          # 1024 bytes
        for rng, status, cr, body in [("bytes=0-1", 206, "bytes 0-1/1024", bytes([0, 1])),
                                      ("bytes=1020-", 206, "bytes 1020-1023/1024", bytes([252, 253, 254, 255])),
                                      ("bytes=-2", 206, "bytes 1022-1023/1024", bytes([254, 255])),
                                      ("bytes=2000-", 416, "bytes */1024", b"")]:
            self.client.request("GET", "/lab/v.mp4", headers={"Range": rng})
            r = self.client.getresponse(); data = r.read()
            self.assertEqual((r.status, r.getheader("Content-Range")), (status, cr), rng)
            self.assertEqual(data, body, rng)
        self.client.request("GET", "/lab/v.mp4"); r = self.client.getresponse()
        self.assertEqual((r.status, len(r.read())), (200, 1024))

class LdrawGzipTest(ServerTest):
    def test_mpd_is_gzipped_text(self):
        (self.root / "lab" / "s.mpd").write_text("0 FILE s.ldr\n" + "1 16 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat\n" * 200, encoding="utf-8")
        self.client.request("GET", "/lab/s.mpd", headers={"Accept-Encoding": "gzip"}); r = self.client.getresponse(); data = r.read()
        self.assertEqual((r.status, r.getheader("Content-Type")[:10], r.getheader("Content-Encoding")), (200, "text/plain", "gzip"))
        import gzip; self.assertTrue(gzip.decompress(data).startswith(b"0 FILE s.ldr"))

if __name__ == "__main__":
    unittest.main()

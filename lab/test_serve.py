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


if __name__ == "__main__":
    unittest.main()

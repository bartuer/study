import importlib.util
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

SPEC = importlib.util.spec_from_file_location("m365", Path(__file__).resolve().parents[1] / "recipes/m365.py")
m365 = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(m365)


class ChatTests(unittest.TestCase):
    def test_llm_diagnostic_secret_shapes(self):
        value = ('HTTP 200 key=fixture-credential-value '
                 'token: "quoted-credential-value" sig: signature-credential-value '
                 'Bearer=header-credential-value')
        out = m365.redact(value)
        self.assertNotIn('credential-value', out)
        self.assertIn('HTTP 200', out)
        self.assertIn('token: "<redacted>"', out)

    def test_report_sanitization_preserves_context(self):
        value = ('\x1b[31mDOMAIN\\A.User \r\n'
                 'password: "abcdefghi" access_token=longtoken '
                 'refresh_token=refreshvalue secret=secretvalue\n'
                 'Basic abcdefghijklmnopqrstuvwxyz Bearer abcdefghijklmnopqrstuvwxyz\n'
                 '?sig=secret-signature&ok=yes\n' + 'A' * 70 +
                 '\ntoken-cache len=123\n' + 'ghp_' + 'a' * 30 +
                 '\neyJabcdefghijklmnopqrstuvwx.abcdefghijklmnop.sig\n')
        out = m365.sanitize_report(value, 'A.User', 'DOMAIN')
        for forbidden in ('abcdefghi', 'longtoken', 'refreshvalue', 'secretvalue',
                          'secret-signature', 'A' * 64, 'len=123', 'ghp_', 'eyJ', '\x1b', '\r'):
            self.assertNotIn(forbidden, out)
        self.assertIn('<DOMAIN>\\<USER>', out)
        self.assertIn('&ok=yes', out)
        self.assertEqual(m365.sanitize_report('STAGE=6 auth FAIL\nline1\n'), 'STAGE=6 auth FAIL\nline1\n')
        self.assertEqual(m365.sanitize_report('AxUser A.User', 'A.User'), 'AxUser <USER>')

    def test_shell_send_messages_chat_and_redact(self):
        with tempfile.TemporaryDirectory() as root:
            root = Path(root)
            fixture = root / "graph"
            fixture.write_text("""#!/usr/bin/env python3
import json, os, sys
with open(os.environ['REQUESTS'], 'a') as f:
    f.write(json.dumps(sys.argv[1:])+'\\n')
print(json.dumps({'value': []} if sys.argv[1] == 'GET' else {'id': 'sent'}))
""")
            fixture.chmod(0o755)
            env = dict(os.environ, M365_CHAT_FIXTURE=str(fixture),
                       REQUESTS=str(root / "requests"))
            entry = str(Path(__file__).resolve().parents[1] / "recipes/m365.sh")
            def shell(*args, value=""):
                return subprocess.check_output(["bash", entry, *args], input=value, text=True, env=env)
            self.assertEqual(shell("send", "48:notes", "-", value="<angle> token=abc").strip(), "sent")
            self.assertEqual(json.loads(shell("messages", "48:notes", "1970")), [])
            self.assertEqual(json.loads(shell("chat", "a", "b"))["id"], "sent")
            self.assertEqual(shell("redact", value="Bearer abc password=xyz"),
                             "Bearer <redacted> password=<redacted>")
            requests = [json.loads(line) for line in (root / "requests").read_text().splitlines()]
            self.assertIn("48%3Anotes", requests[0][1])
            self.assertIn("&lt;angle&gt;", requests[0][2])
            self.assertNotIn("token=abc", requests[0][2])
            self.assertEqual(json.loads(requests[2][2])["members"][1]["user@odata.bind"],
                             m365.BASE + "/users('b')")

    def test_send_roundtrip_and_secret_redaction(self):
        sent = []
        def call(url, body):
            sent.append((url, body))
            return {"id": "sent"}
        self.assertEqual(m365.send("48:notes", "<angle> & token=abc", call), "sent")
        self.assertIn("48%3Anotes", sent[0][0])
        self.assertEqual(m365.text(sent[0][1]), "<angle> & token=<redacted>")

    def test_pagination_boundary_and_untrusted_link(self):
        values = [{"id": "a", "createdDateTime": "2026-01-02"}]
        pages = iter([{"value": values, "@odata.nextLink": m365.BASE + "/next"}, {"value": []}])
        self.assertEqual(m365.messages("48:notes", "2026-01-01", lambda url: next(pages)), values)
        with self.assertRaises(RuntimeError):
            m365.messages("48:notes", "1970", lambda url: {
                "value": [], "@odata.nextLink": "https://invalid.example/token"})

    def test_request_http_auth_refresh_and_no_token_in_argv(self):
        calls = []
        def curl(args, **kwargs):
            calls.append((args, kwargs["input"]))
            return subprocess.CompletedProcess(args, 0, '{"id":"ok"}\n' + ("401" if len(calls) == 1 else "201"), "")
        with patch.dict(os.environ, {}, clear=True), patch.object(
                m365.subprocess, "check_output", return_value="private-token\n"), patch.object(
                    m365.subprocess, "run", side_effect=curl):
            self.assertEqual(m365.request("/chats", {}, "/token"), {"id": "ok"})
        self.assertEqual(len(calls), 2)
        self.assertNotIn("private-token", " ".join(calls[0][0]))
        self.assertIn("Bearer private-token", calls[0][1])

    def test_http_failure_not_success(self):
        with patch.dict(os.environ, {}, clear=True), patch.object(
                m365.subprocess, "check_output", return_value="token"), patch.object(
                    m365.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, "{}\n403", "")):
            with self.assertRaisesRegex(RuntimeError, "Graph HTTP 403"):
                m365.request("/me")

    def test_share_report_zips_grants_every_member_verifies_and_posts(self):
        calls, uploads = [], []
        def call(url, body=None):
            calls.append((url, body))
            if url.endswith("/members"):
                return {"value": [{"email": "Me@x.com"}, {"email": "a@x.com"}, {"email": "b@x.com"}]}
            if "/me?" in url:
                return {"mail": "me@x.com"}
            if url.endswith("/invite"):
                return {"value": []}
            if url.endswith("/permissions"):
                return {"value": [{"grantedToV2": {"user": {"email": "a@x.com"}}},
                                  {"grantedToIdentitiesV2": [{"user": {"email": "B@x.com"}}]}]}
            return {"id": "msg1"}
        def upload(path, f):
            uploads.append((path, f.name))
            return {"id": "I1", "webUrl": "https://od/r.zip", "eTag": '"{0A1B2C3D-0000-0000-0000-000000000001},1"'}
        with tempfile.TemporaryDirectory() as root:
            rep = Path(root) / "r.report.md"
            rep.write_text("# r")
            out = m365.share_report("19:meeting_x@thread.v2", [rep], call, upload)
        self.assertEqual(out["message"], "msg1")
        self.assertEqual(out["granted"], ["a@x.com", "b@x.com"])
        self.assertTrue(uploads[0][0].endswith("r.report.zip:/content"))
        invite = [b for u, b in calls if u.endswith("/invite")][0]
        self.assertEqual([r["email"] for r in invite["recipients"]], ["a@x.com", "b@x.com"])
        self.assertEqual(invite["roles"], ["read"])
        self.assertFalse(invite["sendInvitation"])
        post = calls[-1][1]
        self.assertEqual(post["attachments"][0]["id"], "0A1B2C3D-0000-0000-0000-000000000001")
        self.assertEqual(post["attachments"][0]["contentUrl"], "https://od/r.zip")

    def test_share_report_fails_when_a_member_lacks_read(self):
        def call(url, body=None):
            if url.endswith("/members"):
                return {"value": [{"email": "a@x.com"}, {"email": "c@x.com"}]}
            if url.endswith("/permissions"):
                return {"value": [{"grantedToV2": {"user": {"email": "a@x.com"}}}]}
            return {}
        with tempfile.TemporaryDirectory() as root:
            rep = Path(root) / "r.zip"
            rep.write_bytes(b"PK")
            with self.assertRaisesRegex(RuntimeError, "c@x.com"):
                m365.share_report("19:c", [rep], call, lambda p, f: {"id": "I"})

    def test_attendees_update_stores_the_list_and_reads_it_back(self):
        def call(url, body=None):
            assert url.endswith("/chats/19%3Am%40thread.v2/members"), url
            return {"value": [{"email": "B@x.com"}, {"email": "a@x.com"}, {}]}
        with tempfile.TemporaryDirectory() as root, patch.object(m365, "ATTENDEES", Path(root)):
            self.assertEqual(m365.attendees("grad", "19:m@thread.v2", call), ["a@x.com", "b@x.com"])
            self.assertEqual((Path(root) / "grad.txt").read_text(), "# chat 19:m@thread.v2\na@x.com\nb@x.com\n")
            self.assertEqual(m365.attendees("grad"), ["a@x.com", "b@x.com"])
            self.assertEqual(m365.attendees("grad", "", call), ["a@x.com", "b@x.com"])   # --update = stored chat
            with self.assertRaisesRegex(RuntimeError, "no list"):
                m365.attendees("nope")

    def test_share_report_grant_list_each_file_and_body(self):
        calls, n = [], [0]
        def call(url, body=None):
            calls.append((url, body))
            if url.endswith("/members"):
                return {"value": [{"email": "me@x.com"}]}          # bazhou self chat: only me
            if "/me?" in url:
                return {"mail": "me@x.com"}
            if url.endswith("/permissions"):
                return {"value": [{"grantedToV2": {"user": {"email": "a@x.com"}}},
                                  {"grantedToV2": {"user": {"email": "c@x.com"}}}]}
            return {"id": "msg2"}
        def upload(path, f):
            n[0] += 1
            return {"id": "I%d" % n[0], "webUrl": "https://od/" + f.name}
        with tempfile.TemporaryDirectory() as root:
            rep = Path(root) / "r.report.md"; rep.write_text("# r")
            d = Path(root) / "art"; d.mkdir(); (d / "x.txt").write_text("x")
            out = m365.share_report("48:notes", [rep, d], call, upload, grant=["a@x.com", "C@x.com"],
                                    body_html="<h3>Highlight</h3>", each=True)
        self.assertEqual(out["files"], ["r.report.md", "art.zip"])
        self.assertEqual(out["granted"], ["a@x.com", "c@x.com"])
        self.assertEqual(len([u for u, _ in calls if u.endswith("/invite")]), 2)
        post = calls[-1][1]
        self.assertTrue(post["body"]["content"].startswith("<h3>Highlight</h3>"))
        self.assertEqual([a["name"] for a in post["attachments"]], ["r.report.md", "art.zip"])
        self.assertEqual(post["body"]["content"].count("<attachment "), 2)


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""Graph chat operations shared by purl and vendored consumers."""
import argparse
import html
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import urllib.parse

BASE = "https://graph.microsoft.com/v1.0"


def redact(value):
    value = re.sub(r"gh[pousr]_[A-Za-z0-9]{20,}", "<redacted>", value)
    value = re.sub(r"eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_.-]+", "<redacted>", value)
    value = re.sub(r"(?i)(bearer\s+)\S+", r"\1<redacted>", value)
    value = re.sub(r"""(?i)\b(bearer|token|sig|key)([=: "]+)[A-Za-z0-9._%-]{12,}""",
                   r"\1\2<redacted>", value)
    return re.sub(r"""(?i)\b(sig|token|password|secret)=[^&\s"']+""", r"\1=<redacted>", value)


def sanitize_report(value, user="", domain=""):
    value = value.replace("\r\n", "\n").replace("\r", "\n")
    value = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", value)
    value = re.sub(r"(?i)\b(bearer|basic)\s+[A-Za-z0-9._~+/=-]{12,}",
                   r"\1 <REDACTED>", value)
    value = re.sub(r"""(?i)\b(password|access_token|refresh_token|secret)([":= ]{1,4})[^" ,}\n]{6,}""",
                   r"\1\2<REDACTED>", value)
    value = re.sub(r"([?&]sig=)[^&\" \n]*", r"\1<REDACTED>", value)
    value = redact(value)
    value = re.sub(r"[A-Za-z0-9+/]{64,}={0,2}", "<REDACTED-B64>", value)
    value = re.sub(r"(token[^ \n]* len=)\d+", r"\1<REDACTED>", value)
    for literal, replacement in ((user, "<USER>"), (domain, "<DOMAIN>")):
        if literal:
            value = re.sub(r"\b" + re.escape(literal) + r"\b", replacement, value,
                           flags=re.IGNORECASE)
    return "\n".join(line.rstrip() for line in value.split("\n"))


class Text(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_data(self, value):
        self.parts.append(value)

    def handle_starttag(self, tag, attrs):
        if tag in ("p", "div", "br", "pre", "li"):
            self.parts.append("\n")


def text(message):
    body = message.get("body", {})
    value = body.get("content", "")
    if body.get("contentType", "").lower() != "html":
        return value
    parser = Text()
    parser.feed(value)
    return "".join(parser.parts).strip()


def request(url, body=None, token_cmd=None, method=None, data_file=None):
    method = method or ("POST" if body is not None else "GET")
    if url.startswith("/"):
        url = BASE + url
    if not url.startswith(BASE + "/"):
        raise RuntimeError("Refusing non-Graph pagination URL")
    fixture = os.environ.get("M365_CHAT_FIXTURE") or os.environ.get("SSG_GRAPH_FIXTURE")
    if fixture:
        return json.loads(subprocess.check_output(
            [fixture, method, url[len(BASE):],
             json.dumps(body) if body is not None else ""], text=True))
    token_cmd = token_cmd or os.environ.get("PURL_TOKEN_CMD") or str(
        Path(__file__).resolve().parents[1] / "bin/fleet-token.sh")
    import time
    retried_auth, backoff = False, [5, 15, 30, 60]   # 429/503: Graph throttle, retry bounded
    while True:
        token = subprocess.check_output([token_cmd, "graph"], text=True).strip()
        if not token:
            raise RuntimeError("Empty Graph token")
        if any(c in token for c in ('"', "\\", "\r", "\n")):
            raise RuntimeError("Invalid Graph token")
        ctype = "application/octet-stream" if data_file else "application/json"
        args = ["curl", "-sS", "-K", "-", "-w", "\n%{http_code}",
                "-H", "Content-Type: " + ctype, "-X", method, url]
        if data_file:
            args.extend(["--data-binary", "@" + str(data_file)])
        elif body is not None:
            args.extend(["--data-binary", json.dumps(body)])
        result = subprocess.run(args, input=f'header = "Authorization: Bearer {token}"\n',
                                text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if result.returncode:
            raise RuntimeError(f"Graph curl failed rc={result.returncode}")
        payload, sep, status = result.stdout.rpartition("\n")
        if not sep or not status.isdigit():
            raise RuntimeError("Graph response missing HTTP status")
        if status == "401" and not retried_auth:
            retried_auth = True
            continue
        if status in ("429", "503") and backoff:
            time.sleep(backoff.pop(0))
            continue
        if not 200 <= int(status) < 300:
            raise RuntimeError("Graph HTTP " + status)
        if os.environ.get("M365_HTTP_REPORT") == "1":
            print("M365_HTTP " + status, file=sys.stderr)
        return json.loads(payload) if payload.strip() else {}


def messages(chat, since, call=request):
    url = BASE + "/chats/" + urllib.parse.quote(chat, safe="") + "/messages?$top=50"
    result, seen = [], set()
    while url:
        if not url.startswith(BASE + "/") or url in seen:
            raise RuntimeError("Invalid Graph pagination URL")
        seen.add(url)
        page = call(url)
        values = page.get("value", [])
        result.extend(values)
        if values and min(m.get("lastModifiedDateTime", m.get("createdDateTime", ""))
                          for m in values) < since:
            break
        url = page.get("@odata.nextLink")
    return result


def send(chat, value, call=request, redact_content=True):
    body = {"body": {"contentType": "html",
                     "content": "<pre>" + html.escape(redact(value) if redact_content else value) + "</pre>"}}
    return call(BASE + "/chats/" + urllib.parse.quote(chat, safe="") + "/messages", body)["id"]


def chat_emails(chat, call=request):
    page = call(BASE + "/chats/" + urllib.parse.quote(chat, safe="") + "/members")
    return sorted({m["email"].lower() for m in page.get("value", []) if m.get("email")})


ATTENDEES = Path(__file__).resolve().parent / "attendees"


def attendees(name, chat=None, call=request):
    """R-REPORTSHARE: the stored attendee list attendees/NAME.txt (`# chat <id>` + one email per line).
    With CHAT (or the stored chat when chat == ""): refresh it from the chat's members by Graph first."""
    f = ATTENDEES / (re.sub(r"[^A-Za-z0-9_.-]", "_", name) + ".txt")
    if chat is not None:
        if not chat:
            head = f.read_text().splitlines()[0] if f.exists() else ""
            chat = head[len("# chat "):].strip() if head.startswith("# chat ") else ""
            if not chat:
                raise RuntimeError("attendees: no chat stored for " + name)
        emails = chat_emails(chat, call)
        if not emails:
            raise RuntimeError("attendees: chat has no member emails")
        f.parent.mkdir(exist_ok=True)
        f.write_text("# chat " + chat + "\n" + "".join(e + "\n" for e in emails))
    if not f.exists():
        raise RuntimeError("attendees: no list " + str(f) + " (run: attendees " + name + " --update CHAT)")
    return [l.strip().lower() for l in f.read_text().splitlines() if l.strip() and not l.startswith("#")]


def _zip(paths):
    import uuid
    import zipfile
    if len(paths) == 1 and paths[0].suffix == ".zip":
        return paths[0]
    tmp = Path(os.environ.get("TMPDIR", "/tmp")) / ("share-" + uuid.uuid4().hex[:8])
    tmp.mkdir()
    archive = tmp / (paths[0].stem + ".zip")
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
        for p in paths:
            for f in ([p] if p.is_file() else sorted(x for x in p.rglob("*") if x.is_file())):
                rel = f.resolve()
                try:
                    rel = rel.relative_to(Path.cwd().resolve())
                except ValueError:
                    rel = f.relative_to(p.parent)
                z.write(f, rel)
    return archive


def _granted(perms):
    granted = set()
    for p in perms:
        for g in [p.get("grantedToV2") or {}, p.get("grantedTo") or {}] + (p.get("grantedToIdentitiesV2") or []):
            u = (g or {}).get("user") or (g or {}).get("siteUser") or {}
            for k in ("email", "loginName"):
                v = (u.get(k) or "").lower()
                if v:
                    granted.add(v.split("|")[-1])
        for i in p.get("invitation", {}) and [p["invitation"]] or []:
            if i.get("email"):
                granted.add(i["email"].lower())
    return granted


SIMPLE_MAX = 250 * 1024 * 1024   # Graph simple PUT /content limit; above it use an upload session


def upload_large(path, f, call=None, chunk=60 * 320 * 1024):
    """Graph resumable upload (createUploadSession + byte-range PUTs) for files > 250 MB.
    path = "/me/drive/root:/<folder>/<name>:/content" (same as the simple PUT); returns the driveItem."""
    import time
    call = call or request
    sess = call(BASE + path[:-len("/content")] + "/createUploadSession",
                {"item": {"@microsoft.graph.conflictBehavior": "replace"}})
    url, size, off = sess["uploadUrl"], Path(f).stat().st_size, 0
    with open(f, "rb") as fh:
        while off < size:
            buf = fh.read(min(chunk, size - off))
            for attempt in range(6):
                r = subprocess.run(["curl", "-sS", "-w", "\n%{http_code}", "-X", "PUT", url,
                                    "-H", "Content-Range: bytes %d-%d/%d" % (off, off + len(buf) - 1, size),
                                    "--data-binary", "@-"], input=buf, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                out, _, code = r.stdout.decode(errors="replace").rpartition("\n")
                if code in ("200", "201", "202"):
                    break
                time.sleep(5 * (attempt + 1))
            else:
                raise RuntimeError("upload_large: chunk at %d failed: %s %s" % (off, code, out[:200]))
            off += len(buf)
            print("upload_large: %d / %d MB" % (off >> 20, size >> 20), file=sys.stderr, flush=True)
    return json.loads(out)


def share_report(chat, paths, call=request, upload=None, folder="Microsoft Teams Chat Files",
                 grant=(), body_html=None, each=False):
    """R-REPORTSHARE: upload the report file(s) to my OneDrive, grant read to EVERY chat member plus every
    GRANT email (the stored attendee list), verify the grants on each item, then post ONE message with a file
    card per item.  Default: all PATHS in one zip.  each=True: one item per path (a .md goes as-is, a dir is
    zipped).  body_html: the message body (chathook render of the highlight Markdown)."""
    import uuid
    paths = [Path(p) for p in paths]
    if not paths or not all(p.exists() for p in paths):
        raise RuntimeError("share-report: missing file")
    files = [p if p.is_file() else _zip([p]) for p in paths] if each else [_zip(paths)]
    members = [] if chat.startswith("48:") else chat_emails(chat, call)   # 48:notes self chat: no /members
    emails = sorted(set(members) | {g.lower() for g in grant})
    if not emails:
        raise RuntimeError("share-report: chat has no member emails")
    me = (call(BASE + "/me?$select=mail,userPrincipalName") or {})
    mine = {(me.get("mail") or "").lower(), (me.get("userPrincipalName") or "").lower()}
    others = [e for e in emails if e not in mine]
    put = upload or (lambda path, f: upload_large(path, f, call) if Path(f).stat().st_size > SIMPLE_MAX
                     else request(path, method="PUT", data_file=f))
    items, granted_all = [], None
    for f in files:
        item = put("/me/drive/root:/" + urllib.parse.quote(folder + "/" + f.name) + ":/content", f)
        iid = urllib.parse.quote(item["id"], safe="")
        if others:
            call(BASE + "/me/drive/items/" + iid + "/invite",
                 {"recipients": [{"email": e} for e in others], "roles": ["read"],
                  "requireSignIn": True, "sendInvitation": False})
        granted = _granted(call(BASE + "/me/drive/items/" + iid + "/permissions").get("value", []))
        missing = [e for e in others if e not in granted]
        if missing:
            raise RuntimeError("share-report: read not granted on " + f.name + " to " + ",".join(missing))
        granted_all = granted if granted_all is None else granted_all & granted
        m = re.search(r"\{([0-9A-Fa-f-]{36})\}", item.get("eTag", ""))
        items.append((m.group(1) if m else uuid.uuid4().hex, item, f.name))
    names = ", ".join(html.escape(n) for _, _, n in items)
    note = ("Report: " + names) if body_html is None else body_html
    content = note + "<p>(read granted to all " + str(len(emails)) + " attendees)</p>" + \
        "".join('<attachment id="' + a + '"></attachment>' for a, _, _ in items)
    body = {"body": {"contentType": "html", "content": content},
            "attachments": [{"id": a, "contentType": "reference", "contentUrl": it.get("webUrl", ""), "name": n}
                            for a, it, n in items]}
    msg = call(BASE + "/chats/" + urllib.parse.quote(chat, safe="") + "/messages", body)["id"]
    out = {"message": msg, "items": [it["id"] for _, it, _ in items], "files": [n for _, _, n in items],
           "members": emails, "granted": sorted((granted_all or set()) & set(others))}
    if len(items) == 1:   # back-compat keys of the one-zip form
        out.update(item=items[0][1]["id"], webUrl=items[0][1].get("webUrl"), file=items[0][2])
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("verb", choices=["send", "messages", "request", "redact", "chat", "sanitize-report",
                                               "share-report", "members", "attendees"])
    parser.add_argument("args", nargs="*")
    parser.add_argument("--grant", help="share-report: also grant read to the stored attendee list NAME")
    parser.add_argument("--body", help="share-report: message body HTML file (chathook render of the highlight md)")
    parser.add_argument("--each", action="store_true", help="share-report: one file card per path, not one zip")
    parser.add_argument("--update", metavar="CHAT", nargs="?", const="",
                        help="attendees NAME: refresh the list from CHAT's members (default: the stored chat)")
    args = parser.parse_args()
    if args.verb == "redact":
        sys.stdout.write(redact(sys.stdin.read()))
    elif args.verb == "sanitize-report":
        if len(args.args) != 2:
            parser.error("sanitize-report USER DOMAIN (empty strings allowed)")
        sys.stdout.write(sanitize_report(sys.stdin.read(), *args.args))
    elif args.verb == "send":
        if len(args.args) != 2:
            parser.error("send CHAT FILE|-")
        chat, filename = args.args
        value = sys.stdin.read() if filename == "-" else Path(filename).read_text()
        print(send(chat, value))
    elif args.verb == "share-report":
        if len(args.args) < 2:
            parser.error("share-report CHAT FILE|DIR...")
        print(json.dumps(share_report(args.args[0], args.args[1:], grant=attendees(args.grant) if args.grant else (),
                                      body_html=Path(args.body).read_text() if args.body else None, each=args.each)))
    elif args.verb == "attendees":
        if len(args.args) != 1:
            parser.error("attendees NAME [--update [CHAT]]")
        print("\n".join(attendees(args.args[0], args.update)))
    elif args.verb == "members":
        if len(args.args) != 1:
            parser.error("members CHAT")
        print("\n".join(chat_emails(args.args[0])))
    elif args.verb == "messages":
        if len(args.args) != 2:
            parser.error("messages CHAT SINCE")
        print(json.dumps(messages(*args.args)))
    elif args.verb == "chat":
        if len(args.args) != 2:
            parser.error("chat SENDER_USER_ID RECIPIENT_USER_ID")
        body = {"chatType": "oneOnOne", "members": [
            {"@odata.type": "#microsoft.graph.aadUserConversationMember",
             "roles": ["owner"], "user@odata.bind": BASE + "/users('" + user + "')"}
            for user in args.args]}
        print(json.dumps(request("/chats", body)))
    else:
        if len(args.args) not in (2, 3) or args.args[0] not in ("GET", "POST"):
            parser.error("request GET|POST /PATH [JSON]")
        method, path, *body = args.args
        if not path.startswith("/") or path.startswith("//"):
            parser.error("request requires a Graph-relative path")
        print(json.dumps(request(path, json.loads(body[0]) if method == "POST" and body else None)))


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, OSError, ValueError, subprocess.SubprocessError) as exc:
        print("M365_ERROR " + str(exc), file=sys.stderr)
        sys.exit(1)

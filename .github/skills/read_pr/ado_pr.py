#!/usr/bin/env python3
"""ado_pr.py — project/repo-agnostic Azure DevOps Pull-Request reader.

A thin, dependency-free (stdlib only) CLI over the ADO Git REST API, built to
help an agent *understand* one or more PRs: purpose, design, techniques, the
files they touch, their commits, review discussion, and cross-PR file history.

AUTH — never bakes a token in. It calls a sibling mint helper: on Windows
`get-ado-token.ps1` (local `az`), elsewhere `get-ado-token.sh` (ssh to the
Windows host, since the container has no `az`). Override with $ADO_PR_TOKEN
(bearer) or $ADO_PR_PAT (PAT). The token is passed via env only, never on
argv, never logged.

URL-DRIVEN — every command that names a PR accepts a full ADO PR URL, e.g.
    https://dev.azure.com/office/ISS/_git/OfficeAgent/pullrequest/5453369
    https://office.visualstudio.com/DefaultCollection/ISS/_git/OfficeAgent/pullrequest/5453369
so it is portable across orgs/projects/repos with zero config. You can pass
MANY urls at once (space-separated) to read a set of related PRs in one shot.

COMMANDS
    show     URL...                      one-screen summary per PR
    files    URL...                      changed-files list (add/edit/delete)
    commits  URL...                      commit log of the PR
    threads  URL...                      review comments / discussion threads
    diff     URL [--path P] [--name-only]   unified-ish diff (per file)
    query    URL --author A | --title T | --status S   list PRs in that repo
    file-history  URL --path P           which PRs/commits touched a file path
    digest   URL...                      show + files + commits + threads (full read)
    whoami                               print the authed identity (sanity check)

Examples
    ado_pr.py show   https://dev.azure.com/office/ISS/_git/OfficeAgent/pullrequest/5453369
    ado_pr.py digest URL1 URL2 URL3            # read 3 related PRs
    ado_pr.py query  <repo-or-pr-URL> --author qidlin@microsoft.com --status all
    ado_pr.py file-history <repo-or-pr-URL> --path /modules/agent-runtime/src/skills/skill-catalog.ts
    ado_pr.py diff   <pr-URL> --path /modules/agent-runtime/src/skills/model-family-filter.ts
"""
from __future__ import annotations
import argparse, json, os, platform, re, subprocess, sys, urllib.parse, urllib.request
from pathlib import Path

API = "api-version=7.1"
SKILL_DIR = Path(__file__).resolve().parent


# ----------------------------------------------------------------------------- auth
def _get_token() -> tuple[str, str]:
    """Return (scheme, token) where scheme is 'Bearer' or 'Basic'."""
    tok = os.environ.get("ADO_PR_TOKEN")
    if tok:
        return "Bearer", tok
    pat = os.environ.get("ADO_PR_PAT")
    if pat:
        return "Basic", pat
    # On Windows `az` is local, so skip the .sh helper's ssh-to-host hop.
    if platform.system() == "Windows":
        helper = SKILL_DIR / "get-ado-token.ps1"
        cmd = ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
               "-File", str(helper)]
    else:
        helper = SKILL_DIR / "get-ado-token.sh"
        cmd = ["bash", str(helper)]
    out = subprocess.run(cmd, capture_output=True, text=True)
    if out.returncode != 0 or not out.stdout.strip():
        sys.stderr.write(out.stderr or f"{helper.name} failed\n")
        sys.exit(2)
    raw = out.stdout.strip()
    if raw.startswith("PAT "):
        return "Basic", raw[4:]
    return "Bearer", raw


def _auth_header(scheme: str, token: str) -> str:
    if scheme == "Basic":
        import base64
        b = base64.b64encode(f":{token}".encode()).decode()
        return f"Basic {b}"
    return f"Bearer {token}"


_AUTH = None  # cached header string


def _auth() -> str:
    global _AUTH
    if _AUTH is None:
        _AUTH = _auth_header(*_get_token())
    return _AUTH


# ----------------------------------------------------------------------------- http
def _req(url: str, method: str = "GET", body: dict | None = None,
         accept_text: bool = False):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Authorization", _auth())
    req.add_header("Accept", "text/plain" if accept_text else "application/json")
    if body is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            raw = r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        msg = e.read().decode("utf-8", "replace")[:500]
        sys.stderr.write(f"HTTP {e.code} on {url}\n{msg}\n")
        sys.exit(3)
    if accept_text:
        return raw
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return raw


# ----------------------------------------------------------------------------- URL parsing
class Ref:
    """A parsed ADO reference: org base, project, repo, and optional pr id."""
    def __init__(self, org_base, project, repo, pr=None):
        self.org_base = org_base.rstrip("/")   # e.g. https://dev.azure.com/office
        self.project = project
        self.repo = repo
        self.pr = pr

    @property
    def repo_api(self):
        p = urllib.parse.quote(self.project)
        r = urllib.parse.quote(self.repo)
        return f"{self.org_base}/{p}/_apis/git/repositories/{r}"


def parse_ref(url: str) -> Ref:
    """Accept a PR URL, a repo URL, or org/project/repo/pr in various shapes.

    Handles both hosts:
      https://dev.azure.com/<org>/<project>/_git/<repo>/pullrequest/<id>
      https://<org>.visualstudio.com/[DefaultCollection/]<project>/_git/<repo>/pullrequest/<id>
    """
    u = urllib.parse.urlparse(url)
    host = u.netloc
    parts = [p for p in u.path.split("/") if p]

    # normalize org base + strip DefaultCollection
    if host.endswith(".visualstudio.com"):
        org = host.split(".")[0]
        org_base = f"https://dev.azure.com/{org}"
        if parts and parts[0].lower() == "defaultcollection":
            parts = parts[1:]
    elif host in ("dev.azure.com", "www.dev.azure.com"):
        org = parts[0]
        org_base = f"https://dev.azure.com/{org}"
        parts = parts[1:]
    else:
        raise SystemExit(f"Unrecognized ADO host in URL: {url}")

    # parts now: <project> _git <repo> [pullrequest <id> ...]
    if "_git" not in parts:
        raise SystemExit(f"URL missing /_git/ segment: {url}")
    gi = parts.index("_git")
    project = "/".join(parts[:gi]) if gi > 0 else None
    repo = parts[gi + 1] if gi + 1 < len(parts) else None
    pr = None
    for kw in ("pullrequest", "pullrequests"):
        if kw in parts:
            j = parts.index(kw)
            if j + 1 < len(parts) and parts[j + 1].isdigit():
                pr = int(parts[j + 1])
    # also accept a trailing ?...=<id> style
    if pr is None:
        m = re.search(r"[/=](\d{4,})/?$", u.path)
        if m:
            pr = int(m.group(1))
    if not project or not repo:
        raise SystemExit(f"Could not parse project/repo from URL: {url}")
    return Ref(org_base, project, repo, pr)


# ----------------------------------------------------------------------------- helpers
def _pr(ref: Ref) -> dict:
    return _req(f"{ref.repo_api}/pullrequests/{ref.pr}?{API}")


def _last_iteration(ref: Ref) -> int:
    it = _req(f"{ref.repo_api}/pullrequests/{ref.pr}/iterations?{API}")
    vals = it.get("value", [])
    return vals[-1]["id"] if vals else 1


def _short(s, n=100):
    s = (s or "").replace("\r", " ").replace("\n", " ")
    return s[:n]


# ----------------------------------------------------------------------------- commands
def cmd_whoami(args):
    org_base = "https://dev.azure.com/office"
    if args.urls:
        org_base = parse_ref(args.urls[0]).org_base
    d = _req(f"{org_base}/_apis/connectionData?api-version=7.1-preview")
    a = d.get("authenticatedUser", {})
    print(f"authenticated as: {a.get('providerDisplayName')} "
          f"({a.get('properties',{}).get('Account',{}).get('$value','?')})")


def cmd_show(args):
    for url in args.urls:
        ref = parse_ref(url)
        if not ref.pr:
            print(f"! not a PR url: {url}"); continue
        p = _pr(ref)
        print("=" * 78)
        print(f"PR {p['pullRequestId']}  [{p['status']}]  {p['title']}")
        print(f"  repo   : {ref.org_base.split('/')[-1]}/{ref.project}/{ref.repo}")
        print(f"  author : {p['createdBy'].get('displayName')} "
              f"<{p['createdBy'].get('uniqueName','')}>")
        print(f"  branch : {p.get('sourceRefName')} -> {p.get('targetRefName')}")
        print(f"  created: {p.get('creationDate','')[:19]}   "
              f"merge={p.get('mergeStatus','?')}  isDraft={p.get('isDraft')}")
        url_web = (f"{ref.org_base}/{ref.project}/_git/{ref.repo}/"
                   f"pullrequest/{p['pullRequestId']}")
        print(f"  url    : {url_web}")
        desc = (p.get("description") or "").strip()
        if desc:
            print("  --- description ---")
            for line in desc.splitlines():
                print(f"  {line}")
        print()


def cmd_files(args):
    for url in args.urls:
        ref = parse_ref(url)
        it = _last_iteration(ref)
        ch = _req(f"{ref.repo_api}/pullrequests/{ref.pr}/iterations/{it}/changes?{API}")
        entries = ch.get("changeEntries", ch.get("value", []))
        print(f"# PR {ref.pr} — {len(entries)} changed file(s) (iteration {it})")
        for e in entries:
            item = e.get("item", {})
            print(f"  {e.get('changeType','?'):<10} {item.get('path','?')}")
        print()


def cmd_commits(args):
    for url in args.urls:
        ref = parse_ref(url)
        c = _req(f"{ref.repo_api}/pullrequests/{ref.pr}/commits?{API}")
        vals = c.get("value", [])
        print(f"# PR {ref.pr} — {len(vals)} commit(s)")
        for cm in vals:
            who = cm.get("author", {}).get("name", "?")
            when = cm.get("author", {}).get("date", "")[:10]
            print(f"  {cm['commitId'][:9]}  {when}  {who:<24} {_short(cm.get('comment'),72)}")
        print()


def cmd_threads(args):
    for url in args.urls:
        ref = parse_ref(url)
        t = _req(f"{ref.repo_api}/pullrequests/{ref.pr}/threads?{API}")
        shown = 0
        print(f"# PR {ref.pr} — review threads")
        for th in t.get("value", []):
            comments = [c for c in th.get("comments", [])
                        if c.get("commentType") != "system"]
            if not comments:
                continue
            ctx = th.get("threadContext") or {}
            loc = ""
            if ctx.get("filePath"):
                ln = (ctx.get("rightFileStart") or {}).get("line", "")
                loc = f"  @ {ctx['filePath']}:{ln}"
            print(f"  --- thread {th.get('id')} [{th.get('status','?')}]{loc}")
            for c in comments:
                who = c.get("author", {}).get("displayName", "?")
                print(f"      {who}: {_short(c.get('content'), 200)}")
            shown += 1
        if not shown:
            print("  (no human comments)")
        print()


def cmd_diff(args):
    url = args.urls[0]
    ref = parse_ref(url)
    p = _pr(ref)
    src = p["lastMergeSourceCommit"]["commitId"]
    tgt = p["lastMergeTargetCommit"]["commitId"]
    it = _last_iteration(ref)
    ch = _req(f"{ref.repo_api}/pullrequests/{ref.pr}/iterations/{it}/changes?{API}")
    entries = ch.get("changeEntries", ch.get("value", []))
    for e in entries:
        path = e.get("item", {}).get("path")
        if not path:
            continue
        if args.path and args.path not in path:
            continue
        ctype = e.get("changeType", "")
        print(f"### {ctype}  {path}")
        if args.name_only:
            continue
        if "delete" in ctype.lower():
            print("  (deleted)\n"); continue
        # fetch new content at source commit
        q = urllib.parse.urlencode({
            "path": path, "versionDescriptor.version": src,
            "versionDescriptor.versionType": "commit"})
        body = _req(f"{ref.repo_api}/items?{q}&{API}", accept_text=True)
        text = body if isinstance(body, str) else json.dumps(body)
        lines = text.splitlines()
        head = lines[: args.max_lines]
        for ln in head:
            print(f"  {ln}")
        if len(lines) > args.max_lines:
            print(f"  … ({len(lines)-args.max_lines} more lines; raise --max-lines)")
        print()


def cmd_query(args):
    ref = parse_ref(args.urls[0])
    crit = ["searchCriteria.status=" + (args.status or "all"), f"$top={args.top}"]
    if args.author:
        gid = _resolve_identity(ref.org_base, args.author)
        if gid:
            crit.append("searchCriteria.creatorId=" + gid)
        else:
            sys.stderr.write(f"! could not resolve author '{args.author}'; listing all\n")
    q = "&".join(crit)
    d = _req(f"{ref.repo_api}/pullrequests?{q}&{API}")
    vals = d.get("value", [])
    if args.title:
        needle = args.title.lower()
        vals = [v for v in vals if needle in (v.get("title") or "").lower()]
    print(f"# {len(vals)} PR(s) in {ref.project}/{ref.repo}"
          + (f" by {args.author}" if args.author else "")
          + (f" matching title~'{args.title}'" if args.title else ""))
    for v in vals:
        print(f"  {v['pullRequestId']:>8}  {v['status']:<10} {_short(v['title'],80)}")


def cmd_file_history(args):
    ref = parse_ref(args.urls[0])
    q = urllib.parse.urlencode({
        "searchCriteria.itemPath": args.path,
        "searchCriteria.$top": args.top})
    d = _req(f"{ref.repo_api}/commits?{q}&{API}")
    vals = d.get("value", [])
    print(f"# {len(vals)} commit(s) touching {args.path}")
    pr_re = re.compile(r"Merged PR (\d+)")
    for cm in vals:
        comment = cm.get("comment", "")
        m = pr_re.search(comment)
        tag = f"PR {m.group(1)}" if m else "        "
        when = cm.get("author", {}).get("date", "")[:10]
        print(f"  {cm['commitId'][:9]}  {when}  {tag:<10} {_short(comment,66)}")


def cmd_digest(args):
    for url in args.urls:
        ns = argparse.Namespace(urls=[url])
        cmd_show(ns)
        cmd_files(ns)
        cmd_commits(ns)
        cmd_threads(ns)
        print("#" * 78 + "\n")


# ----------------------------------------------------------------------------- identity
def _resolve_identity(org_base: str, needle: str) -> str | None:
    """Resolve a user (name/alias/email) to the identity GUID used by creatorId."""
    org = org_base.rstrip("/").split("/")[-1]
    # 1) graph subjectquery -> descriptor
    body = {"query": needle, "subjectKind": ["User"]}
    d = _req(f"https://vssps.dev.azure.com/{org}/_apis/graph/subjectquery?api-version=7.1-preview.1",
             method="POST", body=body)
    vals = d.get("value", []) if isinstance(d, dict) else []
    if not vals:
        return None
    desc = vals[0].get("descriptor")
    if not desc:
        return None
    # 2) descriptor -> storage key (the GUID)
    sk = _req(f"https://vssps.dev.azure.com/{org}/_apis/graph/storagekeys/"
              f"{urllib.parse.quote(desc)}?api-version=7.1-preview.1")
    return sk.get("value") if isinstance(sk, dict) else None


# ----------------------------------------------------------------------------- main
def build_parser():
    p = argparse.ArgumentParser(
        prog="ado_pr.py",
        description="Read Azure DevOps PRs by URL (project/repo-agnostic).")
    sub = p.add_subparsers(dest="cmd", required=True)

    def add_urls(sp):
        sp.add_argument("urls", nargs="+", help="ADO PR (or repo) URL(s)")

    for name, fn, doc in [
        ("show", cmd_show, "one-screen PR summary + description"),
        ("files", cmd_files, "changed files"),
        ("commits", cmd_commits, "commit log"),
        ("threads", cmd_threads, "review comments"),
        ("digest", cmd_digest, "show+files+commits+threads"),
    ]:
        sp = sub.add_parser(name, help=doc); add_urls(sp); sp.set_defaults(func=fn)

    sp = sub.add_parser("whoami", help="print authed identity")
    sp.add_argument("urls", nargs="*", help="optional URL to pick the org")
    sp.set_defaults(func=cmd_whoami)

    sp = sub.add_parser("diff", help="unified-ish per-file view of a PR")
    add_urls(sp)
    sp.add_argument("--path", help="only files whose path contains this")
    sp.add_argument("--name-only", action="store_true")
    sp.add_argument("--max-lines", type=int, default=400)
    sp.set_defaults(func=cmd_diff)

    sp = sub.add_parser("query", help="list PRs in the repo (author/title/status)")
    add_urls(sp)
    sp.add_argument("--author", help="alias / email / display name")
    sp.add_argument("--title", help="substring match on title")
    sp.add_argument("--status", default="all",
                    choices=["active", "completed", "abandoned", "all"])
    sp.add_argument("--top", type=int, default=200)
    sp.set_defaults(func=cmd_query)

    sp = sub.add_parser("file-history",
                        help="which PRs/commits touched a file path")
    add_urls(sp)
    sp.add_argument("--path", required=True, help="repo-absolute path, e.g. /src/x.ts")
    sp.add_argument("--top", type=int, default=30)
    sp.set_defaults(func=cmd_file_history)

    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()

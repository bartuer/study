#!/usr/bin/env python3
"""record.py -- plan 01 A.3: append validated attempt lines to the yqe data repo and push.

usage: record.py [--repo DIR] [--msg MSG] [FILE.jsonl ...]   (stdin when no FILE; '-' = stdin)
       record.py --selftest [--live]

Each input line is one attempt (schema: plan 01 "Record schema").  id (ulid) and ts (UTC) are
filled when absent.  Valid lines go to <repo>/attempts/<student>/<yyyy-mm>.jsonl; invalid lines
are rejected on stderr and never written.  Then git add/commit + fetch/rebase/push, 5 tries
(askbench ae-sync.sh pattern).
Exit: 0 all written + pushed; 1 push failed (commit kept locally); 2 usage; 3 some lines rejected
(valid ones still written + pushed).
--selftest: 3 lines (2 good, 1 bad) against a throwaway bare clone of the repo (no pollution);
--live: against the real repo under student "_selftest".
"""
import json, os, random, re, subprocess, sys, tempfile, time
from datetime import datetime, timezone

# yqe lives INSIDE the public study repo since 2026-12-27 (owner Feishu 08:00Z, option C: merge as-is; the ADO repo was
# disabled).  REPO is the data directory; git runs from it and acts on the study repo.
REPO = os.environ.get("YQE_REPO", str(__import__("pathlib").Path(__file__).resolve().parents[1] / "yqe"))
B32 = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
ENUMS = {"source": {"lark", "pdf", "html"}, "input": {"touch", "pen", "voice", "text"},
         "grader": {"agent", "auto"}}
STR = ("id", "ts", "student", "source", "deck", "item", "prompt", "answer", "expected",
       "input", "raw", "grader", "note")
REQUIRED = ("student", "source", "deck", "item", "correct")
SAFE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.-]{0,63}$")
TS = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d+)?Z$")


def ulid():
    n = (int(time.time() * 1000) << 80) | random.getrandbits(80)
    return "".join(B32[(n >> (5 * i)) & 31] for i in range(25, -1, -1))


# plan 05 Phase B: card events (one row per show / play / tap / answer / reveal / skip / leave) from lab/who.js via
# POST /attempt -> lab/attempts/<day>.jsonl -> bin/attempts.py sync -> here.  Marked kind="event"; stored under
# events/<user>/<yyyy-mm>.jsonl so the plan-01 attempt rows (graded answers) keep their own files.  Old rows unchanged.
EV_ENUMS = {"mode": {"learn", "quiz", None}, "event": {"show", "play", "tap", "answer", "reveal", "skip", "leave"},
            "outcome": {"right", "wrong", "timeout", "skipped", None},
            "form": {"2d", "lego", "kenney", "block", "card", None}}
EV_STR = ("id", "ts", "user", "device", "session", "deck", "card", "tapped", "ua", "page")
EV_NUM = ("tries", "ms_to_first_tap", "ms_to_answer", "ms_on_card", "replays", "seq")
TSMS = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d+)?Z$")


# user aliases applied at ingest (owner Feishu 2026-12-27T10:50Z, translated: "use the alias YZ instead of the real name"):
# devices that remember an old name in localStorage still land under the alias.  Keys are old ids, values the alias.
ALIAS = {"yanzhe" + "_chou": "YZ"}


def validate_event(rec):
    if rec.get("user") in ALIAS:
        rec = {**rec, "user": ALIAS[rec["user"]]}
    for k in ("user", "device", "session", "deck", "event"):
        if not rec.get(k):
            return None, f"event: missing {k}"
    for k in EV_STR:
        if rec.get(k) is not None and not isinstance(rec[k], str):
            return None, f"event: {k} must be a string"
    for k, ok in EV_ENUMS.items():          # absent = None, allowed except for "event" (checked above)
        if rec.get(k) not in ok:
            return None, f"event: {k}={rec.get(k)!r} not in {sorted(x for x in ok if x)}"
    for k in EV_NUM:
        v = rec.get(k)
        if v is not None and (isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0):
            return None, f"event: {k} must be a number >= 0"
    if not SAFE.match(rec["user"]) or not SAFE.match(rec["deck"]):
        return None, "event: user/deck must match " + SAFE.pattern
    if len(json.dumps(rec)) > 4096:
        return None, "event: row over 4 KB"
    rec = dict(rec)
    rec.setdefault("id", ulid())
    rec.setdefault("ts", datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")[:-4] + "Z")
    if not TSMS.match(rec["ts"]):
        return None, "event: ts must be UTC ISO-8601 ending in Z"
    return rec, None


def validate(rec):
    """Return (record, None) or (None, error).  Fills id/ts."""
    if not isinstance(rec, dict):
        return None, "not a JSON object"
    if rec.get("kind") == "event":
        return validate_event(rec)
    miss = [k for k in REQUIRED if k not in rec]
    if miss:
        return None, "missing " + ",".join(miss)
    for k in STR:
        if k in rec and rec[k] is not None and not isinstance(rec[k], str):
            return None, f"{k} must be a string"
    for k, ok in ENUMS.items():
        if rec.get(k) is not None and rec[k] not in ok:
            return None, f"{k}={rec[k]!r} not in {sorted(ok)}"
    if not isinstance(rec["correct"], bool):
        return None, "correct must be true/false"
    for k in ("score", "max", "ms"):
        v = rec.get(k)
        if v is not None and (isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0):
            return None, f"{k} must be a number >= 0"
    if not SAFE.match(rec["student"]):
        return None, "student must match " + SAFE.pattern
    if not rec["item"].strip() or not rec["deck"].strip():
        return None, "item/deck empty"
    raw = rec.get("raw")
    if raw and (not raw.startswith("raw/") or ".." in raw):
        return None, "raw must be a raw/... path"
    rec = dict(rec)
    rec.setdefault("id", ulid())
    rec.setdefault("ts", datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
    if not TS.match(rec["ts"]):
        return None, "ts must be UTC ISO-8601 ending in Z"
    return rec, None


def git(repo, *a, check=True):
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0")
    p = subprocess.run(["git", "-C", repo, *a], capture_output=True, text=True, env=env, timeout=300)
    if check and p.returncode:
        raise RuntimeError(f"git {' '.join(a)}: rc={p.returncode} {p.stderr.strip()}")
    return p


def push(repo, paths, msg, tries=5):
    """commit paths, then fetch/rebase/push with jittered backoff.  Returns push rc (0 ok)."""
    paths = [p for p in paths if git(repo, "check-ignore", "-q", "--", p, check=False).returncode != 0]
    if not paths:
        return 0                               # only ignored (test-user) files changed: nothing to publish
    git(repo, "add", "--", *paths)
    # commit ONLY these paths: the study checkout is shared with other sessions' staged work
    if git(repo, "diff", "--cached", "--quiet", "--", *paths, check=False).returncode:
        git(repo, "commit", "-q", "-m", msg, "--", *paths)
    br = git(repo, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
    rc = 1
    for t in range(1, tries + 1):
        if git(repo, "pull", "-q", "--rebase", "--autostash", "origin", br, check=False).returncode:
            git(repo, "rebase", "--abort", check=False)  # appends to one jsonl can conflict: retry
        else:
            rc = git(repo, "push", "-q", "origin", f"HEAD:{br}", check=False).returncode
            if rc == 0:
                return 0
        time.sleep(min(t * 2, 10) * random.uniform(0.5, 1.5))
    return rc or 1


def scratch_clone(repo, tmp, env):
    """bare clone of the git repo holding data dir `repo` + a work clone; returns the data dir inside the work clone"""
    top = git(repo, "rev-parse", "--show-toplevel").stdout.strip()
    rel = os.path.relpath(os.path.realpath(repo), os.path.realpath(top))
    subprocess.run(["git", "clone", "-q", "--bare", top, os.path.join(tmp, "origin.git")], check=True, env=env)
    subprocess.run(["git", "clone", "-q", os.path.join(tmp, "origin.git"), os.path.join(tmp, "clone")], check=True, env=env)
    data = os.path.normpath(os.path.join(tmp, "clone", rel))
    os.makedirs(data, exist_ok=True)
    return data


def ids_in(path):
    """ids already in a jsonl file (empty set if none)"""
    out = set()
    if os.path.exists(path):
        for ln in open(path, encoding="utf-8"):
            if '"id"' in ln:
                try:
                    out.add(json.loads(ln)["id"])
                except (ValueError, KeyError, TypeError):
                    pass
    return out


def record(lines, repo=REPO, msg=None):
    """Validate + append + push.  Returns (written, rejected[(n, err)], push_rc)."""
    good, bad = [], []
    for n, ln in enumerate(lines, 1):
        if not ln.strip():
            continue
        try:
            rec, err = validate(json.loads(ln))
        except json.JSONDecodeError as e:
            rec, err = None, f"bad JSON: {e.msg}"
        (bad.append((n, err)) if err else good.append(rec))
    paths, seen = set(), {}
    for rec in good:
        rel = (f"events/{rec['user']}/{rec['ts'][:7]}.jsonl" if rec.get("kind") == "event"
               else f"attempts/{rec['student']}/{rec['ts'][:7]}.jsonl")
        full = os.path.join(repo, rel)
        # MEASURED 2026-12-27: while the remote was unreachable (ADO repo disabled 12-01) every hourly sync re-appended
        # the same unsynced rows (push failed -> .synced never written): YZ 58375 lines / 166 ids, the repo
        # history grew to 3.1 GB.  Append a row only if its id is not already in the target file.
        if full not in seen:
            seen[full] = ids_in(full)
        if rec["id"] in seen[full]:
            continue
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False, separators=(",", ":")) + "\n")
        seen[full].add(rec["id"]); paths.add(rel)
    rc = 0
    if paths:
        srcs = ",".join(sorted({r.get("source") or r.get("kind", "?") for r in good}))
        rc = push(repo, sorted(paths), msg or f"record: {len(good)} attempts ({srcs})")
    return good, bad, rc


def selftest(live):
    tmp = None
    if live:
        repo = REPO
    else:
        tmp = tempfile.mkdtemp(prefix="record-selftest.")
        # LFS objects (raw/**) cannot be fetched from a local bare clone: skip smudge (MEASURED 11-30: clone rc 128)
        env = dict(os.environ, GIT_LFS_SKIP_SMUDGE="1")
        repo = scratch_clone(REPO, tmp, env)
        git(repo, "config", "user.email", "selftest@study"); git(repo, "config", "user.name", "record selftest")
    lines = [
        json.dumps({"student": "selftest", "source": "html", "deck": "selftest", "item": "abandon",
                    "answer": "v. to give up", "expected": "v. to give up", "correct": True, "score": 1,
                    "max": 1, "ms": 2300, "input": "touch", "grader": "auto"}),
        json.dumps({"student": "selftest", "source": "pdf", "deck": "selftest", "item": "q3",
                    "answer": "x=-2", "expected": "x=2", "correct": False, "score": 0, "max": 5,
                    "input": "pen", "grader": "agent", "note": "stuck on step 2: sign error"}),
        json.dumps({"student": "../etc", "source": "fax", "deck": "selftest", "item": "bad",
                    "correct": "yes"}),
    ]
    path = None
    good, bad, rc = record(lines, repo, "record.py --selftest")
    for r in good:
        path = os.path.join(repo, f"attempts/{r['student']}/{r['ts'][:7]}.jsonl")
    n = sum(1 for _ in open(path)) if path else 0
    head = git(repo, "rev-parse", "HEAD").stdout.strip()
    remote = git(repo, "ls-remote", "origin", "HEAD").stdout.split()[:1]
    ok = len(good) == 2 and len(bad) == 1 and rc == 0 and remote == [head]
    print(f"selftest repo={'LIVE ' + repo if live else 'tmp bare clone of ' + REPO}")
    print(f"appended={len(good)} rejected={len(bad)} ({bad[0][1] if bad else '-'}) file_lines={n} "
          f"push_rc={rc} head={head[:7]} origin_head={(remote or ['?'])[0][:7]}")
    print("SELFTEST", "PASS" if ok else "FAIL")
    if tmp:
        subprocess.run(["rm", "-rf", tmp])
    return 0 if ok else 1


def main(argv):
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("files", nargs="*")
    ap.add_argument("--repo", default=REPO)
    ap.add_argument("--msg")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--result-json", action="store_true",
                    help="read an HTML session result object; validate the entire batch before writing")
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest(a.live)
    lines = []
    result_ids = set()
    for f in a.files or ["-"]:
        text = (sys.stdin if f == "-" else open(f, encoding="utf-8")).read()
        if a.result_json:
            try:
                batch = json.loads(text)
                attempts = batch["attempts"]
                if not isinstance(attempts, list) or not attempts:
                    raise ValueError("attempts must be a nonempty array")
                for attempt in attempts:
                    validated, error = validate(attempt)
                    if error:
                        raise ValueError(error)
                    if (validated.get("source") != "html" or validated.get("grader") != "auto"
                            or not attempt.get("id") or attempt["id"] in result_ids):
                        raise ValueError("HTML results need unique existing IDs and grader=auto")
                    result_ids.add(attempt["id"])
                    lines.append(json.dumps(validated, allow_nan=False))
            except (ValueError, TypeError, KeyError) as error:
                print(f"record: REJECT result: {error}", file=sys.stderr)
                return 3
        else:
            lines += text.splitlines()
    good, bad, rc = record(lines, a.repo, a.msg)
    for n, err in bad:
        print(f"record: REJECT line {n}: {err}", file=sys.stderr)
    print(f"record: {len(good)} written, {len(bad)} rejected, push rc={rc}")
    return 1 if rc else (3 if bad else 0)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

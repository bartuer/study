#!/usr/bin/env python3
"""Per-user word mastery from the card events, in DuckDB (plan 05 Phase E, goal G5; owner 2026-11-30T10:51Z, translated:
"in the backend we build DuckDB to analyse the users' usage data, which is the basis for generating cards again according
to the user's real mastery").

    python3 bin/mastery.py load   [--repo /workspace/yqe] [--db PATH]   # events -> DuckDB (rebuilt each time; seconds)
    python3 bin/mastery.py report --user U [--json]                     # per-word table; writes lab/bank/progress/U.json
    python3 bin/mastery.py next   --user U [--n 20]                     # review deck -> lab/bank/review/U-<date>.json
    python3 bin/mastery.py selftest                                     # the E.3 test tool, on user _selftest

Sources (deduplicated by event id): the private yqe repo events/<user>/*.jsonl (hourly bin/attempts.py sync) PLUS the
not-yet-synced lab/attempts/<day>.jsonl on this box, so a card answered a minute ago is already in the analysis (G4:
"the DuckDB query in G5 sees them within 1 min").  report and next run load first, so they never read a stale db.
The db is <repo>/mastery.duckdb (derived, never committed: yqe/.gitignore lists it); lab/bank/review and lab/bank/progress hold
user data and are gitignored in study (the study repo is public).

Tables / views in the db:
  events         one row per logged event (bin/record.py validate_event schema)
  card_attempts  one row per card attempt = the events of one (session, card) up to its terminal event
                 (answer | reveal | skip | leave): outcome, wrong taps, stuck, slow, missed, ms_to_answer, replays
  word_mastery   per (user, word): tries, right_first, wrong, stuck, slow, missed, mean_ms, last_seen, score
Definitions (plan 05 Context "Event schema"):
  wrong  = wrong taps;  stuck = no (further) tap for >= 9 s: the quiz timeout fired, or the first tap came >= 9 s in;  slow = right but ms_to_answer > the user's own p75
  missed = the attempt ended in a timeout reveal or a swipe-away skip.  A "leave" (page closed on a card never tapped)
  is not an attempt: it neither counts for nor against the word.
Scheduling (E.4 :recommend:, reversible -- this one function): score = (wrong + stuck + missed) * 0.5 ** (days since
last seen / 7); next = the user's N highest scores (score > 0), weakest first.
"""
import argparse
import datetime as dt
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO = os.environ.get("YQE_REPO", "/workspace/yqe")
ATT = ROOT / "lab/attempts"
REVIEW = ROOT / "lab/bank/review"
PROGRESS = ROOT / "lab/bank/progress"
STUCK_MS = 9000          # lab/who.js quiz timeout
HALF_LIFE_DAYS = 7


def duck():
    try:
        import duckdb
    except ImportError:
        sys.exit("mastery: pip install duckdb")
    return duckdb


def db_path(repo, db=None):
    return db or os.environ.get("MASTERY_DB") or str(Path(repo) / "mastery.duckdb")


def event_files(repo):
    return sorted(Path(repo).glob("events/*/*.jsonl")) + sorted(ATT.glob("*.jsonl"))


SQL_VIEWS = f"""
CREATE OR REPLACE VIEW ev AS
  SELECT *, sum(CASE WHEN event IN ('answer','reveal','skip','leave') THEN 1 ELSE 0 END)
         OVER (PARTITION BY session, card ORDER BY seq ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING) AS prior_ends
  FROM events WHERE card IS NOT NULL;
CREATE OR REPLACE VIEW card_attempts AS
  SELECT user, session, card AS word, any_value(deck) AS deck, any_value(form) AS form, any_value(mode) AS mode,
         coalesce(prior_ends, 0) AS attempt,
         max(CASE WHEN event IN ('answer','reveal','skip','leave') THEN event END) AS ended_by,
         max(CASE WHEN event IN ('answer','reveal','skip','leave') THEN outcome END) AS outcome,
         count(*) FILTER (WHERE event = 'tap' AND outcome = 'wrong') AS wrong,
         max(ms_to_answer) FILTER (WHERE event IN ('answer','reveal','skip','leave')) AS ms_to_answer,
         max(ms_to_first_tap) AS ms_to_first_tap,
         max(coalesce(replays, 0)) AS replays,
         max(ts) AS ts
  FROM ev GROUP BY user, session, card, coalesce(prior_ends, 0);
CREATE OR REPLACE VIEW scored_attempts AS
  WITH a AS (SELECT * FROM card_attempts
             WHERE ended_by IS NOT NULL AND NOT (ended_by = 'leave' AND wrong = 0)),
       p75 AS (SELECT user, quantile_cont(ms_to_answer, 0.75) AS p75 FROM a WHERE outcome = 'right' GROUP BY user)
  SELECT a.*, p75.p75,
         (outcome = 'right' AND wrong = 0) AS right_first,
         (outcome = 'timeout' OR coalesce(ms_to_first_tap, 0) >= {STUCK_MS}) AS stuck,
         (outcome = 'right' AND ms_to_answer > p75.p75) AS slow,
         (outcome IN ('timeout', 'skipped')) AS missed
  FROM a LEFT JOIN p75 USING (user);
CREATE OR REPLACE VIEW word_mastery AS
  SELECT user, word, any_value(deck) AS deck, any_value(form) AS form,
         count(*) AS tries, count(*) FILTER (WHERE right_first) AS right_first,
         sum(wrong)::INT AS wrong, count(*) FILTER (WHERE stuck) AS stuck, count(*) FILTER (WHERE slow) AS slow,
         count(*) FILTER (WHERE missed) AS missed, round(avg(ms_to_answer))::INT AS mean_ms, max(ts) AS last_seen,
         (sum(wrong) + count(*) FILTER (WHERE stuck) + count(*) FILTER (WHERE missed))
           * pow(0.5, date_diff('second', max(ts), now()::TIMESTAMP) / 86400.0 / {HALF_LIFE_DAYS}) AS score
  FROM scored_attempts GROUP BY user, word;
"""


def load(repo=REPO, db=None, quiet=False):
    duckdb = duck()
    rows, seen = [], set()
    files = event_files(repo)
    for f in files:
        for ln in f.read_text(encoding="utf-8").splitlines():
            if not ln.strip():
                continue
            r = json.loads(ln)
            if r.get("id") in seen or not r.get("user") or not r.get("event"):
                continue
            seen.add(r.get("id"))
            rows.append(r)
    path = db_path(repo, db)
    con = duckdb.connect(path)
    con.execute("DROP TABLE IF EXISTS events")
    con.execute("""CREATE TABLE events (id VARCHAR, ts TIMESTAMP, user VARCHAR, device VARCHAR, session VARCHAR, page VARCHAR,
        seq INT, deck VARCHAR, form VARCHAR, card VARCHAR, mode VARCHAR, event VARCHAR, outcome VARCHAR, tries INT,
        replays INT, ms_to_first_tap DOUBLE, ms_to_answer DOUBLE, ms_on_card DOUBLE, tapped VARCHAR)""")
    cols = ["id", "ts", "user", "device", "session", "page", "seq", "deck", "form", "card", "mode", "event", "outcome",
            "tries", "replays", "ms_to_first_tap", "ms_to_answer", "ms_on_card", "tapped"]
    if rows:
        con.executemany(f"INSERT INTO events VALUES ({','.join('?' * len(cols))})",
                        [[(r.get(c).replace("Z", "") if c == "ts" and r.get(c) else r.get(c)) for c in cols] for r in rows])
    con.execute(SQL_VIEWS)
    if not quiet:
        n_users = con.execute("SELECT count(DISTINCT user) FROM events").fetchone()[0]
        print(f"mastery load: {len(rows)} events, {n_users} users, {len(files)} files -> {path}")
    return con


def words_index():
    """word -> {deck, form, page, ipa, zh, why} from data/decks.json (primary deck) + trial decks + gaokao3500."""
    idx = {}
    g = json.loads((ROOT / "data/gaokao3500.json").read_text())
    for w in g["words"]:
        idx.setdefault(w["word"].lower(), {"ipa": w.get("ipa", ""), "zh": w.get("gloss_zh", "")})
    for f in sorted((ROOT / "lab/bank/trial").glob("[rt]_*.json")):
        if f.name.endswith(".scenes.json"):
            continue
        for c in json.loads(f.read_text()).get("cards", []):
            e = idx.setdefault(c["word"].lower(), {})
            e.update({k: c[k] for k in ("ipa", "zh", "why", "split", "root") if c.get(k)})
    for d in json.loads((ROOT / "data/decks.json").read_text())["decks"]:
        for w in d["words"]:
            idx.setdefault(w.lower(), {}).update({"deck": d["file"], "form": d["form"], "page": d["page"]})
    return idx


def mastery_rows(con, user):
    q = con.execute("SELECT * FROM word_mastery WHERE user = ? ORDER BY score DESC, wrong DESC, mean_ms DESC, word", [user])
    names = [c[0] for c in q.description]
    return [dict(zip(names, r)) for r in q.fetchall()]


def report(user, repo=REPO, db=None, as_json=False):
    con = load(repo, db, quiet=as_json is not False)
    rows = mastery_rows(con, user)
    decks = con.execute("""SELECT deck, any_value(form), count(DISTINCT word), count(*), count(*) FILTER (WHERE right_first)
        FROM scored_attempts WHERE user = ? GROUP BY deck ORDER BY deck""", [user]).fetchall()
    out = {"user": user, "built": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
           "decks": [{"deck": d, "form": f, "words": w, "tries": t, "right_first": r} for d, f, w, t, r in decks],
           "words": [{k: (v.isoformat() if isinstance(v, dt.datetime) else round(v, 3) if isinstance(v, float) else v)
                      for k, v in r.items() if k != "user"} for r in rows]}
    rv = sorted(REVIEW.glob(f"{user}-*.json"))
    out["review"] = rv[-1].stem if rv else None       # newest review deck -> progress.html links deck.html?review=
    PROGRESS.mkdir(parents=True, exist_ok=True)
    (PROGRESS / f"{user}.json").write_text(json.dumps(out, ensure_ascii=False, indent=1))
    if as_json is None:                                 # called from next: file only
        return out
    if as_json:
        print(json.dumps(out, ensure_ascii=False, indent=1)); return out
    if not rows:
        print(f"mastery report: no attempts for user {user}"); return out
    hdr = ("word", "deck", "tries", "right1", "wrong", "stuck", "slow", "missed", "mean_ms", "last_seen", "score")
    tab = [(r["word"], r["deck"], r["tries"], r["right_first"], r["wrong"], r["stuck"], r["slow"], r["missed"],
            r["mean_ms"], str(r["last_seen"])[:16], f"{r['score']:.2f}") for r in rows]
    wid = [max(len(str(x)) for x in col) for col in zip(hdr, *tab)]
    for line in [hdr] + tab:
        print("  ".join(str(x).ljust(w) for x, w in zip(line, wid)))
    print(f"-- {user}: {len(rows)} words, {sum(1 for r in rows if r['score'] > 0)} weak; decks "
          + ", ".join(f"{d['deck']} {d['right_first']}/{d['tries']}" for d in out["decks"])
          + f"; json lab/bank/progress/{user}.json")
    return out


def next_deck(user, n=20, repo=REPO, db=None):
    con = load(repo, db, quiet=True)
    weak = [r for r in mastery_rows(con, user) if r["score"] > 0][:n]
    idx = words_index()
    today = dt.date.today().isoformat()
    cards = []
    for r in weak:
        e = idx.get(r["word"].lower(), {})
        cards.append({"word": r["word"], "ipa": e.get("ipa", ""), "zh": e.get("zh", ""), "why": e.get("why", ""),
                      **({"split": e["split"]} if e.get("split") else {}),
                      "deck": e.get("deck") or r["deck"], "form": e.get("form") or r["form"] or "block",
                      "page": e.get("page", ""), "seen_in": r["deck"], "score": round(r["score"], 3),
                      "wrong": r["wrong"], "stuck": r["stuck"], "missed": r["missed"]})
    name = f"{user}-{today}"
    deck = {"id": f"review:{name}", "kind": "review", "user": user, "name": f"Review for {user} ({today})",
            "name_zh": f"复习 · {today}", "rule": "weakest first: (wrong + stuck + missed) * 0.5^(days/7)",
            "intro": f"这一组是你最近答错、卡住或错过的 {len(cards)} 个词，最弱的在前。", "cards": cards}
    REVIEW.mkdir(parents=True, exist_ok=True)
    out = REVIEW / f"{name}.json"
    out.write_text(json.dumps(deck, ensure_ascii=False, indent=1))
    report(user, repo, db, as_json=None)                # refresh lab/bank/progress/<user>.json (links this deck)
    print(json.dumps(deck, ensure_ascii=False, indent=1))
    print(f"mastery next: {len(cards)} words -> {out.relative_to(ROOT)}  (open lab/deck.html?review={name})", file=sys.stderr)
    return deck, out


def selftest(repo=REPO):
    """E.3 test tool: after `bin/attempts.py selftest`, the _selftest review deck = exactly its wrong / timeout cards."""
    user = "_selftest"
    con = load(repo, quiet=True)
    want = {r[0] for r in con.execute("""SELECT DISTINCT card FROM events WHERE user = ? AND
        ((event = 'tap' AND outcome = 'wrong') OR outcome = 'timeout' OR event = 'skip')""", [user]).fetchall()}
    latest = con.execute("""SELECT card, outcome FROM events WHERE user = ? AND (outcome IN ('wrong','timeout'))
        AND session = (SELECT session FROM events WHERE user = ? AND page = 'bank2d.html' ORDER BY ts DESC LIMIT 1)""",
                         [user, user]).fetchall()
    deck, path = next_deck(user, n=1000, repo=repo)
    got = [c["word"] for c in deck["cards"]]
    rights = {r[0] for r in con.execute("""SELECT word FROM scored_attempts WHERE user = ? GROUP BY word
        HAVING bool_and(right_first)""", [user]).fetchall()}
    checks = {
        "latest selftest run has a wrong + timeout card": bool(latest),
        "review words == the selftest's wrong / timeout cards": set(got) == want and len(got) == len(set(got)),
        "latest run's wrong / timeout card in the deck": all(c in got for c, _ in latest),
        "no always-right-first word in the deck": not (set(got) & rights),
        "every card has a deck, form and zh": all(c["deck"] and c["form"] and c["zh"] for c in deck["cards"]),
        "deck file is valid JSON for deck.html": json.loads(path.read_text())["cards"] == deck["cards"],
    }
    for k, v in checks.items():
        print(f"  {'ok ' if v else 'BAD'} {k}", file=sys.stderr)
    print(f"words {got}; latest run {latest}", file=sys.stderr)
    ok = all(checks.values())
    print("SELFTEST PASS" if ok else "SELFTEST FAIL", file=sys.stderr)
    return 0 if ok else 1


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["load", "report", "next", "selftest"])
    ap.add_argument("--user")
    ap.add_argument("--n", type=int, default=20)
    ap.add_argument("--repo", default=REPO)
    ap.add_argument("--db")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    if a.cmd in ("report", "next") and not a.user:
        ap.error("--user is required")
    if a.cmd == "load":
        load(a.repo, a.db)
    elif a.cmd == "report":
        report(a.user, a.repo, a.db, a.json)
    elif a.cmd == "next":
        next_deck(a.user, a.n, a.repo, a.db)
    else:
        sys.exit(selftest(a.repo))

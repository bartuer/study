#!/usr/bin/env python3
"""Per-user word mastery from the card events, in DuckDB (plan 05 Phase E, goal G5; owner 2026-11-30T10:51Z, translated:
"in the backend we build DuckDB to analyse the users' usage data, which is the basis for generating cards again according
to the user's real mastery").

    python3 bin/mastery.py load   [--repo study/yqe] [--db PATH]   # events -> DuckDB (rebuilt each time; seconds)
    python3 bin/mastery.py report --user U [--json]                     # per-word table; writes lab/bank/progress/U.json
    python3 bin/mastery.py next   --user U [--n 20]                     # review deck -> lab/bank/review/U-<date>.json
    python3 bin/mastery.py selftest                                     # the E.3 test tool, on user _selftest
    python3 bin/mastery.py weak  --user U --subject math                # plan 06 A.5: per knowledge point Elo + uncertainty
    python3 bin/mastery.py probe --user U --subject math --minutes 30   # plan 06 A.5: the next probe set (kb item ids)
    python3 bin/mastery.py weak-clusters --user U --subject math [--view text|code]   # plan 06 K.5: weak step clusters

Sources (deduplicated by event id): study/yqe events/<user>/*.jsonl (hourly bin/attempts.py sync) PLUS the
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
REPO = os.environ.get("YQE_REPO", str(__import__("pathlib").Path(__file__).resolve().parents[1] / "yqe"))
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


# ---- plan 06 A.5: knowledge-point mastery for kb items (all subjects) ---------------------------------------------
# Elo-style per user x knowledge point (Context "Probe selection", kiss: no IRT fit).  A point's rating r starts at the
# population level 0; an item's difficulty d (0..1, from kb) maps to an item rating D = 400*logit(d) (d=.5 -> 0); the
# expected score of a probe is E = 1/(1+10^((D-r)/400)); after an attempt r += K*(s-E) with K shrinking as the point
# gets attempts (K = 400/(n+2) -> fast at first), and the uncertainty u = 1/sqrt(n+1).  A kb attempt is a plan-05 event
# row whose card = the kb item id (event answer/reveal/skip; right = outcome 'right').
import math as _m


class PointModel:
    """Per knowledge point for one user: p = P(weak) (the point is not held), n = attempts, u = binary entropy of p.
    Group-testing model: a held point is answered right with prob SR, a weak one with WR; an item is right only when
    each point it tests comes out right, P(right) = prod_p (p*WR + (1-p)*SR).  p is refit over ALL attempts by
    mean-field (each point's log-odds = prior + sum over its attempts of log P(outcome | p weak) / P(outcome | p held),
    the other points of the item at their current estimate), so a later right answer clears the innocent points of an
    earlier wrong multi-point item.  MEASURED in kb.py simulate against a sequential Elo update and a MAP Elo refit:
    those left the weak points ranked 3rd-30th after 3 probes; this one ranks them top-3."""
    PRIOR, SR, WR = .075, .98, .05   # prior ~ 3 weak in 40; SR = 1 - slip, WR = guess (MEASURED best of .95/.15, .98/.05)

    def __init__(self, points):
        self.p = {x: self.PRIOR for x in points}; self.n = {x: 0 for x in points}; self.att = []

    @property
    def r(self):   # the point set (and a rating-like score for sorting: higher = stronger)
        return {x: round(400 * (1 - 2 * v)) for x, v in self.p.items()}

    def u(self, x):
        v = min(max(self.p[x], 1e-9), 1 - 1e-9)
        return -(v * _m.log2(v) + (1 - v) * _m.log2(1 - v))

    def right(self, x):
        return self.p[x] * self.WR + (1 - self.p[x]) * self.SR

    def q(self, pts):
        return _m.prod(self.right(x) for x in pts)

    def update(self, points, d, right):
        points = [x for x in points if x in self.p]
        if points:
            self.att.append((tuple(points), bool(right)))
            for x in points:
                self.n[x] += 1
            self.fit()

    def fit(self, rounds=15):
        lo0 = _m.log(self.PRIOR / (1 - self.PRIOR)); mine = {}
        for i, (pts, _) in enumerate(self.att):
            for x in pts:
                mine.setdefault(x, []).append(i)
        for _ in range(rounds):
            new = dict(self.p)
            for x, idx in mine.items():
                lo = lo0
                for i in idx:
                    pts, ok = self.att[i]
                    o = _m.prod(self.right(y) for y in pts if y != x)
                    a, b = self.WR * o, self.SR * o
                    lo += _m.log(a / b) if ok else _m.log((1 - a) / (1 - b))
                new[x] = 1 / (1 + _m.exp(-max(min(lo, 50), -50)))
            self.p = new


def _H(q):
    return 0.0 if q <= 0 or q >= 1 else -(q * _m.log2(q) + (1 - q) * _m.log2(1 - q))


def probe_pick(model, items, weight, minutes, seen=(), shortlist=12, rank=None):
    """Context 'Probe selection' = information per minute.  Adaptive: the head of the returned list is the item with
    the largest EXPECTED drop of the weighted entropy of its points' weak/held state (both outcomes refit, weighted by
    the model's P(right)) per time_s; the tail is filled greedily by outcome entropy H(P(item right)) / time_s, spread
    over the subject, until sum(time_s) would pass `minutes`.  Call it again after each answer (the page does; so does
    kb.py simulate) -- MEASURED in simulate, re-picking after each answer finds 3 weak points of 40 in <= 3 probes on
    40/40 seeds, a fixed 30-min list 29/40 (the next item must depend on the last answer, as in any group test).
    rank: optional {item id: score} (plan 15 D, kb_drift.rank_key -- relevance x recency x exam nature) used ONLY as a
    tie-break: among items of equal information per minute the higher-ranked one comes first."""
    cand = [it for it in items if it["id"] not in seen and (it.get("quality") or 0) >= .8   # None = not verified yet (Phase M in flight)
            and it["knowledge"] and all(x in model.p for x in it["knowledge"]) and it["time_s"] <= minutes * 60]
    if not cand:
        return []
    def w(x):
        return weight.get(x, 1.0)
    rk = (lambda it: -(rank or {}).get(it["id"], 0.0))
    cheap = sorted(cand, key=lambda it: (-max(w(x) for x in it["knowledge"]) * _H(model.q(it["knowledge"])) / it["time_s"], rk(it)))
    # second shortlist: the items whose points are still most UNKNOWN per second (the upper bound of the entropy drop).
    # MEASURED plan 09 F.1 on the real Biology bank (1390 items, 54-450 s): the outcome-entropy list alone kept re-testing
    # cleared points with cheap 54 s items, so a weak point reachable only by 180 s items stayed untested (16/20 seeds).
    unk = sorted(cand, key=lambda it: (-sum(w(x) * model.u(x) for x in it["knowledge"]) / it["time_s"], rk(it)))
    short = list({id(it): it for it in cheap[:shortlist] + unk[:shortlist]}.values())
    head, hs = None, -1.0
    for it in short:
        ks = it["knowledge"]; q = model.q(ks); after = 0.0
        for ok, pr in ((True, q), (False, 1 - q)):
            mm = PointModel([]); mm.p = dict(model.p); mm.att = model.att + [(tuple(ks), ok)]; mm.fit(5)
            after += pr * sum(w(x) * mm.u(x) for x in ks)
        sc = (sum(w(x) * model.u(x) for x in ks) - after) / it["time_s"]
        if (sc > hs) if not rank else (sc > hs + 1e-12 or (head is not None and abs(sc - hs) <= 1e-12 and rk(it) < rk(head))):
            head, hs = it, sc
    picked, used, hits = [head], head["time_s"], {x: 1 for x in head["knowledge"]}
    rest = [it for it in cheap if it is not head]
    while True:
        best, bs = None, 0.0
        for it in rest:
            if used + it["time_s"] > minutes * 60:
                continue
            sc = max(w(x) for x in it["knowledge"]) * _H(model.q(it["knowledge"])) / it["time_s"] \
                / (1 + sum(hits.get(x, 0) for x in it["knowledge"]))
            if (sc > bs) if not rank else (sc > bs + 1e-12 or (best is not None and abs(sc - bs) <= 1e-12 and rk(it) < rk(best))):
                best, bs = it, sc
        if not best:
            return picked
        picked.append(best); used += best["time_s"]; rest.remove(best)
        for x in best["knowledge"]:
            hits[x] = hits.get(x, 0) + 1


def kb_items(subject):
    sys.path.insert(0, str(ROOT / "bin")); import kb  # noqa: E402
    return kb.read_items(subject), kb.read_knowledge(subject)


# ---- plan 13 Phase Z: generated items in the student loop (G5) ---------------------------------------------------------
GEN_MIN_N, GEN_TOL = 5, 0.2   # attempts before an observed difficulty counts; retire when outside the real range by > 0.2


def gen_served(user):
    """plan 13 J :interrupt: -- the owner reviews the G.3 samples and the J.2 blind sheet BEFORE any generated item is
    served to a student.  Until then only synthetic users (_selftest, _sim...) get them; KB_GEN_SERVE=1 = owner approved."""
    return user.startswith("_") or os.environ.get("KB_GEN_SERVE") == "1"


def kb_generated(subject):
    """accepted generated items (kb/<s>/generated/*.jsonl, gen.status accepted, source_rank 5) + blueprints by id"""
    sys.path.insert(0, str(ROOT / "bin")); import kb  # noqa: E402
    base = kb.KB / subject
    gen = [r for f in sorted((base / "generated").glob("*.jsonl")) for _, r in kb.jsonl(f)
           if (r.get("gen") or {}).get("status") == "accepted" and r.get("source_rank") == 5 and r.get("generated_from")]
    bps = {r["id"]: r for _, r in kb.jsonl(base / "blueprints.jsonl")}
    return gen, bps


def observed_difficulty(con, ids):
    """item -> (1 - right share, attempts) over ALL users' terminal kb events"""
    if not ids:
        return {}
    q = con.execute("""SELECT card, count(*), count(*) FILTER (WHERE outcome = 'right') FROM events
                       WHERE event IN ('answer','reveal','skip') AND card IN (SELECT unnest(?)) GROUP BY card""", [list(ids)])
    return {c: (1 - r / n, n) for c, n, r in q.fetchall()}


def gen_retired(gen, bps, con):
    """G5: a generated item whose observed difficulty (>= GEN_MIN_N attempts) is outside its blueprint's real range by
    > GEN_TOL is retired.  Real range = [min, max] observed difficulty of the blueprint's real items (>= GEN_MIN_N attempts
    each); while they have none, the blueprint's paper-position difficulty (kb_blueprint.py, difficulty_src)."""
    real_ids = {i for b in bps.values() for i in b.get("from", [])}
    od = observed_difficulty(con, {r["id"] for r in gen} | real_ids)
    out = {}
    for r in gen:
        d, n = od.get(r["id"], (None, 0))
        if n < GEN_MIN_N:
            continue
        bp = bps.get(r["generated_from"]) or {}
        rd = [od[i][0] for i in bp.get("from", []) if od.get(i, (0, 0))[1] >= GEN_MIN_N]
        lo, hi = (min(rd), max(rd)) if rd else (bp.get("difficulty", d),) * 2
        if d < lo - GEN_TOL or d > hi + GEN_TOL:
            out[r["id"]] = f"observed {d:.2f} (n={n}) outside [{lo:.2f}, {hi:.2f}] +- {GEN_TOL}"
    return out


def gen_open(real_pool, gen, seen):
    """serve rule: a generated item is eligible only AFTER real items of its points -- every one of its points has a real
    item the user already attempted, or no unseen real item of that point is left in the pool."""
    tried, left = set(), set()
    for it in real_pool:
        (tried if it["id"] in seen else left).update(it["knowledge"])
    return [g for g in gen if g["id"] not in seen and all(x in tried or x not in left for x in g["knowledge"])]


def kb_attempts(con, user, item_ids):
    q = con.execute("""SELECT card, outcome FROM events WHERE user = ? AND event IN ('answer','reveal','skip')
                       AND card IN (SELECT unnest(?)) ORDER BY ts""", [user, list(item_ids)])
    return q.fetchall()


def weak(user, subject, repo=REPO, db=None, k=10, as_json=False):
    items, know = kb_items(subject)
    byid = {it["id"]: it for it in items}
    m = PointModel([k_["id"] for k_ in know])
    con = load(repo, db, quiet=True)
    for card, outcome in kb_attempts(con, user, byid):
        it = byid[card]; m.update(it["knowledge"], it.get("difficulty"), outcome == "right")
    rows = sorted(({"point": p, "p_weak": round(m.p[p], 3), "attempts": m.n[p], "uncertainty": round(m.u(p), 3)} for p in m.p),
                  key=lambda r: (-r["p_weak"], -r["uncertainty"]))
    if as_json:
        print(json.dumps(rows[:k], ensure_ascii=False, indent=1))
    else:
        for r in rows[:k]:
            print(f"{r['point']:24s} p_weak {r['p_weak']:.2f}  attempts {r['attempts']:3d}  u {r['uncertainty']:.2f}")
    return rows


def rel_weight(know, floor=.5, cap=2.0):
    """probe weight per point = exam weight relative to the mean leaf weight, clipped to [floor, cap]; 1.0 for every
    point when no weight is set.  kb_weight.py writes weights as score shares (sum 1, ~0.01 each) -- used raw they
    scaled the information score 100x down next to unweighted points (MEASURED: simulate biology 4 probes 20/20 ->
    7/20 the moment weights were filled); a 0-weight point (never on a Beijing paper) still gets `floor`."""
    w = {k["id"]: k.get("weight") for k in know}
    vals = [v for v in w.values() if v]
    if not vals:
        return {k: 1.0 for k in w}
    mean = sum(vals) / len(vals)
    return {k: min(max((v or 0) / mean, floor), cap) for k, v in w.items()}


def kb_model(user, subject, repo=REPO, db=None, gen=False):
    """The user's PointModel over a subject's knowledge points, refit on every kb attempt (yqe events + unsynced
    lab/attempts); returns (model, items, by id, weight, seen item ids).  gen=True (probe / next_item, plan 13 Z): attempts
    on generated items count too, and `items` = real items + the generated items open to this user now (gen_open, not
    retired, gen_served)."""
    items, know = kb_items(subject)
    g, bps = kb_generated(subject) if gen else ([], {})
    byid = {it["id"]: it for it in items + g}
    m = PointModel([k_["id"] for k_ in know]); seen = set()
    con = load(repo, db or ":memory:", quiet=True)
    for card, outcome in kb_attempts(con, user, byid):
        it = byid[card]; seen.add(card); m.update(it["knowledge"], it.get("difficulty"), outcome == "right")
    weight = rel_weight(know)
    if g and gen_served(user):
        gone = gen_retired(g, bps, con)
        pool = [it for it in items if (it.get("quality") or 0) >= .8 and it.get("knowledge") and it.get("time_s")]
        items = items + [x for x in gen_open(pool, g, seen) if x["id"] not in gone]
    return m, items, byid, weight, seen


def weak_points(m, cut=.5):
    return sorted((x for x in m.p if m.n[x] and m.p[x] >= cut), key=lambda x: -m.p[x])


def probe(user, subject, minutes, repo=REPO, db=None, quiet=False):
    """The next 30-min set.  Points the model already calls weak (P(weak) >= .5) come FIRST: one fresh item each, the
    best quality, a single-point item when one exists, shortest first -- practice on the weakness, from another
    question than the ones that exposed it.  The rest of the time = probe_pick (information per minute)."""
    m, items, byid, weight, seen = kb_model(user, subject, repo, db, gen=True)
    pool = [it for it in items if it["id"] not in seen and (it.get("quality") or 0) >= .8 and it.get("knowledge")
            and it.get("time_s") and all(x in m.p for x in it["knowledge"])]
    pick, used, targets = [], 0.0, weak_points(m)
    for x in targets:
        c = [it for it in pool if x in it["knowledge"] and it not in pick and used + it["time_s"] <= minutes * 60]
        if c:
            it = min(c, key=lambda it: (len(it["knowledge"]), -(it.get("quality") or 0), it["time_s"]))
            pick.append(it); used += it["time_s"]
    taken = seen | {it["id"] for it in pick}
    pick += probe_pick(m, items, weight, (minutes * 60 - used) / 60, taken) if minutes * 60 - used >= 30 else []
    out = {"user": user, "subject": subject, "minutes": minutes, "items": [it["id"] for it in pick],
           "time_s": sum(it["time_s"] for it in pick), "min_quality": min((it.get("quality") or 0 for it in pick), default=None),
           "weak": [{"point": x, "p_weak": round(m.p[x], 3)} for x in targets],
           "on_weak": [it["id"] for it in pick if set(it["knowledge"]) & set(targets)], "attempts": len(m.att)}
    if not quiet:
        print(json.dumps(out, ensure_ascii=False))
    return pick, out


def probe_check(user, subject, minutes, pick, out, repo=REPO, db=None):
    """Phase Z test tool: invariants of one probe set + (user _selftest) the generated-item loop on a scratch event repo:
    (1) generated items exist; (2) set fits the minutes, quality >= .8; (3) every generated item served is open (its
    points' real items came first) and not retired; (4) _selftest scratch: before any attempt no generated item is open,
    after answering all real items of a point (wrong on one point) its generated items open and the weak point gets a
    generated item, and a generated item answered wrong
    GEN_MIN_N times (observed 1.0 vs an easier blueprint) is retired and no longer served."""
    import tempfile
    fails = []
    g, bps = kb_generated(subject)
    if not g:
        fails.append("no accepted generated items in kb")
    if out["time_s"] > minutes * 60:
        fails.append(f"time_s {out['time_s']} > {minutes * 60}")
    if pick and out["min_quality"] < .8:
        fails.append(f"min_quality {out['min_quality']}")
    m, items, byid, weight, seen = kb_model(user, subject, repo, db, gen=True)
    opened = {it["id"] for it in items if it.get("generated_from")}
    sg = [it["id"] for it in pick if it.get("generated_from")]
    bad = [i for i in sg if i not in opened]
    if bad:
        fails.append(f"generated served before its real items / retired: {bad[:3]}")
    if sg and not gen_served(user):
        fails.append("generated items served to a real user before the owner review (J :interrupt:)")
    rep = {"generated_accepted": len(g), "generated_open": len(opened), "generated_in_set": len(sg)}
    if user == "_selftest" and g:
        real, _ = kb_items(subject)
        real = [it for it in real if (it.get("quality") or 0) >= .8 and it.get("knowledge") and it.get("time_s")]
        byp = {}
        for it in real:
            for x in it["knowledge"]:
                byp.setdefault(x, []).append(it)
        # a blueprint with an easy position (difficulty <= .5) whose generated items have single-ish point sets
        tgt = next(x for x in sorted(g, key=lambda r: (len(r["knowledge"]), r["id"]))
                   if (bps.get(x["generated_from"]) or {}).get("difficulty", 1) <= .5 and all(k in byp for k in x["knowledge"]))
        with tempfile.TemporaryDirectory(prefix="mastery-z.") as tmp:
            d = Path(tmp) / "events" / "_selftest"; d.mkdir(parents=True)
            rows, t = [], 0
            def ans(card, ok):
                nonlocal t
                t += 1
                rows.append({"id": f"z-{t:05d}", "ts": f"2026-12-07T11:{t // 60 % 60:02d}:{t % 60:02d}.000Z", "user": "_selftest",
                             "device": "DSIMZ", "session": "SSIMZ", "page": "mastery.py", "seq": t, "deck": f"kb_{subject}",
                             "form": "card", "card": card, "mode": "quiz", "event": "answer", "outcome": "right" if ok else "wrong"})
                (d / "z.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
            _, it0, *_ = kb_model("_selftest", subject, tmp, ":memory:", gen=True)
            s0 = [i for i in it0 if i.get("generated_from")]
            if s0:
                fails.append(f"scratch: {len(s0)} generated items open before any real attempt")
            wk = tgt["knowledge"][0]            # every real item of the target's points answered; wrong on the 1st point
            for x in tgt["knowledge"]:
                for it in byp[x]:
                    if not any(r["card"] == it["id"] for r in rows):
                        ans(it["id"], wk not in it["knowledge"])
            _, it1, _, _, seen1 = kb_model("_selftest", subject, tmp, ":memory:", gen=True)
            o1 = {i["id"] for i in it1 if i.get("generated_from")}
            if tgt["id"] not in o1:
                fails.append(f"scratch: {tgt['id']} not open after its points' real items")
            pk, _ = probe("_selftest", subject, minutes, tmp, ":memory:", quiet=True)
            served = [i["id"] for i in pk if i.get("generated_from")]
            if any(i not in o1 for i in served):
                fails.append("scratch: a served generated item is not open")
            if not served:
                fails.append(f"scratch: weak point {wk} has no unseen real item left, yet no generated item was served")
            for _ in range(GEN_MIN_N):                  # the target turns out much harder than its blueprint -> retire
                ans(tgt["id"], False)
            con = load(tmp, ":memory:", quiet=True)
            gone = gen_retired(g, bps, con)
            _, it2, *_ = kb_model("_selftest", subject, tmp, ":memory:", gen=True)
            if tgt["id"] not in gone or any(i["id"] == tgt["id"] for i in it2):
                fails.append(f"scratch: {tgt['id']} not retired after {GEN_MIN_N} wrong ({gone.get(tgt['id'])})")
            rep.update(scratch_target=tgt["id"], scratch_real_answered=len(rows) - GEN_MIN_N, scratch_open=len(o1),
                       scratch_weak=wk, scratch_served=served, scratch_retired=gone.get(tgt["id"]))
    print(json.dumps(rep, ensure_ascii=False))
    for f in fails:
        print("  FAIL " + f, file=sys.stderr)
    print("PROBE PASS" if not fails else "PROBE FAIL", file=sys.stderr)
    return 0 if not fails else 1


def next_item(user, subject, left_min, extra_seen=(), repo=REPO, db=None):
    """lab/item.html: the ONE next item of a sitting with `left_min` minutes left (probe_pick head; it depends on the
    last answer, as in the simulate), plus the user's current weak points.  None when nothing fits."""
    m, items, byid, weight, seen = kb_model(user, subject, repo, db, gen=True)
    pick = probe_pick(m, items, weight, left_min, seen | set(extra_seen))
    return (pick[0] if pick else None), [{"point": x, "p_weak": round(m.p[x], 3)} for x in weak_points(m)[:5]]


# ---- plan 06 K.5: weakness by step cluster (a METHOD spread over many knowledge points) --------------------------------
VIEW_KEY = {"text": "text", "code": "code_cluster"}


def kb_clusters(subject, view="text"):
    """(clusters by id, item -> [cluster ids of its first solution's steps], item -> stem cluster) from K.3 files"""
    sys.path.insert(0, str(ROOT / "bin")); import kb  # noqa: E402
    base = kb.KB / subject
    cl = {r["id"]: r for r in map(json.loads, (base / "clusters.jsonl").read_text().splitlines()) if r["view"] in (view, "stem")}
    by_item, stem = {}, {}
    for r in map(json.loads, (base / "step_clusters.jsonl").read_text().splitlines()):
        stem[r["item"]] = r["stem"]
        c = r.get(VIEW_KEY[view] + "_near") or r[VIEW_KEY[view]]   # noise -> nearest cluster (kb_embed.assign_near)
        if "#s0." in r["step"] and c:
            by_item.setdefault(r["item"], []).append(c)
    return cl, {k: sorted(set(v)) for k, v in by_item.items()}, stem


def weak_clusters(user, subject, view="text", repo=REPO, db=None, k=10, as_json=False, min_q=2):
    """K.5: failed steps per cluster across >= `min_q` distinct questions, persistence-weighted, ranked.  A failed attempt
    with fail_step (K.4, lab/item.html) counts that step's cluster; without it, every cluster of the item's solution
    counts 1/n (the group test below then separates them).  Also the cluster PointModel's P(weak).  `probe` = for the top
    cluster, fresh items that contain it, from a DIFFERENT stem cluster than the questions that exposed it."""
    cl, ic, stem = kb_clusters(subject, view)
    con = load(repo, db or ":memory:", quiet=True)
    rows = con.execute("""SELECT card, outcome FROM events WHERE user = ? AND event IN ('answer','reveal','skip')
                          AND card IN (SELECT unnest(?)) ORDER BY ts""", [user, list(ic)]).fetchall()
    try:
        fs = dict(con.execute("SELECT card, any_value(fail_step) FROM events WHERE user = ? AND fail_step IS NOT NULL GROUP BY card", [user]).fetchall())
    except Exception:  # noqa: BLE001 -- events has no fail_step column until K.4 ships
        fs = {}
    m = PointModel([c for c in cl if ".stem." not in c]); fail, qs = {}, {}
    for card, outcome in rows:
        cs = ic[card]; m.update(cs, None, outcome == "right")
        if outcome != "right":
            hit = [fs[card]] if card in fs and fs[card] in cl else cs
            for c in hit:
                fail[c] = fail.get(c, 0) + 1 / len(hit); qs.setdefault(c, set()).add(card)
    out = sorted(({"cluster": c, "name": cl[c]["name"], "failed_steps": round(fail[c], 2), "questions": len(qs[c]),
                   "persistence": cl[c]["persistence"], "score": round(fail[c] * cl[c]["persistence"], 3),
                   "p_weak": round(m.p.get(c, 0), 3)} for c in fail if len(qs[c]) >= min_q),
                 key=lambda r: (-r["p_weak"], -r["score"]))[:k]
    for r in out:
        bad = {stem.get(q) for q in qs[r["cluster"]]}
        r["probe"] = [i for i, cs in ic.items() if r["cluster"] in cs and i not in qs[r["cluster"]] and stem.get(i) not in bad][:3]
    if as_json:
        print(json.dumps(out, ensure_ascii=False, indent=1))
    else:
        for r in out:
            print(f"{r['cluster']:24s} {r['name'][:14]:14s} p_weak {r['p_weak']:.2f} failed {r['failed_steps']:5.1f} in {r['questions']} q"
                  f"  pers {r['persistence']:.2f}  probe {r['probe']}")
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["load", "report", "next", "selftest", "weak", "probe", "weak-clusters"])
    ap.add_argument("--view", default="text", choices=["text", "code"])
    ap.add_argument("--subject")
    ap.add_argument("--minutes", type=float, default=30)
    ap.add_argument("--user")
    ap.add_argument("--n", type=int, default=20)
    ap.add_argument("--repo", default=REPO)
    ap.add_argument("--db")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    if a.cmd in ("report", "next", "weak", "probe", "weak-clusters") and not a.user:
        ap.error("--user is required")
    if a.cmd in ("weak", "probe", "weak-clusters") and not a.subject:
        ap.error("--subject is required")
    if a.cmd == "load":
        load(a.repo, a.db)
    elif a.cmd == "report":
        report(a.user, a.repo, a.db, a.json)
    elif a.cmd == "next":
        next_deck(a.user, a.n, a.repo, a.db)
    elif a.cmd == "weak":
        weak(a.user, a.subject, a.repo, a.db, as_json=a.json)
    elif a.cmd == "weak-clusters":
        weak_clusters(a.user, a.subject, a.view, a.repo, a.db, as_json=a.json)
    elif a.cmd == "probe":
        pk, out = probe(a.user, a.subject, a.minutes, a.repo, a.db)
        sys.exit(probe_check(a.user, a.subject, a.minutes, pk, out, a.repo, a.db))
    else:
        sys.exit(selftest(a.repo))

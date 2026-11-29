#!/usr/bin/env python3
"""Select missed and due challenges, summarize history, or grade one Lark reply."""

import argparse
import json
import os
from pathlib import Path
import sys
import unicodedata
from datetime import datetime, timezone

import duckdb

from record import SAFE, validate


def history(repo, student, deck=None, now=None):
    if not SAFE.fullmatch(student):
        raise ValueError("invalid student key")
    files = sorted(str(p) for p in (Path(repo) / "attempts" / student).glob("*.jsonl")
                   if p.stat().st_size)
    if not files:
        return []
    now = now or datetime.now(timezone.utc)
    with duckdb.connect() as db:
        db.execute("""
            CREATE TABLE attempts AS SELECT * FROM read_json(
                ?, format='newline_delimited', columns={
                    id:'VARCHAR', ts:'TIMESTAMPTZ', student:'VARCHAR', deck:'VARCHAR',
                    item:'VARCHAR', prompt:'VARCHAR', expected:'VARCHAR',
                    answer:'VARCHAR', correct:'BOOLEAN'
                })
            WHERE student = ? AND (? IS NULL OR deck = ?)
        """, [files, student, deck, deck])
        result = db.execute("""
            WITH ranked AS (
                SELECT *, row_number() OVER (
                    PARTITION BY deck, item ORDER BY ts DESC, id DESC
                ) AS rn FROM attempts
            ), items AS (
                SELECT deck, item, max(ts) AS last_ts,
                    arg_max(correct, rn * -1) AS last_correct,
                    coalesce(min(rn) FILTER (WHERE NOT correct) - 1, count(*)) AS streak,
                    count(*) AS attempts, count(*) FILTER (WHERE correct) AS correct_count,
                    count(*) FILTER (WHERE NOT correct) AS misses,
                    arg_max(prompt, rn * -1) AS prompt,
                    arg_max(expected, rn * -1) AS expected,
                    arg_max(answer, rn * -1) FILTER (WHERE NOT correct) AS wrong_answer
                FROM ranked GROUP BY deck, item
            )
            SELECT * EXCLUDE (last_ts), CAST(last_ts AS VARCHAR) AS last_ts, last_ts + CASE
                WHEN streak = 0 THEN INTERVAL '1 day'
                WHEN streak = 1 THEN INTERVAL '2 days'
                WHEN streak = 2 THEN INTERVAL '4 days'
                ELSE INTERVAL '8 days' END <= ? AS due
            FROM items ORDER BY last_correct, last_ts, deck, item
        """, [now])
        names = [col[0] for col in result.description]
        return [dict(zip(names, row)) for row in result.fetchall()]


def next_deck(rows, student, deck, n=20):
    items = [{"item": r["item"], "prompt": r["prompt"] or r["item"],
              "expected": r["expected"] or ""}
             for r in rows if r["streak"] < 3 and (not r["last_correct"] or r["due"])]
    return {"deck": deck, "student": student, "mode": "flip", "lang": "en", "items": items[:n]}


def compact(value):
    return json.dumps(value, ensure_ascii=True, separators=(",", ":"))


def summary(rows, student):
    decks = {}
    for row in rows:
        d = decks.setdefault(row["deck"], {"deck": row["deck"], "seen": 0, "attempts": 0,
                                         "correct": 0, "mastered": 0, "due": 0, "top_missed": []})
        d["seen"] += 1
        d["attempts"] += row["attempts"]
        d["correct"] += row["correct_count"]
        d["mastered"] += row["streak"] >= 3
        d["due"] += row["streak"] < 3 and (not row["last_correct"] or row["due"])
    for d in decks.values():
        d["correct_pct"] = round(100 * d.pop("correct") / d.pop("attempts"), 1)
        missed = sorted((r for r in rows if r["deck"] == d["deck"] and r["misses"]),
                        key=lambda r: (-r["misses"], r["item"]))[:5]
        d["top_missed"] = [{"item": r["item"][:80], "misses": r["misses"],
                            "answer": (r["wrong_answer"] or "")[:120]} for r in missed]
    out = {"student": student, "decks": list(decks.values()), "omitted_decks": 0}
    # Keep valid JSON within the brain's byte budget, including escaped non-ASCII answers.
    while len(compact(out).encode("utf-8")) + 1 >= 2048:
        detailed = [d for d in out["decks"] if d["top_missed"]]
        if detailed:
            max(detailed, key=lambda d: len(compact(d)))["top_missed"].pop()
        else:
            out["decks"].pop()
            out["omitted_decks"] += 1
    return out


def normalized(text):
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def grade(question, answer, student, deck):
    if not isinstance(question, dict) or not isinstance(question.get("item"), str):
        raise ValueError("question needs a stable item key")
    if not isinstance(question.get("expected"), str) or not question["expected"].strip():
        raise ValueError("question needs a nonempty expected answer")
    if any(key in question and question[key] != value
           for key, value in (("student", student), ("deck", deck))):
        raise ValueError("pending question belongs to another student or deck")
    correct = normalized(answer) == normalized(question["expected"])
    rec, error = validate({"student": student, "deck": deck, "item": question["item"],
                           "prompt": question.get("prompt", question["item"]),
                           "expected": question["expected"], "answer": answer, "correct": correct,
                           "score": int(correct), "max": 1, "source": "lark", "input": "text",
                           "grader": "auto"})
    if error:
        raise ValueError(error)
    return rec


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("student")
    ap.add_argument("deck", nargs="?")
    ap.add_argument("-n", type=int, default=20)
    ap.add_argument("--repo", default=os.environ.get("YQE_REPO", "/workspace/yqe"))
    modes = ap.add_mutually_exclusive_group()
    modes.add_argument("--summary", action="store_true")
    modes.add_argument("--grade", metavar="QUESTION_JSON",
                       help="read the reply from stdin and emit one attempt for record.py")
    args = ap.parse_args()
    if not args.summary and args.deck is None:
        ap.error("deck is required unless --summary is used")
    if args.n < 1:
        ap.error("-n must be positive")
    try:
        if args.grade:
            question = json.loads(Path(args.grade).read_text(encoding="utf-8"))
            out = grade(question, sys.stdin.read(), args.student, args.deck)
        else:
            rows = history(args.repo, args.student, args.deck)
            out = summary(rows, args.student) if args.summary else next_deck(
                rows, args.student, args.deck, args.n)
        print(compact(out))
    except (ValueError, OSError, duckdb.Error) as exc:
        print(f"next: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

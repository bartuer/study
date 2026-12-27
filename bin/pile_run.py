#!/usr/bin/env python3
"""Plan 04 Z: one pile end to end -- map page -> pile deck -> result.json -> yqe -> status line.

  pile_run.py deck STUDENT [--repo YQE] [--out lab/play]   next pile (next.py --pile) -> gen.py flashcard page
                                                         lab/play/<STUDENT>.pile.html; prints pile info + map URL
  pile_run.py status STUDENT [--repo YQE] [--phases A,B]   one status line (JSON): phases done, piles mastered,
                                                         words mastered, taxonomy coverage %

The map page links to the deck with `rootmap.html?deck=<STUDENT>.pile`.  The student plays the deck, sends
`<STUDENT>.pile.result.json` to the study chat, and the pool records it with `record.py --result-json`
(fix.archive/05.flashcard.result.brief.md); the next `deck` call then picks the next pile.
"""
import argparse
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "bin"))
from gen import generate  # noqa: E402
from next import history, load_piles, next_pile, pile_state  # noqa: E402
from record import SAFE  # noqa: E402

DECK = "gaokao3500"
PHASES = "ABCDE"


def cmd_deck(a):
    if not SAFE.fullmatch(a.student):
        raise ValueError("invalid student key")
    picked = next_pile(history(a.repo, a.student, DECK), a.student, DECK, *load_piles(), a.n)
    info = {k: v for k, v in picked.items() if k != "deck"}
    if picked["deck"] is None:
        print(json.dumps(info))
        return 3
    deck = picked["deck"] | {"ui": "zh", "send": {"name": f"{a.student}.pile.result.json"}}
    out = Path(a.out) / f"{a.student}.pile.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(generate((ROOT / "templates/flashcard.html").read_text(), deck), encoding="utf-8")
    info |= {"page": str(out.relative_to(ROOT)) if out.is_relative_to(ROOT) else str(out),
             "map": f"lab/rootmap.html?deck={a.student}.pile", "items": len(deck["items"]),
             "first": deck["items"][0]["item"]}
    print(json.dumps(info))
    return 0


def status(repo, student, phases=""):
    piles, _ = load_piles()
    rows = {r["item"]: r for r in history(repo, student, DECK)}
    states = [pile_state(p, rows) for p in piles]
    bank = {w["word"] for w in json.loads((ROOT / "data/gaokao3500.json").read_text(encoding="utf-8"))["words"]}
    placed = {w["word"] for p in piles for w in p["words"]}
    done = [p for p in PHASES if p in phases.replace(",", "")]
    return {"plan": "04", "phases_done": f"{len(done)}/{len(PHASES)}", "phases": "".join(done),
            "piles_mastered": sum(s["mastered"] for s in states), "piles_started": sum(s["started"] for s in states),
            "piles": len(piles), "words_mastered": sum(1 for r in rows.values() if r["streak"] >= 3),
            "words_seen": len(rows), "coverage_pct": round(100.0 * len(bank & placed) / len(bank), 1)}


def cmd_status(a):
    print(json.dumps(status(a.repo, a.student, a.phases)))
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("deck", "status"):
        p = sub.add_parser(name)
        p.add_argument("student")
        p.add_argument("--repo", default=os.environ.get("YQE_REPO", str(__import__("pathlib").Path(__file__).resolve().parents[1] / "yqe")))
    sub.choices["deck"].add_argument("--out", default=str(ROOT / "lab" / "play"))
    sub.choices["deck"].add_argument("-n", type=int, default=20)
    sub.choices["status"].add_argument("--phases", default="")
    a = ap.parse_args()
    try:
        return {"deck": cmd_deck, "status": cmd_status}[a.cmd](a)
    except (ValueError, OSError) as exc:
        print(f"pile_run: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""kb_time -- set item time_s from the paper rule (plan 06 Context "Item schema"; orch ruling hitl 20261202T094545Z-f1bab4).

    python3 bin/kb_time.py <subject> [--minutes 120 --points 150] [--dry-run]

Rule:
  * an item with a score (Beijing papers, GAOKAO-Bench / MM / h db rows): time_s = paper minutes x 60 x score / paper points
  * an item without a score (textbook exercises): the median time_s of the same type (and difficulty, when both sides
    have one) among the CURRENT-format Beijing papers (bjgk-2020 onward), measured from the kb itself
  * override: an item with time_src == "hand" is never changed (a hand-set value wins)
Every changed item gets time_src = "paper-rule" | "paper-type-median:<type>[:<difficulty>]".  Prints before / after.
"""
import argparse
import json
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

KB = Path(__file__).resolve().parents[1] / "kb"
PAPER = {"math": (120, 150)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("subject")
    ap.add_argument("--minutes", type=float); ap.add_argument("--points", type=float)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    minutes, points = PAPER.get(a.subject, (None, None))
    minutes = a.minutes or minutes; points = a.points or points
    if not minutes or not points:
        sys.exit(f"no paper minutes/points for {a.subject}: pass --minutes --points")
    files = sorted((KB / a.subject / "items").glob("*.jsonl"))
    by = {f: [json.loads(l) for l in f.read_text().splitlines() if l.strip()] for f in files}
    rule = lambda sc: round(minutes * 60 * sc / points, 1)
    # type (and type+difficulty) medians over current-format papers, from their own rule values
    med, medd = defaultdict(list), defaultdict(list)
    for f, rows in by.items():
        if not f.stem.startswith("bjgk-") or not f.stem[5:9].isdigit() or int(f.stem[5:9]) < 2020:
            continue
        for r in rows:
            if r.get("score"):
                med[r.get("type")].append(rule(r["score"]))
                if r.get("difficulty") is not None:
                    medd[(r.get("type"), r["difficulty"])].append(rule(r["score"]))
    med = {k: statistics.median(v) for k, v in med.items()}
    medd = {k: statistics.median(v) for k, v in medd.items() if len(v) >= 3}
    print(f"paper rule {minutes:g} min / {points:g} pts; current-paper type medians: "
          + ", ".join(f"{k} {v:g} s (n={len([1 for f, rows in by.items() if f.stem.startswith('bjgk-202') for r in rows if r.get('type') == k])})"
                      for k, v in sorted(med.items())))
    before, after, changed, kept, why = Counter(), Counter(), 0, 0, Counter()
    for f, rows in by.items():
        dirty = False
        for r in rows:
            before[r.get("time_s")] += 1
            if r.get("time_src") == "hand":
                kept += 1; after[r.get("time_s")] += 1; continue
            if r.get("score"):
                t, src = rule(r["score"]), "paper-rule"
            elif (r.get("type"), r.get("difficulty")) in medd:
                t, src = medd[(r.get("type"), r.get("difficulty"))], f"paper-type-median:{r.get('type')}:{r.get('difficulty')}"
            elif r.get("type") in med:
                t, src = med[r["type"]], f"paper-type-median:{r.get('type')}"
            else:
                t, src = r.get("time_s"), r.get("time_src")
            if r.get("time_s") is not None and t is not None and abs(t - r["time_s"]) <= 1.0:
                t = r["time_s"]   # already the rule up to the splitter's rounding of shared scores: keep, only label it
            if t != r.get("time_s") or src != r.get("time_src"):
                if t != r.get("time_s"):
                    changed += 1; why[src.split(":")[0] + ":" + str(r.get("type"))] += 1
                r["time_s"], r["time_src"] = t, src
                dirty = True
            after[r.get("time_s")] += 1
        if dirty and not a.dry_run:
            f.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    n = sum(before.values())
    print(f"{a.subject}: {n} items, {changed} time_s changed {dict(why)}, {kept} hand-set kept"
          + (" (dry run)" if a.dry_run else ""))
    print(f"  before: {before.most_common(6)}")
    print(f"  after:  {after.most_common(6)}")


if __name__ == "__main__":
    main()

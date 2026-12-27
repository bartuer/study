#!/usr/bin/env python3
"""Scorebook: every set a student does (real paper, mock, or a set we wrote) is scored per item and linked to the
kb knowledge points, the method ids, and similar real items from the bank (owner Feishu 2026-12-27T04:54Z).

  data/scorebook/<user>.jsonl   one row per item attempt:
      {set, item, kind (choice|short), score, max, picked, key, knowledge: [K ids], methods: [M ids],
       cause (knowledge-gap text, English), cause_class (one of CLASSES), source (where the set came from), ts}
  python3 bin/scorebook.py report <user>          # per set score, per knowledge point lost points, similar real items
  python3 bin/scorebook.py check  <user>          # every K/M id exists in kb; score <= max; lost points carry a class
  python3 bin/scorebook.py practice <user> [n]     # targeted set: n real items per top-lost point (bjgk, newest first)

Similar real items = kb/<subject>/items whose knowledge list shares the row's leaf point, real papers (bjgk) first,
then district mocks; capped at 3.  Kept stdlib-only and read-only on kb (kiss: no new db).
"""
import json, sys, collections
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KB, SB = ROOT / "kb", ROOT / "data/scorebook"
# root-cause classes for a lost point (owner Feishu 12-27T05:21Z: DeepRCA needs statistics and classification);
# knowledge gaps only -- never the student's process (u4 04:41Z)
CLASSES = {"vocab": "content word / loan character / polysemy not known",
           "function_word": "function word or fixed structure misjudged",
           "translation": "a key word or pattern not rendered in translation",
           "locate": "the passage sentence the question points to was not found or not used (owner 2026-12-27T09:18Z: "
                     "locating the right sentence is the trainable skill; kept apart from comprehension)",
           "comprehension": "author view / text meaning misread (the right sentence was found)",
           "answer_form": "the question type asked for a different answer shape (e.g. layers vs methods)",
           "culture": "classical cultural knowledge"}


def jl(p):
    return [json.loads(l) for l in open(p, encoding="utf-8") if l.strip()] if Path(p).exists() else []


def subject(k):
    return k.split(".")[0]


def names(sub):
    return {r["id"]: r["name"] for f in ("knowledge.jsonl", "methods.jsonl") for r in jl(KB / sub / f)}


def similar(sub, kid, n=3):
    rows = [r for f in sorted((KB / sub / "items").glob("*.jsonl")) for r in jl(f) if kid in r.get("knowledge", [])]
    rows.sort(key=lambda r: (0 if ".bjgk." in r["id"] else 1, -(r.get("year") or 0)))
    return [r["id"] for r in rows[:n]]


def report(user):
    rows = jl(SB / f"{user}.jsonl")
    if not rows:
        print(f"no scorebook rows for {user}"); return 1
    sub = subject((rows[0].get("knowledge") or ["chinese"])[0])
    nm = names(sub)
    sets = collections.OrderedDict()
    for r in rows:
        sets.setdefault(r["set"], []).append(r)
    for s, rs in sets.items():
        got, mx = sum(r["score"] for r in rs), sum(r["max"] for r in rs)
        print(f"== {s}  {got:g}/{mx:g}  ({rs[0].get('source', '')})")
        for r in rs:
            mark = "ok" if r["score"] >= r["max"] else ("part" if r["score"] > 0 else "x")
            print(f"  {r['item']:<6} {r['score']:g}/{r['max']:g} {mark:<4} picked={r.get('picked', '-')} key={r.get('key', '-')}"
                  f"  K={','.join(r['knowledge'])}  M={','.join(r.get('methods', []))}")
            if mark != "ok" and r.get("cause"):
                print(f"         cause: {r['cause']}")
    by = collections.defaultdict(lambda: [0.0, 0])
    for r in rows:
        if r["score"] < r["max"]:
            c = by[r.get("cause_class", "unclassified")]; c[0] += r["max"] - r["score"]; c[1] += 1
    print("== points lost by root-cause class (all sets)")
    for k, (v, n) in sorted(by.items(), key=lambda x: -x[1][0]):
        print(f"  {k:<15} {v:5.1f} pts  {n} items  {CLASSES.get(k, '')}")
    lost = collections.Counter()
    for r in rows:
        for k in r["knowledge"]:
            lost[k] += (r["max"] - r["score"]) / len(r["knowledge"])
    print("== points lost by knowledge point (all sets)")
    for k, v in lost.most_common():
        if v > 0:
            print(f"  {k:<18} {v:5.1f}  {nm.get(k, '?')}  similar real: {', '.join(similar(sub, k))}")
    return 0


def check(user):
    rows, bad = jl(SB / f"{user}.jsonl"), 0
    for r in rows:
        nm = names(subject((r.get("knowledge") or ["x"])[0]))
        for x in r.get("knowledge", []) + r.get("methods", []):
            if x not in nm:
                print(f"unknown id {x} in {r['set']} {r['item']}"); bad += 1
        if r["score"] < r["max"] and r.get("cause_class") not in CLASSES:
            print(f"lost points without a cause_class in {r['set']} {r['item']}"); bad += 1
        if not 0 <= r["score"] <= r["max"]:
            print(f"score out of range in {r['set']} {r['item']}"); bad += 1
    print(f"scorebook check {user}: {len(rows)} rows, {bad} problems")
    return 1 if bad else 0


def practice(user, n=3):
    rows = jl(SB / f"{user}.jsonl")
    lost = collections.Counter()
    for r in rows:
        for k in r["knowledge"]:
            lost[k] += (r["max"] - r["score"]) / len(r["knowledge"])
    if not rows or not +lost:
        print(f"no lost points for {user}"); return 1
    nm = names(subject(rows[0]["knowledge"][0]))
    for k, v in (+lost).most_common(3):
        print(f"== {k} {nm.get(k, '?')}  lost {v:.1f}")
        for i in similar(subject(k), k, int(n)):
            print(f"  {i}")
    return 0


if __name__ == "__main__":
    cmd, user = (sys.argv[1:3] + [None, None])[:2]
    if cmd == "practice":
        sys.exit(practice(user, *(sys.argv[3:4])))
    sys.exit({"report": report, "check": check}.get(cmd, lambda u: print(__doc__) or 2)(user))

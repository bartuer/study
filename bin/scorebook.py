#!/usr/bin/env python3
"""Scorebook: every set a student does (real paper, mock, or a set we wrote) is scored per item and linked to the
kb knowledge points, the method ids, and similar real items from the bank (owner Feishu 2026-12-27T04:54Z).

  data/scorebook/<user>.jsonl   one row per item attempt:
      {set, item, kind (choice|short), score, max, picked, key, knowledge: [K ids], methods: [M ids],
       cause (knowledge-gap text, English), source (where the set came from), ts}
  python3 bin/scorebook.py report <user>          # per set score, per knowledge point lost points, similar real items
  python3 bin/scorebook.py check  <user>          # every K/M id exists in kb; score <= max

Similar real items = kb/<subject>/items whose knowledge list shares the row's leaf point, real papers (bjgk) first,
then district mocks; capped at 3.  Kept stdlib-only and read-only on kb (kiss: no new db).
"""
import json, sys, collections
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KB, SB = ROOT / "kb", ROOT / "data/scorebook"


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
        if not 0 <= r["score"] <= r["max"]:
            print(f"score out of range in {r['set']} {r['item']}"); bad += 1
    print(f"scorebook check {user}: {len(rows)} rows, {bad} problems")
    return 1 if bad else 0


if __name__ == "__main__":
    cmd, user = (sys.argv[1:3] + [None, None])[:2]
    sys.exit({"report": report, "check": check}.get(cmd, lambda u: print(__doc__) or 2)(user))

#!/usr/bin/env python3
"""Plan 16 A.1: how complete is the bank -- per subject x paper kind.

    python3 bin/kb_complete.py report [subject ...] [--json]

Columns per (subject, paper kind): items, with knowledge ids, with an answer, verify=verified (two models agree),
official-only, needs_review (with / without a written review_reason), no solution text, step split (any row in
steps.jsonl), stale split (the item's solutions changed since: sol_hash differs), items in step_clusters.jsonl.
Paper kind is read off the source id: bjgk* real, (hd|xc|cy|dc)-(qm|ym|em)-YYYY mock, tb-* textbook, gkb*/gkmm*
other-province, the rest other.
Exit 1 when any cell is below its goal (plan 16 Goal): split 100 % and 0 stale (G1), clusters cover every split item
(G2), verified >= 97 % per subject and needs_review without a reason 0 (G3).  The verified ratio leaves out "nocheck"
items (review_kind listening / writing: english listening without audio, open writing), plan 16 Phase F gate.
KB_DIR overrides the kb checkout (default <repo>/kb).
"""
import glob
import json
import os
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from kb_audit import KB, SUBJECTS, jl  # noqa: E402
from kb_steps import sol_hash  # noqa: E402

KINDS = ["real", "mock", "textbook", "other-prov", "other"]
COLS = ["items", "knowledge", "answer", "verified", "official", "review", "review_noreason", "nosol", "split", "stale",
        "clustered", "nocheck"]
VERIFIED_GOAL = 0.97
NOCHECK = ("listening", "writing", "writing-rubric")   # review_kind values outside the verified gate (plan 16 F decision 08:35Z; writing-rubric = open writing that now carries its published rubric / model essay, plan 17 follow-up 3)


def kind(source):
    if source.startswith("bjgk"):
        return "real"
    if re.match(r"(hd|xc|cy|dc)-(qm|ym|em)-\d{4}", source):
        return "mock"
    if source.startswith("tb-"):
        return "textbook"
    if source.split("-")[0] in ("gkb", "gkmm"):
        return "other-prov"
    return "other"


def subject_table(s):
    steps = defaultdict(set)
    for r in jl(KB / s / "steps.jsonl"):
        steps[r["item"]].add(r["sol_hash"])
    clustered = {r["item"] for r in jl(KB / s / "step_clusters.jsonl")}
    t = defaultdict(Counter)
    for f in sorted(glob.glob(str(KB / s / "items" / "*.jsonl"))):
        k = kind(Path(f).stem)
        for d in jl(f):
            c = t[k]; i = d["id"]
            c["items"] += 1
            c["knowledge"] += bool(d.get("knowledge"))
            c["answer"] += bool(str(d.get("answer") or "").strip())
            v = d.get("verify"); v = v.get("status") if isinstance(v, dict) else v
            # Phase F gate: items a two-model check cannot apply to (english listening without audio, open writing)
            # carry review_kind listening / writing + a reason; they leave the verified ratio (both sides), counted apart
            nock = d.get("review_kind") in NOCHECK
            c["nocheck"] += nock
            c["verified"] += v == "verified" and not nock
            c["official"] += v == "official-only"
            if "needs_review" in (d.get("tags") or []):
                c["review"] += 1
                c["review_noreason"] += not d.get("review_reason")
            c["nosol"] += not d.get("solutions")
            if i in steps:
                c["split"] += 1
                c["stale"] += sol_hash(d) not in steps[i]
                c["clustered"] += i in clustered
    return t


def problems(s, t):
    tot = sum(t.values(), Counter()); out = []
    for k, c in t.items():
        if c["split"] < c["items"]:
            out.append(f"{s}/{k}: split {c['split']}/{c['items']}")
        if c["stale"]:
            out.append(f"{s}/{k}: {c['stale']} stale splits")
        if c["clustered"] < c["split"]:
            out.append(f"{s}/{k}: clustered {c['clustered']}/{c['split']}")
    den = tot["items"] - tot["nocheck"]
    if den and tot["verified"] / den < VERIFIED_GOAL:
        out.append(f"{s}: verified {tot['verified'] / den:.1%} < {VERIFIED_GOAL:.0%} (of {den} checkable)")
    if tot["review_noreason"]:
        out.append(f"{s}: {tot['review_noreason']} needs_review without a reason")
    return out


def report(subjects, as_json=False):
    rows, bad, grand = [], [], Counter()
    for s in subjects:
        t = subject_table(s)
        for k in KINDS:
            if k in t:
                rows.append(dict(subject=s, kind=k, **{c: t[k][c] for c in COLS}))
        tot = sum(t.values(), Counter()); grand += tot
        rows.append(dict(subject=s, kind="all", **{c: tot[c] for c in COLS}))
        bad += problems(s, t)
    rows.append(dict(subject="ALL", kind="all", **{c: grand[c] for c in COLS}))
    if as_json:
        print(json.dumps({"rows": rows, "problems": bad}, ensure_ascii=False, indent=1))
    else:
        pct = lambda a, b: f"{a}/{b} ({a / b:.0%})" if b else "-"  # noqa: E731
        print("subject  kind        items  split              stale  clustered  verified           official  review(no reason)  nosol  nocheck")
        for r in rows:
            print(f"{r['subject']:8} {r['kind']:10} {r['items']:6}  {pct(r['split'], r['items']):18} {r['stale']:5}  "
                  f"{r['clustered']:9}  {pct(r['verified'], r['items'] - r['nocheck']):18} {r['official']:8}  "
                  f"{r['review']:6} ({r['review_noreason']:4})      {r['nosol']:4}  {r['nocheck']:7}")
        print(f"\n{len(bad)} cells below goal" + ("".join(f"\n  {p}" for p in bad[:40]) if bad else ""))
    return 1 if bad else 0


if __name__ == "__main__":
    a = sys.argv[1:]
    if not a or a[0] != "report":
        sys.exit(__doc__)
    subs = [x for x in a[1:] if not x.startswith("--")] or SUBJECTS
    sys.exit(report(subs, "--json" in a))

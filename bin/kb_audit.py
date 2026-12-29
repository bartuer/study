#!/usr/bin/env python3
"""Whole-bank audit (owner 12-06 05:27Z: check every item's number, source, answer and OCR before using them as seeds).

    python3 bin/kb_audit.py [subject ...] [--strict] [--list KEY]

Per subject prints: items, verify-status counts, needs_review, pdf items never blind-checked, open blind misses,
orphan items (source row missing), duplicate ids, knowledge refs not in knowledge.jsonl, items without answer,
mock id/source mismatches, and q-number gaps in mock sources (lizong (combined science) chemistry q6-12/25-28 and biology q1-5/29-31
gaps are expected and not counted).
--strict exits 1 unless: not-blinded 0, open blind misses 0 (fixed or tagged needs_review), orphans 0, dup ids 0,
bad knowledge refs 0, no-answer 0, verify none 0, and every disagree/unanswerable item is tagged needs_review.
--list KEY prints the ids behind one counter (e.g. --list not-blinded) for a worker to fan out on.
KB_DIR overrides the kb checkout (default <repo>/kb).
"""
import glob
import json
import os
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KB = Path(os.environ.get("KB_DIR") or ROOT / "kb")
SUBJECTS = ["chinese", "math", "english", "physics", "chemtry", "biology"]
# lizong (combined science) papers number chemistry q6-12 + q25-28 and biology q1-5 + q29-31: the other numbers belong to other subjects
LIZONG_OK = {"chemtry": set(range(13, 25)), "biology": set(range(6, 29))}


def jl(p):
    return [json.loads(l) for l in open(p) if l.strip()] if os.path.exists(p) else []


def audit(s):
    srcs = {r["id"]: r for r in jl(KB / s / "sources.jsonl")}
    K = {r["id"] for r in jl(KB / s / "knowledge.jsonl")}
    blind = {r["id"]: r for r in jl(KB / s / "blind.jsonl")}
    c, ids, L = Counter(), Counter(), {}

    def hit(k, i):
        c[k] += 1; L.setdefault(k, []).append(i)
    for f in sorted(glob.glob(str(KB / s / "items" / "*.jsonl"))):
        sid = Path(f).stem; sr = srcs.get(sid); qs = set()
        ispdf = bool(sr) and str(sr.get("path", "")).endswith(".pdf") and sr.get("kind") != "db"
        m = re.match(r"(hd|xc|cy|dc)-(qm|ym|em)-(\d{4})$", sid)
        for d in jl(f):
            i = d["id"]; c["items"] += 1; ids[i] += 1
            v = d.get("verify"); v = v.get("status") if isinstance(v, dict) else v
            c[f"verify:{v}"] += 1
            tags = d.get("tags") or []
            if "needs_review" in tags: c["needs_review"] += 1
            if sr is None: hit("orphan", i)
            if ispdf and i not in blind: hit("not-blinded", i)
            b = blind.get(i)
            if b and not b["exact"] and "needs_review" not in tags: hit("blind-open", i)
            if any(k not in K for k in d.get("knowledge") or []) and K: hit("bad-knowledge", i)
            if not d.get("knowledge"): hit("no-knowledge", i)
            if not str(d.get("answer") or "").strip(): hit("no-answer", i)
            if v is None: hit("verify-none", i)
            if v in ("disagree", "unanswerable") and "needs_review" not in tags: hit("disagree-untagged", i)
            if m:
                pre = f"{s}.{m[1]}-{m[2]}.{m[3]}."
                if not i.startswith(pre): hit("id-source-mismatch", i)
                q = re.match(r"q(\d+)", i[len(pre):]) if i.startswith(pre) else None
                if q: qs.add(int(q[1]))
        if m and qs:
            gap = [n for n in range(min(qs), max(qs) + 1) if n not in qs and n not in LIZONG_OK.get(s, set())]
            for n in gap: hit("q-gap", f"{sid}:q{n}")
    for i, n in ids.items():
        if n > 1: hit("dup-id", i)
    return c, L


STRICT = ["not-blinded", "blind-open", "orphan", "dup-id", "bad-knowledge", "no-answer", "verify-none", "disagree-untagged"]

if __name__ == "__main__":
    a = sys.argv[1:]; strict = "--strict" in a; lst = None
    if "--list" in a: lst = a[a.index("--list") + 1]; a.remove(lst)
    subs = [x for x in a if not x.startswith("--")] or SUBJECTS
    bad = 0
    for s in subs:
        c, L = audit(s)
        if lst:
            print("\n".join(L.get(lst, []))); continue
        keys = ["items", "verify:verified", "verify:official-only", "verify:disagree", "verify:unanswerable", "needs_review"] + STRICT + ["no-knowledge", "id-source-mismatch", "q-gap"]
        print(s, " ".join(f"{k}={c[k]}" for k in keys))
        bad += sum(c[k] for k in STRICT)
    if strict and bad:
        print(f"STRICT FAIL: {bad}"); sys.exit(1)

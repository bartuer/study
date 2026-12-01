#!/usr/bin/env python3
"""kb_weight -- G1 "exam weight (10-year Beijing frequency)" per knowledge point, after E.2 tagged the Beijing papers.

    python3 bin/kb_weight.py <subject> [--dry-run]

weight(point) = mean over the Beijing papers (sources bjgk-<year>, not -key) of the share of that paper's score that
tests the point: an item's score (or 1 when the paper prints no per-item score) is split evenly over its knowledge
ids, each paper is normalised to 1, then averaged over the papers -> sum over all points = 1.  A parent point gets the
sum of its children.  Also written: weight_n = the number of Beijing items tagged with the point, weight_src.
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "bin"))
import kb  # noqa: E402


def weights(subject):
    items = [it for it in kb.read_items(subject) if it.get("source", "").startswith("bjgk-")
             and not it["source"].endswith("-key") and not it.get("same_as")]
    papers = {}
    for it in items:
        papers.setdefault(it["source"], []).append(it)
    w, n = {}, {}
    for src, rows in papers.items():
        tot = sum((it.get("score") or 1) for it in rows)
        for it in rows:
            ks = it.get("knowledge") or []
            for k in ks:
                w[k] = w.get(k, 0) + (it.get("score") or 1) / tot / len(ks) / len(papers)
                n[k] = n.get(k, 0) + 1
    return w, n, sorted(papers)


def main(subject, dry=False):
    f = kb.KB / subject / "knowledge.jsonl"
    know = [json.loads(l) for l in f.read_text().splitlines() if l.strip()]
    w, n, papers = weights(subject)
    kids = {}
    for r in know:
        kids.setdefault(r.get("parent"), []).append(r["id"])

    def tot(i):
        return w.get(i, 0) + sum(tot(c) for c in kids.get(i, []))

    def cnt(i):
        return n.get(i, 0) + sum(cnt(c) for c in kids.get(i, []))
    src = f"10-year Beijing papers {papers[0][5:]}..{papers[-1][5:]} ({len(papers)} papers), E.2 tags, score share"
    for r in know:
        r["weight"] = round(tot(r["id"]), 5)
        r["weight_n"] = cnt(r["id"])
        r["weight_src"] = src
    leaves = [r for r in know if r["id"] not in kids]
    print(f"{subject}: {len(papers)} papers, {sum(n.values())} item-point tags; leaves {len(leaves)}, "
          f"{sum(1 for r in leaves if r['weight'] > 0)} with weight > 0, sum {sum(r['weight'] for r in leaves):.3f}")
    for r in sorted(leaves, key=lambda r: -r["weight"])[:8]:
        print(f"  {r['id']:22s} {r['weight']:.4f}  n {r['weight_n']:3d}  {r.get('name_en') or r['name']}")
    if not dry:
        f.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in know), encoding="utf-8")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("subject"); ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    main(a.subject, a.dry_run)

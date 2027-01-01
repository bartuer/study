#!/usr/bin/env python3
"""Plan 21 C.2 probe without a shared-reading bias: answers built FROM the official key with scoring points removed, so the
true score is known by construction (sum of the kept gold points).  Grade each under the gold and a generated rubric.

    python3 bin/rubricprobe.py --gen r6       # -> kb/chinese/rubrics/probe.<gen>.jsonl + agreement table

Variants per item: full key, drop the first point, keep only the first point, keep every other point.
"""
import argparse, json, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import poemgrade as P  # noqa: E402
import rubricgold as G  # noqa: E402


def variants(rb):
    pts = rb["points"]
    keep = {"full": list(range(len(pts))), "drop1": list(range(1, len(pts))), "only1": [0],
            "alt": list(range(0, len(pts), 2))}
    for name, idx in keep.items():
        if idx:
            yield name, "".join(pts[i]["text"].rstrip("。") + "。" for i in idx), sum(pts[i]["pts"] for i in idx)


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--gen", default="r6"); ap.add_argument("--profile", default="poetry")
    a = ap.parse_args()
    items = {r["id"]: r for r in G.items()}
    gold, gen = P.rubrics("gold"), P.rubrics(a.gen)
    jobs = [(k, v, ans, true) for k in sorted(gold) if k in gen and "error" not in gen[k] and not P.is_outline(items[k]["answer"]) and not P.no_key(items[k]["answer"])
            for v, ans, true in variants(gold[k])]

    def one(j):
        k, v, ans, true = j
        g = P.grade(items[k], gold[k], ans).get("score")
        n = P.grade(items[k], gen[k], ans).get("score")
        return {"item": k, "variant": v, "true": true, "gold": g, "gen": n, "total": gold[k]["total"]}
    with ThreadPoolExecutor(6) as ex:
        rows = [r for r in ex.map(one, jobs) if r["gold"] is not None and r["gen"] is not None]
    (P.R / f"probe.{a.gen}.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")

    def line(name, rs):
        n = len(rs)
        if n:
            w = lambda k: sum(abs(r[k] - r["true"]) <= 1 for r in rs) / n
            b = lambda k: sum(r[k] - r["true"] for r in rs) / n
            print(f"{name:7s} n={n:3d}  gold-rubric within1 {w('gold'):6.1%} bias {b('gold'):+.2f} | "
                  f"{a.gen} within1 {w('gen'):6.1%} bias {b('gen'):+.2f}")
    line("ALL", rows)
    for v in ("full", "drop1", "alt", "only1"):
        line(v, [r for r in rows if r["variant"] == v])


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Plan 23 S.1: official point-split statistics per profile and item total -> data/grader/splits.json.

    python3 bin/splitstats.py            # write data/grader/splits.json and print the table

Owner Feishu 2027-01-01T04:13:54Z (translated from Chinese): "count, across the real and mock papers' rubrics we hold, the
pattern of how the score is divided; that should be a main reference when we generate rubrics."  Source = the gold
rubrics (official answers) of every profile in data/grader/profiles.json; a split is the sorted point values, e.g. 2+2+2.
Printed splits (src gold-inline) are counted twice as heavily as derived ones, since the markers wrote them.
"""
import collections, json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROF = json.loads((ROOT / "data/grader/profiles.json").read_text(encoding="utf-8"))["profiles"]


def key(points):
    return "+".join(f"{p['pts']:g}" for p in sorted(points, key=lambda q: -q["pts"]))


def main():
    out = {}
    for name, p in PROF.items():
        f = ROOT / p["dir"] / p["gold"] if p.get("dir") else None
        if not f or not f.exists():
            continue
        by = collections.defaultdict(collections.Counter)
        for line in f.open(encoding="utf-8"):
            if not line.strip() or '"error"' in line:
                continue
            g = json.loads(line)
            if any(abs(p["pts"] * 2 - round(p["pts"] * 2)) > 1e-6 for p in g["points"]):
                continue   # derived splits like 1.33+1.33+1.33 are artifacts, not marking practice (half points kept)
            by[f"{g['total']:g}"][key(g["points"])] += 2 if g.get("src") == "gold-inline" else 1
        out[name] = {t: [[k, v] for k, v in c.most_common()] for t, c in sorted(by.items(), key=lambda kv: float(kv[0]))}
    (ROOT / "data/grader/splits.json").write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for name, ts in out.items():
        print(name, "  ".join(f"{t}: {', '.join(k for k, _ in v[:3])}" for t, v in ts.items() if sum(n for _, n in v) >= 3))


if __name__ == "__main__":
    main()

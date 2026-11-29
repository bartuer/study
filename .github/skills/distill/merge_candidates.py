#!/usr/bin/env python3
"""Merge N reach profiles into ONE candidate list.

THE INVARIANT (plan 257 G3 3.2): the output is a pure function of the SET
of input profiles -- not of their order, not of how many workers produced
them.  If two units surface the same pattern it becomes ONE candidate
carrying n_units=2, never two lines that a reader scans as independent
corroboration.  Double-counting is how a fan-out manufactures confidence
it has not earned.

Three mechanisms enforce that:
  * de-dupe by unit id, so handing in both `<dir>` and `<dir>/events.jsonl`
    yields one witness rather than two;
  * accumulate evidence into a dict keyed by unit, so a repeat overwrites
    instead of appending;
  * emit sorted by candidate KEY, never by arrival order.

Every candidate carries n_units -- the SAMPLE SIZE -- because 257 G3 makes
reporting it mandatory: with n=2, "the pattern is X" is unsupportable but
"2/2 units did X" is honest and lets the reader discount it.

usage: merge_candidates.py <profile.json>...
"""
import json
import sys
from collections import defaultdict


def main() -> int:
    profiles = []
    for path in sys.argv[1:]:
        try:
            with open(path) as fh:
                profiles.append(json.load(fh))
        except Exception as exc:  # a broken worker must be LOUD, not absent
            print(f"distill: skipping unreadable profile {path}: {exc}",
                  file=sys.stderr)

    by_unit = {}
    for prof in profiles:
        by_unit[prof.get("unit", "?")] = prof

    agg = defaultdict(lambda: {"total": 0, "evidence": {}})
    for unit, prof in by_unit.items():
        for kind in ("verbs", "tools"):
            for verb, n in (prof.get(kind) or {}).items():
                entry = agg[f"{kind[:-1]}:{verb}"]
                entry["total"] += n
                entry["evidence"][unit] = n

    candidates = []
    for key in sorted(agg):
        entry = agg[key]
        candidates.append({
            "candidate": key,
            "n_units": len(entry["evidence"]),
            "total": entry["total"],
            "evidence": dict(sorted(entry["evidence"].items())),
        })

    json.dump(
        {
            "n_units": len(by_unit),
            "units": sorted(by_unit),
            "candidates": candidates,
        },
        sys.stdout,
        indent=2,
        sort_keys=True,
    )
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

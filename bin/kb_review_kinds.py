#!/usr/bin/env python3
"""Plan 17 R.1: needs_review count by review_kind on a kb checkout (KB_DIR, default <repo>/kb), same item walk as
kb_complete.py.  Prints 'kind<TAB>n' rows and a TOTAL row; --json for one object."""
import glob, json, os, sys
from collections import Counter
from pathlib import Path
KB = Path(os.environ.get("KB_DIR") or Path(__file__).resolve().parent.parent / "kb")
c = Counter()
for f in glob.glob(str(KB / "*" / "items" / "*.jsonl")):
    for l in open(f, encoding="utf-8"):
        l = l.strip()
        if not l:
            continue
        d = json.loads(l)
        if "needs_review" in (d.get("tags") or []):
            c[d.get("review_kind") or "(none)"] += 1
if "--json" in sys.argv:
    print(json.dumps({**c, "TOTAL": sum(c.values())}))
else:
    for k, n in c.most_common():
        print(f"{k}\t{n}")
    print(f"TOTAL\t{sum(c.values())}")

# plan 23 S.5 arm: a panel of independently generated rubrics per item, scored by the max (or k-th highest) of the panel.
# Offline over existing probes with the same rows: python3 bin/s5panel.py literary l2 l5 l6 l7 l9
import sys, json, itertools, os, statistics as S
sys.path.insert(0, "bin")
prof, tags = sys.argv[1], sys.argv[2:]
d = json.load(open("data/grader/profiles.json"))["profiles"][prof]["dir"].replace("kb/", "kb/", 1) + "/"
try:
    sys.argv = [sys.argv[0], f"--profile={prof}"]
    import poemgrade as P, rubricgold as G
    items = {r["id"]: r for r in G.items()}
    nokey = lambda i: P.no_key(items.get(i, {}).get("answer", ""))
except Exception:
    nokey = lambda i: False
L = {t: {(r["item"], r["variant"]): r for r in map(json.loads, open(d + f"probe.{t}.jsonl")) if r.get("gen") is not None} for t in tags}
keys = sorted(k for k in set.intersection(*[set(v) for v in L.values()]) if not nokey(k[0]))
ref = L[tags[0]]


def rep(name, f):
    al = sum(abs(f(k) - ref[k]["true"]) <= 1 for k in keys) / len(keys)
    fl = [k for k in keys if k[1] == "full"]
    fa = sum(f(k) >= ref[k]["total"] - 1 for k in fl) / len(fl)
    per = []
    for v in ("full", "drop1", "alt", "only1"):
        ks = [k for k in keys if k[1] == v]
        per.append(f"{v} {100 * sum(abs(f(k) - ref[k]['true']) <= 1 for k in ks) / len(ks):.0f}% {sum(f(k) - ref[k]['true'] for k in ks) / len(ks):+.2f}")
    print(f"{name:20s} within1 {100 * al:5.1f}  full>=T-1 {100 * fa:5.1f}  " + "  ".join(per))


print(prof, "rows", len(keys), "rubrics", tags)
rep("marker (official)", lambda k: ref[k]["gold"])
for t in tags:
    rep(t, lambda k, t=t: L[t][k]["gen"])
for n in range(2, len(tags) + 1):
    v = [sum(abs(max(L[t][k]["gen"] for t in c) - ref[k]["true"]) <= 1 for k in keys) / len(keys) for c in itertools.combinations(tags, n)]
    print(f"max of {n}: mean {100 * S.mean(v):.1f} (min {100 * min(v):.1f}, max {100 * max(v):.1f}) over {len(v)} panels")
rep(f"max of {len(tags)}", lambda k: max(L[t][k]["gen"] for t in tags))
rep(f"median of {len(tags)}", lambda k: S.median(L[t][k]["gen"] for t in tags))

#!/usr/bin/env python3
"""askbench Phase A.2 -- fixed-seed stratified sample.

Stratify over form x action (largest-remainder allocation of N, >=1 per
non-empty cell while N allows), spread across SOC major groups inside each
cell (round-robin over seeded-shuffled soc majors), PLUS every "traps
captured" case (union; --no-traps to drop).  Writes out/sample.tsv and
prints the coverage table (sample vs corpus) to stdout.
"""
import argparse, os, random, sys
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))


def load(out):
    with open(os.path.join(out, "cases.tsv")) as f:
        hdr = f.readline().rstrip("\n").split("\t")
        rows = [dict(zip(hdr, l.rstrip("\n").split("\t"))) for l in f]
    tp = os.path.join(out, "traps.txt")
    traps = set(open(tp).read().split()) if os.path.isfile(tp) else set()
    return rows, traps


def allocate(sizes, n):
    keys = sorted(sizes)
    tot = sum(sizes.values())
    n = min(n, tot)
    alloc = {k: 0 for k in keys}
    if n >= len(keys):                      # floor of 1 per stratum
        for k in keys:
            alloc[k] = 1
    rest = n - sum(alloc.values())
    cap = {k: sizes[k] - alloc[k] for k in keys}
    capt = sum(cap.values())
    if rest > 0 and capt:
        q = {k: rest * cap[k] / capt for k in keys}
        for k in keys:
            alloc[k] += min(cap[k], int(q[k]))
        left = n - sum(alloc.values())
        for k in sorted(keys, key=lambda k: (-(q[k] - int(q[k])), k)):
            if left <= 0:
                break
            if alloc[k] < sizes[k]:
                alloc[k] += 1
                left -= 1
    elif rest < 0:                           # fewer than strata: biggest first
        alloc = {k: 0 for k in keys}
        for k in sorted(keys, key=lambda k: (-sizes[k], k))[:n]:
            alloc[k] = 1
    return alloc


def spread(rows, k, rng):
    by = defaultdict(list)
    for r in rows:
        by[r["soc"].split("-")[0]].append(r)
    socs = sorted(by)
    rng.shuffle(socs)
    for s in socs:
        rng.shuffle(by[s])
    out = []
    while len(out) < k:
        for s in socs:
            if by[s] and len(out) < k:
                out.append(by[s].pop())
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=200)
    ap.add_argument("--seed", type=int, default=73)
    ap.add_argument("--no-traps", action="store_true")
    ap.add_argument("--out", default=os.path.join(HERE, "out"))
    a = ap.parse_args()
    rows, traps = load(a.out)
    rng = random.Random(a.seed)
    strata = defaultdict(list)
    for r in rows:
        strata[(r["form"], r["action"])].append(r)
    alloc = allocate({k: len(v) for k, v in strata.items()}, a.n)
    pick = {}
    for k in sorted(strata):
        for r in spread(sorted(strata[k], key=lambda r: r["id"]), alloc[k], rng):
            pick[r["id"]] = (r, "strat")
    nstrat = len(pick)
    if not a.no_traps:
        for r in rows:
            if r["id"] in traps:
                pick[r["id"]] = (r, "strat+traps" if r["id"] in pick else "traps")
    with open(os.path.join(a.out, "sample.tsv"), "w") as f:
        f.write("id\tcase\tform\taction\tsoc\twhy\n")
        for i in sorted(pick):
            r, why = pick[i]
            f.write(f"{i}\t{r['case']}\t{r['form']}\t{r['action']}\t{r['soc']}\t{why}\n")
    # coverage table: form x action, sample/corpus
    forms = sorted({r["form"] for r in rows})
    acts = sorted({r["action"] for r in rows})
    cor = defaultdict(int); smp = defaultdict(int)
    for r in rows:
        cor[(r["form"], r["action"])] += 1
    cells = list(cor)
    for r, _ in pick.values():
        smp[(r["form"], r["action"])] += 1
    w = 12
    print(f"coverage form x action  (sample/corpus)  n={a.n} seed={a.seed}")
    print("form".ljust(16) + "".join(x.rjust(w) for x in acts) + "total".rjust(w))
    for fm in forms:
        line = fm.ljust(16)
        for ac in acts:
            line += (f"{smp[(fm, ac)]}/{cor[(fm, ac)]}" if cor[(fm, ac)] else "-").rjust(w)
        line += f"{sum(smp[(fm, x)] for x in acts)}/{sum(cor[(fm, x)] for x in acts)}".rjust(w)
        print(line)
    line = "total".ljust(16)
    for ac in acts:
        line += f"{sum(smp[(x, ac)] for x in forms)}/{sum(cor[(x, ac)] for x in forms)}".rjust(w)
    print(line + f"{len(pick)}/{len(rows)}".rjust(w))
    socs_c = {r["soc"].split("-")[0] for r in rows}
    socs_s = {r["soc"].split("-")[0] for r, _ in pick.values()}
    ntr = sum(1 for _, w_ in pick.values() if "traps" in w_)
    print(f"strata covered {sum(1 for k in cells if smp[k])}/{len(cells)}; "
          f"soc majors {len(socs_s)}/{len(socs_c)}")
    print(f"sample {len(pick)} = stratified {nstrat} + traps-only "
          f"{len(pick) - nstrat}; traps {ntr}/{len(traps)} in sample "
          f"-> {a.out}/sample.tsv")


if __name__ == "__main__":
    main()

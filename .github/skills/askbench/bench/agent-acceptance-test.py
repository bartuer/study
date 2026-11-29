#!/usr/bin/env python3
"""agent-acceptance-test.py -- plan 76 Z1: paired agent vs L-server parity gate.

usage: agent-acceptance-test.py BASELINE_ITER CANDIDATE_ITER
       agent-acceptance-test.py --self-test
  ITER = dir with ledger.jsonl or shard.*/ledger.jsonl + meta.json (bare name -> $ASKBENCH_EVAL/<name>).
  BASELINE must be arm=lserver, CANDIDATE arm=agent (override: ACCEPT_ARMS="base,cand").

Rejects (exit 1), each printed as `REJECT <reason>`:
  - meta absent / source questions file unreadable or content hash differs (question+gold set)
  - grade_sha differs (grade semantics changed between arms)
  - the matched set != every (case,qid) of the frozen source: a missing, extra or duplicate
    row is rejected, never dropped from the denominator; ERROR/CANCELLED rows stay in it
    with recall 0 and no PASS
  - candidate strict PASS < baseline, or candidate macro recall < baseline (no net loss)
Exit 0 = parity; 2 = usage.  Model-free; reads ledgers only, regrades nothing.
Prints paired discordances (b=base PASS/cand not, c=cand PASS/base not) + exact McNemar p.
"""
import glob, hashlib, json, math, os, sys, tempfile

EV = os.environ.get("ASKBENCH_EVAL", "/workspace/askbench-eval")


def load(it):
    d = it if os.path.isdir(it) else os.path.join(EV, it)
    m = os.path.join(d, "meta.json")
    meta = json.load(open(m)) if os.path.isfile(m) else None
    files = [os.path.join(d, "ledger.jsonl")]
    if not os.path.isfile(files[0]):
        files = sorted(glob.glob(os.path.join(d, "shard.*", "ledger.jsonl")))
    rows = [json.loads(l) for f in files if os.path.isfile(f) for l in open(f) if l.strip()]
    return d, meta, rows


def src_keys(path):
    raw = open(path, "rb").read()
    ks = [(q.get("case") or q["id"], q["qid"]) for q in map(json.loads, raw.decode().splitlines()) if q]
    return hashlib.sha256(raw).hexdigest(), ks


def score(rows, keys):
    by = {}
    for r in rows:
        by.setdefault((r.get("case"), r.get("q")), []).append(r)
    rej = []
    for k, v in by.items():
        if len(v) > 1:
            rej.append(f"duplicate row {k[0]}/{k[1]} x{len(v)}")
    miss = [k for k in keys if k not in by]
    extra = [k for k in by if k not in set(keys)]
    if miss:
        rej.append(f"missing {len(miss)} rows e.g. {miss[0][0]}/{miss[0][1]}")
    if extra:
        rej.append(f"extra {len(extra)} rows not in source e.g. {extra[0][0]}/{extra[0][1]}")
    pas = {k: bool(by.get(k)) and by[k][0].get("verdict") == "PASS" for k in keys}
    rec = {k: (float(by[k][0].get("recall") or 0) if by.get(k) and by[k][0].get("verdict") in ("PASS", "FAIL") else 0.0) for k in keys}
    return rej, pas, rec


def mcnemar(b, c):
    n = b + c
    if n == 0:
        return 1.0
    t = sum(math.comb(n, i) for i in range(0, min(b, c) + 1)) / 2 ** n
    return min(1.0, 2 * t)


def accept(base_it, cand_it, out=sys.stdout):
    rej = []
    arms = os.environ.get("ACCEPT_ARMS", "lserver,agent").split(",")
    bd, bm, brows = load(base_it)
    cd, cm, crows = load(cand_it)
    if bm is None or cm is None:
        print(f"REJECT meta.json absent ({bd if bm is None else cd})", file=out)
        return 1
    for lab, m, want in (("baseline", bm, arms[0]), ("candidate", cm, arms[1])):
        if m.get("arm") != want:
            rej.append(f"{lab} arm={m.get('arm')} want {want}")
    if bm.get("grade_sha") != cm.get("grade_sha"):
        rej.append(f"grade_sha differs {bm.get('grade_sha')} vs {cm.get('grade_sha')}")
    try:
        bh, keys = src_keys(bm["source"])
        ch, _ = src_keys(cm["source"])
    except Exception as e:  # noqa: BLE001
        print(f"REJECT source unreadable: {e}", file=out)
        return 1
    if bh != ch:
        rej.append(f"source content differs {bh[:12]} vs {ch[:12]} (questions/gold not frozen)")
    if len(set(keys)) != len(keys):
        rej.append("source has duplicate (case,qid) keys")
    br, bp, brc = score(brows, keys)
    cr, cp, crc = score(crows, keys)
    rej += [f"baseline {x}" for x in br] + [f"candidate {x}" for x in cr]
    n = len(keys)
    bP, cP = sum(bp.values()), sum(cp.values())
    bR, cR = (sum(brc.values()) / n if n else 0), (sum(crc.values()) / n if n else 0)
    b = sum(1 for k in keys if bp[k] and not cp[k])
    c = sum(1 for k in keys if cp[k] and not bp[k])
    print(f"qs={n} source={bh[:12]} grade_sha={bm.get('grade_sha')}", file=out)
    print(f"baseline  {bm.get('arm')}/{bm.get('model')} prg={bm.get('prg_sha')} pass={bP} macro_recall={bR:.4f}", file=out)
    print(f"candidate {cm.get('arm')}/{cm.get('model')} prg={cm.get('prg_sha')} pass={cP} macro_recall={cR:.4f}", file=out)
    print(f"discordant base_only={b} cand_only={c} mcnemar_p={mcnemar(b, c):.4f}", file=out)
    if n == 0:
        rej.append("empty matched set")
    if cP < bP:
        rej.append(f"below parity: strict PASS {cP} < {bP}")
    if cR + 1e-9 < bR:
        rej.append(f"below parity: macro recall {cR:.4f} < {bR:.4f}")
    for x in rej:
        print(f"REJECT {x}", file=out)
    print("ACCEPT parity" if not rej else f"FAIL {len(rej)} reject(s)", file=out)
    return 1 if rej else 0


def self_test():
    import io
    t = tempfile.mkdtemp(prefix="accept-st.")
    qs = [{"id": f"t{i}", "case": f"t{i}", "qid": "c1", "query": "q", "join": {"jgold": [i]}} for i in range(4)]
    src = os.path.join(t, "q.jsonl")
    open(src, "w").write("".join(json.dumps(q) + "\n" for q in qs))
    src2 = os.path.join(t, "q2.jsonl")  # same keys, changed gold
    open(src2, "w").write("".join(json.dumps(dict(q, join={"jgold": [9]})) + "\n" for q in qs))

    def mk(name, arm, verdicts, recalls, grade="g1", source=src, drop=()):
        d = os.path.join(t, name, "shard.1")
        os.makedirs(d)
        json.dump({"schema": 1, "iter": name, "arm": arm, "model": "m", "prg_sha": "p", "grade_sha": grade, "source": source},
                  open(os.path.join(t, name, "meta.json"), "w"))
        with open(os.path.join(d, "ledger.jsonl"), "w") as f:
            for i, (v, r) in enumerate(zip(verdicts, recalls)):
                if i not in drop:
                    f.write(json.dumps({"case": f"t{i}", "q": "c1", "verdict": v, "recall": r}) + "\n")
        return os.path.join(t, name)

    base = mk("base", "lserver", ["PASS", "PASS", "FAIL", "FAIL"], [1, 1, .5, .2])
    cases = [  # name, candidate dir, base dir, want exit
        ("parity", mk("eq", "agent", ["PASS", "PASS", "FAIL", "FAIL"], [1, 1, .5, .2]), base, 0),
        ("better", mk("up", "agent", ["PASS", "PASS", "PASS", "FAIL"], [1, 1, 1, .2]), base, 0),
        ("below-parity control (1 PASS > 0, < 2)", mk("lo", "agent", ["PASS", "FAIL", "FAIL", "FAIL"], [1, .9, .9, .9]), base, 1),
        ("recall loss at equal PASS", mk("rl", "agent", ["PASS", "PASS", "FAIL", "FAIL"], [1, 1, .1, .1]), base, 1),
        ("missing row", mk("mi", "agent", ["PASS", "PASS", "FAIL", "FAIL"], [1, 1, .5, .2], drop=(3,)), base, 1),
        ("cancelled row hidden by denominator", mk("ca", "agent", ["PASS", "PASS", "FAIL", "CANCELLED"], [1, 1, .5, .9], drop=()), base, 1),
        ("changed grade semantics", mk("gs", "agent", ["PASS", "PASS", "FAIL", "FAIL"], [1, 1, .5, .2], grade="g2"), base, 1),
        ("changed gold", mk("gd", "agent", ["PASS", "PASS", "FAIL", "FAIL"], [1, 1, .5, .2], source=src2), base, 1),
        ("wrong arm", mk("wa", "keyword", ["PASS", "PASS", "FAIL", "FAIL"], [1, 1, .5, .2]), base, 1),
    ]
    bad = 0
    for name, cand, b, want in cases:
        buf = io.StringIO()
        got = accept(b, cand, buf)
        ok = got == want
        bad += not ok
        last = [l for l in buf.getvalue().splitlines() if l.startswith(("REJECT", "ACCEPT"))][:1]
        print(f"{'PASS' if ok else 'FAIL'} self-test {name}: exit={got} want={want} {last[0] if last else ''}")
    print(f"== agent-acceptance self-test: {len(cases) - bad} pass, {bad} fail")
    return 1 if bad else 0


if __name__ == "__main__":
    a = sys.argv[1:]
    if a == ["--self-test"]:
        sys.exit(self_test())
    if len(a) != 2:
        print(__doc__, file=sys.stderr)
        sys.exit(2)
    sys.exit(accept(a[0], a[1]))

#!/usr/bin/env bash
# mini-set.sh -- plan 75 W3: the anti-regression mini full iter (~500 q, all tax2 buckets).
# usage: mini-set.sh [N=500] [SEED=75] [PREV=iter2] [BASE=iter3]
#   1) strata = qclass x (PREV,BASE) verdict pattern (PP/FF/PF/FP) -> hc-set.sh mini<N> (proportional)
#   2) top-up: every (class,rule,gap) bucket of BASE and the latest sets/iter*.tax2.jsonl gets >=3 rows
#   -> <eval>/sets/mini<N>.jsonl ; prints size, per-iter pass% and the scaled paired deltas
#   (validation: the subset must predict the full iter3->iter4 sign; see fix.archive/75.iter4-regression-rootcause.md).
# Model-free, deterministic.
set -uo pipefail
EV="${ASKBENCH_EVAL:-/workspace/askbench-eval}"; HERE="$(cd "$(dirname "$0")" && pwd)"
N=${1:-500} SEED=${2:-75} PREV=${3:-iter2} BASE=${4:-iter3}
T=$(mktemp); trap 'rm -f "$T"' EXIT
python3 - "$EV" "$PREV" "$BASE" > "$T" <<'PY'
import json, sys
ev, a, b = sys.argv[1:4]
L = lambda p: {(r['case'], r['q']): r for r in map(json.loads, open(f'{ev}/{p}/ledger.jsonl'))}
A, B = L(a), L(b)
for k, r in B.items():
    pat = ('P' if A.get(k, {}).get('verdict') == 'PASS' else 'F') + ('P' if r['verdict'] == 'PASS' else 'F')
    print(json.dumps({'case': k[0], 'q': k[1], 'class': r['class'] + '|' + pat}))
PY
HC_LEDGER="$T" "$HERE/hc-set.sh" "mini$N" true "$N" "$SEED" >/dev/null || exit 2
python3 - "$EV" "mini$N" "$SEED" <<'PY'
import json, sys, glob, hashlib, collections as C
ev, name, seed = sys.argv[1:4]; S = f'{ev}/sets/{name}.jsonl'
ks = {(d['case'], d['qid']) for d in map(json.loads, open(S))}
Q = {}
for f in sorted(glob.glob(f'{ev}/e1224/shard.*/questions.jsonl')):
    for l in open(f):
        d = json.loads(l); Q.setdefault((d['case'], d['qid']), d)
h = lambda k: hashlib.sha1(f'{seed}:{k}'.encode()).hexdigest()
for tf in sorted(glob.glob(f'{ev}/sets/iter*.tax2.jsonl')):
    if '.w' in tf: continue
    by = C.defaultdict(list)
    for r in map(json.loads, open(tf)):
        by[(r.get('class'), r.get('rule'), r.get('gap'))].append((r['case'], r.get('q', r.get('qid'))))
    for v in by.values():
        have = sum(k in ks for k in v)
        for k in sorted(v, key=h):
            if have >= 3: break
            if k not in ks and k in Q: ks.add(k); have += 1
ks = sorted(ks)
open(S, 'w').write(''.join(json.dumps(Q[k]) + '\n' for k in ks))
its = sorted(p.split('/')[-2] for p in glob.glob(f'{ev}/iter[0-9]*/ledger.jsonl'))
V = {i: {(r['case'], r['q']): r['verdict'] == 'PASS' for r in map(json.loads, open(f'{ev}/{i}/ledger.jsonl'))} for i in its}
pct = {i: round(100 * sum(V[i].get(k, 0) for k in ks) / len(ks), 1) for i in its}
d = {f'{x}->{y}': round(len(V[y]) / len(ks) * sum(V[y].get(k, 0) - V[x].get(k, 0) for k in ks)) for x, y in zip(its, its[1:])}
print(f'set={name} qs={len(ks)} cases={len({k[0] for k in ks})} pass%={pct} scaled_delta={d} out={S}')
PY

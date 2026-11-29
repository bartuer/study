#!/usr/bin/env bash
# gold-set.sh -- plan 75 Phase G3: the smallest question set that reproduces full-set paired verdict
# deltas, chosen model-free against the regrade matrix (frozen agent plans x prg code/knob columns).
# usage: gold-set.sh [--eval MATRIX] [--build] [--sizes "25 50 75 100 150 200 300 500"] [--cut 18bfcc5]
#                    [--seed sets/mini500.jsonl] [--tol 30] [--write] [--md]
#   MATRIX  <eval>/replay/matrix.tsv: case q col verdict (PASS|FAIL|ERROR; NOPLAN/? = undefined row).
#           --build (or a missing MATRIX) rewrites it from <eval>/replay/<ITER>.<TAG>/shard.*.tsv (col
#           <ITER>.<TAG>) + the model ledgers <eval>/iter*/ledger.jsonl (col model.<iter>).
#   columns train = replay col whose TAG resolves to a prg sha that is an ancestor of --cut (iNcode =
#           prg_sha of iterN's ledger; else origin/<TAG> or <TAG> in this cluster checkout), no knob
#           suffix (<ITER>.<TAG>.<knob> = test).  test = later commits, knobs, every model.* column.
#   target  every column pair (a,b): D_ab = sum(b-a) over rows where both are defined; a set S
#           estimates it as sum over S (b-a) * |rows_ab| / |S n rows_ab|.
#   search  from the seed (coverage set): greedy backward elimination to each size (largest first,
#           nested), then forward fill = best pool add + best drop swaps while the train max error
#           falls; coverage: every qclass >= 2 rows, every tax2 (class,rule,gap) bucket of
#           sets/iter*.tax2.jsonl >= 1 row (a removal that breaks it is not taken).
#   error   max_ab |est - D_ab| (rows), sign% = pairs with |D_ab| >= tol whose est has D's sign.
#   errors  in full-set rows: D and est are rates on the pair's defined rows x |pool| (3101); pairs with
#           < --min-rows (100) shared rows are dropped (model.iter0).
#   knee    smallest n with REPLAY test max err <= tol, replay sign 100%, 0 coverage misses (else least
#           err).  Model-ledger pairs are reported, not gated (--knee-model gates them too): replan noise
#           (29% discordance iter3->4) gives sd ~130 rows at n=165, unresolvable below ~3000 (fix.archive 4b).
#   --write writes <eval>/sets/gold<n>.jsonl (question lines from e1224, sorted case,qid) for the knee.
# Prints the table n | train err | test err (replay/model) | sign% | coverage misses, then
#   chosen n=<n> test_err=<e> sign=<s>% ...  as the last line.  Model-free, deterministic.
set -uo pipefail
EV="${ASKBENCH_EVAL:-/workspace/askbench-eval}"; CL="$(cd "$(dirname "$0")/../../.." && pwd)"
M="$EV/replay/matrix.tsv"; BUILD=0; SIZES="25 50 75 100 150 200 300 500"; CUT=18bfcc5
SEED="$EV/sets/mini500.jsonl"; TOL=30; WRITE=0; MD=0; MINR=100; KM=0
while [ $# -gt 0 ]; do case "$1" in
  --eval) M=$2; shift 2;; --build) BUILD=1; shift;; --sizes) SIZES=$2; shift 2;; --cut) CUT=$2; shift 2;;
  --seed) SEED=$2; shift 2;; --tol) TOL=$2; shift 2;; --write) WRITE=1; shift;; --md) MD=1; shift;;
  --min-rows) MINR=$2; shift 2;; --knee-model) KM=1; shift;;
  *) sed -n '2,24p' "$0" >&2; exit 2;; esac; done
git -C "$CL" fetch -q origin 2>/dev/null
exec python3 - "$EV" "$CL" "$M" "$BUILD" "$SIZES" "$CUT" "$SEED" "$TOL" "$WRITE" "$MD" "$MINR" "$KM" <<'PY'
import json, sys, glob, os, hashlib, subprocess, collections as C
ev, cl, M, build, sizes, cut, seedf, tol, write, md, minr, km = sys.argv[1:]
minr, km = int(minr), km == '1'
build, tol, write, md = build == '1', int(tol), write == '1', md == '1'
sizes = sorted({int(x) for x in sizes.split()}, reverse=True)

# ---- pool + coverage labels
Q = {}
for f in sorted(glob.glob(f'{ev}/e1224/shard.*/questions.jsonl')):
    for l in open(f):
        d = json.loads(l); Q.setdefault((d['case'], d['qid']), d)
pool = sorted(Q)
H = lambda k: hashlib.sha1(f'75G:{k[0]}/{k[1]}'.encode()).hexdigest()
qcls = {k: Q[k].get('qclass', '?') for k in pool}
buck = C.defaultdict(set)                      # row -> tax2 buckets it covers
for tf in sorted(glob.glob(f'{ev}/sets/iter*.tax2.jsonl')):
    if '.w' in os.path.basename(tf): continue
    for r in map(json.loads, open(tf)):
        k = (r['case'], r.get('q') or r.get('qid'))
        if k in Q: buck[k].add((r.get('class'), r.get('rule'), r.get('gap')))
allb = set().union(*buck.values()) if buck else set()

# ---- matrix
def ledgers():
    for lf in sorted(glob.glob(f'{ev}/iter*/ledger.jsonl')):
        it = lf.split('/')[-2]
        for r in map(json.loads, open(lf)):
            yield r['case'], r['q'], f'model.{it}', r['verdict']
if build or not os.path.exists(M):
    rows = []
    for tf in sorted(glob.glob(f'{ev}/replay/*/shard.*.tsv')):
        col = tf.split('/')[-2]
        for l in open(tf):
            p = l.rstrip('\n').split('\t')
            if len(p) >= 4: rows.append((p[0], p[1], col, p[3]))
    rows += list(ledgers())
    os.makedirs(os.path.dirname(M), exist_ok=True)
    with open(M, 'w') as o:
        for r in sorted(set(rows)): o.write('\t'.join(r) + '\n')
V = C.defaultdict(dict)                        # col -> row -> 0/1
for l in open(M):
    p = l.rstrip('\n').split('\t')
    if len(p) < 4 or (p[0], p[1]) not in Q or p[3] not in ('PASS', 'FAIL', 'ERROR'): continue
    V[p[2]][(p[0], p[1])] = int(p[3] == 'PASS')
if not any(c.startswith('model.') for c in V):
    for c, q, col, v in ledgers():
        if (c, q) in Q and v in ('PASS', 'FAIL', 'ERROR'): V[col][(c, q)] = int(v == 'PASS')
V = {c: v for c, v in V.items() if v}
cols = sorted(V)

# ---- train / test columns
def git(*a):
    r = subprocess.run(['git', '-C', cl, *a], capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else None
isha = {}
for lf in glob.glob(f'{ev}/iter*/ledger.jsonl'):
    it = lf.split('/')[-2]
    with open(lf) as f: isha[it] = json.loads(f.readline()).get('prg_sha')
cutsha = git('rev-parse', '--verify', '-q', f'{cut}^{{commit}}')
def train(col):
    if col.startswith('model.'): return False
    p = col.split('.')
    if len(p) != 2: return False               # <ITER>.<TAG>.<knob> -> test
    tag = p[1]
    s = isha.get('iter' + tag[1:-4]) if tag.startswith('i') and tag.endswith('code') else None
    s = s or git('rev-parse', '--verify', '-q', f'origin/{tag}^{{commit}}') or git('rev-parse', '--verify', '-q', f'{tag}^{{commit}}')
    return bool(s and cutsha and subprocess.run(['git', '-C', cl, 'merge-base', '--is-ancestor', s, cutsha]).returncode == 0)
TR = {c: train(c) for c in cols}
pairs = [(a, b) for i, a in enumerate(cols) for b in cols[i + 1:]]
X = {}                                          # pair -> {row: b-a} on rows both define
for a, b in pairs:
    va, vb = V[a], V[b]
    x = {k: vb[k] - va[k] for k in va.keys() & vb.keys()}
    if len(x) >= minr: X[(a, b)] = x
pairs = sorted(X)
FULL = len(pool)                                # errors in full-set rows: D and est scaled to |pool|
Dn = {p: (sum(X[p].values()) * FULL / len(X[p]), FULL) for p in pairs}
trp = [p for p in pairs if TR[p[0]] and TR[p[1]]]
tep = [p for p in pairs if p not in set(trp)]
if not trp: print('gold-set: no train pair (need >= 2 replay cols at or before --cut)', file=sys.stderr); sys.exit(3)

# ---- incremental estimator over train pairs
class St:
    def __init__(s, S, P):
        s.P = P; s.s = [0] * len(P); s.c = [0] * len(P); s.S = set()
        for k in S: s.add(k)
    def _d(s, k):
        return [(i, X[p][k]) for i, p in enumerate(s.P) if k in X[p]]
    def add(s, k):
        s.S.add(k)
        for i, x in s._d(k): s.s[i] += x; s.c[i] += 1
    def rm(s, k):
        s.S.discard(k)
        for i, x in s._d(k): s.s[i] -= x; s.c[i] -= 1
    def err(s, k=None, sign=-1):                # max |est-D| with k removed (sign -1) / added (+1)
        ds = dict(s._d(k)) if k is not None else {}
        m = 0.0
        for i, p in enumerate(s.P):
            D, N = Dn[p]; x = ds.get(i)
            sm, cn = (s.s[i] + sign * x, s.c[i] + sign) if x is not None else (s.s[i], s.c[i])
            e = abs((sm * N / cn if cn else 0) - D)
            if e > m: m = e
        return m
def score(S, P):
    e, ok, n = 0.0, 0, 0
    for p in P:
        D, N = Dn[p]; xs = [X[p][k] for k in S if k in X[p]]
        est = sum(xs) * N / len(xs) if xs else 0
        e = max(e, abs(est - D))
        if abs(D) >= tol: n += 1; ok += (est > 0) == (D > 0) and est != 0
    return e, (100.0 * ok / n if n else 100.0), n
def cov(S):
    qc = C.Counter(qcls[k] for k in S); bc = C.Counter(b for k in S for b in buck.get(k, ()))
    return qc, bc
def miss(S):
    qc, bc = cov(S)
    return sum(1 for c in set(qcls.values()) if qc[c] < 2) + sum(1 for b in allb if bc[b] < 1)
def removable(k, qc, bc):
    return qc[qcls[k]] > 2 and all(bc[b] > 1 for b in buck.get(k, ()))

seed = []
if os.path.exists(seedf):
    for l in open(seedf):
        d = json.loads(l); k = (d['case'], d['qid'])
        if k in Q: seed.append(k)
seed = sorted(set(seed), key=H) or sorted(pool, key=H)[:max(sizes)]
st = St(seed, trp); out = {}
for n in sizes:
    n = min(n, len(pool))
    while len(st.S) > n:                        # backward elimination (coverage-preserving)
        qc, bc = cov(st.S)
        cand = sorted((k for k in st.S if removable(k, qc, bc)), key=H) or sorted(st.S, key=H)
        k = min(cand, key=lambda k: (st.err(k, -1), H(k))); st.rm(k)
    while len(st.S) < n:                        # forward fill (seed smaller than n)
        cand = sorted((k for k in pool if k not in st.S), key=H)
        k = min(cand, key=lambda k: (st.err(k, +1), H(k))); st.add(k)
    for _ in range(max(5, n // 10)):            # swap: best pool add + best coverage-safe drop
        e0 = st.err()
        a = min((k for k in pool if k not in st.S), key=lambda k: (st.err(k, +1), H(k))); st.add(a)
        qc, bc = cov(st.S)
        d = min((k for k in st.S if removable(k, qc, bc)), key=lambda k: (st.err(k, -1), H(k)), default=a)
        st.rm(d)
        if st.err() >= e0 - 1e-9:
            if d != a: st.add(d); st.rm(a)
            break
    S = sorted(st.S)
    tre, trs, _ = score(S, trp); tee, tes, ten = score(S, tep)
    rep = [p for p in tep if not (p[0].startswith('model.') or p[1].startswith('model.'))]
    mod = [p for p in tep if p not in set(rep)]
    rp = score(S, rep) if rep else (0, 100.0, 0); mp = score(S, mod) if mod else (0, 100.0, 0)
    ke, ks, kn = (tee, tes, ten) if km else rp
    out[n] = dict(S=S, tre=tre, trs=trs, tee=tee, tes=tes, ten=ten, rpe=rp[0], rps=rp[1], mde=mp[0], mds=mp[1],
                  ke=ke, ks=ks, kn=kn, miss=miss(S))
ok = [n for n in sorted(out) if out[n]['ke'] <= tol and out[n]['ks'] >= 100.0 and out[n]['miss'] == 0]
knee = ok[0] if ok else min(out, key=lambda n: (out[n]['ke'], n))
print(f'gold-set: matrix={M} cols={len(cols)} train={sum(TR.values())} rows={len(pool)} '
      f'pairs train={len(trp)} test={len(tep)} (|D|>={tol}: {out[knee]["ten"]}) knee_on={"replay+model" if km else "replay"} min_rows={minr} seed={len(seed)} cut={cut}')
print(f'train cols: {" ".join(c for c in cols if TR[c])}')
print(f'| n | train err | test err replay | sign% replay | test err model | sign% model | coverage misses |')
print('|---|---|---|---|---|---|---|')
for n in sorted(out):
    o = out[n]
    print(f'| {n}{" *" if n == knee else ""} | {o["tre"]:.0f} | {o["rpe"]:.0f} | {o["rps"]:.0f} | {o["mde"]:.0f} | {o["mds"]:.0f} | {o["miss"]} |')
if write:
    f = f'{ev}/sets/gold{knee}.jsonl'
    open(f, 'w').write(''.join(json.dumps(Q[k]) + '\n' for k in out[knee]['S']))
    print(f'wrote {f}')
o = out[knee]
print(f'chosen n={knee} test_err={o["ke"]:.0f} sign={o["ks"]:.0f}% (pairs abs D>={tol}: {o["kn"]}) model_err={o["mde"]:.0f} train_err={o["tre"]:.0f} '
      f'coverage_misses={o["miss"]} {"PASS" if knee in ok else f"NO-KNEE(test err > {tol} or sign < 100%)"}')
PY

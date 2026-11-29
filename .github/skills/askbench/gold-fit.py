#!/usr/bin/env python3
# gold-fit.py -- plan 75 G3 (ledger fit, 0 model calls): N-question gold set fitted on the OLD model ledgers
# (iter1, iter1g) and validated on HELD-OUT ledgers (iter2..4): level PASS% and paired deltas vs full 3101.
# usage: gold-fit.py [N=250] [--write]   (deterministic: strat seed 0, swap seed 1, 20000 swaps)
#   A = qclass-proportional random N;  B = A + same-qclass swaps from the pool while max|PASS% - full| on
#   train falls.  --write -> <eval>/sets/gold<N>.jsonl (e1224 question lines, sorted case,qid) of B.
# Prints a markdown table: col | role | full | A | dA | B | dB | sd of 20 random N; + paired-delta rows.
import re,json,glob,random,collections,sys,os
E=os.environ.get('ASKBENCH_EVAL','/workspace/askbench-eval')
pool={}
for f in sorted(glob.glob(E+'/e1224/shard.*/questions.jsonl')):
    for l in open(f):
        q=json.loads(l); pool[(q['case'],q['qid'])]=q.get('qclass','?')
# 75 Z0a: --exclude-cases F.. drops every case named in those set files (held-out twin, e.g. hold250); --out NAME
_av=sys.argv[1:]; EXC=set(); OUT=None
for i,a in enumerate(_av):
    if a=='--out': OUT=_av[i+1]
    if a=='--exclude-cases':
        for f in _av[i+1:]:
            if f.startswith('--'): break
            EXC|={json.loads(l)['case'] for l in open(f)}
ALL=sorted(pool); ALLS=set(ALL)   # targets = full 3101 rates even when the pick pool is reduced
# 75 K6: GOLD_EXC_STEM=1 also drops every sibling of an excluded case (same task stem, v<n>/cv variants)
stem=lambda c: re.sub(r'(v[0-9]+|cv)$','',c)
if os.environ.get('GOLD_EXC_STEM'): EXC={c for c,_ in pool if stem(c) in {stem(x) for x in EXC}}
pool={k:v for k,v in pool.items() if k[0] not in EXC}
keys=sorted(pool)
V={}
for it in ['iter1','iter1g','iter2','iter3','iter4']:
    d={}
    for l in open(f'{E}/{it}/ledger.jsonl'):
        r=json.loads(l); k=(r['case'],r['q'])
        if k in ALLS: d[k]=1 if r['verdict']=='PASS' else 0
    V[it]=d
def rate(it,S): 
    s=[V[it][k] for k in S if k in V[it]]; return 100*sum(s)/len(s), len(s)
N=int(next((a for a in sys.argv[1:] if a.isdigit()),250)) if '--exclude-cases' not in sys.argv else int(sys.argv[1]); train=os.environ.get('GOLD_TRAIN','iter1,iter1g').split(','); test=[t for t in ['iter1','iter1g','iter2','iter3','iter4'] if t not in os.environ.get('GOLD_TRAIN','iter1,iter1g').split(',')]
full={it:rate(it,ALL)[0] for it in V}
# A: stratified random by qclass (proportional), seed 0
def strat(seed):
    rnd=random.Random(seed); by=collections.defaultdict(list)
    for k in keys: by[pool[k]].append(k)
    S=[]
    for c,ks in sorted(by.items()):
        S+=rnd.sample(ks,max(2,round(N*len(ks)/len(keys))))
    return S[:N] if len(S)>=N else S
A=strat(0)
# B: fitted: swap search to match iter1/iter1g full rates AND their paired delta (train only)
def err(S):
    return max(abs(rate(t,S)[0]-full[t]) for t in train)
rnd=random.Random(1); S=list(A); Sset=set(S)
best=err(S)
for i in range(20000):
    a=rnd.randrange(len(S)); b=rnd.choice(keys)
    if b in Sset or pool[b]!=pool[S[a]]: continue
    old=S[a]; S[a]=b
    e=err(S)
    if e<=best: Sset.discard(old); Sset.add(b); best=e
    else: S[a]=old
B=S
# C: spread of 20 stratified random sets (sd of iter rate)
import statistics
sp={it:statistics.pstdev([rate(it,strat(s))[0] for s in range(1,21)]) for it in V}
print(f"n={len(A)} / pool {len(keys)};  B fit err on train(iter1,iter1g)={best:.2f}pp")
print("| col | role | full 3101 PASS% | gold250-A strat-random | Δ | gold250-B fit-on-iter1/1g | Δ | sd of 20 random250 |")
print("|---|---|---|---|---|---|---|---|")
for it in V:
    fa=full[it]; a=rate(it,A)[0]; b=rate(it,B)[0]
    print(f"| {it} | {'train' if it in train else 'held-out'} | {fa:.1f} ({rate(it,ALL)[1]}) | {a:.1f} | {a-fa:+.1f} | {b:.1f} | {b-fa:+.1f} | {sp[it]:.1f} |")
print("| paired Δ | | full | A | | B | | |")
for x,y in [('iter2','iter3'),('iter3','iter4'),('iter2','iter4')]:
    f=full[y]-full[x]; a=rate(y,A)[0]-rate(x,A)[0]; b=rate(y,B)[0]-rate(x,B)[0]
    print(f"| {x}→{y} | held-out | {f:+.1f} | {a:+.1f} | {a-f:+.1f} | {b:+.1f} | {b-f:+.1f} | |")
if '--write' in sys.argv:
    Bs=set(B); out=[]
    for f in sorted(glob.glob(E+'/e1224/shard.*/questions.jsonl')):
        for l in open(f):
            q=json.loads(l)
            if (q['case'],q['qid']) in Bs: out.append(((q['case'],q['qid']),l.rstrip('\n')+'\n'))
    out.sort(); nm=OUT or f'gold{N}'; open(f'{E}/sets/{nm}.jsonl','w').writelines(l for _,l in out); print(f'wrote sets/{nm}.jsonl {len(out)} q')

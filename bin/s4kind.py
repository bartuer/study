# S.4 step 2: which generated-rubric shapes lose points on the full official answer
import json,os,collections
P=json.load(open('data/grader/profiles.json'))['profiles']
for name in ['poetry','classical','literary','informational']:
    v=P[name]; d=v['dir']; tag=v['grader']['rubric']
    gen={}
    for l in open(os.path.join(d,f'gen.{tag}.jsonl')):
        r=json.loads(l); gen[r['item']]=r
    gold={}
    for l in open(os.path.join(d,v['gold'])):
        r=json.loads(l); gold[r['item']]=r
    st=collections.defaultdict(lambda:[0,0])
    for l in open(os.path.join(d,v['probe'])):
        r=json.loads(l)
        if r['variant']!='full' or r.get('gen') is None or r['total']<4: continue
        g=gen.get(r['item']); G=gold.get(r['item'])
        if not g: continue
        pts=g.get('points',[]); n=len(pts)
        musts=sum(len(p.get('must',[])) for p in pts)/max(n,1)
        slots=collections.Counter(p.get('slot') for p in pts)
        goldn=len(G.get('points',[])) if G else None
        keys=[f"npts={'eq' if goldn==n else ('more' if goldn is not None and n>goldn else 'less')}",
              f"must/pt={'>=3' if musts>=3 else ('2' if musts>=2 else '<=1')}",
              f"maxpt={'>=3' if max([p['pts'] for p in pts] or [0])>=3 else '<=2'}"]
        for k in keys:
            s=st[k]; s[0]+=1; s[1]+=r['gen']>=r['total']-1
    print(name,'  '.join(f"{k}:{s[1]}/{s[0]}" for k,s in sorted(st.items())))

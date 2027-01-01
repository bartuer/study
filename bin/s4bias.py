# S.4 (plan 23): per-profile bias of generated vs gold rubrics by item length and answer variant, plus the long-item shift arm.
import json,collections,os
P=json.load(open('data/grader/profiles.json'))['profiles']
out=[]
for name in ['poetry','classical','literary','informational','language-use']:
    v=P[name]; f=os.path.join(v['dir'],v['probe'])
    if not os.path.exists(f): print(name,'missing',f); continue
    g=collections.defaultdict(lambda: collections.defaultdict(list))
    for l in open(f):
        r=json.loads(l)
        if r.get('gen') is None or r.get('gold') is None: continue
        t=float(r['total']); band='short<=3' if t<=3 else 'long>=4'
        for key in [(band,r['variant']),(band,'all')]:
            d=g[key]; d['gold'].append(r['gold']-float(r['true'])); d['gen'].append(r['gen']-float(r['true']))
            d['w1'].append(abs(r['gen']-float(r['true']))<=1)
    for k in sorted(g):
        d=g[k]; n=len(d['gen'])
        row=dict(profile=name,band=k[0],variant=k[1],n=n,bias_gold=round(sum(d['gold'])/n,2),bias_gen=round(sum(d['gen'])/n,2),gen_within1=round(100*sum(d['w1'])/n,1))
        out.append(row); print('\t'.join(str(x) for x in row.values()))
json.dump(out,open('data/grader/s4.bias.json','w'),ensure_ascii=False,indent=1)

# S.4 calibration arm: constant +s on long items (total >= 4), clipped at total
print('\nprofile\tshift\twithin1\tfull>=T-1')
for name in ['poetry','classical','literary','informational','language-use']:
    v=P[name]; rows=[json.loads(l) for l in open(os.path.join(v['dir'],v['probe']))]
    rows=[r for r in rows if r.get('gen') is not None]
    for s in [0,1.0]:
        w=f=nf=0
        for r in rows:
            T=r['total']; t=float(r['true']); g=r['gen'] if T<4 else min(T,r['gen']+s)
            w+=abs(g-t)<=1
            if r['variant']=='full': nf+=1; f+=g>=T-1
        print(f"{name}\t+{s}\t{100*w/len(rows):.1f}\t{100*f/nf:.1f}")

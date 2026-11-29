#!/usr/bin/env python3
# plan 84 A.0: model-free f baseline. Joins every carried answer cell (file, sheet, a) to its .prg.jsonl
# k=cell row and counts the cells whose source has f, plus answer.json bytes (84 E.2 baseline).
# Reads iter4.pre81 frozen-plan replay answers (/workspace/.plan-replay, PLAN_REPLAY_KEEP=1) + cihc.debug z272.onx.r1.
import json,sys,os,glob,subprocess,statistics,collections
G='/workspace/cluster/.github/skills/prg/ask-groups.js'
side={}
def sidecar(ad,file):
    k=(ad,file)
    if k in side: return side[k]
    m={}; p=os.path.join(ad,file+'.prg.jsonl')
    if os.path.exists(p):
        for l in open(p,errors='replace'):
            try: o=json.loads(l)
            except: continue
            if o.get('k')=='cell' and o.get('a'): m[(o.get('s'),o['a'])]=o.get('f')
    side[k]=m; return m
def cells(a,path):
    if isinstance(a.get('cells'),list): return a['cells']
    if 'groups' in a:
        r=subprocess.run(['node',G,'--expand'],stdin=open(path),capture_output=True,text=True)
        try: return json.loads(r.stdout).get('cells',[])
        except: return []
    return []
def run(name,paths):
    sizes=[];tot=0;xl=0;hit=0;miss=0;per=collections.Counter();ex={}
    for p in paths:
        sizes.append(os.path.getsize(p))
        try: a=json.load(open(p))
        except: continue
        ad=a.get('artifacts_dir') or ''
        if not os.path.isdir(ad) and '/prg/files-' in p: ad=p[:p.index('/ask/')]
        for c in cells(a,p):
            tot+=1
            if not c.get('a') or not str(c.get('file','')).lower().endswith(('.xlsx','.xlsm')): continue
            xl+=1; m=sidecar(ad,c['file'])
            if not m: miss+=1; continue
            f=m.get((c.get('sheet'),c['a']))
            if f: hit+=1; key=(os.path.relpath(p,'/workspace'),c['file'],c.get('sheet')); per[key]+=1; ex.setdefault(key,(c['a'],f))
    sizes.sort(); q=lambda x: sizes[min(len(sizes)-1,int(x*len(sizes)))]
    print(f"## {name}\n\n- answers: {len(paths)}; cells: {tot}; xlsx cells with A1: {xl}; sidecar missing: {miss} cells")
    print(f"- **cells whose source has f: {hit}** ({hit/max(xl,1):.2%} of xlsx A1 cells); answers with >=1 f cell: {len({k[0] for k in per})}")
    print(f"- answer.json bytes: median {statistics.median(sizes):.0f}, p90 {q(0.9)}, p95 {q(0.95)}, max {sizes[-1]}\n")
    print("| top | answer | file | sheet | f cells | example |\n|---|---|---|---|---|---|")
    for i,(k,n) in enumerate(per.most_common(10),1):
        a1,f=ex[k]; print(f"| {i} | {k[0]} | {k[1]} | {k[2]} | {n} | {a1}: `{f[:60]}` |")
    print()
ids={}
for st in ('gold250','hold250'):
    for l in open(f'/workspace/askbench-eval/sets/{st}.jsonl'):
        o=json.loads(l); ids[o['case']+'.'+o['qid']]=st
allp=sorted(glob.glob('/workspace/.plan-replay/iter4.pre81.s*/*/answer.json'))
for st in ('gold250','hold250'):
    run(f'{st} (frozen plans, askbench replay iter4.pre81 = 81/D base)', [p for p in allp if ids.get(p.split('/')[-2])==st])
print('unmatched replay answers:', sum(1 for p in allp if p.split('/')[-2] not in ids), '\n')
run('cihc-24 (askbench-eval/cihc.debug/z272.onx.r1)', sorted(glob.glob('/workspace/askbench-eval/cihc.debug/z272.onx.r1/**/answer.json',recursive=True)))

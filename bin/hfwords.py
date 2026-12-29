#!/usr/bin/env python3
"""hfwords -- data/hfwords.json candidates for lab/hfwords.html (owner 12-05 12:56Z, see data/hfwords.json _doc).
    uv venv /tmp/wfv && uv pip install --python /tmp/wfv/bin/python wordfreq && /tmp/wfv/bin/python bin/hfwords.py
Writes /workspace/m09/hf/sel.json (ranked candidates); the prune list, the per-card LLM fill and data/hfwords.json export
were run once by c16_yiqine_4 (hskb kb/english at 2026-12-05) -- see the commit message."""
import json,re,collections,glob
from wordfreq import zipf_frequency as Z
K='kb/english'
W=json.load(open('data/gaokao3500.json'))['words']
V={w['word'] for w in W}
lem={}
for w in W:
  for f in [w['word']]+(w.get('forms') or [])+(w.get('alt') or []):
    if isinstance(f,str) and re.fullmatch(r'[a-z]+',f): lem.setdefault(f,w['word'])
IRR={'children':'child','women':'woman','men':'man','people':'people','lives':'life','feet':'foot','better':'good','best':'good','worse':'bad','worst':'bad','data':'data','media':'media','news':'news','series':'series','analyses':'analysis','crises':'crisis','phenomena':'phenomenon','criteria':'criterion'}
def lemma(t):
  if t in IRR: return IRR[t]
  if t in lem: return lem[t]
  best=None
  for suf,rep in (('ies','y'),('ied','y'),('ier','y'),('iest','y'),('ves','f'),('ves','fe'),('es',''),('s',''),('ed',''),('ed','e'),('d',''),('ing',''),('ing','e'),('er',''),('er','e'),('est',''),('est','e'),('ly',''),('ily','y')):
    if t.endswith(suf) and len(t)-len(suf)>=3:
      b=t[:-len(suf)]+rep
      for c in (b, b[:-1] if len(b)>3 and b[-1]==b[-2] and suf in('ed','ing','er','est') else None):
        if not c: continue
        if c in lem: return lem[c]
        if suf=='ly': continue   # keep adverbs as their own headword unless in the list
        if Z(c,'en')>=3.0 and (best is None): best=c
  if t.endswith('ss') or t.endswith('us') or t.endswith('is'): return t
  return best or t
docs=collections.defaultdict(set); text=collections.defaultdict(str)
for l in open(f'{K}/passages.jsonl'):
  r=json.loads(l); text[r['source']]+=' '+r.get('text','')
for f in glob.glob(f'{K}/items/*.jsonl'):
  for l in open(f):
    r=json.loads(l)
    if r.get('type')=='listening': continue
    text[r['source']]+=' '+r.get('stem','')+' '+' '.join(map(str,r.get('choices') or []))
papers=sorted(s for s in text if re.match(r'(bjgk-20(1[6-9]|2\d)|(hd|xc|cy|dc)-(ym|em|qm)-20\d\d)',s) and not s.endswith('-key'))
forms=collections.defaultdict(collections.Counter)
for s in papers:
  for t in re.findall(r"[A-Za-z]+",text[s]):
    t=t.lower()
    if len(t)<4 or Z(t,'en')<1.5: continue
    L=lemma(t); docs[s].add(L); forms[L][t]+=1
cand=collections.Counter(); ex={}; exsrc={}
GK=('bjgk-2023','bjgk-2024','bjgk-2025')
caps=collections.Counter(); low=collections.Counter()
for s in papers:
  for t in re.findall(r"(?<![.!?]\s)(?<!^)\b[A-Za-z]+",text[s]):
    (caps if t[0].isupper() else low)[t.lower()]+=1
GKT=[]
for l in open(f'{K}/passages.jsonl'):
  r=json.loads(l)
  if r['source'] in GK: GKT.append((r['source'],r['text']))
for g in GK:
  for l in open(f'{K}/items/{g}.jsonl'):
    r=json.loads(l)
    if r.get('type')!='listening': GKT.append((g,r.get('stem','')+' . '+' . '.join(map(str,r.get('choices') or []))))
for src_,txt in GKT:
    r={'source':src_,'text':txt}
    for sent in re.split(r'(?<=[.!?])\s+',r['text'].replace('\n',' ')):
      clean=40<len(sent)<200 and not re.search(r'[\u4e00-\u9fff]|__|\(\d+\)',sent) and all(Z(x,'en')>=1.5 for x in re.findall(r'[A-Za-z]{3,}',sent))
      for t in re.findall(r"[A-Za-z]+",sent):
        t=t.lower()
        if len(t)<4 or Z(t,'en')<1.5: continue
        L=lemma(t); cand[L]+=1
        if clean and (L not in ex or len(sent)<len(ex[L])): ex[L]=sent.strip(); exsrc[L]=r['source']
df=collections.Counter(L for s in papers for L in docs[s])
STOP=set('didn doesn couldn wasn isn aren wouldn shouldn hasn haven weren paragraph passage author mainly according probably following statement underlined purpose title text writer article sentence blank answer choose accord'.split())
R=[]
for L in cand:
  z=Z(L,'en')
  if L in STOP or not ex.get(L) or not re.fullmatch(r'[a-z]+',L): continue
  if 2.5<=z<=4.65 and df[L]>=3 and caps[L]<=low[L]:
    R.append(dict(w=L,z=round(z,2),df=df[L],gkyears=sorted({s[5:] for s in papers if s.startswith('bjgk') and L in docs[s]}),forms=[f for f,_ in forms[L].most_common(6) if f!=L],ex=ex[L],exsrc=exsrc[L],in3500=L in V))
R.sort(key=lambda r:(-r['df'],r['z']))
json.dump(dict(npapers=len(papers),papers=papers,rows=R),open('/workspace/m09/hf/sel.json','w'),ensure_ascii=False,indent=0)
print(len(papers),len(R)); 
for n in (200,250,280): print(n, R[min(n,len(R))-1]['df'])
print([r['w'] for r in R[:280]][::7])


# phrases (owner 13:35Z): gpt-6-sol lists each bjgk 2023-25 paper's useful phrases (/workspace/m09/hf/phr_raw.json); each
# phrase is counted across the 69 papers with an inflection + sb./sth. placeholder regex (see rx() in the 12-05 session);
# 104 kept by hand (exam-useful, mostly df >= 3) -> data/hfwords.json "phrases" with zh / note / example by gpt-6-sol.

"""Classify the key-differs items that NEVER matched the official key in kb_keydiff_rerun (fix.archive/78): one judge
call per item -> key-wrong / stem-incomplete / equivalent / proof-or-open / model-wrong.  Env as kb_keydiff_rerun."""
import json, os, sys, glob
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, str(Path(__file__).resolve().parent)); import kb_verify as kv
kv.KB = KB = Path(os.environ.get('KB_DIR') or Path(__file__).resolve().parents[1] / 'kb')
W = Path(os.environ.get('KD_WORK', '/workspace/tmp'))
rows=json.load(open(str(W / 'kd_rows.json'))); z={r[0] for r in rows if r[3]==0}
R=[json.loads(l) for l in open(str(W / 'kd_rerun.jsonl'))]
ans={}
for r in R:
    if r['id'] in z and r['answer'] not in ('None',''): ans.setdefault(r['id'],[]).append(f"{r['model']}: {r['answer']}")
items={}
for f in glob.glob(str(KB) + '/*/items/*.jsonl'):
    for l in open(f):
        d=json.loads(l)
        if d['id'] in z: items[d['id']]=d
P="""A Beijing gaokao-style question has an official answer key, and two AI solvers (6 independent tries) never matched it.
Classify WHY, choosing exactly one category:
- key-wrong: the official key itself looks wrong or belongs to a different question / part
- stem-incomplete: the question text we hold is missing something needed (options, data, figure, shared passage, the other part)
- equivalent: the AI answer is actually equivalent to the key (same value in another form, sign/wording convention such as "change" vs "decrease", extra correct detail) -- a grading problem
- proof-or-open: a proof / open explanation item where comparing final answers is not meaningful
- model-wrong: the key is right and the question complete; the AI is genuinely wrong
Return JSON {{"category": "...", "reason": "<one sentence>"}}.
=== QUESTION ===
{q}
=== OFFICIAL KEY ===
{k}
=== AI ANSWERS ===
{a}"""
def one(i):
    d=items[i]; s=i.split('.')[0]; pas=kv.passages(s)
    q=kv.item_text(d,pas)[:5000]
    r=kv.chat(os.environ.get('KD_CLASSIFIER', 'claude-opus-5-5'),P.format(q=q,k=str(d.get('answer'))[:1500],a='\n'.join(ans.get(i,['(no answer)'])[:6])[:2500]),timeout=600,tries=3)
    return {'id':i,'type':d.get('type'),**{k:r.get(k) for k in ('category','reason','error')}}
with ThreadPoolExecutor(12) as ex: out=list(ex.map(one,sorted(z)))
json.dump(out,open(str(W / 'kd_class.json'),'w'),ensure_ascii=False,indent=0)
from collections import Counter
print(Counter(o['category'] for o in out))
for c in ('key-wrong','stem-incomplete','equivalent','model-wrong'):
    for o in [o for o in out if o['category']==c][:3]: print(c,o['id'],'|',o['reason'])

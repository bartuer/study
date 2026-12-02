#!/usr/bin/env python3
"""Solve keyed Beijing gaokao items (bjgk-*) of SUBJECT with MODELS; same prompt as bin/kb_verify.py E.1
(and /tmp/neon/run.py, the 303-item biology run).  Writes /tmp/allsub/<subject>.<model>.jsonl only (never kb/).
Listening (needs audio) and essay (no single key) items are skipped and counted.
usage: run.py SUBJECT MODEL[,MODEL] ; env W=workers"""
import json, sys, os, time
from concurrent.futures import ThreadPoolExecutor, as_completed
sys.path.insert(0, '/workspace/study/bin')
import kb_verify as K
subject, models = sys.argv[1], sys.argv[2].split(',')
by = K.load(subject); pas = K.passages(subject)
keyed = [it for src, rows in by.items() if src.startswith('bjgk-') for it in rows
         if it.get('answer_src') != 'llm-checked' and it.get('answer') not in (None, '', 'pending')]
items = [it for it in keyed if it.get('type') not in ('listening', 'essay')]
print(subject, len(keyed), 'keyed', len(items), 'gradable', flush=True)
def one(m, it):
    q = K.item_text(it, pas); figs = K.figure_parts(subject, it, pas)
    p = K.SOLVE_PROMPT.format(zh=K.SUBJECT_ZH[subject], subject=subject, method=K.METHOD['A'], q=q)
    t = time.time(); s = K.chat(m, figs + [{"type": "text", "text": p}] if figs else p)
    dt = round(time.time() - t, 1)
    if s.get('error') or not s.get('answer'):
        return {'id': it['id'], 'model': m, 'error': str(s.get('error') or 'no answer'), 's': dt}
    a = s['answer'] if isinstance(s['answer'], str) else json.dumps(s['answer'], ensure_ascii=False)
    # cheap exact check only; every other answer is graded with retries by judge.py (judge error = unknown, not wrong)
    ok = None
    if it.get('type') == 'choice' and K.norm_choice(a) and K.norm_choice(it['answer']):
        ok = K.norm_choice(a) == K.norm_choice(it['answer'])
    elif ''.join(a.split()) == ''.join(str(it['answer']).split()):
        ok = True
    return {'id': it['id'], 'model': m, 'answer': a, 'key': it['answer'], 'ok': ok, 's': dt,
            'type': it.get('type'), 'figs': len(figs)}
def runm(m):
    out = f'/tmp/allsub/{subject}.{m}.jsonl'
    done = set()
    if os.path.exists(out):
        for l in open(out):
            r = json.loads(l)
            if 'error' not in r: done.add(r['id'])
    todo = [it for it in items if it['id'] not in done]
    with ThreadPoolExecutor(int(os.environ.get('W', '4'))) as ex, open(out, 'a') as f:
        fs = [ex.submit(one, m, it) for it in todo]
        for i, fu in enumerate(as_completed(fs)):
            r = fu.result(); f.write(json.dumps(r, ensure_ascii=False) + '\n'); f.flush()
            if i % 25 == 0: print(subject, m, i, len(todo), flush=True)
with ThreadPoolExecutor(len(models)) as ex:
    list(ex.map(runm, models))

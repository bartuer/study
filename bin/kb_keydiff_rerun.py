"""Owner 12-09 23:14Z: are the 251 key-differs items model jitter?  Re-solve each one ROUNDS more times with both
solvers (cold, same prompt + figures as kb_verify.solve), judge each answer against the official key (kv.same)."""
import json, os, sys, glob, time, random
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, str(Path(__file__).resolve().parent))
import kb_verify as kv
kv.KB = KB = Path(os.environ.get('KB_DIR') or Path(__file__).resolve().parents[1] / 'kb')
W = Path(os.environ.get('KD_WORK', '/workspace/tmp'))  # scratch: kd_ids.json in, kd_rerun.jsonl out
ROUNDS = int(sys.argv[1]) if len(sys.argv) > 1 else 3
ids = set(json.load(open(str(W / 'kd_ids.json'))))
items = []
for s in ['math', 'physics', 'chemtry', 'biology', 'chinese', 'english']:
    for f in glob.glob(f'{KB}/{s}/items/*.jsonl'):
        for l in open(f):
            d = json.loads(l)
            if d['id'] in ids:
                items.append((s, d))
pas = {s: kv.passages(s) for s in {s for s, _ in items}}
out = open(str(W / 'kd_rerun.jsonl'), 'a')
done = set()
try:
    for l in open(str(W / 'kd_rerun.jsonl')):
        r = json.loads(l); done.add((r['id'], r['round'], r['model']))
except FileNotFoundError:
    pass

def one(arg):
    s, it, rnd, m, meth = arg
    q = kv.item_text(it, pas[s]); figs = kv.figure_parts(s, it, pas[s])
    txt = kv.SOLVE_PROMPT.format(zh=kv.SUBJECT_ZH[s], subject=s, method=kv.METHOD[meth], q=q)
    a = kv.chat(m, figs + [{"type": "text", "text": txt}] if figs else txt, timeout=900, tries=3)
    ans = a.get('answer')
    ok = bool(ans) and kv.same(it, str(ans), str(it.get('answer')), pas[s]) if not a.get('error') else None
    return {'id': it['id'], 'subject': s, 'type': it.get('type'), 'round': rnd, 'model': m, 'answer': str(ans)[:300],
            'official': str(it.get('answer'))[:300], 'ok': ok, 'error': a.get('error')}

jobs = [(s, it, r, m, meth) for s, it in items for r in range(ROUNDS) for m, meth in ((kv.SOLVER_A, 'A'), (kv.SOLVER_B, 'B'))
        if (it['id'], r, m) not in done]
random.Random(1).shuffle(jobs)
print(f'{len(items)} items x {ROUNDS} rounds x 2 solvers -> {len(jobs)} calls to run ({kv.SOLVER_A}, {kv.SOLVER_B}; judge {kv.JUDGE})', flush=True)
t0 = time.time(); n = 0
with ThreadPoolExecutor(12) as ex:
    for r in ex.map(one, jobs):
        out.write(json.dumps(r, ensure_ascii=False) + '\n'); out.flush(); n += 1
        if n % 100 == 0:
            print(f'  {n}/{len(jobs)} {time.time() - t0:.0f}s', flush=True)
print('done', time.time() - t0)

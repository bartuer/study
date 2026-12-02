#!/usr/bin/env python3
"""Grade /tmp/allsub/<subject>.<model>.jsonl: exact/choice rows keep their ok; every other row is judged by
kb_verify.JUDGE_PROMPT with retries (judge error = unknown, never wrong).  Judge = a THIRD model (not opus/neon).
Cache: /tmp/allsub/<subject>.judged.json.  Prints per-subject: opus, neon, both-agree precision, flagged share.
usage: judge.py SUBJECT[,SUBJECT] ; env JUDGE (default gpt-6.1-sol)"""
import json, sys, os, time
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, '/workspace/study/bin')
import kb_verify as K
J = os.environ.get('JUDGE', 'gpt-6.1-sol')
M = ('claude-opus-5-5', 'gemini-4-neon')
def grade(it, pas, subject, a):
    for i in range(6):
        r = K.chat(J, K.JUDGE_PROMPT.format(subject=subject, q=K.item_text(it, pas)[:6000], ref=it['answer'],
                                             cands=json.dumps([a], ensure_ascii=False)), tries=2)
        if not r.get('error') and r.get('grade'):
            g = r['grade'][0]
            return g in ('full', 'partial') if it.get('type') != 'choice' else g == 'full'
        time.sleep(10 * (i + 1))
    return None
report = {}
for subject in sys.argv[1].split(','):
    by = K.load(subject); pas = K.passages(subject)
    items = {it['id']: it for rows in by.values() for it in rows}
    cache_f = f'/tmp/allsub/{subject}.judged.json'
    cache = json.load(open(cache_f)) if os.path.exists(cache_f) else {}
    res = {}
    for m in M:
        res[m] = {}
        f = f'/tmp/allsub/{subject}.{m}.jsonl'
        if not os.path.exists(f): continue
        for l in open(f):
            r = json.loads(l)
            if 'error' not in r: res[m][r['id']] = r   # last row per id wins
    jobs = [(m, i) for m in M for i, r in res[m].items() if r['ok'] is None and f'{m}|{i}' not in cache]
    print(subject, len(jobs), 'to judge', flush=True)
    with ThreadPoolExecutor(int(os.environ.get('W', '4'))) as ex:
        for (m, i), g in zip(jobs, ex.map(lambda j: grade(items[j[1]], pas, subject, res[j[0]][j[1]]['answer']), jobs)):
            cache[f'{m}|{i}'] = g
    json.dump(cache, open(cache_f, 'w'), ensure_ascii=False)
    ok = lambda m, i: res[m][i]['ok'] if res[m][i]['ok'] is not None else cache.get(f'{m}|{i}')
    out = {}
    for m in M:
        v = [ok(m, i) for i in res[m]]
        n = sum(x is not None for x in v); out[m] = {'n': n, 'ok': sum(x is True for x in v), 'unknown': v.count(None),
                                                    'pct': round(100 * sum(x is True for x in v) / n, 1) if n else None}
    both = [i for i in res[M[0]] if i in res[M[1]] and ok(M[0], i) is not None and ok(M[1], i) is not None]
    bb = sum(ok(M[0], i) and ok(M[1], i) for i in both); bw = [i for i in both if not ok(M[0], i) and not ok(M[1], i)]
    split = len(both) - bb - len(bw)
    # "agreement" without the key = same graded verdict is a proxy; precision of a both-right/both-wrong pair:
    out['both'] = {'n': len(both), 'both_ok': bb, 'both_wrong': len(bw), 'split': split,
                   'precision_when_agree': round(100 * bb / (bb + len(bw)), 1) if bb + len(bw) else None,
                   'flagged_pct': round(100 * split / len(both), 1) if both else None, 'both_wrong_ids': bw}
    by_type = {}
    for i in both:
        t = items[i].get('type'); d = by_type.setdefault(t, [0, 0]); d[0] += 1; d[1] += bool(ok(M[0], i) and ok(M[1], i))
    out['by_type_both_ok'] = by_type
    report[subject] = out
    print(json.dumps({subject: out}, ensure_ascii=False, indent=1), flush=True)
json.dump(report, open('/tmp/allsub/report.' + sys.argv[1].replace(',', '_') + '.json', 'w'), ensure_ascii=False, indent=1)

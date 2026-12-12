#!/usr/bin/env python3
"""Plan 17 re-dispatch 5/6 (owner 12-12 03:50Z): review_kind 'proof' items have no single final answer, so the usual
answer-vs-key match cannot settle them.  Here the official solution is the RUBRIC: opus-5-5 and neon each write their own
proof (stem + shared stem + figures), then each proof is marked by the OTHER model against the official solution
(full marks = every step the rubric needs is present and valid; a different but correct route also earns full marks).
Settled when both cross-marks are full -> review_kind 'proof-rubric', needs_review dropped, verify.status 'proof-rubric'.
Else the item stays open with both marks written into review_reason.

    KB_DIR=<hskb> PR_WORK=<scratch> python3 bin/kb_proof_rubric.py run     # resumable, PR_WORK/proof_rubric.jsonl
    KB_DIR=<hskb> PR_WORK=<scratch> python3 bin/kb_proof_rubric.py apply
"""
import glob, json, os, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import kb_verify as kv
KB = Path(os.environ.get('KB_DIR') or Path(__file__).resolve().parents[1] / 'kb'); kv.KB = KB
W = Path(os.environ.get('PR_WORK', '/workspace/tmp')); OUT = W / 'proof_rubric.jsonl'
A, B = 'claude-opus-5-5', 'gemini-4-neon'

_P = json.loads((Path(__file__).resolve().parents[1] / 'data' / 'proof-rubric.zh.json').read_text(encoding='utf-8'))
SOLVE, MARK = _P['solve'], _P['mark']   # prompts (Chinese) live in data/


def jl(f):
    return [json.loads(l) for l in open(f, encoding='utf-8') if l.strip()] if os.path.exists(f) else []


def targets():
    for s in ('math', 'physics', 'chemtry', 'biology', 'chinese', 'english'):
        for f in sorted(glob.glob(f'{KB}/{s}/items/*.jsonl')):
            for d in jl(f):
                if d.get('review_kind') == 'proof' and 'needs_review' in (d.get('tags') or []):
                    yield s, f, d


def one(arg):
    s, it = arg
    pas = kv.passages(s); zh = kv.SUBJECT_ZH[s]
    q = kv.item_text(it, pas)[:6000]; imgs = kv.figure_parts(s, it, pas, cap=4)
    off = str(it.get('answer') or '')[:5000]
    res = {'id': it['id'], 'subject': s, 'ts': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}
    pr = {m: kv.chat(m, imgs + [{"type": "text", "text": SOLVE.format(zh=zh, q=q)}], timeout=900, tries=3) for m in (A, B)}
    if any(p.get('error') or not p.get('proof') for p in pr.values()):
        res.update(outcome='error', proofs={m: str(p)[:300] for m, p in pr.items()}); return res
    marks = {}
    for author, marker in ((A, B), (B, A)):
        marks[author] = kv.chat(marker, imgs + [{"type": "text", "text": MARK.format(zh=zh, q=q, off=off, p=str(pr[author]['proof'])[:5000])}],
                                timeout=900, tries=3)
        marks[author]['marker'] = marker
    if any(m.get('error') for m in marks.values()):
        res.update(outcome='error', marks=marks); return res
    res['proofs'] = {m: str(p['proof'])[:6000] for m, p in pr.items()}
    res['marks'] = {a: {k: m.get(k) for k in ('marker', 'full_marks', 'missing', 'why')} for a, m in marks.items()}
    res['outcome'] = 'settled' if all(m.get('full_marks') is True for m in marks.values()) else 'open'
    return res


def run():
    done = {r['id'] for r in jl(OUT) if r['outcome'] != 'error'}
    todo = [(s, d) for s, f, d in targets() if d['id'] not in done]
    print(f'{len(todo)} proof items; solvers {A} + {B}, cross-marked against the official solution', flush=True)
    with ThreadPoolExecutor(int(os.environ.get('KB_WORKERS', '6'))) as ex, open(OUT, 'a', encoding='utf-8') as fh:
        for k, r in enumerate(ex.map(one, todo), 1):
            fh.write(json.dumps(r, ensure_ascii=False) + '\n'); fh.flush()
            print(f"{k}/{len(todo)} {r['outcome']:8} {r['id']}", flush=True)


def apply():
    last = {}
    for r in jl(OUT):
        if r['outcome'] != 'error' or r['id'] not in last:
            last[r['id']] = r
    upd, tab = {}, {}
    for s, f, d in targets():
        r = last.get(d['id']); o = r['outcome'] if r else 'not-run'; tab[o] = tab.get(o, 0) + 1
        if o == 'settled':
            upd.setdefault(f, {})[d['id']] = dict(
                tags=[t for t in d.get('tags') or [] if t != 'needs_review'], review_kind='proof-rubric',
                verify={**(d.get('verify') or {}), 'status': 'proof-rubric', 'models': [A, B], 'rubric': 'official solution',
                        'marks': r['marks']},
                review_reason='证明题：以官方解答为评分标准，Opus、Neon 各自独立写出证明，再由对方按官方解答逐步批改，两份都判满分（模型按评分标准核对，非人工阅卷）')
        elif o == 'open':
            miss = '；'.join(f"{a.split('-')[1]} 的证明被 {m['marker'].split('-')[1]} 判为{'满分' if m.get('full_marks') else '未满分（' + str(m.get('missing') or m.get('why'))[:120] + '）'}"
                            for a, m in r['marks'].items())
            upd.setdefault(f, {})[d['id']] = dict(review_reason=(d.get('review_reason') or '') + f'；按官方解答交叉批改：{miss}，待人工')
    for f, m in upd.items():
        rows = jl(f)
        for x in rows:
            if x['id'] in m:
                x.update(m[x['id']])
        Path(f).write_text(''.join(json.dumps(x, ensure_ascii=False) + '\n' for x in rows), encoding='utf-8')
    print(tab)


if __name__ == '__main__':
    {'run': run, 'apply': apply}[sys.argv[1]]()

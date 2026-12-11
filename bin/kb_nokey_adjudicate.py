#!/usr/bin/env python3
"""Owner 12-11 07:18Z (translated): "Deal with these 88 -- figure, OCR, no answer."  The textbook no-key items that
kb_nokey_rerun left open (6 cold opus-5-5 + neon tries, at most 3 agree) are not helped by more cold rounds.  Here the
strongest model ADJUDICATES with the evidence: the item's page images (p, p+1) + its figures + all earlier tries
(answer + solution) -> one answer and why; then a second strong model independently VERIFIES that answer against the
pages (cold verdict correct / incorrect + its own answer).  Accepted when the verifier says correct: answer_src
"model-adjudicated", verify {status: model-adjudicated, ...}; else the item stays needs_review with both verdicts.

    KB_DIR=<hskb> KD_WORK=<scratch> NK_PREV=<nk_rerun.jsonl> python3 bin/kb_nokey_adjudicate.py run
    KB_DIR=<hskb> KD_WORK=<scratch> python3 bin/kb_nokey_adjudicate.py apply
"""
import base64, glob, json, os, sys, time
from collections import defaultdict, Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import kb_verify as kv
import kb_split as ks
KB = Path(os.environ.get('KB_DIR') or Path(__file__).resolve().parents[1] / 'kb')
kv.KB = ks.KB = KB
W = Path(os.environ.get('KD_WORK', '/workspace/tmp'))
OUT = W / 'nk_adj.jsonl'
ADJ, VER = os.environ.get('NK_ADJ', 'claude-opus-5-5'), os.environ.get('NK_VER', 'gemini-4-neon')
SUBJ = ['math', 'physics', 'chemtry', 'biology', 'chinese', 'english']
ZH = json.loads((Path(__file__).resolve().parents[1] / 'data' / 'nokey-adjudicate.zh.json').read_text())

ADJ_PROMPT = """You are the senior {zh} teacher who settles a exercise (textbook or exam paper) whose answer key we do not have.  Earlier,
two strong models solved it 6 times and disagreed.  The textbook page(s) are attached (the exercise, its figure and the
lesson text around it), then the item's own figure crops.  Read the exercise from the PAGE (the stored text may miss a
figure, table or option), weigh the earlier answers, and give the answer a careful teacher would accept.
Return JSON {{"answer": "<final answer only: option letter(s), or the expected answer text, one per blank separated by
a full-width semicolon>", "solution": "<worked solution in the question's language>", "why": "<one sentence: why this
answer and not the others>", "answerable": true|false}} -- answerable=false only when even the page does not give
enough to answer (open opinion / discussion task, missing data).
=== STORED QUESTION ===
{q}
=== EARLIER TRIES ===
{tries}
"""

VER_PROMPT = """A textbook {zh} exercise (pages attached; stored text below) has a proposed answer.  Solve it yourself
from the page first, then judge the proposed answer as a teacher marking it.  Return JSON {{"own_answer": "...",
"verdict": "correct"|"incorrect"|"unanswerable", "why": "<one sentence>"}} -- correct = the proposed answer would get
full marks (wording may differ; for an open task, it covers the expected key points).
=== STORED QUESTION ===
{q}
=== PROPOSED ANSWER ===
{a}
"""


def jl(f):
    return [json.loads(l) for l in open(f, encoding='utf-8') if l.strip()] if os.path.exists(f) else []


IDS = set(filter(None, os.environ.get('NK_IDS', '').split(',')))   # explicit ids (papers too), else textbook no-key


def targets():
    for s in SUBJ:
        src = {r['id']: r for r in jl(KB / s / 'sources.jsonl')}
        for f in sorted(glob.glob(f'{KB}/{s}/items/{"*" if IDS else "tb-*"}.jsonl')):
            for d in jl(f):
                if IDS and d['id'] in IDS and 'needs_review' in (d.get('tags') or []):
                    yield s, f, d, src.get(d['source'], {})
                elif not IDS and d.get('review_kind') == 'no-key' and 'needs_review' in (d.get('tags') or []):
                    yield s, f, d, src.get(d['source'], {})


def pages(s, it, src):
    p = it.get('page'); pdf = KB / s / str(src.get('path', ''))
    if not p or not pdf.is_file():
        return []
    out = []   # context_pages: pages the exercise needs beyond p, p+1 (e.g. the passage it refers to; plan 17 follow-up)
    for q in sorted({p, p + 1, *(it.get('context_pages') or [])}):
        try:
            out.append({"type": "image_url", "image_url": {"url": "data:image/png;base64," + base64.b64encode(ks.page_png(pdf, q, 120)).decode()}})
        except Exception:  # noqa: BLE001 -- last page
            pass
    return out


def one(arg):
    s, it, src, prev = arg
    pas = kv.passages(s)
    q = kv.item_text(it, pas)[:6000]
    imgs = pages(s, it, src) + kv.figure_parts(s, it, pas, cap=4)
    tries = '\n'.join(f"- {r['model']} r{r['round']}: answer {str(r.get('answer'))[:300]} | solution {str(r.get('solution'))[:700]}"
                      for r in prev)[:7000] or '(none)'
    zh = kv.SUBJECT_ZH[s]
    res = {'id': it['id'], 'subject': s, 'type': it.get('type'), 'ts': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}
    a = kv.chat(ADJ, imgs + [{"type": "text", "text": ADJ_PROMPT.format(zh=zh, q=q, tries=tries)}], timeout=900, tries=3)
    if a.get('error') or not a.get('answer'):
        res.update(outcome='error' if a.get('error') else 'open', adj=a); return res
    res['adj'] = {k: a.get(k) for k in ('answer', 'solution', 'why', 'answerable')}
    if a.get('answerable') is False:
        res['outcome'] = 'unanswerable'; return res
    v = kv.chat(VER, imgs + [{"type": "text", "text": VER_PROMPT.format(zh=zh, q=q, a=str(a['answer'])[:1500])}], timeout=900, tries=3)
    res['ver'] = {k: v.get(k) for k in ('own_answer', 'verdict', 'why', 'error')}
    res['outcome'] = 'error' if v.get('error') else ('settled' if v.get('verdict') == 'correct' else 'open')
    return res


def run():
    prev = defaultdict(list)
    for r in jl(os.environ.get('NK_PREV', W / 'nk_rerun.jsonl')):
        if not r.get('error') and str(r.get('answer') or '').strip():
            prev[r['id']].append(r)
    done = {r['id'] for r in jl(OUT) if r['outcome'] != 'error'}
    todo = [(s, d, src, prev.get(d['id'], [])) for s, f, d, src in targets() if d['id'] not in done]
    print(f'{len(todo)} items; adjudicator {ADJ}, verifier {VER}', flush=True)
    with ThreadPoolExecutor(int(os.environ.get('KB_WORKERS', '8'))) as ex, open(OUT, 'a', encoding='utf-8') as fh:
        for k, r in enumerate(ex.map(one, todo), 1):
            fh.write(json.dumps(r, ensure_ascii=False) + '\n'); fh.flush()
            print(f"{k}/{len(todo)} {r['outcome']:12} {r['id']}", flush=True)


def apply():
    last = {}
    for r in jl(OUT):
        if r['outcome'] != 'error' or r['id'] not in last:
            last[r['id']] = r
    tab = defaultdict(Counter)
    files = defaultdict(dict)
    for s, f, d, src in targets():
        r = last.get(d['id'])
        o = r['outcome'] if r else 'not-run'
        tab[s][o] += 1
        if o == 'settled':
            files[f][d['id']] = dict(
                answer=str(r['adj']['answer']), answer_src='model-adjudicated',
                solutions=[{'src': 'model-adjudicated', 'model': ADJ, 'text': str(r['adj'].get('solution') or '')[:6000]}] + (d.get('solutions') or []),
                verify={'status': 'model-adjudicated', 'adjudicator': ADJ, 'verifier': VER, 'why': r['adj'].get('why'),
                        'verifier_why': r['ver'].get('why')},
                tags=[t for t in d.get('tags') or [] if t != 'needs_review'], review_kind='no-key-settled',
                review_reason=ZH['settled'])
        elif r and o in ('open', 'unanswerable'):
            files[f][d['id']] = dict(review_reason=(d.get('review_reason') or '') + ZH[o],
                                     review_adjudication={'adj': r.get('adj'), 'ver': r.get('ver')})
    for f, m in files.items():
        rows = jl(f)
        for x in rows:
            if x['id'] in m:
                x.update(m[x['id']])
        Path(f).write_text(''.join(json.dumps(x, ensure_ascii=False) + '\n' for x in rows), encoding='utf-8')
    for s, c in tab.items():
        print(s, dict(c))


if __name__ == '__main__':
    {'run': run, 'apply': apply}[sys.argv[1]]()

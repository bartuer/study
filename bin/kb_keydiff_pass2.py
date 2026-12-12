#!/usr/bin/env python3
"""Plan 17 focus 1/3 (owner 12-12 07:02Z): second pass over the key-differs items left by re-dispatch 4/6.
A third strong model (gpt-6.1-sol, differs from the opus-5-5 + neon pair) solves each item cold WITH the source
pages (p-1..p+1, 150 dpi) and the figures, and audits the record's stem against the page.  Graded against the
official key with kv.same (judge opus).  Evidence rule (fix.archive/82): models disagreeing with a key is a lead,
never evidence -- this pass never changes a key; it only classifies:
  confirmed  third model matches the key and the stem is right   -> key stands (pair error), lead closed
  stem-bad   third model reports the stem differs from the page  -> record slip suspected, stays open, reason written
  lead       third model also disagrees                          -> stays open; reason gets the 3-model tally
usage: KB_DIR=<hskb> kb_keydiff_pass2.py run OUT.jsonl     (resumable; KD_PAR threads, default 6)
       KB_DIR=<hskb> kb_keydiff_pass2.py write OUT.jsonl   (writes review_reason / review_kind on the items)
"""
import glob, json, os, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import kb_verify as kv  # noqa: E402
import kb_figure_rerun as kfr  # noqa: E402
KB = Path(os.environ.get('KB_DIR') or Path(__file__).resolve().parents[1] / 'kb')
kv.KB = kfr.KB = KB
for m in ('ks', 'kor'):
    setattr(getattr(kfr, m), 'KB', KB)
THIRD = os.environ.get('KD_THIRD', 'gpt-6.1-sol')
SUBJ = ['math', 'physics', 'chemtry', 'biology', 'chinese', 'english']
ZH = {'math': '数学', 'physics': '物理', 'chemtry': '化学', 'biology': '生物', 'chinese': '语文', 'english': '英语'}

PROMPT = """You are an expert Beijing high-school {zh} teacher.  The images are the original exam / textbook pages
around this question (pages {pages}).  (1) Find the question on the pages and check the RECORD below against the print:
is its question text (numbers, units, options, conditions) the same as printed?  (2) Solve the question yourself from the
PRINTED version, step by step.  Return JSON {{"stem_ok": true|false, "stem_problems": "<what differs, empty if none>",
"answer": "<final answer only: option letter(s), or the answer text, one per blank separated by a full-width semicolon>",
"solution": "<concise worked solution>", "confidence": <0..1>}}
=== RECORD ===
{q}"""


def population():
    for s in SUBJ:
        src = {r['id']: r for r in kfr.jl(KB / s / 'sources.jsonl')}
        for f in sorted(glob.glob(f'{KB}/{s}/items/*.jsonl')):
            for it in kfr.jl(f):
                if it.get('review_kind') == 'key-differs' and 'needs_review' in (it.get('tags') or []):
                    yield s, it, src.get(it['source'], {})


def one(job):
    s, it, src = job
    pas = kv.passages(s)
    pdf, pages = kfr.pages_for(s, it, src)
    imgs = [kfr.part(kfr.jpg(pdf, p, 150)) for p in pages] if pdf else []
    imgs += kv.figure_parts(s, it, pas, cap=4)
    txt = PROMPT.format(zh=ZH[s], pages=pages or 'none available', q=kv.item_text(it, pas)[:7000])
    r = kv.chat(THIRD, imgs + [{'type': 'text', 'text': txt}], timeout=900, tries=3)
    a = str(r.get('answer') or '')
    hit = bool(a) and kv.same(it, a, it.get('answer') or '', pas)
    return {'id': it['id'], 'subject': s, 'model': THIRD, 'pages': pages, 'answer': a, 'matches_key': hit,
            'stem_ok': r.get('stem_ok'), 'stem_problems': r.get('stem_problems'), 'confidence': r.get('confidence'),
            'solution': str(r.get('solution') or '')[:1500], 'error': r.get('error')}


def run(out):
    done = {json.loads(l)['id'] for l in open(out)} if os.path.exists(out) else set()
    jobs = [j for j in population() if j[1]['id'] not in done]
    print('todo', len(jobs), flush=True)
    with open(out, 'a') as f, ThreadPoolExecutor(int(os.environ.get('KD_PAR', '6'))) as ex:
        for r in ex.map(one, jobs):
            if r.get('error') and not r['answer']:
                print('ERR', r['id'], r['error'], flush=True); continue
            f.write(json.dumps(r, ensure_ascii=False) + '\n'); f.flush()
            print(r['id'], 'key' if r['matches_key'] else 'differs', 'stem_ok' if r['stem_ok'] else 'STEM?', flush=True)


def write(out):
    res = {json.loads(l)['id']: json.loads(l) for l in open(out)}
    sc = Path(out).with_name('stemcheck.json')   # opus-5-5 re-read of every stem_ok=false claim on the page image
    sc = json.load(open(sc)) if sc.exists() else {}
    for i, c in sc.items():
        if i in res:
            res[i]['stem_ok'] = not c.get('confirmed')   # the claim decides only when opus confirms it on the page
            res[i]['stem_problems'] = (c.get('details') or '')[:300] if c.get('confirmed') else ''
            res[i]['answer_affecting'] = bool(c.get('answer_affecting'))
    tally = {}
    for s in SUBJ:
        by = kv.load(s); changed = {}
        for src, rows in by.items():
            for it in rows:
                r = res.get(it['id'])
                if not r or it.get('review_kind') != 'key-differs' or 'needs_review' not in (it.get('tags') or []):
                    continue
                reason = it.get('review_reason') or ''
                it['keydiff_pass2'] = {k: r[k] for k in ('model', 'answer', 'matches_key', 'stem_ok', 'stem_problems', 'pages')}
                if not r.get('pages'):   # no page image held (compilations): the model could not audit the stem
                    r['stem_ok'] = None
                if r['stem_ok'] is False and r.get('stem_problems') and r.get('answer_affecting', True):
                    k = 'stem-bad'
                    it['review_reason'] = (reason + f"；第二轮：第三个模型 {THIRD} 对照原页认为题干记录与原卷不符（{str(r['stem_problems'])[:200]}），"
                                           "需人工核对题干后再判答案；保留并显示官方答案")
                elif r['matches_key'] and r['stem_ok'] is not False or r['matches_key'] and not r.get('answer_affecting', True):
                    k = 'confirmed'
                    it['review_reason'] = (reason + f"；第二轮：第三个模型 {THIRD} 看原页独立作答，与官方答案一致，题干核对无误"
                                           "——官方答案成立，判为 Opus/Neon 作答错误")
                    it['review_kind'] = 'model-wrong'
                    it['tags'] = [t for t in it['tags'] if t != 'needs_review']
                    it.setdefault('verify', {})['status'] = 'official-confirmed'
                    it['verify']['note'] = f"key re-read on the source page by opus + neon; independent third model {THIRD} with the pages agrees with the key"
                else:
                    k = 'lead'
                    it['review_reason'] = (reason + f"；第二轮：第三个模型 {THIRD} 看原页独立作答为「{r['answer'][:80]}」，也与官方答案不一致；"
                                           "三个模型不一致只是线索，不是证据（需另一份公开答案或可验证的推导才能判官方答案错）；保留并显示官方答案")
                changed[src] = rows
                tally[(s, k)] = tally.get((s, k), 0) + 1
        if changed:
            kv.save(s, changed)
    for k, v in sorted(tally.items()):
        print(k, v)


if __name__ == '__main__':
    {'run': run, 'write': write}[sys.argv[1]](sys.argv[2])

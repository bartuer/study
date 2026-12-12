"""Plan 17 focus 2/3 (owner 12-12 07:02Z): every open-writing item (review_kind writing / writing-rubric) gets a rubric and
a model answer by the opus-5-5 + neon pair, labelled unofficial.  The item's own rubric (item.rubric: the paper's
writing guide or the textbook's Writing Help) is used when present; otherwise a generic one is attached and labelled so:
chinese micro-writing -> the published Beijing micro-writing scoring bands; textbook tasks -> the stem's own requirements.
Writer A writes, marker B grades against the rubric; not top band -> B writes and A grades.  Top band -> the model
answer replaces item.answer (answer_src llm-checked, item.model_answer keeps writer/marker/grade) and needs_review is
dropped (review_kind writing-rubric stays: an unofficial model answer, shown as such).  Else needs_review stays with
both grades in review_reason.  Prompts in data/writing-model.zh.json.

    KB_DIR=<hskb> WM_WORK=<scratch> python3 bin/kb_writing_model.py run|apply
"""
import glob, json, os, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import kb_verify as kv
KB = Path(os.environ.get('KB_DIR') or Path(__file__).resolve().parents[1] / 'kb'); kv.KB = KB
W = Path(os.environ.get('WM_WORK', '/workspace/tmp')); OUT = W / 'writing_model.jsonl'
P = json.loads((Path(__file__).resolve().parents[1] / 'data' / 'writing-model.zh.json').read_text(encoding='utf-8'))
A, B = 'claude-opus-5-5', 'gemini-4-neon'


def jl(f):
    return [json.loads(l) for l in open(f, encoding='utf-8') if l.strip()] if os.path.exists(f) else []


def targets():
    for f in sorted(glob.glob(f'{KB}/*/items/*.jsonl')):
        s = Path(f).parts[-3]
        for d in jl(f):
            if d.get('review_kind') in ('writing', 'writing-rubric'):
                yield s, f, d


def rubric_of(s, d):
    r = d.get('rubric')
    if isinstance(r, dict) and r.get('text'):
        return r, False
    if s == 'chinese':
        return {'src': 'generic-bands', 'text': P['zh_bands'], 'note': 'Beijing gaokao micro-writing scoring bands (generic; the paper prints no task-specific guide)'}, True
    return {'src': 'stem-requirements', 'text': P['req_rubric'], 'note': 'the task requirements printed in the stem (the book prints no sample or checklist)'}, True


def one(arg):
    s, d = arg
    pas = kv.passages(s); zh = kv.SUBJECT_ZH[s]
    q = kv.item_text(d, pas)[:7000]; imgs = kv.figure_parts(s, d, pas, cap=3)
    rub, gen = rubric_of(s, d)
    res = {'id': d['id'], 'subject': s, 'rubric': rub, 'generic': gen, 'tries': [], 'ts': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}
    for w, m in ((A, B), (B, A)):
        a = kv.chat(w, imgs + [{"type": "text", "text": P['write'].format(zh=zh, rubric=rub['text'][:3000], q=q)}], timeout=900, tries=3)
        if a.get('error') or not a.get('answer'):
            res['tries'].append({'writer': w, 'error': str(a)[:200]}); continue
        g = kv.chat(m, imgs + [{"type": "text", "text": P['mark'].format(zh=zh, rubric=rub['text'][:3000], q=q, a=str(a['answer'])[:5000])}], timeout=900, tries=3)
        t = {'writer': w, 'marker': m, 'answer': str(a['answer']), 'top_band': g.get('top_band') is True,
             'score_note': g.get('score_note'), 'why': g.get('why')}
        res['tries'].append(t)
        if t['top_band']:
            break
    ok = [t for t in res['tries'] if t.get('top_band')]
    res['outcome'] = 'settled' if ok else ('error' if all('error' in t for t in res['tries']) else 'open')
    return res


def run():
    done = {r['id'] for r in jl(OUT) if r['outcome'] != 'error'}
    todo = [(s, d) for s, f, d in targets() if d['id'] not in done]
    print(f'{len(todo)} writing items; {A} writes / {B} marks, then swapped', flush=True)
    with ThreadPoolExecutor(int(os.environ.get('KB_WORKERS', '6'))) as ex, open(OUT, 'a', encoding='utf-8') as fh:
        for k, r in enumerate(ex.map(one, todo), 1):
            fh.write(json.dumps(r, ensure_ascii=False) + '\n'); fh.flush()
            print(f"{k}/{len(todo)} {r['outcome']:8} {r['id']}", flush=True)


def apply():
    last = {}
    for r in jl(OUT):
        if r['outcome'] != 'error' or r['id'] not in last:
            last[r['id']] = r
    tab = {}
    for f in sorted({f for _, f, _ in targets()}):
        rows = jl(f); dirty = False
        for d in rows:
            if d.get('review_kind') not in ('writing', 'writing-rubric') or d['id'] not in last:
                continue
            r = last[d['id']]; o = r['outcome']; tab[o] = tab.get(o, 0) + 1
            if r['generic'] and not d.get('rubric'):
                d['rubric'] = r['rubric']
            if o == 'settled':
                t = next(t for t in r['tries'] if t.get('top_band'))
                d['model_answer'] = {'writer': t['writer'], 'marker': t['marker'], 'grade': t['score_note'], 'why': t['why'],
                                     'rubric_src': r['rubric']['src'], 'unofficial': True, 'ts': r['ts'], 'text': t['answer']}
                if d.get('answer_src') in ('official', 'book'):   # an official sample essay stays the answer; the model one is kept beside it
                    dirty = True; continue
                d['answer'] = t['answer']; d['answer_src'] = 'llm-checked'
                d['review_kind'] = 'writing-rubric'
                d['tags'] = [x for x in d.get('tags') or [] if x != 'needs_review']
                v = d.get('verify') or {}
                if v.get('status') in ('disagree', 'unanswerable', None):   # settled by rubric, not by two equal answers
                    d['verify'] = {'status': 'writing-rubric', 'models': [t['writer'], t['marker']], 'rubric': r['rubric']['src'],
                                   'grade': t['score_note'], 'prev': v}
                d['review_reason'] = (f"开放写作：没有唯一答案。范文由 {t['writer']} 撰写、{t['marker']} 按评分标准（{r['rubric']['src']}）判为最高档（{t['score_note']}），"
                                      "为非官方参考范文")
            elif o == 'open':
                g = '；'.join(f"{t.get('writer')} 写、{t.get('marker')} 评：{t.get('score_note') or t.get('error')}" for t in r['tries'])
                d['review_reason'] = (d.get('review_reason') or '开放写作') + f"；按评分标准（{r['rubric']['src']}）双模型互评未达最高档：{g}"[:400]
            dirty = True
        if dirty:
            Path(f).write_text(''.join(json.dumps(x, ensure_ascii=False) + '\n' for x in rows), encoding='utf-8')
    print(tab)


if __name__ == '__main__':
    {'run': run, 'apply': apply}[sys.argv[1]]()

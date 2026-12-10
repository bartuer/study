#!/usr/bin/env python3
"""Plan 17 Phase A: re-solve the review_kind=figure needs_review items WITH their figure.

    KB_DIR=<hskb> KD_WORK=<scratch> python3 bin/kb_figure_rerun.py run      # -> KD_WORK/fig_rerun.jsonl (resumable)
    KB_DIR=<hskb> KD_WORK=<scratch> python3 bin/kb_figure_rerun.py apply    # results -> items (idempotent)
    KB_DIR=<hskb> KD_WORK=<scratch> python3 bin/kb_figure_rerun.py spot N   # N random settled items, vision vs page

Why they were open (fix.archive/71): the two Phase F solvers said a figure / table / passage was missing.  Most were
solved text-only or with a half-cropped figure.  Per item, run:
  1. stem  -- an empty stem (passage sub-items whose question text never got split; not english blanks) is re-read:
              opus finds the printed number on the sibling pages, gpt-6.1-sol blind-checks it; only an exact one is used.
  2. images -- the item's crops (kb_verify.figure_parts) + the source pdf pages p-1..p+1 rendered at 150 dpi (the
              question, its figure and a shared stem printed one page earlier) + inline mathpix crops of the json
              sources (fetched once into raw/<dir>/mathpix/, added to figures).
  3. solve -- kb_verify's pair (claude-opus-5-5 + gemini-4-neon), same prompt as kb_verify.solve; the solvers never
              see the key.
  4. settle (kb_verify rules) -- key: either solver matches it (kv.same) -> verified, else key-differs (Phase B).
              no key: A == B (kv.same, then JUDGE2 rejudge) -> verified, answer = A; else no-key (Phase C).
              A solver that still says it cannot see / determine -> stays figure, with the solvers' notes as reason.
              An item that needs audio / video (kv.needs_av) and has no key -> review_kind listening (parked, as in
              Phase F): agreeing on a recording neither model heard is not a check.
"""
import base64, glob, hashlib, json, os, random, re, subprocess, sys, tempfile, time, urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import kb_verify as kv  # noqa: E402
import kb_split as ks  # noqa: E402
import kb_ocr_rerun as kor  # noqa: E402

KB = Path(os.environ.get('KB_DIR') or Path(__file__).resolve().parents[1] / 'kb')
kv.KB = ks.KB = kor.KB = KB
W = Path(os.environ.get('KD_WORK', '/workspace/tmp'))
OUT = W / 'fig_rerun.jsonl'
SUBJ = ['math', 'physics', 'chemtry', 'biology', 'chinese', 'english']
MATHPIX = re.compile(r'!\[[^\]]*\]\((https://cdn\.mathpix\.com/[^)]+)\)')
REASON = {
    'figure': '附图与原页图片后由 Opus、Neon 重做，仍有模型称缺少解题所需的图或原文：{note}',
    'key-differs': '附图与原页图片后由 Opus、Neon 重做，两个模型都与官方答案不一致；保留并显示官方答案',
    'listening': '听力 / 视频题：题库没有音频或视频，模型只能猜测，显示的答案未经核对（附图与原页图片后由 Opus、Neon 重做过）',
    'no-key': '附图与原页图片后由 Opus、Neon 重做，没有官方答案且两个模型答案不一致；显示的是其中一个模型的答案，未经核对',
}


# MEASURED 12-10 (opus page map, printed page labels): the source pdf lacks the pages these questions are printed on
SOURCE_MISSING = {
    'chinese.hd-em.2017.q': '原卷 PDF 缺页：印刷页码为 1、2、4、6、7、8、9、10，第 3、5 页不在文件中；第 9—14 题的题干与选项印在缺失页上，题库只有文言文材料，无法作答。显示的是官方答案。',
    'chinese.xc-em.2021.q21.': '原卷 PDF 缺页：印刷页码 12 之后直接是答案页 15，第 13、14 页不在文件中；第 21 题的后续材料与设问印在缺失页上，无法作答。显示的是官方答案。',
}


# MEASURED 12-10: stem slips seen on the page by 3 models (both solvers' notes + the spot checker) -> fixed from source
STEM_FIX = {'chemtry.bjgk.2025.q13': ('C_4H_6O_3', 'C_6H_6O_3')}


# MEASURED 12-10 spot check (gpt-6.1-sol vs the page) -> each re-read from the source before it was changed (fa/83 addendum)
ANSWER_FIX = {
    # key transcription slip: opus + gpt-6.1-sol read 'small-intestine epithelium' on the key page (p15); OCR dropped a stroke
    'biology.hd-ym.2017.q31.1': dict(answer='有丝；小肠上皮；非特异性', answer_fix='OCR slip 小肠上支 -> 小肠上皮, key page p15 re-read by claude-opus-5-5 + gpt-6.1-sol'),
    # the key's structures were images lost by OCR (stored '+2NaOH +2 NaBr+2 H2O'); key pages 25-28 re-read by 2 models
    'chemtry.xc-em.2017.q8.6': dict(answer='1,2-二溴环戊烷 + 2NaOH →（醇，△）1,3-环戊二烯 + 2NaBr + 2H₂O',
                                    answer_fix='structure images lost in OCR; key pages 25-28 re-read by claude-opus-5-5 + gpt-6.1-sol'),
    # both solvers swapped blanks 2/3; two published courseware keys (21cnjy 11152770, zxxk 42782708) give brilliant, solid
    'english.tb-pep-xb2.u1.words.3': dict(answer='microscope；brilliant；solid；contradictory；theory；findings；astronomer；gifted',
                                          answer_src='web-key', official_key_src=['https://zy.21cnjy.com/11152770', 'https://www.zxxk.com/soft/42782708.html'],
                                          answer_fix='opus + neon swapped blanks 2/3 (solid / brilliant); 2 published keys + gpt-6.1-sol agree'),
}
# item 1 'higher energy after fresh food' is S (opus, neon) or B (gpt-6.1-sol: Mei Lin feels tired on less healthy food)
CONTESTED = {'english.tb-pep-xb2.u3.reading.2': '附图与原页图片后由 Opus、Neon 重做，两者一致；但抽查模型认为第 1 小题应为 B（Mei Lin 吃不健康食物会疲倦），教材无答案，存疑'}


def needs_av(it, rows=()):
    """kv.needs_av, minus a reading task whose text merely says 'watched' (MEASURED: literaturespot 'Read the extract');
    plus a sub-item (x.7.2) whose exercise's first sub-item (x.7.1) says Listen (MEASURED: spot check 12-10, workbook.7.2/.7.4)"""
    def av(d):
        return kv.needs_av(d) and not re.match(r'\s*Read the (extract|text)', d.get('stem') or '')
    m = re.match(r'(.+)\.\d+$', it['id'])
    return av(it) or bool(m) and any(av(d) for d in rows if d['id'] == m.group(1) + '.1')


def jl(f):
    return [json.loads(l) for l in open(f, encoding='utf-8') if l.strip()] if os.path.exists(f) else []


def population():
    for s in SUBJ:
        src = {r['id']: r for r in jl(KB / s / 'sources.jsonl')}
        for f in sorted(glob.glob(f'{KB}/{s}/items/*.jsonl')):
            for it in jl(f):
                if it.get('review_kind') == 'figure' and 'needs_review' in (it.get('tags') or []):
                    yield s, it, src.get(it['source'], {})


def jpg(pdf, p, dpi=150):
    with tempfile.TemporaryDirectory(prefix='kbfig.') as d:
        subprocess.run(['pdftoppm', '-f', str(p), '-l', str(p), '-r', str(dpi), '-jpeg', '-singlefile', str(pdf),
                        f'{d}/p'], check=True, capture_output=True)
        return Path(f'{d}/p.jpg').read_bytes()


def part(b, mime='image/jpeg'):
    return {'type': 'image_url', 'image_url': {'url': f'data:{mime};base64,' + base64.b64encode(b).decode()}}


def mathpix(s, it, src):
    """inline mathpix crops in the stem -> local files under raw/<dir>/mathpix/ (relative paths)"""
    out = []
    for u in MATHPIX.findall(it.get('stem') or ''):
        rel = Path(src.get('path', f"raw/{it['source']}/x")).parent / 'mathpix' / (hashlib.sha1(u.encode()).hexdigest()[:16] + '.jpg')
        f = KB / s / rel
        if not f.exists():
            f.parent.mkdir(parents=True, exist_ok=True)
            with urllib.request.urlopen(u, timeout=60) as r:
                f.write_bytes(r.read())
        out.append(str(rel))
    return out


def pages_for(s, it, src):
    pdf = KB / s / src.get('path', '')
    if not str(pdf).endswith('.pdf') or not pdf.is_file():
        return None, []
    n = kor.npages(pdf)
    p = it.get('page')
    if not p:
        w = kor.windows(s, it, n)
        return pdf, (w[0] if w else [])
    return pdf, [q for q in (p - 1, p, p + 1) if 1 <= q <= n]


REREAD_PROMPT = """These are consecutive pages {pages} of a Chinese exam paper.  Find printed question number {num}{sub}
and copy it exactly as printed: its own question sentence (for a sub-question only that part) and its own choices
(A. ... D.), not the shared reading passage above it.  Return JSON {{"found": true|false, "page_offset": <0-based index
of the image where the question sentence is>, "stem": "...", "choices": ["A. ...", ...]}}."""


def reread(s, it, src):
    """empty stem (the split kept the passage but not the question): locate the printed number on the sibling pages,
    opus copies it, gpt-6.1-sol blind-checks it on the page (kb_split.BLIND_PROMPT); only an exact check is used"""
    pdf = KB / s / src['path']; n = kor.npages(pdf)
    m = re.search(r'\.q(\d+)(?:\.(\d+))?$', it['id'])
    if not m:
        return {'outcome': 'open', 'why': 'no printed number in id'}
    rows = jl(KB / s / 'items' / f"{it['source']}.jsonl")
    i = next(k for k, r in enumerate(rows) if r['id'] == it['id'])
    near = [rows[j]['page'] for d in range(1, 10) for j in (i - d, i + d) if 0 <= j < len(rows) and rows[j].get('page')][:2]
    pages = sorted({q for p in near for q in (p, p + 1) if 1 <= q <= n})[:4] or list(range(1, min(n, 4) + 1))
    c = [part(jpg(pdf, p, 120)) for p in pages]
    c.append({'type': 'text', 'text': REREAD_PROMPT.format(pages=pages, num=m.group(1), sub=f" sub-question ({m.group(2)})" if m.group(2) else '')})
    fx = kv.chat('claude-opus-5-5', c, timeout=900, tries=3)
    if not fx.get('found') or not fx.get('stem'):
        return {'outcome': 'open', 'pages': pages, 'why': 'not found'}
    page = pages[min(max(int(fx.get('page_offset') or 0), 0), len(pages) - 1)]
    rec = {'stem': fx['stem'], **({'choices': fx['choices']} if fx.get('choices') else {})}
    ok, pr = kor.check('gpt-6.1-sol', pdf, rec, page, n)
    return {'outcome': 'reread' if ok else 'open', 'page': page, 'rec': rec, 'checker': 'gpt-6.1-sol', 'exact': ok, 'problems': pr}


def lenient(txt):
    """kv.first_json, then again with lone backslashes doubled (MEASURED: opus writes raw LaTeX \\dfrac in JSON strings)"""
    try:
        return kv.first_json(txt)
    except ValueError:
        return kv.first_json(re.sub(r'(?<!\\)\\(?![\\"/nrtu])', r'\\\\', txt))


def ask(m, figs, txt):
    """solve call; an empty reply (MEASURED: 8 images -> content None) retries with the page images only"""
    for imgs in (figs, figs[-3:]):
        t = kv.chat(m, (imgs + [{'type': 'text', 'text': txt}]) if imgs else txt, js=False, timeout=900, tries=3)
        if isinstance(t, str) and t.strip():
            try:
                return lenient(t)
            except ValueError as e:
                err = str(e)
        else:
            err = str(t)[:200]
    return {'error': err}


def one(arg):
    s, it, src = arg
    res = {'id': it['id'], 'subject': s, 'ts': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}
    try:
        it = dict(it)
        if len(re.sub(r'\s', '', it.get('stem') or '')) < 6 and str(src.get('path', '')).endswith('.pdf') \
                and s != 'english':   # english passage blanks keep an empty stem by design
            d = reread(s, it, src)
            res['reread'] = d
            if d['outcome'] == 'reread':
                it.update({k: v for k, v in d['rec'].items() if v}); it['page'] = d['page']
        mp = mathpix(s, it, src)
        if mp:
            it['figures'] = list(dict.fromkeys(list(it.get('figures') or []) + mp)); res['mathpix'] = mp
        pas = kv.passages(s)
        figs = kv.figure_parts(s, it, pas)
        pdf, pages = pages_for(s, it, src)
        figs += [part(jpg(pdf, p)) for p in pages]
        res['pages'] = pages; res['n_images'] = len(figs)
        q = kv.item_text(it, pas)
        sol = {}
        for m, meth in ((kv.SOLVER_A, 'A'), (kv.SOLVER_B, 'B')):
            txt = kv.SOLVE_PROMPT.format(zh=kv.SUBJECT_ZH[s], subject=s, method=kv.METHOD[meth], q=q)
            r = ask(m, figs, txt)
            if r.get('error'):
                raise RuntimeError(f"{m}: {r['error']}")
            sol[m] = {k: r.get(k) for k in ('answer', 'solution', 'method', 'confidence', 'note')}
        a, b = (str(sol[m].get('answer') or '') for m in (kv.SOLVER_A, kv.SOLVER_B))
        official = it.get('answer') if it.get('answer_src') in ('official', 'book') and it.get('answer') not in (None, '', 'pending') else None
        notes = ' '.join(str(sol[m].get('note') or '') for m in sol) + ' ' + a + ' ' + b
        cannot = [m for m in sol if kv.NOANS.search(str(sol[m].get('answer') or '')) or not str(sol[m].get('answer') or '').strip()]
        if official:
            agree = [bool(x) and not kv.NOANS.search(x) and kv.same(it, x, official, pas) for x in (a, b)]
            out = 'verified' if any(agree) else ('figure' if cannot else 'key-differs')
        else:
            agree = [False, False]
            if cannot:
                out = 'figure'
            elif kv.same(it, a, b, pas):
                out, agree = 'verified', [True, True]
            else:
                j = kv.chat(kv.JUDGE2, kv.REJUDGE_PROMPT.format(subject=s, q=q[:6000], a=a, b=b))
                res['judge2'] = {'model': kv.JUDGE2, 'same': bool(j.get('same')), 'why': j.get('why', '')}
                out = 'verified' if j.get('same') else 'no-key'
                agree = [out == 'verified'] * 2
        res.update(outcome=out, official=official, agree=agree, sol=sol, cannot=cannot, it=it)
    except Exception as e:  # noqa: BLE001 -- not a verdict; a re-run retries the item
        res.update(outcome='error', error=f'{type(e).__name__}: {str(e)[:300]}')
    return res


def run():
    done = {r['id'] for r in jl(OUT) if r['outcome'] != 'error'}
    todo = [t for t in population() if t[1]['id'] not in done]
    only = os.environ.get('KB_FIG_ONLY')
    if only:
        todo = [t for t in todo if t[1]['id'] in only.split(',')]
    todo = todo[:int(os.environ.get('KB_FIG_LIMIT', '0')) or None]
    print(f'figure rerun: {len(todo)} items ({kv.SOLVER_A} + {kv.SOLVER_B}, judge {kv.JUDGE}, judge2 {kv.JUDGE2})', flush=True)
    with ThreadPoolExecutor(int(os.environ.get('KB_FIG_W', '6'))) as ex, open(OUT, 'a', encoding='utf-8') as fh:
        for k, r in enumerate(ex.map(one, todo), 1):
            fh.write(json.dumps(r, ensure_ascii=False) + '\n'); fh.flush()
            print(f"{k}/{len(todo)} {r['outcome']:11} {r['id']} {r.get('error', '')}", flush=True)


def latest():
    last = {}
    for r in jl(OUT):
        if r['outcome'] != 'error' or r['id'] not in last:
            last[r['id']] = r
    return last


def apply():
    last = latest()
    from collections import Counter
    tab = Counter()
    now = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
    for s in SUBJ:
        bf = KB / s / 'blind.jsonl'
        blind = jl(bf); bdirty = False
        for f in sorted(glob.glob(f'{KB}/{s}/items/*.jsonl')):
            rows, dirty = jl(f), False
            for d in rows:
                r = last.get(d['id'])
                if not r or d.get('review_kind') != 'figure' or 'needs_review' not in d.get('tags', []):
                    continue
                if r['outcome'] == 'error':   # MEASURED: opus answers content=null for one biology item, even text-only
                    if 'figure_rerun' not in d:
                        d['figure_rerun'] = {'ts': r['ts'], 'outcome': 'error', 'error': r['error'][:200]}
                        d['review_reason'] = '附图与原页图片后重做时，Opus 多次返回空回复（纯文字提问也一样），未能重做；' + (d.get('review_reason') or '')
                        dirty = True; tab[(s, 'figure')] += 1
                    continue
                dirty = True; out = r['outcome']
                if needs_av(d, rows) and not r['official']:
                    out = 'listening'   # two models agreeing on audio they never heard is not a check (Phase F rule)
                tab[(s, out)] += 1
                new = r['it']   # carry over only what this run changed: a checked re-read, fetched mathpix crops
                keys = (('stem', 'choices', 'page') if (r.get('reread') or {}).get('outcome') == 'reread' else ()) + \
                    (('figures',) if r.get('mathpix') else ())
                for k in keys:
                    if new.get(k) and new.get(k) != d.get(k):
                        d.setdefault('figure_rerun_prev', {})[k] = d.get(k); d[k] = new[k]
                if d['id'] in STEM_FIX and STEM_FIX[d['id']][0] in d['stem']:
                    d.setdefault('figure_rerun_prev', {})['stem'] = d['stem']
                    d['stem'] = d['stem'].replace(*STEM_FIX[d['id']])
                A, B = kv.SOLVER_A, kv.SOLVER_B
                keep = [x for x in d.get('solutions') or [] if x.get('src') in ('official', 'book')]
                for (m, sl), ag in zip(((A, r['sol'][A]), (B, r['sol'][B])), r['agree']):
                    if sl.get('solution') and (ag or out != 'verified'):
                        keep.append({'src': 'llm-checked', 'model': m, 'method': sl.get('method') or '', 'text': sl['solution'],
                                     'answer': sl.get('answer', ''), 'agrees': bool(ag)})
                d['solutions'] = keep
                if not r['official']:
                    d['answer'] = r['sol'][A].get('answer') or r['sol'][B].get('answer') or 'pending'
                    d['answer_src'] = 'llm-checked'
                st = {'verified': 'verified', 'key-differs': 'official-only', 'no-key': 'disagree', 'listening': 'unanswerable',
                      'figure': 'official-only' if r['official'] else 'unanswerable'}[out]
                d['verify'] = {'status': st, 'agree': sum(r['agree']), 'models': [A, B], 'judge': kv.JUDGE,
                               'with': 'figure+page', 'pages': r.get('pages'), **({'judge2': r['judge2']} if r.get('judge2') else {})}
                d['figure_rerun'] = {'ts': r['ts'], 'outcome': out, 'pages': r.get('pages'), 'images': r.get('n_images'),
                                     **({'reread': r['reread']['outcome']} if r.get('reread') else {})}
                rr = r.get('reread') or {}
                if rr.get('outcome') == 'reread':   # the checked re-read is the blind verdict now (kb_ocr_rerun.apply)
                    for row in [x for x in blind if x['id'] == d['id']]:
                        row.update({'exact': True, 'page': d.get('page'), 'problems': [],
                                    'reread': {'outcome': 'figure-reread', 'checker': rr.get('checker'), 'ts': now}})
                        bdirty = True
                b = next((x for x in blind if x['id'] == d['id']), None)
                if out == 'verified' and b and not b.get('exact'):
                    out = 'ocr'   # the answer is settled but the stem is still not found on its page: the OCR flag stays
                    tab[(s, 'verified')] -= 1; tab[(s, 'ocr')] += 1
                    d['verify']['status'] = 'verified'
                    d['review_kind'] = 'ocr'
                    d['review_reason'] = '附图与原页图片后由 Opus、Neon 重做，答案一致；但题干与原页比对仍未通过：' + '；'.join(b.get('problems') or [])[:200]
                    d.pop('review', None)
                elif out == 'verified':
                    d['tags'] = [t for t in d['tags'] if t not in ('needs_review', 'unanswerable')]
                    d['review_kind'] = 'figure-settled'
                    d['review_reason'] = '附图与原页图片后由 Opus、Neon 重做，' + ('至少一个模型与官方答案一致' if r['official'] else '两个模型答案一致')
                    d.pop('review', None)
                else:
                    d['review_kind'] = out
                    note = '；'.join(str(r['sol'][m].get('note') or r['sol'][m].get('answer') or '')[:160] for m in r['cannot']) if out == 'figure' else ''
                    d['review_reason'] = REASON[out].format(note=note)
                    miss = next((v for k, v in SOURCE_MISSING.items() if d['id'].startswith(k)), None)
                    if out == 'figure' and miss:
                        d['review_reason'] = miss; d['figure_rerun']['source_missing'] = True
                    d['review'] = {'official': r['official'], 'answers': {m: r['sol'][m].get('answer') for m in (A, B)},
                                   'notes': {m: r['sol'][m].get('note') for m in (A, B) if r['sol'][m].get('note')}}
            if dirty:
                Path(f).write_text(''.join(json.dumps(x, ensure_ascii=False) + '\n' for x in rows), encoding='utf-8')
        if bdirty:
            bf.write_text(''.join(json.dumps(x, ensure_ascii=False) + '\n' for x in blind), encoding='utf-8')
    for s in SUBJ:   # spot-check fixes on items this run already settled (idempotent)
        for f in sorted(glob.glob(f'{KB}/{s}/items/*.jsonl')):
            rows, dirty = jl(f), False
            for d in rows:
                if d['id'] in ANSWER_FIX and any(d.get(k) != v for k, v in ANSWER_FIX[d['id']].items()):
                    d.update(ANSWER_FIX[d['id']]); dirty = True
                if d['id'] in CONTESTED and d.get('review_kind') == 'figure-settled':
                    d['tags'].append('needs_review'); d['review_kind'] = 'no-key'; d['review_reason'] = CONTESTED[d['id']]
                    d['verify']['status'] = 'disagree'; dirty = True; tab[(s, 'verified')] -= 1; tab[(s, 'no-key')] += 1
            if dirty:
                Path(f).write_text(''.join(json.dumps(x, ensure_ascii=False) + '\n' for x in rows), encoding='utf-8')
    print('subject  verified key-differs no-key figure listening ocr')
    for s in SUBJ:
        print(f"{s:8} {tab[(s, 'verified')]:8} {tab[(s, 'key-differs')]:11} {tab[(s, 'no-key')]:6} {tab[(s, 'figure')]:6} {tab[(s, 'listening')]:9} {tab[(s, 'ocr')]:3}")
    print('ALL     ', *(sum(v for (x, o), v in tab.items() if o == k) for k in ('verified', 'key-differs', 'no-key', 'figure', 'listening', 'ocr')))


SPOT_PROMPT = """You audit one question-bank record against the original page image(s).  (1) Is the record's stem /
choices the question printed on these pages, with the figure it needs present on the pages?  (2) Solve the question
yourself from the page and say whether the record's answer is correct.  Reply JSON {{"same_question": true|false,
"answer_ok": true|false, "why": "<one line>"}}.
=== RECORD ===
{rec}
"""


def spot(n):
    last = latest()
    settled = {d['id'] for s in SUBJ for f in glob.glob(f'{KB}/{s}/items/*.jsonl') for d in jl(f) if d.get('review_kind') == 'figure-settled'}
    ok = [r for r in last.values() if r['id'] in settled and r.get('pages')]   # what apply actually settled
    random.Random(17).shuffle(ok)
    srcs = {s: {r['id']: r for r in jl(KB / s / 'sources.jsonl')} for s in SUBJ}
    rows = []
    for r in ok[:n]:
        s, it = r['subject'], r['it']
        pdf = KB / s / srcs[s][it['source']]['path']
        ans = r['official'] or r['sol'][kv.SOLVER_A].get('answer')
        rec = {'id': it['id'], 'stem': it.get('stem'), 'choices': it.get('choices'), 'answer': ans}
        c = [part(jpg(pdf, p)) for p in r['pages']] + [{'type': 'text', 'text': SPOT_PROMPT.format(rec=json.dumps(rec, ensure_ascii=False))}]
        v = kv.chat('gpt-6.1-sol', c, timeout=900, tries=3)
        rows.append({'id': it['id'], 'pages': r['pages'], 'answer': ans, **{k: v.get(k) for k in ('same_question', 'answer_ok', 'why', 'error')}})
        print(json.dumps(rows[-1], ensure_ascii=False), flush=True)
    (W / 'fig_spot.jsonl').write_text(''.join(json.dumps(x, ensure_ascii=False) + '\n' for x in rows), encoding='utf-8')
    print(f"spot: {sum(bool(x.get('same_question')) for x in rows)}/{len(rows)} same question, "
          f"{sum(bool(x.get('answer_ok')) for x in rows)}/{len(rows)} answer ok")


if __name__ == '__main__':
    a = sys.argv[1:]
    if not a or a[0] not in ('run', 'apply', 'spot'):
        sys.exit(__doc__)
    {'run': run, 'apply': apply}.get(a[0], lambda: spot(int(a[1]) if len(a) > 1 else 10))()

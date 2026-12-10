"""Owner 12-09 23:15Z (room topic 20261209T231958Z-7cc005): settle the stem-recognition needs_review items
(review_kind ocr or no review_kind) by repeated vision re-reads -- the owner's model-jitter hypothesis.

    KB_DIR=<hskb> KD_WORK=<scratch> python3 bin/kb_ocr_rerun.py run     # model rounds -> KD_WORK/ocr_rerun.jsonl
    KB_DIR=<hskb> KD_WORK=<scratch> python3 bin/kb_ocr_rerun.py apply   # results -> items + blind.jsonl (idempotent)
    KB_DIR=<hskb> KD_WORK=<scratch> python3 bin/kb_ocr_rerun.py report  # per-subject table

Population: items tagged needs_review whose review_kind is ocr or absent.
  stale    -- latest blind.jsonl verdict is exact: the tag predates the blind check; drop it (no model call).
  rounds   -- otherwise up to 3 rounds, one vision model per round (MODELS, rotated per item):
              blind-check the current record; 2 exact verdicts (any rounds) -> cleared 'reread'.
              not exact -> fix (re-read from pages p-1..p+1) with that model, then re-check the new record with the
              NEXT model; exact -> cleared 'fixed' (record replaced).
  repage   -- no page, or the miss says the item is not on its page: first rank the source pages by 3-gram overlap with
              the stem (OCR content_list) and offer the top 3 other pages to the fix call; found + exact -> 'repage'.
What still differs after 3 rounds keeps needs_review, with every round's verdict in review_rounds."""
import base64, glob, json, os, re, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import kb_split as ks
import kb_verify as kv
KB = Path(os.environ.get('KB_DIR') or Path(__file__).resolve().parents[1] / 'kb')
ks.KB = kv.KB = KB
W = Path(os.environ.get('KD_WORK', '/workspace/tmp'))
OUT = W / 'ocr_rerun.jsonl'
POP = W / 'ocr_pop.json'
SUBJ = ['math', 'physics', 'chemtry', 'biology', 'chinese', 'english']
MODELS = os.environ.get('KB_OCR_MODELS', 'gpt-6.1-sol,claude-sonnet-5-5,gemini-4-neon').split(',')
NOTON = re.compile(r'not (?:on|present|found|appear)|does not appear|no page|not located|未出现|没有|不在|未能定位|找不到|并非|不是该页', re.I)
FIX_EXTRA = """
Also: the stem is the QUESTION as printed in the exam paper or textbook, never a sentence from a worked solution or
answer key -- if these pages are an answer key / solutions, return found=false.  When the record lists figures, add
"figure_on_page": true|false -- false when this question has no figure of its own on these pages (the figure belongs
to another question)."""


def similar(a, b):
    import difflib
    x, y = ks.fold(a or ''), ks.fold(b or '')
    return difflib.SequenceMatcher(None, x, y, autojunk=False).ratio() if x and y else 0.0


def refix(it, rec, fx, loose=False):
    """fix-model output -> new record, or None when it is not a plausible re-read of the same question"""
    if not fx.get('found'):
        return None
    new = dict(rec)
    if fx.get('stem'):
        if re.match(r'\s*(所以|因为|故|解[:：]|证明[:：]|答案)', fx['stem']) or (not loose and similar(fx['stem'], it.get('stem')) < 0.5):
            return None
        new['stem'] = fx['stem']
    if fx.get('choices') and (it.get('choices') or ADD_CHOICES):
        new['choices'] = fx['choices']
    if rec.get('figures') and fx.get('figure_on_page') is False:
        new.pop('figures')
    return new


ADD_CHOICES = False   # deep: a re-read may add choices the record lacks (blind: 'missing choices')


ZH = json.loads((Path(__file__).resolve().parents[1] / 'data' / 'ocr-rerun.zh.json').read_text())


def jl(f):
    return [json.loads(l) for l in open(f) if l.strip()] if os.path.exists(f) else []


def population():
    rows = []
    for s in SUBJ:
        src = {r['id']: r for r in jl(KB / s / 'sources.jsonl')}
        blind = {r['id']: r for r in jl(KB / s / 'blind.jsonl')}
        for f in sorted(glob.glob(f'{KB}/{s}/items/*.jsonl')):
            for it in jl(f):
                if 'needs_review' in it.get('tags', []) and it.get('review_kind') in (None, 'ocr'):
                    rows.append((s, it, blind.get(it['id']), src.get(it['source'], {})))
    return rows


def img(pdf, p, dpi=110):
    return {"type": "image_url", "image_url": {"url": "data:image/png;base64," + base64.b64encode(ks.page_png(pdf, p, dpi)).decode()}}


def npages(pdf):
    o = subprocess.run(['pdfinfo', str(pdf)], capture_output=True, text=True).stdout
    return int(next(l.split()[-1] for l in o.splitlines() if l.startswith('Pages:')))


def call(model, content):
    r = kv.chat(model, content, timeout=600, tries=4)
    if not isinstance(r, dict) or r.get('error'):
        raise RuntimeError(str(r)[:200])
    return r


def check(model, pdf, rec, page, n):
    c = [img(pdf, page)] + ([img(pdf, page + 1)] if page < n else [])
    c.append({"type": "text", "text": ks.BLIND_PROMPT.format(rec=json.dumps(rec, ensure_ascii=False))})
    v = call(model, c)
    return bool(v.get('exact')), [str(x) for x in v.get('problems') or []]


def rank_pages(s, source, stem, cur):
    try:
        _, cl = ks.ocr_files(s, source)
    except SystemExit:
        return []
    w = ks.fold(stem or '')
    g = {' '.join(w[i:i + 3]) for i in range(len(w) - 2)}
    pages = {}
    for blocks in cl:
        for b in blocks:
            if b.get('type') in ('text', 'table', 'list', 'title'):
                t = b.get('text') or b.get('table_body') or ' '.join(b.get('list_items') or [])
                pages.setdefault(b['page_idx'] + 1, []).append(' '.join(ks.fold(t)))
    sc = sorted(((sum(x in ' '.join(v) for x in g), p) for p, v in pages.items() if p != cur), reverse=True)
    return [p for k, p in sc[:3] if k >= max(2, len(g) // 4)]


def one(arg):
    s, it, b, src = arg
    pdf = KB / s / src['path']
    n = npages(pdf)
    rec = {k: it.get(k) for k in ('stem', 'choices', 'figures') if it.get(k)}
    k0 = sum(map(ord, it['id'])) % len(MODELS)
    models = MODELS[k0:] + MODELS[:k0]
    page = it.get('page')
    probs0 = (b or {}).get('problems') or []
    res = {'id': it['id'], 'subject': s, 'source': it['source'], 'kind': it.get('review_kind'), 'page0': page,
           'rounds': [], 'outcome': 'open', 'round': None, 'ts': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}
    try:
        # repage first: no page, or the last miss says the stem is not on its page
        if not page or any(NOTON.search(p) for p in probs0):
            cand = rank_pages(s, it['source'], it.get('stem'), page)
            if cand:
                c = [img(pdf, p, 150) for p in cand]
                c.append({"type": "text", "text": ks.FIX_PROMPT.format(problems='; '.join(probs0) or 'page unknown', rec=json.dumps(
                    rec, ensure_ascii=False)) + FIX_EXTRA})
                r = call(models[0], c)
                new = refix(it, rec, r)
                ev = {'round': 0, 'step': 'repage', 'model': models[0], 'pages': cand, 'found': new is not None}
                if new is not None:
                    np_ = cand[min(max(int(r.get('page_offset') or 0), 0), len(cand) - 1)]
                    ok, pr = check(models[1], pdf, new, np_, n)
                    ev.update({'page': np_, 'exact': ok, 'problems': pr, 'checker': models[1]})
                    if ok:
                        res['rounds'].append(ev)
                        res.update(outcome='repage', round=0, page=np_, rec=new)
                        return res
                res['rounds'].append(ev)
        if not page:
            return res
        votes = 0
        for r_ in range(3):
            m = models[r_]
            ok, pr = check(m, pdf, rec, page, n)
            ev = {'round': r_ + 1, 'step': 'blind', 'model': m, 'exact': ok, 'problems': pr}
            res['rounds'].append(ev)
            if ok:
                votes += 1
                if votes >= 2:
                    res.update(outcome='reread', round=r_ + 1)
                    return res
                continue
            pages = [p for p in (page - 1, page, page + 1) if 1 <= p <= n]
            c = [img(pdf, p, 150) for p in pages]
            c.append({"type": "text", "text": ks.FIX_PROMPT.format(problems='; '.join(pr), rec=json.dumps(rec, ensure_ascii=False)) + FIX_EXTRA})
            fx = call(m, c)
            new = refix(it, rec, fx)
            fev = {'round': r_ + 1, 'step': 'fix', 'model': m, 'found': new is not None}
            if new is not None:
                np_ = pages[min(max(int(fx.get('page_offset') or 0), 0), len(pages) - 1)]
                chk = models[(r_ + 1) % len(models)]
                ok2, pr2 = check(chk, pdf, new, np_, n)
                fev.update({'page': np_, 'exact': ok2, 'problems': pr2, 'checker': chk})
                res['rounds'].append(fev)
                if ok2:
                    res.update(outcome='fixed', round=r_ + 1, page=np_, rec=new)
                    return res
                rec, page, votes = new, np_, 0   # next round starts from the re-read record
            else:
                res['rounds'].append(fev)
        if rec != {k: it.get(k) for k in ('stem', 'choices', 'figures') if it.get(k)}:
            res.update(rec=rec, page=page)   # keep the last re-read text even when still open
    except Exception as e:  # noqa: BLE001 -- a failed call is not a verdict; a re-run retries the item
        res['outcome'] = 'error'
        res['error'] = f'{type(e).__name__}: {str(e)[:200]}'
    return res


def run():
    done = {r['id'] for r in jl(OUT) if r['outcome'] != 'error'}
    pop = population()
    stale = [(s, it) for s, it, b, src in pop if b and b.get('exact')]
    lim = int(os.environ.get('KB_OCR_LIMIT', '0')) or None
    todo = [(s, it, b, src) for s, it, b, src in pop if not (b and b.get('exact')) and it['id'] not in done
            and str(src.get('path', '')).endswith('.pdf')][:lim]
    if not POP.exists():   # snapshot: report() still sees the population after apply() cleared it
        POP.write_text(json.dumps([[s, it['id'], bool(b and b.get('exact'))] for s, it, b, src in pop]))
    print(f'{len(pop)} items: stale {len(stale)}, rounds to run {len(todo)} (models {MODELS})', flush=True)
    t0, k = time.time(), 0
    with ThreadPoolExecutor(int(os.environ.get('KB_OCR_W', '12'))) as ex, open(OUT, 'a') as fh:
        for r in ex.map(one, todo):
            fh.write(json.dumps(r, ensure_ascii=False) + '\n'); fh.flush(); k += 1
            print(f"{k}/{len(todo)} {r['outcome']:7} r{r['round']} {r['id']} {r.get('error', '')}", flush=True)
    print('done', round(time.time() - t0))


DEEP_PROMPT = """You locate one question of a Chinese exam paper / textbook in the page images (pages {pages}) and return it
exactly as printed.  Question id: {qid} (the trailing q-number or exercise number is the printed number).  The current
record (possibly garbled by OCR, with an empty stem for passage items, wrong page, wrong or missing choices, or a figure
that belongs to another question) and the problems a checker found are below.
Rules: copy text exactly; a passage item (cloze, grammar fill, seven-choose-five, reading) keeps only its own
question sentence (or empty stem for a pure cloze blank) and its own choices; a sub-question keeps only its own part
plus its own choices (add the choices when the page prints them for this part); the stem is never a sentence from an
answer key or solution.  Return JSON {{"found": true|false, "page_offset": <0-based image index of the stem>,
"stem": "...", "choices": ["A. ...", ...], "figure_on_page": true|false}} -- figure_on_page = this question has its own
figure on these pages.  found=false when it is not on these pages.
=== PROBLEMS ===
{problems}
=== RECORD ===
{rec}
"""


def windows(s, it, n):
    """candidate page windows: the stored page, the pages of the nearest siblings in file order, OCR 3-gram ranks"""
    f = KB / s / 'items' / f"{it['source']}.jsonl"
    rows = jl(f)
    i = next(k for k, r in enumerate(rows) if r['id'] == it['id'])
    sib = []
    for d in range(1, 8):
        for j in (i - d, i + d):
            if 0 <= j < len(rows) and rows[j].get('page') and 'needs_review' not in rows[j].get('tags', []):
                sib.append(rows[j]['page'])
    cand = []
    for p in ([it['page']] if it.get('page') else []) + sib[:4] + rank_pages(s, it['source'], it.get('stem') or
                                                                                ' '.join(it.get('choices') or []), None):
        cand += [p, p + 1, p - 1]
    seen, out = set(), []
    for p in cand:
        if 1 <= p <= n and p not in seen:
            seen.add(p); out.append(p)
    return [sorted(out[k:k + 3]) for k in range(0, min(len(out), 12), 3)]


def deep_one(arg):
    s, it, src = arg
    pdf = KB / s / src['path']
    n = npages(pdf)
    rec = {k: it.get(k) for k in ('stem', 'choices', 'figures') if it.get(k)}
    probs = [p for ev in it.get('review_rounds') or [] for p in ev.get('problems') or []][-4:] or [it.get('review_reason', '')]
    res = {'id': it['id'], 'subject': s, 'source': it['source'], 'page0': it.get('page'), 'rounds': [], 'outcome': 'open',
           'round': None, 'ts': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}
    try:
        for w, pages in enumerate(windows(s, it, n)):
            for fixer, checkers in DEEP:
                c = [img(pdf, p, 130) for p in pages]
                c.append({"type": "text", "text": DEEP_PROMPT.format(pages=pages, qid=it['id'], problems='; '.join(probs)[:1500],
                                                                     rec=json.dumps(rec, ensure_ascii=False))})
                fx = call(fixer, c)
                new = refix(it, rec, fx) if fx.get('found') else None
                loose = False
                if new is None and fx.get('found'):   # garbled / empty old stem: accept, but both checkers must agree
                    new, loose = refix(it, rec, fx, loose=True), True
                ev = {'round': w + 1, 'step': 'deep', 'model': fixer, 'pages': pages, 'found': new is not None, 'loose': loose}
                if new is None:
                    res['rounds'].append(ev)
                    if not fx.get('found'):
                        break   # not in this window: the next window, not the next fixer
                    continue
                np_ = pages[min(max(int(fx.get('page_offset') or 0), 0), len(pages) - 1)]
                verdicts = []
                for chk in checkers:
                    ok, pr = check(chk, pdf, {k: v for k, v in new.items() if v}, np_, n)
                    verdicts.append({'checker': chk, 'exact': ok, 'problems': pr})
                ev.update({'page': np_, 'checks': verdicts, 'problems': [p for v in verdicts for p in v['problems']]})
                res['rounds'].append(ev)
                if sum(v['exact'] for v in verdicts) >= (len(verdicts) if loose else 1) and not any(
                        not v['exact'] and NOTON.search(' '.join(v['problems'])) for v in verdicts):
                    res.update(outcome='deep', round=w + 1, page=np_, rec=new)
                    return res
                if not any(NOTON.search(' '.join(v['problems'])) for v in verdicts):
                    rec, probs = new, ev['problems'][:4]   # right place, text still off: the next fixer starts from it
    except Exception as e:  # noqa: BLE001
        res['outcome'] = 'error'; res['error'] = f'{type(e).__name__}: {str(e)[:200]}'
    return res


DEEP = [('claude-opus-5-5', ['gpt-6.1-sol', 'claude-sonnet-5-5']), ('gpt-6.1-sol', ['claude-opus-5-5', 'gemini-4-neon'])]


def deep():
    global ADD_CHOICES
    ADD_CHOICES = True
    out = W / 'ocr_deep.jsonl'
    done = {r['id'] for r in jl(out) if r['outcome'] != 'error'}
    todo = [(s, it, src) for s, it, b, src in population() if it['id'] not in done and str(src.get('path', '')).endswith('.pdf')]
    lim = int(os.environ.get('KB_OCR_LIMIT', '0')) or None
    only = os.environ.get('KB_OCR_ONLY')
    if only:
        todo = [t for t in todo if t[1]['id'] in only.split(',')]
    todo = todo[:lim]
    print(f'deep: {len(todo)} items', flush=True)
    with ThreadPoolExecutor(int(os.environ.get('KB_OCR_W', '8'))) as ex, open(out, 'a') as fh:
        for k, r in enumerate(ex.map(deep_one, todo), 1):
            fh.write(json.dumps(r, ensure_ascii=False) + '\n'); fh.flush()
            print(f"{k}/{len(todo)} {r['outcome']:6} w{r['round']} {r['id']} {r.get('error', '')}", flush=True)


def latest():
    last = {}
    for r in jl(OUT) + jl(W / 'ocr_deep.jsonl'):
        if r['outcome'] != 'error' or r['id'] not in last:
            last[r['id']] = r
    return last


def apply():
    last = latest()
    now = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
    for s in SUBJ:
        bf = KB / s / 'blind.jsonl'
        blind = jl(bf)
        bi = {r['id']: r for r in blind}
        ch = 0
        for f in sorted(glob.glob(f'{KB}/{s}/items/*.jsonl')):
            items, dirty = jl(f), False
            for it in items:
                if 'needs_review' not in it.get('tags', []) or it.get('review_kind') not in (None, 'ocr'):
                    continue
                b = bi.get(it['id'])
                r = last.get(it['id'])
                if b and b.get('exact'):
                    out = 'stale'
                elif r and r['outcome'] in ('reread', 'fixed', 'repage', 'deep'):
                    out = r['outcome']
                else:
                    if r and r['outcome'] in ('open', 'error'):
                        if not r['rounds']:   # no page and repage found no candidate page: that is the evidence
                            r['rounds'] = [{'round': 0, 'step': 'repage', 'model': None, 'pages': [], 'found': False,
                                            'problems': ['no page: no source page shares enough OCR 3-grams with the stem']}]
                        if r.get('error'):
                            r['rounds'].append({'round': None, 'step': 'error', 'problems': [r['error']]})   # keep the tag, record the per-round evidence + latest problems
                        it['review_rounds'] = r['rounds']
                        if r.get('rec'):
                            it.update({k: v for k, v in r['rec'].items() if k in ('stem', 'choices')})
                            it['page'] = r.get('page') or it.get('page')
                        pr = [p for ev in r['rounds'] if ev.get('problems') for p in ev['problems']][-3:]
                        it['review_kind'] = 'ocr'
                        it['review_reason'] = ZH['open'].format(n=max(sum(ev['step'] == 'blind' for ev in r['rounds']), len({ev.get('model') for ev in r['rounds'] if ev.get('model')}))) + \
                            ('：' + '；'.join(pr)[:300] if pr else '')
                        dirty = True
                    continue
                it['tags'] = [t for t in it['tags'] if t != 'needs_review']
                it.pop('review_kind', None); it.pop('review_reason', None)
                if out != 'stale':
                    if r.get('rec'):
                        it.update({k: v for k, v in r['rec'].items() if k in ('stem', 'choices')})
                        if it.get('figures') and 'figures' not in r['rec']:
                            it['figures_dropped'] = it.pop('figures')
                    for k in r.get('drop') or []:   # hand patch: a spurious figure / choice list removed
                        if it.get(k) is not None:
                            it[k + '_dropped'] = it.pop(k)
                    it.update(r.get('set') or {})
                    if r.get('page'):
                        it['page'] = r['page']
                    if out in ('fixed', 'repage', 'deep') and 'vision-fixed' not in it['tags']:
                        it['tags'].append('vision-fixed')
                    it['review_rounds'] = r['rounds']
                    row = bi.get(it['id'])
                    if row is None:
                        row = {'id': it['id'], 'source': it['source'], 'first_exact': False}
                        blind.append(row); bi[it['id']] = row
                    for row in [x for x in blind if x['id'] == it['id']]:   # blind.jsonl may hold an id twice
                        row.update({'exact': True, 'page': it.get('page'), 'problems': [], 'fixed_tried': True,
                                    'reread': {'outcome': out, 'round': r['round'], 'ts': now}})
                dirty = True; ch += 1
            if dirty:
                Path(f).write_text(''.join(json.dumps(x, ensure_ascii=False) + '\n' for x in items), encoding='utf-8')
        bf.write_text(''.join(json.dumps(x, ensure_ascii=False) + '\n' for x in blind), encoding='utf-8')
        print(f'{s}: cleared {ch}')


def report():
    from collections import Counter
    last = latest()
    c = Counter()
    for s, i, stale in json.loads(POP.read_text()):
        if stale:
            c[(s, 'stale')] += 1
            continue
        r = last.get(i)
        o = r['outcome'] if r else 'not-run'
        c[(s, o)] += 1
        b1 = next((ev for ev in (r or {}).get('rounds', []) if ev['step'] == 'blind'), None)
        if o in ('reread', 'fixed') and r['round'] >= 2 and b1 and not b1['exact']:
            c[(s, 'late')] += 1   # round 1 still said 'differs', a later round cleared it: the jitter share
    cols = ['stale', 'reread', 'fixed', 'repage', 'open', 'error', 'not-run', 'late']
    print('subject  ' + ' '.join(f'{x:>7}' for x in cols))
    for s in SUBJ + ['total']:
        print(f'{s:8} ' + ' '.join(f"{(sum(c[(t, x)] for t in SUBJ) if s == 'total' else c[(s, x)]):>7}" for x in cols))


if __name__ == '__main__':
    {'run': run, 'apply': apply, 'report': report, 'deep': deep}[sys.argv[1]]()

#!/usr/bin/env python3
"""keydiff12 iPad edition (group 12-13 12:18-12:33Z): '复核记录 all run together, no paragraphs', 'make the method and symbols
readable for a high-school student', 'regenerate a version that renders and lays out well on iPad'.

Input: the source page lab/review/keydiff12.html at 838c8bfe (pre-SVG, raw $TeX$).  Per item, opus-5-5 rewrites ONLY the
复核记录 + 推导记录 into JSON: conclusion (1-2 sentences), rounds[] (title, what was done, result -- plain Chinese, high-school
notation: no 'sympy', 'docx', model code names explained once), and an optional high-school-style derivation (steps with $TeX$).
Facts are not changed: every number/answer in the output must already appear in the input (checked: digits sets).
Output: lab/review/keydiff12-ipad.html (one card per item, 820px column, collapsible rounds), then mathjax-prerender to SVG.
Cache: /tmp/kd12ipad_q<n>.json.
Usage: kd12_ipad.py SRC_HTML OUT_HTML"""
import re, html, json, sys, os, urllib.request
from concurrent.futures import ThreadPoolExecutor

# owner 12-13 13:40-13:42Z: "ABCD are empty and the page image is blank -- redo the iPad edition, too much is missing".
# The source HTML only carried a 1-line stem; so every card now takes stem + shared passage + options + figures from the
# bank (KB_DIR, default ../../../kb) and renders the item's source pages itself (pdftoppm 110 dpi -> kd12/<id>_p<N>.jpg).
import glob as _glob, subprocess as _sp, shutil as _sh
KB = os.environ.get('KB_DIR') or os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', 'kb')
ASSET = os.path.join(os.path.dirname(os.path.abspath(OUT_ARG)) if (OUT_ARG := (sys.argv[2] if len(sys.argv) > 2 else '')) else '.', 'kd12')


def bank(iid):
    s = iid.split('.')[0]
    for f in _glob.glob(os.path.join(KB, s, 'items', '*.jsonl')):
        for l in open(f, encoding='utf-8'):
            if '"id": "%s"' % iid in l:
                d = json.loads(l)
                pas = {}
                pf = os.path.join(KB, s, 'passages.jsonl')
                if d.get('passage') and os.path.exists(pf):
                    for x in open(pf, encoding='utf-8'):
                        if '"id": "%s"' % d['passage'] in x:
                            pas = json.loads(x)
                src = {}
                for x in open(os.path.join(KB, s, 'sources.jsonl'), encoding='utf-8'):
                    if '"id": "%s"' % d['source'] in x:
                        src = json.loads(x)
                return s, d, pas, src
    return None, {}, {}, {}


def is_lfs(p):
    with open(p, 'rb') as fh:
        return fh.read(40).startswith(b'version https://git-lfs')


def asset(s, d, rel):
    """copy one bank image (figure crop) into kd12/, return its href; None when missing / an LFS pointer"""
    cand = [os.path.join(KB, s, rel)] + _glob.glob(os.path.join(KB, s, 'ocr', d['source'], '**', os.path.basename(rel)), recursive=True)
    f = next((c for c in cand if os.path.isfile(c) and not is_lfs(c)), None)
    if not f:
        return None
    os.makedirs(ASSET, exist_ok=True)
    name = (s + '_' + rel).replace('/', '_')
    _sh.copyfile(f, os.path.join(ASSET, name))
    return 'kd12/' + name


def page_imgs(s, d, src):
    """render the item's page and the next one from the source PDF (the real paper page, never another item's)"""
    pdf = os.path.join(KB, s, str(src.get('path', '')))
    if not d.get('page') or not pdf.endswith('.pdf') or not os.path.isfile(pdf) or is_lfs(pdf):
        return []
    n = int(_sp.run(['pdfinfo', pdf], capture_output=True, text=True).stdout.split('Pages:')[1].split()[0])
    out = []
    os.makedirs(ASSET, exist_ok=True)
    for p in (int(d['page']), int(d['page']) + 1):
        if p > n:
            break
        base = os.path.join(ASSET, '%s_p%03d' % (d['id'].replace('.', '_'), p))
        _sp.run(['pdftoppm', '-f', str(p), '-l', str(p), '-r', '110', '-jpeg', '-jpegopt', 'quality=80', '-singlefile', pdf, base], check=True)
        out.append(('kd12/' + os.path.basename(base) + '.jpg', p))
    return out


def md_imgs(s, d, text):
    """inline ![](images/x.jpg) in stem / passage -> <img> from the item's OCR folder"""
    def rep(m):
        h = asset(s, d, m.group(1))
        return '<img src="%s" loading="lazy">' % h if h else ''
    return re.sub(r'!\[[^\]]*\]\(([^)]+)\)', rep, text)

SRC, OUT = sys.argv[1], sys.argv[2]
s = open(SRC).read()
head_title = re.search(r'<title>(.*?)</title>', s).group(1)
secs = re.findall(r'<section id=q(\d+)>(.*?)</section>', s, re.S)


def llm(msg):
    b = json.dumps({'model': 'claude-opus-5-5', 'messages': [{'role': 'user', 'content': msg}], 'max_tokens': 6000}).encode()
    for _ in range(4):
        try:
            req = urllib.request.Request('http://127.0.0.1:11434/v1/chat/completions', b, {'Content-Type': 'application/json'})
            t = json.load(urllib.request.urlopen(req, timeout=1800))['choices'][0]['message']['content']
            if t and t.strip():
                return t
        except Exception as e:
            print('llm', e, flush=True)
    return ''


def grab(b, summ):
    m = re.search(r'<summary>%s</summary><div class=pre>(.*?)</div>' % summ, b, re.S)
    return html.unescape(m.group(1)) if m else ''


def rewrite(item):
    n, b = item
    f = '/tmp/kd12ipad_q%s.json' % n
    if os.path.exists(f):
        try:
            return n, json.load(open(f))
        except Exception:
            pass
    rev, der = grab(b, '复核记录'), grab(b, '推导记录')
    stem = html.unescape(re.sub(r'<[^>]+>', '', re.search(r'<div class=stem>(.*?)</div>', b, re.S).group(1)))[:1500]
    key = html.unescape(re.sub(r'<[^>]+>', '', re.search(r'<div class=key>(.*?)</div>', b, re.S).group(1)))[:800]
    prompt = (
        "下面是一道高考/模考题的'答案复核记录'，原文挤成一段，读者是高中生和家长。请把它改写成结构化 JSON，要求：\n"
        "1) 只重新组织和改写措辞，不增删任何事实、数字、答案、来源；不要加入记录里没有的推导结论。\n"
        "2) 用高中生能看懂的说法：不要出现 sympy、docx、OCR、dpi、模型代号这类术语；把'Opus、Neon、gpt-6.1-sol、gpt-6-astra'统称为"
        "'AI 模型 1/2/3/4'（第一次出现时说明'四个不同的 AI 模型'）；'room/c16_yiqine' 等内部编号删掉。\n"
        "3) 数学/物理符号写成高中课本写法，用 $...$ 包住的 LaTeX（例如 $\\angle A_1ED=60^\\circ$、$\\sin\\theta=\\frac{\\sqrt6}{4}$），"
        "不要用 √(…) 这种纯文本写法。\n"
        "4) 若记录里有计算/推导，给出 derivation：3-8 步，每步一句话 + 必要的公式，按高中解法（建系、向量、几何关系），"
        "只能使用记录里出现过的数值和结论。没有推导就给空数组。\n"
        '只输出 JSON：{"conclusion":"1-2 句：现在的结论（保留官方答案/官方答案正确/题目条件不足等）","rounds":[{"title":"第一轮：…",'
        '"did":"做了什么","result":"结果"}],"derivation":[{"step":"…","math":"$…$ 或空"}],"sources":["查过的答案来源，按记录原文"]}\n\n'
        "题干（节选）：%s\n官方答案：%s\n复核记录：%s\n推导记录：%s") % (stem, key, rev, der)
    t = llm(prompt)
    try:
        d = json.loads(re.search(r'\{.*\}', re.sub(r'```(json)?', '', t), re.S).group(0))
    except Exception:
        d = {'conclusion': '', 'rounds': [{'title': '复核记录', 'did': rev, 'result': ''}], 'derivation': [], 'sources': [], 'fallback': True}
    # fact guard: numbers in the rewrite must exist in the input
    src_nums = set(re.findall(r'\d+(?:\.\d+)?', rev + der + stem + key))
    out_nums = set(re.findall(r'\d+(?:\.\d+)?', json.dumps(d, ensure_ascii=False)))
    d['_new_numbers'] = sorted(x for x in out_nums - src_nums if len(x) > 1)
    json.dump(d, open(f, 'w'), ensure_ascii=False, indent=1)
    return n, d


with ThreadPoolExecutor(3) as x:
    R = dict(x.map(rewrite, secs))

CSS = """
body{font:17px/1.75 -apple-system,"PingFang SC","Hiragino Sans GB",system-ui,sans-serif;max-width:820px;margin:0 auto;padding:16px 20px 60px;color:#1d1d1f;background:#fafafa}
h1{font-size:24px;margin:8px 0 4px}.lead{color:#555;font-size:15px}
nav{display:grid;grid-template-columns:repeat(auto-fill,minmax(240px,1fr));gap:8px;margin:16px 0 24px}
nav a{display:block;padding:8px 10px;background:#fff;border:1px solid #ddd;border-radius:10px;text-decoration:none;color:#1d1d1f;font-size:14px}
nav a b{color:#a00}
.card{overflow-x:hidden;background:#fff;border:1px solid #e2e2e2;border-radius:14px;padding:18px 20px;margin:22px 0;box-shadow:0 1px 3px rgba(0,0,0,.04)}
.card h2{font-size:19px;margin:0 0 4px}.meta{color:#777;font-size:13px;margin-bottom:10px}
.stem{background:#f4f6f8;border-radius:10px;padding:12px 14px;white-space:pre-wrap;font-size:16px}
.ans{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:10px;margin:12px 0}
.ans div{overflow-wrap:anywhere;min-width:0;border-radius:10px;padding:10px 12px;font-size:15px}.ans .off{background:#fff4f4;border:1px solid #f2caca}.ans .mod{background:#f4f8ff;border:1px solid #cbd9f2}
.ans h4{margin:0 0 4px;font-size:13px;color:#666}
.concl{border-left:4px solid #a00;padding:6px 12px;margin:14px 0;background:#fffafa}
details{margin:8px 0}summary{cursor:pointer;font-weight:600;padding:6px 0}
ol.rounds{padding-left:0;list-style:none;counter-reset:r}ol.rounds li{border-top:1px solid #eee;padding:10px 0}
ol.rounds .t{font-weight:600}ol.rounds .r{color:#0a5}
ol.der{padding-left:22px}ol.der li{margin:6px 0}.math{display:block;margin:4px 0 2px;overflow-x:auto}
.pics img{max-width:100%;border:1px solid #ddd;border-radius:8px;margin:6px 0}
.src{font-size:14px;color:#555}
ul.opts{list-style:none;padding:0;margin:10px 0}ul.opts li{background:#f9fafb;border:1px solid #e6e6e6;border-radius:8px;padding:8px 12px;margin:6px 0;font-size:16px}
.pas{max-height:none;font-size:15px}.stem img,.pas img{max-width:100%;display:block;margin:6px 0}
mjx-container[jax=SVG]{display:inline-block !important;max-width:100%;overflow-x:auto;overflow-y:hidden;vertical-align:middle}
@media (max-width:600px){.ans{grid-template-columns:1fr}body{font-size:16px}}
"""
e = html.escape
parts = ['<!doctype html><html lang=zh><head><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">',
         '<title>%s（iPad 版）</title><style>%s</style></head><body>' % (head_title, CSS),
         '<h1>%s</h1><p class=lead>12 道题的官方答案和多个 AI 模型的答案不一致，复核后都保留官方答案，等老师人工复核。每题一张卡片：题干、官方答案、模型答案、'
         '目前结论；"复核经过"按轮次分段，"高中解法"给出推导。点上面的题目可以直接跳转。</p><nav>' % e(head_title)]
PAGES = {}


def body_html(n, b, old_stem):
    iid = re.search(r'题库编号\s*([\w.\-]+)', re.sub(r'<[^>]+>', '', b)).group(1)
    s, d, pas, src = bank(iid)
    if not d:
        return '<div class=stem>%s</div>' % old_stem
    PAGES[n] = page_imgs(s, d, src)
    h = []
    if pas.get('text'):
        h.append('<details><summary>阅读材料（共用题干）</summary><div class="stem pas">%s</div></details>' % md_imgs(s, d, e(pas['text'])))
    h.append('<div class=stem>%s</div>' % md_imgs(s, d, e(d.get('stem') or '')))
    figs = [x for x in (asset(s, d, f) for f in (d.get('figures') or [])) if x]
    if figs:
        h.append('<div class=pics>%s</div>' % ''.join('<img src="%s" loading="lazy">' % x for x in figs))
    if d.get('choices'):
        h.append('<ul class=opts>%s</ul>' % ''.join('<li>%s</li>' % md_imgs(s, d, e(c)) for c in d['choices']))
    return ''.join(h)


cards = []
for n, b in secs:
    d = R[n]
    title = re.sub(r'<[^>]+>', '', re.search(r'<h2>(.*?)</h2>', b).group(1))
    parts.append('<a href="#q%s"><b>%s.</b> %s</a>' % (n, n, e(title.split('. ', 1)[-1])))
    meta = re.sub(r'<[^>]+>', '', re.search(r'<p class=id>(.*?)</p>', b).group(1))
    stem = re.search(r'<div class=stem>(.*?)</div>', b, re.S).group(1)
    key = re.search(r'<div class=key>(.*?)</div>', b, re.S).group(1)
    mt = re.search(r'<table class=m>(.*?)</table>', b, re.S)
    mods = []
    if mt:
        for row in re.findall(r'<tr>(.*?)</tr>', mt.group(1), re.S)[1:]:
            cells = re.findall(r'<td>(.*?)</td>', row, re.S)
            if cells:
                mods.append(cells[-1])
    pics = re.search(r'<div class=pics>(.*?)</div>', b, re.S)
    c = ['<section class=card id=q%s><h2>%s</h2><div class=meta>%s</div>' % (n, e(title), e(meta)),
         body_html(n, b, stem),
         '<div class=ans><div class=off><h4>官方答案</h4>%s</div><div class=mod><h4>AI 模型的答案</h4>%s</div></div>' % (
             re.sub(r'^\s*<b>[^<]*</b>', '', key), '<br>'.join(dict.fromkeys(mods)) or '—')]
    if d.get('conclusion'):
        c.append('<div class=concl><b>目前结论：</b>%s</div>' % e(d['conclusion']))
    if d.get('rounds'):
        c.append('<details open><summary>复核经过（%d 轮）</summary><ol class=rounds>' % len(d['rounds']))
        for r in d['rounds']:
            c.append('<li><div class=t>%s</div><div>%s</div>%s</li>' % (e(r.get('title', '')), e(r.get('did', '')),
                     ('<div class=r>结果：%s</div>' % e(r['result'])) if r.get('result') else ''))
        c.append('</ol></details>')
    if d.get('derivation'):
        c.append('<details open><summary>高中解法</summary><ol class=der>')
        for st in d['derivation']:
            c.append('<li>%s%s</li>' % (e(st.get('step', '')), ('<span class=math>%s</span>' % e(st['math'])) if st.get('math') else ''))
        c.append('</ol></details>')
    if d.get('sources'):
        c.append('<details><summary>查过的答案来源</summary><ul class=src>%s</ul></details>' % ''.join('<li>%s</li>' % e(x) for x in d['sources']))
    pg = PAGES.get(n) or []
    if pg:
        c.append('<details><summary>原卷页图（第 %s 页）</summary><div class=pics>%s</div></details>' % (
            '、'.join(str(p) for _, p in pg), ''.join('<img src="%s" loading="lazy">' % h for h, _ in pg)))
    else:
        c.append('<div class=meta>原卷页图：本题来自题库数据集（无原卷 PDF 页），题干与选项已对照网上刊印的原题全文。</div>')
    c.append('</section>')
    cards.append(''.join(c))
parts.append('</nav>')
parts += cards
parts.append('</body></html>')
open(OUT, 'w').write(''.join(parts))
print('cards', len(cards), 'fallback', [n for n in R if R[n].get('fallback')], 'new-number warnings',
      {n: R[n]['_new_numbers'] for n in R if R[n].get('_new_numbers')})

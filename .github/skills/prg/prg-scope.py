#!/usr/bin/env python3
"""prg-scope.py -- whole-folder ask: pick the few FOLDERS a question is about
(bin2md plan 13 C.2).  NO model.

  prg-scope.py index OUT          -> OUT/scope/units.db (once per wide build)
  prg-scope.py pick OUT DIR Q [K] -> prints a SCOPED OUT dir (stdout)

A wide corpus OUT (prg-silo corpus over thousands of files; bin2md _catalog
present) holds a 300 MB schema.prg.json, a 20 MB schema.prg.sql and a 3 GB
join.prg.jsonl: prg-ask reads all three with jq per ask.  A UNIT is a source
folder = a flat label's prefix before its LAST `__` (prg-silo maps a/b/c to
a__b__c; bin2md 13/C.5 B2M_SCOPE_SEP scopes joins the same way).

index: BM25 postings over each unit's *.prg.md tokens plus a filename-token
bonus (MEASURED on microcosmo 1224 cases / 128 askbench questions: the
question's own case at rank @1 67, @5 93, @10 100; 13 ms/question), and the
schema sliced per unit (table json, sql blocks, fragment views by member).

pick: rank units, take the top K (PRG_SCOPE_K, default 1; 13/C.3: K=5 halves recall
-- the 4 extra folders are distractors -- and K=1 is exact parity when right), and write
OUT/scope/q/<sha of units>/ holding ONLY those units: schema.prg.json,
schema.prg.sql (also as insert.prg.sql: bin2md --query reads only its
banners), join.prg.jsonl (rows whose endpoints are all in scope), links to
their *.prg.md / *.prg.jsonl / sources, and case.prg.db -> the ONE big db
(read-only).  .src/ mirrors the picked sources as DIR/<path> links so the
prg-raw ledger (readlink OUT/<flat> == DIR/<path>) holds in the scoped dir.
Same units -> same dir (reused; its plan cache with it).
PRG_SCOPE_HINT = the name of the document the user has open (an office add-in
knows it), falling back to PRG_ASK_WORKBOOK; a unique filename pins the unit.
An explicitly named file in Q can also pin it. Missing/ambiguous hints fail
instead of ranking unrelated workbooks; unhinted questions keep BM25.
Exit: 0 ok - 2 usage - 3 no index / no hit - 4 unresolved workbook boundary.
"""
import collections, hashlib, json, math, os, re, sqlite3, subprocess, sys, time

TOK = re.compile(r'[a-z0-9]+')
HAN = re.compile(r'[\u4e00-\u9fff]+')


def toks(s):
    # 158 B.1 (map D3): words + CJK 2-grams (the same rule as prg-ask KWTERMS); TOK alone dropped every CJK char
    return TOK.findall(s) + [r[i:i + 2] for r in HAN.findall(s) for i in range(len(r) - 1)]
STOP = set("what the per for and from how many much which who show give list tell does are was "
           "were with all each our this that these those there their its into about me is can you "
           "need my i".split())
K1, B, FW = 1.2, 0.4, 1.0


def unit_of(label):
    i = label.rfind('__')
    return label[:i] if i > 0 else ''


def index(out):
    t0 = time.time()
    sd = os.path.join(out, 'scope'); os.makedirs(sd, exist_ok=True)
    tmp = os.path.join(sd, 'units.db.tmp')
    if os.path.exists(tmp): os.remove(tmp)
    c = sqlite3.connect(tmp)
    by = collections.defaultdict(list)
    for m in os.listdir(out):
        if m.endswith('.prg.md'):
            f = m[:-7]; by[unit_of(f)].append(f)
    U = sorted(by); uid = {u: i for i, u in enumerate(U)}
    tf, ff, L = [], [], []
    for u in U:
        a, b = collections.Counter(), collections.Counter()
        for f in by[u]:
            try:
                with open(os.path.join(out, f + '.prg.md'), errors='replace') as h:
                    a.update(toks(h.read().lower()))
            except OSError:
                pass
            b.update(set(toks(f[len(u) + 2 if u else 0:].lower())))
        tf.append(a); ff.append(b); L.append(sum(a.values()))
    N = len(U); avg = (sum(L) / N) or 1
    df = collections.Counter(t for a in tf for t in a)
    dff = collections.Counter(t for b in ff for t in b)
    idf = lambda d, t: math.log(1 + (N - d[t] + .5) / (d[t] + .5))
    c.executescript('''create table unit(id integer primary key, name text, nlen real, files text);
      create table post(term text, unit int, tf int, idf real);
      create table fpost(term text, unit int, idf real);
      create table tbl(unit int, ord int, sqlname text, json text);
      create table blk(unit int, ord int, sql text);
      create table glob(ord int, sql text);
      create table view(name text, unit int);''')
    c.executemany('insert into unit values(?,?,?,?)',
                  [(i, u, L[i] / avg, json.dumps(by[u])) for i, u in enumerate(U)])
    c.executemany('insert into post values(?,?,?,?)',
                  ((t, i, n, idf(df, t)) for i in range(N) for t, n in tf[i].items()))
    c.executemany('insert into fpost values(?,?,?)',
                  ((t, i, idf(dff, t)) for i in range(N) for t in ff[i]))
    # schema.prg.json, one row per table (re-serialized compact)
    sq2u = {}
    with open(os.path.join(out, 'schema.prg.json')) as h:
        T = json.load(h)['tables']
    rows = []
    for k, t in enumerate(T):
        u = uid.get(unit_of(t.get('file', '')))
        if u is None: continue
        if t.get('sqlname'): sq2u[t['sqlname']] = u
        rows.append((u, k, t.get('sqlname'), json.dumps(t, ensure_ascii=False, separators=(',', ':'))))
    c.executemany('insert into tbl values(?,?,?,?)', rows); del T, rows
    # schema.prg.sql, blank-line separated blocks
    lab = re.compile(r'^-- (?:(?:FORM|SKIPPED|NOTE)[^:]*: )?(.*)$')
    with open(os.path.join(out, 'schema.prg.sql'), errors='replace') as h:
        blocks = re.split(r'\n\n|\n(?=-- fragments: )', h.read())
    br, gr, vr = [], [], []
    for k, b in enumerate(blocks):
        first = b.lstrip('\n').split('\n', 1)[0]
        us = set()
        if first.startswith('-- fragments: '):
            v, _, mem = first[14:].partition(' = ')
            us = {sq2u[m] for m in mem.split() if m in sq2u}
            vr += [(v.strip(), u) for u in us]
        elif first.startswith('-- '):
            m = lab.match(first); s = m.group(1) if m else ''
            # the banner is "<unit>__<file> [sheet] ..."; a file or sheet may hold `__` too,
            # so take the LONGEST prefix ending before a `__` that is a known unit
            i = s.find('__')
            while i > 0:
                if s[:i] in uid: us = {uid[s[:i]]}
                i = s.find('__', i + 2)
        if us: br += [(u, k, b) for u in us]
        else: gr.append((k, b))
    c.executemany('insert into blk values(?,?,?)', br)
    c.executemany('insert into glob values(?,?)', gr)
    c.executemany('insert into view values(?,?)', vr)
    c.executescript('''create index post_t on post(term); create index fpost_t on fpost(term);
      create index tbl_u on tbl(unit); create index blk_u on blk(unit); create index view_u on view(unit);''')
    c.commit(); c.close()
    os.replace(tmp, os.path.join(sd, 'units.db'))
    print('prg-scope index: %d units, %.1fs' % (N, time.time() - t0), file=sys.stderr)


RANK = '''with q(term) as (select value from json_each(?1)),
s as (select post.unit u, idf*tf*(?2+1)/(tf+?2*(1-?3+?3*nlen)) v from post join q using(term) join unit on unit.id=post.unit
      union all select unit, ?4*idf from fpost join q using(term))
select u, unit.name, sum(v) sc from s join unit on unit.id=s.u group by u order by sc desc limit ?5'''


def rank(c, q, k):
    terms = sorted({x for x in toks(q.lower()) if (len(x) >= 3 or HAN.fullmatch(x)) and x not in STOP})
    return c.execute(RANK, (json.dumps(terms), K1, B, FW, k)).fetchall() if terms else []


def link(src, dst):
    if not os.path.lexists(dst): os.symlink(src, dst)


def hlink(src, dst):
    # a HARD link: prg-raw's rg arm does not follow symlinks, so a symlinked prg.md is never searched
    try: os.link(src, dst)
    except OSError: link(src, dst)


def pick(out, dirp, q, k):
    db = os.path.join(out, 'scope', 'units.db')
    if not os.path.exists(db): return 3
    c = sqlite3.connect('file:%s?mode=ro' % db, uri=True)
    hint = os.environ.get('PRG_SCOPE_HINT') or os.environ.get('PRG_ASK_WORKBOOK', '')
    cand = rank(c, q + ' ' + hint, max(k, 5))           # the log + .built name 5 candidates even at K=1
    # An attached workbook is a boundary, not a relevance bonus across unrelated case folders.
    pinned = []
    if hint:
        name = hint.replace('\\', '/').rsplit('/', 1)[-1].lower()
        pinned = [(u, n, 0.0) for u, n, files in c.execute('select id,name,files from unit')
                  if any(f.lower() == name or f.lower().endswith('__' + name) for f in json.loads(files))]
    else:
        pinned = [(u, n, 0.0) for u, n, files in c.execute('select id,name,files from unit')
                  if any(f.rsplit('__', 1)[-1].lower() in q.lower() for f in json.loads(files))]
    if (hint or pinned) and len(pinned) != 1:
        print('prg-scope: workbook name matches %d folders; pass the attached case folder, not its parent' % len(pinned), file=sys.stderr)
        return 4
    if len(pinned) == 1:
        cand = pinned
    hit = cand[:k]
    if not hit: return 3
    ids = sorted(u for u, _, _ in hit)
    key = hashlib.sha256(json.dumps(ids).encode()).hexdigest()[:16]
    so = os.path.join(out, 'scope', 'q', key)
    print('prg-scope pick: %s' % ' '.join('%s%s(%.1f)' % ('' if i < k else '~', n, s) for i, (_, n, s) in enumerate(cand)), file=sys.stderr)
    if os.path.exists(os.path.join(so, '.built')):
        print(so); return 0
    tmp = so + '.tmp%d' % os.getpid(); os.makedirs(os.path.join(tmp, '.src'))
    qs = ','.join('?' * len(ids))
    tj = [r[0] for r in c.execute('select json from tbl where unit in (%s) order by ord' % qs, ids)]
    with open(os.path.join(tmp, 'schema.prg.json'), 'w') as h:
        h.write('{"tables":[' + ','.join(tj) + ']}\n')
    bl = c.execute('select ord, sql from blk where unit in (%s) union select ord, sql from glob order by 1' % qs, ids).fetchall()
    with open(os.path.join(tmp, 'schema.prg.sql'), 'w') as h:
        h.write('\n\n'.join(b for _, b in bl))
    os.symlink('schema.prg.sql', os.path.join(tmp, 'insert.prg.sql'))
    # join rows: endpoints by file label (unit prefix) or fragment view name; keep a row when every endpoint is in scope
    names = [n for _, n, _ in hit]
    views = {r[0] for r in c.execute('select name from view where unit in (%s)' % qs, ids)}
    pats = ['"file":"%s__' % n for n in names] + ['"file":"%s"' % v for v in views]
    inu = lambda f: f in views or unit_of(f) in names
    rg = subprocess.run(['rg', '-F', '--no-filename', '-f', '/dev/stdin', os.path.join(out, 'join.prg.jsonl')],
                        input='\n'.join(pats).encode(), stdout=subprocess.PIPE)
    with open(os.path.join(tmp, 'join.prg.jsonl'), 'w') as h:
        for ln in rg.stdout.decode('utf-8', 'replace').splitlines():
            try: r = json.loads(ln)
            except ValueError: continue
            ends = [r[x]['file'] for x in ('l', 'r') if isinstance(r.get(x), dict)] or [r.get('file', '')]
            if all(inu(f) for f in ends): h.write(ln + '\n')
    sp = os.path.join(tmp, 'case.prg.db'); os.symlink(os.path.join(out, 'case.prg.db'), sp)
    for n in names:
        for f in json.loads(c.execute('select files from unit where name=?', (n,)).fetchone()[0]):
            for ext in ('.prg.md', '.prg.jsonl'):
                if os.path.exists(os.path.join(out, f + ext)): hlink(os.path.join(out, f + ext), os.path.join(tmp, f + ext))
            p = os.path.join(out, f)
            if os.path.islink(p):
                rel = f.replace('__', '/')          # the source path under DIR (prg-silo flattening, inverted)
                tgt = os.readlink(p)
                if dirp and tgt.startswith(dirp.rstrip('/') + '/'): rel = tgt[len(dirp.rstrip('/')) + 1:]
                d = os.path.join(so, '.src', rel)   # final path (links are made before the rename)
                os.makedirs(os.path.dirname(os.path.join(tmp, '.src', rel)), exist_ok=True)
                link(tgt, os.path.join(tmp, '.src', rel)); link(d, os.path.join(tmp, f))
    if dirp and os.path.exists(os.path.join(dirp, 'clean.spec.json')):
        link(os.path.join(dirp, 'clean.spec.json'), os.path.join(tmp, '.src', 'clean.spec.json'))
    with open(os.path.join(tmp, '.built'), 'w') as h:
        h.write(json.dumps({'units': names, 'k': k, 'cand': [[n, round(s, 1)] for _, n, s in cand], 'q': q[:200]}) + '\n')
    try: os.rename(tmp, so)
    except OSError: subprocess.run(['rm', '-rf', tmp])   # a concurrent pick won the same key
    print(so); return 0


def main(a):
    if len(a) >= 2 and a[0] == 'index': index(a[1]); return 0
    if len(a) >= 4 and a[0] == 'pick':
        return pick(os.path.abspath(a[1]), os.path.abspath(a[2]), a[3],
                    int(a[4]) if len(a) > 4 else int(os.environ.get('PRG_SCOPE_K', '1')))
    print(__doc__, file=sys.stderr); return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))

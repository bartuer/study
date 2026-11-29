#!/usr/bin/env python3
"""Plan 78 B: one mechanism per family-absent row, by oracle replays (0 model calls).

usage: fa-mech.py sets/fa.rows.jsonl [--rows]      (relative path resolves under $ASKBENCH_EVAL too)
Per row (= (case,q) from fa-rows.py), against the case silo rebuilt locally by prg-silo.sh corpus:
  B1 replay each run's own ask/raw.rg (its session silo path swapped for the local one) -> files hit.
     M2  some run's rg hit a missing gold file, the pick dropped it            (hit but not picked)
     else M1 (term miss), split by the first test that holds, in plan order:
     M3  a join.prg.jsonl candidate edge links a picked (file,sheet) to the missing file   (key-only link)
     M4  negative row whose planted key -- a query/term literal with a digit or a quoted /
         capitalised name -- has 0 hits in the whole silo                       (negative absent-key)
     M5  a sibling of the missing file (same name stem) was hit or picked      (sibling confusion)
     M6  none of the above                                                     (grader / gold suspect)
  B3 prints mechanism x qclass and mechanism x stab (p_pass never/flaky/always); the M1 sub-flags are
     also printed un-exclusive so the precedence choice is visible.
--rows prints one TSV line per row (case q qclass stab M flags missing).  stdlib + rg + prg-silo.sh."""
import collections, json, os, re, shlex, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
SILO = os.path.join(HERE, '..', 'prg', 'prg-silo.sh')
AE = os.environ.get('ASKBENCH_EVAL', '/workspace/askbench-eval')
EXT = re.compile(r'\.prg\.(md|jsonl)$')


def rows_path(p):
    return p if os.path.exists(p) or os.path.isabs(p) else os.path.join(AE, p)


def load(p):
    return [json.loads(l) for l in open(rows_path(p)) if l.strip()]


_silo = {}
def silo(src):
    if src not in _silo:
        env = {k: v for k, v in os.environ.items() if k != 'COPILOT_AGENT_SESSION_ID'}
        r = subprocess.run(['bash', SILO, 'corpus', src], capture_output=True, text=True, env=env)
        if r.returncode:
            sys.exit(f'fa: prg-silo failed on {src}: {r.stderr.strip()}')
        S = r.stdout.strip()
        sch = json.load(open(f'{S}/schema.prg.json'))['tables']
        ntab = collections.Counter(t['file'] for t in sch if t.get('sqlname'))
        sheets = collections.defaultdict(set)
        for t in sch:
            sheets[t['file']].add(t.get('sheet') or '')
        edges = [json.loads(l) for l in open(f'{S}/join.prg.jsonl')] if os.path.exists(f'{S}/join.prg.jsonl') else []
        edges = [e for e in edges if e.get('k') is None and e.get('verdict') == 'candidate']
        t2f = {t['sqlname']: (t['file'], t.get('sheet') or '') for t in sch if t.get('sqlname')}
        cols = [(t['file'], c['name']) for t in sch for c in t.get('columns', []) if c.get('name')]
        files = sorted({t['file'] for t in sch})
        _silo[src] = dict(dir=S, ntab=ntab, sheets=sheets, edges=edges, t2f=t2f, cols=cols, files=files)
    return _silo[src]


def fname(path, S):
    """rg hit path -> corpus file name (artifact suffix off; a DIR-arm raw path -> its basename)."""
    p = path[len(S) + 1:] if path.startswith(S + '/') else os.path.basename(path)
    return EXT.sub('', p)


def _filt(out, S, terms, hit, dirarm=False, tset=None):
    """prg-raw.sh raw.jq, re-stated: keep rg match lines that are CONTENT -- .prg.md line 1 (bin2md's
    {"source":<abs path>} header) is dropped, .prg.jsonl keeps only content/k=cell rows whose .v contains a term."""
    lt = [t.lower() for t in terms]
    for o in out.splitlines():
        if not o.startswith('{"type":"match"'):
            continue
        d = json.loads(o)['data']; p = d['path'].get('text', ''); t = d['lines'].get('text', '').rstrip('\n').rstrip('\r')
        if dirarm:
            pass
        elif p.endswith('.prg.jsonl'):
            try:
                r = json.loads(t)
            except ValueError:
                continue
            if not isinstance(r, dict) or r.get('k') not in (None, 'cell') or r.get('v') is None:
                continue
            v = str(r['v']).lower()
            if not any(x in v for x in lt):
                continue
            t = v
        elif d['line_number'] == 1 and t.startswith('{"source":'):
            continue
        f = fname(p, S); hit[f] += 1
        if tset is not None:
            tl = t.lower(); tset[f] |= {x for x in lt if x in tl}


def run_lines(lines, S, terms):
    """Execute raw.rg lines (OUT/DIR) with the session silo path replaced by S -> Counter(file -> hit lines)."""
    hit = collections.Counter()
    for l in lines:
        arm, cmd = l.split('\t', 1)
        cmd = re.sub(r'(?:\S*/)?prg/files-\d+(?=[;\s]|$)', shlex.quote(S), cmd)
        r = subprocess.run(['bash', '-c', cmd], capture_output=True, text=True)
        _filt(r.stdout, S, terms, hit, arm == 'DIR')
    return hit


def vre(terms):
    return '|'.join(re.sub(r'([][\\.|$(){}?+*^])', r'\\\1', t) for t in terms)


def rg_hits(terms, S, tset=None):
    """The two OUT passes of prg-raw.sh for TERMS + its raw.jq filter -> Counter(corpus file -> hit lines)."""
    terms = [t for t in terms if t]; hit = collections.Counter()
    if not terms:
        return hit
    e = [x for t in terms for x in ('-e', t)]
    for c in (['rg', '--json', '-i', '-F', '--no-ignore', '--hidden', '-g', '*.prg.md', *e, '--', S],
              ['rg', '--json', '-i', '--no-ignore', '--hidden', '-g', '*.prg.jsonl', '-e',
               '"v":"(?:[^"\\\\]|\\\\.)*?(?:' + vre(terms) + ')', '--', S]):
        _filt(subprocess.run(c, capture_output=True, text=True).stdout, S, terms, hit, tset=tset)
    return hit


def stem(f):
    """Family stem: lower alpha tokens of the file name minus extension, version/copy/date noise."""
    b = re.sub(r'\.[A-Za-z0-9]+$', '', f).lower()
    toks = [t for t in re.findall(r'[a-z]+', b) if len(t) >= 3 and t not in
            {'copy', 'final', 'working', 'draft', 'rev', 'use', 'this', 'one', 'the', 'new', 'old', 'jan', 'feb', 'mar',
             'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec', 'master'}]
    return tuple(toks[:2])


def sqlstem(f):
    """tax2.sh stem: sqlname prefix before _<ext>, first 18 chars."""
    s = re.sub(r'[^a-z0-9]+', '_', f.lower()).strip('_')
    s = re.sub(r'_(xlsx|xls|csv|pdf|docx|pptx|txt)(_.*)?$', '', s)
    return ('_' + s if s[:1].isdigit() else s)[:18]


def sibling(a, b):
    return a != b and (stem(a) == stem(b) and len(stem(a)) >= 1 or sqlstem(a) == sqlstem(b))


KEYRE = re.compile(r'"([^"]+)"|(?<![A-Za-z])\'([^\']{1,40})\'(?![A-Za-z])|\b([A-Za-z0-9]*\d[A-Za-z0-9]*(?:[-/.][A-Za-z0-9]+)+|[A-Z]{2,}[0-9]+|[0-9]{3,})\b'
                   r'|\b([A-Z][a-z]+(?:[- ][A-Z][a-z]+)+)\b')


def keys(row):
    """Candidate planted keys: quoted strings, ID literals (digits with -,/,.), Capitalised Name Pairs."""
    k = set()
    for m in KEYRE.finditer(row['query']):
        k.add(next(g for g in m.groups() if g))
    for t in row['terms']:
        if re.search(r'\d', t) and re.search(r'[-/.]', t):
            k.add(t)
    return sorted(k)


def absent(terms, S):
    """terms with 0 hits in the whole silo (both passes)."""
    return [t for t in terms if not rg_hits([t], S)]


def mech(row):
    C = silo(row['source']); S = C['dir']
    miss = set(row['missing_files'])
    own = set(); per_run = []
    for r in row['runs']:
        h = run_lines(r['rg_cmds'], S, r['terms']); own |= set(h)
        ts = {EXT.sub('', x) for x in (r.get('ts_files') or [])}
        rk = sorted(h, key=lambda f: -h[f])
        per_run.append({'hit': sorted(set(h) & miss), 'n_files': len(h),
                        'rank': {m: rk.index(m) + 1 for m in miss if m in h}, 'lines': {m: h[m] for m in miss if m in h},
                        'ts_cover': ts == set(h) if r.get('ts_files') is not None else None})
    picked = row['picked_files']
    pk = {C['t2f'][t] for t in row['picked_tbl'] if t in C['t2f']}
    link = sorted({e[s]['file'] for e in C['edges'] for o, s in (('l', 'r'), ('r', 'l'))
                   if (e[o]['file'], e[o].get('sheet') or '') in pk and e[s]['file'] in miss})
    ks = keys(row); ab = absent(ks, S) if ks else []
    sib = sorted({x for x in own | set(picked) for m in miss if sibling(x, m)})
    f = {'M2': bool(own & miss), 'M3': bool(link), 'M4': row['qclass'] == 'negative' and bool(ab),
         'M5': bool(sib)}
    M = 'M2' if f['M2'] else 'M3' if f['M3'] else 'M4' if f['M4'] else 'M5' if f['M5'] else 'M6'
    return dict(M=M, flags=f, own_hit=sorted(own), own_miss_hit=sorted(own & miss), link=link, keys=ks,
                absent_keys=ab, siblings=sib, per_run=per_run)


NAMES = {'M2': 'hit but not picked', 'M3': 'key-only link', 'M4': 'negative absent-key',
         'M5': 'sibling confusion', 'M6': 'grader/gold suspect'}


def table(rows, res):
    n = len(rows)
    qc = sorted({r['qclass'] for r in rows})
    st = ['never', 'flaky', 'always', None]
    c = collections.Counter((x['M'], r['qclass']) for r, x in zip(rows, res))
    s = collections.Counter((x['M'], r['stab']) for r, x in zip(rows, res))
    hdr = '| M  | mechanism            |' + ''.join(f' {q:>10} |' for q in qc) + ' total |   %  | never | flaky |'
    print(hdr); print('|' + '|'.join('-' * len(x) for x in hdr.split('|')[1:-1]) + '|')
    for M in ['M2', 'M3', 'M4', 'M5', 'M6']:
        t = sum(c[M, q] for q in qc)
        print(f'| {M} | {NAMES[M]:20} |' + ''.join(f' {c[M, q]:>10} |' for q in qc)
              + f' {t:>5} | {100 * t / n:4.0f} | {s[M, "never"]:>5} | {s[M, "flaky"]:>5} |')
    print(f'| -- | total                |' + ''.join(f' {sum(c[M, q] for M in NAMES):>10} |' for q in qc)
          + f' {n:>5} |  100 | {sum(s[M, "never"] for M in NAMES):>5} | {sum(s[M, "flaky"] for M in NAMES):>5} |')
    m1 = [x for x in res if x['M'] != 'M2']
    print(f'M1 (term miss, = rows not M2) = {len(m1)}; un-exclusive flags among them: '
          + ', '.join(f'{k}={sum(x["flags"][k] for x in m1)}' for k in ['M3', 'M4', 'M5']))
    pr = [p for x in res for p in x['per_run']]
    rk = sorted(min(p['rank'].values()) for p in pr if p['rank'])
    nf = sorted(p['n_files'] for p in pr if p['rank'])
    if rk:
        md = lambda v: v[len(v) // 2]
        print(f'M2 strength (per run, best-ranked missing file by rg hit lines): runs hit {len(rk)}/{len(pr)}; '
              f'rank median {md(rk)} of median {md(nf)} files hit; rank 1: {sum(r == 1 for r in rk)}, '
              f'rank<=3: {sum(r <= 3 for r in rk)}, rank>3: {sum(r > 3 for r in rk)}')
    cov = [p['ts_cover'] for p in pr if p['ts_cover'] is not None]
    print(f'replay check: {sum(cov)}/{len(cov)} runs replay exactly the live answer.json token_stream file set; '
          f'rows {n}, row-runs {len(pr)}, every row one M: {all(x["M"] in NAMES for x in res)}, '
          f'sum = {sum(1 for x in res if x["M"] in NAMES)}')


def main():
    a = [x for x in sys.argv[1:] if not x.startswith('--')]
    rows = load(a[0] if a else 'sets/fa.rows.jsonl')
    res = [mech(r) for r in rows]
    if '--rows' in sys.argv:
        for r, x in zip(rows, res):
            print('\t'.join([r['case'], r['q'], r['qclass'], str(r['stab']), x['M'],
                             ','.join(k for k, v in x['flags'].items() if v), ';'.join(r['missing_files']),
                             'own_miss_hit=' + ';'.join(x['own_miss_hit']), 'link=' + ';'.join(x['link']),
                             'absent=' + ';'.join(x['absent_keys']), 'sib=' + ';'.join(x['siblings'])]))
    if '--json' in sys.argv:
        for r, x in zip(rows, res):
            print(json.dumps({'case': r['case'], 'q': r['q'], **x}))
        return
    table(rows, res)


if __name__ == '__main__':
    main()

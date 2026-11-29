#!/usr/bin/env python3
"""Plan 78 C: oracle bound of each search-term expansion E1..E5 on the family-absent rows (0 model calls).

usage: fa-expand.py sets/fa.rows.jsonl [--rows]     (relative path resolves under $ASKBENCH_EVAL too)
Per row, against the locally rebuilt case silo (fa-mech.py helpers), with T = the row's planned terms
(union of intent.slots.term over its runs) and B = rg_hits(T) (the two OUT passes of prg-raw.sh + raw.jq):
  E1 name arm   files whose file-name/sheet tokens are hit (prg-ask subseq rule) by >= 2 distinct
                query/term tokens -- prg-ask's title rule, applied as a search arm, not only as a pin
  E2 tokenize   T + tokens of T (split space/_/-/./CamelCase), crude stems (-s -es -ing -ed), abbrev table
  E3 headers    T + every corpus column header with a token hit by a query/term token (subseq rule)
  E4 key link   B + files that a join.prg.jsonl candidate edge links to a file B hits (prg-links arm)
  E4h variant  files linked by a candidate edge to a PICKED file AND hit by B (pin the hit partner; 0 new rg)
  E5 neg key    negative rows only: T minus planted keys that have 0 silo hits, + headers hit by the
                (<= 3) query words before each such key; other rows: = T
"surfaced" (spec) = the expansion's hit set contains a missing gold file.  noise = tables (schema count) of
NEW non-gold files the expansion hits beyond B; pin cost = tables
of non-gold files an E1/E4/E4h arm pins (what a pick would carry; printed, not scored).  The spec's C scope is the M1/M3/M4 rows (fa-mech M != M2);
because B already surfaces the missing file on 71/73 rows, two more columns are printed over ALL rows:
  alone   the expansion WITHOUT T (E1/E4: its arm only) surfaces the missing file -- independent signal
  top3    the missing file ranks <= 3 among the hit files by distinct terms hit (ties: hit lines) --
          what a cut/rank step would keep; E1/E4 arm files sort first (pinned),
          then by the same key, so pinning 6 files does not rank all 6 at 1
score = rows gained - 0.2 x noise tables (spec C2), twice: on ALL rows with gained := top3 rows over baseline
(the M2 lever), and on the spec scope with gained := surfaced rows over baseline; ranked by score all.  stdlib + rg + prg-silo.sh."""
import collections, importlib.util, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
_s = importlib.util.spec_from_file_location('fa_mech', os.path.join(HERE, 'fa-mech.py'))
fm = importlib.util.module_from_spec(_s); _s.loader.exec_module(fm)

STOP = set('''the and for with any all are was were has have had our your this that these those from into onto
which what when where who whom whose how why does did not but can could would should will shall may might must
there their them they its it's than then also just only some such each every both other others more most less
per via about above below over under between across after before during out off one two three show tell give
list find get see look let lines line row rows sheet file files workbook workbooks tab tabs page pages doc'''.split())

ABBR = {'dept': 'department', 'qty': 'quantity', 'amt': 'amount', 'emp': 'employee', 'mgr': 'manager',
        'acct': 'account', 'yr': 'year', 'mo': 'month', 'hc': 'headcount', 'cc': 'cost center',
        'po': 'purchase order', 'inv': 'invoice', 'num': 'number', 'no': 'number', 'desc': 'description',
        'pct': 'percent', 'avg': 'average', 'tot': 'total', 'bal': 'balance', 'loc': 'location',
        'wk': 'week', 'hrs': 'hours', 'ytd': 'year to date', 'fy': 'fiscal year', 'id': 'identifier'}
ABBR.update({v: k for k, v in list(ABBR.items())})
NAMES = {'E1': 'file/sheet-name arm', 'E2': 'tokenize/stem/abbrev', 'E3': 'query -> col headers',
         'E4': 'key-partner link arm', 'E4h': 'E4 & rg-hit, of picked', 'E5': 'neg: key -> key header'}


def toks(s):
    return re.findall(r'[a-z0-9]+', s.lower())


def subseq(a, b):
    i = 0
    for ch in b:
        if i < len(a) and a[i] == ch:
            i += 1
    return i == len(a)


def hit(t, w):
    """prg-ask.sh hit(): both >= 3 chars, same first letter, shorter a subsequence of the longer."""
    return len(t) >= 3 and len(w) >= 3 and t[0] == w[0] and (subseq(t, w) if len(t) <= len(w) else subseq(w, t))


def qtoks(row):
    return sorted({w for w in toks(row['query'] + ' ' + ' '.join(row['terms'])) if len(w) >= 3 and w not in STOP
                   and not w.isdigit()})


def split(t):
    t = re.sub(r'([a-z])([A-Z])', r'\1 \2', t)
    return [w for w in re.split(r'[\s_\-./()]+', t) if w]


def stems(w):
    out = set()
    for suf in ('ing', 'es', 'ed', 's'):
        if w.endswith(suf) and len(w) - len(suf) >= 3:
            out.add(w[:-len(suf)])
    return out


def e2(row):
    new = set()
    for t in row['terms']:
        ws = [w.lower() for w in split(t)]
        new |= {w for w in ws if len(w) >= 3}
        for w in ws:
            new |= stems(w)
            if w in ABBR:
                new.add(ABBR[w])
    return sorted(new - {t.lower() for t in row['terms']})


def headers(qt, C):
    return sorted({c for _, c in C['cols'] if len(c) >= 3 and any(hit(w, h) for h in toks(c) for w in qt)})


def e3(row, C):
    return headers(qtoks(row), C)


def name_arm(row, C):
    qt = qtoks(row); out = set()
    for f in C['files']:
        nm = re.sub(r'\.[A-Za-z0-9]+$', '', f)
        nm = re.sub(r'([a-z])([A-Z])', r'\1 \2', nm) + ' ' + ' '.join(C['sheets'].get(f, ()))
        nt = set(toks(nm))
        if len({w for w in qt if any(hit(w, n) for n in nt)}) >= 2:
            out.add(f)
    return out


def link_arm(files, C):
    out = set()
    for e in C['edges']:
        l, r = e['l']['file'], e['r']['file']
        if l in files:
            out.add(r)
        if r in files:
            out.add(l)
    return out - set(files)


def fm_picked(row, C):
    return {C['t2f'][t][0] for t in row['picked_tbl'] if t in C['t2f']}


def e5(row, S, C):
    if row['qclass'] != 'negative':
        return None
    ab = fm.absent(fm.keys(row), S)
    if not ab:
        return None
    q = row['query']; pre = set()
    for k in ab:
        i = q.find(k)
        if i >= 0:
            pre |= {w for w in toks(q[:i])[-3:] if len(w) >= 3 and w not in STOP}
    terms = [t for t in row['terms'] if not any(t == k or k in t for k in ab)]
    return terms + headers(sorted(pre), C), ab


def rank(h, ts, f, pinned=()):
    """position of F when pinned files go first, then by distinct terms hit, hit lines, name."""
    if f not in h and f not in pinned:
        return None
    order = sorted(set(h) | set(pinned), key=lambda x: (x not in pinned, -len(ts[x]), -h.get(x, 0), x))
    return order.index(f) + 1


def measure(row, C, M):
    S = C['dir']; miss = set(row['missing_files']); gold = set(row['gold_files'])
    T = sorted(set(row['terms']))
    bts = collections.defaultdict(set); B = fm.rg_hits(T, S, bts)
    best = lambda h, ts, pin=(): min([r for r in (rank(h, ts, m, pin) for m in miss) if r] or [None]) \
        if any(m in h or m in pin for m in miss) else None
    out = {'base': {'surf': bool(miss & set(B)), 'top3': (best(B, bts) or 99) <= 3, 'alone': bool(miss & set(B)),
                    'noise': 0, 'pin_cost': 0, 'n': len(T)}}

    def tally(E, H, ts, alone_set, pin=(), new=()):
        ext = (set(H) | set(pin)) - set(B) - gold
        out[E] = {'surf': bool(miss & (set(H) | set(pin))), 'top3': (best(H, ts, pin) or 99) <= 3,
                  'alone': bool(miss & set(alone_set)), 'noise': sum(C['ntab'][f] for f in ext),
                  'pin_cost': sum(C['ntab'][f] for f in set(pin) - gold),
                  'new_files': sorted(ext), 'n': len(new), 'terms': list(new)[:12]}

    nm = name_arm(row, C)
    tally('E1', B, bts, nm, pin=nm, new=sorted(nm))
    for E, add in (('E2', e2(row)), ('E3', e3(row, C))):
        ts = collections.defaultdict(set); H = fm.rg_hits(T + add, S, ts)
        tsa = collections.defaultdict(set); A = fm.rg_hits(add, S, tsa) if add else {}
        tally(E, H, ts, A, new=add)
    lk = link_arm(set(B), C)
    tally('E4', B, bts, lk, pin=lk, new=sorted(lk))
    lh = link_arm(fm_picked(row, C), C) & set(B)
    tally('E4h', B, bts, lh, pin=lh, new=sorted(lh))
    r5 = e5(row, S, C)
    if r5 is None:
        out['E5'] = dict(out['base'], new_files=[], terms=[], na=True)
    else:
        t5, ab = r5; ts = collections.defaultdict(set); H = fm.rg_hits(t5, S, ts)
        add = sorted(set(t5) - set(T))
        tsa = collections.defaultdict(set); A = fm.rg_hits(add, S, tsa) if add else {}
        tally('E5', H, ts, A, new=add); out['E5']['dropped'] = ab
        # E5 drops terms, so it can also LOSE what B had: noise is computed vs B as for the others
    return out


def table(rows, res, ms):
    n = len(rows); scope = [i for i, m in enumerate(ms) if m != 'M2']
    neg = [i for i, r in enumerate(rows) if r['qclass'] == 'negative']
    b = lambda k, ix: sum(res[i]['base'][k] for i in ix)
    print(f'rows {n} (spec scope M1/M3/M4 = fa-mech M != M2: {len(scope)}; negative {len(neg)}); '
          f'baseline T: surfaced {b("surf", range(n))}/{n}, top3 {b("top3", range(n))}/{n}, '
          f'scope surfaced {b("surf", scope)}/{len(scope)}')
    hdr = ('| E  | expansion              | applies | surf all | +new | alone | top3 all | d top3 | noise tbl'
           ' | pin cost | scope surf | score all | score scope |')
    print(hdr); print('|' + '|'.join('-' * len(x) for x in hdr.split('|')[1:-1]) + '|')
    rk = []
    for E in ['E1', 'E2', 'E3', 'E4', 'E4h', 'E5']:
        ap = [i for i in range(n) if not res[i][E].get('na') and res[i][E]['n'] > 0]
        s = sum(res[i][E]['surf'] for i in range(n)); new = sum(res[i][E]['surf'] and not res[i]['base']['surf']
                                                                 for i in range(n))
        al = sum(res[i][E]['alone'] for i in ap); t3 = sum(res[i][E]['top3'] for i in range(n))
        nz = sum(res[i][E]['noise'] for i in range(n)); pc = sum(res[i][E]['pin_cost'] for i in range(n))
        ss = sum(res[i][E]['surf'] for i in scope)
        nzs = sum(res[i][E]['noise'] for i in scope)
        sa = t3 - b('top3', range(n)) - 0.2 * nz; sc = ss - b('surf', scope) - 0.2 * nzs
        rk.append((sa, E))
        print(f'| {E:3}| {NAMES[E]:22} | {len(ap):>7} | {s:>8} | {new:>4} | {al:>5} | {t3:>8} | '
              f'{t3 - b("top3", range(n)):>+6} | {nz:>9} | {pc:>8} | {ss:>4}/{len(scope):<5} | {sa:>+9.1f} | {sc:>+11.1f} |')
    print('score all = (top3 all - baseline top3) - 0.2 x noise tbl (all rows);  score scope = (scope surf - '
          'baseline scope surf) - 0.2 x noise tbl on scope rows')
    print('pin cost = tables of non-gold files an arm pins into the pick (E1/E4/E4h), not in the score')
    print('rank (score all): ' + ' > '.join(f'{E} {s:+.1f}' for s, E in sorted(rk, key=lambda x: (-x[0], x[1]))))


def main():
    a = [x for x in sys.argv[1:] if not x.startswith('--')]
    rows = fm.load(a[0] if a else 'sets/fa.rows.jsonl')
    ms = [fm.mech(r)['M'] for r in rows]
    res = [measure(r, fm.silo(r['source']), m) for r, m in zip(rows, ms)]
    if '--rows' in sys.argv:
        for r, m, x in zip(rows, ms, res):
            print('\t'.join([r['case'], r['q'], r['qclass'], m, ';'.join(r['missing_files'])]
                            + [f'{E}:surf={int(x[E]["surf"])},top3={int(x[E]["top3"])},alone={int(x[E]["alone"])},'
                               f'noise={x[E]["noise"]},n={x[E]["n"]},add={"|".join(map(str, x[E].get("terms", [])[:6]))}'
                               for E in ['base', 'E1', 'E2', 'E3', 'E4', 'E4h', 'E5']]))
    table(rows, res, ms)


if __name__ == '__main__':
    main()

#!/usr/bin/env python3
"""p54-ingest-oracle.py -- plan 93 F.1: an oracle diff of bin2md ingest (model-free).

openpyxl (an independent reader) finds every table block in every source sheet:
column spans split on fully blank columns, row blocks split on blank rows, and a
header row = the first row of the block whose non-empty cells are all text and fill
>= half the span.  Rows above the header in a block are title rows.

Then the oracle is compared with bin2md's schema.prg.json + case.prg.db:
  merge-side-by-side  one bin2md table covers >= 2 oracle blocks
  merge-stacked       one bin2md table covers >= 2 row-blocks of one span
  drop-col            an oracle header column with data is in no bin2md table
  hdr-row             bin2md column names != the oracle header names
  type                a column's sampled value class (num/date/text) != the schema type
  value               a sampled db cell != the oracle cell (20 samples per table)
  none                otherwise

usage: p54-ingest-oracle.py [--db-root /workspace/h4.prgdb/t3l.onx.r2] [--json]
"""
import argparse, datetime, json, os, re, sqlite3, sys
import openpyxl
from openpyxl.utils import get_column_letter as L

CASES = '/workspace/.h4/h4/cases/S4'
P54 = ['p54-consulting-bench-65', 'p54-finbench-169', 'p54-finbench-170', 'p54-supply-chain-bench-123']


def grid(ws):
    g = {}
    for r, row in enumerate(ws.iter_rows(values_only=True), 1):
        for c, v in enumerate(row, 1):
            if v is not None and not (isinstance(v, str) and not v.strip()):
                g[(r, c)] = v
    return g


def spans(cols):
    out, cur = [], []
    for c in sorted(cols):
        if cur and c != cur[-1] + 1:
            out.append(cur); cur = []
        cur.append(c)
    if cur:
        out.append(cur)
    return out


def blocks(g):
    """oracle blocks [{c0,c1,hdr,title,rows,names}].  Columns split on fully blank columns;
    inside a span a blank row starts a NEW table only when the next row-run opens with its
    own header (all-text, >= half the span filled); a headerless run is a continuation
    (subtotal sections of one statement).  A title row above the header with >= 2 separated
    cells splits the span into side-by-side tables (169/170 row 3)."""
    def ishdr(r, c0, c1):
        vs = [g[(r, c)] for c in range(c0, c1 + 1) if (r, c) in g]
        return bool(vs) and all(isinstance(v, str) for v in vs) and len(vs) * 2 >= (c1 - c0 + 1)
    res = []
    for sp in spans({c for _, c in g}):
        c0, c1 = sp[0], sp[-1]
        rows = sorted({r for r, c in g if c0 <= c <= c1})
        runs, cur = [], []
        for r in rows:
            if cur and r != cur[-1] + 1:
                runs.append(cur); cur = []
            cur.append(r)
        runs.append(cur)
        def nfill(r):
            return sum((r, c) in g for c in range(c0, c1 + 1))
        blk, pend = None, []
        for k, run in enumerate(runs):
            hdr = next((r for r in run if ishdr(r, c0, c1)), None)
            # a sheet/section title one row above a wider header row is not the header
            while hdr is not None and hdr + 1 in run and ishdr(hdr + 1, c0, c1) and nfill(hdr + 1) > nfill(hdr):
                hdr += 1
            if blk is None and hdr is None and k + 1 < len(runs) and all(nfill(r) <= 1 for r in run):
                pend += run  # title-only run above the first table
                continue
            if blk is None or hdr is not None:
                if hdr is None:
                    hdr = run[0] - 1
                blk = dict(c0=c0, c1=c1, hdr=hdr, title=pend + [r for r in run if r < hdr],
                           rows=[r for r in run if r > hdr],
                           names={c: str(g[(hdr, c)]).strip() for c in range(c0, c1 + 1) if (hdr, c) in g})
                res.append(blk); pend = []
            else:
                blk['rows'] += run
    out = []
    for b in res:
        t = b['title'][-1] if b['title'] else None
        cuts = sorted(c for c in range(b['c0'], b['c1'] + 1) if t and (t, c) in g)
        if len(cuts) >= 2:
            cuts = [b['c0']] + [c for c in cuts if c > b['c0']] + [b['c1'] + 1]
            for a, z in zip(cuts, cuts[1:]):
                sub = dict(b, c0=a, c1=z - 1, names={c: n for c, n in b['names'].items() if a <= c < z})
                sub['rows'] = [r for r in b['rows'] if any((r, c) in g for c in range(a, z))]
                sub['tname'] = str(g[(t, a)]) if (t, a) in g else ''
                out.append(sub)
        else:
            out.append(b)
    return [b for b in out if b['rows']]


def vclass(v):
    if isinstance(v, bool):
        return 'text'
    if isinstance(v, (int, float)):
        return 'num'
    if isinstance(v, (datetime.datetime, datetime.date)):
        return 'date'
    return 'text'


STYPE = {'n': 'num', 's': 'text', 'date': 'date', 'b': 'text'}


def same(ov, dv):
    if ov is None:
        return dv in (None, '')
    if isinstance(ov, (datetime.datetime, datetime.date)):
        return dv is not None and str(dv)[:10] == ov.isoformat()[:10]
    if isinstance(ov, (int, float)) and not isinstance(ov, bool):
        try:
            return abs(float(dv) - float(ov)) <= 1e-6 * max(1, abs(float(ov)))
        except (TypeError, ValueError):
            return False
    return str(ov).strip() == str(dv if dv is not None else '').strip()


def norm(s):
    return re.sub(r'[^a-z0-9]', '', str(s).lower())


def owner(b, bts, g, db):
    """the bin2md table that holds block b: column overlap + header names match at the same
    columns, else (stacked merge) b's header row appears as a DATA row of a table."""
    best = None
    for t in bts:
        cols = {c['col']: c for c in t.get('columns') or [] if b['c0'] <= c['col'] <= b['c1']}
        if not cols:
            continue
        m = sum(norm(re.sub(r'_\d+$', '', cols[c]['name'])) == norm(n) or norm(cols[c]['name']) == norm(n)
                for c, n in b['names'].items() if c in cols)
        if b['names'] and m * 2 >= len(b['names']):
            if best is None or m > best[1]:
                best = (t, m, 'hdr')
    if best:
        return best[0], 'hdr'
    for t in bts:
        cols = {c['col']: c for c in t.get('columns') or [] if b['c0'] <= c['col'] <= b['c1']}
        if not cols or not t.get('sqlname'):
            continue
        hv = [(cols[c]['sqlname'], g[(b['hdr'], c)]) for c in cols if (b['hdr'], c) in g]
        if hv:
            w = ' and '.join(f'"{k}" = ?' for k, _ in hv)
            if db.execute(f'select count(*) from "{t["sqlname"]}" where {w}', [v for _, v in hv]).fetchone()[0]:
                return t, 'stacked'
        if not b['names']:
            return t, 'cols'
    return None, None


def case_rows(case, root):
    d = f'{root}/S4__{case}'
    sch = json.load(open(f'{d}/schema.prg.json'))
    db = sqlite3.connect(f'{d}/case.prg.db')
    files = json.load(open(f'{CASES}/{case}/case.json'))['files'] if os.path.exists(f'{CASES}/{case}/case.json') else \
        sorted(os.listdir(f'{CASES}/{case}/files'))
    out = []
    for fn in files:
        wb = openpyxl.load_workbook(f'{CASES}/{case}/files/{fn}', read_only=True, data_only=True)
        for ws in wb.worksheets:
            g = grid(ws)
            bts = [t for t in sch['tables'] if t.get('sheet') == ws.title and t.get('file', fn) == fn]
            ob = blocks(g)
            for b in ob:
                b['t'], b['how'] = owner(b, bts, g, db)
            for t in bts:
                mine = [b for b in ob if b['t'] is t]
                if not mine and not t.get('sqlname'):
                    continue  # reported on the dropped block
                if not mine:
                    out.append(dict(case=case, sheet=ws.title, oracle='-', bin2md=bshape(t, db),
                                    cls='extra-table', note='bin2md table with no oracle block'))
            for b in ob:
                out.append(row(case, ws.title, b, [x for x in ob if x['t'] is b['t']] if b['t'] else [b], g, db, bts))
    return out


def bshape(t, db):
    n = db.execute(f'select count(*) from "{t["sqlname"]}"').fetchone()[0] if t.get('sqlname') else 0
    cs = [c['col'] for c in t.get('columns') or []]
    span = f'{L(min(cs))}-{L(max(cs))}' if cs else '-'
    return f'{t.get("sqlname") or "(no table)"} {len(cs)}c x {n}r {span}'


def row(case, sheet, b, sib, g, db, bts):
    sp = f'{L(b["c0"])}-{L(b["c1"])}'
    oracle = f'{sp} hdr r{b["hdr"]} {len(b["names"])}c x {len(b["rows"])}r' + (f' "{b["tname"][:20]}"' if b.get('tname') else '')
    t = b['t']
    if t is None:
        lost = [x for x in bts if x.get('sheet') == sheet and not x.get('sqlname')]
        return dict(case=case, sheet=sheet, oracle=oracle, bin2md=bshape(lost[0], db) if lost else '-',
                    cls='drop-table', note=f'{len(b["rows"])} data rows in no db table' +
                    (f' (schema axis={lost[0].get("axis")}, sqlname=null)' if lost else ''))
    cls, notes = [], []
    cols = {c['col']: c for c in t.get('columns') or [] if b['c0'] <= c['col'] <= b['c1']}
    # merge classes: a table holding >1 block.  Side-by-side only when the row sets differ
    # (a row-aligned column group, e.g. FY totals beside months, is one table).
    others = [x for x in sib if x is not b]
    if others:
        rs = set(b['rows'])
        sbs = [x for x in others if (x['c0'], x['c1']) != (b['c0'], b['c1']) and
               len(rs & set(x['rows'])) < 0.9 * max(len(rs), len(x['rows']))]
        stk = [x for x in others if (x['c0'], x['c1']) == (b['c0'], b['c1'])]
        if sbs:
            cls.append(f'merge-side-by-side({len(sbs) + 1})')
        if stk:
            cls.append(f'merge-stacked({len(stk) + 1})')
    if b['how'] == 'stacked':
        notes.append(f'hdr r{b["hdr"]} stored as a data row')
    dropped = [f'{L(c)}:{n}' for c, n in sorted(b['names'].items())
               if c not in cols and any((r, c) in g for r in b['rows'])]
    if dropped:
        cls.append('drop-col'); notes.append('dropped ' + '; '.join(d[:28] for d in dropped))
    empty = [L(c) for c in sorted(b['names']) if c not in cols and not any((r, c) in g for r in b['rows'])]
    if empty:
        notes.append(f'empty cols not ingested (ok): {",".join(empty)}')
    if b['how'] == 'hdr':
        badn = [f'{L(c)}:{b["names"].get(c)!r}->{cols[c]["name"]!r}' for c in sorted(cols)
                if c in b['names'] and norm(re.sub(r'_\d+$', '', cols[c]['name'])) != norm(b['names'][c])
                and norm(cols[c]['name']) != norm(b['names'][c])]
        stray = [c for c in sorted(cols) if c not in b['names']]
        for c in stray:
            fill = sum((r, c) in g for r in b['rows'])
            (notes if fill * 100 <= len(b['rows']) else badn).append(f'{L(c)}: headerless col {cols[c]["name"]!r} fill {fill}/{len(b["rows"])}')
        if badn:
            cls.append('hdr-row'); notes.append('names ' + '; '.join(x[:44] for x in badn[:3]))
    first = b is min(sib, key=lambda x: (x['hdr'], x['c0']))
    if t.get('sqlname') and b['how'] != 'stacked' and (first or not any(
            (x['c0'], x['c1']) == (b['c0'], b['c1']) for x in sib if x is not b)):
        names = [c['sqlname'] for c in t['columns']]
        ks = [names.index(cols[c]['sqlname']) for c in sorted(cols)]
        q = ','.join(f'"{n}"' for n in names)
        dbr = [r for r in db.execute(f'select {q} from "{t["sqlname"]}" order by rowid') if any(r[k] not in (None, '') for k in ks)]
        orw = [r for r in b['rows'] if any((r, c) in g for c in cols)]
        nall = db.execute(f'select count(*) from "{t["sqlname"]}"').fetchone()[0]
        if nall > len(dbr):
            notes.append(f'{nall - len(dbr)}/{nall} db rows are null-padding for this block')
        if len(orw) != len(dbr):
            notes.append(f'rows oracle {len(orw)} vs db {len(dbr)}')
        n = min(len(orw), len(dbr))
        if n:
            idx = sorted({int(i * (n - 1) / 19) for i in range(20)})
            tyb, vab = [], 0
            for c in sorted(cols):
                k = names.index(cols[c]['sqlname'])
                ocl = [vclass(g[(orw[i], c)]) for i in idx if (orw[i], c) in g]
                if ocl:
                    maj = max(set(ocl), key=ocl.count)
                    if STYPE.get(cols[c]['type'], cols[c]['type']) != maj:
                        tyb.append(f'{L(c)}:{maj}->{cols[c]["type"]}')
                vab += sum(not same(g.get((orw[i], c)), dbr[i][k]) for i in idx)
            if tyb:
                cls.append('type'); notes.append('type ' + '; '.join(tyb[:4]))
            if vab:
                cls.append('value'); notes.append(f'{vab} cell mismatches / {len(idx)}x{len(cols)} samples')
            else:
                notes.append(f'{len(idx)}x{len(cols)} samples equal')
    return dict(case=case, sheet=sheet, oracle=oracle, bin2md=bshape(t, db) + f' [{len(cols)}c here]',
                cls=', '.join(cls) or 'none', note='; '.join(notes))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--db-root', default='/workspace/h4.prgdb/t3l.onx.r2')
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args()
    allr = []
    for c in P54:
        allr += case_rows(c, a.db_root)
    if a.json:
        for r in allr:
            print(json.dumps(r, default=str))
        return
    print('| case | sheet | oracle shape | bin2md shape | defect class | evidence |')
    print('|---|---|---|---|---|---|')
    for r in allr:
        print(f"| {r['case']} | {r['sheet']} | {r['oracle']} | {r['bin2md']} | {r['cls']} | {r['note']} |".replace('\n', ' '))


if __name__ == '__main__':
    sys.exit(main())

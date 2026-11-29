#!/usr/bin/env python3
"""109 E.2 / E.6: per route label (S5.shape.tsv col route) -> n, AF PASS per arm, median onx/offp token + wall ratio.
Every cell cites its source.  Model-free, reads only committed ledgers + the token table.
usage: e2-route.py ASKBENCH_EVAL_ROOT [--e6 CIDS]  -> markdown on stdout
  verdict/wall : h30c.<iter>.r1/shard.*/ledger.jsonl (last row per S5 case; AF regraded, AL 5e6e0b2)
  tokens       : h30.case/109/S5.e2.tok.tsv (officeagent.log USAGE_SUMMARY input-token sums per case)
  route        : h30.case/109/S5.shape.tsv"""
import sys, json, glob, os, statistics as st
R = sys.argv[1]
ARMS = [('offp(h30r2)', 'h30c.h30r2.offp.r1'), ('onx(h30r2)', 'h30c.h30r2.onx.r1'), ('onx-auto(h109c2)', 'h30c.h109c2.onx.r1')]
def ledger(it):
    out = {}
    for f in sorted(glob.glob(f'{R}/{it}/shard.*/ledger.jsonl')):
        for l in open(f):
            try: j = json.loads(l)
            except Exception: continue
            c = j.get('case', '')
            if c.startswith('S5/'): out[c[3:].split('_')[0]] = j
    return out
L = {a: ledger(it) for a, it in ARMS}
tok = {}
for l in list(open(f'{R}/h30.case/109/S5.e2.tok.tsv'))[1:]:
    a, c, i, o, _ = l.rstrip('\n').split('\t'); tok[(a, c)] = int(i)
route = {}
for l in list(open(f'{R}/h30.case/109/S5.shape.tsv'))[1:]:
    f = l.rstrip('\n').split('\t'); route[f[0]] = f[5]
def table(name, cids):
    n = len(cids); rows = []
    p = {a: sum(L[a][c]['verdict'] == 'PASS' for c in cids) for a, _ in ARMS}
    print(f'\n### {name}  (n={n}: {" ".join(cids)})\n')
    print('| metric | offp(h30r2) | onx(h30r2) | onx-auto(h109c2) | source |\n|---|---|---|---|---|')
    print(f'| AF PASS | {p["offp(h30r2)"]}/{n} | {p["onx(h30r2)"]}/{n} | {p["onx-auto(h109c2)"]}/{n} | ' + ', '.join(f'{it}/shard.*/ledger.jsonl .verdict' for _, it in ARMS) + ' |')
    for lab, key in (('median input-token ratio vs offp', 'tok'), ('median wall ratio vs offp', 'wall')):
        cells = []
        for a, _ in ARMS[1:]:
            if key == 'tok': rs = [tok[(a, c)] / tok[('offp(h30r2)', c)] for c in cids]
            else: rs = [L[a][c]['wall_s'] / L['offp(h30r2)'][c]['wall_s'] for c in cids]
            cells.append(f'{st.median(rs):.2f}x')
        src = 'h30.case/109/S5.e2.tok.tsv in_tok' if key == 'tok' else 'ledger.jsonl .wall_s (all three)'
        print(f'| {lab} | 1.00x | {cells[0]} | {cells[1]} | {src} |')
    print(f'| FAIL cases | ' + ' | '.join(' '.join(c for c in cids if L[a][c]['verdict'] != 'PASS') or '-' for a, _ in ARMS) + ' | ledger.jsonl .verdict |')
    return p
print('# 109 E.2 / E.6 -- per-route S5 tables (AF model-free verdicts, one run each = a draw)')
by = {}
for c, r in route.items(): by.setdefault(r, []).append(c)
P = {r: table(r, sorted(by[r])) for r in ('DIRECT', 'MIXED', 'ASK') if r in by}
P['ALL'] = table('ALL', sorted(route))
if '--e6' in sys.argv:
    e6 = sys.argv[sys.argv.index('--e6') + 1].split(',')
    P['E6'] = table('E.6 sample (DIRECT, ' + str(len(e6)) + ' of ' + str(len(by.get("DIRECT", []))) + ')', e6)
json.dump({k: v for k, v in P.items()}, sys.stderr); print(file=sys.stderr)

#!/usr/bin/env python3
"""Plan 78 A1: family-absent dataset -- one row per (case, q) family-absent row-run, evidence joined.

usage: fa-rows.py [--out sets/fa.rows.jsonl] [--ev DIR] [--eval DIR]
  --eval  askbench-eval checkout (default $ASKBENCH_EVAL or /workspace/askbench-eval); holds sets/tax2.*.jsonl,
          sets/{gold250,hold250}.jsonl and every <iter>/shard.N/ledger.jsonl.
  --ev    root holding a copy of the run dirs as <iter>/shard.N/<case>/<q>/run.<ts>/ (default: --eval).  Run dirs
          live only on the box that ran them (ledger `.run` = path@box); rsync them here first, e.g.
            rsync -a c08wsl:/workspace/askbench-eval/gold.b9f.r1/shard.1/t1000cv/c1/run.X/ EV/gold.b9f.r1/...
  --out   relative paths resolve under --eval (sets/fa.rows.jsonl -> $ASKBENCH_EVAL/sets/fa.rows.jsonl).
Inputs per run: ask/intent.json (slots.term, slots.source), ask/raw.rg (the exact rg lines), picked/gold tables from
the tax2 row.  Table -> file uses the case silo's schema.prg.json (prg-silo.sh corpus, built here if absent).
p_pass = stab_rank.py's definition: PASS share over every gold.* / hold.* run covering >= 240 rows of the set.
Row = (case, q); per-run evidence kept in .runs[]; .terms / .picked_tbl are the union over runs.  stdlib only."""
import argparse, collections, glob, json, os, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
SILO = os.path.join(HERE, '..', 'prg', 'prg-silo.sh')
TAX2 = ['gold.b9f.r1', 'gold.master.r0', 'gold.sibling.r4', 'hold.b9f.r1']


def jl(p):
    return [json.loads(l) for l in open(p) if l.strip()]


def silo(src):
    """Local silo dir of a case corpus (same OUT path rule as prg-silo.sh; built if absent or stale)."""
    env = {k: v for k, v in os.environ.items() if k != 'COPILOT_AGENT_SESSION_ID'}
    r = subprocess.run(['bash', SILO, 'corpus', src], capture_output=True, text=True, env=env)
    if r.returncode:
        sys.exit(f'fa-rows: prg-silo failed on {src}: {r.stderr.strip()}')
    return r.stdout.strip()


def ledgers(ev, pref):
    """{iter: {(case,q): verdict==PASS}} for run dirs named pref.* with ledgers."""
    out = {}
    for d in sorted(glob.glob(f'{ev}/{pref}.*')):
        v = {}
        for f in glob.glob(f'{d}/shard.*/ledger.jsonl'):
            for r in jl(f):
                v[(r['case'], r['q'])] = r['verdict'] == 'PASS'
        if v:
            out[os.path.basename(d)] = v
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--eval', default=os.environ.get('ASKBENCH_EVAL', '/workspace/askbench-eval'))
    ap.add_argument('--ev', default=None)
    ap.add_argument('--out', default='sets/fa.rows.jsonl')
    a = ap.parse_args()
    E = a.eval; EV = a.ev or E
    out = a.out if os.path.isabs(a.out) else os.path.join(E, a.out)

    gold = {}
    for s in ['gold250', 'hold250']:
        for r in jl(f'{E}/sets/{s}.jsonl'):
            gold[(r['case'], r['qid'])] = dict(r, set=s)
    # p_pass per set, stab_rank rule: run counts only if it covers >= 240 rows of that set
    pp = {}
    for s, pref in [('gold250', 'gold'), ('hold250', 'hold')]:
        keys = {k for k, r in gold.items() if r['set'] == s}
        runs = {n: v for n, v in ledgers(E, pref).items() if sum(k in v for k in keys) >= 240}
        for k in keys:
            v = [x[k] for x in runs.values() if k in x]
            pp[k] = (sum(v) / len(v) if v else None, len(v))

    rows = collections.OrderedDict(); miss = []
    for it in TAX2:
        led = {}
        for f in glob.glob(f'{E}/{it}/shard.*/ledger.jsonl'):
            for r in jl(f):
                led[(r['case'], r['q'])] = r
        for t in jl(f'{E}/sets/tax2.{it}.jsonl'):
            if t.get('gap') != 'family-absent':
                continue
            k = (t['case'], t['q']); L = led[k]
            rd = L['run'].split('@')[0]; box = L['run'].split('@')[1] if '@' in L['run'] else L.get('box')
            loc = os.path.join(EV, os.path.relpath(rd, '/workspace/askbench-eval'))
            ij, rg = f'{loc}/ask/intent.json', f'{loc}/ask/raw.rg'
            if not (os.path.isfile(ij) and os.path.isfile(rg)):
                miss.append(f'{it} {k} {rd}@{box}'); continue
            I = json.load(open(ij))['slots']
            aj = f'{loc}/ask/answer.json'   # token_stream files = what the live rg returned (replay cross-check)
            ts = sorted({x['file'] for x in json.load(open(aj)).get('token_stream') or []}) if os.path.isfile(aj) else None
            run = {'iter': it, 'run_dir': rd, 'box': box, 'verdict': L['verdict'], 'recall': t.get('recall'),
                   'terms': I.get('term') or [], 'rg_cmds': [l.rstrip('\n') for l in open(rg) if l.strip()],
                   'picked_tbl': t['picked_tbl'], 'gold_tbl': t['gold_tbl'], 'ts_files': ts}
            g = gold[k]
            row = rows.setdefault(k, {'case': k[0], 'q': k[1], 'set': g['set'], 'qclass': g['qclass'],
                                      'query': g['query'], 'why': g['why'], 'gold_files': g['join']['files'],
                                      'gold_sql': g['join']['sql'], 'source': I['source'], 'runs': []})
            row['runs'].append(run)
    if miss:
        sys.exit('fa-rows: run evidence missing (rsync it into --ev):\n  ' + '\n  '.join(miss))

    with open(out + '.tmp', 'w') as fo:
        for k, row in rows.items():
            S = silo(row['source'])
            t2f = {t['sqlname']: t['file'] for t in json.load(open(f'{S}/schema.prg.json'))['tables'] if t.get('sqlname')}
            R = row['runs']
            row['n_runs'] = len(R)
            row['terms'] = sorted({x for r in R for x in r['terms']})
            row['picked_tbl'] = sorted({x for r in R for x in r['picked_tbl']})
            row['gold_tbl'] = sorted({x for r in R for x in r['gold_tbl']})
            row['picked_files'] = sorted({t2f.get(x, '?' + x) for x in row['picked_tbl']})
            # gold files with 0 picked tables -- in ANY run of this (case,q); file list from gold join
            row['missing_files'] = [f for f in row['gold_files'] if f not in row['picked_files']]
            # per run, too (the union above can hide a file picked in only one run)
            for r in R:
                pf = {t2f.get(x, '?' + x) for x in r['picked_tbl']}
                r['missing_files'] = [f for f in row['gold_files'] if f not in pf]
            if not row['missing_files']:   # every gold file picked in SOME run: keep the per-run union
                row['missing_files'] = sorted({f for r in R for f in r['missing_files']})
            p, n = pp.get(k, (None, 0))
            row['p_pass'] = None if p is None else round(p, 3); row['p_runs'] = n
            row['stab'] = None if p is None else 'never' if p == 0 else 'always' if p == 1 else 'flaky'
            fo.write(json.dumps(row, ensure_ascii=False) + '\n')
    os.replace(out + '.tmp', out)
    n = len(rows); nr = sum(len(r['runs']) for r in rows.values())
    bad = [k for k, r in rows.items() if not r['terms'] or not r['missing_files']]
    print(f'fa-rows: {nr} row-runs -> {n} (case,q) rows -> {out}; rows lacking terms or missing_files: {len(bad)} {bad}',
          file=sys.stderr)


if __name__ == '__main__':
    main()

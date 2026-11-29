#!/usr/bin/env python3
"""p54-steps.py -- plan 93 Phase A: per-run x per-step success table for the
4 S4/p54 half-million-cell cases. Model-free: reads only what the bench kept.

Runs   : every h4.<iter>.onx.r* ledger row for S4/p54-* with started_utc >= SINCE
         (z9k5 onward); last row per (iter, case) wins.
Evidence, first hit wins:
  1. /workspace/askbench-eval/h4.debug/<iter>/S4__<case>/   (non-PASS legs, any box)
  2. c02 pair dir (ledger .run) r<N>/onx/traces/S4__<case>-<hex>/aserver/<uuid>/
     + live session-state/<uuid>/files/prg/ (PASS and FAIL on c02)
Steps  : intent ingest query answer commits ea final  -> ok | bad | absent
Usage  : p54-steps.py [--since 2026-10-10T16:38] [--json]  (markdown on stdout)
"""
import socket
import glob, json, os, re, sys, collections

EVAL = '/workspace/askbench-eval'
DBG = f'{EVAL}/h4.debug'
LEG = '/mnt/c/temp/wserver-leg'
LIVE = '/root/.officeagent-on/copilot/session-state'
CASES = '/workspace/.h4/h4/cases/S4'
STEPS = ['intent', 'ingest', 'query', 'answer', 'commits', 'ea', 'final']
SINCE = '2026-10-10T16:38'
if '--since' in sys.argv:
    SINCE = sys.argv[sys.argv.index('--since') + 1]


def jload(p, d=None):
    try:
        with open(p) as f:
            return json.load(f)
    except Exception:
        return d


def slug(s):
    return re.sub(r'[^a-z0-9]+', '_', s.lower()).strip('_')


def runs():
    out = {}
    for it in sorted(glob.glob(f'{EVAL}/h4.*.onx.r*')):
        m = jload(f'{it}/meta.json', {})
        if (m.get('started_utc') or '') < SINCE:
            continue
        for led in sorted(glob.glob(f'{it}/shard.*/ledger.jsonl')):
            for ln in open(led):
                try:
                    r = json.loads(ln)
                except Exception:
                    continue
                if r.get('case', '').startswith('S4/p54-'):
                    out[(r['iter'], r['case'])] = r
    return list(out.values())


def gold_cols(case):
    """(columns, source sheets) the gold needs -- what query must project."""
    g = jload(f'{CASES}/{case}/gold.json')
    cols, sheets = set(), set()
    if isinstance(g, list):
        for q in g:
            for a in q.get('addr', []):
                cols.add(a['c'])
    elif isinstance(g, dict):
        for f in g.get('formulas', []):
            for s in re.findall(r"'([^']+)'!|\b([A-Za-z_][\w ]*?)!\$?[A-Z]", f.get('src', '')):
                s = (s[0] or s[1]).strip()
                if s:
                    sheets.add(s)
    return cols, sheets


def evidence(r):
    case = r['case'].split('/', 1)[1]
    it = r['iter'][3:]  # strip 'h4.'
    ev = {'case': case, 'src': None}
    leg = f'{DBG}/{it}/S4__{case}'
    if os.path.isdir(leg):
        ev['src'] = 'h4.debug'
        ev['events'] = (glob.glob(f'{leg}/traces/aserver/*/events.jsonl') or [None])[0]
        ev['prg'] = (sorted(glob.glob(f'{leg}/prg/files-*/')) or [None])[0]
        stems = sorted(glob.glob(f'{leg}/*.response.json'))
        ev['stem'] = os.path.basename(stems[0])[:-len('.response.json')] if stems else None
        sk = open(f'{leg}/SKIPPED').read() if os.path.exists(f'{leg}/SKIPPED') else ''
        m = re.search(r'-final\.xlsx (\d+)B', sk)
        ev['final'] = int(m.group(1)) if m else (os.path.getsize(f'{leg}/final.xlsx') if os.path.exists(f'{leg}/final.xlsx') else 0)
        m = re.search(r'case\.prg\.db (\d+)B', sk)
        ev['db'] = int(m.group(1)) if m else None
        return ev
    run, _, box = (r.get('run') or '').partition('@')
    rn = r['iter'].rsplit('.', 1)[1]
    tr = sorted(glob.glob(f'{run}/{rn}/onx/traces/S4__{case}-*/aserver/*/events.jsonl')) if box in ('c02', 'CPC-bazho-XKTT7') or socket.gethostname() == box else []
    if not tr:
        return ev
    ev['src'] = 'pair'
    ev['events'] = tr[-1]
    uuid = tr[-1].split('/')[-2]
    hexid = tr[-1].split('/')[-4].rsplit('-', 1)[1]
    ev['prg'] = (sorted(glob.glob(f'{LIVE}/{uuid}/files/prg/files-*/')) or [None])[0]
    fx = f'{LEG}/S4__{case}-{hexid}-final.xlsx'
    ev['final'] = os.path.getsize(fx) if os.path.exists(fx) else 0
    db = f'{ev["prg"]}case.prg.db' if ev['prg'] else ''
    ev['db'] = os.path.getsize(db) if db and os.path.exists(db) else None
    # stem = first L-server grader call after the session shut down
    end = None
    for ln in open(tr[-1]):
        if '"session.shutdown"' in ln:
            end = json.loads(ln)['timestamp']
    ev['stem'] = None
    if end:
        key = end[:19].replace(':', '-')
        for p in sorted(glob.glob(f'{run}/{rn}/onx/*.response.json')):
            b = os.path.basename(p)
            if b[:19] >= key:
                ev['stem'] = b[:-len('.response.json')]
                break
    return ev


def events(p):
    starts, out = {}, []
    if not p:
        return out
    for ln in open(p):
        try:
            e = json.loads(ln)
        except Exception:
            continue
        d = e.get('data') or {}
        if e.get('type') == 'tool.execution_start':
            starts[d.get('toolCallId')] = (d.get('toolName'), json.dumps(d.get('arguments'))[:4000])
        elif e.get('type') == 'tool.execution_complete':
            name, args = starts.get(d.get('toolCallId'), (None, ''))
            res = d.get('result') or {}
            txt = (res.get('content') if isinstance(res, dict) else str(res)) or ''
            out.append((name, args, bool(d.get('success')), txt + json.dumps(d.get('error') or '')))
    return out


def steps(r, ev):
    s = {k: 'absent' for k in STEPS}
    note = {}
    if r['verdict'] == 'ERROR' and not ev.get('events'):
        return s, {'first': 'infra'}
    evs = events(ev.get('events'))
    asks = [e for e in evs if e[0] == 'bash' and 'prg-ask' in e[1]]
    adir = None
    if ev.get('prg'):
        a = sorted(glob.glob(f'{ev["prg"]}ask/*/'))
        adir = a[-1] if a else None
    # intent
    it = jload(f'{adir}intent.json') if adir else None
    if it and it.get('slots'):
        s['intent'] = 'ok'
    elif asks or adir:
        s['intent'] = 'bad'
    # ingest
    if ev.get('prg'):
        sch = jload(f'{ev["prg"]}schema.prg.json', {}) or {}
        nt = len(sch.get('tables') or [])
        s['ingest'] = 'ok' if os.path.exists(f'{ev["prg"]}.built') and nt > 0 else 'bad'
        note['tables'] = nt
    elif asks:
        s['ingest'] = 'bad'
    # query
    ans = jload(f'{adir}answer.json') if adir else None
    if ans is not None:
        sq = ans.get('sql') or []
        rows = [q.get('rows_returned') or 0 for q in sq]
        sqltxt = ' '.join(open(p).read() for p in glob.glob(f'{adir}[0-9][0-9].sql')).lower()
        gc, gs = gold_cols(ev['case'])
        miss = [c for c in gc if slug(c) not in sqltxt]
        tabs = {q.get('table') or '' for q in sq}
        # only SOURCE sheets count: gold src also cites sheets the model creates
        src = {slug(t.get('sheet') or '') for t in (jload(f'{ev["prg"]}schema.prg.json', {}) or {}).get('tables') or []}
        smiss = [x for x in gs if slug(x) in src and not any(slug(x) in t for t in tabs)]
        note['q'] = f"{len(sq)}q rows={sum(rows)}"
        if miss:
            note['q'] += ' proj-miss=' + ','.join(sorted(miss))
        if smiss:
            note['q'] += ' pick-miss=' + ','.join(sorted(smiss))
        cls = 'pick-miss' if smiss else ('filter-miss' if miss else None)
        note['qclass'] = cls
        s['query'] = 'ok' if sq and all(rows) and not cls else 'bad'
    elif asks:
        s['query'] = 'bad'
    # answer
    ck = jload(f'{adir}check.json') if adir else None
    if ck:
        ob = (ck.get('bytes') or 0) > (ck.get('budget') or 1 << 62)
        note['bytes'] = ck.get('bytes')
        s['answer'] = 'bad' if ob else 'ok'
    elif ans is not None:
        s['answer'] = 'ok'
    elif asks:
        s['answer'] = 'bad'
    # commits
    if adir:
        w = glob.glob(f'{adir}officejs/w-*.js')
        st = jload(f'{adir}officejs/stats.json', {}) or {}
        note['w'] = len(w)
        if w or st.get('chunks'):
            s['commits'] = 'ok'
        elif ans is not None:
            s['commits'] = 'bad'
    # EA write
    ea = [e for e in evs if (e[0] or '').endswith('excel_interact_document')]
    if ea:
        bad = [e for e in ea if not e[2]]
        note['ea'] = f'{len(bad)}/{len(ea)}'
        prop = sum('is not available' in e[3] or "property '" in e[3] for e in bad)
        if prop:
            note['ea'] += f' prop={prop}'
        # bad = the LAST write failed (the model gave up) or >half failed
        s['ea'] = 'bad' if (not ea[-1][2] or len(bad) * 2 > len(ea)) else 'ok'
    # finalize
    if ev.get('src'):
        s['final'] = 'ok' if ev.get('final') else 'bad'
    first = next((k for k in STEPS if s[k] == 'bad'), None)
    if not first:
        first = 'infra' if r['verdict'] == 'ERROR' else ('grade' if r['verdict'] != 'PASS' else '-')
    note['first'] = first
    return s, note


def fmiss(r):
    f = r.get('formula') or {}
    if f:
        m = ';'.join(f"{x.get('sheet')}!{x.get('addr')}" for x in f.get('miss') or [])
        return f"f={f.get('hit')}" + (f" miss={m}" if m else '')
    return f"recall={r.get('recall')}"


def main():
    rows = []
    for r in runs():
        ev = evidence(r)
        s, n = steps(r, ev)
        rows.append((r, ev, s, n))
    rows.sort(key=lambda x: (x[1]['case'], x[0]['iter']))
    if '--json' in sys.argv:
        for r, ev, s, n in rows:
            print(json.dumps({'case': ev['case'], 'iter': r['iter'], 'verdict': r['verdict'],
                              'src': ev['src'], 'stem': ev.get('stem'), **s, **n}))
        return
    print('## (a) case x step success table\n')
    print('| case | run | verdict | grade | intent | ingest | query | answer | commits | EA write | finalize | first bad | evidence notes |')
    print('|---|---|---|---|---|---|---|---|---|---|---|---|---|')
    for r, ev, s, n in rows:
        notes = ' '.join(f'{k}={v}' for k, v in n.items() if k not in ('first',) and v is not None)
        print(f"| {ev['case']} | {r['iter'][3:]} | {r['verdict']} | {fmiss(r)} | "
              + ' | '.join(s[k] for k in STEPS)
              + f" | {n.get('first')} | src={ev['src'] or 'ledger-only'} {notes} |")
    by = collections.defaultdict(list)
    for x in rows:
        by[x[1]['case']].append(x)
    print('\n## (b) first-bad-step histogram per case (non-PASS runs with evidence)\n')
    print('| case | runs | PASS | FAIL | ERROR | ' + ' | '.join(STEPS + ['grade', 'infra', 'no-evidence']) + ' |')
    print('|---|---|---|---|---|' + '---|' * (len(STEPS) + 3))
    hist = {}
    for c, xs in sorted(by.items()):
        h = collections.Counter()
        for r, ev, s, n in xs:
            if r['verdict'] != 'PASS':
                h[n['first'] if ev['src'] else 'no-evidence'] += 1
        hist[c] = h
        v = collections.Counter(r['verdict'] for r, *_ in xs)
        print(f"| {c} | {len(xs)} | {v['PASS']} | {v['FAIL']} | {v['ERROR'] + v['RETRY']} | "
              + ' | '.join(str(h[k]) for k in STEPS + ['grade', 'infra', 'no-evidence']) + ' |')
    print('\n## (c) key step per case\n')
    print('| case | key step | FAILs it flips | why (bad in FAIL vs PASS) |')
    print('|---|---|---|---|')
    for c, xs in sorted(by.items()):
        fails = [x for x in xs if x[0]['verdict'] in ('FAIL', 'ERROR') and x[1]['src']]
        passes = [x for x in xs if x[0]['verdict'] == 'PASS' and x[1]['src']]
        best = None
        for k in STEPS:
            nf = sum(x[2][k] == 'bad' for x in fails)
            pr = sum(x[2][k] == 'bad' for x in passes) / max(1, len(passes))
            flips = nf - pr * len(fails)  # FAILs bad here beyond the PASS base rate
            if nf and (best is None or flips > best[3]):
                best = (k, nf, sum(x[2][k] == 'bad' for x in passes), flips)
        mc = collections.Counter(m for x in fails for m in (x[0].get('formula') or {}).get('miss') and
                                 [f"{y.get('sheet')}!{y.get('addr')}" for y in x[0]['formula']['miss']] or [])
        if best and best[3] >= 1:
            print(f"| {c} | {best[0]} | {best[1]}/{len(fails)} | bad in {best[1]}/{len(fails)} FAIL vs {best[2]}/{len(passes)} PASS (excess {best[3]:.1f}) |")
        else:
            top = ', '.join(f'{k} x{v}' for k, v in mc.most_common(3))
            print(f"| {c} | ea (model-authored formula) | {len(fails)}/{len(fails)} | no pipeline step separates FAIL from PASS "
                  f"(best {best[0] if best else '-'}: {best[1] if best else 0}/{len(fails)} FAIL vs {best[2] if best else 0}/{len(passes)} PASS); "
                  f"grade misses: {top} |")
    print('\n## (d) one FAIL and one PASS run per case, with L-server request stems\n')
    print('| case | FAIL run | FAIL stem | PASS run | PASS stem |')
    print('|---|---|---|---|---|')
    for c, xs in sorted(by.items()):
        f = next((x for x in reversed(xs) if x[0]['verdict'] == 'FAIL' and x[1].get('stem')), None)
        p = next((x for x in reversed(xs) if x[0]['verdict'] == 'PASS' and x[1].get('stem')), None)
        g = lambda x, k: (x[0]['iter'][3:] if k == 0 else x[1]['stem']) if x else '(none on c02/h4.debug)'
        print(f"| {c} | {g(f, 0)} | {g(f, 1)} | {g(p, 0)} | {g(p, 1)} |")


if __name__ == '__main__':
    main()

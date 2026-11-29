#!/usr/bin/env python3
"""regen-116-fixtures.py -- plan 116 B.4: re-point fixtures/116/*.case.json at the table names the CURRENT bin2md
emits (14 B side-by-side block split renames `t` -> `t_b1`, `t_r0` -> `t_b1_r0`, ...).  Value-based, no header names:
each fixture table is built once with B2M_NOSPLIT=1 (the names the fixture was cut on) and once as-is; the old table
maps to the new table whose row multiset over the fixture's key columns
(edge + composite) is identical.  No unique match -> exit 1.
  regen-116-fixtures.py [--dry] [CASE.json ...]      default: every fixtures/116/*.case.json
Env: H116_DS (workbook root, as assert-no-fanout.sh), BIN2MD (default bin2md)."""
import glob, json, os, re, shutil, sqlite3, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
DS = os.environ.get("H116_DS", "/workspace/datasets/CopilotDatasets/evaluation/excel-copilot/suites/shared-tests/data")
B2M = os.environ.get("BIN2MD", "bin2md")
args = [a for a in sys.argv[1:] if a != "--dry"]; dry = "--dry" in sys.argv
files = args or sorted(glob.glob(os.path.join(HERE, "fixtures/116/*.case.json")))

def build(wb, nosplit):
    d = tempfile.mkdtemp(prefix="rg116.")
    shutil.copy(wb, d)
    env = dict(os.environ); env.pop("B2M_NOSPLIT", None)
    if nosplit: env["B2M_NOSPLIT"] = "1"
    subprocess.run([B2M, "--corpus", d], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
    return d, sqlite3.connect(os.path.join(d, "case.prg.db"))

def cols(con, t): return [r[1] for r in con.execute(f'PRAGMA table_info("{t}")')]
def rows(con, t, cs): return sorted(map(repr, con.execute("SELECT " + ",".join(f'"{c}"' for c in cs) + f' FROM "{t}"')))

rc = 0
for f in files:
    c = json.load(open(f)); txt = open(f).read()
    old = sorted({x.split(".", 1)[0] for x in c["edge"][:2]} | {t["table"] for t in c["plan"]["tables"]})
    keys = sorted({k for e in (c["edge"], c["composite"]) for x in e[:2] for k in x.split(".", 1)[1].split("+")})
    od, o = build(os.path.join(DS, c["workbook"]), True); nd, n = build(os.path.join(DS, c["workbook"]), False)
    ntabs = [r[0] for r in n.execute("SELECT name FROM sqlite_master WHERE type='table'")]
    m, hits = {}, {}
    for t in old:
        # the fixture's own key columns (the split moves side-block columns to another _bN, so not the full row)
        ocs = [x for x in keys if x in cols(o, t)]
        if not ocs: print(f"FAIL {c['case']}: {t} not in the NOSPLIT build"); rc = 1; continue
        want = rows(o, t, ocs)
        hits[t] = [u for u in ntabs if set(ocs) <= set(cols(n, u)) and rows(n, u, ocs) == want]
    # value twins (170/173: source_data == source_data2): a table whose name survived keeps it; the rest take what is left
    for t, h in hits.items():
        if t in h: m[t] = t
    for t, h in hits.items():
        if t in m: continue
        h = [u for u in h if u not in m.values()]
        if len(h) != 1: print(f"FAIL {c['case']}: {t} -> {h or 'no value match'}"); rc = 1; continue
        m[t] = h[0]
    shutil.rmtree(od); shutil.rmtree(nd)
    ren = {k: v for k, v in m.items() if k != v}
    print(f"{c['case']}: " + (", ".join(f"{k} -> {v}" for k, v in ren.items()) or "unchanged"))
    if ren and not dry:
        # whole-identifier replace, longest first (t_r0 before t)
        for k in sorted(ren, key=len, reverse=True):
            txt = re.sub(r'(?<![A-Za-z0-9_])' + re.escape(k) + r'(?![A-Za-z0-9_])', ren[k], txt)
        open(f, "w").write(txt)
sys.exit(rc)

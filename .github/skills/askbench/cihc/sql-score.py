#!/usr/bin/env python3
"""sql-score.py -- plan 81 A.1: model-free cihc.24 SQL scoreboard (no LLM in the grader).

  sql-score.py CASE_ID ANSWER_JSON              score one prg-ask answer.json -> one JSON line
  sql-score.py --all --arm keyword|model        run prg-ask.sh on all 24 cases (answers cached
               [--case ID,..] [--fresh]         under $SQL_SCORE_OUT/<arm>/<id>.json, default
                                                /tmp/sql-score), score, print summary last
  sql-score.py --recorded DIR [--label L]       score recorded agent answers
                                                DIR/<S>__<case>/prg/*/ask/*/answer.json
                                                (askbench-eval cihc.debug/z272.onx.rN)

Per case: {case, scen, arm, rounds, tables, rows, bytes, gold_rows, hit_rows, recall, knobs}
  rows   = distinct (table, rowid) the answer returned (cells col=="rowid")
  gold   = (table, rowid) set from the case's gold SQL run on its case.prg.db
           (S1 derivation.sql, S2/S4 gold[].sql, S3 count(*) filter -> rowid); CIH-04 = the
           6 Claims_Source rows of ground truth (= Claims-Raw rowid 1-6); CIH-07 has no row gold -> recall null
  knobs  = why each returned table is as big as it is: whole (filter null, rows>100),
           small_whole (filter null, rows<=100), filtered, join_partner
Summary line: {summary:1, arm, n, p50_bytes, p95_bytes, max_bytes, mean_recall, n_recall,
               rows, gold_rows, hit_rows}
Model arm: PRG_LLM_URL / PRG_LLM_URLS pass through (cj00: PRG_LLM_URL=http://localhost:11434).
"""
import argparse, glob, json, os, re, shutil, sqlite3, subprocess, sys, tempfile
from pathlib import Path
import importlib.util as _ilu
_s = _ilu.spec_from_file_location("answer_cells", os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../prg/answer-cells.py"))
_answer_cells = _ilu.module_from_spec(_s); _s.loader.exec_module(_answer_cells)   # 53 M.2b

HERE = Path(__file__).resolve().parent
PRG_ASK = HERE.parent.parent / "prg" / "prg-ask.sh"
CIH = Path("/workspace/datasets/Context_Intelligence_Harness_Eval_Set_-_10_Cases")
OUT = Path(os.environ.get("SQL_SCORE_OUT", "/workspace/.sqlscore"))  # disk: keyword answers reach 540 MB, /tmp is tmpfs
# CopilotDatasets users/cih/cihc-24 (LFS): canonical CIH-04/07 inputs when the CIH set is not on the box
CD_CIH = Path(os.environ.get("CD_CIHC24", "/workspace/datasets/CopilotDatasets/evaluation/excel-copilot/"
                             "suites/shared-tests/test/cihc-24")) / "files/cih"


def cih(rel):  # CIH set path, else the CD cihc-24 copy (same inputs/ ground_truth/ layout)
    return CIH / rel if (CIH / rel).exists() else CD_CIH / rel
# cihc.24 = all S1-S3 + the 6 ORIGINAL S4 (84d23f2); the 6 S4 added in fd75a72 are not in it
S4_24 = ["soc-15-1241.00_task-18983_v2", "soc-15-2051.02_task-16274_v2", "soc-17-2111.00_task-21880_v2",
         "soc-19-2041.00_task-1520_v1", "soc-19-2043.00_task-18618_v3", "soc-19-4061.00_task-12969_v1"]


def cases():
    out = []
    for cj in sorted(glob.glob(str(HERE / "S[1-4]/*/case.json"))):
        d = Path(cj).parent; s = d.parent.name
        if s == "S4" and d.name not in S4_24:
            continue
        c = json.load(open(cj)); g = json.load(open(d / "gold.json"))
        k = {"scen": s, "id": d.name, "dir": d, "gold": g}
        if s == "S1":
            k["query"] = c["questions"][0]["query"]
            if isinstance(c["inputs"], dict):  # CIH native: this case's files only, no Restricted
                k["files"] = [f for f in c["inputs"]["nativeContext"] if "Restricted" not in f]
                k["corpus"] = None
            else:
                k["corpus"] = str(Path(c["case_dir"]) / "files")
        elif s == "S2":
            k["query"] = c["prompt"]; k["corpus"] = str(Path(c["case_dir"]) / "files")
        elif s == "S3":
            k["query"] = c["turns"][0]["query"]; k["corpus"] = str(Path(c["inputs"][0]).parent)
        else:
            k["query"] = c["query"]; k["corpus"] = str(Path(c["case_dir"]) / "files")
        out.append(k)
    assert len(out) == 24, len(out)
    return out


def corpus(k):
    if k["corpus"]:
        return k["corpus"]
    d = OUT / "corpus" / k["id"]
    if not any(d.glob("*")):
        d.mkdir(parents=True, exist_ok=True)
        for f in k["files"]:
            src = Path(f) if Path(f).exists() else cih("inputs/" + Path(f).name)  # CIH set absent: CD cihc-24 copy
            if src.exists():
                shutil.copy2(src, d / src.name)
    assert any(d.glob("*")), f"no corpus for {k['id']}: need {CIH}/inputs or {CD_CIH}/inputs"
    return str(d)


def q(db, sql):
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in con.execute(sql)]
    finally:
        con.close()


def tname(t):
    return t.strip('"')


def gold_rows(k):
    """(table, rowid) gold set, or None when the case has no row gold."""
    s, g = k["scen"], k["gold"]
    if s == "S1" and "derivation" in g:
        sql = g["derivation"]["sql"]
        m = re.search(r'\bFROM\s+("?[\w]+"?)', sql, re.I)
        return {(tname(m.group(1)), int(r["_row"])) for r in q(g["derivation"]["db"], sql)}
    if s == "S1":  # CIH: no SQL gold
        if k["id"] != "CIH-04":
            return None
        # GT Claims_Source!A2:G7 = the 6 claims (C001-C006) copied from Claims-Raw.xlsx/Claims,
        # whose prg table holds them as rowid 1-6 (sheet row n, header row 1 -> rowid n-1)
        gt = json.load(open(cih("ground_truth/CIH-04-ground-truth.json")))
        src = {int(n) for n in re.findall(r"Claims_Source!A(\d+)", json.dumps(gt))}
        return {("cih_04_claims_raw_xlsx_claims", n - 1) for n in src}
    if s in ("S2", "S4"):
        db = Path(k["corpus"]) / "case.prg.db"
        out = set()
        for f in g:
            sql = f["sql"]
            if s == "S2":
                out |= {(r["tbl"], int(r["_row"])) for r in q(db, sql)}
                continue
            al = dict((a, tname(t)) for t, a in re.findall(r'(?:FROM|JOIN)\s+("?\w+"?)\s+(\w+)', sql, re.I))
            for r in q(db, sql):
                for col, v in r.items():
                    m = re.fullmatch(r"_row_(\w+)", col)
                    if m and v is not None:
                        out.add((al[m.group(1)], int(v)))
        return out
    # S3: every named query filters one table; the count(*) one -> its rowids
    db = Path(k["corpus"]) / "case.prg.db"
    cnt = next(v for v in g["sql"].values() if re.match(r"SELECT count\(\*\)", v, re.I))
    m = re.match(r"SELECT count\(\*\) FROM\s+(\"?\w+\"?)\s+(WHERE .*)$", cnt, re.I | re.S)
    t = tname(m.group(1))
    return {(t, int(r["rowid"])) for r in q(db, f'SELECT rowid FROM "{t}" {m.group(2)}')}


def score(k, ans_path, arm, rounds=None):
    try:
        a = _answer_cells.load(ans_path)   # 53 M.2b: groups -> cells
    except (ValueError, OSError) as e:  # prg-ask failed (empty answer): score it, do not abort the sweep (81/C)
        print(f"sql-score: answer {k['id']}: {e}", file=sys.stderr); a = {"failed": True}
    rows = {(c.get("src"), int(c["v"])) for c in a.get("cells", []) if c.get("col") == "rowid"
            and str(c.get("v", "")).lstrip("-").isdigit()}
    sqls = a.get("sql", [])
    tables = {s.get("table") for s in sqls} | {s.get("join_tbl") for s in sqls if s.get("join_tbl")}
    tables.discard(None)
    knobs = {"whole": 0, "small_whole": 0, "filtered": 0, "join_partner": 0}
    for s in sqls:
        if s.get("join_tbl") or s.get("srcs"):
            knobs["join_partner"] += 1
        elif s.get("filter"):
            knobs["filtered"] += 1
        elif (s.get("rows_total") or 0) > 100:
            knobs["whole"] += 1
        else:
            knobs["small_whole"] += 1
    try:
        gold = gold_rows(k)
    except Exception as e:  # noqa: BLE001
        print(f"sql-score: gold {k['id']}: {e}", file=sys.stderr); gold = None
    hit = len(rows & gold) if gold else None
    if a.get("failed") and gold:
        hit = 0
    # 81/C ruling: a truncated pick (B.2 cite cap, C.4 cap) ADDRESSES every row its WHERE keeps --
    # rows_total is in the answer and the agent reads/aggregates them by SQL.  addr_recall scores that.
    addr = set(rows)
    for s in sqls:
        if s.get("truncated") and s.get("filter") and isinstance(s["filter"], str) and s.get("table") and gold:
            try:
                db = Path(k["corpus"]) / "case.prg.db"
                addr |= {(s["table"], int(r["rowid"])) for r in q(db, f'SELECT t.rowid AS rowid FROM "{s["table"]}" t WHERE {s["filter"]}')}
            except Exception as e:  # noqa: BLE001
                print(f"sql-score: addr {k['id']}: {e}", file=sys.stderr)
    # a gold row in a byte-identical near-copy ("(1)", "v1p4_2": soc-11-9072, soc-17-2061) is reached
    # when the answer addresses a row with the same values -- the agent has that information.
    miss = gold - addr if gold else set()
    if miss and addr and not a.get("failed"):
        try:
            db = Path(k["corpus"]) / "case.prg.db"
            def vals(pairs):
                by = {}
                for t, r in pairs:
                    by.setdefault(t, []).append(r)
                out = {}
                for t, rs in by.items():
                    try:
                        for row in q(db, f'SELECT rowid AS _r, * FROM "{t}" WHERE rowid IN ({",".join(map(str, rs))})'):
                            out[(t, row.pop("_r"))] = tuple(v for c, v in row.items() if c != "rowid")
                    except sqlite3.Error:
                        pass
                return out
            have = set(vals(addr).values())
            addr |= {p for p, v in vals(miss).items() if v in have}
        except Exception as e:  # noqa: BLE001
            print(f"sql-score: copy {k['id']}: {e}", file=sys.stderr)
    ahit = 0 if (a.get("failed") and gold) else (len(addr & gold) if gold else None)
    return {"case": k["id"], "scen": k["scen"], "arm": arm, "by": (a.get("intent") or {}).get("by"),
            **({"failed": True} if a.get("failed") else {}),
            "rounds": rounds, "tables": len(tables), "rows": len(rows),
            "bytes": os.path.getsize(ans_path), "gold_rows": len(gold) if gold else None,
            "hit_rows": hit, "recall": round(hit / len(gold), 3) if gold else None,
            "addr_recall": round(ahit / len(gold), 3) if gold else None, "knobs": knobs}


def run_ask(k, arm, fresh):
    d = OUT / arm; d.mkdir(parents=True, exist_ok=True)
    ans, meta = d / f"{k['id']}.json", d / f"{k['id']}.meta.json"
    if ans.exists() and meta.exists() and not fresh:
        return ans, json.load(open(meta)).get("rounds")
    env = dict(os.environ)
    keep = Path(tempfile.mkdtemp(prefix="sqlscore."))
    if arm == "keyword":
        env["PRG_ASK_NO_MODEL"] = "1"
    else:
        env.pop("PRG_ASK_NO_MODEL", None); env["PRG_ASK_KEEP"] = str(keep)
    with open(ans, "w") as fo, open(d / f"{k['id']}.err", "w") as fe:
        rc = subprocess.run([str(PRG_ASK), corpus(k), k["query"]], stdout=fo, stderr=fe, env=env).returncode
    kept = sorted(p.name for p in keep.rglob("*") if p.is_file())
    # rounds = model plan rounds (plan.N.json, N>=1); calls = + cover/graph-partner + slots (1)
    rounds = len([n for n in kept if re.fullmatch(r"plan\.[1-9]\d*\.json", n)])
    calls = 0 if arm == "keyword" else rounds + len([n for n in kept if n in ("cover.json", "graph.json")]) + 1
    kd = d / f"{k['id']}.keep"; shutil.rmtree(kd, ignore_errors=True); kd.mkdir()
    for p in keep.glob("*.json"):  # plan.N / plan.graph / cover / graph: the knob (why) evidence
        shutil.copy2(p, kd / p.name)
    shutil.rmtree(keep, ignore_errors=True)
    json.dump({"rc": rc, "rounds": rounds, "calls": calls, "kept": kept}, open(meta, "w"))
    return ans, rounds


def pct(v, p):
    v = sorted(v)
    return v[min(len(v) - 1, int(round(p / 100 * (len(v) - 1))))] if v else None


def summary(arm, res):
    b = [r["bytes"] for r in res]
    rc = [r["recall"] for r in res if r["recall"] is not None]
    ac = [r.get("addr_recall") for r in res if r.get("addr_recall") is not None]
    return {"summary": 1, "arm": arm, "n": len(res), "p50_bytes": pct(b, 50), "p95_bytes": pct(b, 95),
            "max_bytes": max(b) if b else None, "mean_recall": round(sum(rc) / len(rc), 3) if rc else None,
            "n_recall": len(rc), "mean_addr_recall": round(sum(ac) / len(ac), 3) if ac else None, "rows": sum(r["rows"] for r in res),
            "gold_rows": sum(r["gold_rows"] or 0 for r in res),
            "hit_rows": sum(r["hit_rows"] or 0 for r in res)}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pos", nargs="*")
    ap.add_argument("--all", action="store_true"); ap.add_argument("--arm", default="keyword")
    ap.add_argument("--case"); ap.add_argument("--fresh", action="store_true")
    ap.add_argument("--recorded"); ap.add_argument("--label")
    o = ap.parse_args()
    K = {k["id"]: k for k in cases()}
    if o.recorded:
        lab = o.label or Path(o.recorded).name; res = []
        for p in sorted(glob.glob(f"{o.recorded}/*__*/prg/*/ask/*/answer.json")):
            cid = Path(p).relative_to(o.recorded).parts[0].split("__", 1)[1]
            if cid in K:
                r = score(K[cid], p, lab); r["answer"] = p; res.append(r); print(json.dumps(r))
        print(json.dumps(summary(lab, res))); return
    if o.all:
        ids = o.case.split(",") if o.case else list(K)
        res = []
        for i in ids:
            ans, rounds = run_ask(K[i], o.arm, o.fresh)
            r = score(K[i], ans, o.arm, rounds); res.append(r); print(json.dumps(r), flush=True)
        print(json.dumps(summary(o.arm, res))); return
    if len(o.pos) != 2:
        ap.error("CASE_ID ANSWER_JSON | --all | --recorded DIR")
    print(json.dumps(score(K[o.pos[0]], o.pos[1], o.arm)))


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""join_gold.py -- plan 73 Phase I: a strong model PROPOSES question + join SQL,
bin2md DECIDES the gold.

Per case:
  1. prompt = utterance (same rule as ask_pick / Phase B)
            + bin2md table/column/type list (files/schema.prg.json; tables that
              sit on a join edge also get 3 sample rows via `bin2md --query`)
            + top 20 join edges from out/joins/<id>.jsonl (Phase H; --joins FILE
              overrides, e.g. a committed fixture)
  2. prg-llm.sh --model M (default claude-opus-5) with a FORCED tool schema:
     1-3 {query, sql, why}; the sql must select `rowid AS _row_<alias>` for
     every joined table.
  3. every sql is run with `bin2md --query files/case.prg.db`.  KEEP iff
       rc 0, 1 <= rows <= 200, and the _row_* columns (header .col=="rowid")
       span >= 2 tables of >= 2 DIFFERENT source files.
  4. each kept row is mapped back to cells (G1 -- facts, not model):
       sheet tables  -> prg-addr.sh rows --sheet S --file F --tbl N  (ord = rowid,
                        ORDINAL, never hdr_row+rowid) -> {file,sheet,a,v}
       pdf/docx/...  -> the {"k":"cell",tbl,r,c} lines of <file>.prg.jsonl, Nth
                        data row by ordinal after hdr_row -> {file,tbl,r,c,v}
     the cells are the selected columns of each joined table (its column 1 if
     only the rowid was selected).  The sidecar value must equal the query
     value; ANY addr that does not resolve drops the question.
  5. one retry: questions that failed (bin2md error / 0 rows / >200 / one file /
     unresolved addr) go back to the model with the reason, once.
  Cache: out/jgold-cache/<sha(prompt+system+schema+model)>.json holds the raw
  tool arguments, so a rerun on unchanged inputs makes 0 model calls (cached=1).
  No join edges -> no model call, no jgold (I.2: case is not challenging; counted).

OUTPUT  out/jgold/<id>.json  (only when >= 1 question is kept)
  [{qid, query, why, sql, files[], tables[], rows, model, cached, addr[], edge}]
  <id> = t<task><ver> keeping the ver's dash (t15595cv-20e52b7f, t22878v2) --
  the same id Phase H uses for out/joins/<id>.jsonl.
stdout, per question: `<id> <qid> cached=<0|1> rows=N files=K addr=A`
        per case:     `<id> proposed=P kept=K dropped=D(reason=r:n,...) model=M`
        last:         `TOTAL cases=N jgold=J questions=Q model_calls=M cached=C no_edges=E`

USAGE
  join-gold.sh CASE [--joins FILE] [--model M]
  join-gold.sh --cases FILE [--shard i/N] [-j J] [--model M]
Env: ASKBENCH_OUT, ASKBENCH_CASES, ASKBENCH_LLM, PRG_LLM_URL.
Exit: 0 ok; 2 usage / case not found.
"""
import argparse, glob, hashlib, json, os, re, subprocess, sys, tempfile, time, random
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import ask_pick as ap  # noqa: E402  (utterance/workbook rules, llm_url probe, case resolution)

OUT = ap.OUT
ADDR = os.path.join(HERE, "..", "prg", "prg-addr.sh")
BIN2MD = os.environ.get("BIN2MD", "bin2md")
MODEL_DEFAULT = "claude-opus-5"
TOP_EDGES = 20
MAX_TABLES = 60
MAX_ROWS = 200

TOOL_SCHEMA = {
    "type": "object",
    "properties": {
        "questions": {
            "type": "array", "minItems": 1, "maxItems": 3,
            "items": {
                "type": "object",
                "properties": {
                    "query": {"type": "string",
                              "description": "The question a user would type, in the user's voice. "
                                             "Answering it must need BOTH files of the join."},
                    "sql": {"type": "string",
                            "description": "ONE SQLite SELECT over the listed tables that computes the "
                                           "answer. It MUST select `<alias>.rowid AS _row_<alias>` for "
                                           "EVERY joined table, select the compared/answer columns "
                                           "plainly (no expressions on them), and return 1..200 rows."},
                    "why": {"type": "string",
                            "description": "One line: which cross-file relation this tests and why "
                                           "no single file answers it."},
                },
                "required": ["query", "sql", "why"],
            },
        }
    },
    "required": ["questions"],
}

SYSTEM = (
    "You mine CHALLENGING benchmark questions for a spreadsheet/document Q&A agent. "
    "A question is only acceptable if its answer REQUIRES joining rows from two or more "
    "DIFFERENT source files (e.g. a pdf table against an xlsx sheet, a csv against a "
    "workbook), ideally where the join columns have different names or need "
    "normalisation (spacing, commas, case). Prefer reconciliation / discrepancy / "
    "lookup-across-files questions that a user in this workflow would really ask. "
    "Single-file questions are worthless. For each question write ONE SQLite SELECT "
    "over the given tables (use the exact sqlnames) that returns the evidence rows; "
    "select `<alias>.rowid AS _row_<alias>` for EVERY table in the FROM/JOIN, select "
    "the answer columns as plain column references, keep the result between 1 and 200 "
    "rows. Use the listed join edges (they are executed value overlaps); when the edge "
    "says exact_n=0 use its norm expression on both sides. Return 1-3 questions via the tool.")

# B2 (plan 74 D3): one more call per case for the classes the free proposal almost never
# yields (pilot 24 cases: agg 1/62, negative 0/62).  Same bar: bin2md decides the gold.
KINDS = ("agg", "negative", "multi-file", "xtype")
AGG_RE = re.compile(r"GROUP\s+BY|\b(SUM|COUNT|AVG|TOTAL|MIN|MAX)\s*\(", re.I)
CLASS_SCHEMA = {
    "type": "object",
    "properties": {
        "questions": {
            "type": "array", "minItems": 1, "maxItems": 3,
            "items": {
                "type": "object",
                "properties": {
                    "kind": {"type": "string", "enum": list(KINDS)},
                    "query": {"type": "string", "description": "The question in the user's voice."},
                    "sql": {"type": "string",
                            "description": "EVIDENCE SQL: one SQLite SELECT returning 1..200 rows that "
                                           "selects `<alias>.rowid AS _row_<alias>` for EVERY joined "
                                           "table (>=2 files; >=3 files for multi-file) and the "
                                           "compared/answer columns plainly."},
                    "answer_sql": {"type": "string",
                                   "description": "agg: the aggregate SELECT (GROUP BY/SUM/COUNT/AVG over "
                                                  "the same join) that computes the answer, 1..200 rows. "
                                                  "negative: the literal lookup SELECT, MUST return 0 rows. "
                                                  "multi-file: omit."},
                    "why": {"type": "string"},
                },
                "required": ["kind", "query", "sql", "why"],
            },
        }
    },
    "required": ["questions"],
}
CLASS_SYSTEM = (
    "You mine CHALLENGING benchmark questions for a spreadsheet/document Q&A agent; every "
    "question must need rows from two or more DIFFERENT source files. Propose exactly one "
    "question of each requested kind:\n"
    "- agg: an aggregate over a cross-file join (total/count/average per group, e.g. total "
    "invoiced per vendor in the pdf vs the ledger xlsx). answer_sql computes it with GROUP BY/"
    "SUM/COUNT/AVG; sql is the EVIDENCE: the same join WITHOUT aggregation, one row per "
    "contributing row pair, plain `<alias>.rowid AS _row_<alias>` (never MIN/GROUP_CONCAT of "
    "rowid).\n"
    "- negative: a cross-file lookup whose true answer is 'there is none' (an item of file A "
    "that has NO match in file B, a value that does not reconcile). answer_sql is the literal "
    "lookup and MUST return 0 rows; sql is the EVIDENCE an analyst shows to prove the absence: "
    "the rows of BOTH files that were checked (e.g. the file-A item and the file-B rows of the "
    "same account/vendor/date via a broader key), 1..200 rows.\n"
    "- multi-file: a question whose join chains THREE or more different files.\n"
    "- xtype: a question joining a DOCUMENT (pdf/docx/txt) table to a SPREADSHEET (xlsx/csv); "
    "the _row_<alias> rowids must come from one of each.\n"
    "Use the exact sqlnames, select `<alias>.rowid AS _row_<alias>` for EVERY table in the "
    "FROM/JOIN, select the answer columns as plain column references. Use the listed join edges "
    "(executed value overlaps); when an edge says exact_n=0 use its norm expression on both sides.")


# ---------------------------------------------------------------- ids / inputs
def jid(case):
    """t<task><ver>, ver keeps its dash: soc-.._task-15595_cv-20e52b7f -> t15595cv-20e52b7f."""
    m = re.search(r"_task-(\d+)_(.+)$", case)
    return "t%s%s" % (m.group(1), re.sub(r"[^A-Za-z0-9-]", "", m.group(2))) if m else case


def load_schema(fdir):
    try:
        return json.load(open(os.path.join(fdir, "schema.prg.json")))
    except (OSError, ValueError):
        return {"tables": []}


def bquery(db, sql):
    """Run sql with bin2md --query. -> (rc, header[list of {v,src,col}], rows[list of dict c->v], err)."""
    try:
        r = subprocess.run([BIN2MD, "--query", db, sql], capture_output=True, text=True,
                           errors="replace", timeout=60)
    except subprocess.TimeoutExpired:
        return 124, [], [], "bin2md --query timeout"
    if r.returncode != 0:
        return r.returncode, [], [], (r.stderr.strip() or "rc=%d" % r.returncode)[:400]
    hdr, rows = {}, {}
    for ln in r.stdout.splitlines():
        if not ln.strip():
            continue
        x = json.loads(ln)
        if x["r"] == 1:
            hdr[x["c"]] = x
        else:
            rows.setdefault(x["r"], {})[x["c"]] = x.get("v")
    return 0, [hdr[c] for c in sorted(hdr)], [rows[r] for r in sorted(rows)], ""


def load_edges(path):
    out = []
    if path and os.path.exists(path):
        for ln in open(path):
            ln = ln.strip()
            if ln:
                try:
                    out.append(json.loads(ln))
                except ValueError:
                    pass
    out.sort(key=lambda e: -(e.get("score") or 0))
    return out


def edge_s(e):
    a, b = e.get("a", {}), e.get("b", {})
    return ("%s.%s [%s, %s, type %s]  <->  %s.%s [%s, %s, type %s]  exact_n=%s norm_n=%s%s score=%s"
            % (a.get("tbl"), a.get("col"), a.get("name"), a.get("file"), a.get("type"),
               b.get("tbl"), b.get("col"), b.get("name"), b.get("file"), b.get("type"),
               e.get("exact_n"), e.get("norm_n"),
               (" norm=" + e["norm"]) if e.get("norm") else "", e.get("score")))


def table_lines(schema, db, edge_tbls):
    lines = []
    tbls = [t for t in schema.get("tables", []) if t.get("sqlname")]
    tbls.sort(key=lambda t: t["sqlname"] not in edge_tbls)  # edge tables first
    for t in tbls[:MAX_TABLES]:
        cols = ", ".join("%s:%s(%s)" % (c.get("sqlname"), c.get("type", "?"), c.get("name"))
                         for c in t.get("columns", []) if c.get("sqlname"))
        lines.append("%s | file=%s | sheet=%s | rows=%s\n  cols: %s"
                     % (t["sqlname"], t.get("file"), t.get("sheet") or "-",
                        (t.get("shape") or {}).get("rows"), cols))
        if t["sqlname"] in edge_tbls:
            rc, h, rows, _ = bquery(db, 'SELECT * FROM "%s" LIMIT 3' % t["sqlname"])
            if rc == 0:
                for row in rows:
                    lines.append("  e.g. " + " | ".join(
                        "%s=%s" % (hh["v"], str(row.get(i + 1, ""))[:40]) for i, hh in enumerate(h)))
    return lines


def build_prompt(utt, wb, tlines, edges):
    return ("UTTERANCE (the user's own words in this case):\n%s\n\nWORKBOOK open: %s\n\n"
            "TABLES (sqlname | source file | sheet | data rows; cols sqlname:type(header)):\n%s\n\n"
            "JOIN EDGES mined by bin2md (value overlap, executed; best first):\n%s\n\n"
            "Propose the 1-3 most challenging cross-file questions with their SQL."
            % (utt, wb or "(none)", "\n".join(tlines) or "(none)",
               "\n".join(edge_s(e) for e in edges) or "(none)"))


# ---------------------------------------------------------------- model + cache
RL_TRIES = int(os.environ.get("ASKBENCH_RL_TRIES", "30"))


def model_call(prompt, model, st, system=None, schema=None, tool="propose_join_questions"):
    system, schema = system or SYSTEM, schema or TOOL_SCHEMA
    key = hashlib.sha256((prompt + "\0" + system + "\0" + json.dumps(schema, sort_keys=True)
                          + "\0" + model).encode()).hexdigest()
    cpath = os.path.join(OUT, "jgold-cache", key + ".json")
    if os.path.exists(cpath):
        st["cached"] += 1
        return json.load(open(cpath)), 1, ""
    url = ap.llm_url()
    if not url:
        return None, 0, "model_unavailable"
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as fh:
        json.dump(schema, fh)
        sp = fh.name
    fails = 0
    for attempt in range(RL_TRIES):  # proxy: content=null (rc 3) -> 1 retry; rate_limited -> back off
        st["calls"] += 1
        r, err = _llm(prompt, model, sp, system, tool)
        if r is not None and r.returncode == 0:
            break
        m = r is not None and re.search(r'"retry_after_s":\s*(\d+)', r.stderr or "")
        if m:
            st["rate_limited"] = st.get("rate_limited", 0) + 1
            time.sleep(min(int(m.group(1)), 120) + random.uniform(1, 15))
            continue
        fails += 1
        if fails >= 2:
            break
    os.unlink(sp)
    if r is None:
        return None, 0, err
    if r.returncode != 0:
        return None, 0, "model_rc%d" % r.returncode
    try:
        ans = json.loads(r.stdout)
    except ValueError:
        return None, 0, "model_nonjson"
    os.makedirs(os.path.dirname(cpath), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(cpath))
    with os.fdopen(fd, "w") as fh:
        json.dump(ans, fh, indent=1, sort_keys=True)
    os.replace(tmp, cpath)
    return ans, 0, ""


def _llm(prompt, model, sp, system, tool):
    url = ap.llm_url()
    try:
        return subprocess.run(["bash", ap.LLM, "-", "--system", system, "--max-tokens", "4000",
                            "--model", model, "--tool-schema", sp, "--tool-name", tool],
                           input=prompt, env=dict(os.environ, PRG_LLM_URL=url),
                           capture_output=True, text=True, timeout=300), ""
    except subprocess.TimeoutExpired:
        return None, "model_timeout"


# ---------------------------------------------------------------- addressing (G1)
def same(a, b):
    if a is None or b is None:
        return False
    a, b = " ".join(str(a).split()), " ".join(str(b).split())
    if a == b:
        return True
    try:
        return abs(float(a) - float(b)) < 1e-9
    except ValueError:
        return False


class Addresser:
    """rowid -> cells, per (table).  Sheet tables via prg-addr.sh rows (ordinal);
    others via the k=cell lines of the sidecar, Nth data row by ordinal."""

    def __init__(self, fdir, schema):
        self.fdir = fdir
        self.by_sql = {t["sqlname"]: t for t in schema.get("tables", []) if t.get("sqlname")}
        self.memo = {}

    def rows(self, sqlname):
        if sqlname in self.memo:
            return self.memo[sqlname]
        t = self.by_sql[sqlname]
        out = {}
        if t.get("sheet"):
            r = subprocess.run(["bash", ADDR, "rows", self.fdir, "--sheet", t["sheet"],
                                "--file", t["file"] + ".prg.jsonl", "--tbl", str(t["tbl"])],
                               capture_output=True, text=True, timeout=120)
            for ln in r.stdout.splitlines():
                x = json.loads(ln)
                out[x["ord"]] = {c["c"]: (c.get("a"), c.get("v"), None) for c in x["cells"]}
        else:
            hdr = t.get("hdr_row") or 0
            byr = {}
            with open(os.path.join(self.fdir, t["file"] + ".prg.jsonl")) as fh:
                for ln in fh:
                    if '"k":"cell"' not in ln:
                        continue
                    x = json.loads(ln)
                    if x.get("tbl") == t["tbl"] and x.get("r", 0) > hdr:
                        byr.setdefault(x["r"], {})[x["c"]] = (None, x.get("v"), x["r"])
            for k, r in enumerate(sorted(byr), 1):
                out[k] = byr[r]
        self.memo[sqlname] = out
        return out

    def cell(self, sqlname, rowid, colname, qv):
        """-> addr dict or (None, reason)."""
        t = self.by_sql.get(sqlname)
        if t is None:
            return None, "unknown_table"
        col = next((c for c in t.get("columns", []) if c.get("sqlname") == colname), None)
        if col is None:
            return None, "unknown_column"
        try:
            row = self.rows(sqlname).get(int(rowid))
        except (OSError, ValueError, subprocess.SubprocessError):
            return None, "addr_error"
        if not row or col["col"] not in row:
            return None, "addr_missing"
        a, v, r = row[col["col"]]
        if qv is not None and not same(v, qv):
            return None, "addr_value_mismatch"
        if t.get("sheet"):
            if not a:
                return None, "addr_no_a1"
            return {"file": t["file"], "sheet": t["sheet"], "a": a, "v": v}, ""
        return {"file": t["file"], "tbl": t["tbl"], "r": r, "c": col["col"], "v": v}, ""


# ---------------------------------------------------------------- judge one sql
def id_anchor(sql, hdr, rows, toks):
    """G-seed-1: the question names an id (`werner 4471902`) -> gold rows must carry
    it.  Rows that match only on a looser OR-clause (name LIKE 'WERNER%' pulls the
    patient's other accounts) are cut by wrapping the SQL; provenance survives.
    -> (sql, dropped_n) or (None, 0) when no row carries any id."""
    keep = [r for r in rows if any(ap.norm_v(v) in toks for v in r.values())]
    if len(keep) == len(rows):
        return sql, 0
    if not keep:
        return None, 0
    cols = [h["v"] for h in hdr if not str(h.get("v", "")).startswith("_row_")]
    lits = ",".join("'%s'" % t for t in toks)
    cond = " OR ".join("CAST(\"%s\" AS TEXT) IN (%s)" % (c.replace('"', '""'), lits) for c in cols)
    return "SELECT * FROM (%s) WHERE %s" % (sql, cond), len(rows) - len(keep)


def judge(q, db, addr, edges):
    g, why, err = _judge(q, db, addr, edges)
    kind = q.get("kind")
    if g is None or kind not in KINDS:
        return g, why, err
    # B2 class bar, decided by bin2md + the kept gold, never by the model's label
    asql = " ".join(str(q.get("answer_sql", "")).split())
    if kind == "agg":
        if not AGG_RE.search(asql or g["sql"]):
            return None, "agg_no_aggregate", "kind=agg but answer_sql has no GROUP BY/SUM/COUNT/AVG"
        if asql:
            rc, _, rows, e2 = bquery(db, asql)
            if rc != 0:
                return None, "agg_sql_error", e2
            if not 1 <= len(rows) <= MAX_ROWS:
                return None, "agg_rows", "answer_sql returned %d rows (need 1..%d)" % (len(rows), MAX_ROWS)
            g = dict(g, answer_sql=asql, answer_rows=len(rows))
    if kind == "xtype" and not ap.is_xtype(g["files"]):
        return None, "xtype_no_doc", "kind=xtype but the rowids span %s" % ",".join(g["files"])
    if kind == "multi-file" and len(g["files"]) < 3:
        return None, "multi_lt3", "kind=multi-file but the rowids span %d files" % len(g["files"])
    if kind == "negative":
        if not asql:
            return None, "neg_no_answer_sql", "kind=negative needs answer_sql"
        rc, _, rows, e2 = bquery(db, asql)
        if rc != 0:
            return None, "neg_sql_error", e2
        if rows:
            return None, "neg_rows", "answer_sql returned %d rows; a negative must return 0" % len(rows)
        g = dict(g, negative=True, answer_sql=asql, answer_rows=0)
    g["kind"] = kind
    return g, "", ""


def _judge(q, db, addr, edges):
    sql = " ".join(str(q.get("sql", "")).split())
    if not sql:
        return None, "empty_sql", ""
    rc, hdr, rows, err = bquery(db, sql)
    if rc != 0:
        return None, "sql_error", err
    toks = ap.id_tokens(q.get("query", ""))
    if toks and rows:
        sql2, cut = id_anchor(sql, hdr, rows, toks)
        if sql2 is None:
            return None, "id_unanchored", ("the question names %s but no gold row carries it"
                                           % ",".join(toks))
        if cut:
            sql = sql2
            rc, hdr, rows, err = bquery(db, sql)
            if rc != 0:
                return None, "sql_error", err
    if not rows:
        return None, "rows0", "the query returned 0 rows"
    if len(rows) > MAX_ROWS:
        return None, "rows_gt200", "the query returned %d rows (> %d)" % (len(rows), MAX_ROWS)
    rid = [(i + 1, h["src"]) for i, h in enumerate(hdr)
           if h.get("col") == "rowid" and str(h.get("v", "")).startswith("_row_") and h.get("src")]
    tables = list(dict.fromkeys(s for _, s in rid))
    unknown = [s for s in tables if s not in addr.by_sql]
    if unknown:
        return None, "unknown_table", "rowid of unknown table %s" % unknown[0]
    files = list(dict.fromkeys(addr.by_sql[s]["file"] for s in tables))
    if len(tables) < 2 or len(files) < 2:
        return None, "single_file", ("the _row_* columns span %d table(s) of %d file(s); need "
                                     ">=2 tables of >=2 different files" % (len(tables), len(files)))
    cells = []
    for row in rows:
        for c, src in rid:
            if row.get(c) is None:
                continue  # outer-join miss: no row on that side
            sel = [(i + 1, h["col"]) for i, h in enumerate(hdr)
                   if h.get("src") == src and h.get("col") not in (None, "rowid")]
            if not sel:
                fc = addr.by_sql[src]["columns"][0]["sqlname"]
                sel = [(None, fc)]
            for i, colname in sel:
                a, why = addr.cell(src, row[c], colname, row.get(i) if i else None)
                if a is None:
                    if i and row.get(i) is None:
                        continue  # NULL selected value: empty cell, nothing to pin
                    return None, why, "%s rowid %s col %s did not resolve to a source cell (%s)" % (
                        src, row[c], colname, why)
                cells.append(a)
    seen, uniq = set(), []
    for a in cells:
        k = json.dumps(a, sort_keys=True)
        if k not in seen:
            seen.add(k)
            uniq.append(a)
    if not uniq:
        return None, "no_addr", "no cell resolved"
    # 73 L.1: a join file with 0 gold cells makes per-file recall 0 for every answer
    # (unanswerable, not hard) -> drop, like an addr that does not resolve.
    silent = [f for f in files if not any(a.get("file") == f for a in uniq)]
    if silent:
        return None, "file_no_addr", ("no selected column of %s resolved a cell; select a value "
                                      "column of every joined file" % silent[0])
    ts = set(tables)
    edge = ap.sql_edge(sql, tables, lambda t: addr.by_sql.get(t, {}).get("file"), edges) \
        or next((e for e in edges if {e.get("a", {}).get("tbl"), e.get("b", {}).get("tbl")} <= ts), None)
    return {"sql": sql, "files": files, "tables": tables, "rows": len(rows),
            "addr": uniq, "edge": edge}, "", ""


# ---------------------------------------------------------------- per case
def mine(case, joins, model):
    """one case; an exception is counted as dropped=error, never kills the pool."""
    try:
        return _mine(case, joins, model)
    except Exception as e:  # noqa: BLE001
        print("join-gold: %s: %s: %s" % (case, type(e).__name__, e), file=sys.stderr)
        return jid(case), [], {"calls": 0, "cached": 0, "proposed": 0,
                               "dropped": {"error": 1}, "no_edges": 0}


def _mine(case, joins, model):
    cdir = os.path.join(ap.CORPUS, case)
    fdir = os.path.join(cdir, "files")
    db = os.path.join(fdir, "case.prg.db")
    cid = jid(case)
    st = {"calls": 0, "cached": 0, "proposed": 0, "dropped": {}, "no_edges": 0}
    edges = load_edges(joins or os.path.join(OUT, "joins", cid + ".jsonl"))
    edges = [e for e in edges if e.get("a", {}).get("file") != e.get("b", {}).get("file")
             and (e.get("exact_n") or 0) + (e.get("norm_n") or 0) > 0][:TOP_EDGES]
    if not edges or not os.path.exists(db):
        st["no_edges"] = 1
        st["dropped"]["no_join_edges" if os.path.exists(db) else "no_db"] = 1
        return cid, [], st
    meta = json.load(open(os.path.join(cdir, "meta.json")))
    utt, wb = ap.utterance(case, meta, cdir)
    wb = ap.workbook(meta, wb)
    schema = load_schema(fdir)
    etbls = {e["a"]["tbl"] for e in edges} | {e["b"]["tbl"] for e in edges}
    prompt = build_prompt(utt, wb, table_lines(schema, db, etbls), edges)
    addr = Addresser(fdir, schema)

    kept, failed = [], []

    def run(ans, cached):
        qs = ans.get("questions") if isinstance(ans, dict) else None
        if isinstance(qs, str):  # some models return the array JSON-encoded as a string
            try:
                qs = json.loads(qs)
            except ValueError:
                qs = None
        for q in (qs if isinstance(qs, list) else [])[:3]:
            st["proposed"] += 1
            if not isinstance(q, dict):  # model returned a bare string / list item
                st["dropped"]["bad_shape"] = st["dropped"].get("bad_shape", 0) + 1
                continue
            g, why, err = judge(q, db, addr, edges)
            if g is None:
                if q.get("kind") in KINDS:
                    why_k = "%s/%s" % (q["kind"], why)
                    st["dropped"][why_k] = st["dropped"].get(why_k, 0) + 1
                else:
                    st["dropped"][why] = st["dropped"].get(why, 0) + 1
                failed.append((q, why, err))
                continue
            if any(k["sql"] == g["sql"] for k in kept):
                st["dropped"]["dup_sql"] = st["dropped"].get("dup_sql", 0) + 1
                continue
            kept.append(dict(qid="", query=" ".join(str(q.get("query", "")).split()),
                             why=str(q.get("why", "")), model=model, cached=cached, **g))

    ans, cached, err = model_call(prompt, model, st)
    if ans is None:
        st["dropped"][err] = 1
        return cid, [], st
    run(ans, cached)
    if failed and len(kept) < 3:
        fb = "\n\n".join("QUESTION: %s\nSQL: %s\nREJECTED (%s): %s" % (
            q.get("query", ""), q.get("sql", ""), why, err) for q, why, err in failed)
        failed.clear()
        retry = (prompt + "\n\nYOUR PREVIOUS PROPOSALS FAILED when bin2md executed them:\n\n"
                 + fb + "\n\nFix them (or propose different cross-file questions) so each SQL "
                 "runs, returns 1-200 rows, and selects _row_<alias> rowids of tables from >= 2 files.")
        ans2, cached2, err2 = model_call(retry, model, st)
        if ans2 is not None:
            run(ans2, cached and cached2)
        else:
            st["dropped"][err2] = st["dropped"].get(err2, 0) + 1
    kept = kept[:3]
    # B2: one class call for the D3 kinds this case's kept set lacks (+1 retry on rejects)
    if os.environ.get("ASKBENCH_CLASSES", "1") != "0":
        efiles = [t.get("file") or "" for t in schema.get("tables", [])]
        nfiles = len({e["a"].get("file") for e in edges} | {e["b"].get("file") for e in edges})
        want = [k for k in KINDS if not (
            (k == "agg" and any(AGG_RE.search(q["sql"]) for q in kept))
            or (k == "multi-file" and (nfiles < 3 or any(len(q["files"]) >= 3 for q in kept)))
            or (k == "xtype" and (not ap.is_xtype(efiles) or any(ap.is_xtype(q["files"]) for q in kept))))]
        if want:
            base = len(kept)
            cp = prompt.replace("Propose the 1-3 most challenging cross-file questions with their SQL.",
                                "Propose one question of EACH kind: %s." % ", ".join(want))
            ans, c1, err = model_call(cp, model, st, CLASS_SYSTEM, CLASS_SCHEMA, "propose_class_questions")
            if ans is None:
                st["dropped"][err] = st["dropped"].get(err, 0) + 1
            else:
                run(ans, c1)
                if failed:
                    fb = "\n\n".join("KIND: %s\nQUESTION: %s\nSQL: %s\nANSWER_SQL: %s\nREJECTED (%s): %s" % (
                        q.get("kind"), q.get("query", ""), q.get("sql", ""), q.get("answer_sql", ""),
                        why, err) for q, why, err in failed)
                    failed.clear()
                    retry = (cp + "\n\nYOUR PREVIOUS PROPOSALS FAILED when bin2md executed them:\n\n"
                             + fb + "\n\nFix them: each sql runs, returns 1-200 rows with _row_<alias> "
                             "rowids of tables from >= 2 files; a negative's answer_sql returns 0 rows.")
                    ans2, c2, err2 = model_call(retry, model, st, CLASS_SYSTEM, CLASS_SCHEMA,
                                                "propose_class_questions")
                    if ans2 is not None:
                        run(ans2, c1 and c2)
            st["class_kept"] = len(kept) - base
    for k, q in enumerate(kept, 1):
        q["qid"] = "j%d" % k
    return cid, kept, st


def write(cid, kept):
    if not kept:
        return
    d = os.path.join(OUT, "jgold")
    os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=d)
    with os.fdopen(fd, "w") as fh:
        json.dump(kept, fh, indent=1, ensure_ascii=False)
        fh.write("\n")
    os.replace(tmp, os.path.join(d, cid + ".json"))


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("cases", nargs="*")
    p.add_argument("--cases", dest="cases_file")
    p.add_argument("--joins", help="join edges jsonl (default out/joins/<id>.jsonl); single case only")
    p.add_argument("--model", default=os.environ.get("ASKBENCH_JMODEL", MODEL_DEFAULT))
    p.add_argument("--shard", default="1/1")
    p.add_argument("-j", type=int, default=4)
    a = p.parse_args()
    args = list(a.cases)
    if a.cases_file:
        args += open(a.cases_file).read().splitlines()
    try:
        cases = [c for c in (ap.resolve_case(x) for x in args) if c]
    except SystemExit as e:
        print(str(e).replace("ask-pick", "join-gold"), file=sys.stderr)
        sys.exit(2)
    if not cases:
        p.error("no cases (use CASE ... or --cases FILE)")
    if a.joins and len(cases) != 1:
        p.error("--joins needs exactly one case")
    i, n = (int(x) for x in a.shard.split("/"))
    cases = [c for k, c in enumerate(cases) if k % n == i - 1]
    with ThreadPoolExecutor(max(1, a.j)) as ex:
        results = list(ex.map(lambda c: mine(c, a.joins, a.model), cases))
    tot = {"calls": 0, "cached": 0, "no_edges": 0, "rate_limited": 0}
    nq = nj = 0
    for cid, kept, st in results:
        write(cid, kept)
        for k in tot:
            tot[k] += st.get(k, 0)
        nj += bool(kept)
        for q in kept:
            nq += 1
            print("%s %s cached=%s rows=%d files=%d addr=%d" % (
                cid, q["qid"], q["cached"], q["rows"], len(q["files"]), len(q["addr"])))
        dr = ",".join("%s:%d" % kv for kv in sorted(st["dropped"].items())) or "-"
        print("%s proposed=%d kept=%d dropped=%d(reason=%s) model=%s" % (
            cid, st["proposed"], len(kept), sum(st["dropped"].values()), dr, a.model))
    print("TOTAL cases=%d jgold=%d questions=%d model_calls=%d cached=%d no_edges=%d rate_limited=%d"
          % (len(results), nj, nq, tot["calls"], tot["cached"], tot["no_edges"], tot["rate_limited"]))


if __name__ == "__main__":
    main()

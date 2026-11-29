#!/usr/bin/env python3
"""ask_pick.py -- plan 73 Phase D: pick 1-3 best questions per case.

THE ONLY LLM STAGE of askbench.  Per case it hands prg-llm.sh (the lserver
proxy, tool-schema FORCED) three things and nothing else:
  1. the utterance          (out/utter.tsv col 2 if Phase B wrote it, else the
                             same rule B uses: quoted in_app_phrasing >= 15
                             chars, else requirement.md `## Prompt`, else .query)
  2. the bin2md table list   (files/schema.prg.json: file / sheet / sqlname / columns)
  3. the gold facts          (out/gold/<id>.json from Phase C: fid kind claim addr)
and it must return 1-3 questions, each naming the fids it tests.

REJECTION.  A question whose fids are empty or not all in gold is rejected
(counted on stdout).  If every question is rejected, or the model is
unreachable (prg-llm exit 3), the case falls back to the model-free row.
MODEL-FREE ROW.  A case with no gold (or empty gold) gets ONE question = the
utterance, fids [], model "none" -- no model call.

CACHE.  key = sha256(prompt + schema-of-the-tool + model); the raw tool-call
arguments are stored at out/qcache/<key>.json, so a rerun on unchanged inputs
makes 0 model calls and prints cached=1.

OUTPUT.  out/questions.jsonl, one row per question (contract writer D):
  {id, qid, query, workbook, fids[], why, model, cached}
Rows for the cases processed replace that case's old rows; other cases' rows
are kept (shards merge under an flock), sorted by id,qid.
stdout: `<id> <qid> cached=<0|1|-> model=<m> fids=<a,b>` per question, then
`TOTAL cases=N questions=Q model_calls=M cached=C rejected=R fallback=F`.

CHALLENGE (plan 73 J.1, G7 hard bar).  --challenge [--jgold DIR] (default
out/jgold): questions come ONLY from DIR/<id>.json (Phase I join gold); no
model call.  A case with no jgold is skipped and counted skipped_single_file; a
jgold entry whose files<2 is never emitted (counted rejected).  Each row adds
  join:{files[],sql,score,class,jgold,edge}, challenge:true, fids:=[jgold qid]
score = 2*xtype + 2*xname + 3*(exact_n==0 and norm_n>0) + 1*(pdf side) + (n_files-2)
(exact_n/norm_n from the jgold edge, else the matching out/joins/<id>.jsonl line);
class = "+"-joined hard classes (xtype|xname|norm), "plain" if none.  Top 2 per
case by score.  In challenge mode questions.jsonl keeps ONLY challenge rows
(single-file rows of earlier runs are dropped: they fail the hard bar).

USAGE
  ask_pick.py --cases FILE [--shard i/N] [-j J]   FILE: case dir names or ids, one per line
  ask_pick.py CASE ...
  ask_pick.py --challenge [--jgold DIR] --cases FILE
Exit: 0 ok; 2 usage / case not found.
"""
import argparse, csv, fcntl, hashlib, json, os, re, subprocess, sys, tempfile, threading
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
CORPUS = os.environ.get("ASKBENCH_CASES",
                        "/workspace/datasets/microcosmo/crossapp-cases-1224/cases")
OUT = os.environ.get("ASKBENCH_OUT", os.path.join(HERE, "out"))
LLM = os.environ.get("ASKBENCH_LLM",
                     os.path.join(HERE, "..", "prg", "prg-llm.sh"))
MODEL = os.environ.get("PRG_LLM_MODEL", "claude-sonnet-4-5")
CLAIM_MAX = 220
MAX_FACTS = 40
MAX_TABLES = 40

TOOL_SCHEMA = {
    "type": "object",
    "properties": {
        "questions": {
            "type": "array", "minItems": 1, "maxItems": 3,
            "items": {
                "type": "object",
                "properties": {
                    "query": {"type": "string",
                              "description": "The question a user would type, in the user's voice."},
                    "fids": {"type": "array", "items": {"type": "string"}, "minItems": 1,
                             "description": "Gold fact ids (f1, f2, ...) a correct answer must get right."},
                    "why": {"type": "string",
                            "description": "One line: which trap/fact this question exercises."},
                },
                "required": ["query", "fids", "why"],
            },
        }
    },
    "required": ["questions"],
}

SYSTEM = (
    "You build benchmark questions for a spreadsheet/document Q&A agent. "
    "You may ONLY pick and phrase questions; every question must be answerable "
    "from the listed tables and must test one or more of the listed gold facts "
    "by fid. Never invent a fid. Prefer questions that hit traps (error, stale, "
    "trap-file, definition facts) over plain values. Keep the user's voice and "
    "intent from the utterance. Return 1-3 questions via the tool.")


# ---------------------------------------------------------------- inputs
def c_short_id(case):
    """Phase C's id (gold.py short_id) -- used only to find gold files."""
    m = re.search(r"task-(\d+)_(v\d+|cv)", case)
    return "t%s%s" % (m.group(1), m.group(2)) if m else case


def load_tsv(path, key):
    rows = {}
    if os.path.exists(path):
        with open(path, newline="") as fh:
            for r in csv.DictReader(fh, delimiter="\t"):
                rows[r[key]] = r
    return rows


CASES = load_tsv(os.path.join(OUT, "cases.tsv"), "case")       # Phase A
UTTER = load_tsv(os.path.join(OUT, "utter.tsv"), "id")         # Phase B


def resolve_case(arg):
    arg = arg.strip()
    if not arg or arg.startswith("#"):
        return None
    if os.path.isdir(arg):
        return os.path.basename(os.path.normpath(arg))
    if os.path.isdir(os.path.join(CORPUS, arg)):
        return arg
    for case, r in CASES.items():
        if r["id"] == arg:
            return case
    raise SystemExit("ask-pick: case not found: %s" % arg)


def case_id(case):
    r = CASES.get(case)
    return r["id"] if r else c_short_id(case)


QUOTE_RE = re.compile(r"[\"\u201c]([^\"\u201d]{15,})[\"\u201d]")


def utterance(case, meta, cdir):
    u = UTTER.get(case_id(case))
    if u and u.get("utterance"):
        return u["utterance"], u.get("workbook", "")
    m = QUOTE_RE.search(meta.get("in_app_phrasing") or "")
    text = m.group(1) if m else ""
    if not text:
        try:
            req = open(os.path.join(cdir, "requirement.md")).read()
            pm = re.search(r"^## Prompt\s*\n(.*?)(?=^## |\Z)", req, re.S | re.M)
            text = pm.group(1).strip() if pm else ""
        except OSError:
            pass
    text = text or (meta.get("query") or "")
    return " ".join(text.split()), ""


def workbook(meta, wb):
    if wb:
        return wb
    names = [f["filename"] for f in meta.get("files", []) if f.get("present", True)
             and not f["filename"].startswith("~$")]
    xl = lambda n: bool(n) and n.lower().endswith((".xlsx", ".xlsm", ".xls", ".csv"))
    for cand in (meta.get("target_file"), meta.get("starting_material")):
        if xl(cand) and cand in names:
            return cand
    for role in ("starting material", "target", "reference"):
        for f in meta.get("files", []):
            if f.get("role") == role and xl(f["filename"]) and f["filename"] in names:
                return f["filename"]
    return ""


def tables(cdir):
    p = os.path.join(cdir, "files", "schema.prg.json")
    try:
        s = json.load(open(p))
    except (OSError, ValueError):
        return []
    out = []
    for t in s.get("tables", []):
        cols = [c.get("name") or c.get("sqlname") for c in t.get("columns", [])]
        if not t.get("sqlname"):
            continue
        out.append("%s | %s | %s(%s)" % (t.get("file"), t.get("sheet") or "-",
                                         t["sqlname"], ", ".join(map(str, cols[:16]))))
    return out[:MAX_TABLES]


def gold(case):
    for gid in dict.fromkeys((case_id(case), c_short_id(case))):
        p = os.path.join(OUT, "gold", gid + ".json")
        if os.path.exists(p):
            try:
                g = json.load(open(p))
                return g if isinstance(g, list) else []
            except ValueError:
                return []
    return []


def addr_s(a):
    if "a" in a:
        s = "%s!%s!%s" % (a.get("file"), a.get("sheet"), a["a"])
        if a.get("f"):
            s += " =" + a["f"]
        elif a.get("v") not in (None, ""):
            s += " v=" + str(a["v"])[:40]
        return s
    return "%s:%s" % (a.get("file"), a.get("line"))


def build_prompt(utt, wb, tbls, facts):
    fl = []
    for f in facts[:MAX_FACTS]:
        claim = " ".join(str(f.get("claim", "")).split())[:CLAIM_MAX]
        fl.append("%s [%s] %s @ %s" % (f["fid"], f.get("kind", "?"), claim,
                                         "; ".join(addr_s(a) for a in f.get("addr", [])[:3])))
    return ("UTTERANCE (the user's own words):\n%s\n\nWORKBOOK open: %s\n\n"
            "TABLES (file | sheet | sqlname(columns)):\n%s\n\n"
            "GOLD FACTS (fid [kind] claim @ addresses):\n%s\n\n"
            "Pick the 1-3 best questions for this case. Each question names the fids it tests."
            % (utt, wb or "(none)", "\n".join(tbls) or "(none)", "\n".join(fl)))


# ---------------------------------------------------------------- model
_URL = None
_URL_LOCK = threading.Lock()


def llm_url():
    """First reachable proxy: $PRG_LLM_URL, host.docker.internal, 127.0.0.1.
    Probed once under a lock (worker threads must not see a half-set value)."""
    global _URL
    with _URL_LOCK:
        return _probe_url()


def _probe_url():
    global _URL
    if _URL is None:
        cands = [os.environ.get("PRG_LLM_URL"), "http://host.docker.internal:11434",
                 "http://127.0.0.1:11434"]
        _URL = ""
        for u in [c for c in cands if c]:
            r = subprocess.run(["bash", LLM, "--probe"], env=dict(os.environ, PRG_LLM_URL=u),
                               capture_output=True, text=True)
            if r.returncode == 0:
                _URL = u
                break
    return _URL


def call_model(prompt):
    url = llm_url()
    if not url:
        return None, "unreachable"
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as fh:
        json.dump(TOOL_SCHEMA, fh)
        sp = fh.name
    try:
        r = subprocess.run(["bash", LLM, "-", "--system", SYSTEM, "--max-tokens", "1500",
                            "--model", MODEL, "--tool-schema", sp, "--tool-name", "pick_questions"],
                           input=prompt, env=dict(os.environ, PRG_LLM_URL=url),
                           capture_output=True, text=True, timeout=120)
    finally:
        os.unlink(sp)
    if r.returncode != 0:
        return None, "prg-llm rc=%d %s" % (r.returncode, r.stderr.strip()[:200])
    try:
        return json.loads(r.stdout), ""
    except ValueError:
        return None, "non-json tool output"


# ---------------------------------------------------------------- per case
def pick(case):
    cdir = os.path.join(CORPUS, case)
    meta = json.load(open(os.path.join(cdir, "meta.json")))
    cid = case_id(case)
    utt, wb = utterance(case, meta, cdir)
    wb = workbook(meta, wb)
    facts = [f for f in gold(case) if f.get("fid")]
    st = {"calls": 0, "cached": 0, "rejected": 0, "fallback": 0}
    base = {"id": cid, "workbook": wb}

    def model_free(why):
        return [dict(base, qid="q1", query=utt, fids=[], why=why, model="none", cached="-")]

    if not facts:
        st["fallback"] += 1
        return cid, model_free("no gold: utterance only (model-free)"), st

    prompt = build_prompt(utt, wb, tables(cdir), facts)
    key = hashlib.sha256((prompt + "\0" + SYSTEM + "\0" + json.dumps(TOOL_SCHEMA, sort_keys=True)
                          + "\0" + MODEL).encode()).hexdigest()
    cpath = os.path.join(OUT, "qcache", key + ".json")
    cached = 0
    if os.path.exists(cpath):
        ans, err, cached = json.load(open(cpath)), "", 1
        st["cached"] += 1
    else:
        ans, err = call_model(prompt)
        st["calls"] += 1
        if ans is not None:
            os.makedirs(os.path.dirname(cpath), exist_ok=True)
            fd, tmp = tempfile.mkstemp(dir=os.path.dirname(cpath))
            with os.fdopen(fd, "w") as fh:
                json.dump(ans, fh, indent=1, sort_keys=True)
            os.replace(tmp, cpath)
    if ans is None:
        st["fallback"] += 1
        return cid, model_free("model unavailable (%s): utterance only" % err), st

    gf = {f["fid"] for f in facts}
    rows = []
    for q in (ans.get("questions") or [])[:3]:
        query = " ".join(str(q.get("query", "")).split())
        fids = [str(x) for x in (q.get("fids") or [])]
        if not query or not fids or any(x not in gf for x in fids):
            st["rejected"] += 1
            continue
        rows.append(dict(base, qid="q%d" % (len(rows) + 1), query=query,
                         fids=list(dict.fromkeys(fids)), why=str(q.get("why", "")),
                         model=MODEL, cached=cached))
    if not rows:
        st["fallback"] += 1
        return cid, model_free("all model questions rejected (fids not in gold)"), st
    return cid, rows, st


# ---------------------------------------------------------------- grader fixes (plan 70 G)
ID_TOK = re.compile(r"(?<![\w.])\d{5,}(?![\w.])")


def id_tokens(query):
    """G-seed-1: long digit runs the user typed (account / MRN / claim ids).  A gold
    for such a question must only keep rows that carry one of them."""
    return list(dict.fromkeys(ID_TOK.findall(str(query or ""))))


def norm_v(v):
    s = str(v if v is not None else "").strip()
    return s[:-2] if re.fullmatch(r"-?\d+\.0", s) else s


_REF = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]*)\.([A-Za-z_][A-Za-z0-9_]*)\b")
_TBL = re.compile(r"\b(?:FROM|JOIN)\s+([A-Za-z_][A-Za-z0-9_]*)(?:\s+(?:AS\s+)?(?!ON\b|JOIN\b|WHERE\b|LEFT\b|INNER\b|CROSS\b|GROUP\b|ORDER\b|LIMIT\b)([A-Za-z_][A-Za-z0-9_]*))?", re.I)
_ON = re.compile(r"\bON\b(.*?)(?=\b(?:WHERE|GROUP|ORDER|LIMIT|LEFT|INNER|CROSS|JOIN)\b|$)", re.I | re.S)


def sql_edge(sql, tables, file_of, joins=()):
    """G-seed-3: the join edge of a gold SQL, never {} / null.  Reads the first ON
    clause that references two of `tables`; prefers the matching joins.jsonl line
    (it carries exact_n/norm_n/xtype/xname), else a synthetic {a,b,src:"sql_on"}."""
    al = {}
    for t, a in _TBL.findall(sql or ""):
        if t in tables:
            al[t] = t
            if a:
                al[a] = t
    for on in _ON.findall(sql or ""):
        ends = []
        for a, c in _REF.findall(on):
            if a in al and al[a] not in [e[0] for e in ends]:
                ends.append((al[a], c))
        if len(ends) >= 2:
            (ta, ca), (tb, cb) = ends[:2]
            for j in joins or ():
                ja, jb = j.get("a", {}), j.get("b", {})
                if {(ja.get("tbl"), ja.get("col")), (jb.get("tbl"), jb.get("col"))} == {(ta, ca), (tb, cb)}:
                    return dict(j, src=j.get("src") or "joins")
            return {"a": {"tbl": ta, "col": ca, "file": file_of(ta)},
                    "b": {"tbl": tb, "col": cb, "file": file_of(tb)}, "src": "sql_on"}
    for j in joins or ():  # no parsable ON: any mined edge between the two tables
        if {j.get("a", {}).get("tbl"), j.get("b", {}).get("tbl")} <= set(tables):
            return j
    if len(tables) >= 2:
        return {"a": {"tbl": tables[0], "file": file_of(tables[0])},
                "b": {"tbl": tables[1], "file": file_of(tables[1])}, "src": "tables"}
    return None


def qkey(q):
    return " ".join(re.sub(r"[^a-z0-9 ]", " ", str(q or "").lower()).split())


# ---------------------------------------------------------------- challenge (J.1)
JGOLD = os.path.join(OUT, "jgold")
TOP = 2
PDF_RE = re.compile(r"\.pdf$", re.I)


def jgold_ids(case):
    """every id spelling a Phase I writer may use for this case."""
    m = re.search(r"_task-(\d+)_(.+)$", case)
    raw = "t%s%s" % (m.group(1), m.group(2)) if m else case
    return list(dict.fromkeys([case_id(case), c_short_id(case), raw,
                               re.sub(r"[^A-Za-z0-9]", "", raw), case]))


def load_jgold(case, jdir):
    for jid in jgold_ids(case):
        p = os.path.join(jdir, jid + ".json")
        if os.path.exists(p):
            try:
                g = json.load(open(p))
            except ValueError:
                return p, []
            return p, (g if isinstance(g, list) else [])
    return None, None


def joins_lines(case):
    for jid in jgold_ids(case):
        p = os.path.join(OUT, "joins", jid + ".jsonl")
        if os.path.exists(p):
            return [json.loads(l) for l in open(p) if l.strip()]
    return []


def edge_counts(e, jl):
    """exact_n/norm_n for a jgold edge: its own fields, else the joins line
    whose a/b tables+cols match the edge's "tbl.col" ends."""
    if "exact_n" in e or "norm_n" in e:
        return e.get("exact_n"), e.get("norm_n")
    ends = {str(e.get("a", "")).rsplit("_", 1)[-1], str(e.get("b", "")).rsplit("_", 1)[-1]}
    for j in jl:
        ab = {"%s.%s" % (j["a"]["tbl"], j["a"]["col"]), "%s.%s" % (j["b"]["tbl"], j["b"]["col"])}
        if all(any(x.endswith(t.lstrip(".")) for x in ab) for t in ends if t):
            return j.get("exact_n"), j.get("norm_n")
    return None, None


def join_info(g, jl):
    files = list(dict.fromkeys(g.get("files") or []))
    e = g.get("edge") or {}
    if not e.get("a"):  # G-seed-3: old jgold rows carry edge {} / null
        fo = dict(zip(g.get("tables") or [], g.get("files") or []))
        e = sql_edge(g.get("sql", ""), g.get("tables") or [], fo.get, jl) or {}
    xtype = bool(e.get("xtype"))
    xname = bool(e.get("xname"))
    ex, nn = edge_counts(e, jl)
    norm = ex == 0 and (nn or 0) > 0
    pdf = any(PDF_RE.search(f) for f in files)
    score = 2 * xtype + 2 * xname + 3 * norm + 1 * pdf + max(0, len(files) - 2)
    cls = "+".join(k for k, v in (("xtype", xtype), ("xname", xname), ("norm", norm)) if v) or "plain"
    return {"files": files, "sql": g.get("sql", ""), "score": score, "class": cls,
            "edge": e, "exact_n": ex, "norm_n": nn}


AGG_RE = re.compile(r"GROUP\s+BY|\b(SUM|COUNT|AVG|TOTAL)\s*\(", re.I)
# a join key that needs a normalising fn: ON/USING/WHERE clause applies one of these
NORM_ON_RE = re.compile(r"\b(ON|AND|WHERE)\b[^=]{0,200}?\b(TRIM|LTRIM|RTRIM|UPPER|LOWER|REPLACE|"
                        r"CAST|SUBSTR|PRINTF|ROUND)\s*\([^=]*=|=\s*(TRIM|LTRIM|RTRIM|UPPER|LOWER|"
                        r"REPLACE|CAST|SUBSTR|PRINTF|ROUND)\s*\(", re.I)
QCLASSES = ("negative", "xtype", "agg", "multi-file", "norm-join", "join")
DOC_EXT = re.compile(r"\.(pdf|docx?|txt|md|pptx?|html?|eml|msg|rtf)$", re.I)
TAB_EXT = re.compile(r"\.(xlsx|xlsm|xls|csv|tsv|ods)$", re.I)


def is_xtype(files):
    """D3 xtype: the gold crosses a document (pdf|docx|txt..) and a table (xlsx|csv)."""
    return any(DOC_EXT.search(f) for f in files) and any(TAB_EXT.search(f) for f in files)
QUOTA = False  # --quota: keep every candidate, pick_quota() chooses per shard


def qclass(g, j):
    """plan 74 D3 class, first match wins: negative > xtype (doc<->table files) > agg > multi-file
    > norm-join (edge exact_n=0 or a normalising fn in the join clause) > join."""
    if g.get("negative"):
        return "negative"
    if is_xtype(j["files"]):  # rarest D3 property (doc<->table): outranks agg/multi-file
        return "xtype"
    if g.get("kind") == "agg" or AGG_RE.search(g.get("sql") or ""):
        return "agg"
    if len(j["files"]) >= 3:
        return "multi-file"
    if "norm" in j["class"] or NORM_ON_RE.search(g.get("sql") or ""):
        return "norm-join"
    return "join"


def pick_quota(results, top):
    """B2: per case keep <= top questions, distinct classes first; classes rarest in
    this shard's candidate pool go first, then join score.  -> results with rows cut."""
    n = {c: 0 for c in QCLASSES}
    for _, rows, _ in results:
        for r in rows:
            n[r["qclass"]] = n.get(r["qclass"], 0) + 1
    rank = {c: k for k, c in enumerate(sorted(n, key=lambda c: (n[c], QCLASSES.index(c)
                                                                  if c in QCLASSES else 99)))}
    out = []
    for cid, rows, st in results:
        left = sorted(rows, key=lambda r: (rank[r["qclass"]], -r["join"]["score"], r["qid"]))
        pick, seen = [], set()
        for r in left:
            if len(pick) < top and r["qclass"] not in seen:
                pick.append(r)
                seen.add(r["qclass"])
        for r in left:
            if len(pick) < top and r not in pick:
                pick.append(r)
        for k, r in enumerate(pick, 1):
            r["qid"] = "c%d" % k
        out.append((cid, pick, st))
    return out


def pick_challenge(case, jdir):
    cdir = os.path.join(CORPUS, case)
    meta = json.load(open(os.path.join(cdir, "meta.json")))
    cid = case_id(case)
    _, wb = utterance(case, meta, cdir)
    wb = workbook(meta, wb)
    st = {"calls": 0, "cached": 0, "rejected": 0, "fallback": 0, "skipped_single_file": 0}
    path, jg = load_jgold(case, jdir)
    if not jg:
        st["skipped_single_file"] += 1
        return cid, [], st
    jl = joins_lines(case)
    cand = []
    for k, g in enumerate(jg):
        query = " ".join(str(g.get("query", "")).split())
        j = join_info(g, jl)
        if not query or len(j["files"]) < 2 or not g.get("addr"):
            st["rejected"] += 1
            continue
        ap_ = os.path.abspath(path)
        j["jgold"] = os.path.relpath(ap_, HERE) if ap_.startswith(HERE + os.sep) else ap_
        cand.append((-j["score"], k, g, query, j))
    cand.sort(key=lambda t: (t[0], t[1]))
    # G-seed-2: one question per utterance.  Same-utterance golds (e.g. one jgold per
    # dated snapshot of the same account) fold into the best one: fids + files union.
    byq, order = {}, []
    for c in cand:
        k = qkey(c[3])
        if k in byq:
            st["dup_utterance"] = st.get("dup_utterance", 0) + 1
            byq[k].append(c)
        else:
            byq[k] = [c]
            order.append(k)
    cand = []
    for k in order:
        grp = byq[k]
        s0, k0, g0, q0, j0 = grp[0]
        if len(grp) > 1:
            j0 = dict(j0, files=list(dict.fromkeys(f for c in grp for f in c[4]["files"])),
                      folded=[str(c[2].get("qid")) for c in grp[1:]])
            g0 = dict(g0, _fids=[str(c[2].get("qid")) for c in grp])
        cand.append((s0, k0, g0, q0, j0))
    rows = []
    for _, _, g, query, j in (cand if QUOTA else cand[:TOP]):
        if g.get("negative"):
            j = dict(j, negative=True)
        if g.get("answer_sql"):
            j = dict(j, answer_sql=g["answer_sql"], kind=g.get("kind"))
        rows.append({"id": cid, "case": cid, "qclass": qclass(g, j),
                     "workbook": wb, "qid": "c%d" % (len(rows) + 1), "query": query,
                     "fids": g.get("_fids") or [str(g.get("qid") or "j%d" % (len(rows) + 1))],
                     "why": "join gold %s: %s" % (j["class"], " <-> ".join(j["files"])),
                     "model": g.get("model") or "none", "cached": g.get("cached", "-"),
                     "challenge": True, "join": j})
    if not rows:
        st["skipped_single_file"] += 1
    return cid, rows, st


# ---------------------------------------------------------------- merge
def merge(results, challenge=False):
    path = os.path.join(OUT, "questions.jsonl")
    os.makedirs(OUT, exist_ok=True)
    with open(path + ".lock", "w") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        done = {cid for cid, _, _ in results}
        keep = []
        if os.path.exists(path):
            for ln in open(path):
                ln = ln.strip()
                if ln:
                    r = json.loads(ln)
                    if r.get("id") not in done and (not challenge or r.get("challenge") is True):
                        keep.append(r)
        allr = keep + [r for _, rows, _ in results for r in rows]
        allr.sort(key=lambda r: (r["id"], r["qid"]))
        fd, tmp = tempfile.mkstemp(dir=OUT)
        with os.fdopen(fd, "w") as fh:
            for r in allr:
                fh.write(json.dumps(r, ensure_ascii=False) + "\n")
        os.replace(tmp, path)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("cases", nargs="*")
    ap.add_argument("--cases", dest="cases_file")
    ap.add_argument("--shard", default="1/1")
    ap.add_argument("-j", type=int, default=4)
    ap.add_argument("--challenge", action="store_true",
                    help="J.1 hard bar: questions only from join gold (files>=2)")
    ap.add_argument("--jgold", default=JGOLD, help="jgold/<id>.json dir (Phase I)")
    ap.add_argument("--quota", type=int, metavar="TOP",
                    help="plan 74 B2 (with --challenge): per case <= TOP questions, D3 classes "
                         "rarest in this shard first")
    a = ap.parse_args()
    global QUOTA
    QUOTA = bool(a.quota and a.challenge)
    args = list(a.cases)
    if a.cases_file:
        args += open(a.cases_file).read().splitlines()
    cases = [c for c in (resolve_case(x) for x in args) if c]
    if not cases:
        ap.error("no cases (use --cases FILE or CASE ...)")
    i, n = (int(x) for x in a.shard.split("/"))
    cases = [c for k, c in enumerate(cases) if k % n == i - 1]
    fn = (lambda c: pick_challenge(c, a.jgold)) if a.challenge else pick
    with ThreadPoolExecutor(max(1, a.j)) as ex:
        results = list(ex.map(fn, cases))
    if QUOTA:
        results = pick_quota(results, a.quota)
    merge(results, a.challenge)
    tot = {"calls": 0, "cached": 0, "rejected": 0, "fallback": 0, "skipped_single_file": 0}
    nq = 0
    for cid, rows, st in results:
        for k in tot:
            tot[k] += st.get(k, 0)
        for r in rows:
            nq += 1
            extra = ""
            if r.get("join"):
                extra = " class=%s score=%d files=%d qclass=%s" % (
                    r["join"]["class"], r["join"]["score"], len(r["join"]["files"]), r.get("qclass"))
            print("%s %s cached=%s model=%s fids=%s%s" % (r["id"], r["qid"], r["cached"],
                                                          r["model"], ",".join(r["fids"]) or "-", extra))
    print("TOTAL cases=%d questions=%d model_calls=%d cached=%d rejected=%d fallback=%d%s"
          % (len(results), nq, tot["calls"], tot["cached"], tot["rejected"], tot["fallback"],
             " skipped_single_file=%d" % tot["skipped_single_file"] if a.challenge else ""))


if __name__ == "__main__":
    main()

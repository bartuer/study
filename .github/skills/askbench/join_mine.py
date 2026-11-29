#!/usr/bin/env python3
"""join_mine.py -- plan 73 Phase H: bin2md fk + type -> executed, scored join edges.

Model-free.  For one case dir (or t<task><ver> id):
  1. read files/schema.prg.json; every .tables[].columns[].fk[] whose .column
     resolves (live jq path -> table/column) to a table in a DIFFERENT FILE and
     has shared >= 3 is a candidate (deduped by the unordered column pair);
     at most CAP_FK candidates, taken round-robin over table pairs by shared desc
     (22878 has ~100k fk; one good edge per table pair beats 200 near-copies).
  2. H.2: fk misses joins whose values differ only in spacing/commas (clinic
     22878: csv NAME "SEABROOK,MILDRED" vs xlsx Patient "SEABROOK, MILDRED",
     jaccard 0, so no fk).  For every cross-file TABLE pair that already has an
     fk edge, every pair of string (.type s) columns WITHOUT an fk is a type
     candidate too, capped at CAP_TYPE (table pairs with the strongest fk first).
  3. EXECUTE each candidate with `bin2md --query-loop files/case.prg.db`:
       exact_n = joined rows on a = b
       norm_n  = joined rows on NORM(a) = NORM(b),
                 NORM(X) = upper(replace(replace(X,' ',''),',',''))
     An fk edge with exact_n = norm_n = 0 is DROPPED (the 15595 _pdf.protocol
     trap: fk proposes it, executed it returns nothing).  A type candidate is
     kept only when exact_n = 0 and norm_n > 0 (that is the class fk cannot see).
  4. score = 2*xtype + 2*xname + 3*(exact_n==0 and norm_n>0) + 1*(pdf side)
             + (n_files-2)        (n_files = distinct files of the edge = 2)
     xtype = file extensions differ; xname = normalised headers differ
     (lower-case, whitespace collapsed).  Write out/joins/<id>.jsonl, score desc,
     at most CAP_OUT lines, shape per plan 73 Context 'Challenge contracts':
     {a:{file,tbl,col,name,type}, b:{...}, shared, jaccard, xtype, xname,
      exact_n, norm_n, norm, score, src}     (src: fk | type; shared/jaccard
     are null for type candidates -- fk never measured them).
Prints `id edges kept dropped top_score` per case
  (edges = candidates executed, kept = lines written (<= CAP_OUT),
   dropped = executed edges that joined 0 rows exact AND normalised, or a type
   pair under the bar).

  join_mine.py <case|id> ...  [--shard i/N] [-j J]
  join_mine.py --all [--shard i/N] [-j J]      (+ TOTAL line)
Exit: 0 ok, 2 usage / case not found.
"""
import argparse, json, os, re, subprocess, sys
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
CORPUS = os.environ.get("ASKBENCH_CASES",
                        "/workspace/datasets/microcosmo/crossapp-cases-1224/cases")
OUT = os.environ.get("ASKBENCH_OUT", os.path.join(HERE, "out"))
MIN_SHARED = 3
CAP_FK = 200
CAP_TYPE = 2000
CAP_OUT = 200
KEY_RATIO = 0.5       # distinct values / data rows for a column to count as key-like
MIN_VAL = 3           # values shorter than this never make a type candidate
MAX_FANOUT = 40       # a normalised value in more columns than this is boilerplate
QUERY_TIMEOUT = int(os.environ.get("JOIN_MINE_TIMEOUT", "600"))
NORM_SQL = "upper(replace(replace(X,' ',''),',',''))"
PATH_RE = re.compile(r"^\.tables\[(\d+)\]\.columns\[(\d+)\]$")


def short_id(case):
    """soc-..._task-15595_cv-20e52b7f -> t15595cv-20e52b7f (the id plan 73 H-K files use)."""
    m = re.search(r"_task-(\d+)_(.*)$", case)
    return "t%s%s" % (m.group(1), m.group(2).replace("_", "")) if m else case


def find_case(arg):
    if os.path.isdir(arg):
        return os.path.abspath(arg)
    if os.path.isdir(os.path.join(CORPUS, arg)):
        return os.path.join(CORPUS, arg)
    byid = os.path.join(OUT, "cases.by-id", arg)
    if os.path.exists(byid):
        return os.path.realpath(byid)
    m = re.match(r"^t(\d+)", arg)
    if m:
        for d in os.listdir(CORPUS):
            if "_task-%s_" % m.group(1) in d and short_id(d) == arg:
                return os.path.join(CORPUS, d)
    return None


def ext(f):
    return os.path.splitext(f)[1].lower().lstrip(".")


def hnorm(s):
    return " ".join((s or "").lower().split())


def q(ident):
    return '"%s"' % ident.replace('"', '""')


def endpoint(t, c):
    return {"file": t["file"], "tbl": t["sqlname"], "col": c["sqlname"],
            "name": c["name"], "type": c.get("type")}


def orient(a, b):
    """pdf side first (a), else by (file, tbl, col) -- deterministic."""
    pa, pb = ext(a["file"]) == "pdf", ext(b["file"]) == "pdf"
    if pb and not pa:
        return b, a
    if pa and not pb:
        return a, b
    ka, kb = (a["file"], a["tbl"], a["col"]), (b["file"], b["tbl"], b["col"])
    return (a, b) if ka <= kb else (b, a)


def candidates(schema):
    T = schema.get("tables") or []
    fk = {}                      # unordered col pair -> edge
    for ti, t in enumerate(T):
        for ci, c in enumerate(t.get("columns") or []):
            for f in c.get("fk") or []:
                m = PATH_RE.match(f.get("column") or "")
                if not m:
                    continue
                tj, cj = int(m.group(1)), int(m.group(2))
                if tj >= len(T) or cj >= len(T[tj].get("columns") or []):
                    continue
                u = T[tj]
                if u["file"] == t["file"] or (f.get("shared") or 0) < MIN_SHARED:
                    continue
                key = tuple(sorted([(ti, ci), (tj, cj)]))
                old = fk.get(key)
                if old is None or (f.get("shared") or 0) > (old["shared"] or 0):
                    a, b = orient(endpoint(t, c), endpoint(u, u["columns"][cj]))
                    fk[key] = {"a": a, "b": b, "shared": f.get("shared"),
                               "jaccard": f.get("jaccard"), "src": "fk",
                               "tp": tuple(sorted([ti, tj]))}
    # round-robin over table pairs, best shared first, so 200 spans many pairs
    bypair = defaultdict(list)
    for e in fk.values():
        bypair[e["tp"]].append(e)
    for l in bypair.values():
        l.sort(key=lambda e: (-(e["shared"] or 0), e["a"]["col"], e["b"]["col"]))
    pairs = sorted(bypair, key=lambda p: -(bypair[p][0]["shared"] or 0))
    picked, rnd = [], 0
    while len(picked) < CAP_FK:
        more = False
        for p in pairs:
            if rnd < len(bypair[p]):
                more = True
                picked.append(bypair[p][rnd])
                if len(picked) >= CAP_FK:
                    break
        if not more:
            break
        rnd += 1
    return fk, picked




def anorm(v):
    """Python twin of NORM_SQL (sqlite upper() is ASCII-only)."""
    v = v.replace(" ", "").replace(",", "")
    return "".join(ch.upper() if "a" <= ch <= "z" else ch for ch in v)


def type_candidates(schema, db, fk):
    """H.2: string columns fk did not pair.  Distinct values per key-like
    .type s column (one --query-loop pass), normalised by anorm, inverted
    index value -> columns.  A cross-file pair is a candidate when it shares
    >= MIN_SHARED normalised values, or shares 0 exact and >= 1 normalised
    (the clinic class).  Key-like = distinct/rows >= KEY_RATIO, so Y/N or
    status columns do not flood the index."""
    T = schema.get("tables") or []
    cols = [(ti, ci) for ti, t in enumerate(T) for ci, c in enumerate(t.get("columns") or [])
            if c.get("type") == "s" and (t.get("shape") or {}).get("rows", 0) >= 1]
    if not cols:
        return []
    stdin = "".join("SELECT DISTINCT CAST(%s AS TEXT) FROM %s\n"
                    % (q(T[ti]["columns"][ci]["sqlname"]), q(T[ti]["sqlname"])) for ti, ci in cols)
    try:
        p = subprocess.run(["bin2md", "--query-loop", db], input=stdin, text=True, errors="replace",
                           capture_output=True, timeout=QUERY_TIMEOUT)
    except subprocess.TimeoutExpired:
        return []
    # blocks are separated by a blank line; every block starts with a r=1 header
    blocks, cur = [], None
    for line in p.stdout.splitlines():
        if not line.strip():
            continue
        try:
            c = json.loads(line)
        except ValueError:
            continue
        if c.get("r") == 1:
            cur = set(); blocks.append(cur)
        elif cur is not None and "v" in c:
            cur.add(c["v"])
    if len(blocks) != len(cols):          # a failed statement leaves no block: give up, safely
        return []
    raw, nrm, index = {}, {}, defaultdict(set)
    for (ti, ci), vals in zip(cols, blocks):
        vals = {v for v in vals if len(v.strip()) >= MIN_VAL}
        rows = (T[ti].get("shape") or {}).get("rows", 0) or 1
        if not vals or len(vals) / rows < KEY_RATIO:
            continue
        raw[(ti, ci)] = vals
        nrm[(ti, ci)] = {anorm(v) for v in vals}
        for v in nrm[(ti, ci)]:
            index[v].add((ti, ci))
    hits = defaultdict(int)
    for v, cs in index.items():
        if len(cs) > MAX_FANOUT:
            continue
        cs = sorted(cs)
        for i in range(len(cs)):
            for j in range(i + 1, len(cs)):
                if T[cs[i][0]]["file"] != T[cs[j][0]]["file"]:
                    hits[(cs[i], cs[j])] += 1
    out = []
    for (x, y), n in hits.items():
        if (x, y) in fk:
            continue
        exact = len(raw[x] & raw[y])
        if n >= MIN_SHARED or (exact == 0 and n >= 1):
            a, b = orient(endpoint(T[x[0]], T[x[0]]["columns"][x[1]]),
                          endpoint(T[y[0]], T[y[0]]["columns"][y[1]]))
            out.append(((exact == 0), n, {"a": a, "b": b, "shared": None, "jaccard": None,
                                          "src": "type"}))
    out.sort(key=lambda r: (not r[0], -r[1], r[2]["a"]["tbl"], r[2]["a"]["col"],
                            r[2]["b"]["tbl"], r[2]["b"]["col"]))
    return [r[2] for r in out[:CAP_TYPE]]


def sql_for(k, e):
    A, B = q(e["a"]["tbl"]), q(e["b"]["tbl"])
    ca, cb = "x." + q(e["a"]["col"]), "y." + q(e["b"]["col"])
    na, nb = NORM_SQL.replace("X", "CAST(%s AS TEXT)" % ca), NORM_SQL.replace("X", "CAST(%s AS TEXT)" % cb)
    return ("SELECT %d AS k, (SELECT count(*) FROM %s x JOIN %s y ON %s = %s) AS e, "
            "(SELECT count(*) FROM %s x JOIN %s y ON %s = %s AND %s <> '') AS n"
            % (k, A, B, ca, cb, A, B, na, nb, na))


def execute(db, edges):
    """-> {k: (exact_n, norm_n)}; a failing statement is simply absent."""
    if not edges:
        return {}
    stdin = "".join(sql_for(k, e) + "\n" for k, e in enumerate(edges))
    try:
        p = subprocess.run(["bin2md", "--query-loop", db], input=stdin, text=True, errors="replace",
                           capture_output=True, timeout=QUERY_TIMEOUT)
    except subprocess.TimeoutExpired:
        return {}
    res, row = {}, {}
    for line in p.stdout.splitlines():
        if not line.strip():
            continue
        try:
            c = json.loads(line)
        except ValueError:
            continue
        if c.get("r") == 1:
            continue
        if c.get("c") == 1:
            row = {"k": int(c["v"])}
        elif c.get("c") == 2:
            row["e"] = int(float(c["v"]))
        elif c.get("c") == 3:
            row["n"] = int(float(c["v"]))
            res[row["k"]] = (row.get("e", 0), row["n"])
    return res


def mine(case_dir):
    """one case; an exception is reported as a 0-edge row, never kills the pool."""
    try:
        return _mine(case_dir)
    except Exception as e:  # noqa: BLE001
        print("join-mine: %s: %s: %s" % (case_dir, type(e).__name__, e), file=sys.stderr)
        return short_id(os.path.basename(case_dir.rstrip("/"))), 0, 0, 0, 0


def _mine(case_dir):
    cid = short_id(os.path.basename(case_dir.rstrip("/")))
    fdir = os.path.join(case_dir, "files")
    sp, db = os.path.join(fdir, "schema.prg.json"), os.path.join(fdir, "case.prg.db")
    out_dir = os.path.join(OUT, "joins")
    os.makedirs(out_dir, exist_ok=True)
    kept = []
    n_exec = 0
    if os.path.exists(sp) and os.path.exists(db):
        with open(sp) as fh:
            schema = json.load(fh)
        if isinstance(schema, dict):
            fk, edges = candidates(schema)
            edges = edges + type_candidates(schema, db, fk)
            res = execute(db, edges)
            for k, e in enumerate(edges):
                if k not in res:
                    continue
                n_exec += 1
                ex, nn = res[k]
                if e["src"] == "fk" and ex == 0 and nn == 0:
                    continue
                if e["src"] == "type" and nn < MIN_SHARED and not (ex == 0 and nn > 0):
                    continue
                a, b = e["a"], e["b"]
                xtype = ext(a["file"]) != ext(b["file"])
                xname = hnorm(a["name"]) != hnorm(b["name"])
                normonly = ex == 0 and nn > 0
                pdf = "pdf" in (ext(a["file"]), ext(b["file"]))
                score = 2 * xtype + 2 * xname + 3 * normonly + 1 * pdf + (2 - 2)
                kept.append({"a": a, "b": b, "shared": e["shared"], "jaccard": e["jaccard"],
                             "xtype": xtype, "xname": xname, "exact_n": ex, "norm_n": nn,
                             "norm": NORM_SQL if normonly else None, "score": score,
                             "src": e["src"]})
    kept.sort(key=lambda r: (-r["score"], -(r["exact_n"] + r["norm_n"]),
                             r["a"]["tbl"], r["a"]["col"], r["b"]["tbl"], r["b"]["col"]))
    dropped = n_exec - len(kept)          # executed and returned nothing (or below the bar)
    kept = kept[:CAP_OUT]
    tmp = os.path.join(out_dir, ".%s.jsonl.tmp" % cid)
    with open(tmp, "w") as fh:
        for r in kept:
            fh.write(json.dumps(r, ensure_ascii=False, separators=(",", ":")) + "\n")
    os.replace(tmp, os.path.join(out_dir, "%s.jsonl" % cid))
    top = kept[0]["score"] if kept else 0
    return cid, n_exec, len(kept), dropped, top


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("cases", nargs="*")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--shard", default="1/1")
    ap.add_argument("-j", type=int, default=os.cpu_count() or 2)
    a = ap.parse_args()
    if a.all:
        dirs = [os.path.join(CORPUS, d) for d in sorted(os.listdir(CORPUS))
                if os.path.isdir(os.path.join(CORPUS, d))]
    else:
        dirs = []
        for c in a.cases:
            d = find_case(c)
            if not d:
                print("join-mine: no such case: %s" % c, file=sys.stderr)
                return 2
            dirs.append(d)
    if not dirs:
        ap.print_usage(sys.stderr)
        return 2
    i, n = (int(x) for x in a.shard.split("/"))
    dirs = [d for k, d in enumerate(dirs) if k % n == i - 1]
    tk = 0
    with ProcessPoolExecutor(max_workers=max(1, min(a.j, len(dirs)))) as ex:
        for cid, e, k, d, top in ex.map(mine, dirs):
            print("%s %d %d %d %d" % (cid, e, k, d, top), flush=True)
            tk += k > 0
    if a.all:
        print("TOTAL cases=%d with_joins=%d shard=%s" % (len(dirs), tk, a.shard))
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
# validate.py -- plan 90 B.2: validate one prg-ask step output against its schema.
#   validate.py STEP FILE [STEP FILE ...]   -> stdout: JSON array [{step, path, msg}] ([] = valid), rc 0
#   STEP: intent (intent.json) | ingest (check.json) | query (answer.json .sql[] entries)
#         | answer (answer.json) | commits (commits.json) | clean-spec (plan 115 G1, also <= 1024 bytes)
#   validate.py --clean-spec FILE [FILE ...]  -> one line per FILE: "OK FILE" | "REJECT FILE: reason";
#         rc 0 all accepted, 1 any rejected (plan 115 A.1 gate; bin2md 12 E reads the same contract).
#   validate.py --clean-spec --schema SCHEMA.prg.json FILE ...  -> also REJECT a `k` column the corpus schema lacks.
#   116 A.1: a `k` side is "t.c" or a composite "t.c1+c2[+c3]" (AND of equalities); both sides of one edge must
#         carry the same arity ("arity 2 != 1") and no column twice; with --schema each t.c must exist
#         ("unknown column t.c"; a `u` view counts as a table with its first member's columns).
#   validate.py --clean-spec [--schema S] --db CASE.prg.db FILE ...  -> 115 U.3 (F3): also REJECT a `k` edge whose two
#         sides share 0 values in a sample (<= 5000 non-null values/tuples of one side probed against the other, both
#         ways): reason "k:no_overlap".  A side the db lacks (a `u` view, an unknown column) is left to k_semantic.
# rc 0 always when it could run (the caller decides warn|strict); rc 2 = usage / no jsonschema.
# A missing or unparsable FILE is itself a violation (path "").  At most 20 errors per step (bounded meta).
import contextlib
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SCHEMA = {"intent": "ask-intent.schema.json", "ingest": "ask-ingest.schema.json", "query": "ask-query.schema.json",
          "answer": "answer.schema.json", "commits": "commits.schema.json",
          "clean-spec": "clean-spec.schema.json"}
SPEC_MAX = 1024
CAP = 20


def path_of(e, prefix=""):
    return prefix + "".join(f"/{p}" for p in e.absolute_path)


def main(argv):
    try:
        from jsonschema import Draft202012Validator
    except ImportError:
        print("validate.py: python3 jsonschema required", file=sys.stderr)
        return 2
    if argv[:1] == ["--clean-spec"] and len(argv) > 1:
        return clean_spec(argv[1:])
    if len(argv) < 2 or len(argv) % 2:
        print(__doc__ or "usage: validate.py STEP FILE [STEP FILE ...]", file=sys.stderr)
        return 2
    errs = []
    for step, f in zip(argv[0::2], argv[1::2]):
        if step not in SCHEMA:
            print(f"validate.py: unknown step {step} (one of {', '.join(SCHEMA)})", file=sys.stderr)
            return 2
        with open(os.path.join(HERE, SCHEMA[step])) as fh:
            v = Draft202012Validator(json.load(fh))
        try:
            if step == "clean-spec" and os.path.getsize(f) > SPEC_MAX:
                errs.append({"step": step, "path": "", "msg": f"size {os.path.getsize(f)} B > {SPEC_MAX} B"})
            with open(f) as fh:
                doc = json.load(fh)
        except (OSError, ValueError) as ex:
            errs.append({"step": step, "path": "", "msg": f"{os.path.basename(f)}: {type(ex).__name__}: {ex}"[:300]})
            continue
        if step == "clean-spec" and isinstance(doc, dict):
            errs += [{"step": step, "path": pth, "msg": m} for pth, m in k_semantic(doc, KNOWN)][:CAP]
            if DB:
                errs += [{"step": step, "path": pth, "msg": m} for pth, m in k_overlap(doc, DB)][:CAP]
        if step == "query":
            items = [(f"/sql/{i}", x) for i, x in enumerate(doc.get("sql", []) if isinstance(doc, dict) else [])]
        else:
            items = [("", doc)]
        n = 0
        for pre, x in items:
            for e in sorted(answer_errors(v, x) if step == "answer" else v.iter_errors(x), key=lambda e: list(map(str, e.absolute_path))):
                if n >= CAP:
                    break
                errs.append({"step": step, "path": path_of(e, pre), "msg": e.message[:300]})
                n += 1
    print(json.dumps(errs, separators=(",", ":")))
    return 0


# 151 D: a 1.5M-cell answer spent ~50 s in jsonschema on .cells[] alone.  A cell the conservative precheck below
# proves valid against the CURRENT items schema skips jsonschema; any other cell (and the rest of the doc) is checked by
# jsonschema exactly as before, so the reported errors are identical.  An items schema this precheck does not know ->
# no fast path (full jsonschema).
CELL_PROPS = {"q": {"type": "integer"}, "r": {"type": "integer"}, "c": {"type": "integer"}, "v": {},
              "src": {"type": "string"}, "col": {"type": "string"}, "a": {"type": "string", "pattern": "^[A-Z]{1,3}[0-9]+$"},
              "f": {"type": "string"}, "fo": {"const": 1}, "file": {"type": "string"}, "sheet": {"type": ["string", "null"]}}
CELL_A = __import__("re").compile(r"[A-Z]{1,3}[0-9]+")


def _int(x):
    return type(x) is int


def cell_ok(x):
    if type(x) is not dict or not ("r" in x and "c" in x and "v" in x and "src" in x and "col" in x):
        return False
    if not (_int(x["r"]) and _int(x["c"]) and type(x["src"]) is str and type(x["col"]) is str):
        return False
    g = x.get
    if "q" in x and not _int(g("q")):
        return False
    if "a" in x and not (type(g("a")) is str and CELL_A.fullmatch(g("a"))):
        return False
    if "f" in x and type(g("f")) is not str or "file" in x and type(g("file")) is not str:
        return False
    if "fo" in x and not (_int(g("fo")) and g("fo") == 1):
        return False
    if "sheet" in x and not (g("sheet") is None or type(g("sheet")) is str):
        return False
    return True


def answer_errors(v, doc):
    it = v.schema.get("properties", {}).get("cells", {}).get("items", {})
    cells = doc.get("cells") if isinstance(doc, dict) else None
    props = {k: {kk: vv for kk, vv in p.items() if kk != "description"} for k, p in it.get("properties", {}).items()}
    known = (set(it) <= {"type", "required", "properties", "description"} and it.get("type") == "object"
             and sorted(it.get("required", [])) == sorted(["r", "c", "v", "src", "col"]) and props == CELL_PROPS)
    if not known or not isinstance(cells, list) or len(cells) < 1000:
        yield from v.iter_errors(doc)
        return
    # rest of the doc with one known-valid placeholder cell (keeps .cells present + typed), then the doubtful cells
    rest = dict(doc)
    rest["cells"] = []
    yield from v.iter_errors(rest)
    cv = type(v)(it)
    for i, x in enumerate(cells):
        if not cell_ok(x):
            for e in cv.iter_errors(x):
                e.path.appendleft(i)
                e.path.appendleft("cells")
                yield e


KNOWN = None   # {table: set(cols)} from --schema, else None (column existence unchecked)
DB = None      # 115 U.3: case.prg.db path from --db, else None (value overlap unchecked)
SAMPLE = 5000


def k_overlap(doc, db):
    """115 U.3 (F3): k edges whose sides share 0 sampled values -> [(path, "k:no_overlap ...")]."""
    import sqlite3
    try:
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    except sqlite3.Error:
        return [("", f"--db {db}: cannot open")]
    q = lambda x: '"' + x.replace('"', '""') + '"'
    out = []
    for i, e in enumerate(doc.get("k", []) or []):
        if not (isinstance(e, list) and len(e) == 3 and all(isinstance(x, str) and "." in x for x in e[:2])):
            continue
        (ta, ca), (tb, cb) = [(x.split(".", 1)[0], x.split(".", 1)[1].split("+")) for x in e[:2]]
        if len(ca) != len(cb):
            continue   # arity error comes from k_semantic
        hit = None
        for (t1, c1), (t2, c2) in (((ta, ca), (tb, cb)), ((tb, cb), (ta, ca))):
            on = " AND ".join(f"y.{q(b)} = x.{q(a)}" for a, b in zip(c1, c2))
            nn = " AND ".join(f"{q(a)} IS NOT NULL" for a in c1)
            sql = (f"SELECT EXISTS (SELECT 1 FROM (SELECT {', '.join(q(a) for a in c1)} FROM {q(t1)} WHERE {nn} LIMIT {SAMPLE}) x"
                   f" WHERE EXISTS (SELECT 1 FROM {q(t2)} y WHERE {on}))")
            try:
                hit = con.execute(sql).fetchone()[0]
            except sqlite3.Error:
                hit = None   # a side the db lacks: k_semantic's business
                break
            if hit:
                break
        if hit == 0:
            out.append((f"/k/{i}", f"k:no_overlap {e[0]} <-> {e[1]} share 0 of <= {SAMPLE} sampled values"))
    con.close()
    return out


def load_known(path):
    """schema.prg.json -> {sqlname: {column sqlnames + hidden __key/__dt twins}}."""
    with open(path) as fh:
        sc = json.load(fh)
    out = {}
    for t in sc.get("tables", []):
        if t.get("sqlname"):
            cs = set()
            for c in t.get("columns", []):
                n = c.get("sqlname")
                if n:
                    cs |= {n, n + "__key", n + "__dt"}
            out[t["sqlname"]] = cs
    return out


def k_semantic(doc, known):
    """116 A.1: composite k edges -- same arity both sides, no repeated column, columns known (when a schema is given)."""
    tabs = dict(known) if known is not None else None
    if tabs is not None:
        for u in doc.get("u", []) or []:
            if isinstance(u, list) and len(u) == 2 and isinstance(u[1], list) and u[1]:
                tabs.setdefault(u[0], tabs.get(u[1][0], set()))
    out = []
    for i, e in enumerate(doc.get("k", []) or []):
        if not (isinstance(e, list) and len(e) == 3 and all(isinstance(x, str) and "." in x for x in e[:2])):
            continue   # shape errors come from the json schema
        sides = []
        for j in (0, 1):
            t, cs = e[j].split(".", 1)
            cs = cs.split("+")
            sides.append((t, cs))
            if len(set(cs)) != len(cs):
                out.append((f"/k/{i}/{j}", f"repeated column in composite key {e[j]}"))
            if tabs is not None:
                if t not in tabs:
                    out.append((f"/k/{i}/{j}", f"unknown table {t}"))
                else:
                    out += [(f"/k/{i}/{j}", f"unknown column {t}.{c}") for c in cs if c not in tabs[t]]
        if len(sides[0][1]) != len(sides[1][1]):
            out.append((f"/k/{i}", f"arity {len(sides[0][1])} != {len(sides[1][1])}: {e[0]} vs {e[1]} (a composite edge pairs column by column)"))
    return out


def clean_spec(files):
    global KNOWN, DB
    while files[:1] in (["--schema"], ["--db"]) and len(files) > 2:
        if files[0] == "--db":
            if not os.path.isfile(files[1]):
                print(f"validate.py: --db {files[1]}: no such file", file=sys.stderr)
                return 2
            DB, files = files[1], files[2:]
            continue
        try:
            KNOWN = load_known(files[1])
        except (OSError, ValueError) as ex:
            print(f"validate.py: --schema {files[1]}: {type(ex).__name__}: {ex}", file=sys.stderr)
            return 2
        files = files[2:]
    bad = 0
    for f in files:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            main(["clean-spec", f])
        errs = json.loads(buf.getvalue())
        if errs:
            bad += 1
            why = "; ".join(f"{e['path'] or '/'}: {e['msg']}" for e in errs[:5])
            print(f"REJECT {f}: {why}")
        else:
            print(f"OK {f}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

#!/usr/bin/env python3
"""Plan 118 B.1 (hc3b handoff delta 4): model-free SQL for agg / compare / rank asks.

ask-rank.py OUT QUESTION -> JSON array of picks (prg-ask PLAN.pick items), [] when no rule fires.

The keyword pick reads the columns a question names, whole (`SELECT t.rowid, t.<cols>` / no SQL at all), so an
agg/compare/rank ask got a dump and the model did the math (hc3b r0: moonshot-basic_138, analyze-data_70 dumped,
moonshot-basic_103 no SQL).  Three rules, each one SQL that IS the answer:
  compare  "<higher|lower|more|less|greater|...> <measure words> than <Name>"
           -> rows whose measure beats Name's: WHERE m > (SELECT m WHERE <text col> LIKE 'Name%')  (kind cite)
  heavy    "top heavy / bottom heavy / hierarchy / org structure / management level"
           -> COUNT(*) GROUP BY the level column ORDER BY n DESC                                  (kind agg)
  rank     "top [N] / best / highest ..." + a measure: the numeric columns of an asked year (the year banner
           row above the header, or a year in the header) or a numeric column the question names
           (only "top/best" and none of count/total/average/per/each/":" -- else the filtered keyword pick stays)
           -> GROUP BY the key column ORDER BY SUM(measure) DESC LIMIT N (default 3)               (kind agg)
Plan 126 E3 (L11, bin2md 15 gate (p)): GROUP BY / NOT NULL use the hidden `<key>__key` twin and numeric operands
the `__num` twin when the db has one (raw column + CAST only when it has none); the raw key is shown via MIN().
Every SQL carries MIN(t.rowid)/t.rowid AS _row (xlsx rule) and an op descriptor (schema/answer.schema.json).
"""
import json
import re
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

CMP = re.compile(r"\b(higher|lower|more|less|greater|larger|smaller|bigger|fewer)\s+((?:[a-z][\w-]*\s+){0,5}?)than\s+"
                 r"[\"']?([A-Za-z0-9][\w&.' -]{0,60}?)[\"']?\s*(?:[?.!,;]|$)", re.I)
HEAVY = re.compile(r"\b(top[- ]heavy|bottom[- ]heavy|hierarch\w*|org(?:ani[sz]ation(?:al)?)?\s+(?:structure|chart|levels?)"
                   r"|management\s+levels?|seniority)\b", re.I)
RANK = re.compile(r"\b(top|best)\b(?:\s+(\d{1,2})\b)?", re.I)
# a rank ask is ONLY a rank: a count/total/average/filter ask ("for X in state FL: how many ..., which ... highest")
# keeps its filtered keyword pick (cihc S3-19573/3508/7380 lost recall when this fired on them).
NOTRANK = re.compile(r"\b(how many|number of|count|total|sum|average|avg|mean|per|each|for \w+ \w+ in|with)\b|:", re.I)
YEAR = re.compile(r"\b((?:19|20)\d{2})\b")
STOP = {"the", "and", "for", "what", "which", "who", "were", "was", "are", "is", "in", "of", "by", "a", "an", "to",
        "top", "best", "highest", "largest", "biggest", "leading", "does", "did", "has", "have", "than"}


def qi(s):
    return '"' + s.replace('"', '""') + '"'


def ql(s):
    return "'" + s.replace("'", "''") + "'"


def toks(s):
    return [t for t in re.findall(r"[a-z0-9]+", s.lower()) if t]


def twin(db, table, col, suf):
    """L11 / bin2md 15 gate (p): the hidden generated `<col><suf>` twin (__key / __num / __dt) when the db has it."""
    try:
        names = {r[1] for r in db.execute(f"PRAGMA table_xinfo({qi(table)})")}
    except sqlite3.Error:
        return None
    return col + suf if col + suf in names else None


def num(db, table, col):
    """a numeric operand: the __num twin, else CAST(col AS REAL)."""
    n = twin(db, table, col, "__num")
    return f"t.{qi(n)}" if n else f"CAST(t.{qi(col)} AS REAL)"


def tables(schema):
    return [t for t in schema.get("tables", []) if t.get("sqlname")]


def pick(t, sql, kind, op, by, flt=None, extra=None):
    p = {"sqlname": t["sqlname"], "file": t.get("file"), "sheet": t.get("sheet"), "hdr_row": t.get("hdr_row"),
         "rows": (t.get("shape") or {}).get("rows"), "join": [], "cols": [], "label": None, "sql": sql,
         "by": by, "kind": kind, "op": op}
    if flt is not None:
        p["filter"] = flt
    p.update(extra or {})
    return p


def measure_score(col, words):
    ct = set(toks(col))
    hit = len(ct & words)
    return (hit, -len(ct - words)) if hit else None


def rule_compare(q, schema, db):
    m = CMP.search(q)
    if not m:
        return []
    word, mw, name = m.group(1).lower(), set(toks(m.group(2))) - STOP, m.group(3).strip()
    if not mw or len(name) < 2:
        return []
    op = "<" if word in ("lower", "less", "smaller", "fewer") else ">"
    best = None
    for t in tables(schema):
        cols = t.get("columns", [])
        nums = [(measure_score(c["sqlname"], mw), c["sqlname"]) for c in cols if c.get("type") == "n"]
        nums = [x for x in nums if x[0]]
        if not nums:
            continue
        sc, mc = max(nums)
        for c in cols:
            if c.get("type") != "s":
                continue
            try:
                n = db.execute(f"SELECT COUNT(*) FROM {qi(t['sqlname'])} WHERE {qi(c['sqlname'])} LIKE ?",
                               (name.replace("%", "") + "%",)).fetchone()[0]
            except sqlite3.Error:
                continue
            if n >= 1:
                key = (sc, -n, (t.get("shape") or {}).get("rows") or 0)
                if best is None or key > best[0]:
                    best = (key, t, c["sqlname"], mc)
                break
    if not best:
        return []
    _, t, dim, mc = best
    T, D, M = qi(t["sqlname"]), qi(dim), qi(mc)
    MV = num(db, t["sqlname"], mc)
    ref = f"(SELECT {MV.replace('t.', 't2.', 1)} FROM {T} t2 WHERE t2.{D} LIKE {ql(name + '%')} LIMIT 1)"
    where = f"{MV} {op} {ref}"
    sql = (f"SELECT t.rowid AS _row, t.{D}, t.{M} FROM {T} t WHERE {where} "
           f"ORDER BY {MV} {'DESC' if op == '>' else 'ASC'}")
    return [pick(t, sql, "cite", {"kind": "filter", "table": t["sqlname"], "where": where,
                                  "order": [{"col": mc, "dir": "desc" if op == ">" else "asc"}]},
                 "rank-compare", where, {"cols": [dim, mc], "label": dim, "cite": None})]


def rule_heavy(q, schema, db):
    if not HEAVY.search(q):
        return []
    cand = [(((t.get("shape") or {}).get("rows") or 0), t, c["sqlname"]) for t in tables(schema)
            for c in t.get("columns", []) if c.get("type") == "s" and "level" in toks(c["sqlname"])]
    if not cand:
        return []
    _, t, dim = max(cand, key=lambda x: x[0])
    T, D = qi(t["sqlname"]), qi(dim)
    K = qi(twin(db, t["sqlname"], dim, "__key") or dim)
    sql = (f"SELECT MIN(t.rowid) AS _row, MIN(t.{D}) AS {D}, COUNT(*) AS n FROM {T} t "
           f"WHERE t.{K} IS NOT NULL AND t.{K} <> '' GROUP BY t.{K} ORDER BY n DESC")
    return [pick(t, sql, "agg", {"kind": "group", "table": t["sqlname"], "keys": [dim],
                                 "aggs": [{"fn": "count", "col": "*"}], "order": [{"col": "n", "dir": "desc"}]},
                 "rank-group", None, {"cols": [dim], "label": dim})]


def year_cols(t, year, out):
    """numeric columns of `year`: a header naming it, else the year banner row just above the header."""
    nums = [c for c in t.get("columns", []) if c.get("type") == "n"]
    named = [c["sqlname"] for c in nums if year in c.get("name", "") or year in c["sqlname"]]
    if named:
        return named
    hdr, tbl = t.get("hdr_row"), t.get("tbl")
    if hdr is None or tbl is None or not t.get("file"):
        return []
    f = Path(out) / (t["file"] + ".prg.jsonl")
    if not f.is_file():
        return []
    want, banner = f'"r":{hdr - 1},', {}
    with f.open(encoding="utf-8", errors="replace") as fh:
        for line in fh:
            if '"k":"cell"' not in line or want not in line:
                continue
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if r.get("tbl") == tbl and r.get("r") == hdr - 1 and YEAR.fullmatch(str(r.get("v", "")).strip()):
                banner[int(r["c"])] = str(r["v"]).strip()
    if not banner:
        return []
    starts = sorted(banner)
    res = []
    for c in nums:
        k = c.get("col")
        if k is None:
            continue
        owner = [s for s in starts if s <= k]
        if owner and banner[owner[-1]] == year:
            res.append(c["sqlname"])
    return res


def rule_rank(q, schema, db, out):
    m = RANK.search(q)
    if not m or NOTRANK.search(q):
        return []
    k = int(m.group(2)) if m.group(2) else 3
    k = max(1, min(k, 50))
    years = YEAR.findall(q)
    words = set(toks(q)) - STOP - set(years)
    best = None
    for t in tables(schema):
        cols = t.get("columns", [])
        txt = [c["sqlname"] for c in cols if c.get("type") == "s"]
        if not txt:
            continue
        mcols, lab = [], ""
        if years:
            mcols, lab = year_cols(t, years[0], out), "total_" + years[0]
        if not mcols:
            sc = [(measure_score(c["sqlname"], {w for w in words if len(w) >= 4}), c["sqlname"])
                  for c in cols if c.get("type") == "n"]
            sc = [x for x in sc if x[0] and x[0][1] == 0]
            if sc:
                mcols = [max(sc)[1]]
                lab = "total_" + mcols[0]
        if not mcols:
            continue
        key = (len(mcols), (t.get("shape") or {}).get("rows") or 0)
        if best is None or key > best[0]:
            best = (key, t, txt, mcols, lab)
    if not best:
        return []
    _, t, txt, mcols, lab = best
    T, D = qi(t["sqlname"]), qi(txt[0])
    shown = "".join(f", MIN(t.{qi(c)}) AS {qi(c)}" for c in txt[1:2])
    K = qi(twin(db, t["sqlname"], txt[0], "__key") or txt[0])
    expr = " + ".join(f"COALESCE({num(db, t['sqlname'], c)}, 0)" for c in mcols)
    sql = (f"SELECT MIN(t.rowid) AS _row, MIN(t.{D}) AS {D}{shown}, SUM({expr}) AS {qi(lab)} FROM {T} t "
           f"WHERE t.{K} IS NOT NULL AND t.{K} <> '' GROUP BY t.{K} ORDER BY {qi(lab)} DESC LIMIT {k}")
    return [pick(t, sql, "agg", {"kind": "group", "table": t["sqlname"], "keys": [txt[0]],
                                 "aggs": [{"fn": "sum", "col": c} for c in mcols],
                                 "order": [{"col": lab, "dir": "desc"}], "limit": k},
                 "rank-top", None, {"cols": txt[:2] + mcols, "label": txt[0]})]


def main():
    out, q = sys.argv[1], sys.argv[2]
    schema = json.loads((Path(out) / "schema.prg.json").read_text())
    with closing(sqlite3.connect(f"file:{Path(out) / 'case.prg.db'}?mode=ro", uri=True)) as db:
        for rule in (rule_compare, rule_heavy):
            r = rule(q, schema, db)
            if r:
                break
        else:
            r = rule_rank(q, schema, db, out)
        if r:  # a rule's SQL must run, else no pick (never trade the keyword pick for a broken SQL)
            try:
                db.execute(r[0]["sql"] + ("" if " LIMIT " in r[0]["sql"] else " LIMIT 1")).fetchall()
            except sqlite3.Error:
                r = []
    print(json.dumps(r))


if __name__ == "__main__":
    main()

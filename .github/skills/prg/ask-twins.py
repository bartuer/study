#!/usr/bin/env python3
"""Plan 15 C: expose spec additions and normalize proven key/date predicates.

schema OUT -> ask-local DDL (the spec cache-key artifacts are never changed).
plan OUT PLAN -> normalized ask_plan JSON. Unsupported SQL is kept as written.
"""
import json
import re
import sqlite3
import sys
from contextlib import closing
from pathlib import Path


ID = r'(?:"(?:[^"]|"")*"|[A-Za-z_][A-Za-z0-9_]*)'
TOKEN = re.compile(r"--[^\n]*|/\*.*?\*/|'(?:[^']|'')*'|" + ID + r"|>=|<=|!=|<>|==|\S", re.S)
KEY = re.compile(r"([A-Za-z]{1,6})[\t\n\r\f\v _-]*([0-9]+)", re.ASCII)


def ident(s):
    return s[1:-1].replace('""', '"') if s.startswith('"') else s


def qi(s):
    return '"' + s.replace('"', '""') + '"'


def literal(s):
    return s[1:-1].replace("''", "'") if s.startswith("'") else None


def canon(s):
    m = KEY.fullmatch(s.strip(" \t\n\r\f\v"))
    return m[1].upper() + (m[2].lstrip("0") or "0") if m else None


def tokens(s):
    # Keep comments: removing a comment between tokens can change their meaning.
    return TOKEN.findall(s)


def columns(out):
    with closing(sqlite3.connect((out / "case.prg.db").as_uri() + "?mode=ro", uri=True)) as db:
        return {t: {r[1] for r in db.execute(f"PRAGMA table_xinfo({qi(t)})")}
                for (t,) in db.execute("SELECT name FROM sqlite_master WHERE type IN ('table','view')")}


def schema(out):
    text = (out / "schema.prg.sql").read_text()
    clean = out / "clean.prg.json"
    if not clean.exists():
        return text
    added = {}
    for entry in json.loads(clean.read_text()).get("applied", []):
        m = re.fullmatch(r"added (\w+)\.(\w+__(?:dt|num|key))", entry.get("did", ""))
        if m:
            added.setdefault(m[1], []).append(m[2])
    actual = columns(out)
    # Insert the columns inside their existing table block, also usable by num-rewrite.jq.
    for table, names in added.items():
        rx = re.compile(r'(CREATE TABLE\s+' + re.escape(qi(table)) + r'\s*\(\n)(.*?)(\n\);)', re.S)
        def append(m):
            cols = [c for c in names if c in actual.get(table, ())
                    and not re.search(r'^\s*' + re.escape(qi(c)) + r'\s', m[2], re.M)]
            extra = "".join(f'\n  {qi(c)} {"REAL" if c.endswith("__num") else "TEXT"},' for c in cols)
            return m[1] + extra.lstrip("\n") + ("\n" if extra else "") + m[2] + m[3]
        text = rx.sub(append, text)
    with closing(sqlite3.connect((out / "case.prg.db").as_uri() + "?mode=ro", uri=True)) as db:
        indexes = [r[0] + ";" for r in db.execute(
            "SELECT sql FROM sqlite_master WHERE type='index' AND name LIKE 'ix_%' AND sql IS NOT NULL ORDER BY name")]
    return text + ("\n-- Persisted clean-spec indexes (prefer their leading columns):\n" + "\n".join(indexes) if indexes else "")


def rewrite(sql, table, cols):
    spans = list(TOKEN.finditer(sql))
    ts = [m.group() for m in spans]
    if any(t.startswith(("--", "/*")) for t in ts):
        return sql
    aliases = {"t": table}
    for i, t in enumerate(ts[:-1]):
        if t.upper() in ("FROM", "JOIN") and re.fullmatch(ID, ts[i + 1]):
            tb = ident(ts[i + 1])
            j = i + 2
            if j < len(ts) and ts[j].upper() == "AS":
                j += 1
            if j < len(ts) and re.fullmatch(ID, ts[j]) and ts[j].upper() not in (
                    "WHERE", "ON", "JOIN", "LEFT", "RIGHT", "INNER", "GROUP", "ORDER", "LIMIT", "UNION"):
                al = ident(ts[j])
                if al in aliases and aliases[al] != tb:
                    # Shadowed aliases require scope resolution; leave this expression to the model.
                    return sql
                aliases[al] = tb

    def operand(i):
        if i >= len(ts):
            return None
        if ts[i].upper() in ("UPPER", "LOWER", "TRIM", "DATE", "CAST") and ts[i + 1:i + 2] == ["("]:
            inner = operand(i + 2)
            if inner:
                end, al, col = inner
                if ts[i].upper() == "CAST" and [x.upper() for x in ts[end:end + 2]] == ["AS", "TEXT"]:
                    end += 2
                if ts[end:end + 1] == [")"]:
                    return end + 1, al, col
        if i + 2 < len(ts) and ts[i + 1] == "." and ident(ts[i]) in aliases and re.fullmatch(ID, ts[i + 2]):
            return i + 3, ident(ts[i]), ident(ts[i + 2])
        return None

    def twin(al, col, suffix):
        name = col if col.endswith(suffix) else col + suffix
        alias = al if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", al) else qi(al)
        return f"{alias}.{qi(name)}" if name in cols.get(aliases.get(al), ()) else None

    edits = {}
    i = 0
    while i < len(ts):
        left = operand(i)
        if not left:
            i += 1
            continue
        end, al, col = left
        op = ts[end].upper() if end < len(ts) else ""
        rhs = operand(end + 1)
        value = literal(ts[end + 1]) if end + 1 < len(ts) else None
        key = twin(al, col, "__key")
        dt = twin(al, col, "__dt")
        if not dt and value and re.fullmatch(r"\d{4}-\d{2}-01", value) and twin(al, col, "__end"):
            dt = twin(al, col, "__start")
        if key and op in ("=", "==", "LIKE") and value is not None:
            v = value.strip("%") if op == "LIKE" else value
            # LIKE's internal wildcards are meaningful, not ID separators.
            escape = end + 2 < len(ts) and ts[end + 2].upper() == "ESCAPE"
            val = canon(v) if op != "LIKE" or not escape and not re.search(r"[%_]", v) else None
            if val is not None:
                edits[i] = (end + 2, key + " = '" + val + "'")
        elif key and op in ("=", "==") and rhs and twin(rhs[1], rhs[2], "__key"):
            edits[i] = (rhs[0], key + " = " + twin(rhs[1], rhs[2], "__key"))
        elif key and op == "IN" and [s.upper() for s in ts[end + 1:end + 3]] == ["(", "SELECT"]:
            sel = operand(end + 3)
            if sel and twin(sel[1], sel[2], "__key"):
                edits[i] = (end, key)
                edits[end + 3] = (sel[0], twin(sel[1], sel[2], "__key"))
        elif dt and op in ("=", "==", "<", ">", "<=", ">=", "BETWEEN") and value and re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            # Do not guess the interpretation of a slash-date bound.
            if op != "BETWEEN" or ([s.upper() for s in ts[end + 2:end + 3]] == ["AND"] and end + 3 < len(ts)
                                  and re.fullmatch(r"'\d{4}-\d{2}-\d{2}'", ts[end + 3])):
                edits[i] = (end, dt)
        i = max(i + 1, edits.get(i, (end, ""))[0])
    if edits:
        out = []
        last = 0
        for i, (end, replacement) in sorted(edits.items()):
            out.extend((sql[last:spans[i].start()], replacement))
            last = spans[end - 1].end()
        sql = "".join(out) + sql[last:]
    return decorrelate(sql, table, cols)


def decorrelate(sql, table, cols):
    """Simple conjunctive EXISTS equijoin -> indexed IN; never flatten OR/nested selects."""
    if any(t.upper() == "NOT" for t in tokens(sql)):
        return sql
    rx = re.compile(rf"\bEXISTS\s*\(\s*SELECT\s+1\s+FROM\s+(?P<tb>{ID})\s+(?:AS\s+)?(?P<alias>{ID})\s+WHERE\s+", re.I)
    def replace(m):
        start, depth, j = m.end(), 1, m.end()
        q = None
        while j < len(sql) and depth:
            ch = sql[j]
            if q:
                if ch == q:
                    if j + 1 < len(sql) and sql[j + 1] == q:
                        j += 1
                    else:
                        q = None
            elif ch in "'\"":
                q = ch
            elif ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
            j += 1
        if depth:
            return None
        body = sql[start:j - 1]
        if re.search(r"\b(?:OR|SELECT|NOT|LIMIT|GROUP|UNION)\b", body, re.I):
            return None
        alias, tb = ident(m["alias"]), ident(m["tb"])
        # The sole outer reference must be one positive equality on a proven twin.
        eq = re.compile(rf"(?P<a>{ID})\s*\.\s*(?P<c>{ID})\s*=\s*(?P<b>{ID})\s*\.\s*(?P<d>{ID})")
        for e in eq.finditer(body):
            a, c, b, d = map(ident, (e["a"], e["c"], e["b"], e["d"]))
            if a == "t" and b == alias:
                a, c, b, d = b, d, a, c
            if a != alias or b != "t" or not c.endswith(("__key", "__dt")) or not d.endswith(("__key", "__dt")):
                continue
            if c not in cols.get(tb, ()) or d not in cols.get(table, ()):
                continue
            rest = body[:e.start()] + "1=1" + body[e.end():]
            if re.search(r'(?:\bt|"t")\s*\.', rest, re.I):
                continue
            return j, f't.{qi(d)} IN (SELECT {qi(alias)}.{qi(c)} FROM {qi(tb)} {qi(alias)} WHERE {rest})'
        return None
    # Only one replacement per pass; recursively process the remainder, not generated SQL.
    for m in rx.finditer(sql):
        if re.search(r"\bNOT\s*$", sql[:m.start()], re.I) or ident(m["alias"]) == "t":
            continue
        result = replace(m)
        if result:
            end, new = result
            tail = sql[end:].lstrip(" \t\r\n)")
            if tail and not re.match(r"(?:AND|OR)\b", tail, re.I):
                continue
            return sql[:m.start()] + new + decorrelate(sql[end:], table, cols)
    return sql


def plan(out, path):
    p = json.loads(path.read_text())
    cols = columns(out)
    for entry in p.get("tables", []):
        wh = entry.get("where")
        if isinstance(wh, str) and wh:
            new = rewrite(wh, entry["table"], cols)
            if new != wh:
                entry["where"] = new
                print(f'prg-ask twin: {entry["table"]} WHERE {new}', file=sys.stderr)
    return json.dumps(p, separators=(",", ":"))


if __name__ == "__main__":
    out = Path(sys.argv[2]).resolve()
    if sys.argv[1] == "schema" and len(sys.argv) == 3:
        print(schema(out))
    elif sys.argv[1] == "plan" and len(sys.argv) == 4:
        print(plan(out, Path(sys.argv[3])))
    else:
        sys.exit("usage: ask-twins.py schema OUT | plan OUT PLAN")

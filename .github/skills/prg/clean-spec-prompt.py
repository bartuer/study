#!/usr/bin/env python3
"""clean-spec-prompt.py -- plan 117 B: the clean-spec prompt body + the alias map-back.

  prompt OUT MAP   -> stdout: the "== tables ==" + "== joins ==" prompt blocks for OUT/schema.prg.json and
                      OUT/join.prg.jsonl; MAP <- {"T1":"<real sqlname>",...}.
  back MAP SPEC    -> rewrite SPEC in place: every T<n> table (bare, or "T<n>.col") -> the real sqlname,
                      then trim to <= 1024 bytes (drop n, g, u, i, k tail, t tail in that order).

B.1 (i): a table whose sqlname is longer than ALIAS_MIN (real h20a7 corpora reach 95 chars, over the 64 cap the
model once had to copy) is shown as T<n>; short names (the rare1m fixture's orders_xlsx_orders) stay as-is, so
the model copies them exactly as before.  B.2: one line per table (names once, not per column), only tables
with >= 2 columns on the row axis (forms/kv and 1-column lists carry no join/twin worth a spec), join rows only
"candidate" ones, endpoints as table.col (aliases), no file names repeated.
"""
import json, os, re, sys

ALIAS_MIN = 24
CAP = 1024
JBUDGET = 2600   # 117 S.3: joins block bytes; whole prompt <= today p90 (4.5 KB) x 1.5


def load(out):
    sj = json.load(open(f"{out}/schema.prg.json"))
    joins = []
    try:
        for ln in open(f"{out}/join.prg.jsonl"):
            ln = ln.strip()
            if ln:
                r = json.loads(ln)
                if r.get("k") is None:
                    joins.append(r)
    except FileNotFoundError:
        pass
    return sj, joins


def twins(out):
    """bin2md 15 C.4: {(table, col__dt|col__key|col__num)} the build already made (schema.prg.sql CREATE TABLE blocks)."""
    tw, cur = set(), None
    try:
        for ln in open(os.path.join(out, "schema.prg.sql"), encoding="utf-8", errors="replace"):
            m = re.match(r'\s*CREATE TABLE\s+"((?:[^"]|"")+)"', ln)
            if m:
                cur = m.group(1).replace('""', '"')
                continue
            if cur and re.match(r"\s*\);?\s*$", ln):
                cur = None
                continue
            m = cur and re.match(r'\s*"((?:[^"]|"")+__(?:dt|key|num|start))"\s', ln)
            if m:
                tw.add((cur, m.group(1)))
    except FileNotFoundError:
        pass
    return tw


def prompt(out, mapf):
    sj, joins = load(out)
    tabs = [t for t in sj.get("tables", []) if t.get("axis", "row") == "row" and len(t.get("columns", [])) >= 2]
    amap, name, n = {}, {}, 0
    for t in tabs:
        s = t["sqlname"]
        if len(s) > ALIAS_MIN:
            n += 1
            a = f"T{n}"
            amap[a] = s
            name[s] = a
        else:
            name[s] = s
    json.dump(amap, open(mapf, "w"))
    o = ["== tables: NAME rows=N file: col type (s=text n=num with __num twin; K=__key twin exists; D=a/b: a date cells, b d/m/y; DT=__dt twin exists, never retype it) =="]
    byfs, sig, tw, mixed = {}, {}, twins(out), []
    for t in tabs:
        byfs[(t.get("file"), t.get("sheet") or "")] = t
        cols = []
        table_mixed = []
        for c in t["columns"]:
            x = f"{c['sqlname']} {c.get('type')}"
            if c.get("kid"):
                x += " K"
            if c.get("dpop"):
                x += f" D={c['dpop']}/{c.get('dmy', 0)}"
            if (t["sqlname"], c["sqlname"] + "__dt") in tw or (t["sqlname"], c["sqlname"] + "__start") in tw:
                x += " DT"   # __start/__end = a period column (Mar-2024) bin2md already parses
            elif c.get("type") == "date" or c.get("dpop"):
                mixed.append(f"{name[t['sqlname']]}.{c['sqlname']}")   # 15 C.4: date cells, no __dt twin = the t target
                table_mixed.append(c["sqlname"])
            cols.append(x)
        cs = ", ".join(cols)
        nm = name[t["sqlname"]]
        rows = t.get("shape", {}).get("rows", 0)
        if cs in sig:      # fragment of one table split over files: columns said once
            o.append(f"{nm} rows={rows}: as {sig[cs]}")
        else:
            sig[cs] = nm
            o.append(f"{nm} rows={rows}: {cs}")
        if table_mixed:
            o.append(f"{nm} mixed/untyped: {', '.join(table_mixed)} (date retype targets; no existing __dt)")

    if mixed:   # 15 C.4 (117 Z.1 RC3): the columns a t date entry is FOR (dates mixed/untyped, no ISO twin yet)
        o.append("== mixed/untyped date columns (no __dt twin: these, and only these, take t date) == " + ", ".join(mixed[:12]))

    def ep(e):
        if e.get("view"):
            stem = e["view"][:-5] if e["view"].endswith("__all") else e["view"]
            for t in tabs:
                if t["sqlname"].startswith(stem):
                    for c in t["columns"]:
                        if c.get("name") == e.get("hdr"):
                            return f"{e['view']}.{c['sqlname']}"
            return None
        t = byfs.get((e.get("file"), e.get("sheet") or ""))
        if not t:
            return None
        for c in t["columns"]:
            if c.get("col") == e.get("col"):
                return f"{name[t['sqlname']]}.{c['sqlname']}"
        return None

    # 117 S.3 (S.1 cause spec-prune/spec-wrong-k): the old key groups kept only groups with a K member and 6
    # partial edges -- cd06/cd12 needed edges (0.82/0.67 contain, no kid) never reached the model.  Now: every
    # "candidate" row (cross-name overlaps included), fragment tables folded into their <stem>__all view, then
    # per TABLE PAIR the top 2 edges by (contain, n_shared): "a.c = b.c contain/n_shared [K]".  Pairs ordered
    # by their best edge; the block stops at JBUDGET bytes and names the rest (no silent cap).
    views = sorted({e["view"] for r in joins for e in (r["l"], r["r"]) if e.get("view")}, key=len, reverse=True)
    real = {v: k for k, v in name.items()}
    kc = {f"{name[t['sqlname']]}.{c['sqlname']}" for t in tabs for c in t["columns"] if c.get("kid")}

    vn = {}   # long view names get the next T<n> alias too (map-back is by T<n>)
    nx = len(amap)
    for v in sorted(views):
        if len(v) > ALIAS_MIN:
            nx += 1
            amap[f"T{nx}"] = v
            vn[v] = f"T{nx}"
        else:
            vn[v] = v
    json.dump(amap, open(mapf, "w"))
    if views:
        mem = lambda v: [name[t["sqlname"]] for t in tabs if t["sqlname"].startswith(v[:-5] + "_") and t["sqlname"] != v]
        o.append("== views (X__all = UNION of its fragment tables; join on the view) ==")
        o.append("; ".join(f"{vn[v]}={'+'.join(mem(v))}" for v in sorted(views)))

    def fold(x):  # fragment table endpoint (or a raw view endpoint) -> the view endpoint, aliased
        t, c = x.split(".", 1)
        rt = real.get(t, t)
        if rt in vn:
            return f"{vn[rt]}.{c}", x in kc
        for v in views:
            if rt.startswith(v[:-5] + "_") and rt != v:
                return f"{vn[v]}.{c}", x in kc
        return x, x in kc
    best = {}
    for r in joins:
        if r.get("verdict") != "candidate":
            continue
        a, b = ep(r["l"]), ep(r["r"])
        if not a or not b:
            continue
        (a, ka), (b, kb) = fold(a), fold(b)
        if a.split(".")[0] == b.split(".")[0]:
            continue
        if b < a:
            a, b, ka, kb = b, a, kb, ka
        sc = (r.get("contain") or 0, r.get("n_shared") or 0)
        e = best.setdefault((a.split(".")[0], b.split(".")[0]), {})
        if sc > e.get((a, b), ((-1, 0), 0))[0]:
            e[(a, b)] = (sc, ka or kb)
    pairs = []
    for pk, ed in best.items():
        # within a pair: id-like (K) edges first, then by expected matches contain x n_shared (cd12: the needed
        # kpi_handle 0.83/10 K lost to kpi_name 1/18 by contain alone)
        top = sorted(ed.items(), key=lambda kv: (kv[1][1], kv[1][0][0] * kv[1][0][1]), reverse=True)[:2]
        top = top[:1] + [x for x in top[1:] if x[1][0][1] >= 3 and (x[1][0][0] >= 0.5 or x[1][0][1] >= 10)]   # 2nd edge: not noise
        s0 = top[0][1][0]
        pairs.append(((s0[0] >= 0.8, s0[1], s0[0]), pk, top))   # near-subset first, then by overlap size
    pairs.sort(key=lambda x: (x[0], x[1]), reverse=True)
    o.append("== joins per table pair (bin2md --join; a.c = b.c contain/n_shared, K = id-like; top 2 per pair) ==")
    used, n_out, n_red = 0, 0, 0
    par = {}

    def f_(x):
        while par.setdefault(x, x) != x:
            par[x] = par[par[x]]
            x = par[x]
        return x
    for sc, pk, top in pairs:
        (a0, b0), (s0, _) = top[0]
        if s0[0] >= 0.99:   # a subset chain already listed (a=b, b=c) implies a=c: say it once
            if f_(a0) == f_(b0):
                n_red += 1
                continue
            par[f_(a0)] = f_(b0)
        ln = "; ".join(f"{a} = {b} {s[0]:g}/{s[1]}" + (" K" if k else "") for (a, b), (s, k) in top)
        if used + len(ln) > JBUDGET:
            break
        o.append(ln)
        used += len(ln) + 1
        n_out += 1
    if n_out + n_red < len(pairs):
        o.append(f"(+{len(pairs) - n_out - n_red} weaker pairs not listed; {n_red} implied by a chain above)")
    elif n_red:
        o.append(f"({n_red} pairs implied by a chain above: a=b and b=c give a=c)")
    print("\n".join(o))


def back(mapf, specf):
    amap = json.load(open(mapf))
    sp = json.load(open(specf))
    rx = re.compile(r"\bT\d+\b")
    sub = lambda s: rx.sub(lambda m: amap.get(m.group(0), m.group(0)), s) if isinstance(s, str) else s

    def walk(v):
        if isinstance(v, list):
            return [walk(x) for x in v]
        return sub(v)

    for key in ("t", "k", "i", "g", "u"):
        if key in sp:
            sp[key] = walk(sp[key])
    if "n" in sp:
        sp["n"] = sub(sp["n"])
    dump = lambda: json.dumps(sp, separators=(",", ":"), ensure_ascii=False)
    dropped = []
    for key in ("n", "g", "u", "i", "t", "k"):   # 117 S.3: k is the lever (S.1), t goes first
        while len(dump().encode()) > CAP and key in sp:
            if isinstance(sp[key], list) and len(sp[key]) > 1 and key in ("k", "t"):
                sp[key].pop()
                dropped.append(key)
            else:
                del sp[key]
                dropped.append(key)
    open(specf, "w").write(dump())
    if dropped:
        print("trimmed=" + ",".join(dropped), file=sys.stderr)


TWIN = ("__key", "__num", "__dt")


def post(out, specf, logf):
    """117 S.3 post-validator, model-free: the spec only ADDS (README "spec protocol").  Drops, in place:
      k  -- an endpoint table/column not in the corpus; no join.prg.jsonl row with n_shared > 0 between the two
            columns (fragment tables and their <stem>__all view are one table; a __key/__num/__dt twin is its base
            column); an n:n edge with no kid side;
      t  -- a date/num retype of a join endpoint (a column of a kept k edge, or of a contain >= 0.99 join row with a kid side or n_shared >= 10)
            or of a kid column (S.1 cd06: quarter_end_ref -> date broke the joins); "key" only adds a twin, kept.
    Writes the drops as JSONL to LOGF (one {"f","e","why"} per drop); prints "dropped=N" to stderr."""
    sj, joins = load(out)
    tabs = [t for t in sj.get("tables", []) if t.get("sqlname")]   # col-axis tables (pdf) carry no sqlname
    views = sorted({e["view"] for r in joins for e in (r["l"], r["r"]) if e.get("view")}, key=len, reverse=True)

    def canon(t):
        if t in views:
            return t
        for v in views:
            if t.startswith(v[:-5] + "_"):
                return v
        return t
    cols, kid = {}, set()
    for t in tabs:
        for c in t["columns"]:
            cols.setdefault(canon(t["sqlname"]), set()).add(c["sqlname"])
            cols.setdefault(t["sqlname"], set()).add(c["sqlname"])
            if c.get("kid"):
                kid.add((canon(t["sqlname"]), c["sqlname"]))
    byfs = {(t.get("file"), t.get("sheet") or ""): t for t in tabs}

    def ep(e):
        if e.get("view"):
            st = e["view"][:-5]
            for t in tabs:
                if t["sqlname"].startswith(st + "_"):
                    for c in t["columns"]:
                        if c.get("name") == e.get("hdr"):
                            return (e["view"], c["sqlname"])
            return None
        t = byfs.get((e.get("file"), e.get("sheet") or ""))
        for c in (t or {}).get("columns", []):
            if c.get("col") == e.get("col"):
                return (canon(t["sqlname"]), c["sqlname"])
        return None
    shared, strong = {}, set()
    for r in joins:
        a, b = ep(r["l"]), ep(r["r"])
        if a and b:
            k = frozenset([a, b])
            shared[k] = max(shared.get(k, 0), r.get("n_shared") or 0)
            if (r.get("contain") or 0) >= 0.99 and r.get("verdict") == "candidate" and (a in kid or b in kid or (r.get("n_shared") or 0) >= 10):
                strong.update([a, b])   # a subset join with an id-like side: its columns are join keys

    def base(tc):
        t, c = tc.split(".", 1)
        for w in TWIN:
            if c.endswith(w):
                c = c[: -len(w)]
        return (canon(t), c)
    sp = json.load(open(specf))
    tw = twins(out)
    drops, keepk = [], []
    for e in sp.get("k", []):
        a, b = base(e[0]), base(e[1])
        miss = [x for x in (a, b) if x[1] not in cols.get(x[0], ())]
        if miss:
            drops.append({"f": "k", "e": e, "why": "no column " + ",".join(f"{t}.{c}" for t, c in miss)})
        elif shared.get(frozenset([a, b]), 0) <= 0:
            drops.append({"f": "k", "e": e, "why": "n_shared=0 in join.prg.jsonl"})
        elif e[2] == "n:n" and a not in kid and b not in kid:
            drops.append({"f": "k", "e": e, "why": "n:n with no kid side"})
        else:
            keepk.append(e)
    ends = {base(x) for e in keepk for x in e[:2]} | strong
    keept = []
    for e in sp.get("t", []):
        tc, raw = base(e[0] + "." + e[1]), (canon(e[0]), e[1])
        if e[2] != "key" and (tc in ends or tc in kid or raw in kid):
            drops.append({"f": "t", "e": e, "why": f"{e[2]} retype of a join endpoint/kid"})
        elif (e[0], e[1] + {"date": "__dt", "num": "__num", "key": "__key"}.get(e[2], "__?")) in tw or (
                e[2] == "date" and (e[0], e[1] + "__start") in tw):   # period col: __start/__end already parse it
            # 15 C.4: bin2md replaces the twin with the generic expression (no d/m/y or US datetime) -> 0 non-null
            drops.append({"f": "t", "e": e, "why": f"{e[2]} twin already exists (replace would drop its parse)"})
        else:
            keept.append(e)
    for f, v in (("k", keepk), ("t", keept)):
        if f in sp:
            if v:
                sp[f] = v
            else:
                del sp[f]
    open(specf, "w").write(json.dumps(sp, separators=(",", ":"), ensure_ascii=False))
    with open(logf, "a") as fh:
        for d in drops:
            fh.write(json.dumps(d, ensure_ascii=False) + "\n")
    print(f"dropped={len(drops)}", file=sys.stderr)


if __name__ == "__main__":
    if sys.argv[1:2] == ["prompt"] and len(sys.argv) == 4:
        prompt(sys.argv[2], sys.argv[3])
    elif sys.argv[1:2] == ["back"] and len(sys.argv) == 4:
        back(sys.argv[2], sys.argv[3])
    elif sys.argv[1:2] == ["post"] and len(sys.argv) == 5:
        post(sys.argv[2], sys.argv[3], sys.argv[4])
    else:
        sys.exit("usage: clean-spec-prompt.py prompt OUT MAP | back MAP SPEC | post OUT SPEC DROPLOG")

#!/usr/bin/env python3
"""prg-fanout.py -- prg-ask 116/B.2-B.3: fan-out self-check + composite key pick for the plan-on JOINs.

  prg-fanout.py DB SCHEMA JOINL < PLAN.json > PLAN.json     (stderr: one line per finding)

A 1-column equality key that is only HALF of a composite key (FX rate = (period, currency); GL map =
(bu, cost_center_code)) passes 115's equality-only rule yet fans out: every SUM over the join is x<k>.
For every 87/B.1 plan-on pick (.by == "plan-on", rowid pairs a ~ b) this MEASURES, never guesses:

  left  = rows of the n side (the side with more rows under its plan WHERE; tie -> a)
  join  = COUNT(*) of the emitted JOIN SQL
  join > left  -> fan-out x<join/left>.  B.2 key pick: a second column pair (c, d) is tried as
                  ON <key> AND a.c = b.d; its join count comes from ONE grouped COUNT (sum n_a*n_b over
                  the (key, c) tuples of each side, the plan WHEREs applied).  The pick is VALUE-based:
                  among pairs with 0 < count <= left the one keeping most rows wins (ties: candidate order).
                  Candidates (never chosen by name, only generated): every column pair of the two tables when
                  |cols_a| x |cols_b| <= PRG_FANOUT_ALL (200), else the join.prg.jsonl value-sharing pairs +
                  schema fk pairs + same-sqlname pairs, at most PRG_FANOUT_MAXC (60); a 3rd column only when no
                  2-column key brings the join back (<= 3 columns, the 116 A.1 contract).
                  found -> the pick's ON gains the AND, model_plan.on's pair becomes "t.k+c" / "t.k+d"
                  (116 B.1 composite form) and .composite records {was, now, rows, left, k}.
                  none  -> the JOIN is dropped and the pair goes to .no_key with why "fan-out x<k>: key
                  incomplete" (116 B.3): the planner is told, the SUM is never silently multiplied.
  116/D.1 row twin: when no value composite returns exactly the left rows and both tables have the same row count
  with the edge key equal at every aligned rowid (finbench:170/173 source_data_b1 ~ source_data2), the ON becomes
  a.rowid = b.rowid, model_plan.on "t._row" (by "row-twin"), .composite records by:"row-twin".
Equality per part as the emit does: c__key when both columns carry kid, <c>__dt / ISO text for dtfk pairs.
Always on in the caller (141 F).
"""
import json, os, re, sqlite3, sys

MAXC = int(os.environ.get("PRG_FANOUT_MAXC", "60"))
ALL = int(os.environ.get("PRG_FANOUT_ALL", "200"))


def say(s):
    print("prg-ask plan-on: " + s, file=sys.stderr)


def main():
    db, schema, joinl = sys.argv[1:4]
    plan = json.load(sys.stdin)
    picks = plan.get("pick") or []
    po = [p for p in picks if p.get("by") == "plan-on" and p.get("join_tbl") and p.get("sql")]
    if not po:
        json.dump(plan, sys.stdout); return
    S = json.load(open(schema))
    T = {t["sqlname"]: t for t in S.get("tables", []) if t.get("sqlname")}
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    con.execute("PRAGMA query_only = 1")

    def col(t, c):
        return next((x for x in (T.get(t) or {}).get("columns", []) if x.get("sqlname") == c), {})

    def kp(ta, ca, tb, cb):  # same rule as prg-ask kp() / m(): c__key, ISO date twin, raw
        A, B = col(ta, ca), col(tb, cb)
        if (A.get("kid") or 0) > 0 and (B.get("kid") or 0) > 0:
            return ca + "__key", cb + "__key"
        if (A.get("dtfk") or 0) > 0 and (B.get("dtfk") or 0) > 0:
            dt = lambda o, c: c + "__dt" if (o.get("dmn", 0) or 0) + (o.get("dsl", 0) or 0) + (o.get("dser", 0) or 0) > 0 else c
            return dt(A, ca), dt(B, cb)
        return ca, cb

    def q(c):
        return '"' + c.replace('"', '""') + '"'

    def n(sql):
        try:
            return con.execute(sql).fetchone()[0] or 0
        except Exception:
            return None

    def wh(t):
        w = sorted({p.get("filter") or p.get("plan_where") for p in picks
                    if p.get("sqlname") == t and p.get("join_tbl") is None and isinstance(p.get("filter") or p.get("plan_where"), str)})
        return " OR ".join(f"({x})" for x in w)

    def twin(ta, tb, cols):  # 116/D.1: row count equal and every key part equal at every aligned rowid -> rows, else 0
        na_, nb_ = n(f"SELECT COUNT(*) FROM {q(ta)}"), n(f"SELECT COUNT(*) FROM {q(tb)}")
        if not na_ or na_ != nb_:
            return 0
        eq = " AND ".join(f"a.{q(x)} = b.{q(y)}" for x, y in cols)
        same = n(f"SELECT COUNT(*) FROM {q(ta)} a JOIN {q(tb)} b ON a.rowid = b.rowid WHERE {eq}")
        # the key must carry information: a constant column is aligned by accident
        dv = n(f"SELECT COUNT(DISTINCT {q(cols[0][0])}) FROM {q(ta)}")
        return na_ if same == na_ and (dv or 0) > 1 else 0

    # join.prg.jsonl value-sharing pairs (bin2md --join; any header) -> (table, col) by file+sheet+hdr
    bn = lambda p: (p or "").rsplit("/", 1)[-1]
    idx = {}
    for t in T.values():
        for c in t.get("columns", []):
            idx.setdefault((bn(t.get("file")), t.get("sheet") or "", c.get("name")), (t["sqlname"], c["sqlname"]))
    shared = {}
    if os.path.isfile(joinl):
        tabs = {x for p in po for x in (p["sqlname"], p["join_tbl"])}
        with open(joinl) as f:
            for line in f:
                if '"n_shared"' not in line:
                    continue
                try:
                    j = json.loads(line)
                except ValueError:
                    continue
                if j.get("k") is not None or not j.get("n_shared"):
                    continue
                l = idx.get((bn(j["l"].get("file")), j["l"].get("sheet") or "", j["l"].get("hdr")))
                r = idx.get((bn(j["r"].get("file")), j["r"].get("sheet") or "", j["r"].get("hdr")))
                if l and r and l[0] in tabs and r[0] in tabs and l[0] != r[0]:
                    for x, y in ((l, r), (r, l)):
                        shared[(x, y)] = max(shared.get((x, y), 0), j["n_shared"])

    on = (plan.get("model_plan") or {}).get("on") or []
    drop, comp, nokey = set(), [], []
    for i, p in enumerate(picks):
        if p not in po:
            continue
        ta, tb, sql = p["sqlname"], p["join_tbl"], p["sql"]
        m = re.search(r"\bON (.*?)(?= WHERE | ORDER BY |$)", sql)
        if not m:
            continue
        wa, wb = wh(ta), wh(tb)
        na = n(f'SELECT COUNT(*) FROM {q(ta)} t' + (f" WHERE {wa}" if wa else ""))
        nb = n(f'SELECT COUNT(*) FROM {q(tb)} t' + (f" WHERE {wb}" if wb else ""))
        nj = n(f"SELECT COUNT(*) FROM ({sql})")
        if None in (na, nb, nj):
            continue
        left, lt = (na, ta) if na >= nb else (nb, tb)
        if nj <= left:
            continue
        k = nj / max(left, 1)
        # the key pairs of this pick (model_plan.on entries between ta and tb, oriented a=ta)
        keys = []
        for e in on:
            if not isinstance(e, dict):
                continue
            a, b = str(e.get("a", "")), str(e.get("b", ""))
            ta2, _, ca = a.replace('"', "").partition(".")
            tb2, _, cb = b.replace('"', "").partition(".")
            if (ta2, tb2) == (ta, tb):
                keys.append((ca, cb, e))
            elif (ta2, tb2) == (tb, ta):
                keys.append((cb, ca, e))
        kcols = [(x, y) for ca, cb, _ in keys for x, y in zip(ca.split("+"), cb.split("+"))]
        k0 = len(kcols)
        kcols0 = list(kcols)
        if not kcols or len(kcols) >= 3:
            best = None
        else:
            ca_all = [c["sqlname"] for c in T.get(ta, {}).get("columns", [])]
            cb_all = [c["sqlname"] for c in T.get(tb, {}).get("columns", [])]
            used_a, used_b = {x for x, _ in kcols}, {y for _, y in kcols}
            if len(ca_all) * len(cb_all) <= ALL:
                cand = [(x, y) for x in ca_all for y in cb_all]
            else:
                cand = [(x[1], y[1]) for (x, y), _ in sorted(shared.items(), key=lambda z: -z[1]) if x[0] == ta and y[0] == tb]
                for c in T.get(ta, {}).get("columns", []):
                    for f in c.get("fk") or []:
                        mm = re.match(r'^"([^"]+)"\."([^"]+)"$', f.get("join") or "")
                        if mm and mm.group(1) == tb:
                            cand.append((c["sqlname"], mm.group(2)))
                cand += [(x, x) for x in ca_all if x in cb_all]
            seen, cl = set(), []
            for x, y in cand:
                if x in used_a or y in used_b or (x, y) in seen:
                    continue
                seen.add((x, y)); cl.append((x, y))
            cl = cl[:MAXC]

            def tup(cols):  # grouped COUNT of the composite join (plan WHEREs applied)
                pa = [kp(ta, x, tb, y) for x, y in cols]
                ga = ", ".join(f"{q(x)} AS k{j}" for j, (x, _) in enumerate(pa))
                gb = ", ".join(f"{q(y)} AS k{j}" for j, (_, y) in enumerate(pa))
                nn = lambda side: " AND ".join(f"{q(c)} IS NOT NULL" for c in side)
                fa = nn([x for x, _ in pa]) + (f" AND ({wa})" if wa else "")
                fb = nn([y for _, y in pa]) + (f" AND ({wb})" if wb else "")
                g = ", ".join(str(j + 1) for j in range(len(pa)))
                eq = " AND ".join(f"x.k{j} = y.k{j}" for j in range(len(pa)))
                return n(f"SELECT SUM(x.n * y.n) FROM (SELECT {ga}, COUNT(*) AS n FROM {q(ta)} t WHERE {fa} GROUP BY {g}) x"
                         f" JOIN (SELECT {gb}, COUNT(*) AS n FROM {q(tb)} t WHERE {fb} GROUP BY {g}) y ON {eq}")

            best = None
            for depth in range(len(kcols) + 1, 4):
                res = []
                for x, y in cl:
                    r = tup(kcols + [(x, y)])
                    if r is not None and 0 < r:
                        res.append((r, x, y))
                ok = [z for z in res if z[0] <= left]
                if ok:
                    r, x, y = max(ok, key=lambda z: z[0])  # max() keeps the first of equal counts
                    best = (kcols + [(x, y)], r)
                    break
                if not res or depth == 3:
                    break
                r, x, y = min(res, key=lambda z: z[0])  # 3rd column: extend the tightest 2-column key
                kcols = kcols + [(x, y)]
                cl = [z for z in cl if z[0] != x and z[1] != y]
        was = [{"a": e.get("a"), "b": e.get("b")} for _, _, e in keys] or [{"a": f"{ta}.{p.get('on', {}).get('a')}", "b": f"{tb}.{p.get('on', {}).get('b')}"}]
        # 116/D.1 row twin: no value composite gives the left side back exactly (dropped, or rows lost: 170/173 best
        # tuple 2335 / 12467 of 14079) -> when both tables are row twins -- equal row count and the edge key equal at
        # EVERY aligned rowid (values, never header names) -- the true key is the row id, not a value tuple.
        if (not best or best[1] != left) and kcols0:
            tw = twin(ta, tb, kcols0)
            if tw:
                nsql = sql[:m.start(1)] + "a.rowid = b.rowid" + sql[m.end(1):]
                nj2 = n(f"SELECT COUNT(*) FROM ({nsql})")
                if nj2 is not None and 0 < nj2 <= left:
                    p["sql"] = nsql
                    p["on"] = {"a": "_row", "b": "_row"}
                    now = {"a": f"{ta}._row", "b": f"{tb}._row"}
                    comp.append({"was": was, "now": now, "rows": nj2, "left": left, "left_tbl": lt, "fanout": round(k, 2),
                                 "by": "row-twin", "twin_rows": tw})
                    ids = {id(e) for _, _, e in keys}
                    plan.setdefault("model_plan", {})["on"] = [e for e in on if id(e) not in ids] + [dict(now, by="row-twin")]
                    on = plan["model_plan"]["on"]
                    say(f"{' ; '.join(w['a'] + ' = ' + w['b'] for w in was)} fan-out x{k:.1f} ({nj} > {left} rows of {lt})"
                        f" -> row twins ({tw} rows, key equal at every rowid): ON a.rowid = b.rowid: {nj2} rows (116/D.1)")
                    continue
        if best:
            cols, r = best
            add = cols[k0:]
            extra = " AND ".join(f'a.{q(u)} = b.{q(v)}' for u, v in (kp(ta, x, tb, y) for x, y in add))
            nsql = sql[:m.end(1)] + " AND " + extra + sql[m.end(1):]
            nj2 = n(f"SELECT COUNT(*) FROM ({nsql})")
            if nj2 is not None and nj2 <= left:
                ka = "+".join(x for x, _ in cols); kb = "+".join(y for _, y in cols)
                p["sql"] = nsql
                p["on"] = {"a": ka, "b": kb}
                now = {"a": f"{ta}.{ka}", "b": f"{tb}.{kb}"}
                comp.append({"was": was, "now": now, "rows": nj2, "left": left, "left_tbl": lt, "fanout": round(k, 2)})
                ids = {id(e) for _, _, e in keys}
                newon = [e for e in on if id(e) not in ids]
                plan.setdefault("model_plan", {})["on"] = newon + [dict(now, by="composite")]
                on = plan["model_plan"]["on"]
                say(f"{' ; '.join(w['a'] + ' = ' + w['b'] for w in was)} fan-out x{k:.1f} ({nj} > {left} rows of {lt})"
                    f" -> composite key {now['a']} = {now['b']}: {nj2} rows (116/B.2)")
                continue
        # B.3: no composite brings it back -> reject the JOIN, tell the planner
        drop.add(i)
        why = f"fan-out x{k:.1f}: key incomplete ({nj} > {left} rows of {lt})"
        for w in was:
            nokey.append(dict(w, why=why))
        ids = {id(e) for _, _, e in keys}
        plan.setdefault("model_plan", {})["on"] = [e for e in on if id(e) not in ids]
        on = plan["model_plan"]["on"]
        say(f"{' ; '.join(w['a'] + ' = ' + w['b'] for w in was)} {why} -- not joined (116/B.3)")
    if drop:
        plan["pick"] = [p for j, p in enumerate(picks) if j not in drop]
    if comp:
        plan["composite"] = (plan.get("composite") or []) + comp
    if nokey:
        plan["no_key"] = (plan.get("no_key") or []) + nokey
    json.dump(plan, sys.stdout)


if __name__ == "__main__":
    main()

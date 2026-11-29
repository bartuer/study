#!/usr/bin/env python3
"""84 D.1 fo census: for each answer.json, join cells (file,sheet,a) to the
xlsx sidecar k=cell rows; for every carried cell whose source has f, decide
fo (a ref in f not covered by carried cells) and classify the cause."""
import json, re, sys, os, glob, collections

A1 = re.compile(r"(?:(?P<sh>'(?:[^']|'')+'|[A-Za-z_][\w.]*)!)?\$?(?P<c1>[A-Z]{1,3})\$?(?P<r1>\d+)(?::\$?(?P<c2>[A-Z]{1,3})\$?(?P<r2>\d+))?(?![\w(])")
COLRNG = re.compile(r"(?:(?P<sh>'(?:[^']|'')+'|[A-Za-z_][\w.]*)!)?\$?(?P<c1>[A-Z]{1,3}):\$?(?P<c2>[A-Z]{1,3})(?![\w(])")
STR = re.compile(r'"(?:[^"]|"")*"')
NAME = re.compile(r"(?<![\w.!\]\[])([A-Za-z_][A-Za-z0-9_.]*)(?![\w(!\[])")

def col2n(s):
    n = 0
    for ch in s: n = n*26 + ord(ch)-64
    return n

def addr(a):
    m = re.match(r"([A-Z]+)(\d+)$", a)
    return (int(m.group(2)), col2n(m.group(1))) if m else None

def load_sidecar(path, cache={}):
    if path in cache: return cache[path]
    by = {}  # sheet -> {(r,c): (tbl, f)}
    for ln in open(path, encoding="utf-8", errors="replace"):
        try: o = json.loads(ln)
        except Exception: continue
        if not o or o.get("k") != "cell" or "a" not in o: continue
        rc = addr(o["a"])
        if rc: by.setdefault(o.get("s", ""), {})[rc] = (o.get("tbl"), o.get("f"))
    cache[path] = by
    return by

def refs(f, sheet):
    """yield (sheet, r1,c1,r2,c2) and names"""
    g = STR.sub('""', f)
    out, names = [], []
    for m in A1.finditer(g):
        sh = m.group("sh"); sh = sh.strip("'").replace("''", "'") if sh else sheet
        r1, c1 = int(m.group("r1")), col2n(m.group("c1"))
        r2, c2 = (int(m.group("r2")), col2n(m.group("c2"))) if m.group("c2") else (r1, c1)
        out.append((sh, min(r1,r2), min(c1,c2), max(r1,r2), max(c1,c2)))
    g2 = A1.sub("", g)
    for m in COLRNG.finditer(g2):
        sh = m.group("sh"); sh = sh.strip("'").replace("''", "'") if sh else sheet
        c1, c2 = col2n(m.group("c1")), col2n(m.group("c2"))
        out.append((sh, 1, min(c1,c2), 10**7, max(c1,c2)))
    g3 = COLRNG.sub("", g2)
    g3 = re.sub(r"\[[^\]]*\]", "", g3)  # structured refs
    for m in NAME.finditer(g3):
        t = m.group(1)
        if t.upper() in ("TRUE", "FALSE"): continue
        names.append(t)
    return out, names

def census(ans):
    J = json.load(open(ans))
    cdir = os.path.dirname(os.path.dirname(os.path.dirname(ans)))
    carried = collections.defaultdict(set)
    for c in J.get("cells", []):
        if c.get("a") and c.get("file", "").lower().endswith((".xlsx", ".xlsm")):
            carried[(c["file"], c.get("sheet", ""))].add(addr(c["a"]))
    rows = []
    for (file, sheet), cs in carried.items():
        sc = os.path.join(cdir, file + ".prg.jsonl")
        if not os.path.exists(sc): continue
        S = load_sidecar(sc)
        sh = S.get(sheet, {})
        for rc in cs:
            t = sh.get(rc)
            if not t or not t[1]: continue
            tbl, f = t
            rr, names = refs(f, sheet)
            cls = set()
            for (s2, r1, c1, r2, c2) in rr:
                src = S.get(s2, {})
                have = carried.get((file, s2), set())
                miss = [k for k in src if r1 <= k[0] <= r2 and c1 <= k[1] <= c2 and k not in have]
                if not miss: continue
                if s2 != sheet: cls.add("cross-sheet")
                elif any(src[k][0] != tbl for k in miss): cls.add("split-table")
                else: cls.add("select-dropped")
            if names: cls.add("name")
            rows.append({"file": file, "sheet": sheet, "rc": rc, "f": f, "fo": bool(cls),
                         "cls": sorted(cls)})
    return rows

if __name__ == "__main__":
    tot = collections.Counter(); per = collections.defaultdict(collections.Counter)
    ex = collections.defaultdict(list)
    for ans in sys.argv[1:]:
        case = [p for p in ans.split("/") if p.startswith("S")][0]
        run = ans.split("/")[1] if ans.startswith("cihc.debug/") else ans.split("/")[0]
        for r in census(ans):
            tot["f"] += 1; per[case]["f"] += 1
            if r["fo"]:
                tot["fo"] += 1; per[case]["fo"] += 1
                prim = r["cls"][0] if len(r["cls"]) == 1 else "+".join(r["cls"])
                tot["cls:" + prim] += 1; per[case]["cls:" + prim] += 1
                if len(ex[prim]) < 3: ex[prim].append((case, r["sheet"], r["f"]))
        tot["answers"] += 1
    print(json.dumps({"total": tot, "per_case": per, "examples": ex}, indent=1, default=list))

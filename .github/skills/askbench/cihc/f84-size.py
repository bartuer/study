#!/usr/bin/env python3
"""f84-size.py -- plan 84 E.1/E.2: what does carrying `f` (+refs, +fo) cost in answer.json bytes?  Model-free.

  f84-size.py ANSWER.json...          one JSON line per answer, then a summary line (p50/p90/p95)
  f84-size.py --dir DIR               every DIR/*.json that has groups[] or cells[] (sql-score --all cache:
                                      $SQL_SCORE_OUT/<arm>/<case>.json)

Per answer: join every carried cell (file, sheet, a) to its source sidecar k=cell row
(<artifacts_dir>/<file>.prg.jsonl) and add the sidecar's `f` the way 84 A/C will:
  base   = bytes of the answer as prg-ask wrote it
  f      = + per-cell f inside the group slot ({"v":..,"f":..}), or on the flat cell (54 B.2/B.3 shape)
  refs   = + top-level refs {names,tables} limited to tokens that appear in some carried f (84 C.1)
  fo     = + "fo":1 on every f cell (84 C.2 upper bound: every formula reaches outside)
Re-serialises base with the same json.dumps settings so the deltas are apples to apples.
Defined names come from xl/workbook.xml (bin2md k=name lands in 84 B.1; same data).
"""
import glob, json, os, re, sys, zipfile

def pct(v, p):
    v = sorted(v)
    return v[min(len(v) - 1, int(round(p / 100 * (len(v) - 1))))] if v else None

def dump(o):
    return len(json.dumps(o, ensure_ascii=False, separators=(",", ":")).encode())

_side = {}
def side(art, file):
    k = (art, file)
    if k not in _side:
        m, tabs = {}, []
        p = os.path.join(art, file + ".prg.jsonl")
        if os.path.exists(p):
            for ln in open(p, encoding="utf-8"):
                if '"f":' not in ln and '"k":"table"' not in ln:
                    continue
                r = json.loads(ln)
                if r.get("k") == "cell" and "f" in r:
                    m[(r.get("s"), r.get("a"))] = r["f"]
                elif r.get("k") == "table":
                    tabs.append({x: r.get(x) for x in ("name", "ref", "cols") if x in r})
        _side[k] = (m, tabs, names(art, file))
    return _side[k]

def names(art, file):
    out = []
    for cand in (os.path.join(art, file), *glob.glob(os.path.join(art, "**", file), recursive=True)):
        if os.path.isfile(cand) and zipfile.is_zipfile(cand):
            try:
                x = zipfile.ZipFile(cand).read("xl/workbook.xml").decode("utf-8", "replace")
            except KeyError:
                return out
            for n, ref in re.findall(r'<definedName[^>]*name="([^"]+)"[^>]*>([^<]*)</definedName>', x):
                if not n.startswith("_xlnm."):
                    out.append({"name": n, "ref": ref})
            return out
    return out

def measure(path):
    a = json.load(open(path, encoding="utf-8"))
    art = a.get("artifacts_dir") or ""
    base = dump(a)
    fs, nf, ncell = [], 0, 0
    if isinstance(a.get("groups"), list):
        for g in a["groups"]:
            if not str(g.get("file", "")).lower().endswith((".xlsx", ".xlsm", ".xls")):
                ncell += sum(len(r) - 2 for r in g.get("rows") or []); continue
            m = side(art, g["file"])[0]
            L = g.get("L") or []
            for row in g.get("rows") or []:
                n = row[1]
                for i in range(2, len(row)):
                    s = row[i]
                    if s is None:
                        continue
                    ncell += 1
                    j = i - 2
                    if isinstance(s, dict) and ("a" in s or "dup" in s):
                        ad = s.get("a")
                    else:
                        ad = f"{L[j]}{n}" if j < len(L) and L[j] and n is not None else None
                    f = m.get((g.get("sheet"), ad)) if ad else None
                    if f is None:
                        continue
                    nf += 1; fs.append((g["file"], f))
                    row[i] = dict(s, f=f) if isinstance(s, dict) else {"v": s, "f": f}
    else:
        for c in a.get("cells") or []:
            ncell += 1
            f = side(art, c.get("file", ""))[0].get((c.get("sheet"), c.get("a"))) if c.get("a") else None
            if f is not None:
                nf += 1; fs.append((c["file"], f)); c["f"] = f
    withf = dump(a)
    toks = set(t for _, f in fs for t in re.findall(r"[A-Za-z_][A-Za-z0-9_.]*", f))
    rn, rt = [], []
    for file in sorted({fl for fl, _ in fs}):
        _, tabs, nm = side(art, file)
        rn += [x for x in nm if x["name"] in toks]; rt += [x for x in tabs if x.get("name") in toks]
    refs = dump({"refs": {"names": rn, "tables": rt}}) + 1 if fs else 0
    fo = nf * len(',"fo":1')
    return {"answer": os.path.basename(path), "cells": ncell, "f_cells": nf, "base": base,
            "f": withf, "f_refs": withf + refs, "f_refs_fo": withf + refs + fo,
            "names": len(rn), "tables": len(rt),
            "grow_pct": round(100 * (withf + refs + fo - base) / base, 2) if base else 0}

def main(argv):
    if len(argv) < 2 or argv[1] in ("-h", "--help"):
        print(__doc__, file=sys.stderr); return 2
    ps = sorted(p for p in glob.glob(os.path.join(argv[2], "*.json")) if not p.endswith(".meta.json")) \
        if argv[1] == "--dir" else argv[1:]
    res = []
    for p in ps:
        try:
            r = measure(p)
        except (ValueError, OSError) as e:  # empty / in-flight answer: skip, say so
            print(json.dumps({"answer": os.path.basename(p), "skip": str(e)[:80]}), file=sys.stderr); continue
        res.append(r); print(json.dumps(r), flush=True)
    s = {"summary": 1, "n": len(res), "f_answers": sum(1 for r in res if r["f_cells"]),
         "f_cells": sum(r["f_cells"] for r in res), "cells": sum(r["cells"] for r in res)}
    for k in ("base", "f_refs_fo"):
        for p in (50, 90, 95):
            s[f"p{p}_{k}"] = pct([r[k] for r in res], p)
    s["max_f_refs_fo"] = max((r["f_refs_fo"] for r in res), default=None)
    for p in (50, 90):
        b = s[f"p{p}_base"]; s[f"grow_p{p}_pct"] = round(100 * (s[f"p{p}_f_refs_fo"] - b) / b, 2) if b else 0
    s["budget_ok"] = (s["p95_f_refs_fo"] or 0) <= 90000
    print(json.dumps(s)); return 0

if __name__ == "__main__":
    sys.exit(main(sys.argv))

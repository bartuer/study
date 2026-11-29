#!/usr/bin/env python3
"""answer-cells.py -- plan 53 M.2b: prg-ask answer.json `groups` -> flat `cells` for consumers.

  answer-cells.py ANSWER.json        print the answer with flat cells[] (no-op passthrough if already flat)
  answer-cells.py --test A.json      expand A, compare with `node ctxcore-officejs.js --answer A --expand`

Python port of OA agents/excel-agent/src/prompts/1.0.0/scripts/ctxcore-officejs.js expandGroups()
(M.1 groups + M.3 dup rows).  Contract (same as the JS): expand(compact(cells)) == cells, key order
included, so every jq/python reader of `.cells` gives identical output on either shape.
Import: `from answer_cells import with_cells` is not possible (dash); use load() via runpy or call the CLI.
"""
import json
import re
import sys

U = object()  # JS undefined
ADDR = re.compile(r"^([A-Z]+)(\d+)$")


def _js(x):
    return "undefined" if x is U else json.dumps(x, separators=(",", ":"), ensure_ascii=False)


def _want_a(g, i, n):
    L = g.get("L") or []
    return f"{L[i]}{n}" if i < len(L) and L[i] and n is not None else U


def _want_at(g, i, n):
    AC = g.get("AC")
    if AC and i < len(AC) and AC[i] is not None and n is not None:
        return {"tbl": g.get("T"), "r": n, "c": AC[i]}
    return U


def _cell_of(g, i, n, s):
    if s is None:
        return None
    o = s if isinstance(s, dict) else {"v": s}
    return {"v": o.get("v", U),
            "a": o["a"] if "a" in o else _want_a(g, i, n),
            "at": o["at"] if "at" in o else _want_at(g, i, n)}


def _nn(x):  # JS `x ?? null`
    return None if x is U or x is None else x


def expand_groups(ans):
    if not isinstance(ans, dict) or not isinstance(ans.get("groups"), list):
        return (ans or {}).get("cells") or []
    gs = ans["groups"]
    out = []
    for g in gs:
        for row in g.get("rows") or []:
            r, n = row[0], row[1]
            slots = row[2:]
            if len(slots) == 1 and isinstance(slots[0], dict) and slots[0].get("dup"):
                dg, di = slots[0]["dup"]
                x = slots[0].get("x") or {}
                G = gs[dg]
                src = G["rows"][di][2:]
                ns = []
                for i, col in enumerate(g["cols"]):
                    if str(i) in x:
                        ns.append(x[str(i)]); continue
                    j = G["cols"].index(col) if col in G["cols"] else -1
                    c = None if j < 0 else _cell_of(G, j, n, src[j] if j < len(src) else None)
                    if not c:
                        ns.append(None); continue
                    o = {"v": c["v"]}
                    if _js(c["a"]) != _js(_want_a(g, i, n)):
                        o["a"] = _nn(c["a"])
                    if _js(c["at"]) != _js(_want_at(g, i, n)):
                        o["at"] = _nn(c["at"])
                    ns.append(o["v"] if len(o) == 1 and isinstance(o["v"], str) else o)
                slots = ns
            for i, s in enumerate(slots):
                if s is None:
                    continue
                o = s if isinstance(s, dict) else {"v": s}
                c = {"q": g.get("q"), "r": r, "c": g["c"][i], "v": o.get("v")}
                a = o["a"] if "a" in o else _want_a(g, i, n)
                if a is not U and a is not None:
                    c["a"] = a
                c.update({"src": g.get("src"), "col": g["cols"][i], "file": g.get("file"), "sheet": g.get("sheet")})
                at = o["at"] if "at" in o else _want_at(g, i, n)
                if at is not U and at is not None:
                    c["at"] = at
                # JS drops undefined-valued keys on stringify (q/src/file/sheet absent in a group)
                out.append({k: v for k, v in c.items() if not (k in ("q", "src", "file", "sheet") and k not in g)})
    out.sort(key=lambda x: (x.get("q") or 0, x["r"], x["c"]))
    return out


def with_cells(ans):
    """Either shape -> answer with flat cells[] (the --expand CLI: groups key replaced by cells)."""
    if not isinstance(ans, dict) or isinstance(ans.get("cells"), list) or not isinstance(ans.get("groups"), list):
        return ans
    cells = expand_groups(ans)
    out = {k: v for k, v in ans.items() if k != "groups"}
    out["cells"] = cells
    return out


def load(path):
    with open(path, encoding="utf-8") as f:
        return with_cells(json.load(f))


def main(argv):
    if len(argv) == 3 and argv[1] == "--test":
        import os
        import subprocess
        js = os.environ.get("CTXCORE_OFFICEJS",
                            "/workspace/OfficeAgent/agents/excel-agent/src/prompts/1.0.0/scripts/ctxcore-officejs.js")
        ref = json.loads(subprocess.run(["node", js, "--answer", argv[2], "--expand"], capture_output=True,
                                        text=True, check=True).stdout)
        mine = load(argv[2])
        ok = json.dumps(ref, ensure_ascii=False) == json.dumps(mine, ensure_ascii=False)
        print(json.dumps({"answer": argv[2], "cells": len(mine.get("cells") or []), "identical_to_node": ok}))
        return 0 if ok else 1
    if len(argv) != 2 or argv[1] in ("-h", "--help"):
        print(__doc__, file=sys.stderr)
        return 2
    sys.stdout.write(json.dumps(load(argv[1]), ensure_ascii=False, separators=(",", ":")) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

#!/usr/bin/env python3
"""grade-l3.py ANSWER.json GRID.json WORKBOOK ID [QID] -- plan 73 G.1 logic (model-free).

Every WRITTEN cell of the ctxcore block must carry a citation:
  data cell  : a live link ='Sheet'!A1 to an answer/bin2md address of WORKBOOK, OR
               its row's source "file!sheet!A1" resolving in that file's .prg.jsonl;
               AND for every addressed answer cell of that row whose source cell has
               f in .prg.jsonl, the source column must show "A1 =f".
  evidence   : "file:line | text" with file present in artifacts_dir.
Prints {id,qid,written,cited,uncited[{cell,v,why}],links,f_shown,f_missing,evidence,mock,verdict}.
"""
import json, os, re, sys
import importlib.util as _ilu
_s = _ilu.spec_from_file_location("answer_cells", os.path.join(os.path.dirname(os.path.abspath(__file__)), "../prg/answer-cells.py"))
_answer_cells = _ilu.module_from_spec(_s); _s.loader.exec_module(_answer_cells)   # 53 M.2b

LINK = re.compile(r"^='?((?:[^']|'')+?)'?!\$?([A-Z]+)\$?(\d+)$")
SRC = re.compile(r"^(.+)!([^!]+)!([A-Z]+\d+)$")
EVID = re.compile(r"^(.+?):(\d+) \| ")


def col(n):
    s = ""
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def load_cells(art, fname, cache):
    """{(sheet, addr): f or ''} for k=cell rows of art/<fname>.prg.jsonl; None if absent."""
    if fname in cache:
        return cache[fname]
    out = None
    p = os.path.join(art or "", f"{fname}.prg.jsonl")
    if art and os.path.isfile(p):
        out = {}
        with open(p, encoding="utf-8") as fh:
            for line in fh:
                if '"k":"cell"' not in line:
                    continue
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if r.get("k") == "cell" and r.get("a"):
                    out[(r.get("s"), r["a"])] = r.get("f") or ""
    cache[fname] = out
    return out


def answer_rows(answer):
    """Same (q,r) grouping + order as ctxcore-officejs planAnswer()."""
    rows = {}
    for x in answer.get("cells") or []:
        if not isinstance(x.get("r"), int) or not isinstance(x.get("c"), int):
            continue
        if x.get("col") == "rowid" or (x["r"] == 1 and not isinstance(x.get("a"), str)):
            continue
        rows.setdefault(f"{x.get('q') or 0}:{x['r']}", []).append(x)
    return list(rows.values())


def main(a):
    if len(a) < 4:
        print(__doc__, file=sys.stderr)
        return 2
    answer = _answer_cells.load(a[0])   # 53 M.2b: groups -> cells
    g = json.load(open(a[1], encoding="utf-8"))
    wb = os.path.basename(a[2])
    rid, qid = a[3], (a[4] if len(a) > 4 else None)
    art = answer.get("artifacts_dir")
    cache = {}
    grid = g.get("grid") or []
    groups = answer_rows(answer)
    ans_addr = {(x.get("sheet"), x["a"]) for x in answer.get("cells") or []
                if x.get("file") == wb and isinstance(x.get("a"), str)}
    wb_cells = load_cells(art, wb, cache) or {}

    written = cited = links = f_shown = evidence = 0
    uncited, f_missing = [], []

    def bad(r, c, v, why):
        uncited.append({"cell": f"{col(c + 1)}{r + 1}", "v": v, "why": why})

    # rows: 0 question, 1 header, 2.. data until a fully blank row, then "evidence" + lines
    width = len(grid[1]) if len(grid) > 1 else 0
    r = 2
    di = 0
    while r < len(grid) and any(v not in ("", None) for v in grid[r]):
        row = grid[r]
        src = str(row[width - 1]) if width else ""
        src = src[1:] if src.startswith("'") else src
        parts = [p.strip() for p in src.split(" | ")] if src else []
        src_ok, src_why = False, "no source"
        m = SRC.match(parts[0]) if parts else None
        if m:
            cells = load_cells(art, m.group(1), cache)
            if cells is None:
                src_why = f"source file not in artifacts: {m.group(1)}"
            elif (m.group(2), m.group(3)) not in cells:
                src_why = f"source addr not in .prg.jsonl: {parts[0]}"
            else:
                src_ok = True
        elif parts:
            src_why = f"source not file!sheet!A1: {parts[0][:80]}"
        # formula rule: every addressed answer cell of this row whose source has f
        notes = set(parts[1:])
        need_f = []
        if di < len(groups):
            for x in groups[di]:
                if isinstance(x.get("a"), str) and x.get("sheet") and x.get("file"):
                    f = (load_cells(art, x["file"], cache) or {}).get((x["sheet"], x["a"]))
                    if f:
                        if f"{x['a']} ={f}" in notes:
                            f_shown += 1
                        else:
                            need_f.append(f"{x['file']}!{x['sheet']}!{x['a']} ={f}")
        f_missing += need_f
        for c, v in enumerate(row[: width - 1]):
            if v in ("", None):
                continue
            written += 1
            lm = LINK.match(v) if isinstance(v, str) else None
            if lm:
                links += 1
                key = (lm.group(1).replace("''", "'"), f"{lm.group(2)}{lm.group(3)}")
                if key in ans_addr or key in wb_cells:
                    cited += 1
                else:
                    bad(r, c, v, f"link target not an answer/bin2md addr of {wb}")
                continue
            if src_ok and not need_f:
                cited += 1
            else:
                bad(r, c, v, src_why if not src_ok else f"formula not shown: {need_f[0]}")
        r += 1
        di += 1
    # evidence block
    for rr in range(r, len(grid)):
        v = grid[rr][0] if grid[rr] else ""
        if v in ("", None, "evidence"):
            continue
        written += 1
        evidence += 1
        s = v[1:] if isinstance(v, str) and v.startswith("'") else str(v)
        em = EVID.match(s)
        if em and art and os.path.isfile(os.path.join(art, em.group(1))):
            cited += 1
        else:
            bad(rr, 0, s[:120], "evidence not file:line of an artifact")
    ok = g.get("mock") == "PASS" and written > 0 and not uncited and not f_missing
    out = {"id": rid, "qid": qid, "workbook": wb, "sheet": g.get("sheet"), "written": written,
           "cited": cited, "uncited": uncited, "links": links, "f_shown": f_shown,
           "f_missing": f_missing, "evidence": evidence, "data_rows": di,
           "mock": g.get("mock"), "mock_why": g.get("why") or [],
           "verdict": "PASS" if ok else "FAIL"}
    print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

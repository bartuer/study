#!/usr/bin/env python3
"""s2-build.py -- plan 79 Phase S2: "folder of PDFs -> one comparison sheet".

usage: s2-build.py SPEC.json OUTDIR      (SPEC: cihc/S2/spec.json)
Per case in SPEC (no model call, G1):
  1. gold = ONE SQL UNION ALL over files/case.prg.db (bin2md's tables), one SELECT per
     source PDF table, `rowid AS _row` kept for addressing.
  2. every gold cell is mapped back to its PDF table cell {file,tbl,r,c,v} with
     join_gold.Addresser (sidecar k=cell lines, Nth data row after hdr_row); the
     sidecar value must equal the SQL value, else the build FAILS.
  3. precise-parse evidence: fresh `bin2md <pdf>` text must hold a line with the row
     label AND the value (numeric-equal, "0.760"=="0.76", "1,571"=="1571").
  4. writes OUTDIR/<case>/gold.json   (askbench jgold: [{qid,query,sql,files,tables,rows,addr}])
            OUTDIR/<case>/case.json   (prompt, inputs by PATH, sql, evidence, and a CIH
                                       ground truth: table_row_rules on sheet "Comparison")
Inputs are referenced by path, never copied.
"""
import json, os, re, sqlite3, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from join_gold import Addresser  # noqa: E402

CASES = os.environ.get("ASKBENCH_CASES", "/workspace/datasets/microcosmo/crossapp-cases-1224/cases")


def num(s):
    t = str(s).strip().replace(",", "")
    try:
        return float(t)
    except ValueError:
        return None


def vrule(v):
    """CIH rule accepting the value as a number or as the PDF's text ("1,571", "0.760")."""
    n = num(v)
    if n is None:
        return {"equals": str(v)}
    t = repr(n) if not n.is_integer() else str(int(n))
    ip, _, fp = t.partition(".")
    neg = ip.startswith("-")
    ip = ip.lstrip("-")
    grp = ip if len(ip) <= 3 else None
    if grp is None:  # optional thousands separators
        head = ip[: len(ip) % 3 or 3]
        rest = [ip[i:i + 3] for i in range(len(head), len(ip), 3)]
        grp = head + "".join(",?" + r for r in rest)
    frac = (r"\." + fp + "0*") if fp else r"(\.0+)?"
    return {"regex": "^" + ("-" if neg else "") + grp + frac + "$"}


def evidence(pdf, label, vals):
    txt = subprocess.run(["bin2md", pdf], capture_output=True, text=True, timeout=120).stdout
    lab = label.split(",")[0].strip().casefold()
    for ln in txt.splitlines():
        if lab not in ln.casefold():
            continue
        toks = [num(x) for x in re.findall(r"-?[\d][\d,]*\.?\d*", ln)]
        if all(num(v) in toks for v in vals):
            return " ".join(ln.split())
    return None


def build(c, outdir):
    case = c["case"]
    cdir = os.path.join(CASES, case)
    fdir = os.path.join(cdir, "files")
    db = os.path.join(fdir, "case.prg.db")
    schema = json.load(open(os.path.join(fdir, "schema.prg.json")))
    by_sql = {t["sqlname"]: t for t in schema["tables"] if t.get("sqlname")}
    fields = list(c["fields"])  # logical value fields, e.g. ["Min","Max"]
    parts = []
    for p in c["parts"]:
        t = by_sql[p["table"]]
        sel = ", ".join(f'"{p["cols"][f]}" AS "{f}"' for f in fields)
        parts.append(
            f"SELECT '{t['file'].replace(chr(39), chr(39) * 2)}' AS document, '{p['table']}' AS tbl, "
            f"rowid AS _row, \"{p['label_col']}\" AS label, {sel} FROM \"{p['table']}\" "
            f"WHERE rowid = {int(p['rowid'])}")
    sql = "\nUNION ALL\n".join(parts) + "\nORDER BY document"
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    cur = con.execute(sql)
    hdr = [d[0] for d in cur.description]
    rows = [dict(zip(hdr, r)) for r in cur.fetchall()]
    con.close()
    assert len(rows) == len(parts), (case, "rows", len(rows))
    ad = Addresser(fdir, schema)
    addr, ev, gt_rows, prow = [], [], {}, {p["table"]: p for p in c["parts"]}
    for r in rows:
        p = prow[r["tbl"]]
        a, why = ad.cell(r["tbl"], r["_row"], p["label_col"], r["label"])
        assert a, (case, r["tbl"], "label", why)
        addr.append(a)
        for f in fields:
            a, why = ad.cell(r["tbl"], r["_row"], p["cols"][f], r[f])
            assert a, (case, r["tbl"], f, why)
            addr.append(a)
        line = evidence(os.path.join(fdir, r["document"]), r["label"], [r[f] for f in fields])
        assert line, (case, r["document"], "no bin2md line with label+values")
        ev.append({"file": r["document"], "tbl": by_sql[r["tbl"]]["tbl"], "label": r["label"],
                   "values": {f: r[f] for f in fields}, "bin2md_line": line})
        gt_rows[r["document"]] = {f: vrule(r[f]) for f in fields}
    files = sorted({r["document"] for r in rows})
    qid = "s2"
    query = f"Build one sheet comparing {c['metric']} across all documents"
    prompt = (f"{query}. Sheet name \"Comparison\": one row per document, column \"Document\" = the "
              f"PDF file name, then columns {', '.join(json.dumps(f) for f in fields)}.")
    gold = [{"qid": qid, "query": query, "sql": sql, "files": files,
             "tables": sorted({r["tbl"] for r in rows}), "rows": rows, "addr": addr}]
    gt = {"caseId": case, "phases": {"final": {"artifacts": {"primary": {"checks": [{
        "id": "s2-comparison", "type": "table_row_rules", "sheet": "Comparison",
        "headerAliases": {"Document": ["Document", "File", "Source"],
                          **{f: [f] + c.get("aliases", {}).get(f, []) for f in fields}},
        "keyField": "Document", "allowExtraRows": False, "rows": gt_rows}]}},
        "semanticAssertions": []}}}
    cj = {"plan": "79", "phase": "S2", "case": case, "case_dir": cdir, "metric": c["metric"],
          "prompt": prompt, "inputs": [os.path.join(fdir, f) for f in files],
          "note": c.get("note", ""), "sql": sql, "fields": fields,
          "questions_row": {"id": cdir, "qid": qid, "challenge": True, "fids": [qid],
                            "join": {"files": files, "jgold": None}},
          "evidence": ev, "ground_truth": gt}
    od = os.path.join(outdir, case)
    os.makedirs(od, exist_ok=True)
    cj["questions_row"]["join"]["jgold"] = os.path.abspath(os.path.join(od, "gold.json"))
    json.dump(gold, open(os.path.join(od, "gold.json"), "w"), indent=1)
    json.dump(cj, open(os.path.join(od, "case.json"), "w"), indent=1)
    print(json.dumps({"case": case, "docs": len(files), "rows": len(rows), "addr": len(addr),
                      "evidence": len(ev)}))


if __name__ == "__main__":
    spec, outdir = sys.argv[1], sys.argv[2]
    for c in json.load(open(spec)):
        build(c, outdir)

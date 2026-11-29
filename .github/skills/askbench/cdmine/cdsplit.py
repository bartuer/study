#!/usr/bin/env python3
"""cdsplit.py -- plan 112 Phase A: split one S5 CD case workbook into a folder of docx/pptx/pdf/md/csv
with fuzzy headers (+ 1 target xlsx), and verify the split.  0 model calls; deterministic.

  cdsplit.py CASE_DIR OUT_DIR [--map MAP.json]     split  (CASE_DIR = $H30C/cases/S5/<case>)
  cdsplit.py --verify OUT_DIR                      verify (prints `VERIFY <case> ok|FAIL <why>`)
  cdsplit.py CASE_DIR OUT_DIR --aug name,order,rows,types   plan 114 B augmented split (any subset):
    name  = every copy of a split key gets a pairwise token-disjoint header (Delivery_ID -> Shipment Ref ...)
    order = each file's rows sorted on a non-key column / seeded shuffle (no row aligns by position)
    rows  = one large keyed fragment split into 2-3 part files (by category/year/key range) in mixed formats
    rows2 = 114 C.3 round 2 (stronger rows): EVERY fragment of EVERY keyed sheet with >= 20 rows becomes 2-3 parts,
            each fragment on a different partition (category / year / key range / seeded hash), neutral titles
    types = per-file value styles: ids (DEL-0001/DEL 0001/DEL1), dates (iso/dd/mm/Mon d/serial), money ($,USD)
  --verify on an aug folder inverts xforms, unions parts, joins on the key and requires normalised jaccard 1;
  it logs raw and join-graph jaccard to show what the augment hides. Without --aug output is byte-identical to 112.

Split rules (plan 112 Context 1-6), per input data sheet:
  1 key   = the JOIN ON column of case.json .sql when unique in that sheet, else the first unique column.
  2 group = sheet with a unique key and > 3 columns -> non-key columns in 2-3 contiguous groups, each group file
            repeats the key; a sheet without a unique key (fact table) moves WHOLE to one file.
  3 cells = every value kept (canonical text: int w/o .0, float repr, datetime ISO); only headers/titles/names change.
  4 fuzz  = every copy of a column gets a different header (synonym/case/separator/abbreviation); titles + file
            names fuzzy, never an original sheet name.  All choices live in the map file (--map, default
            OUT_DIR/map.json): a missing map is generated from the fixed synonym table and saved, so a re-run with
            the same map is byte-identical.
  5 fmt   = <= 40 rows -> pdf|pptx; <= 400 -> docx|md; larger -> csv; >= 3 formats per case.
  6 target= OUT_DIR/<workbook name>: only the sheets the AF answer writes into (format.sheet null -> the sheet the
            answer src names, if any); else the Assumptions sheet if any, else one empty sheet.
Output: OUT_DIR/files/*, OUT_DIR/split.json (per file: format, title, sheet, key, columns [orig, fuzzy], rows),
OUT_DIR/map.json, OUT_DIR/<workbook>.xlsx.  Prints `SPLIT <case> files=N formats=.. sha256=<files+split.json>`.

Verify: (a) bin2md --corpus on a temp copy of OUT_DIR/files (the folder itself stays clean);
(b) reassembly: fragments joined on the key (cells from .prg.jsonl, pdf rows from pdftotext -tsv) == original
sheet (row count + value multiset per column); (c) every split key has a non-pdf pair in join.prg.jsonl with
jaccard >= 0.9, or sits in a pdf (`text-only`); (d) no file name, title or header equals an original sheet name.
Exit 0 ok, 1 FAIL, 2 usage.
"""
import argparse, csv, datetime, glob, hashlib, io, json, os, re, shutil, subprocess, sys, tempfile, zipfile, zlib
from collections import Counter

FIXED_DT = datetime.datetime(2024, 1, 1, 0, 0, 0)
FIXED_ISO = "2024-01-01T00:00:00Z"
H30C = os.environ.get("H30C", "/workspace/datasets/CopilotDatasets/evaluation/excel-copilot/suites/shared-tests/"
                      "test/h30c")

# token -> (synonyms, abbreviation).  Fixed table: the fuzz is a pure function of (header, copy index).
SYN = {
    "id": (["ref", "code", "no"], "#"), "supplier": (["vendor", "provider"], "supp"),
    "material": (["item", "part"], "mat"), "purchase": (["procurement", "buying"], "purch"),
    "order": (["requisition", "request"], "ord"), "orders": (["requisitions", "requests"], "ords"),
    "po": (["purchase order", "buy order"], "PO"), "delivery": (["shipment", "receipt"], "dlv"),
    "inspection": (["quality check", "qc check"], "insp"), "date": (["day", "dt"], "dt"),
    "qty": (["quantity", "units"], "qty"), "quantity": (["units", "count"], "qty"),
    "pct": (["percent", "pc"], "%"), "percent": (["pct", "share"], "%"), "rate": (["ratio", "level"], "rt"),
    "defect": (["fault", "reject"], "def"), "defective": (["faulty", "rejected"], "def"),
    "result": (["outcome", "verdict"], "res"), "name": (["label", "title"], "nm"),
    "category": (["class", "group"], "cat"), "country": (["nation", "origin"], "ctry"),
    "payment": (["pay", "settlement"], "pmt"), "terms": (["conditions", "basis"], "trms"),
    "rating": (["grade", "score"], "rtg"), "unit": (["per", "each"], "u"), "cost": (["price", "charge"], "cst"),
    "price": (["cost", "charge"], "prc"), "total": (["overall", "sum"], "tot"), "amount": (["value", "sum"], "amt"),
    "value": (["amount", "figure"], "val"), "expected": (["planned", "scheduled"], "exp"),
    "actual": (["real", "observed"], "act"), "received": (["got", "taken in"], "rcvd"),
    "accepted": (["approved", "passed"], "acc"), "rejected": (["refused", "declined"], "rej"),
    "days": (["day count", "d"], "d"), "late": (["delayed", "overdue"], "lt"), "delay": (["lag", "slip"], "dly"),
    "parameter": (["setting", "input"], "param"), "description": (["notes", "detail"], "desc"),
    "lead": (["lead", "turnaround"], "ld"), "time": (["time", "duration"], "tm"), "type": (["kind", "sort"], "typ"),
    "status": (["state", "stage"], "stat"), "customer": (["client", "buyer"], "cust"),
    "product": (["sku", "good"], "prod"), "employee": (["staff", "worker"], "emp"),
    "region": (["area", "zone"], "rgn"), "department": (["division", "team"], "dept"),
    "project": (["initiative", "program"], "proj"), "site": (["location", "facility"], "loc"),
    "year": (["yr", "fiscal year"], "yr"), "month": (["mo", "period"], "mo"), "count": (["number", "tally"], "cnt"),
    "number": (["no", "num"], "no"), "inspected": (["checked", "examined"], "insp"), "otif": (["otif", "otif"], "OTIF"),
    "on": (["on", "on"], "on"), "in": (["in", "in"], "in"), "full": (["full", "complete"], "fl"),
    "flag": (["indicator", "marker"], "flg"), "score": (["mark", "points"], "scr"), "passed": (["ok", "cleared"], "pass"),
    "sales": (["revenue", "turnover"], "sls"), "revenue": (["sales", "income"], "rev"),
    "expense": (["spend", "outlay"], "exp"), "budget": (["plan", "allocation"], "bdgt"),
    "hours": (["hrs", "time"], "hrs"), "resource": (["capacity", "asset"], "res"),
    "demand": (["need", "requirement"], "dmd"), "contacts": (["touches", "calls"], "cts"),
}
ENTITY = ["register", "ledger", "listing", "log", "records", "table"]
PART = ["core", "details", "figures"]


def canon(v):
    """cell value -> canonical text (the exact text written into every output file)."""
    if v is None:
        return ""
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, float):
        return str(int(v)) if v.is_integer() and abs(v) < 1e15 else repr(v)
    if isinstance(v, datetime.datetime):
        return v.date().isoformat() if v.time() == datetime.time(0) else v.isoformat(sep=" ")
    if isinstance(v, (datetime.date, datetime.time)):
        return v.isoformat()
    return str(v)


def norm(s):
    return " ".join(str(s).split())


def nkey(s):
    """name-equality key for rule (d): case/separator-insensitive."""
    return re.sub(r"[^a-z0-9]", "", str(s).lower())


def slug(s):
    return re.sub(r"[^a-z0-9]+", "_", str(s).lower()).strip("_")


def toks(h):
    h = re.sub(r"([a-z])([A-Z])", r"\1 \2", str(h))
    return [t for t in re.split(r"[^A-Za-z0-9%#]+", h) if t]


def crc(s):
    return zlib.crc32(s.encode())


# ---------------------------------------------------------------- read
def load_case(case_dir):
    cj = json.load(open(os.path.join(case_dir, "case.json")))
    af_p = os.path.join(case_dir, "gold.af.json")
    af = json.load(open(af_p)) if os.path.exists(af_p) else {}
    name = cj["case"]
    hj = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(case_dir)))), "h30c.json")
    root = os.path.dirname(hj) if os.path.exists(hj) else H30C
    wb_p = None
    if os.path.exists(hj):
        for t in json.load(open(hj)).get("tests", []):
            if (t.get("id") or "").split(".")[1:2] == [name]:
                wb_p = os.path.normpath(os.path.join(root, t["properties"]["workbook"]))
                break
    if not wb_p:
        hits = glob.glob(os.path.join(root, "files", "*", name, "files", cj["files"][0]))
        wb_p = hits[0] if hits else None
    if not wb_p or not os.path.exists(wb_p):
        raise SystemExit("cdsplit: workbook not found for %s" % name)
    return cj, af, wb_p


def read_sheets(wb_p):
    import openpyxl
    wb = openpyxl.load_workbook(wb_p, data_only=True)
    out = []
    for ws in wb.worksheets:
        rows = [list(r) for r in ws.iter_rows(values_only=True)]
        filled = [sum(1 for v in r if v not in (None, "")) for r in rows]
        mx = max(filled or [0])
        hdr = next((i for i, n in enumerate(filled[:15]) if n >= 2 and n >= 0.6 * mx), None)
        if hdr is None or mx < 2:
            out.append({"sheet": ws.title, "data": False, "headers": [], "rows": [], "cells": sum(filled)})
            continue
        width = max(len(r) for r in rows)
        cols = [c for c in range(width) if any(c < len(r) and r[c] not in (None, "") for r in rows[hdr:])]
        heads, seen = [], set()
        for c in cols:
            h = norm(canon(rows[hdr][c] if c < len(rows[hdr]) else None)) or "col_%d" % (c + 1)
            while h in seen:
                h += "_2"
            seen.add(h)
            heads.append(h)
        body = []
        for r in rows[hdr + 1:]:
            vals = [canon(r[c] if c < len(r) else None) for c in cols]
            if any(v != "" for v in vals):
                body.append(vals)
        out.append({"sheet": ws.title, "data": len(body) >= 1, "headers": heads, "rows": body})
    return out


def join_cols(sql, tables, sheets):
    """-> {sheet: set(slug col)} from JOIN ... ON a.x=b.y."""
    alias = {}
    for t, a in re.findall(r"(?:FROM|JOIN)\s+(\w+)(?:\s+AS)?\s+(\w+)", sql or "", re.I):
        alias[a.lower()] = t.lower()
        alias[t.lower()] = t.lower()
    sl = {slug(s["sheet"]): s["sheet"] for s in sheets}
    out = {}
    for on in re.findall(r"\bON\s+(.+?)(?=\bJOIN\b|\bWHERE\b|\bGROUP\b|\bORDER\b|\bLEFT\b|\bINNER\b|$)", sql or "",
                         re.I | re.S):
        for a, c in re.findall(r"(\w+)\.(\w+)", on):
            t = alias.get(a.lower(), a.lower())
            for s_slug, s in sl.items():
                if t.endswith("_" + s_slug) or t == s_slug:
                    out.setdefault(s, set()).add(c.lower())
    return out


def unique(vals):
    return len(vals) >= 2 and all(v != "" for v in vals) and len(set(vals)) == len(vals)


# ---------------------------------------------------------------- map (fuzz plan)
def fuzz(h, k, avoid):
    """header h, copy k -> a fuzzy header not in avoid (normalised keys)."""
    tk = toks(h) or [h]
    low = [t.lower() for t in tk]

    def syn(t, j):
        e = SYN.get(t.lower()) or SYN.get(t.lower().rstrip("s"))
        return e[0][j % len(e[0])] if e else t.lower()

    def abb(t):
        e = SYN.get(t.lower()) or SYN.get(t.lower().rstrip("s"))
        return e[1] if e else (t.lower()[:4] if len(t) > 5 else t.lower())

    styles = [
        lambda j: " ".join(w.capitalize() for w in " ".join(syn(t, j) for t in tk).split()),
        lambda j: " ".join(low),
        lambda j: " ".join(abb(t).capitalize() if abb(t) != "#" else "#" for t in tk),
        lambda j: "-".join(" ".join(syn(t, j) for t in tk).split()),
        lambda j: ".".join(t.upper() for t in tk),
        lambda j: (lambda ws: ws[0] + "".join(w.capitalize() for w in ws[1:]))(
            " ".join(syn(t, j) for t in tk).split()),
        lambda j: "/".join(abb(t) for t in tk).replace("/#", " #"),
        lambda j: " ".join(syn(t, j).upper() for t in tk),
    ]
    start = crc(h) % len(styles)
    for i in range(len(styles) * 3):
        cand = styles[(start + k + i) % len(styles)](i // len(styles) + k).strip()
        if cand and nkey(cand) and nkey(cand) not in avoid and cand != h:
            return cand
    n = 2
    while nkey("%s %d" % (h, n)) in avoid:
        n += 1
    return "%s %d" % (h.lower(), n)


def entity(sheet, j):
    out = []
    for t in toks(sheet):
        b = t.lower()
        b = b[:-3] + "y" if b.endswith("ies") else (b[:-1] if b.endswith("s") and not b.endswith("ss") else b)
        e = SYN.get(b)
        out.append(e[0][j % len(e[0])] if e else b)
    return " ".join(out)


def plan_map(case, cj, af, sheets):
    jc = join_cols(cj.get("sql", ""), cj.get("tables", []), sheets)
    sheet_keys = {nkey(s["sheet"]) for s in sheets}
    tgt = target_sheets(af, sheets)
    m = {"case": case, "version": 1, "target_sheets": tgt, "sheets": []}
    used_names, uses = set(), Counter()
    for si, s in enumerate(sheets):
        if not s["data"] or s["sheet"] in tgt:
            continue
        H, R = s["headers"], s["rows"]
        colv = [[r[c] for r in R] for c in range(len(H))]
        key = None
        for c, h in enumerate(H):
            if slug(h) in jc.get(s["sheet"], set()) and unique(colv[c]):
                key = c
                break
        if key is None:
            key = next((c for c in range(len(H)) if unique(colv[c])), None)
        if key is not None and len(H) > 3:
            rest = [c for c in range(len(H)) if c != key]
            ng = 3 if len(rest) >= 9 else 2
            sz = -(-len(rest) // ng)
            groups = [[key] + rest[i:i + sz] for i in range(0, len(rest), sz)]
        else:
            groups = [list(range(len(H)))]
        n = len(R)
        allowed = ["pdf", "pptx"] if n <= 40 else (["docx", "md"] if n <= 400 else ["csv"])
        frags = []
        for g, cols in enumerate(groups):
            fmt = allowed[(si + g) % len(allowed)]
            for j in range(12):
                ttl = "%s %s" % (entity(s["sheet"], j), ENTITY[(si + j) % len(ENTITY)])
                if len(groups) > 1:
                    ttl += " - %s" % PART[g]
                ttl = ttl[0].upper() + ttl[1:]
                if nkey(ttl) not in sheet_keys and nkey(ttl) not in used_names:
                    break
            used_names.add(nkey(ttl))
            sep = ["_", "-", ""][(si + g) % 3]
            base = sep.join(slug(ttl).split("_")) if sep else "".join(w.capitalize() for w in slug(ttl).split("_"))
            hdr_avoid = set(sheet_keys)
            hmap = []
            for c in cols:
                f = fuzz(H[c], uses[(s["sheet"], c)], hdr_avoid)
                uses[(s["sheet"], c)] += 1
                hdr_avoid.add(nkey(f))
                hmap.append([H[c], f])
            frags.append({"file": "%s.%s" % (base, fmt), "format": fmt, "title": ttl, "columns": hmap})
        m["sheets"].append({"sheet": s["sheet"], "key": H[key] if key is not None and len(groups) > 1 else None,
                            "rows": n, "fragments": frags})
    fix_formats(m)
    return m


def fix_formats(m):
    """rule 5: >= 3 formats; widen a size class one step (<=40 may use docx|md, <=400 may use csv)."""
    alt = {"pdf": ["pptx", "md", "docx"], "pptx": ["pdf", "docx", "md"], "docx": ["md", "csv"], "md": ["docx", "csv"],
           "csv": []}
    frs = [f for s in m["sheets"] for f in s["fragments"]]
    for f in frs:
        have = Counter(x["format"] for x in frs)
        if len(have) >= 3:
            break
        if have[f["format"]] < 2:
            continue
        for a in alt[f["format"]]:
            if a not in have:
                f["file"] = f["file"].rsplit(".", 1)[0] + "." + a
                f["format"] = a
                break


def target_sheets(af, sheets):
    """answer sheets (or Assumptions) + every non-tabular sheet with >1 filled cell (a parameter block such as
    cd06 CapitalPolicy cannot be split into a table file, so it stays in the target instead of being lost)."""
    keep = [s["sheet"] for s in sheets if not s["data"] and s.get("cells", 0) > 1]
    return [n for n in _target_sheets(af, sheets) if n not in keep] + keep


def _target_sheets(af, sheets):
    fmt = (af.get("format") or {})
    names = [s["sheet"] for s in sheets]
    if fmt.get("sheet") is None:
        hit = []
        for a in af.get("answer", []):
            for q, u in re.findall(r"'([^']+)'!|\b([A-Za-z_][\w ]*)!", a.get("src") or ""):
                n = q or u
                if n in names and n not in hit:
                    hit.append(n)
        if hit:
            return hit
    return [n for n in names if re.search(r"assum", n, re.I)][:1]


# ---------------------------------------------------------------- augment (plan 114 B: --aug name,order,rows,types)
AUGS = ("name", "order", "rows", "rows2", "types")
ID_TOK = {"id", "no", "num", "number", "code", "ref", "key", "#"}
ID_WORDS = ["ID", "Ref", "Code", "No", "Key", "Tag", "Number", "Index", "Label", "Handle", "Marker", "Token"]
GENERIC = ["Transaction", "Record", "Entry", "Line", "Case", "Batch", "Account", "Object", "Serial", "Ticket",
           "Docket", "Voucher"]
DATE_STYLES = ["iso", "dmy", "mon", "serial"]
ID_STYLES = ["raw", "spaced", "compact"]
NUM_STYLES = ["plain", "comma", "dollar", "usd"]
MONEY_TOK = {"usd", "amount", "amt", "value", "price", "cost", "invoice", "revenue", "sales", "spend", "budget"}
XL_EPOCH = datetime.date(1899, 12, 30)


def stems(h):
    out = set()
    for t in toks(h):
        t = t.lower()
        out.add(t[:-1] if len(t) > 3 and t.endswith("s") and not t.endswith("ss") else t)
    return out


def key_names(key, n, avoid, seed):
    """n headers for the n copies of a split key, pairwise token-disjoint (Jaccard 0 by toks(), stems)."""
    ent = [t for t in toks(key) if t.lower() not in ID_TOK] or ["record"]
    per = []
    for t in ent:
        e = SYN.get(t.lower()) or SYN.get(t.lower().rstrip("s"))
        per.append([t] + (e[0] if e else []))
    phrases = [" ".join(per[i][0] for i in range(len(per)))]
    for j in range(1, max(len(x) for x in per)):
        phrases.append(" ".join(x[j % len(x)] for x in per))
    phrases += GENERIC
    cands = []
    for ph in phrases:
        for w in ID_WORDS:
            c = " ".join(x if x.isupper() else x.capitalize() for x in (ph + " " + w).split())
            if c not in cands:
                cands.append(c)
    chosen, used = [], set()
    for k in range(n):
        w0 = (seed + k) % len(ID_WORDS)
        rot = sorted(cands, key=lambda c: (cands.index(c) // len(ID_WORDS),
                                           (ID_WORDS.index(c.split()[-1]) - w0) % len(ID_WORDS)))
        pick = next((c for c in rot if not (stems(c) & used) and nkey(c) not in avoid[k]), None)
        if pick is None:
            raise SystemExit("cdsplit: --aug name: no token-disjoint header left for key %r copy %d" % (key, k))
        chosen.append(pick)
        used |= stems(pick)
    for a in range(n):
        for b in range(a + 1, n):
            assert not (stems(chosen[a]) & stems(chosen[b])), (chosen[a], chosen[b])
    return chosen


ISO_D = re.compile(r"^\d{4}-\d\d-\d\d$")
ID_RE = re.compile(r"^([A-Za-z]+)([-_ ]?)(\d+)$")


def col_type(h, vals):
    """-> type descriptor for a column that --aug types may rewrite, or None."""
    vs = [v for v in vals if v != ""]
    if not vs:
        return None
    if all(ISO_D.match(v) for v in vs):
        return {"kind": "date"}
    ms = [ID_RE.match(v) for v in vs]
    if all(ms) and len({(m.group(1), m.group(2), len(m.group(3))) for m in ms}) == 1:
        m = ms[0]
        t = {"kind": "id", "prefix": m.group(1), "sep": m.group(2), "width": len(m.group(3))}
        if all(id_inv(id_fwd(v, st, t), t) == v for v in vs for st in ID_STYLES):
            return t
        return None
    if {t.lower() for t in toks(h)} & MONEY_TOK:
        try:
            if all(canon(float(v)) == v for v in vs):
                return {"kind": "num"}
        except ValueError:
            pass
    return None


def id_fwd(v, st, t):
    m = ID_RE.match(v)
    if not m or st == "raw":
        return v
    if st == "spaced":
        return "%s %d" % (t["prefix"].capitalize(), int(m.group(3)))
    return (t["prefix"] + m.group(3)).lower()


def id_inv(v, t):
    m = re.match(r"^([A-Za-z]+)[-_ ]?(\d+)$", v.strip())
    if not m:
        return v
    return t["prefix"] + t["sep"] + str(int(m.group(2))).zfill(t["width"])


def date_fwd(v, st):
    if not ISO_D.match(v) or st == "iso":
        return v
    d = datetime.date.fromisoformat(v)
    if st == "dmy":
        return d.strftime("%d/%m/%Y")
    if st == "mon":
        return "%s %d, %d" % (d.strftime("%b"), d.day, d.year)
    return str((d - XL_EPOCH).days)


def date_inv(v, st):
    v = v.strip()
    try:
        if ISO_D.match(v):
            return v
        if re.match(r"^\d{1,2}/\d{1,2}/\d{4}$", v):
            return datetime.datetime.strptime(v, "%d/%m/%Y").date().isoformat()
        if re.match(r"^[A-Za-z]{3} \d{1,2}, \d{4}$", v):
            return datetime.datetime.strptime(v, "%b %d, %Y").date().isoformat()
        if re.match(r"^\d{4,6}(\.0)?$", v):
            return (XL_EPOCH + datetime.timedelta(days=int(float(v)))).isoformat()
    except ValueError:
        pass
    return v


def num_fwd(v, st):
    if v == "" or st == "plain":
        return v
    f = float(v)
    s = format(int(f), ",") if f.is_integer() and abs(f) < 1e15 else format(f, ",")
    return {"comma": s, "dollar": "$" + s, "usd": s + " USD"}[st]


def num_inv(v):
    t = re.sub(r"[^0-9.eE+-]", "", str(v))
    try:
        return canon(float(t)) if t else str(v)
    except ValueError:
        return str(v)


def xf_fwd(v, x):
    if v == "":
        return v
    k = x["kind"]
    return id_fwd(v, x["style"], x) if k == "id" else date_fwd(v, x["style"]) if k == "date" else num_fwd(v, x["style"])


def xf_inv(v, x):
    v = norm(v)
    if v == "":
        return v
    k = x["kind"]
    return id_inv(v, x) if k == "id" else date_inv(v, x["style"]) if k == "date" else num_inv(v)


def sort_val(v):
    try:
        return (0, float(v), "")
    except ValueError:
        return (1, 0.0, v)


def order_perm(rows, spec, kidx):
    """rows (source order) of one output file -> permutation by spec {col idx, desc, shuffle}."""
    tie = lambda i: crc(spec["seed"] + "\0" + (rows[i][kidx] if kidx is not None else str(i)))
    if spec["col"] is None:
        return sorted(range(len(rows)), key=tie)
    c = spec["col_i"]
    p = sorted(range(len(rows)), key=lambda i: (sort_val(rows[i][c]), tie(i)))
    return p[::-1] if spec["desc"] else p


def rows2(m, by):
    """114 C.3 round 2: every fragment of every keyed sheet with >= 20 rows -> 2-3 part files.  Fragment g of a sheet
    takes partition g of [category col, key range, seeded hash] (rotated per sheet), so no part of one fragment
    covers the same key set as a part of another: a per-file join only ever sees a partial table.  Titles say
    "(part i)" only; the selection is stored in sel."""
    for si, sm in enumerate(m["sheets"]):
        if not sm["key"] or sm["rows"] < 20:
            continue
        S = by[sm["sheet"]]
        H, R = S["headers"], S["rows"]
        ki = H.index(sm["key"])
        n = 3 if len(R) >= 60 else 2
        cat = None
        for c, h in enumerate(H):
            if c == ki:
                continue
            sel = Counter(r[c] for r in R)
            if 2 <= len(sel) <= 3 and min(sel.values()) >= 0.15 * len(R):
                cat = {"col": h, "year": False, "range": False, "hash": False, "parts": [[v] for v in sorted(sel)]}
                break
        ks = sorted((r[ki] for r in R), key=sort_val)
        sz = -(-len(ks) // n)
        rng = {"col": sm["key"], "year": False, "range": True, "hash": False,
               "parts": [[ks[i], ks[min(i + sz, len(ks)) - 1]] for i in range(0, len(ks), sz)]}
        hsh = {"col": sm["key"], "year": False, "range": False, "hash": True,
               "parts": [["%d/%d" % (i, n)] for i in range(n)]}
        schemes = [x for x in (cat, rng, hsh) if x]
        for g, fr in enumerate(sm["fragments"]):
            by_col = schemes[(g + si) % len(schemes)]
            fmts = [f for f in ["md", "docx", "csv", "pptx"] if f != fr["format"]]
            fmts = ([fr["format"]] if fr["format"] != "pdf" else []) + fmts
            base, _ = fr["file"].rsplit(".", 1)
            parts = []
            for i, sel in enumerate(by_col["parts"]):
                f = fmts[(i + g) % len(fmts)]
                parts.append({"file": "%s_%s.%s" % (base, chr(ord("a") + i), f), "format": f,
                              "title": "%s (part %d)" % (fr["title"], i + 1), "sel": sel})
            fr["partby"] = {k: by_col[k] for k in ("col", "year", "range", "hash")}
            fr["parts"] = parts


def augment(m, cj, sheets, augs):
    """add the plan-114 augment plan to map m (in place).  Everything a re-run needs is stored in m."""
    m["aug"] = list(augs)
    jc = join_cols(cj.get("sql", ""), cj.get("tables", []), sheets)
    by = {s["sheet"]: s for s in sheets}
    sheet_keys = {nkey(s["sheet"]) for s in sheets}
    # 3 ROWS: the largest keyed sheet with >= 40 rows; its last vertical fragment becomes 2-3 row parts
    if "rows2" in augs:
        rows2(m, by)
    if "rows" in augs and "rows2" not in augs:
        cand = [sm for sm in m["sheets"] if sm["key"] and sm["rows"] >= 40]
        if cand:
            sm = max(cand, key=lambda x: (x["sheet"] in jc, x["rows"], -m["sheets"].index(x)))
            S = by[sm["sheet"]]
            H, R = S["headers"], S["rows"]
            ki = H.index(sm["key"])
            fr = sm["fragments"][-1]
            by_col = None
            for c, h in sorted(enumerate(H), key=lambda ch: (not all(ISO_D.match(r[ch[0]]) for r in R), ch[0])):
                if c == ki:
                    continue
                yr = all(ISO_D.match(r[c]) for r in R)
                sel = Counter(r[c][:4] if yr else r[c] for r in R)
                if 2 <= len(sel) <= 3 and min(sel.values()) >= 0.15 * len(R):
                    by_col = {"col": h, "year": yr, "range": False, "parts": [[v] for v in sorted(sel)]}
                    break
            if by_col is None:
                ks = sorted((r[ki] for r in R), key=sort_val)
                n = 3 if len(R) >= 300 else 2
                sz = -(-len(ks) // n)
                by_col = {"col": sm["key"], "year": False, "range": True,
                          "parts": [[ks[i], ks[min(i + sz, len(ks)) - 1]] for i in range(0, len(ks), sz)]}
            fmts = [f for f in ["md", "docx", "csv", "pptx"] if f != fr["format"]]
            fmts = ([fr["format"]] if fr["format"] != "pdf" else []) + fmts
            base, _ = fr["file"].rsplit(".", 1)
            parts = []
            for i, sel in enumerate(by_col["parts"]):
                lab = "batch %d of %d" % (i + 1, len(by_col["parts"])) if by_col["range"] else sel[0]
                parts.append({"file": "%s_%s.%s" % (base, chr(ord("a") + i), fmts[i % len(fmts)]),
                              "format": fmts[i % len(fmts)], "title": "%s (%s)" % (fr["title"], lab), "sel": sel})
            fr["partby"] = {k: by_col[k] for k in ("col", "year", "range")}
            fr["parts"] = parts
    # 1 NAME: every copy of a split-key header (the key fragments and its foreign-key copies in other sheets)
    # gets a header pairwise token-disjoint from all other copies (Jaccard 0 by toks(), plural-stemmed)
    if "name" in augs:
        keyh = []
        for sm in m["sheets"]:
            if sm["key"] and sm["key"] not in keyh:
                keyh.append(sm["key"])
        for kh in keyh:
            occ = [(fr, i) for sm in m["sheets"] for fr in sm["fragments"]
                   for i, (o, _) in enumerate(fr["columns"]) if o == kh]
            avoid = [set(sheet_keys) | {nkey(z) for j, (_, z) in enumerate(fr["columns"]) if j != i} for fr, i in occ]
            names = key_names(kh, len(occ), avoid, crc(kh))
            for (fr, i), nm in zip(occ, names):
                fr["columns"][i] = [kh, nm]
    # 4 TYPES + 2 ORDER: per output file (a fragment, or each of its row parts)
    for si, sm in enumerate(m["sheets"]):
        S = by[sm["sheet"]]
        H, R = S["headers"], S["rows"]
        types = {}
        if "types" in augs:
            for c, h in enumerate(H):
                t = col_type(h, [r[c] for r in R])
                if t and (t["kind"] != "id" or h == sm["key"]):
                    types[h] = t
        perms = []
        for g, fr in enumerate(sm["fragments"]):
            outs = fr.get("parts") or [fr]
            for pi, of in enumerate(outs):
                if types:
                    xf = {}
                    for o, _ in fr["columns"]:
                        t = types.get(o)
                        if not t:
                            continue
                        st = {"id": ID_STYLES, "date": DATE_STYLES, "num": NUM_STYLES}[t["kind"]]
                        off = 0 if t["kind"] == "id" else si + crc(o)
                        xf[o] = dict(t, style=st[(g + pi + off) % len(st)])
                    of["xform"] = xf
                if "order" in augs:
                    rows = part_rows(S, fr, pi) if fr.get("parts") else R
                    ki = H.index(sm["key"]) if sm["key"] else None
                    nonkey = [o for o, _ in fr["columns"] if o != sm["key"]] or [o for o, _ in fr["columns"]]
                    col = nonkey[crc(of["file"]) % len(nonkey)]
                    spec = {"col": col, "desc": bool(crc(of["file"] + "#") & 1), "seed": of["file"]}
                    p = order_perm(rows, dict(spec, col_i=H.index(col)), ki)
                    ident = list(range(len(rows)))
                    if len(rows) > 2 and (p == ident or p == ident[::-1] or p in perms):
                        spec["col"] = None
                        p = order_perm(rows, spec, ki)
                    perms.append(p)
                    of["sort"] = spec


def part_rows(S, fr, pi):
    pb = fr["partby"]
    c = S["headers"].index(pb["col"])
    sel = fr["parts"][pi]["sel"]
    if pb.get("hash"):
        i, n = (int(x) for x in sel[0].split("/"))
        return [r for r in S["rows"] if crc("rows2\0" + r[c]) % n == i]
    if pb["range"]:
        lo, hi = sort_val(sel[0]), sort_val(sel[1])
        return [r for r in S["rows"] if lo <= sort_val(r[c]) <= hi]
    return [r for r in S["rows"] if (r[c][:4] if pb["year"] else r[c]) in sel]


# ---------------------------------------------------------------- write
def normzip(p, core=True):
    """rewrite an OOXML zip with fixed entry times and fixed core.xml dates -> byte-identical re-runs."""
    zin = zipfile.ZipFile(p)
    items = [(i.filename, zin.read(i.filename)) for i in zin.infolist()]
    zin.close()
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for n, d in items:
            if core and n == "docProps/core.xml":
                d = re.sub(rb"(<dcterms:(created|modified)[^>]*>)[^<]*(<)", rb"\g<1>" + FIXED_ISO.encode() + rb"\3", d)
                d = re.sub(rb"<cp:lastPrinted>[^<]*</cp:lastPrinted>", b"", d)
            zi = zipfile.ZipInfo(n, FIXED_DT.timetuple()[:6])
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = 0o644 << 16
            z.writestr(zi, d)
    open(p, "wb").write(buf.getvalue())


def set_core(cp, title):
    cp.title = title
    cp.author = "cdsplit"
    cp.last_modified_by = "cdsplit"
    cp.created = FIXED_DT
    cp.modified = FIXED_DT
    cp.revision = 1


def write_docx(p, title, heads, rows, nowrap=False):
    """docx table.  nowrap (the pdf source): monospace 7pt, every column as wide as its longest text and the page
    as wide as the table, so no cell wraps and pdftotext gives one text line per table row."""
    import docx
    from docx.shared import Pt, Emu
    from docx.oxml.ns import qn
    from docx.oxml import OxmlElement
    d = docx.Document()
    if nowrap:
        heads = [" ".join(h.split()) for h in heads]
        rows = [[" ".join(v.split()) for v in r] for r in rows]
        fs = 7
        cw = [Pt((max([len(h)] + [len(r[c]) for r in rows]) + 1) * 0.6 * fs + 12) for c, h in enumerate(heads)]
        sec = d.sections[0]
        sec.left_margin = sec.right_margin = Pt(36)
        sec.page_width = Emu(max(int(Pt(792)), int(sum(cw)) + int(Pt(90))))
        sec.page_height = Pt(612)
    d.add_heading(title, level=1)
    t = d.add_table(rows=len(rows) + 1, cols=len(heads))
    t.style = "Table Grid"
    if nowrap:
        t.autofit = False
        for c, w in enumerate(cw):
            t.columns[c].width = w
    for r, vals in enumerate([heads] + rows):
        cells = t.rows[r].cells
        for c, v in enumerate(vals):
            cells[c].text = v
            if nowrap:
                cells[c].width = cw[c]
                tcpr = cells[c]._tc.get_or_add_tcPr()
                tcpr.append(OxmlElement("w:noWrap"))
            for run in cells[c].paragraphs[0].runs:
                run.font.size = Pt(7 if nowrap else 9)
                if nowrap:
                    run.font.name = "Liberation Mono"
                    run._element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), "Liberation Mono")
    set_core(d.core_properties, title)
    d.save(p)
    normzip(p)


def write_pptx(p, title, heads, rows):
    import pptx
    from pptx.util import Inches, Pt
    pr = pptx.Presentation()
    s = pr.slides.add_slide(pr.slide_layouts[5])
    s.shapes.title.text = title
    t = s.shapes.add_table(len(rows) + 1, len(heads), Inches(0.3), Inches(1.4), Inches(9.4),
                           Inches(0.2) * (len(rows) + 1)).table
    for r, vals in enumerate([heads] + rows):
        for c, v in enumerate(vals):
            cell = t.cell(r, c)
            cell.text = v
            for para in cell.text_frame.paragraphs:
                for run in para.runs:
                    run.font.size = Pt(8)
    set_core(pr.core_properties, title)
    pr.save(p)
    normzip(p)


def write_md(p, title, heads, rows):
    esc = lambda v: v.replace("\\", "\\\\").replace("|", "\\|").replace("\n", " ")
    L = ["# " + title, "", "| " + " | ".join(esc(h) for h in heads) + " |", "|" + "---|" * len(heads)]
    L += ["| " + " | ".join(esc(v) for v in r) + " |" for r in rows]
    open(p, "w", newline="\n").write("\n".join(L) + "\n")


def write_csv(p, heads, rows):
    with open(p, "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(heads)
        w.writerows(rows)


def pdf_fix(p):
    """same-length scrub of soffice's volatile CreationDate/ModDate//ID -> offsets (xref) stay valid."""
    b = open(p, "rb").read()
    b = re.sub(rb"/(CreationDate|ModDate)\s*\(D:[^)]*\)",
               lambda m: re.sub(rb"\d", b"0", m.group(0)), b)
    b = re.sub(rb"/ID\s*\[\s*<[0-9A-Fa-f]+>\s*<[0-9A-Fa-f]+>\s*\]",
               lambda m: re.sub(rb"<[0-9A-Fa-f]+>", lambda h: b"<" + b"0" * (len(h.group(0)) - 2) + b">",
                                m.group(0)), b)
    b = re.sub(rb"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|[+-]\d\d:\d\d)?",
               lambda m: re.sub(rb"\d", b"0", m.group(0)), b)          # XMP dc:date / xmp:*Date
    b = re.sub(rb"/DocChecksum\s*/[0-9A-Fa-f]+", lambda m: re.sub(rb"/[0-9A-Fa-f]+$",
               lambda h: b"/" + b"0" * (len(h.group(0)) - 1), m.group(0)), b)
    open(p, "wb").write(b)


def write_target(p, wb_p, keep):
    import openpyxl
    src = openpyxl.load_workbook(wb_p, data_only=False)
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for n in keep:
        ws, so = wb.create_sheet(n), src[n]
        for row in so.iter_rows():
            for c in row:
                if c.value is not None:
                    ws.cell(row=c.row, column=c.column, value=c.value)
    if not keep:
        wb.create_sheet("Sheet1")
    wb.properties.creator = "cdsplit"
    wb.properties.created = FIXED_DT
    wb.properties.modified = FIXED_DT
    wb.save(p)
    normzip(p)


def tree_sha(out):
    h = hashlib.sha256()
    for f in sorted(os.listdir(os.path.join(out, "files"))):
        h.update(f.encode() + b"\0" + open(os.path.join(out, "files", f), "rb").read())
    for f in ("split.json", "map.json"):
        h.update(f.encode() + b"\0" + open(os.path.join(out, f), "rb").read())
    return h.hexdigest()


def split(case_dir, out, map_p, augs=None):
    cj, af, wb_p = load_case(case_dir)
    case = cj["case"]
    sheets = read_sheets(wb_p)
    map_p = map_p or os.path.join(out, "map.json")
    if os.path.exists(map_p):
        m = json.load(open(map_p))
        if augs is not None and sorted(m.get("aug", [])) != sorted(augs):
            raise SystemExit("cdsplit: %s was made with --aug %s, not %s (delete it to re-plan)" % (
                map_p, ",".join(m.get("aug", [])) or "none", ",".join(augs) or "none"))
    else:
        m = plan_map(case, cj, af, sheets)
        if augs:
            augment(m, cj, sheets, augs)
    fdir = os.path.join(out, "files")
    if os.path.isdir(fdir):
        shutil.rmtree(fdir)
    os.makedirs(fdir)
    by = {s["sheet"]: s for s in sheets}
    manifest = {"case": case, "workbook": os.path.basename(wb_p), "src": wb_p, "map": os.path.basename(map_p),
                "target": {"file": os.path.basename(wb_p), "sheets": m["target_sheets"]},
                "sheets": {s["sheet"]: {"headers": s["headers"], "rows": len(s["rows"]), "data": s["data"]}
                           for s in sheets},
                "files": []}
    if m.get("aug"):
        manifest["aug"] = m["aug"]
    pdfs = []
    tmp = tempfile.mkdtemp(prefix="cdsplit.")
    try:
        for sm in m["sheets"]:
            s = by[sm["sheet"]]
            for fr in sm["fragments"]:
              for pi, of in enumerate(fr.get("parts") or [fr]):
                idx = [s["headers"].index(o) for o, _ in fr["columns"]]
                heads = [f for _, f in fr["columns"]]
                src_rows = part_rows(s, fr, pi) if fr.get("parts") else s["rows"]
                if of.get("sort"):
                    sp = of["sort"]
                    ki = s["headers"].index(sm["key"]) if sm["key"] else None
                    sp = dict(sp, col_i=s["headers"].index(sp["col"])) if sp["col"] else sp
                    src_rows = [src_rows[i] for i in order_perm(src_rows, sp, ki)]
                xf = of.get("xform") or {}
                rows = [[xf_fwd(r[i], xf[o]) if o in xf else r[i] for i, (o, _) in zip(idx, fr["columns"])]
                        for r in src_rows]
                fr = dict(fr, file=of["file"], format=of["format"], title=of["title"])
                p = os.path.join(fdir, fr["file"])
                if fr["format"] == "docx":
                    write_docx(p, fr["title"], heads, rows)
                elif fr["format"] == "pptx":
                    write_pptx(p, fr["title"], heads, rows)
                elif fr["format"] == "md":
                    write_md(p, fr["title"], heads, rows)
                elif fr["format"] == "csv":
                    write_csv(p, heads, rows)
                elif fr["format"] == "pdf":
                    dp = os.path.join(tmp, fr["file"][:-4] + ".docx")
                    write_docx(dp, fr["title"], heads, rows, nowrap=True)
                    pdfs.append(dp)
                ent = {"file": fr["file"], "format": fr["format"], "title": fr["title"],
                       "sheet": sm["sheet"], "key": sm["key"], "columns": fr["columns"], "rows": len(rows)}
                if fr.get("parts"):
                    ent["part"] = {"of": len(fr["parts"]), "by": fr["partby"], "sel": of["sel"]}
                for k in ("sort", "xform"):
                    if of.get(k):
                        ent[k] = of[k]
                manifest["files"].append(ent)
        if pdfs:
            env = dict(os.environ, HOME=tmp)
            subprocess.run(["timeout", "300", "soffice", "-env:UserInstallation=file://" + tmp + "/lo",
                            "--headless", "--convert-to", "pdf", "--outdir", fdir] + pdfs,
                           check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env)
            for dp in pdfs:
                q = os.path.join(fdir, os.path.basename(dp)[:-5] + ".pdf")
                if not os.path.exists(q):
                    raise SystemExit("cdsplit: soffice did not write " + q)
                pdf_fix(q)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    write_target(os.path.join(out, os.path.basename(wb_p)), wb_p, m["target_sheets"])
    if not os.path.exists(map_p):
        json.dump(m, open(map_p, "w"), indent=1, sort_keys=True)
    if os.path.abspath(map_p) != os.path.abspath(os.path.join(out, "map.json")):
        shutil.copyfile(map_p, os.path.join(out, "map.json"))
    json.dump(manifest, open(os.path.join(out, "split.json"), "w"), indent=1, sort_keys=True)
    fm = sorted({f["format"] for f in manifest["files"]})
    print("SPLIT %s files=%d formats=%s sha256=%s" % (case, len(manifest["files"]), ",".join(fm), tree_sha(out)))


# ---------------------------------------------------------------- verify
def prg_table(p):
    """.prg.jsonl -> list of rows (r ascending), each {c: v}; first row = header."""
    rows = {}
    for ln in open(p):
        o = json.loads(ln)
        if o.get("k") == "cell":
            rows.setdefault((o.get("tbl", 1), o["r"]), {})[o["c"]] = o["v"]
    return [rows[k] for k in sorted(rows)]


def pdf_table(p, heads):
    """pdftotext -tsv -> rows of {col: text}; cell = (page,par,block,line) word run, row = block top, column = nearest header x."""
    tsv = subprocess.run(["pdftotext", "-tsv", p, "-"], capture_output=True, text=True, check=True).stdout
    blocks = {}
    for ln in tsv.splitlines()[1:]:
        f = ln.split("\t")
        if len(f) < 12 or f[0] != "5":
            continue
        k = (int(f[1]), int(f[2]), int(f[3]), int(f[4]))
        b = blocks.setdefault(k, {"page": int(f[1]), "top": float(f[7]), "left": float(f[6]), "w": []})
        b["top"], b["left"] = min(b["top"], float(f[7])), min(b["left"], float(f[6]))
        b["w"].append(f[11])
    lines = {}
    for b in blocks.values():
        key = (b["page"], round(b["top"] / 3))
        lines.setdefault(key, []).append(b)
    rows = [sorted(v, key=lambda b: b["left"]) for _, v in sorted(lines.items())]
    hn = [norm(h) for h in heads]
    hi = next((i for i, r in enumerate(rows) if [norm(" ".join(b["w"])) for b in r] == hn), None)
    if hi is None:
        return None
    xs = [b["left"] for b in rows[hi]]
    out = []
    for r in rows[hi + 1:]:
        d = {}
        for b in r:
            c = max([i for i, x in enumerate(xs) if x <= b["left"] + 2] or [0])
            d[c + 1] = norm(" ".join(b["w"]))
        out.append(d)
    return out


def verify_aug(man, frag, src, corp, fail, logs):
    """(b)+(c) for an --aug split.  (b) REASSEMBLY: per file undo the type transforms (xform inverse), union the
    row parts of a fragment, join the fragments ON the key (row order ignored) and compare the full-row multiset
    with the source sheet.  (c) JOIN: per key and fragment pair, the raw exact-value jaccard, bin2md's join-graph
    jaccard (join.prg.jsonl; `absent` = the pair was never enumerated) and the normalised jaccard (must be 1)."""
    pairs = [o for o in map(json.loads, open(os.path.join(corp, "join.prg.jsonl"))) if "k" not in o]
    gj = {}
    for p in pairs:
        a, b = os.path.basename(p["l"]["file"]), os.path.basename(p["r"]["file"])
        for x, y in ((p["l"], p["r"]), (p["r"], p["l"])):
            k = (os.path.basename(x["file"]), norm(x["hdr"]), os.path.basename(y["file"]), norm(y["hdr"]))
            gj[k] = max(gj.get(k, 0), p["jaccard"])
    jac = lambda a, b: len(a & b) / len(a | b) if a | b else 1.0
    for sh, fl in frag.items():
        S = src[sh]
        H = S["headers"]
        key = fl[0][0]["key"]
        groups = {}
        for f, tb in fl:
            groups.setdefault(tuple(o for o, _ in f["columns"]), []).append((f, tb))
        recs, rawk, nrmk = [], [], []
        for cols, parts in groups.items():
            rows, rk, files = [], set(), []
            for f, tb in parts:
                xf = f.get("xform") or {}
                for r in tb:
                    raw = [norm(r.get(j + 1, "")) for j in range(len(cols))]
                    rows.append([xf_inv(v, xf[o]) if o in xf else v for v, o in zip(raw, cols)])
                    if key:
                        rk.add((f["file"], raw[cols.index(key)]))
                files.append(f)
            if len(rows) != len(S["rows"]):
                fail.append("(b) %s %s: %d rows after union of %d part(s) != %d" % (
                    sh, "+".join(f["file"] for f in files), len(rows), len(parts), len(S["rows"])))
            recs.append((cols, rows, files))
            rawk.append(rk)
        want = Counter(tuple(norm(v) for v in r) for r in S["rows"])
        if key:
            got, keysets = Counter(), []
            maps = []
            for cols, rows, files in recs:
                ki = cols.index(key)
                d = {r[ki]: r for r in rows}
                if len(d) != len(rows):
                    fail.append("(b) %s %s: key not unique after normalisation" % (sh, files[0]["file"]))
                maps.append((cols, d))
                keysets.append(set(d))
            for k in keysets[0]:
                full = [None] * len(H)
                for cols, d in maps:
                    if k in d:
                        for o, v in zip(cols, d[k]):
                            full[H.index(o)] = v
                got[tuple("" if v is None else v for v in full)] += 1
            for i in range(len(recs)):
                for j in range(i + 1, len(recs)):
                    ri = {v for _, v in rawk[i]}
                    rj = {v for _, v in rawk[j]}
                    g = [gj.get((fa["file"], norm(dict(fa["columns"])[key]), fb["file"], norm(dict(fb["columns"])[key])))
                         for fa in recs[i][2] for fb in recs[j][2]]
                    g = [x for x in g if x is not None]
                    nj = jac(keysets[i], keysets[j])
                    logs.append("(c) %s.%s %s ~ %s: raw jaccard %.2f, join-graph %s, normalised %.2f" % (
                        sh, key, "+".join(f["file"] for f in recs[i][2]), "+".join(f["file"] for f in recs[j][2]),
                        jac(ri, rj), "%.2f" % max(g) if g else "absent", nj))
                    if nj < 1:
                        fail.append("(c) %s.%s: normalised key jaccard %.2f < 1 (%s ~ %s)" % (
                            sh, key, nj, recs[i][2][0]["file"], recs[j][2][0]["file"]))
        else:
            got = Counter(tuple(r) for r in recs[0][1])
        if got != want:
            d = list((want - got).items())[:1] + list((got - want).items())[:1]
            fail.append("(b) %s: joined rows differ from source %s" % (sh, d))
        logs.append("(b) %s: %d rows x %d cols reassembled from %d file(s) (normalised, joined on %s)" % (
            sh, len(S["rows"]), len(H), len(fl), key or "row"))
    # key-name rule: all copies of a key header pairwise token-disjoint
    if "name" in man["aug"]:
        for kh in sorted({f["key"] for f in man["files"] if f["key"]}):
            names = sorted({z for f in man["files"] for o, z in f["columns"] if o == kh})
            clash = [(a, b) for i, a in enumerate(names) for b in names[i + 1:] if stems(a) & stems(b)]
            if clash:
                fail.append("(c) key %s: header copies share a token %s" % (kh, clash[:2]))
            logs.append("(c) key %s: %d header copies, pairwise token jaccard 0: %s" % (
                kh, len(names), "no" if clash else "yes"))


def verify(out):
    man = json.load(open(os.path.join(out, "split.json")))
    case = man["case"]
    fail = []
    logs = []
    tmp = tempfile.mkdtemp(prefix="cdsplit.v.")
    try:
        corp = os.path.join(tmp, "files")
        shutil.copytree(os.path.join(out, "files"), corp)
        r = subprocess.run(["bin2md", "--corpus", corp], capture_output=True, text=True)
        if r.returncode != 0 or not os.path.exists(os.path.join(corp, "join.prg.jsonl")):
            fail.append("(a) bin2md --corpus rc=%d %s" % (r.returncode, r.stderr.strip()[-200:]))
            raise StopIteration
        logs.append("(a) " + (r.stderr.strip().splitlines() or [""])[-1])
        # (b) reassembly
        frag = {}
        for f in man["files"]:
            heads = [z for _, z in f["columns"]]
            if f["format"] == "pdf":
                tb = pdf_table(os.path.join(corp, f["file"]), heads)
                if tb is None:
                    fail.append("(b) %s: pdf header row not found" % f["file"])
                    continue
            else:
                rows = prg_table(os.path.join(corp, f["file"] + ".prg.jsonl"))
                if not rows or [norm(rows[0].get(c + 1, "")) for c in range(len(heads))] != [norm(h) for h in heads]:
                    fail.append("(b) %s: header mismatch" % f["file"])
                    continue
                tb = rows[1:]
            frag.setdefault(f["sheet"], []).append((f, tb))
        src = {x["sheet"]: x for x in read_sheets(man["src"])}
        if man.get("aug"):
            verify_aug(man, frag, src, corp, fail, logs)
        else:
            for sh, fl in frag.items():
                orig = man["sheets"][sh]
                S = src[sh]
                ncol = len(S["headers"])
                want = [Counter(norm(r[c]) for r in S["rows"]) for c in range(ncol)]
                got = [Counter() for _ in range(ncol)]
                keys = None
                for f, tb in fl:
                    idx = [S["headers"].index(o) for o, _ in f["columns"]]
                    if len(tb) != orig["rows"]:
                        fail.append("(b) %s: %d rows != %d" % (f["file"], len(tb), orig["rows"]))
                    if f["key"]:
                        kc = [o for o, _ in f["columns"]].index(f["key"])
                        ks = sorted(norm(r.get(kc + 1, "")) for r in tb)
                        if keys is None:
                            keys = ks
                        elif ks != keys:
                            fail.append("(b) %s: key set differs from sibling fragment" % f["file"])
                    for j, i in enumerate(idx):
                        if f["key"] and S["headers"][i] == f["key"] and got[i]:
                            continue
                        got[i].update(norm(r.get(j + 1, "")) for r in tb)
                for c in range(ncol):
                    if got[c] != want[c]:
                        d = list((want[c] - got[c]).items())[:2] + list((got[c] - want[c]).items())[:2]
                        fail.append("(b) %s.%s: value multiset differs %s" % (sh, S["headers"][c], d))
                logs.append("(b) %s: %d rows x %d cols reassembled from %d file(s)" % (sh, orig["rows"], ncol, len(fl)))
            # (c) join
            pairs = []
            for ln in open(os.path.join(corp, "join.prg.jsonl")):
                o = json.loads(ln)
                if "k" not in o:
                    pairs.append(o)
            for sh, fl in frag.items():
                f0 = fl[0][0]
                if not f0["key"]:
                    continue
                kh = {f["file"]: dict(f["columns"])[f["key"]] for f, _ in fl}
                nonpdf = [f["file"] for f, _ in fl if f["format"] != "pdf"]
                if len(nonpdf) < 2:
                    logs.append("(c) %s.%s text-only (key in pdf: %s)" % (
                        sh, f0["key"], ",".join(f["file"] for f, _ in fl if f["format"] == "pdf")))
                    continue
                def end(e):
                    return os.path.basename(e["file"]), norm(e["hdr"])
                kset = {(fn, norm(kh[fn])) for fn in nonpdf}
                for fn in nonpdf:
                    ok = any(p["jaccard"] >= 0.9 and end(p["l"]) in kset and end(p["r"]) in kset and
                             fn in (end(p["l"])[0], end(p["r"])[0]) and end(p["l"])[0] != end(p["r"])[0] for p in pairs)
                    if not ok:
                        fail.append("(c) %s key '%s' in %s: no non-pdf pair jaccard>=0.9" % (sh, kh[fn], fn))
                logs.append("(c) %s.%s joined across %s" % (sh, f0["key"], ",".join(nonpdf)))
        # (d) names
        bad = {nkey(s) for s in man["sheets"]}
        for f in man["files"]:
            for what, v in [("file", f["file"]), ("file", f["file"].rsplit(".", 1)[0]), ("title", f["title"])] + \
                    [("header", z) for _, z in f["columns"]]:
                if nkey(v) in bad:
                    fail.append("(d) %s %s %r equals a sheet name" % (f["file"], what, v))
        # (e) no sheet lost: every src sheet with >1 filled cell is split into files or kept in the target
        import openpyxl
        tw = openpyxl.load_workbook(os.path.join(out, man["target"]["file"]), read_only=True).sheetnames
        lost = [x["sheet"] for x in src.values() if x["sheet"] not in frag and x["sheet"] not in tw and
                (x["data"] or x.get("cells", 0) > 1)]
        if lost:
            fail.append("(e) sheet(s) lost: %s" % ", ".join(lost))
        logs.append("(e) target keeps %s" % tw)
        logs.append("(d) %d files, 0 names equal a sheet name" % len(man["files"]) if not any(
            x.startswith("(d)") for x in fail) else "(d) FAIL")
    except StopIteration:
        pass
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    for l in logs:
        print("  " + l)
    if fail:
        for x in fail[:20]:
            print("  FAIL " + x)
        print("VERIFY %s FAIL %s" % (case, fail[0]))
        return 1
    print("VERIFY %s ok" % case)
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--verify", metavar="OUT_DIR")
    ap.add_argument("--map")
    ap.add_argument("--aug", help="comma list of plan-114 augments: %s (default none = plan-112 output)" %
                    ",".join(AUGS))
    ap.add_argument("case_dir", nargs="?")
    ap.add_argument("out_dir", nargs="?")
    a = ap.parse_args()
    if a.verify:
        return verify(a.verify)
    if not (a.case_dir and a.out_dir):
        ap.print_usage()
        return 2
    augs = None
    if a.aug is not None:
        augs = [x for x in a.aug.split(",") if x and x != "none"]
        bad = [x for x in augs if x not in AUGS]
        if bad:
            ap.error("--aug: unknown %s (choose from %s)" % (",".join(bad), ",".join(AUGS)))
        augs = [x for x in AUGS if x in augs]
    os.makedirs(a.out_dir, exist_ok=True)
    split(a.case_dir, a.out_dir, a.map, augs)
    return 0


if __name__ == "__main__":
    sys.exit(main())

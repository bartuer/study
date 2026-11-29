#!/usr/bin/env python3
"""recipes/fin.py items|post -- the `fin` recipe's helper (cluster plan 160 D: legal x finance collapse-case corpora).

Replaces bin/fin_fetch.py: the case tables live in recipes/fin.cases.jsonc (case -> {files: {name.ext: url}, xbrl, ocr,
mhclg_ods, wayback, pdf_eof_retry}); purl does the HTTP (one curl, retries, resume, manifest, skip-if-unchanged).

  items   stdin = the (empty) search body; PURL_Q = "<case>" or "<case> wayback" -> JSONL {url, name, ext[, meta]}
          per file of the case.  `wayback` emits the Wayback raw copy instead (2nd pass for hosts that 403 a script).
          The case's EDGAR companyfacts JSON is an item too (name <tag>_companyfacts_raw, ext prg.json: bin2md skips it).
  post F  once per fetched file, PURL_ITEM = its item:
          - gzip body (Wayback serves some pdf gzip-encoded) -> gunzipped in place
          - .pdf that is not %PDF (an html error page) -> the Wayback raw copy; still not %PDF -> rc 1 (fail row)
          - pdf_eof_retry case: a .pdf cut short (no %%EOF trailer) -> re-download, 3 tries
          - companyfacts -> <tag>_xbrl_fy<y0>_<y1>.csv beside it (concept x fiscal year, millions)
          - ocr item -> <pdf>.ocr.txt (pdftoppm -r 200 + tesseract; the Luckin complaint uses Type 3 fonts)
          - MHCLG borrowing & investment live table (ods) -> thurrock_borrowing_investments_2010_2026.csv
Run:  purl.sh fin fin_svb /workspace/upload/fin_svb/files -n 50   (then bin/fin-check.sh /workspace/upload/fin_svb)
"""
import csv, gzip, json, os, subprocess, sys, tempfile, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
CASES = json.load(open(os.environ.get("FIN_CASES") or os.path.join(HERE, "fin.cases.jsonc")))  # FIN_CASES: tests
UA = os.environ.get("FIN_UA", "research bazhou@microsoft.com")  # SEC requires a UA with contact
WAYBACK = os.environ.get("FIN_WAYBACK", "https://web.archive.org/web/2026id_/")  # FIN_WAYBACK: tests
FACTS = os.environ.get("FIN_FACTS", "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json")  # FIN_FACTS: tests


def split(fn):
    for e in ("ocr.txt", "prg.json"):
        if fn.endswith("." + e): return fn[: -len(e) - 1], e
    stem, _, ext = fn.rpartition(".")
    return (stem, ext) if stem else (fn, "bin")


def items():
    q = os.environ.get("PURL_Q", "").split()
    if not q or q[0] not in CASES:
        sys.exit(f"fin: query = a case name ({' '.join(sorted(CASES))}), optionally + 'wayback'")
    case, c, wb = q[0], CASES[q[0]], q[1:2] == ["wayback"]
    for fn, url in c["files"].items():
        stem, ext = split(fn)
        meta = {"case": case, "direct": url}
        if fn in c.get("ocr", []): meta["ocr"] = True
        if c.get("wayback"): meta["wayback"] = True
        if c.get("pdf_eof_retry"): meta["pdf_eof_retry"] = True
        print(json.dumps({"url": WAYBACK + url if wb else url, "name": stem, "ext": ext, "meta": meta}))
    if wb: return
    if "xbrl" in c:
        x = c["xbrl"]
        print(json.dumps({"url": FACTS.format(cik=x["cik"]), "name": f"{x['tag']}_companyfacts_raw", "ext": "prg.json",
                          "meta": {"case": case, "xbrl": x}}))
    if "mhclg_ods" in c:
        print(json.dumps({"url": c["mhclg_ods"], "name": "bi_live_table", "ext": "prg.ods",
                          "meta": {"case": case, "mhclg": True}}))


def get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=300) as r:
        b = r.read()
    return gzip.decompress(b) if b[:2] == b"\x1f\x8b" else b


def xbrl_csv(f, x):
    g = json.load(open(f))["facts"]["us-gaap"]
    y0, y1 = x["years"]; years = range(y0, y1 + 1)
    name = os.path.join(os.path.dirname(f), f"{x['tag']}_xbrl_fy{y0}_{y1}.csv")
    with open(name, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["concept"] + [str(y) for y in years])
        for k in x["concepts"]:  # FY value = first <form> fact ending 12-31 of that year (full-year if it has a start)
            out = {}
            for u in g[k]["units"][x["unit"]]:
                if u.get("form") == x["form"] and u["end"][5:] == "12-31" \
                        and (not x.get("fy_start") or "start" not in u or u["start"][4:] == "-01-01"):
                    v = round(u["val"] / 1e6, x["round"]) if x["round"] else round(u["val"] / 1e6)
                    out.setdefault(u["end"][:4], v)
            w.writerow([k] + [out.get(str(y), "") for y in years])
    print(f"fin: {os.path.basename(name)} <- {os.path.basename(f)}", file=sys.stderr)


def ocr(pdf):
    out = pdf + ".ocr.txt"
    if os.path.exists(out): return
    with tempfile.TemporaryDirectory() as t:
        subprocess.run(["pdftoppm", "-r", "200", "-png", pdf, os.path.join(t, "p")], check=True)
        pages = [subprocess.run(["tesseract", os.path.join(t, p), "-"], capture_output=True, text=True, check=True).stdout
                 for p in sorted(os.listdir(t))]
    open(out, "w").write("\f".join(pages))
    print(f"fin: {os.path.basename(out)} <- OCR", file=sys.stderr)


def mhclg(ods):
    """Thurrock row (LGF code E1502) of every year-end (Q4 / annual) LA_Borrowing/LA_Investments sheet -> csv, GBP k."""
    import openpyxl
    d = os.path.dirname(ods)
    with tempfile.TemporaryDirectory() as t:
        src = os.path.join(t, "bi.ods"); os.symlink(ods, src)
        subprocess.run(["soffice", "--headless", "--convert-to", "xlsx", "--outdir", t, src], check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        wb = openpyxl.load_workbook(os.path.join(t, "bi.xlsx"), read_only=True)
        out = []
        for ws in wb.worksheets:
            ti = ws.title
            if not ti.startswith(("LA_Borrowing_", "LA_Investments_")) or ("_Q" in ti and not ti.endswith("_Q4")):
                continue
            kind, yy = ti.split("_")[1], ti.split("_")[2]
            rows = list(ws.iter_rows(values_only=True))
            hdr = next(r for r in rows if r and r[0] == "LGF code")
            row = next(r for r in rows if r and str(r[0]).strip() == "E1502")
            cols = {str(h).split("\n")[0].strip(): v for h, v in zip(hdr, row) if h and isinstance(v, (int, float))}
            fy = "20" + yy.split("-")[1]
            out.append([fy, kind, sum(cols.values()), sum(v for k, v in cols.items() if "PWLB" in k),
                        sum(v for k, v in cols.items() if "Local Authorities" in k or "Local Government" in k)])
    out.sort()
    name = os.path.join(d, "thurrock_borrowing_investments_2010_2026.csv")
    with open(name, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["march31", "kind", "total_gbp_k", "pwlb_gbp_k", "local_authority_gbp_k"])
        w.writerows(out)
    print(f"fin: {os.path.basename(name)} {len(out)} rows", file=sys.stderr)


def post(f):
    it = json.loads(os.environ.get("PURL_ITEM") or "{}"); m = it.get("meta") or {}
    b = open(f, "rb").read()
    if b[:2] == b"\x1f\x8b":
        b = gzip.decompress(b); open(f, "wb").write(b)
    if f.endswith(".pdf"):
        if b[:4] != b"%PDF" and m.get("direct"):
            b = get(WAYBACK + m["direct"]); open(f, "wb").write(b)
            print(f"fin: {os.path.basename(f)} <- Wayback (direct was not a PDF)", file=sys.stderr)
        for _ in range(3 if m.get("pdf_eof_retry") else 0):
            if b"%%EOF" in b[-2048:]: break
            b = get(it.get("url") or m["direct"]); open(f, "wb").write(b)
        if b[:4] != b"%PDF": sys.exit(f"fin: {os.path.basename(f)}: not a PDF from direct or Wayback")
        if m.get("ocr"): ocr(f)
    if m.get("xbrl"): xbrl_csv(f, m["xbrl"])
    if m.get("mhclg"): mhclg(f)


if __name__ == "__main__":
    if sys.argv[1:2] == ["items"]: items()
    elif sys.argv[1:2] == ["post"] and len(sys.argv) == 3: post(sys.argv[2])
    else: sys.exit(__doc__)

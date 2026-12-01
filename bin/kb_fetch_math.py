#!/usr/bin/env python3
"""kb_fetch_math -- plan 06 Phase C: fetch the Mathematics sources into hskb (study/kb) and write kb/math/sources.jsonl.

(Generic per-file CLI for the other subjects: bin/kb_fetch.py, plan 08 C.  This one is the Mathematics manifest: every
source of plan 06 as code, so one command re-fetches the whole set byte-identically on any box.)
    python3 bin/kb_fetch_math.py math [--only ID,ID] [--no-fetch]   # fetch what is missing, sniff kinds, rewrite sources.jsonl
    python3 bin/kb_fetch_math.py sniff FILE                         # -> pdf-digital | pdf-scan | photo | db

Idempotent: a file already under raw/<id>/ is not downloaded again; sources.jsonl is rebuilt from MANIFEST + the owner
inbox (raw/inbox/, C.3) on every run, so a re-run on another box gives the same rows (sha256 included).
Sources (measured 2026-12-01, see fix.archive/30):
  bjgk-<y>[-li|-wen]  deekur/gaokaomath (CC BY 4.0) typeset Beijing papers 2016-2025, questions only, rank 1
  bjgk-<y>-key        static-gkcx.gaokao.cn official-paper PDFs WITH answers + analysis (2023-2025 found), rank 1
  dx-bjgk-<y>[..]     DxAThing/Gaokao-Math-Problems-Compilation (CC BY-SA 4.0) LaTeX: problem + answer + solution +
                      figures per Beijing paper 2016-2025; kind db (no OCR needed), rank 1
  tb-pep{a,b}-{bx,xb}N  basic.smartedu.cn official e-textbooks (PEP A / B edition); the public bucket serves the PDF,
                      except 2 B-edition books (403) which are rebuilt from the public page images -> pdf-scan
  gkb-math, gkmm-math GAOKAO-Bench (Apache-2.0) / GAOKAO-MM (Apache-2.0) national Mathematics items, kind db, rank 5
"""
import argparse
import datetime
import hashlib
import json
import os
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KB = Path(os.environ.get("KB_DIR") or ROOT / "kb")
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36"
SE_DETAIL = "https://s-file-1.ykt.cbern.com.cn/zxx/ndrv2/resources/tch_material/details/{}.json"
DEEKUR = "https://raw.githubusercontent.com/deekur/gaokaomath/main/"
DX_REPO = "https://github.com/DxAThing/Gaokao-Math-Problems-Compilation"
DX_RAW = "https://raw.githubusercontent.com/DxAThing/Gaokao-Math-Problems-Compilation/main/"
GKB_RAW = "https://raw.githubusercontent.com/OpenLMLab/GAOKAO-Bench/main/Data/"
GKMM_RAW = "https://raw.githubusercontent.com/OpenMOSS/GAOKAO-MM/main/Data/"
PRIVATE = "personal study (hskb); "


def manifest_math():
    """-> list of source dicts (id, kind hint, rank, url, title, license, year, region, fetch)"""
    m = []
    papers = [(y, t) for y in range(2016, 2020) for t in ("li", "wen")] + [(y, "") for y in range(2020, 2026)]
    for y, t in papers:
        sfx = f"-{t}" if t else ""
        cn = {"li": "\u7406", "wen": "\u6587", "": ""}[t]          # science / liberal-arts paper name in deekur's tree
        name = f"\u666e\u901a\u9ad8\u8003/{y}/{y}\u5317\u4eac{cn}.pdf"
        m.append(dict(id=f"bjgk-{y}{sfx}", rank=1, year=y, region="beijing", file="paper.pdf",
                      title=f"Beijing gaokao Mathematics {y}" + {"li": " (science)", "wen": " (liberal arts)", "": ""}[t]
                      + " -- questions, typeset", url=DEEKUR + urllib.parse.quote(name),
                      license="CC BY 4.0 (deekur/gaokaomath)"))
        dxn = f"beijing{ {'li': '_science', 'wen': '_liberal', '': ''}[t] }"
        m.append(dict(id=f"dx-bjgk-{y}{sfx}", rank=1, year=y, region="beijing", file="paper.tex", kind="db", fetch="dx",
                      dx=f"{y}/{dxn}", title=f"Beijing gaokao Mathematics {y}{sfx} -- LaTeX problems + answers + solutions",
                      url=f"{DX_REPO}/blob/main/content/{y}/{dxn}.tex",
                      license="CC BY-SA 4.0 (DxAThing/Gaokao-Math-Problems-Compilation; upstream deekur CC BY 4.0)"))
    keys = {2023: "https://static-gkcx.gaokao.cn/upload/zhenti/20230623/1687510390_8328.pdf",
            2024: "https://static-gkcx.gaokao.cn/upload/zhenti/20240614/1718337277_1692.pdf",
            2025: "https://static-gkcx.gaokao.cn/upload/zhenti/20250612/1749718697_6797.pdf"}
    for y in range(2016, 2026):
        row = dict(id=f"bjgk-{y}-key", rank=1, year=y, region="beijing", file="paper.pdf",
                   title=f"Beijing gaokao Mathematics {y} -- official paper with answers and analysis")
        if y in keys:
            row.update(url=keys[y], license=PRIVATE + "gaokao.cn (eol) public download")
        else:
            row.update(status="unavailable", kind="pdf-digital",
                       reason=f"no direct answer-key PDF found for {y} (gaokao.suanzan.com 403, gaokzx.com TLS reset, "
                              f"wenku = viewer only); answers + solutions for {y} come from dx-bjgk-{y}*")
        m.append(row)
    se = {"pepa-bx1": "6e764703-6e5e-4ea3-9462-34652c2678ef", "pepa-bx2": "d296fc79-8d47-4b18-862c-6df49adc2ce0",
          "pepa-xb1": "d0fd2c1f-6b4f-43f0-8229-de0a53b197df", "pepa-xb2": "99c1fb5b-d1e0-4238-90b9-a573ab84bf08",
          "pepa-xb3": "ffaba6c3-497d-47b0-b91a-784f43625507", "pepb-bx1": "adb974b6-7312-4ad5-9adc-6e8d135eddbc",
          "pepb-bx2": "02011dad-8881-4a85-8476-8aeb69e6eb54", "pepb-bx3": "b1c260b8-c917-4751-b095-9863f69c8f77",
          "pepb-bx4": "350da632-7888-42fb-afc5-a022adaa28ac", "pepb-xb1": "47306eac-960e-4799-b600-1c23212779a8",
          "pepb-xb2": "89dcdee0-a094-433f-ba9f-f7a5a2dd7c24", "pepb-xb3": "92c2948c-2c0c-410b-bae0-22e9d592759b"}
    for k, uuid in se.items():
        ed, bk = k.split("-")
        m.append(dict(id=f"tb-{k}", rank=3, year=None, region="national", file="book.pdf", fetch="smartedu", uuid=uuid,
                      title=f"PEP {ed[-1].upper()} edition Mathematics, " + ("compulsory" if bk[:2] == "bx" else
                            "selective compulsory") + f" book {bk[-1]} (official e-textbook)",
                      url=f"https://basic.smartedu.cn/tchMaterial/detail?contentType=assets_document&contentId={uuid}",
                      license=PRIVATE + "MOE national smart-education platform, free public e-textbook"))
        if k in ("pepb-bx1", "pepb-bx3"):   # measured 2026-12-01: PDF object 403 on r1/r2/r3, page images 200
            m[-1]["note"] = "rebuilt from the public page images (img2pdf, lossless): the PDF object returns 403"
    gkb = ["Objective_Questions/2010-2022_Math_I_MCQs.json", "Objective_Questions/2010-2022_Math_II_MCQs.json",
           "Subjective_Questions/2010-2022_Math_I_Fill-in-the-Blank.json",
           "Subjective_Questions/2010-2022_Math_II_Fill-in-the-Blank.json",
           "Subjective_Questions/2010-2022_Math_I_Open-ended_Questions.json",
           "Subjective_Questions/2010-2022_Math_II_Open-ended_Questions.json"]
    m.append(dict(id="gkb-math", rank=5, year=None, region="national", kind="db", fetch="multi", file=Path(gkb[0]).name,
                  urls=[GKB_RAW + g for g in gkb], license_url=GKB_RAW.replace("Data/", "LICENSE"), url="https://github.com/OpenLMLab/GAOKAO-Bench",
                  title="GAOKAO-Bench national Mathematics 2010-2022 (MCQ, blank, open-ended; question/answer/analysis)",
                  license="Apache-2.0 (OpenLMLab/GAOKAO-Bench)"))
    m.append(dict(id="gkmm-math", rank=5, year=None, region="national", kind="db", fetch="gkmm",
                  file="2010-2023_Math_MCQs.json", url="https://github.com/OpenMOSS/GAOKAO-MM",
                  title="GAOKAO-MM national Mathematics MCQs with figures 2010-2023", license="Apache-2.0 (OpenMOSS/GAOKAO-MM)"))
    m.append(dict(id="wuyan-sannian", rank=4, kind="pdf-scan", status="awaiting-owner", region="beijing",
                  title="5-3 (Five Years of Gaokao, Three Years of Mock), Beijing Mathematics volumes",
                  reason="paid book, no web download (plan 06 Sources 3); owner drops the PDFs into raw/inbox/"))
    return m


def get(url, out, referer=None):
    req = urllib.request.Request(url, headers={"User-Agent": UA, **({"Referer": referer} if referer else {})})
    tmp = Path(str(out) + ".part")
    with urllib.request.urlopen(req, timeout=600) as r, open(tmp, "wb") as f:
        while chunk := r.read(1 << 20):
            f.write(chunk)
    tmp.replace(out)                      # never leave a truncated file under its final name


def sniff(path):
    """kind of one file: db (json/tex/csv), photo (image), pdf-digital (text layer) or pdf-scan (images only)"""
    p = Path(path); suf = p.suffix.lower()
    if suf in (".json", ".jsonl", ".tex", ".csv", ".tsv", ".xlsx"):
        return "db"
    if suf in (".jpg", ".jpeg", ".png", ".webp", ".heic"):
        return "photo"
    if suf == ".pdf":
        n = int((subprocess.run(["pdfinfo", str(p)], capture_output=True, text=True).stdout.split("Pages:")[-1].split() or ["0"])[0])
        lo, hi = (1, n) if n <= 12 else (max(1, n // 4), max(1, n // 4) + 10)
        txt = subprocess.run(["pdftotext", "-f", str(lo), "-l", str(hi), str(p), "-"], capture_output=True, text=True).stdout
        return "pdf-digital" if len(txt.strip()) > 200 * (hi - lo + 1) // 4 else "pdf-scan"
    return "photo"


def pdf_pages(p):
    out = subprocess.run(["pdfinfo", str(p)], capture_output=True, text=True).stdout
    return int(out.split("Pages:")[1].split()[0]) if "Pages:" in out else None


def fetch_smartedu(src, d):
    det = json.loads(urllib.request.urlopen(urllib.request.Request(SE_DETAIL.format(src["uuid"]), headers={"User-Agent": UA}),
                                            timeout=60).read())
    items = det["ti_items"]
    pdf = next(t for t in items if t["ti_format"] == "pdf")
    for s in pdf["ti_storages"]:     # the -private hosts need a login token; the same object is often public
        u = urllib.parse.quote(s.replace("-private", ""), safe=":/")
        try:
            get(u, d / "book.pdf", "https://basic.smartedu.cn/")
            if (d / "book.pdf").read_bytes()[:4] == b"%PDF":
                return "pdf"
        except Exception:
            pass
    # fallback: the public page images (transcode/image/N.jpg) -> one image PDF (lossless, img2pdf)
    fold = next(t for t in items if t["ti_format"] == "folder")
    folder = fold["ti_storages"][0].replace("-private", "")
    pages = d / "pages"; pages.mkdir(exist_ok=True); n = 0; got = 0
    while got < fold["ti_size"]:          # the folder's ti_size == sum of its page jpgs (measured): the completeness gate
        n += 1
        for _ in range(4):                # transient errors: retry; 403/404 = past the last page
            try:
                get(f"{folder}/{n}.jpg", pages / f"{n}.jpg"); break
            except urllib.error.HTTPError as e:
                if e.code in (403, 404):
                    break
            except Exception:
                pass
        if not (pages / f"{n}.jpg").exists():
            break
        got += (pages / f"{n}.jpg").stat().st_size
    if got != fold["ti_size"]:
        raise RuntimeError(f"page images incomplete: {n - 1} pages, {got} of {fold['ti_size']} bytes")
    n = len(list(pages.glob("*.jpg")))
    import img2pdf   # pip install img2pdf (lossless JPEG wrap)
    (d / "book.pdf").write_bytes(img2pdf.convert([str(pages / f"{i}.jpg") for i in range(1, n + 1)], nodate=True,
                                                   engine=img2pdf.Engine.internal))   # same sha on every box (no date, no random /ID)
    for f in pages.iterdir():
        f.unlink()
    pages.rmdir()
    return f"page images ({n}) -> pdf: the public bucket returns 403 for this PDF"


def fetch_dx(src, d):
    tree = json.loads(urllib.request.urlopen(urllib.request.Request(
        "https://api.github.com/repos/DxAThing/Gaokao-Math-Problems-Compilation/git/trees/main?recursive=1",
        headers={"User-Agent": UA}), timeout=60).read())["tree"]
    get(DX_RAW + f"content/{src['dx']}.tex", d / "paper.tex")
    for e in tree:
        for pre, sub in ((f"img/{src['dx']}/", ""), (f"img_repaint/{src['dx']}/", "repaint/")):
            if e["type"] == "blob" and e["path"].startswith(pre):
                o = d / sub / e["path"][len(pre):]; o.parent.mkdir(parents=True, exist_ok=True)
                get(DX_RAW + urllib.parse.quote(e["path"]), o)


def fetch_gkmm(src, d):
    get(GKMM_RAW + src["file"], d / src["file"])
    tree = json.loads(urllib.request.urlopen(urllib.request.Request(
        "https://api.github.com/repos/OpenMOSS/GAOKAO-MM/git/trees/main?recursive=1", headers={"User-Agent": UA}),
        timeout=60).read())["tree"]
    (d / "img").mkdir(exist_ok=True)
    for e in tree:
        if e["type"] == "blob" and e["path"].startswith("Data/2010-2023_Math_MCQs/"):
            get(GKMM_RAW + urllib.parse.quote(e["path"][5:]), d / "img" / Path(e["path"]).name)
    get(GKMM_RAW.replace("Data/", "LICENSE"), d / "LICENSE")


def fetch(src, base):
    d = base / "raw" / src["id"]; d.mkdir(parents=True, exist_ok=True)
    how = src.get("fetch", "http")
    if (d / src["file"]).exists():
        return None
    if how == "smartedu":
        return fetch_smartedu(src, d)
    if how == "dx":
        return fetch_dx(src, d)
    if how == "gkmm":
        return fetch_gkmm(src, d)
    if how == "multi":
        for u in src["urls"]:
            get(u, d / Path(u).name)
        get(src["license_url"], d / "LICENSE")
        return None
    get(src["url"], d / src["file"])
    if src["file"].endswith(".pdf") and (d / src["file"]).read_bytes()[:4] != b"%PDF":
        raise RuntimeError(f"{src['id']}: not a PDF from {src['url']}")
    return None


def row(src, base, note=None):
    keep = ("id", "title", "kind", "rank", "url", "license", "year", "region", "status", "reason")
    r = {k: src[k] for k in keep if k in src}
    if src.get("status") in ("unavailable", "awaiting-owner"):
        return r
    f = base / "raw" / src["id"] / src["file"]
    r["path"] = str(f.relative_to(base))
    r["sha256"] = hashlib.sha256(f.read_bytes()).hexdigest()
    r["kind"] = src.get("kind") or sniff(f)
    r["status"] = "fetched"
    r["pages"] = pdf_pages(f) if f.suffix == ".pdf" else None
    r["files"] = sum(1 for x in f.parent.rglob("*") if x.is_file()) - 1
    if src.get("note") or note:          # the manifest note wins, so a fetch and a --no-fetch rebuild write the same row
        r["note"] = src.get("note") or note
    return r


def inbox_rows(base):
    """C.3: every owner file in raw/inbox/ -> a row, kind by sniffing; 5-3 volumes land here"""
    rows = []
    for f in sorted((base / "raw" / "inbox").glob("*")):
        if f.is_file() and not f.name.startswith("."):
            sid = "inbox-" + "".join(c if c.isalnum() else "-" for c in f.stem.lower()).strip("-")[:48]
            sid = sid if sid != "inbox-" else "inbox-" + hashlib.sha256(f.name.encode()).hexdigest()[:8]
            rows.append(dict(id=sid, kind=sniff(f), rank=4, path=str(f.relative_to(base)), status="fetched",
                             sha256=hashlib.sha256(f.read_bytes()).hexdigest(), title=f.name, region=None, year=None,
                             pages=pdf_pages(f) if f.suffix.lower() == ".pdf" else None,
                             license=PRIVATE + "owner-supplied"))
    return rows


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd"); ap.add_argument("arg", nargs="?")
    ap.add_argument("--only"); ap.add_argument("--no-fetch", action="store_true")
    a = ap.parse_args()
    if a.cmd == "sniff":
        print(sniff(a.arg)); return 0
    if a.cmd != "math":
        print("only 'math' has a manifest (plans 07-11 add theirs)", file=sys.stderr); return 2
    base = KB / "math"; only = set(a.only.split(",")) if a.only else None
    rows, bad = [], 0
    for src in manifest_math():
        note = None
        if src.get("status") not in ("unavailable", "awaiting-owner") and not a.no_fetch and (not only or src["id"] in only):
            try:
                note = fetch(src, base)
            except Exception as e:      # a dead URL is recorded, never silently skipped
                src = dict(src, status="unavailable", reason=f"fetch failed {datetime.date.today()}: {str(e)[:160]}")
                bad += 1
        if src.get("status") not in ("unavailable", "awaiting-owner") and not (base / "raw" / src["id"] / src["file"]).exists():
            src = dict(src, status="unavailable", reason="not fetched on this box (run without --no-fetch)")
        rows.append(row(src, base, note))
    rows += inbox_rows(base)
    (base / "raw" / "inbox").mkdir(parents=True, exist_ok=True)
    with (base / "sources.jsonl").open("w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    st = {}
    for r in rows:
        st[r["status"]] = st.get(r["status"], 0) + 1
    print(f"math sources: {len(rows)} rows {st}; fetch errors {bad}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

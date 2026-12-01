#!/usr/bin/env python3
"""kb_fetch_english -- plan 11 Phase C: fetch the English sources into hskb (study/kb) and write kb/english/sources.jsonl.

    /tmp/tts-venv/bin/python bin/kb_fetch_english.py [--only ID,ID] [--no-fetch]
    python3 bin/kb.py check english --sources            # the Phase C gate

Idempotent: a file already under raw/<id>/ is not downloaded again; sources.jsonl is rebuilt from MANIFEST + the owner
inbox (raw/inbox/, C.3) on every run, so a re-run on another box gives the same rows (sha256 included).
Needs: pdfinfo/pdftotext (poppler), img2pdf + PIL (/tmp/tts-venv) for image pages, soffice for
the one .docx paper.  Sources were measured on 2026-12-01 (fix.archive/31):
  bjgk-<y>       Beijing gaokao English paper <y>, rank 1.  Where the same file carries the answer key the title says so;
                 otherwise a separate bjgk-<y>-key row (rank 1) holds it.
  tb-{pep,bnu}-* basic.smartedu.cn official e-textbooks, PEP and BNU (beishida) editions, the two Beijing editions.
  gkb-english    GAOKAO-Bench national English (Apache-2.0), kind db, rank 5.
"""
import argparse
import hashlib
import io
import json
import os
import subprocess
import sys
import urllib.parse
import urllib.error
import urllib.request
import shutil
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KB = Path(os.environ.get("KB_DIR") or ROOT / "kb")
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36"
SE_DETAIL = "https://s-file-1.ykt.cbern.com.cn/zxx/ndrv2/resources/tch_material/details/{}.json"
GKB_RAW = "https://raw.githubusercontent.com/OpenLMLab/GAOKAO-Bench/main/Data/"
PRIVATE = "personal study (hskb); "
EOL = "https://img.eol.cn/e_images/gk/"
GKCX = "https://static-gkcx.gaokao.cn/upload/zhenti/"


def manifest():
    """-> list of source dicts (id, rank, url, title, license, year, region, file, fetch, ...)"""
    m = []

    def paper(y, url, lic, key_inside, fetch="http", **kw):
        t = f"Beijing gaokao English {y} -- paper" + (" with answer key" if key_inside else "")
        m.append(dict(id=f"bjgk-{y}", rank=1, year=y, region="beijing", file="paper.pdf", fetch=fetch, url=url,
                      title=t, license=PRIVATE + lic, **kw))

    def key(y, url, lic, fetch="http", **kw):
        m.append(dict(id=f"bjgk-{y}-key", rank=1, year=y, region="beijing", file=kw.pop("file", "key.pdf"), fetch=fetch,
                      url=url, title=f"Beijing gaokao English {y} -- official answer key", license=PRIVATE + lic, **kw))

    # 2016-2019: 150 pts, 120 min, listening inside the paper; 2020: 120 pts; 2021+: 100 pts written (listening separate)
    paper(2016, "http://file.xdf.cn/uploads/160608/714_160608200111oWylLziuSnoonVIF.pdf", "xdf.cn public download", False)
    key(2016, "https://cs.xdf.cn/gk/bkztyy/201812/288491489.html", "xdf.cn public page (key as HTML text)",
        file="key.html", kind="db", note="no PDF key found; the answer key is the text of this page (saved as HTML)")
    paper(2017, "https://gkb-cms.oss-cn-beijing.aliyuncs.com/attachs/ohr/2017/06/08/214604_5939551cc18a6.pdf",
          "gaokaobang public download", False)
    key(2017, "https://gkb-cms.oss-cn-beijing.aliyuncs.com/attachs/ohr/2017/06/08/200721_59393df968d55.pdf",
        "gaokaobang public download (key + analysis)")
    paper(2018, "https://gaokao.eol.cn/bei_jing/dongtai/201806/W020220527579762531634.doc", "gaokao.eol.cn public download",
          True, fetch="docx", note="eol serves a .docx (named .doc); converted to PDF with LibreOffice, text layer kept")
    paper(2019, "http://zyksw.oss-cn-chengdu.aliyuncs.com/resources/attachment/20200515/"
          "7e2d61c2-f25c-4a80-8e92-3d1949df3830.pdf", "zyksw.cn public download", True,
          referer="http://www.zyksw.cn/1591/article")
    paper(2020, "http://file.xdf.cn/uploads/201107/1458_201107130400c6IjNBgs4gxmU9wV.pdf", "xdf.cn public download", True)
    paper(2021, GKCX + "20230307/1678175390_4180.pdf", "gaokao.cn (eol) public download", False)
    key(2021, EOL + "2020/2021sj/bj/yyd01.png", "gaokao.eol.cn public page images", fetch="images",
        pages=[EOL + "2020/2021sj/bj/yyd0%d.png" % i for i in (1, 2)],
        note="2 key page images (gaokao.eol.cn) -> one PDF (img2pdf, lossless)")
    paper(2022, "https://cdn.gaokzx.com/zixunzhan/202403/99172bcf-23ed-4e09-87a9-ff263769e4f5.pdf",
          "gaokzx.com public download", True)
    paper(2023, GKCX + "20230913/1694587694_1558.pdf", "gaokao.cn (eol) public download", True)
    paper(2024, EOL + "2024/2024st/bj/yy01.png", "gaokao.eol.cn public page images", True, fetch="images",
          pages=[EOL + "2024/2024st/bj/yy%02d.png" % i for i in range(1, 13)],
          note="12 page images (gaokao.eol.cn, paper + key) -> one PDF (img2pdf, lossless); no PDF found for 2024")
    paper(2025, GKCX + "20250617/1750158063_6102.pdf", "gaokao.cn (eol) public download", True)
    m.append(dict(id="bj-tingshuo", rank=1, kind="pdf-digital", status="unavailable", region="beijing",
                  title="Beijing English listening/speaking computer-based test (tingshuo jikao), 2021-2025",
                  reason="taken separately on computer; the authority publishes no papers or audio (measured 2026-12-01: "
                         "web search finds only practice material, no official item)"))
    # e-textbooks: smartedu catalogue (tch_material part_100..103), measured 2026-12-01
    books = {"pep": ("PEP", {"bx1": "8e62f140-1990-411e-8831-59a69bb53c1d", "bx2": "144425f4-87a0-4a3a-82b7-ea7be112856c",
                             "bx3": "bf54b36f-4c75-4c91-8b9c-53ce15e4f903", "xb1": "ec1adf40-7bf0-48a4-9902-89162f59277d",
                             "xb2": "0d537335-d02c-4774-85e2-7554c86fea7e", "xb3": "671e59b0-608f-49c6-8f23-e076decf27e2",
                             "xb4": "5f0829b2-fc05-479b-a51e-47f871598eba"}),
             "bnu": ("BNU (beishida)", {"bx1": "e37af837-2671-4018-af45-c82356546822",
                                        "bx2": "f8c5c17e-8444-4b76-ba3a-5d6a9fce30e1",
                                        "bx3": "1e2e7507-0db6-4505-af12-87baac887bc1",
                                        "xb1": "f875a73c-bc44-4759-914c-6ee190f37360",
                                        "xb2": "1cf7d948-dffd-4707-bef6-d044c63797ee",
                                        "xb3": "e6a806b5-71b8-41f3-9ea6-ac31d07b23bd",
                                        "xb4": "c8ffa10a-2847-477b-9cbb-31b1cac42a20"})}
    for ed, (name, bks) in books.items():
        for bk, uuid in bks.items():
            m.append(dict(id=f"tb-{ed}-{bk}", rank=3, year=None, region="national", file="book.pdf", fetch="smartedu",
                          uuid=uuid, title=f"{name} edition English, " + ("compulsory" if bk[:2] == "bx" else
                                                                         "selective compulsory") + f" book {bk[-1]} (official e-textbook)",
                          url=f"https://basic.smartedu.cn/tchMaterial/detail?contentType=assets_document&contentId={uuid}",
                          license=PRIVATE + "MOE national smart-education platform, free public e-textbook"))
            if ed == "bnu" and bk[:2] == "xb":   # measured 2026-12-01: PDF object 403 on r1/r2/r3, page images 200
                m[-1]["note"] = "rebuilt from the public page images (img2pdf, lossless): the PDF object returns 403"
    gkb = ["Objective_Questions/2010-2013_English_MCQs.json", "Objective_Questions/2010-2022_English_Fill_in_Blanks.json",
           "Objective_Questions/2010-2022_English_Reading_Comp.json", "Objective_Questions/2012-2022_English_Cloze_Test.json",
           "Subjective_Questions/2012-2022_English_Language_Error_Correction.json",
           "Subjective_Questions/2014-2022_English_Language_Cloze_Passage.json"]
    m.append(dict(id="gkb-english", rank=5, year=None, region="national", kind="db", fetch="multi", file=Path(gkb[0]).name,
                  urls=[GKB_RAW + g for g in gkb], url="https://github.com/OpenLMLab/GAOKAO-Bench",
                  title="GAOKAO-Bench national English 2010-2022 (MCQ, blanks, reading, cloze, error correction)",
                  license="Apache-2.0 (OpenLMLab/GAOKAO-Bench)"))
    m.append(dict(id="gkmm-english", rank=5, kind="db", status="unavailable", region="national",
                  url="https://github.com/OpenMOSS/GAOKAO-MM", title="GAOKAO-MM national English",
                  reason="GAOKAO-MM has no English subset (repo tree measured 2026-12-01: 0 English paths)"))
    m.append(dict(id="wuyan-sannian", rank=4, kind="pdf-scan", status="awaiting-owner", region="beijing",
                  title="5-3 (Five Years of Gaokao, Three Years of Mock), Beijing English volumes",
                  reason="paid book, no web download (plan 11 Sources 3); owner drops the PDFs into raw/inbox/"))
    return m


def get(url, out, referer=None, tries=3):
    req = urllib.request.Request(urllib.parse.quote(url, safe=":/?&=%"),
                                 headers={"User-Agent": UA, **({"Referer": referer} if referer else {})})
    for i in range(tries):              # measured: file.xdf.cn answers 500 now and then, 200 on retry
        try:
            with urllib.request.urlopen(req, timeout=600) as r, open(out, "wb") as f:
                while chunk := r.read(1 << 20):
                    f.write(chunk)
            return
        except urllib.error.HTTPError as e:
            if e.code < 500 or i == tries - 1:
                raise
            time.sleep(5 * (i + 1))
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            if i == tries - 1:
                raise
            time.sleep(5 * (i + 1))


def pdf_pages(p):
    out = subprocess.run(["pdfinfo", str(p)], capture_output=True, text=True).stdout
    return int(out.split("Pages:")[1].split()[0]) if "Pages:" in out else None


def sniff(path):
    """kind of one file: db (json/tex/html/csv), photo (image), pdf-digital (text layer) or pdf-scan (images only)"""
    p = Path(path); suf = p.suffix.lower()
    if suf in (".json", ".jsonl", ".tex", ".csv", ".tsv", ".xlsx", ".html", ".txt"):
        return "db"
    if suf in (".jpg", ".jpeg", ".png", ".webp", ".heic"):
        return "photo"
    if suf == ".pdf":
        n = pdf_pages(p) or 0
        lo, hi = (1, n) if n <= 12 else (max(1, n // 4), max(1, n // 4) + 10)
        txt = subprocess.run(["pdftotext", "-f", str(lo), "-l", str(hi), str(p), "-"], capture_output=True, text=True).stdout
        return "pdf-digital" if len(txt.strip()) > 200 * (hi - lo + 1) // 4 else "pdf-scan"
    return "photo"


def img_pdf(pages):
    """image bytes/paths -> PDF bytes, reproducible: no creation date, internal engine (same sha on every box)"""
    import img2pdf
    return img2pdf.convert(pages, nodate=True, engine=img2pdf.Engine.internal)


def images_to_pdf(urls, out):
    from PIL import Image
    pages = []
    for u in urls:
        b = io.BytesIO(); get(u, "/tmp/.kbimg"); im = Image.open("/tmp/.kbimg"); im.load()
        if im.mode in ("RGBA", "LA", "P"):   # img2pdf refuses alpha; flatten on white (lossless for the visible page)
            im = im.convert("RGBA"); bg = Image.new("RGB", im.size, "white"); bg.paste(im, mask=im.split()[3]); im = bg
            im.save(b, "PNG"); pages.append(b.getvalue())
        else:
            pages.append(Path("/tmp/.kbimg").read_bytes())
    Path(out).write_bytes(img_pdf(pages))


def fetch_smartedu(src, d):
    det = json.loads(urllib.request.urlopen(urllib.request.Request(SE_DETAIL.format(src["uuid"]), headers={"User-Agent": UA}),
                                            timeout=60).read())
    pdf = next(t for t in det["ti_items"] if t["ti_format"] == "pdf")
    for s in pdf["ti_storages"]:     # the -private hosts need a login token; the same object is public without -private
        try:
            get(s.replace("-private", ""), d / "book.pdf", "https://basic.smartedu.cn/")
            if (d / "book.pdf").read_bytes()[:4] == b"%PDF":
                return
        except Exception:
            pass
    # fallback: the public page images (transcode/image/N.jpg) -> one image PDF (lossless, img2pdf)
    folder = next(t for t in det["ti_items"] if t["ti_format"] == "folder")["ti_storages"][0].replace("-private", "")
    pages = d / "pages"; pages.mkdir(exist_ok=True); n = 0
    while True:
        try:
            get(f"{folder}/{n + 1}.jpg", pages / f"{n + 1}.jpg", tries=4)
            n += 1
        except urllib.error.HTTPError as e:
            if e.code in (403, 404):     # past the last page (measured: 403 after the last N.jpg)
                break
            raise
    if not n:
        raise RuntimeError(f"{src['id']}: no public PDF and no page images")
    (d / "book.pdf").write_bytes(img_pdf([str(pages / f"{i}.jpg") for i in range(1, n + 1)]))
    shutil.rmtree(pages)


def fetch(src, base):
    d = base / "raw" / src["id"]; d.mkdir(parents=True, exist_ok=True)
    out = d / src["file"]; how = src.get("fetch", "http")
    if out.exists():
        return
    if how == "smartedu":
        return fetch_smartedu(src, d)
    if how == "multi":
        for u in src["urls"]:
            get(u, d / Path(u).name)
        return
    if how == "images":
        return images_to_pdf(src["pages"], out)
    if how == "docx":
        tmp = Path("/tmp/kbdocx") / src["id"]; tmp.mkdir(parents=True, exist_ok=True)
        get(src["url"], tmp / "paper.docx")
        subprocess.run(["soffice", "--headless", "--convert-to", "pdf", "--outdir", str(tmp), str(tmp / "paper.docx")],
                       check=True, capture_output=True)
        shutil.move(str(tmp / "paper.pdf"), str(out))
        return
    get(src["url"], out, src.get("referer"))
    if out.suffix == ".pdf" and out.read_bytes()[:4] != b"%PDF":
        out.unlink()
        raise RuntimeError(f"{src['id']}: not a PDF from {src['url']}")


def row(src, base):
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
    if src.get("note"):
        r["note"] = src["note"]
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
    ap.add_argument("--only"); ap.add_argument("--no-fetch", action="store_true")
    a = ap.parse_args()
    base = KB / "english"; only = set(a.only.split(",")) if a.only else None
    rows, bad = [], 0
    for src in manifest():
        live = src.get("status") not in ("unavailable", "awaiting-owner")
        if live and not a.no_fetch and (not only or src["id"] in only):
            try:
                fetch(src, base)
            except Exception as e:      # a dead URL is recorded, never silently skipped
                src = dict(src, status="unavailable", reason=f"fetch failed: {str(e)[:160]}")
                bad += 1
                print(f"FAIL {src['id']}: {e}", file=sys.stderr)
        if src.get("status") not in ("unavailable", "awaiting-owner") and not (base / "raw" / src["id"] / src["file"]).exists():
            src = dict(src, status="unavailable", reason="not fetched on this box (run without --no-fetch)")
        if src.get("status") == "unavailable" and "kind" not in src:
            src["kind"] = "pdf-digital"
        rows.append(row(src, base))
    (base / "raw" / "inbox").mkdir(parents=True, exist_ok=True)
    (base / "raw" / "inbox" / ".gitkeep").touch()
    rows += inbox_rows(base)
    with (base / "sources.jsonl").open("w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    st, kinds = {}, {}
    for r in rows:
        st[r["status"]] = st.get(r["status"], 0) + 1
        kinds[r["kind"]] = kinds.get(r["kind"], 0) + 1
    print(f"english sources: {len(rows)} rows {st} kinds {kinds}; fetch errors {bad}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

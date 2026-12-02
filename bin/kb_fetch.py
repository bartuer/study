#!/usr/bin/env python3
"""kb_fetch -- Phase C of plans 06-11: fetch source documents into kb/<subject>/raw/<id>/ (git-lfs) and write one
kb/<subject>/sources.jsonl row each (sha256, path, pages, license note, status, or a reason when unavailable).

    python3 bin/kb_fetch.py textbooks <subject> <edition-tag>... [--prefix tb-pep]   # smartedu e-textbooks
    python3 bin/kb_fetch.py file <subject> <id> <local-file-or-url> --title T --rank N --kind K [--year Y]
                                [--region R] [--url URL] [--license L] [--note N] [--name paper.pdf]
    python3 bin/kb_fetch.py none <subject> <id> --title T --rank N --kind K --reason WHY [--status unavailable]
    python3 bin/kb_fetch.py inbox <subject>                  # register every file in raw/inbox/ by sniffing

smartedu (basic.smartedu.cn, MOE national platform, free public e-textbooks): the catalog is
s-file-{1,2}.ykt.cbern.com.cn/zxx/ndrs/resources/tch_material/part_*.json (listed in .../version/data_version.json);
each entry's ti_items has the pdf on r1-ndr-private (401 without login) -- MEASURED 2026-12-01 the same path on the
public r1-ndr host serves it (206 %PDF).  Edition = the tag_list name (PEP = "ren jiao ban", Lu-ke = "lu ke ban", as the CLI args in Chinese).
Rows are upserted by id, so a re-run is idempotent.  Chinese only appears in data (titles from the catalog).
"""
import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KB = ROOT / "kb"
UA = {"User-Agent": "Mozilla/5.0"}
CAT = "https://s-file-1.ykt.cbern.com.cn/zxx/ndrs/resources/tch_material/version/data_version.json"
SUBJECT_ZH = {"math": "数学", "physics": "物理", "chemtry": "化学", "biology": "生物学", "chinese": "语文", "english": "英语"}
DETAIL = "https://s-file-2.ykt.cbern.com.cn/zxx/ndrv2/resources/tch_material/details/{}.json"   # catalog rows lack the pdf
TB_LICENSE = "personal study (hskb); MOE national smart-education platform, free public e-textbook"


def get(url, timeout=120):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return r.read()


def download(url, dest, tries=4):
    for i in range(tries):
        try:
            subprocess.run(["curl", "-sSL", "-m", "600", "-A", UA["User-Agent"], "-o", str(dest), url], check=True)
            if dest.read_bytes()[:4] == b"%PDF" or dest.suffix != ".pdf":
                return
        except subprocess.CalledProcessError:
            pass
    raise SystemExit(f"download failed: {url}")


def pdf_pages(p):
    try:
        out = subprocess.run(["pdfinfo", str(p)], capture_output=True, text=True).stdout
        return int(next(l.split()[-1] for l in out.splitlines() if l.startswith("Pages:")))
    except Exception:
        return None


def has_text(p, pages=3):
    out = subprocess.run(["pdftotext", "-l", str(pages), str(p), "-"], capture_output=True, text=True).stdout
    return len("".join(out.split())) > 200 * min(pages, pdf_pages(p) or 1)


def upsert(subject, row):
    f = KB / subject / "sources.jsonl"
    rows = [json.loads(l) for l in f.read_text(encoding="utf-8").splitlines() if l.strip()] if f.exists() else []
    rows = [r for r in rows if r["id"] != row["id"]] + [row]
    f.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")


def add_file(subject, sid, src, name=None, **meta):
    d = KB / subject / "raw" / sid
    d.mkdir(parents=True, exist_ok=True)
    name = name or ("paper.pdf" if str(src).lower().endswith(".pdf") or str(src).startswith("http") else Path(src).name)
    dest = d / name
    if str(src).startswith("http"):
        download(src, dest)
    elif Path(src).resolve() != dest.resolve():
        shutil.copy(src, dest)
    sha = hashlib.sha256(dest.read_bytes()).hexdigest()
    row = {"id": sid, **{k: v for k, v in meta.items() if v is not None}, "path": f"raw/{sid}/{name}", "sha256": sha,
           "status": "fetched", "pages": pdf_pages(dest) if dest.suffix == ".pdf" else None,
           "files": len([x for x in d.iterdir() if x.name != name])}
    upsert(subject, row)
    print(f"{sid}: {row['pages']} pages, {dest.stat().st_size} bytes, sha {sha[:12]}")
    return row


def head_ok(url):
    r = subprocess.run(["curl", "-sS", "-m", "30", "-r", "0-3", "-o", "-", url], capture_output=True)
    return r.stdout[:4] == b"%PDF"


def pages_to_pdf(folder):
    """page images 1.jpg..N.jpg (stop at the first non-200) -> one pdf with the jpegs embedded as-is (img2pdf)"""
    tmp = Path(tempfile.mkdtemp(prefix="kbpages."))
    i = 1
    while True:
        f = tmp / f"{i:04d}.jpg"
        r = subprocess.run(["curl", "-sS", "-m", "120", "--retry", "3", "-o", str(f), "-w", "%{http_code}",
                            f"{folder}/{i}.jpg"], capture_output=True, text=True)
        if r.stdout != "200" or f.read_bytes()[:2] != b"\xff\xd8":
            f.unlink(missing_ok=True); break
        i += 1
    if i == 1:
        raise SystemExit(f"no page images under {folder}")
    out = tmp / "book.pdf"
    py = next((p for p in ("/tmp/tts-venv/bin/python", "/tmp/kbvenv/bin/python") if Path(p).exists()), sys.executable)   # img2pdf
    subprocess.run([py, "-c", "import img2pdf,sys,glob; open(sys.argv[1],'wb').write(img2pdf.convert(sorted(glob.glob(sys.argv[2]))))",
                    str(out), str(tmp / "*.jpg")], check=True)
    return str(out)


def catalog():
    v = json.loads(get(CAT))
    rows = []
    for u in v["urls"].split(","):
        rows += json.loads(get(u))
    return rows


def textbooks(subject, editions, prefix):
    zh = SUBJECT_ZH[subject]
    books = [r for r in catalog() if "高中" in (r.get("title") or "") and zh in (r.get("title") or "")]
    n = 0
    for ed_i, ed in enumerate(editions):
        # "*" = every book of the subject: the national unified Chinese edition (tongbian) carries no publisher tag
        mine = books if ed == "*" else [r for r in books if ed in [t.get("tag_name") for t in r.get("tag_list", [])]]
        for r in sorted(mine, key=lambda r: r["title"]):
            pdf = [i for i in r.get("ti_items", []) if i.get("ti_format") == "pdf"] or \
                  [i for i in json.loads(get(DETAIL.format(r["id"]))).get("ti_items", []) if i.get("ti_format") == "pdf"]
            t = r["title"]
            vol = ("bx" if "必修" in t and "选择性" not in t else "xb") + \
                  next((c for c, z in (("1", "第一册"), ("2", "第二册"), ("3", "第三册"), ("1", "必修1"), ("2", "必修2"),
                                       ("3", "必修3"), ("1", "上册"), ("2", "中册"), ("3", "下册")) if z in t), "")
            if vol == "bx3" and "中册" not in t and "选择性" not in t: vol = "bx2"   # Chinese bixiu has only upper/lower volumes: lower = book 2
            sid = f"{prefix[ed_i] if isinstance(prefix, list) else prefix}-{vol}"
            if not pdf:
                upsert(subject, {"id": sid, "title": t, "kind": "pdf-digital", "rank": 3, "region": "national",
                                 "status": "unavailable", "reason": f"smartedu entry {r['id']} has no pdf item"})
                continue
            url = pdf[0]["ti_storages"][0].replace("-private.", ".")
            kind, note = "pdf-digital", None
            if not head_ok(url):   # MEASURED: Lu-ke pdfs are 403 on the public host, their page images are 200
                det = json.loads(get(DETAIL.format(r["id"])))
                folder = [i for i in det["ti_items"] if i.get("ti_format") == "folder"][0]["ti_storages"][0]
                url = pages_to_pdf(folder.replace("-private.", "."))
                kind, note = "pdf-scan", "assembled from the platform's page images (the pdf item is login-only)"
            add_file(subject, sid, url, name="book.pdf", title=f"{ed} {t} (official e-textbook)", kind=kind, note=note,
                     rank=3, year=None, region="national", license=TB_LICENSE,
                     url=f"https://basic.smartedu.cn/tchMaterial/detail?contentType=assets_document&contentId={r['id']}")
            n += 1
    print(f"{n} textbooks")


def inbox(subject):
    d = KB / subject / "raw" / "inbox"
    d.mkdir(parents=True, exist_ok=True)
    files = [f for f in sorted(d.iterdir()) if f.is_file() and not f.name.startswith(".")]
    for f in files:
        kind = "photo" if f.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp", ".heic") else \
               ("pdf-digital" if f.suffix.lower() == ".pdf" and has_text(f) else "pdf-scan")
        sid = "inbox-" + "".join(c if c.isascii() and c.isalnum() else "-" for c in f.stem.lower()).strip("-")[:40] \
              + "-" + hashlib.sha256(f.name.encode()).hexdigest()[:6]
        sha = hashlib.sha256(f.read_bytes()).hexdigest()
        upsert(subject, {"id": sid, "title": f.name, "kind": kind, "rank": 4, "region": "beijing",
                         "path": f"raw/inbox/{f.name}", "sha256": sha, "status": "fetched",
                         "pages": pdf_pages(f) if f.suffix.lower() == ".pdf" else None, "license": "owner-supplied"})
        print(f"{sid}: {kind}")
    if not files:
        print("inbox empty")
    return len(files)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["textbooks", "file", "none", "inbox"])
    ap.add_argument("subject")
    ap.add_argument("args", nargs="*")
    for k in ("title", "kind", "license", "url", "region", "note", "name", "reason", "prefix"):
        ap.add_argument(f"--{k}")
    ap.add_argument("--rank", type=int); ap.add_argument("--year", type=int)
    ap.add_argument("--status", default="unavailable")
    a = ap.parse_args()
    if a.cmd == "textbooks":
        pre = a.prefix.split(",") if a.prefix else [f"tb-{i}" for i in range(len(a.args))]
        textbooks(a.subject, a.args, pre if len(pre) > 1 else pre[0])
    elif a.cmd == "file":
        add_file(a.subject, a.args[0], a.args[1], name=a.name, title=a.title, kind=a.kind, rank=a.rank, year=a.year,
                 region=a.region, url=a.url or (a.args[1] if a.args[1].startswith("http") else None), license=a.license,
                 note=a.note)
    elif a.cmd == "none":
        upsert(a.subject, {k: v for k, v in {"id": a.args[0], "title": a.title, "kind": a.kind, "rank": a.rank,
                                             "year": a.year, "region": a.region, "url": a.url, "status": a.status,
                                             "reason": a.reason}.items() if v is not None})
    else:
        inbox(a.subject)

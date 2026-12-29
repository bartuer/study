#!/usr/bin/env python3
"""kb_fetch_mock -- plan 06 Phase M.1: Beijing district mock papers (Haidian / Xicheng, yimo / ermo, 2016-2025).
    python3 bin/kb_fetch_mock.py math MANIFEST.jsonl [--round ermo|yimo]   # fetch free PDFs, upsert sources.jsonl rows

MANIFEST: one JSON line per paper (from a web search; no URL is guessed):
  {"district": "haidian|xicheng|chaoyang|dongcheng", "round": "yimo|ermo|qimo", "year": 2024, "track": "li|wen|unified",
   "url": "<direct free PDF url> | null", "has_answers": true|false|null, "kind": "paper|key",
   "gate": "paid:<site>|login:<site>" (when only a paid / login copy exists), "page": "<that page url>",
   "evidence": "<how it was found>"}
Rows written: id <hd|xc|cy|dc>-<ym|em|qm>-<year>[-li|-wen][-key], rank 4 (published mock, plan 06 Phase M :decision:),
status fetched (path raw/<id>/paper.pdf, sha256, pages, kind pdf-digital|pdf-scan by text layer) or unavailable with
reason ("paid:<site> <page>", "login:<site> <page>", "not found: <evidence>", "download failed: <http error>").
Owner 2026-12-02T14:24Z: never pay or sign up; a gated paper is a row with the gate in its reason.
Dedupe (C.1-C.3): a url or sha256 already in sources.jsonl is not added twice.  Idempotent.
"""
import hashlib
import json
import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KB = ROOT / "kb"
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36"
D = {"haidian": ("hd", "Haidian"), "xicheng": ("xc", "Xicheng"), "chaoyang": ("cy", "Chaoyang"), "dongcheng": ("dc", "Dongcheng")}
R = {"yimo": ("ym", "first mock"), "ermo": ("em", "second mock"), "qimo": ("qm", "first-semester final")}


def sid(p):
    t = p.get("track") or "unified"
    return f"{D[p['district']][0]}-{R[p['round']][0]}-{p['year']}" + ("" if t == "unified" else f"-{t}") + \
        ("-key" if p.get("kind") == "key" else "")


def sniff(pdf):
    txt = subprocess.run(["pdftotext", "-l", "3", str(pdf), "-"], capture_output=True, text=True).stdout
    return "pdf-digital" if len("".join(txt.split())) > 300 else "pdf-scan"


def pages(pdf):
    out = subprocess.run(["pdfinfo", str(pdf)], capture_output=True, text=True).stdout
    return next((int(l.split()[-1]) for l in out.splitlines() if l.startswith("Pages:")), None)


def fetch(url, dst):
    try:
        rq = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(rq, timeout=120) as r:
            data = r.read()
    except Exception:   # noqa: BLE001 -- MEASURED 12-02: bj.xdf.cn TLS handshake times out in urllib, curl gets 200
        data = subprocess.run(["curl", "-sSfL", "-m", "180", "-A", UA, url], capture_output=True).stdout
        if not data:
            raise
    if not data.startswith(b"%PDF"):
        raise ValueError(f"not a PDF ({len(data)} bytes)")
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_bytes(data)
    return hashlib.sha256(data).hexdigest()


def main(subject, manifest, rnd=None):
    sf = KB / subject / "sources.jsonl"
    rows = [json.loads(l) for l in sf.read_text().splitlines() if l.strip()]
    by = {r["id"]: r for r in rows}
    urls = {r.get("url") for r in rows if r.get("url")}
    shas = {r.get("sha256"): r["id"] for r in rows if r.get("sha256")}
    man = [json.loads(l) for l in Path(manifest).read_text().splitlines() if l.strip()]
    if rnd:
        man = [p for p in man if p["round"] == rnd]
    stat = {"fetched": 0, "unavailable": 0, "gated": 0}
    for p in man:
        i = sid(p)
        dn, rn = D[p["district"]][1], R[p["round"]][1]
        tr = {"li": " (science)", "wen": " (liberal arts)"}.get(p.get("track"), "")
        row = {"id": i, "title": f"Beijing {dn} grade-12 {rn} Mathematics {p['year']}{tr} -- "
               + ("answer key" if p.get("kind") == "key" else "paper" + (" with answers" if p.get("has_answers") else "")),
               "rank": 4, "year": p["year"], "region": "beijing", "url": p.get("url")}
        old = by.get(i)
        if old and old.get("status") == "fetched" and (KB / subject / old["path"]).exists():
            stat["fetched"] += 1
            continue
        if p.get("url") and p["url"] in urls and not old:
            continue                                            # dedupe by url (another id already holds it)
        reason = None
        if p.get("url"):
            dst = KB / subject / "raw" / i / "paper.pdf"
            try:
                sha = fetch(p["url"], dst)
                if sha in shas and shas[sha] != i:
                    dst.unlink(); reason = f"duplicate of {shas[sha]} (same sha256)"
                else:
                    row.update(kind=sniff(dst), path=str(dst.relative_to(KB / subject)), sha256=sha, pages=pages(dst),
                               status="fetched", license="published district mock paper, free public download; personal study (hskb)",
                               note=p.get("evidence"))
                    shas[sha] = i
            except Exception as e:   # noqa: BLE001 -- a failed download is a recorded row, never a crash
                reason = f"download failed: {str(e)[:120]}"
        else:
            g = p.get("gate")
            reason = f"{g} {p.get('page') or ''}".strip() if g else f"not found: {(p.get('evidence') or '')[:200]}"
        if reason:
            row.update(kind="pdf-digital", status="unavailable", reason=reason)
            stat["gated" if reason.startswith(("paid:", "login:")) else "unavailable"] += 1
        else:
            stat["fetched"] += 1
        by[i] = {k: v for k, v in row.items() if v is not None}
        if p.get("url"):
            urls.add(p["url"])
    order = [r["id"] for r in rows] + [k for k in by if k not in {r["id"] for r in rows}]
    sf.write_text("".join(json.dumps(by[k], ensure_ascii=False) + "\n" for k in order), encoding="utf-8")
    print(json.dumps(stat))


if __name__ == "__main__":
    a = sys.argv[1:]
    rnd = a[a.index("--round") + 1] if "--round" in a else None
    main(a[0], a[1], rnd)

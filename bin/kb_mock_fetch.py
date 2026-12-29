#!/usr/bin/env python3
"""kb_mock_fetch -- plans 06-11 Phase M: Haidian + Xicheng first / second mock papers (yimo / ermo) 2016-2025.

    python3 bin/kb_mock_fetch.py identify URL...            # download each PDF, print what its own first page says
    python3 bin/kb_mock_fetch.py add <subject> <manifest.jsonl>   # register the verified rows (kb_fetch file / none)
    python3 bin/kb_mock_fetch.py selftest                    # header classifier on hd / xc / cy / dc headers (plan 22 A.1)

Discovery is by web search (www.gaokzx.com listing pages time out / TLS-reset; its CDN cdn.gaokzx.com serves the PDFs,
MEASURED 2026-12-02).  A URL is never trusted by its search title: `identify` downloads it and reads page 1 with
pdftotext (district, round, year, subject on the paper header, e.g. "2022 Beijing Haidian gaosan yimo, chemistry, 2022.03" (translated from Chinese)); scanned PDFs
with no text layer are reported as such and checked by eye/vision before use.  The manifest = one JSON line per
paper: {"id": "hd-ym-2022", "district": "hd|xc|cy|dc", "round": "ym|em|qm", "year": 2022, "url": ..., "key_in_paper": true}
or {"id": ..., "unavailable": "<reason>"}.  `add` registers every row through bin/kb_fetch.py (rank 4, kind sniffed),
so sources.jsonl rows, LFS paths and sha256 dedupe follow the C.1-C.3 rules.
"""
import hashlib
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = {"hd": "海淀", "xc": "西城", "cy": "朝阳", "dc": "东城"}
ROUND = {"ym": "一模", "em": "二模", "qm": "期末"}
SUBJ = {"math": "数学", "physics": "物理", "chemtry": "化学", "biology": "生物", "chinese": "语文", "english": "英语"}


def fetch(url, dest):
    r = subprocess.run(["curl", "-s", "-L", "-m", "120", "--retry", "4", "--retry-all-errors", "-A", "Mozilla/5.0", "-o",
                        str(dest), "-w", "%{http_code}", url], capture_output=True, text=True)
    return r.stdout.strip()


def page1(p):
    r = subprocess.run(["pdftotext", "-l", "2", "-layout", str(p), "-"], capture_output=True, text=True)
    return re.sub(r"\s+", " ", r.stdout)[:400]


def classify(text):
    t = text.replace(" ", "")
    d = next((k for k, v in DIST.items() if v in t[:120]), None)
    h = t[:120]
    # plan 22: Chaoyang "second-semester quality check one / two" and Dongcheng "second-semester comprehensive practice
    # (one) / (two)" (translated from Chinese) are ym / em; checked before the Haidian names (which need no digit)
    cd = re.search(r"第二学期(?:高三)?(?:质量检测|综合练习)[（(]?([一二12])[)）]?", h)
    rd = (({"一": "ym", "1": "ym", "二": "em", "2": "em"}[cd.group(1)]) if cd else
          "em" if "第二学期期末" in h else "ym" if "第二学期期中" in h else "qm" if "第一学期期末" in h
          else next((k for k, v in ROUND.items() if v in h), None))   # Haidian header names: spring midterm = ym, spring final = em, autumn final = qm
    # year = the exam's calendar year (kb convention: 2023-24 autumn final = qm-2024): prefer the printed exam date
    # "2024.1" / "2024.01" over the first year of a "2023-2024 school year" span
    y = re.search(r"(20[12]\d)\.(?:0?[1-9]|1[0-2])(?!\d)", t[:160]) or re.search(r"20[12]\d[-~—至](20[12]\d)", t[:120]) \
        or re.search(r"(20[12]\d)", t[:120])
    s = next((k for k, v in SUBJ.items() if v in t[:160]), None)
    key = bool(re.search(r"参考答案|答案及评分|评分标准|参考答案", t))
    return {"district": d, "round": rd, "year": int(y.group(1)) if y else None, "subject": s, "key_hint": key}


SELFTEST = [  # page-1 headers as printed (search snippets 2026-12-29), expected (district, round, year, subject)
    ("北京市朝阳区高三年级第二学期质量检测一 语文试卷 2025.3 (考试时间150分钟满分150分)", ("cy", "ym", 2025, "chinese")),
    ("北京市朝阳区高三年级第二学期质量检测二 数学 2024.5", ("cy", "em", 2024, "math")),
    ("北京市东城区2024-2025学年度第二学期高三综合练习（一） 语 文 2025.4 本试卷共10页", ("dc", "ym", 2025, "chinese")),
    ("北京市东城区2022-2023学年度第二学期高三综合练习（二） 英语 2023.5", ("dc", "em", 2023, "english")),
    ("北京市东城区2023-2024学年度第一学期期末统一检测 高三物理 2024.1", ("dc", "qm", 2024, "physics")),
    ("北京市朝阳区2023~2024学年度第一学期期末质量检测 高三化学 2024.1", ("cy", "qm", 2024, "chemtry")),
    ("海淀区2021-2022学年第二学期期中练习 高三生物 2022.04", ("hd", "ym", 2022, "biology")),
    ("北京市西城区2022年高三统一测试（一模） 化学 2022.4", ("xc", "ym", 2022, "chemtry")),
]


def selftest():
    bad = 0
    for text, want in SELFTEST:
        c = classify(text)
        got = (c["district"], c["round"], c["year"], c["subject"])
        ok = got == want
        bad += not ok
        print("ok " if ok else "BAD", got, "want", want, "|", text[:40])
    print(f"selftest {len(SELFTEST) - bad}/{len(SELFTEST)}")
    return bad


def identify(urls):
    tmp = Path(tempfile.mkdtemp())
    for u in urls:
        f = tmp / hashlib.sha1(u.encode()).hexdigest()[:12]
        code = fetch(u, f)
        if code != "200" or not f.exists() or f.read_bytes()[:4] != b"%PDF":
            print(json.dumps({"url": u, "http": code, "pdf": False}, ensure_ascii=False)); continue
        txt = page1(f)
        full = subprocess.run(["pdftotext", str(f), "-"], capture_output=True, text=True).stdout
        info = classify(txt)
        info.update({"url": u, "http": code, "bytes": f.stat().st_size, "sha256": hashlib.sha256(f.read_bytes()).hexdigest(),
                     "text": bool(txt.strip()), "has_key": bool(re.search(r"参考答案|答案及评分|评分参考|评分标准", full)),
                     "head": txt[:90]})
        print(json.dumps(info, ensure_ascii=False), flush=True)


def add(subject, manifest):
    zh = SUBJ[subject]
    for line in Path(manifest).read_text().splitlines():
        if not line.strip():
            continue
        m = json.loads(line)
        y = m.get("year"); d = m.get("district"); rd = m.get("round")
        title = f"{y}北京{DIST[d]}高三{ROUND[rd]} {zh}" + (" (with answer key)" if m.get("key_in_paper") else "")
        base = ["python3", str(ROOT / "bin/kb_fetch.py")]
        meta = ["--title", title, "--rank", "4", "--kind", "pdf-digital" if m.get("text", True) else "pdf-scan",
                "--year", str(y), "--region", "beijing"]
        if m.get("unavailable"):
            cmd = base + ["none", subject, m["id"]] + meta + ["--reason", m["unavailable"]]
        else:
            cmd = base + ["file", subject, m["id"], m["url"]] + meta + ["--url", m["url"], "--license",
                  "personal study (hskb); free public web copy of a district mock paper (cdn.gaokzx.com)",
                  "--name", "paper.pdf"] + (["--note", m["note"]] if m.get("note") else [])
        r = subprocess.run(cmd, capture_output=True, text=True)
        print(m["id"], "ok" if r.returncode == 0 else "FAIL " + (r.stderr or r.stdout)[-300:].strip(), flush=True)


if __name__ == "__main__":
    if sys.argv[1:2] == ["selftest"]:
        sys.exit(selftest())
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    if sys.argv[1] == "identify":
        identify(sys.argv[2:])
    elif sys.argv[1] == "add":
        add(sys.argv[2], sys.argv[3])
    else:
        sys.exit(__doc__)

#!/usr/bin/env python3
"""Syllabus version tracking: snapshot each curriculum-standard edition as text, extract requirement points with
their cognitive level, and diff editions point by point (owner Feishu 2026-12-29T07:52:34Z: the syllabus is the most
important document; track every version change, even the smallest, in the repo, and diff by key point -- know,
master and apply mean completely different exam difficulty).

    python3 bin/syllabus.py ingest --edition 2020 --subject math --pdf X.pdf --src-url U --src-sha S
    python3 bin/syllabus.py diff --old 2017 --new 2020 [--subject math]   # writes data/syllabus/diff/*.md
    python3 bin/syllabus.py levels                                        # kb knowledge levels vs the standard

Layout: data/syllabus/sources.json (edition -> url, sha256, fetched); data/syllabus/<ed>/<subject>.txt (normalised
full text, one paragraph per line -- git diff shows every textual change); data/syllabus/<ed>/<subject>.points.jsonl
(one row per requirement sentence: id, section path, text, verbs, level).
"""
import argparse, difflib, hashlib, json, re, subprocess, sys, unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "syllabus"
SUBJECTS = ["chinese", "math", "english", "physics", "chemtry", "biology"]
# level verbs of the standards, lowest to highest; "experience" = process verbs (no exam level of their own)
LEVELS = [
    ("know", "了解 知道 识别 列举 识记 记住 背诵 说出 认读".split()),
    ("understand", "理解 认识 说明 解释 阐明 阐述 概述 区分 比较 归纳 辨析 判断".split()),
    ("master", "掌握".split()),
    ("apply", "运用 应用 会用 能用 使用 解决 设计 推导 证明 计算 求解 建立 构建".split()),
]
PROCESS = "经历 体验 体会 感受 探索 探究 尝试 参与".split()
RANK = {k: i for i, (k, _) in enumerate(LEVELS)}


def norm_lines(raw):
    """pdftotext -layout output -> paragraphs: drop running heads, page numbers, glyph garbage; NFKC; unwrap"""
    out, cur = [], ""
    for ln in raw.splitlines():
        s = unicodedata.normalize("NFKC", ln).strip()
        if not s or re.fullmatch(r"[\d\s\-—]+", s):
            continue
        if re.match(r"^普通高中.{0,8}课程标准\s*[\(（]", s):
            continue
        if not re.search(r"[\u4e00-\u9fff]", s) and len(s) < 12:
            continue
        s = re.sub(r"(?<=[\u4e00-\u9fff，。、；：）（])\s+(?=[\u4e00-\u9fff，。、；：（）])", "", s)
        head = re.match(r"^(【[^】]+】|[①-⑳]|\(\d+\)|（\d+）|\d+\.|[一二三四五六七八九十]+、|主题\s*\d|模块\s*\d)", s)
        if head and cur:
            out.append(cur); cur = s
        else:
            cur += s
        if cur.endswith(("。", "：", ":", "；")) and len(cur) > 0:
            out.append(cur); cur = ""
    if cur:
        out.append(cur)
    return out


def level_of(text):
    verbs = [v for _, vs in LEVELS for v in vs if v in text]
    lv = None
    for name, vs in LEVELS:
        if any(v in text for v in vs):
            lv = name
    proc = [v for v in PROCESS if v in text]
    return verbs, lv, proc


def points(paras, subject):
    rows, path = [], []
    for p in paras:
        h = re.match(r"^(\d+\.\s*\S{1,20}|[一二三四五六七八九十]+、\S{1,20}|主题\s*\d+\S{0,20}|模块\s*\d+\S{0,20}|\(\d+\)\S{1,20})$", p)
        if h or (len(p) < 24 and not p.endswith("。")):
            depth = 0 if re.match(r"^[一二三四五六七八九十]+、", p) else 1 if re.match(r"^(\d+\.|主题|模块)", p) else 2
            path = path[:depth] + [p[:24]]
            continue
        for sent in re.split(r"(?<=。)", p):
            sent = sent.strip()
            verbs, lv, proc = level_of(sent)
            if not lv or len(sent) < 6:
                continue
            if re.search(r"ISBN|CIP|版权所有|责任编辑|印刷|定价", sent):
                continue
            sent = re.sub(r"(?<=[^A-Za-z0-9])\s+|\s+(?=[^A-Za-z0-9])", "", sent)   # PDF layout spaces carry no meaning
            key = re.sub(r"^([①-⑳]|\(\d+\)|（\d+）)", "", sent)
            rows.append({"id": f"{subject}.S.{hashlib.sha1(key.encode()).hexdigest()[:10]}", "path": " > ".join(path),
                         "text": sent, "verbs": verbs, "process": proc, "level": lv})
    return rows


def cmd_ingest(a):
    raw = subprocess.run(["pdftotext", "-layout", a.pdf, "-"], capture_output=True, text=True, check=True).stdout
    d = DATA / a.edition
    d.mkdir(parents=True, exist_ok=True)
    paras = norm_lines(raw)
    (d / f"{a.subject}.txt").write_text("\n".join(paras) + "\n")
    pts = points(paras, a.subject)
    with open(d / f"{a.subject}.points.jsonl", "w") as f:
        for r in pts:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    src = json.loads((DATA / "sources.json").read_text()) if (DATA / "sources.json").exists() else {}
    e = src.setdefault(a.edition, {"url": a.src_url, "sha256": a.src_sha, "files": {}})
    e["files"][a.subject] = {"pdf_sha256": hashlib.sha256(Path(a.pdf).read_bytes()).hexdigest(), "paragraphs": len(paras), "points": len(pts)}
    (DATA / "sources.json").write_text(json.dumps(src, ensure_ascii=False, indent=1) + "\n")
    print(a.edition, a.subject, "paragraphs", len(paras), "points", len(pts))


def load(ed, s):
    p = DATA / ed / f"{s}.points.jsonl"
    return [json.loads(l) for l in open(p)] if p.exists() else None


def cmd_diff(a):
    (DATA / "diff").mkdir(parents=True, exist_ok=True)
    summary = []
    for s in ([a.subject] if a.subject else SUBJECTS):
        old, new = load(a.old, s), load(a.new, s)
        if old is None or new is None:
            continue
        ot, nt = {r["text"]: r for r in old}, {r["text"]: r for r in new}
        same = set(ot) & set(nt)
        ro = [r for r in old if r["text"] not in same]
        rn = [r for r in new if r["text"] not in same]
        changed, used = [], set()
        for r in ro:
            best, bi = 0, None
            for i, q in enumerate(rn):
                if i in used:
                    continue
                x = difflib.SequenceMatcher(None, r["text"], q["text"]).ratio()
                if x > best:
                    best, bi = x, i
            if bi is not None and best >= 0.6:
                used.add(bi); changed.append((r, rn[bi], best))
        removed = [r for r in ro if not any(c[0] is r for c in changed)]
        added = [q for i, q in enumerate(rn) if i not in used]
        lvl = [c for c in changed if c[0]["level"] != c[1]["level"]]
        told = (DATA / a.old / f"{s}.txt").read_text().splitlines()
        tnew = (DATA / a.new / f"{s}.txt").read_text().splitlines()
        sm = difflib.SequenceMatcher(None, told, tnew, autojunk=False)
        para_changes = sum(1 for op in sm.get_opcodes() if op[0] != "equal")
        L = [f"# syllabus diff {s}: {a.old} -> {a.new}", "",
             f"points: {len(old)} -> {len(new)}; unchanged {len(same)}; reworded {len(changed)} (level changed {len(lvl)}); removed {len(removed)}; added {len(added)}; paragraph-level change blocks in full text: {para_changes}", ""]
        def sec(title, rows):
            L.append(f"## {title} ({len(rows)})"); L.append("")
            L.extend(rows or ["(none)"]); L.append("")
        sec("level changed", [f"- [{c[0]['level']} -> {c[1]['level']}] {c[1]['path']}\n  - old: {c[0]['text']}\n  - new: {c[1]['text']}" for c in lvl])
        sec("reworded, same level", [f"- [{c[1]['level']}] {c[1]['path']}\n  - old: {c[0]['text']}\n  - new: {c[1]['text']}" for c in changed if c not in lvl])
        sec("removed", [f"- [{r['level']}] {r['path']}: {r['text']}" for r in removed])
        sec("added", [f"- [{r['level']}] {r['path']}: {r['text']}" for r in added])
        (DATA / "diff" / f"{a.old}..{a.new}.{s}.md").write_text("\n".join(L) + "\n")
        summary.append((s, len(old), len(new), len(same), len(changed), len(lvl), len(removed), len(added), para_changes))
        print(s, "points", len(old), "->", len(new), "same", len(same), "reworded", len(changed), "level", len(lvl), "removed", len(removed), "added", len(added), "para-blocks", para_changes)
    return summary


def bigrams(t):
    t = re.sub(r"[^\u4e00-\u9fff]", "", t)
    return {t[i:i + 2] for i in range(len(t) - 1)}


def cmd_levels(a):
    """kb knowledge leaves vs the newest edition: best-matching requirement point by name bigrams, level agreement"""
    ed = a.edition
    for s in SUBJECTS:
        pts = load(ed, s)
        if not pts:
            continue
        kb = [json.loads(l) for l in open(Path(a.kb) / s / "knowledge.jsonl")]
        leaves = [k for k in kb if k.get("exam_level")]
        pb = [(p, bigrams(p["text"])) for p in pts]
        agree = diff = nomatch = 0
        for k in leaves:
            kbg = bigrams(k["name"])
            if not kbg:
                nomatch += 1; continue
            best = max(pb, key=lambda x: len(kbg & x[1]) / len(kbg))
            if len(kbg & best[1]) / len(kbg) < 0.6:
                nomatch += 1; continue
            if best[0]["level"] == k["exam_level"]:
                agree += 1
            else:
                diff += 1
        print(s, "kb leaves", len(leaves), "matched", agree + diff, "level agree", agree, "differ", diff, "unmatched", nomatch)


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    i = sub.add_parser("ingest"); i.add_argument("--edition", required=True); i.add_argument("--subject", required=True)
    i.add_argument("--pdf", required=True); i.add_argument("--src-url", default=""); i.add_argument("--src-sha", default="")
    d = sub.add_parser("diff"); d.add_argument("--old", required=True); d.add_argument("--new", required=True); d.add_argument("--subject")
    l = sub.add_parser("levels"); l.add_argument("--edition", default="2020"); l.add_argument("--kb", default=str(ROOT / "kb"))
    a = ap.parse_args()
    {"ingest": cmd_ingest, "diff": cmd_diff, "levels": cmd_levels}[a.cmd](a)


if __name__ == "__main__":
    main()

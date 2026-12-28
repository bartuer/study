#!/usr/bin/env python3
"""top100: at most 100 poems for poetry appreciation practice (owner Feishu 2026-12-28T10:06Z, translated: "there are too
many poems -- pick from the appreciation pool, no more than 100, the top 100").

    top100.py build   # pool = poems of the 30 famous poets (data/poets.json) that are in the canon selections
                      # (Tang Shi San Bai Shou + Song Ci San Bai Shou, chinese-poetry) -> score = popularity of the poem
                      # (median of Baidu / Google / Bing hits from the corpus rank data, within the pool only)
                      # + the poet's Beijing exam record; per-poet cap 8, Song ci cap 25 (the exam used ci once in 10 years),
                      # mix by genre tag -> data/poetry_top100.json + .tsv, poems not used by any bank passage
    top100.py report"""
import json, re, statistics, sys
from collections import Counter
from pathlib import Path

import opencc

ROOT = Path(__file__).resolve().parents[1]
CP = ROOT / "data/guwen/cp"
T2S = opencc.OpenCC("t2s").convert
sys.path.insert(0, str(ROOT / "bin"))
import poets  # noqa: E402


def key(title, text):
    return re.sub(r"\W", "", T2S(text))[:24]


def build(n=100, per_poet=8, ci_cap=25):
    fam = json.loads((ROOT / "data/poets.json").read_text(encoding="utf-8"))
    names = fam["famous"]
    exam = {r["poet"]: r["exam_beijing"] for r in fam["rows"]}
    P = poets.corpus()
    hits = {}
    for a in names:
        for t, x, h, k in P.get(a, []):
            hits[key(t, x)] = (h, k)
    pool = []
    for f, kind in ((CP / "全唐诗/唐诗三百首.json", "tang"), (CP / "宋词/宋词三百首.json", "ci")):
        for p in json.loads(f.read_text(encoding="utf-8")):
            a = poets.nm(p.get("author"))
            if a not in names:
                continue
            title = T2S(p.get("title") or p.get("rhythmic") or "")
            text = T2S("".join(p.get("paragraphs") or []))
            if kind == "ci":                                  # a ci title is only its tune: add the first line
                title = f"{title}\u00b7{re.split(r'[\uff0c\u3002\uff1f\uff01\u3001]', text)[0]}"
            h = hits.get(key(title, text), (0, kind))[0]
            tags = [T2S(t) for t in p.get("tags") or [] if t not in ("唐诗三百首", "宋词三百首")]
            pool.append({"poet": a, "title": title, "text": text, "kind": "ci" if kind == "ci" else "shi", "hits": h,
                         "tags": tags, "poet_exam": exam.get(a, 0)})
    # bank poems (already used by Beijing papers) are excluded: practice must be new to her
    used = set()
    for v in json.loads((ROOT / "data/passage_src.chinese.json").read_text(encoding="utf-8"))["passages"].values():
        if v.get("section") == "poetry":
            used.add(re.sub(r"\W", "", v.get("title") or ""))
    pool = [p for p in pool if re.sub(r"\W", "", p["title"]) not in used]
    # Tang Shi San Bai Shou lists some poems twice (as yuefu and as plain shi: Jiang Jin Jiu, Chu Sai, Song Bie ...):
    # keep one per normalised opening text
    seen, uniq = set(), []
    for q in pool:
        k = re.sub(r"\W", "", q["text"])[:16]
        if k not in seen:
            seen.add(k); uniq.append(q)
    pool = uniq
    # rank: popularity percentile within the pool + 0.05 per exam appearance of the poet
    # MEASURED 12-28: ci hits are searched by "poet + tune name" (e.g. Shui Diao Ge Tou), so ci outscore shi; rank each
    # kind against its own kind (percentile), then fill 75 shi + 25 ci.
    for kd in ("shi", "ci"):
        hs = sorted(p["hits"] for p in pool if p["kind"] == kd)
        for p in pool:
            if p["kind"] == kd:
                p["score"] = round(hs.index(p["hits"]) / max(1, len(hs) - 1) + 0.05 * p["poet_exam"], 3)
    pool.sort(key=lambda p: -p["score"])
    out, per = [], Counter()
    for kd, cap in (("shi", n - ci_cap), ("ci", ci_cap)):
        k = 0
        for p in pool:
            if p["kind"] != kd or per[p["poet"]] >= per_poet or k >= cap:
                continue
            out.append(p); per[p["poet"]] += 1; k += 1
    out.sort(key=lambda p: (p["kind"] != "shi", -p["score"]))
    for i, p in enumerate(out, 1):
        p["rank"] = i
    res = {"n": len(out), "pool": len(pool), "per_poet": per.most_common(), "shi_ci": Counter(p["kind"] for p in out),
           "tags": Counter(t for p in out for t in p["tags"]).most_common(20), "poems": out}
    (ROOT / "data/poetry_top100.json").write_text(json.dumps(res, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (ROOT / "data/poetry_top100.tsv").write_text("rank\tpoet\ttitle\tkind\ttags\tscore\n" + "".join(
        f'{p["rank"]}\t{p["poet"]}\t{p["title"]}\t{p["kind"]}\t{",".join(p["tags"][:4])}\t{p["score"]}\n' for p in out), encoding="utf-8")
    print(json.dumps({k: res[k] for k in ("n", "pool", "per_poet", "shi_ci", "tags")}, ensure_ascii=False))


if __name__ == "__main__":
    if (sys.argv[1:] or ["report"])[0] == "build":
        build()
    else:
        print((ROOT / "data/poetry_top100.tsv").read_text(encoding="utf-8"))

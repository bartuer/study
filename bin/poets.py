#!/usr/bin/env python3
"""poets: the famous-poet range for classical poetry practice (owner Feishu 2026-12-28T08:01Z, translated: "the range of
classical poetry is too large; let us only look for the famous poets, Li Bai, Du Fu and the like") -- plan 20 B/C,
poetry side.

    poets.py build [--top N]   # fame per poet from the chinese-poetry corpus (data/guwen/cp, MIT):
                               #   anthology  = poems in Tang Shi San Bai Shou + Song Ci San Bai Shou (canon selection)
                               #   exam       = Beijing gaokao + Haidian/Xicheng mock poems by the poet (bank), weight 6
                               #   web        = median search hits of the top-20 poems (printed only: noisy)
                               # famous = top N by anthology + 6 x exam -> data/poets.json + range table
    poets.py report            # the list, poem counts per poet, bank coverage (gaokao / mocks inside the list)

Runs in the kbk venv (opencc for traditional -> simplified)."""
import glob, json, re, statistics, sys
from collections import Counter, defaultdict
from pathlib import Path

import opencc

ROOT = Path(__file__).resolve().parents[1]
CP = ROOT / "data/guwen/cp"
T2S = opencc.OpenCC("t2s").convert
ALIAS = {"太宗皇帝": "李世民", "李太白": "李白", "杜子美": "杜甫"}


def nm(a):
    a = T2S(a or "").strip()
    return ALIAS.get(a, a)


def jl(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def corpus():
    """poems[(author)] = list of (title, text, web_hits) for Tang shi, Song shi, Song ci, Five Dynasties"""
    P = defaultdict(list)
    for kind in ("tang", "song"):
        for f in sorted(glob.glob(str(CP / f"全唐诗/poet.{kind}.*.json")), key=lambda s: int(s.rsplit(".", 2)[-2])):
            rk = CP / "rank/poet" / Path(f).name.replace(f"poet.{kind}.", f"poet.{kind}.rank.")
            ranks = jl(rk) if rk.exists() else []
            for i, p in enumerate(jl(f)):
                r = ranks[i] if i < len(ranks) else {}
                hits = sum(int(r.get(k) or 0) for k in ("baidu", "google", "bing"))
                P[nm(p.get("author"))].append((T2S(p.get("title") or ""), T2S("".join(p.get("paragraphs") or [])), hits, kind))
    for f in sorted(glob.glob(str(CP / "宋词/ci.song.*.json"))):
        if not re.search(r"ci\.song\.\d+\.json$", f):
            continue
        rk = CP / "rank/ci" / Path(f).name.replace("ci.song.", "ci.song.rank.")
        ranks = jl(rk) if rk.exists() else []
        for i, p in enumerate(jl(f)):
            r = ranks[i] if i < len(ranks) else {}
            hits = sum(int(r.get(k) or 0) for k in ("baidu", "google", "bing"))
            P[nm(p.get("author"))].append((T2S(p.get("rhythmic") or ""), T2S("".join(p.get("paragraphs") or [])), hits, "ci"))
    return P


def anthology():
    c = Counter()
    for f in (CP / "全唐诗/唐诗三百首.json", CP / "宋词/宋词三百首.json"):
        if f.exists():
            for p in jl(f):
                c[nm(p.get("author"))] += 1
    return c


def bank():
    """poems in the bank: passage id -> author (from data/passage_src.chinese.json, cj11_yiqine_6)"""
    d = jl(ROOT / "data/passage_src.chinese.json")["passages"]
    out = {}
    for pid, v in d.items():
        if v.get("section") != "poetry":
            continue
        out[pid] = [nm(a) for a in re.split(r"[；;、，,/]| and ", v.get("author") or "") if a.strip() and a.strip() not in ("unknown", "佚名")]
    return out


def build(top=30):
    P, A, B = corpus(), anthology(), bank()
    exam = Counter(a for v in B.values() for a in set(v))
    web = {a: statistics.median(sorted((h for *_, h, _ in ps), reverse=True)[:20]) for a, ps in P.items() if len(ps) >= 5}
    # MEASURED 12-28: raw search-hit counts are noise (obscure Song poets such as Fang Hui / Luo Yuzhi topped it: common
    # title words match millions of pages), so fame = the two canon selections (Tang Shi San Bai Shou + Song Ci San Bai
    # Shou) + the Beijing exam record; web hits are only printed.  A poet must appear in a canon selection or an exam.
    cand = {a for a in set(A) | set(exam) if a in P and len(P[a]) >= 5 and a not in ("无名氏", "佚名")}
    order = sorted(cand, key=lambda a: (-(A.get(a, 0) + 6 * exam.get(a, 0)), -len(P[a])))
    rows = []
    for i, a in enumerate(order):
        kinds = Counter(k for *_, k in P[a])
        rows.append({"rank": i + 1, "poet": a, "anthology": A.get(a, 0), "web_median_hits": int(web.get(a, 0)),
                     "exam_beijing": exam.get(a, 0), "poems_in_corpus": len(P[a]),
                     "tang_shi": kinds.get("tang", 0), "song_shi": kinds.get("song", 0), "song_ci": kinds.get("ci", 0)})
    fam = [r["poet"] for r in rows[:top]]
    bj = {pid: v for pid, v in B.items()}
    inside = lambda pids: sum(1 for p in pids if any(a in fam for a in B[p]))
    g = [p for p in bj if ".bjgk." in p]
    m = [p for p in bj if ".bjgk." not in p]
    out = {"top": top, "famous": fam, "rows": rows[:80],
           "coverage": {"bjgk": [inside(g), len(g)], "mock": [inside(m), len(m)]},
           "poems_in_range": sum(len(P[a]) for a in fam),
           "not_in_range_bjgk": sorted({a for p in g for a in B[p] if a not in fam})}
    (ROOT / "data/poets.json").write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({k: out[k] for k in ("top", "coverage", "poems_in_range", "not_in_range_bjgk")}, ensure_ascii=False))


def report():
    d = jl(ROOT / "data/poets.json")
    for r in d["rows"][: d["top"] + 10]:
        print("\t".join(str(r[k]) for k in ("rank", "poet", "anthology", "web_median_hits", "exam_beijing", "poems_in_corpus", "tang_shi", "song_shi", "song_ci")))
    print(json.dumps({k: d[k] for k in ("coverage", "poems_in_range", "not_in_range_bjgk")}, ensure_ascii=False))


if __name__ == "__main__":
    a = sys.argv[1:] or ["report"]
    if a[0] == "build":
        build(int(a[a.index("--top") + 1]) if "--top" in a else 30)
    else:
        report()

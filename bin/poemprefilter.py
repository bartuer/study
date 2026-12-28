#!/usr/bin/env python3
"""poemprefilter: cut the famous poets' full works (data/guwen/lib/poetry, 37052 poems from the complete Tang shi / Song shi / Song ci) to a few
hundred candidates for bin/poemscreen.py (owner Feishu 2026-12-28T14:43Z, translated: "so the search target should not be
the 300 anthologies but the complete Tang poems and complete Song ci").  The Beijing gaokao poems 2016-2025 (bank) give
the profile: 8/10 are in the complete corpora, 0/10 in the 300 anthologies, all by famous poets, shi 9 / ci 1,
28-120 characters, and most carry an occasion in the title (sending off, sent to, on the way, inscribed at, visiting,
harmonising, a place or a person), i.e. a datable situation -- what L4 questions need.

    poemprefilter.py build [--per N] [--max M]   # -> data/poemprefilter.json {poems:[{poet,title,text,kind,why,score}]}

Score (rule only, no model): occasion words in the title (+2), a person / place named in the title (+1), length in the
gaokao band 40-120 characters (+1, else drop outside 24-240), popularity (corpus search-hit rank percentile within the
poet, +0..2), regulated / quatrain / ci form (+0.5); at most 2 parts per series (the gaokao does use series parts), drop titles already
screened or used by the bank; keep the top N per poet weighted by the poet's fame rank, total <= M."""
import json, re, sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OCC = ["送", "别", "寄", "赠", "酬", "答", "和", "次韵", "怀", "忆", "登", "过", "游", "宿", "题", "望", "途中", "将赴", "初到",
       "贬", "谪", "归", "还", "闻", "哭", "吊", "感", "述怀", "遣怀", "咏怀", "书怀", "夜泊", "自", "初", "至", "发", "晚", "病"]
SER = re.compile(r"(其?[二三四五六七八九十]+$|\s[三四五六七八九十]+$|[二三四五六七八九十]首\s*[三四五六七八九十]$)")


def load():
    sys.path.insert(0, str(ROOT / "bin"))
    import poets
    fam = json.loads((ROOT / "data/poets.json").read_text(encoding="utf-8"))
    P = poets.corpus()
    return fam, P


def build(per=30, mx=600):
    fam, P = load()
    done = set(json.loads((ROOT / "data/poemscreen.json").read_text(encoding="utf-8")))
    used = {re.sub(r"\W", "", v.get("title") or "") for v in json.loads((ROOT / "data/passage_src.chinese.json").read_text(encoding="utf-8"))["passages"].values()}
    rank = {p: i for i, p in enumerate(fam["famous"])}
    out = []
    for poet in fam["famous"]:
        ps = P.get(poet, [])
        hs = sorted(h for _, _, h, _ in ps)
        cand = []
        for title, text, hits, kind in ps:
            n = len(re.sub(r"\W", "", text))
            if not 24 <= n <= 240 or f"{poet}|{title}" in done or re.sub(r"\W", "", title) in used:
                continue
            s, why = 0.0, []
            occ = [w for w in OCC if w in title]
            if occ:
                s += 2; why.append("occasion:" + "".join(occ[:3]))
            if re.search(r"[\u4e00-\u9fff]{2,}(使君|员外|侍御|少府|明府|舍人|学士|相公|上人|处士|先生|十[一二三四五六七八九]|[二三四五六七八九]十?[一二三四五六七八九]?)|[州县山寺楼亭阁台江湖关驿]", title):
                s += 1; why.append("person/place")
            if 40 <= n <= 120:
                s += 1; why.append(f"len {n}")
            pct = hs.index(hits) / max(1, len(hs) - 1) if hs else 0
            s += 2 * pct; why.append(f"fame {pct:.2f}")
            if kind == "ci":
                s += 1.5; why.append("ci")          # a ci title is only its tune (no occasion words in the corpus): equal footing
            elif n in (20, 28, 40, 56):
                s += 0.5
            cand.append({"poet": poet, "title": title, "text": text, "kind": "ci" if kind == "ci" else "shi", "score": round(s, 2), "why": why})
        cand.sort(key=lambda c: -c["score"])
        # series (e.g. "Ma Shi 23 poems", "five poems sent to Yan Zheng Gong"): the gaokao takes parts of series (2023 part 5,
        # 2024 four of 23), so keep them, but at most 2 parts per series so one series cannot fill a poet's quota
        base = lambda t: re.sub(r"\s*(其?[一二三四五六七八九十]+)$", "", t.strip())
        seen = defaultdict(int); kept = []
        for c in cand:
            b = base(c["title"])
            if seen[b] < 2:
                seen[b] += 1; kept.append(c)
        cand = kept
        k = max(4, round(per * (1.8 - 1.5 * rank[poet] / len(rank))))       # more for the most famous poets
        out += cand[:k]
    # quota per poet (k above) is the cut -- no global truncation, so famous poets with plain titles keep their share
    out.sort(key=lambda c: (rank[c["poet"]], -c["score"]))
    res = {"poems": out, "n": len(out), "per_poet": {p: sum(1 for c in out if c["poet"] == p) for p in fam["famous"]},
           "shi_ci": {k: sum(1 for c in out if c["kind"] == k) for k in ("shi", "ci")}}
    (ROOT / "data/poemprefilter.json").write_text(json.dumps(res, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({k: res[k] for k in ("n", "per_poet", "shi_ci")}, ensure_ascii=False))


def check():
    """recall test: would the rule keep the Beijing gaokao poems that are in the corpus?  (they are excluded from the build
    as 'used', so test them directly)"""
    fam, P = load()
    bj = [(v.get("author"), v.get("title")) for k, v in json.loads((ROOT / "data/passage_src.chinese.json").read_text(encoding="utf-8"))["passages"].items()
          if v.get("section") == "poetry" and ".bjgk." in k]
    for a, t in bj:
        hit = [(tt, len(re.sub(r"\W", "", x))) for tt, x, _, _ in P.get(a or "", []) if t and re.sub(r"\W", "", t)[:4] in re.sub(r"\W", "", tt)]
        occ = [w for w in OCC if w in (t or "")]
        print(a, t, "in corpus" if hit else "NOT in corpus", hit[:1], "occasion" if occ else "-")


if __name__ == "__main__":
    a = sys.argv[1:] or ["build"]
    if a[0] == "check":
        check()
    else:
        build(int(a[a.index("--per") + 1]) if "--per" in a else 30, int(a[a.index("--max") + 1]) if "--max" in a else 600)

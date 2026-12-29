#!/usr/bin/env python3
"""Plan 21 B.2: generated rubric vs gold rubric (the test set), per item and per question type.

    python3 bin/rubriceval.py --tag r1        # prints the G3 numbers; writes kb/chinese/rubrics/eval.<tag>.jsonl

Metrics (Goal G3): split exact (sorted point marks equal), scoring-point recall (gold points covered by a generated point,
model-matched by data/grader/rubric.zh.json "match"), keyword recall (gold keyword groups present in the generated answer
or points, model-judged on meaning, plus a literal check).  Question type = the stem's ask (heuristic, for the per-type table).
"""
import argparse, collections, json, re, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rubricgold as G  # noqa: E402

TYPES = [("compare", "比较|异同|不同|相同|区别"), ("technique", "手法|技巧|写法|艺术|修辞"), ("feeling", "情感|感情|心境|情怀|心情"),
         ("line", "理解|含义|内涵|意蕴|道理|赏析|分析"), ("image", "形象|意象|景")]


def qtype(stem):
    s = stem.strip().split("\n")[0]
    for k, rx in TYPES:
        if re.search(rx, s):
            return k
    return "other"


def match(gold, gen):
    gd = "\n".join(f"{p['id']}（{p['pts']:g} 分）{p['text']}  must={json.dumps(p['must'], ensure_ascii=False)}" for p in gold["points"])
    gn = gen.get("answer", "") + "\n" + "\n".join(f"{p['id']}（{p['pts']:g} 分）{p['text']}" for p in gen["points"])
    p = G.PROMPT["match"].replace("{gold}", gd).replace("{gen}", gn)
    for _ in range(3):
        try:
            j = json.loads(re.sub(r"^```(json)?|```$", "", G.chat(p).strip(), flags=re.M))
            return {x["id"]: x for x in j["points"]}
        except Exception:
            time.sleep(3)
    return None


def score(gold, gen, items):
    m = match(gold, gen)
    if m is None:
        return {"item": gold["item"], "error": "match failed"}
    pts = [p["pts"] for p in gold["points"]]
    cov = [bool((m.get(p["id"]) or {}).get("covered")) for p in gold["points"]]
    kw = []
    lit = []
    blob = G.norm(gen.get("answer", "") + "".join(p["text"] + json.dumps(p["must"], ensure_ascii=False) for p in gen["points"]))
    for p in gold["points"]:
        k = (m.get(p["id"]) or {}).get("keywords") or []
        for i, g in enumerate(p["must"]):
            kw.append(bool(k[i]) if i < len(k) else False)
            lit.append(any(G.norm(w) and G.norm(w) in blob for w in g))
    return {"item": gold["item"], "type": qtype(items[gold["item"]]["stem"]), "src": gold["src"],
            "split_exact": sorted(pts) == sorted(x["pts"] for x in gen["points"]),
            "n_gold": len(pts), "n_gen": len(gen["points"]),
            "point_recall": sum(cov) / len(cov), "point_recall_w": sum(p for p, c in zip(pts, cov) if c) / sum(pts),
            "kw_recall": sum(kw) / max(1, len(kw)), "kw_literal": sum(lit) / max(1, len(lit))}


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--tag", default="r1"); a = ap.parse_args()
    R = G.ROOT / "kb/chinese/rubrics"
    gold = {json.loads(l)["item"]: json.loads(l) for l in (R / "gold.jsonl").open(encoding="utf-8")}
    gen = {json.loads(l)["item"]: json.loads(l) for l in (R / f"gen.{a.tag}.jsonl").open(encoding="utf-8")}
    items = {r["id"]: r for r in G.items()}
    keys = [k for k in gold if k in gen and "error" not in gen[k]]
    with ThreadPoolExecutor(6) as ex:
        rows = list(ex.map(lambda k: score(gold[k], gen[k], items), keys))
    with (R / f"eval.{a.tag}.jsonl").open("w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    ok = [r for r in rows if "error" not in r]
    def line(name, rs):
        n = len(rs)
        if not n:
            return
        mean = lambda k: sum(r[k] for r in rs) / n
        print(f"{name:12s} n={n:3d}  split_exact {sum(r['split_exact'] for r in rs) / n:6.1%}  point_recall {mean('point_recall'):.3f}"
              f" (pts-weighted {mean('point_recall_w'):.3f})  kw_recall {mean('kw_recall'):.3f}  kw_literal {mean('kw_literal'):.3f}")
    print(f"tag {a.tag}: {len(ok)}/{len(gold)} evaluated, {len(rows) - len(ok)} match errors")
    line("ALL", ok)
    by = collections.defaultdict(list)
    for r in ok:
        by[r["type"]].append(r)
    for k in sorted(by):
        line(k, by[k])
    line("gold-inline", [r for r in ok if r["src"] == "gold-inline"])
    n = len(ok)
    g3 = n and sum(r["split_exact"] for r in ok) / n >= 0.8 and sum(r["point_recall"] for r in ok) / n >= 0.8 \
        and sum(r["kw_recall"] for r in ok) / n >= 0.7
    print("G3 (split>=80%, point_recall>=0.8, kw_recall>=0.7):", "MET" if g3 else "NOT MET")


if __name__ == "__main__":
    main()

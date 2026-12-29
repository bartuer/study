#!/usr/bin/env python3
"""Plan 21 C.2: does a generated rubric grade like the gold rubric?  Answers of varied quality (student-level models) are
graded under gold and under a generated rubric; agreement = |gold score - generated score| <= 1 point.

    python3 bin/rubricagree.py --gen r6            # answers cached in kb/chinese/rubrics/answers.jsonl
"""
import argparse, json, os, re, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import poemgrade as P  # noqa: E402
import rubricgold as G  # noqa: E402
import rubricgen as RG  # noqa: E402

ANS = P.R / "answers.jsonl"
MODELS = ["deepseek-v4.1-flash", "gpt-5.6-luna", "claude-sonnet-4-6"]  # student-level writers, strong to weak varies by item


def write_answers(items, keys):
    have = {}
    if ANS.exists():
        for l in ANS.open(encoding="utf-8"):
            r = json.loads(l); have[(r["item"], r["model"])] = r
    ps = RG.passages()
    todo = [(k, m) for k in keys for m in MODELS if (k, m) not in have]

    def one(km):
        k, m = km
        poem = (ps.get(items[k].get("passage")) or {}).get("text", "")
        p = G.PROMPT["student"].replace("{poem}", poem).replace("{stem}", items[k]["stem"])
        body = json.dumps({"model": m, "messages": [{"role": "user", "content": p}], "max_tokens": 2000, "temperature": 0.7}).encode()
        for _ in range(3):
            try:
                import urllib.request
                req = urllib.request.Request(G.LSERVER, body, {"Authorization": "Bearer x", "Content-Type": "application/json"})
                t = json.load(urllib.request.urlopen(req, timeout=600))["choices"][0]["message"]["content"] or ""
                if t.strip():
                    return {"item": k, "model": m, "answer": t.strip()}
            except Exception:
                time.sleep(3)
        return None
    with ThreadPoolExecutor(6) as ex:
        for r in ex.map(one, todo):
            if r:
                have[(r["item"], r["model"])] = r
    ANS.write_text("".join(json.dumps(v, ensure_ascii=False) + "\n" for v in have.values()), encoding="utf-8")
    return list(have.values())


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--gen", default="r6"); a = ap.parse_args()
    items = {r["id"]: r for r in G.items()}
    gold, gen = P.rubrics("gold"), P.rubrics(a.gen)
    keys = sorted(k for k in gold if k in gen and not P.is_outline(items[k]["answer"]))
    answers = [r for r in write_answers(items, keys) if r["item"] in keys]

    def both(r):
        g = P.grade(items[r["item"]], gold[r["item"]], r["answer"])
        n = P.grade(items[r["item"]], gen[r["item"]], r["answer"])
        return {**r, "gold": g.get("score"), "gen": n.get("score"), "total": gold[r["item"]]["total"]}
    with ThreadPoolExecutor(6) as ex:
        rows = [x for x in ex.map(both, answers) if x["gold"] is not None and x["gen"] is not None]
    (P.R / f"agree.{a.gen}.jsonl").write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in rows), encoding="utf-8")
    within = sum(abs(x["gold"] - x["gen"]) <= 1 for x in rows)
    mae = sum(abs(x["gold"] - x["gen"]) for x in rows) / max(1, len(rows))
    bias = sum(x["gen"] - x["gold"] for x in rows) / max(1, len(rows))
    print(f"{len(rows)} answers on {len({x['item'] for x in rows})} items: within 1 point {within / max(1, len(rows)):.1%}, "
          f"MAE {mae:.2f}, bias (gen - gold) {bias:+.2f}; gold mean {sum(x['gold'] for x in rows) / len(rows):.2f}")
    for m in MODELS:
        s = [x for x in rows if x["model"] == m]
        if s:
            print(f"  {m:22s} n={len(s)} gold mean {sum(x['gold'] for x in s) / len(s):.2f}  within1 "
                  f"{sum(abs(x['gold'] - x['gen']) <= 1 for x in s) / len(s):.1%}")


if __name__ == "__main__":
    main()

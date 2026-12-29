#!/usr/bin/env python3
"""Plan 21 B.1: generate a rubric for an open item from the poem + stem only (never the official answer).

    python3 bin/rubricgen.py                 # the 79 test-set items -> kb/chinese/rubrics/gen.<tag>.jsonl
    python3 bin/rubricgen.py --tag r2 --force

Prompt: data/grader/rubric.zh.json "gen" (book ch.2 three clears + the Beijing split habits).  Output rows follow
data/grader/rubric.schema.json with src "generated" and an extra "answer" written by the model.
"""
import argparse, json, re, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rubricgold as G  # noqa: E402

ROOT = G.ROOT


def passages():
    return {json.loads(l)["id"]: json.loads(l) for l in (ROOT / "kb/chinese/passages.jsonl").open(encoding="utf-8")}


def gen(r, ps, total):
    poem = (ps.get(r.get("passage")) or {}).get("text", "")
    p = G.PROMPT["gen"].replace("{total}", f"{total:g}").replace("{poem}", poem).replace("{stem}", r["stem"])
    err = None
    for _ in range(3):
        try:
            j = json.loads(re.sub(r"^```(json)?|```$", "", G.chat(p).strip(), flags=re.M))
            rb = {"item": r["id"], "total": total, "time_s": float(j.get("time_s") or 360), "src": "generated",
                  "answer": j.get("answer", ""), "points": j["points"], "looseness": j.get("looseness", "loose"),
                  "notes": j.get("notes", ""), "has_poem": bool(poem)}
            s = sum(x["pts"] for x in rb["points"])
            if abs(s - total) < 1e-6:
                return rb
            err = f"sum {s} != {total}"
            p += f"\n\n上次输出的得分点分值之和为 {s:g}，不等于 {total:g}，请修正。"
        except Exception as e:  # malformed JSON / transport -> retry
            err = str(e)[:200]; time.sleep(3)
    return {"item": r["id"], "error": err}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", default="r1"); ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    out = ROOT / f"kb/chinese/rubrics/gen.{a.tag}.jsonl"
    gold = {json.loads(l)["item"]: json.loads(l) for l in G.OUT.open(encoding="utf-8")}
    items = {r["id"]: r for r in G.items()}
    have = {}
    if out.exists() and not a.force:
        have = {json.loads(l)["item"]: json.loads(l) for l in out.open(encoding="utf-8")}
        have = {k: v for k, v in have.items() if "error" not in v}
    ps = passages()
    todo = [k for k in gold if k not in have]
    with ThreadPoolExecutor(6) as ex:
        for rb in ex.map(lambda k: gen(items[k], ps, gold[k]["total"]), todo):
            have[rb["item"]] = rb
            print(rb["item"], rb.get("error", "ok"), flush=True)
    with out.open("w", encoding="utf-8") as f:
        for k in sorted(have):
            f.write(json.dumps(have[k], ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()

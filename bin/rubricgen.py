#!/usr/bin/env python3
"""Plan 21 B.1: generate a rubric for an open item from the poem + stem only (never the official answer).

    python3 bin/rubricgen.py                 # the 79 test-set items -> kb/chinese/rubrics/gen.<tag>.jsonl
    python3 bin/rubricgen.py --tag r2 --force

Prompt: data/grader/rubric.zh.json "gen" (book ch.2 three clears + the Beijing split habits).  Output rows follow
data/grader/rubric.schema.json with src "generated" and an extra "answer" written by the model.
"""
import argparse, os, json, re, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rubricgold as G  # noqa: E402

ROOT = G.ROOT
ANGLE = False  # --cue K: plan 23 S.4 step 7 same-cue official shots + the angle / idea-family rule
SELFCHECK = False  # --selfcheck: plan 23 S.4 an independent reference answer must score >= total - 1
CAP = False  # --cap: plan 23 S.4 point-count cap (stem cue, else the official split table)
HABITS = False  # --habits: add the official-answer habits checklist (data/grader/rubric.zh.json gen_habits)


def passages():
    return {json.loads(l)["id"]: json.loads(l) for l in (ROOT / f"kb/{G.SUBJECT}/passages.jsonl").open(encoding="utf-8")}


def shots(r, gold, items, k):
    """leave-one-out few-shot: the k gold rubrics of OTHER papers whose question type matches (never the item's own paper)"""
    import rubriceval as E
    t = E.qtype(r["stem"])
    paper = r["id"].rsplit(".", 1)[0]
    cand = [g for i, g in sorted(gold.items()) if not i.startswith(paper) and E.qtype(items[i]["stem"]) == t]
    cand = cand[:: max(1, len(cand) // k)][:k] if cand else []
    return "\n".join(f"题目：{items[g['item']]['stem'].strip().splitlines()[0]}\n得分点：" +
                     "；".join(f"{p['text']}（{p['pts']:g} 分）" for p in g["points"]) for g in cand)


def theme_shots(r, gold, items, ps, k):
    """leave-one-out few-shot by POEM (same poet first, then most shared characters in the note / poem), other papers only;
    the shot shows the official reading, not just the split"""
    paper = r["id"].rsplit(".", 1)[0]
    me = (ps.get(r.get("passage")) or {}).get("text", "")
    head = me[:200]

    def sim(i):
        t = (ps.get(items[i].get("passage")) or {}).get("text", "")
        return len(set(head) & set(t[:200]))
    cand = sorted((i for i in gold if not i.startswith(paper)), key=sim, reverse=True)[:k]
    return "\n".join(f"题目：{items[i]['stem'].strip().splitlines()[0]}\n官方答案：{gold[i]['answer'][:300]}\n得分点："
                     + "；".join(f"{p['text']}（{p['pts']:g} 分）" for p in gold[i]["points"]) for i in cand)


CUES = [("function", r"作用|用意|效果"), ("technique", r"手法|技巧|写法|艺术"), ("meaning", r"含义|理解|意思|内涵"),
        ("feeling", r"情感|感情|心情|态度"), ("reason", r"原因|为什么|为何"), ("character", r"形象|人物|性格"),
        ("language", r"语言"), ("structure", r"结构|线索|行文"), ("inquiry", r"谈谈|看法|启示|评价|探究")]


def stem_cue(stem):
    """plan 23 S.4 step 7: the question type a stem asks for (first matching cue), 'other' when none"""
    for n, rx in CUES:
        if re.search(rx, stem or ""):
            return n
    return "other"


def cue_shots(r, gold, items, k):
    """plan 23 S.4 step 7: leave-one-paper-out official rubrics of items with the same stem cue and total, showing the
    official answer and its scored angles (slot), so the setter copies which angles Beijing keys score"""
    paper = r["id"].rsplit(".", 1)[0]
    c, tot = stem_cue(r["stem"]), gold[r["id"]]["total"]
    cand = [i for i in sorted(gold) if not i.startswith(paper) and i in items and stem_cue(items[i]["stem"]) == c]
    cand = sorted(cand, key=lambda i: (gold[i]["total"] != tot, i))[:k]
    return "\n".join(f"题目：{items[i]['stem'].strip().splitlines()[0][:120]}（{gold[i]['total']:g} 分）\n官方答案：{gold[i]['answer'][:260]}\n得分点："
                     + "；".join(f"[{p['slot']}] {p['text'][:60]}（{p['pts']:g} 分）" for p in gold[i]["points"]) for i in cand)


_tried = {}


def _top_splits(total, k=3):
    """plan 23 S.2: the official top-k splits for this profile and total (data/grader/splits.json), [] when unknown"""
    f = G.ROOT / "data/grader/splits.json"
    if not f.exists():
        return []
    t = json.loads(f.read_text(encoding="utf-8")).get(G.PROFILE, {}).get(f"{total:g}", [])
    return [x[0] for x in t[:k]] if sum(n for _, n in t) >= 3 else []


_CN = {"两": 2, "二": 2, "三": 3, "四": 4, "五": 5}


def _cap(stem, total):
    """plan 23 S.4: max rubric points -- a counted cue in the stem (e.g. "two points" / "three aspects"), else the largest point count
    among the official top splits for this total; None when neither is known"""
    m = re.search(r"([两二三四五])(?:点|个方面|个角度|个层面|方面|处|条)", stem or "")
    if m:
        return _CN[m.group(1)]
    top = _top_splits(total)
    return max(len(s.split("+")) for s in top) if top else None


def selfcheck(r, ps, total, rb, p):
    """plan 23 S.4: grade an independently written reference answer (not the official one -- no key leak) with the new
    rubric; below total - 1 -> one regeneration told which points got 0"""
    import poemgrade as PG
    poem = (ps.get(r.get("passage")) or {}).get("text", "")
    ref = G.chat(G.PROMPT["ref_answer"].replace("{poem}", poem).replace("{total}", f"{total:g}").replace("{stem}", r["stem"]), os.environ.get("REF_MODEL")).strip()   # REF_MODEL: a second model writes it, independent of the setter's angles
    g = PG.grade(r, rb, ref)
    if "error" in g or g["score"] >= total - 1:
        rb["selfcheck"] = g.get("score")
        return rb
    missed = "；".join(f"{x['id']}（{x['pts']:g} 分）" + next((q["text"][:40] for q in rb["points"] if q["id"] == x["id"]), "")
                      for x in g["points"] if x["score"] == 0)
    q = p + "\n\n上次输出：" + json.dumps({"points": rb["points"]}, ensure_ascii=False) + G.PROMPT["selfcheck_fix"] \
        .replace("{score:g}", f"{g['score']:g}").replace("{total:g}", f"{total:g}").replace("{missed}", missed).replace("{ref}", ref)
    for _ in range(2):
        try:
            j = json.loads(re.sub(r"^```(json)?|```$", "", G.chat(q).strip(), flags=re.M))
            if abs(sum(x["pts"] for x in j["points"]) - total) < 1e-6:
                rb2 = dict(rb, points=j["points"], answer=j.get("answer", rb["answer"]), selfcheck=g["score"], revised=True)
                return rb2
        except Exception:
            time.sleep(3)
    rb["selfcheck"] = g["score"]
    return rb


def gen(r, ps, total, shot=""):
    poem = (ps.get(r.get("passage")) or {}).get("text", "")
    p = G.PROMPT[G.PROMPT_GEN].replace("{total}", f"{total:g}").replace("{poem}", poem).replace("{stem}", r["stem"]) \
        .replace("{habits}", G.PROMPT["gen_habits"] if HABITS else "")
    top = _top_splits(total)
    if top:   # plan 23 S.2: tell the model how Beijing markers usually split this total
        i = p.index("只输出一个 JSON")
        p = p[:i] + f"北京官方评分细则中，{total:g} 分题最常见的分值拆法依次是：{'、'.join(top)}（按得分点分值从大到小）。请按其中一种拆分。\n" + p[i:]
    if shot:
        i = p.index("只输出一个 JSON")
        p = p[:i] + G.PROMPT["gen_shots"].replace("{shots}", shot) + "\n" + (G.PROMPT["gen_angle"] if ANGLE else "") + p[i:]
    err = None
    for _ in range(3):
        try:
            j = json.loads(re.sub(r"^```(json)?|```$", "", G.chat(p).strip(), flags=re.M))
            rb = {"item": r["id"], "total": total, "time_s": float(j.get("time_s") or 360), "src": "generated",
                  "answer": j.get("answer", ""), "points": j["points"], "looseness": j.get("looseness", "loose"),
                  "notes": j.get("notes", ""), "has_poem": bool(poem)}
            s = sum(x["pts"] for x in rb["points"])
            top = _top_splits(total)
            got = "+".join(f"{x['pts']:g}" for x in sorted(rb["points"], key=lambda q: -q["pts"]))
            cap = _cap(r["stem"], total) if CAP else None
            if abs(s - total) < 1e-6 and cap and len(rb["points"]) > cap and not _tried.get(("cap", r["id"])):
                _tried[("cap", r["id"])] = True   # plan 23 S.4: more points than the stem / official splits allow -> one regeneration
                err = f"{len(rb['points'])} points > cap {cap}"
                p += f"\n\n你拆了 {len(rb['points'])} 个得分点，但本题最多 {cap} 个得分点（题干要求或北京官方常见拆法）。请合并或删去题干没有要求的要点，保证官方参考答案能得满分，重新输出。"
                continue
            if abs(s - total) < 1e-6 and (not top or got in top or _tried.get(r["id"])):
                return selfcheck(r, ps, total, rb, p) if SELFCHECK else rb
            if abs(s - total) < 1e-6:   # plan 23 S.2: split outside the official top-3 for this total -> one regeneration
                _tried[r["id"]] = True
                err = f"split {got} not in official {top}"
                p += f"\n\n这道 {total:g} 分题，北京官方评分细则最常见的拆法是：{'、'.join(top)}。你的拆法是 {got}，请改用其中一种重新输出。"
                continue
            err = f"sum {s} != {total}"
            p += f"\n\n上次输出的得分点分值之和为 {s:g}，不等于 {total:g}，请修正。"
        except Exception as e:  # malformed JSON / transport -> retry
            err = str(e)[:200]; time.sleep(3)
    return {"item": r["id"], "error": err}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", default="r1"); ap.add_argument("--force", action="store_true")
    ap.add_argument("--profile", default="poetry", help="read by rubricgold at import (poetry | classical)")
    ap.add_argument("--shots", type=int, default=0, help="leave-one-out gold few-shot per item (0 = none)")
    ap.add_argument("--habits", action="store_true")
    ap.add_argument("--cap", action="store_true", help="plan 23 S.4 point-count cap")
    ap.add_argument("--cue", type=int, default=0, help="plan 23 S.4 step 7: K same-cue official shots + angle rule")
    ap.add_argument("--selfcheck", action="store_true", help="plan 23 S.4 reference-answer self-check")
    ap.add_argument("--theme", type=int, default=0, help="leave-one-out official exemplars by poem similarity")
    a = ap.parse_args()
    global HABITS, CAP, SELFCHECK, ANGLE
    ANGLE = bool(a.cue)
    SELFCHECK = a.selfcheck
    HABITS = a.habits
    CAP = a.cap
    out = G.OUT.parent / f"gen.{a.tag}.jsonl"   # --profile=classical -> kb/chinese/rubrics/classical/
    gold = {json.loads(l)["item"]: json.loads(l) for l in G.OUT.open(encoding="utf-8") if '"error"' not in l}
    items = {r["id"]: r for r in G.items()}
    have = {}
    if out.exists() and not a.force:
        have = {json.loads(l)["item"]: json.loads(l) for l in out.open(encoding="utf-8")}
        have = {k: v for k, v in have.items() if "error" not in v}
    ps = passages()
    todo = [k for k in gold if k not in have]
    with ThreadPoolExecutor(6) as ex:
        for rb in ex.map(lambda k: gen(items[k], ps, gold[k]["total"], cue_shots(items[k], gold, items, a.cue) if a.cue else theme_shots(items[k], gold, items, ps, a.theme) if a.theme else (shots(items[k], gold, items, a.shots) if a.shots else "")), todo):
            have[rb["item"]] = rb
            print(rb["item"], rb.get("error", "ok"), flush=True)
    with out.open("w", encoding="utf-8") as f:
        for k in sorted(have):
            f.write(json.dumps(have[k], ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Plan 21 C: grade a student answer point by point under a rubric (book ch.2: point-marking, no deduction for wrong extras).

    python3 bin/poemgrade.py ITEM_ID "answer text" [--rubric gold|r6]      # one answer -> JSON per point
    python3 bin/poemgrade.py --check-official [--rubric gold]             # C.1 test_tool: official answers score full marks

A point scores only with quoted evidence that occurs in the answer (checked here, not trusted from the model).
"""
import argparse, json, os, re, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rubricgold as G  # noqa: E402

R = G.OUT.parent   # rubricgold reads --profile=<poetry|classical> from argv


OUTLINE = re.compile(r"^\s*[【\[]?(评分)?要点[】\]:：]|答出.{0,12}(给|得)\d|^\s*(评分|阅卷)(参考|标准|说明)")


def no_key(ans):
    """plan 23 S.4: the official answer is empty / 'omitted' / 'any reasonable answer' -> no known full-marks answer, the
    probe's variant scores would be fake (literary 17/216 items); skipped like outlines"""
    a = re.sub(r"\s|\$|\\textcircled\{\d\}", "", ans or "")
    # plan 29 (owner 2027-01-02T03:38Z "why is language use still short"): a key that only states the requirement
    # ("meets the content / form requirements ... is enough", "couplet form 1, content 2") is no model answer either
    return (len(a) < 15 or a.startswith("略") or "言之成理" in a[:30]
            or bool(re.match(r"^(参考答案[:：]?)?(略|符合)", a)) or ("即可" in a[:40] and "符合" in a[:40]) or "评分说明" in a[:30])


def choice_point(pt):
    """plan 29 (owner 2027-01-02T03:38Z): a point keyed by one choice letter (must == [["C"]]) -- the model grader dropped the
    bare letter on mixed choice + rewrite items (bjgk 2020 q22, 2025 q20: 5 of the 12 language-use marker misses)"""
    m = pt.get("must") or []
    return len(m) == 1 and len(m[0]) == 1 and bool(re.fullmatch(r"[A-G]", str(m[0][0]).strip()))


def choice_letters(answer):
    """the choice letters an answer gives: a leading letter, '(1) C', or the letters after a '(1)' marker"""
    a = re.sub(r"\s", "", answer or "")
    head = re.match(r"^[（(]?1?[)）]?([A-G]+)", a)
    return set(head.group(1)) if head else set(re.findall(r"(?:^|[（(]1[)）]|[:：])([A-G])(?![A-Za-z])", a))


def is_outline(ans):
    """the official 'answer' is a marking outline (points to cover), not a model answer -> not a full-marks check"""
    return bool(OUTLINE.search(ans)) and len(ans) < 120


def rubrics(tag):
    f = R / ("gold.jsonl" if tag == "gold" else f"gen.{tag}.jsonl")
    return {json.loads(l)["item"]: json.loads(l) for l in f.open(encoding="utf-8") if '"error"' not in l}


def grade(item, rb, answer):
    rtxt = "\n".join(f"{p['id']}（{p['pts']:g} 分，{p['slot']}）{p['text']}\n  必含：{json.dumps(p['must'], ensure_ascii=False)}"
                     f"\n  部分分：{p.get('partial', '')}\n  不给分：{p.get('zero', '')}" for p in rb["points"])
    p = G.PROMPT[os.environ.get("GRADE_PROMPT", "grade")].replace("{looseness}", rb.get("looseness", "loose")).replace("{total}", f"{rb['total']:g}") \
        .replace("{stem}", item["stem"]).replace("{rubric}", rtxt).replace("{answer}", answer)
    for _ in range(3):
        try:
            j = json.loads(re.sub(r"^```(json)?|```$", "", G.chat(p).strip(), flags=re.M))
            got = {x["id"]: x for x in j["points"]}
            out, a = [], G.norm(answer)
            for pt in rb["points"]:
                x = got.get(pt["id"], {})
                if choice_point(pt):  # plan 29: a keyed choice letter is graded by exact match, not by the model
                    hit = pt["must"][0][0] in choice_letters(answer)
                    out.append({"id": pt["id"], "pts": pt["pts"], "score": float(pt["pts"]) if hit else 0.0,
                                "evidence": pt["must"][0][0] if hit else "", "why": "exact choice match"})
                    continue
                s = max(0.0, min(float(x.get("score") or 0), pt["pts"]))
                ev = str(x.get("evidence") or "")
                # quoted fragments: split on ellipses / semicolons AND on quote boundaries -- the model quotes several pieces as
                # “A”“B”, which norm() glued into one string absent from the answer (plan 23 A: zeroed p1 on a correct answer)
                frags = [G.norm(x)[:16] for x in re.split(r"…+|\.{3,}|；|;|[“”「」\"]", ev) if len(G.norm(x)) >= 2]
                if s > 0 and not (frags and all(fr in a for fr in frags)):
                    s = 0.0  # no quoted evidence in the answer -> no points
                out.append({"id": pt["id"], "pts": pt["pts"], "score": s, "evidence": ev, "why": x.get("why", "")})
            return {"item": item["id"], "total": rb["total"], "score": sum(o["score"] for o in out), "points": out}
        except Exception as e:  # malformed JSON / transport -> retry
            err = e; time.sleep(3)
    return {"item": item["id"], "error": str(err)[:200]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("item", nargs="?"); ap.add_argument("answer", nargs="?")
    ap.add_argument("--rubric", default="gold"); ap.add_argument("--check-official", action="store_true")
    ap.add_argument("--profile", default="poetry")
    a = ap.parse_args()
    rb = rubrics(a.rubric)
    items = {r["id"]: r for r in G.items()}
    if not a.check_official:
        print(json.dumps(grade(items[a.item], rb[a.item], a.answer), ensure_ascii=False, indent=1)); return
    keys = sorted(rb)
    with ThreadPoolExecutor(6) as ex:
        res = list(ex.map(lambda k: grade(items[k], rb[k], items[k]["answer"]), keys))
    (R / f"grade.official.{a.rubric}.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in res), encoding="utf-8")
    outl = {k for k in keys if is_outline(items[k]["answer"])}
    print(f"outline-only official answers (excluded from the full-marks check): {len(outl)} {sorted(outl)}")
    res = [r for r in res if r["item"] not in outl]
    ok = [r for r in res if "error" not in r]
    full = [r for r in ok if abs(r["score"] - r["total"]) < 1e-6]
    print(f"official answers under {a.rubric}: {len(full)}/{len(res)} full marks, errors {len(res) - len(ok)}, "
          f"mean {sum(r['score'] / r['total'] for r in ok) / max(1, len(ok)):.3f} of total")
    for r in ok:
        if r not in full:
            print(" ", r["item"], f"{r['score']:g}/{r['total']:g}", [(p["id"], p["score"]) for p in r["points"] if p["score"] < p["pts"]])


if __name__ == "__main__":
    main()

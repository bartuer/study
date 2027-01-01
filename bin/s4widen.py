# plan 23 S.4 step 6 (dev-only diagnostic): widen each generated point's must groups to the official answer's wording.
# Per l2 point: a must group with no word in the official answer gets the official phrase / nearest synonym (asked of the
# model, one call per item); no new points, same pts.  Output gen.l8.jsonl.
import sys, json, re, time
from concurrent.futures import ThreadPoolExecutor
sys.argv = [sys.argv[0], "--profile=literary"]; sys.path.insert(0, "bin")
import poemgrade as P, rubricgold as G
items = {r["id"]: r for r in G.items()}
src = P.rubrics("l2")
ASK = ("下面是一道阅读题的官方参考答案，和一份评分细则中若干“必含关键词组”。每组关键词在官方答案中都没有出现。"
       "请为每组从官方答案里找出表达相同或最接近意思的原文短语（2-12 字，必须是官方答案里的原文）；找不到就填空串。\n\n"
       "官方答案：\n{ans}\n\n关键词组：\n{groups}\n\n只输出 JSON：{{\"phrases\":[\"…\", …]}}，顺序与关键词组一致。")


def one(k):
    rb = json.loads(json.dumps(src[k])); ans = items[k]["answer"]
    if P.no_key(ans) or P.is_outline(ans):
        return k, rb, 0, 0
    a = G.norm(ans); miss = []
    for p in rb["points"]:
        for gi, g in enumerate(p.get("must", [])):
            if not any(G.norm(w) and G.norm(w) in a for w in g):
                miss.append((p, gi))
    if not miss:
        return k, rb, 0, 0
    q = ASK.format(ans=ans, groups="\n".join(f"{i+1}. {json.dumps(p['must'][gi], ensure_ascii=False)}" for i, (p, gi) in enumerate(miss)))
    ph, err = [], None
    for _ in range(4):
        try:
            ph = json.loads(re.sub(r"^```(json)?|```$", "", G.chat(q).strip(), flags=re.M))["phrases"]
            err = None
            break
        except Exception as e:   # 429 / malformed -> back off and retry
            err = str(e)[:80]; time.sleep(20)
    if err:
        print(k, "ERR", err, flush=True)
    added = 0
    for (p, gi), x in zip(miss, ph):
        x = (x or "").strip()
        if x and G.norm(x) in a:
            p["must"][gi].append(x); added += 1
        elif x:
            print(k, "not verbatim:", x, flush=True)
    rb["widened"] = added
    return k, rb, len(miss), added


with ThreadPoolExecutor(3) as ex:
    res = list(ex.map(one, sorted(src)))
out = P.R / "gen.l8.jsonl"
out.write_text("".join(json.dumps(rb, ensure_ascii=False) + "\n" for _, rb, _, _ in res), encoding="utf-8")
print("items", len(res), "groups missing", sum(m for _, _, m, _ in res), "widened", sum(a for _, _, _, a in res))

#!/usr/bin/env python3
"""plan 23 C.2 pilot: grade the 2026 Haidian ym benchmark essays (official band labels) with a band rubric and compare."""
import json, re, os, sys, time, urllib.request
from concurrent.futures import ThreadPoolExecutor
LS = "http://127.0.0.1:11434/v1/chat/completions"
BAND = {"\u4e00\u7c7b\u4e0a": 48, "\u4e00\u7c7b\u4e2d": 45, "\u4e00\u7c7b\u4e0b": 42, "\u4e8c\u7c7b\u4e0a": 40, "\u4e8c\u7c7b\u4e2d": 37, "\u4e8c\u7c7b\u4e0b": 33, "\u4e09\u7c7b\u4e0a": 31, "\u4e09\u7c7b\u4e2d": 29, "\u4e09\u7c7b\u4e0b": 26, "\u56db\u7c7b\u4e0a": 24}   # official sub-band -> score (2026 Haidian ym benchmark labels)
Z = json.load(open(os.path.join(os.path.dirname(__file__), "..", "data/grader/rubric.zh.json"), encoding="utf-8"))
RUBRIC = Z["essay_rubric"]
PROMPT = Z["essay_grade"]
ARG_PROMPT = Z["essay_prompt_arg_2026hdym"]
NAR_PROMPT = Z["essay_prompt_nar_2026hdym"]


def chat(p, model):
    body = json.dumps({"model": model, "messages": [{"role": "user", "content": p}], "max_tokens": 1200, "temperature": 0}).encode()
    r = urllib.request.Request(LS, body, {"Authorization": "Bearer x", "Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(r, timeout=600))["choices"][0]["message"]["content"]


def split(txt, kind):
    if kind == "arg":
        parts = re.split(r"【([一二三四]类[上中下])\s*(\d+)】", txt)
        return [(parts[i], int(parts[i + 1]), parts[i + 2].strip()) for i in range(1, len(parts) - 2, 3)]
    parts = re.split(r"【\d+号文】此刻，我必须说（([一二三四]类[上中下])）", txt)
    return [(parts[i], BAND[parts[i]], parts[i + 1].strip()) for i in range(1, len(parts) - 1, 2)]


def main(model):
    rows = []
    for kind, f, pr in (("arg", "/root/mgwork/arg_bench.txt", ARG_PROMPT), ("nar", "/root/mgwork/nar_bench.txt", NAR_PROMPT)):
        for band, score, essay in split(open(f).read(), kind):
            essay = re.split(r"【?(评语|点评|简评)", essay)[0][:3000]
            rows.append({"kind": kind, "band": band, "score": score, "essay": essay, "prompt": pr})

    def one(r):
        for _ in range(3):
            try:
                t = chat(PROMPT.format(rubric=RUBRIC, prompt=r["prompt"], essay=r["essay"]), model)
                j = json.loads(re.search(r"\{.*\}", t, re.S).group(0))
                return {**{k: r[k] for k in ("kind", "band", "score")}, "g_band": j["band"], "g_score": int(j["score"]), "why": j.get("why", "")}
            except Exception as e:
                err = str(e)
        return {**{k: r[k] for k in ("kind", "band", "score")}, "error": err}
    with ThreadPoolExecutor(6) as ex:
        out = list(ex.map(one, rows))
    ok = [o for o in out if "error" not in o]
    cls = lambda b: b[:2]
    print(f"{model}: n={len(ok)}/{len(out)}  same class {sum(cls(o['band'])==cls(o['g_band']) for o in ok)}/{len(ok)}  "
          f"within 3 points {sum(abs(o['g_score']-o['score'])<=3 for o in ok)}/{len(ok)}  "
          f"mean abs {sum(abs(o['g_score']-o['score']) for o in ok)/max(1,len(ok)):.1f}  bias {sum(o['g_score']-o['score'] for o in ok)/max(1,len(ok)):+.1f}")
    for o in ok:
        print(f"  {o['kind']} {o['band']}({o['score']}) -> {o['g_band']}({o['g_score']})")
    json.dump(out, open(f"/root/mgwork/essaytest.{model}.json", "w"), ensure_ascii=False, indent=1)


APROMPT = Z["essay_grade_anchored"]


def anchored(model):
    rows = []
    for kind, f, pr in (("arg", "/root/mgwork/arg_bench.txt", ARG_PROMPT), ("nar", "/root/mgwork/nar_bench.txt", NAR_PROMPT)):
        for band, score, essay in split(open(f).read(), kind):
            essay = re.split(r"【?(评语|点评|简评)", essay)[0][:3000]
            rows.append({"kind": kind, "band": band, "score": score, "essay": essay, "prompt": pr})
    out = []
    for i, r in enumerate(rows):
        same = [x for j, x in enumerate(rows) if j != i and x["kind"] == r["kind"]]
        pick = {}
        for x in same:                       # one anchor per class (the first of each), leave-one-out
            pick.setdefault(x["band"][:2], x)
        anchors = "\n\n".join(f"【{x['band']} {x['score']} 分】{x['essay'][:600]}" for x in pick.values())
        p = APROMPT.format(rubric=RUBRIC, prompt=r["prompt"], anchors=anchors, essay=r["essay"])
        res = None
        for t in range(5):
            try:
                j = json.loads(re.search(r"\{.*\}", chat(p, model), re.S).group(0))
                res = {**{k: r[k] for k in ("kind", "band", "score")}, "g_band": j["band"], "g_score": int(j["score"]), "why": j.get("why", "")}
                break
            except Exception as e:
                time.sleep(20 * (t + 1))
        out.append(res or {**{k: r[k] for k in ("kind", "band", "score")}, "error": "failed"})
        time.sleep(3)
    ok = [o for o in out if "error" not in o]
    print(f"anchored {model}: n={len(ok)}/{len(out)}  same class {sum(o['band'][:2]==o['g_band'][:2] for o in ok)}/{len(ok)}  "
          f"within 3 {sum(abs(o['g_score']-o['score'])<=3 for o in ok)}/{len(ok)}  mean abs {sum(abs(o['g_score']-o['score']) for o in ok)/max(1,len(ok)):.1f}  "
          f"bias {sum(o['g_score']-o['score'] for o in ok)/max(1,len(ok)):+.1f}")
    for o in ok:
        print(f"  {o['kind']} {o['band']}({o['score']}) -> {o['g_band']}({o['g_score']})")
    json.dump(out, open(f"/root/mgwork/anchor.{model}.json", "w"), ensure_ascii=False, indent=1)





if __name__ == "__main__":
    a = sys.argv[1:]
    (anchored if "--anchored" in a else main)(next((x for x in a if not x.startswith("--")), "claude-opus-5-5"))

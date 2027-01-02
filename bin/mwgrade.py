#!/usr/bin/env python3
"""Plan 23 C.1: Chinese micro-writing (10 points) band grader, measured on the 28 scored samples of the 2026 Haidian
mid-term (qm) micro-writing courseware (3 prompts: argument / couplet / lyric).

    python3 bin/mwgrade.py <samples.json> [--models m1,m2] [--anchors]

The official band table (class 1 8-10 / class 2 5-7 / class 3 ...) of each prompt is the rubric; --anchors adds the other scored
samples of the same prompt (leave-one-out, teacher comments never shown) as calibration.  Reports exact / within 1 /
within 2 / same band and bias per model and for the two-model mean.  Prompts in data/grader/rubric.zh.json (mw_grade*).
"""
import json, os, re, sys, time, urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LS = "http://127.0.0.1:11434/v1/chat/completions"
Z = json.loads((ROOT / "data/grader/rubric.zh.json").read_text(encoding="utf-8"))


def chat(p, model):
    body = json.dumps({"model": model, "messages": [{"role": "user", "content": p}], "max_tokens": 800, "temperature": 0}).encode()
    r = urllib.request.Request(LS, body, {"Authorization": "Bearer x", "Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(r, timeout=600))["choices"][0]["message"]["content"]


def band(s):
    return 1 if s >= 8 else 2 if s >= 5 else 3 if s >= 2 else 4


CHECKS = "--checks" in sys.argv   # the hard requirements the low-score teacher comments cite, checked before banding


def grade(r, rows, model, anchors):
    shots = ""
    if anchors:
        same = [x for x in rows if x["q"] == r["q"] and x["slide"] != r["slide"]]
        shots = Z["mw_anchor_block"].replace("{anchors}", "\n\n".join(f"【{x['score']} 分】{x['text'][:400]}" for x in same))
    p = Z["mw_grade"].replace("{prompt}", r["prompt"]).replace("{std}", r["std"]).replace("{anchors}", shots).replace("{checks}", Z["mw_checks"] if CHECKS else "").replace("{answer}", r["text"])
    for i in range(4):
        try:
            j = json.loads(re.search(r"\{.*\}", chat(p, model), re.S).group(0))
            return float(j["score"])
        except Exception:
            time.sleep(15 * (i + 1))
    return None


def main():
    rows = json.load(open(sys.argv[1], encoding="utf-8"))
    rows = rows["rows"] if isinstance(rows, dict) else rows
    models = next((a.split("=", 1)[1] for a in sys.argv if a.startswith("--models=")), "claude-opus-5-5,gpt-6.1-sol").split(",")
    anchors = "--anchors" in sys.argv
    res = {}
    with ThreadPoolExecutor(4) as ex:
        for m in models:
            res[m] = list(ex.map(lambda r: grade(r, rows, m, anchors), rows))
    res["mean2"] = [None if None in v else round(2 * sum(v) / len(v)) / 2 for v in zip(*[res[m] for m in models])]
    out = []
    for k, g in res.items():
        pr = [(r["score"], x) for r, x in zip(rows, g) if x is not None]
        n = len(pr)
        line = dict(arm=("anchors" if anchors else "band table") + ("+checks" if CHECKS else ""), model=k, n=n,
                    exact=sum(a == b for a, b in pr) / n, within1=sum(abs(a - b) <= 1 for a, b in pr) / n,
                    within2=sum(abs(a - b) <= 2 for a, b in pr) / n, same_band=sum(band(a) == band(b) for a, b in pr) / n,
                    bias=sum(b - a for a, b in pr) / n)
        out.append(line)
        print(f"{line['arm']:16s} {k:18s} n={n} exact {line['exact']:.0%} within1 {line['within1']:.0%} within2 {line['within2']:.0%} "
              f"band {line['same_band']:.0%} bias {line['bias']:+.2f}")
    print(json.dumps([{"slide": r["slide"], "true": r["score"], **{k: res[k][i] for k in res}} for i, r in enumerate(rows)]))


if __name__ == "__main__":
    main()

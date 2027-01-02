#!/usr/bin/env python3
"""Plan 33 / 23 C.3: English writing band grader, measured on a synthetic known-band probe (no scored student essays in
the bank).  For each Beijing writing item with a usable model essay (official "possible version", >= 60 words, not
OCR-damaged) four variants are built deterministically:
  full     the model essay                                   -> band 1 (top)
  drop1    one content paragraph / sentence group removed    -> band 2-3
  errors   full text with ~1 error per 12 words (verb form, article, spelling) -> band 2-3
  weak     half the content removed AND errors injected      -> band 4-5
The grader (band table from the official key, data/grader/rubric.zh.json en_write_grade) scores each; checks:
full >= 80 % of total, weak < drop1 < full per item (ordering), and per-variant mean.

    python3 bin/enwritegrade.py [--models m1,m2] [--limit N]
"""
import glob, json, random, re, sys, time, urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LS = "http://127.0.0.1:11434/v1/chat/completions"
Z = json.loads((ROOT / "data/grader/rubric.zh.json").read_text(encoding="utf-8"))
VOCAB = set()
for l in open(ROOT / "kb/english/passages.jsonl", encoding="utf-8"):
    VOCAB |= {w.lower() for w in re.findall(r"[A-Za-z]+", json.loads(l).get("text", ""))}


def chat(p, model):
    body = json.dumps({"model": model, "messages": [{"role": "user", "content": p}], "max_tokens": 1500, "temperature": 0}).encode()
    r = urllib.request.Request(LS, body, {"Authorization": "Bearer x", "Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(r, timeout=600))["choices"][0]["message"]["content"]


def essay_of(ans):
    m = re.search(r"possible version[:：]?\s*(.*)", ans, re.I | re.S)
    t = (m.group(1) if m else ans).strip()
    return re.split(r"\n\s*[一二三四五]、|评分|【", t)[0].strip()


def usable(it):
    e = essay_of(it.get("answer") or "")
    w = [x.lower() for x in re.findall(r"[A-Za-z]+", e)]
    return len(w) >= 60 and sum(x not in VOCAB for x in w) / len(w) <= 0.12


def sentences(e):
    return [s for s in re.split(r"(?<=[.!?])\s+", e.strip()) if s]


def inject_errors(text, rate, rnd):
    words = text.split(" ")
    for i in range(len(words)):
        w = words[i]
        if rnd.random() < rate and re.fullmatch(r"[A-Za-z]{3,}[.,]?", w):
            core, tail = re.match(r"([A-Za-z]+)(.*)", w).groups()
            kind = rnd.randrange(3)
            if kind == 0 and core.endswith("ed"):
                core = core[:-2]                          # tense error
            elif kind == 0 and core.endswith("s") and len(core) > 3:
                core = core[:-1]                          # agreement error
            elif kind == 1 and core.lower() in ("the", "a", "an"):
                core = ""                                 # article dropped
            else:
                j = rnd.randrange(1, len(core) - 1); core = core[:j] + core[j + 1:]   # spelling
            words[i] = core + tail
    return " ".join(x for x in words if x)


def variants(it):
    e = essay_of(it["answer"]); rnd = random.Random(it["id"])
    s = sentences(e)
    body = s[1:-1] if len(s) > 4 else s                   # keep greeting / closing lines where present
    k = max(1, len(body) // 3)
    i = len(body) // 3
    drop1 = " ".join(s[:1] + body[:i] + body[i + k:] + s[-1:]) if len(s) > 4 else " ".join(body[:i] + body[i + k:])
    half = " ".join(s[:1] + body[: len(body) // 2] + s[-1:]) if len(s) > 4 else " ".join(body[: len(body) // 2])
    return {"full": e, "drop1": drop1, "errors": inject_errors(e, 1 / 12, rnd), "weak": inject_errors(half, 1 / 6, rnd)}


def grade(it, text, model):
    p = Z["en_write_grade"].replace("{total}", f"{it['score']:g}").replace("{bands}", Z[f"en_write_bands_{int(it['score'])}"]) \
        .replace("{stem}", it["stem"]).replace("{essay}", text)
    for i in range(4):
        try:
            j = json.loads(re.search(r"\{.*\}", chat(p, model), re.S).group(0))
            return float(j["score"])
        except Exception:
            time.sleep(15 * (i + 1))
    return None


def main():
    models = next((a.split("=", 1)[1] for a in sys.argv if a.startswith("--models=")), "claude-opus-5-5").split(",")
    its = []
    for f in sorted(glob.glob(str(ROOT / "kb/english/items/*.jsonl"))):
        for l in open(f, encoding="utf-8"):
            r = json.loads(l)
            if r.get("section") == "writing" and r.get("answer_src") == "official" and r.get("score") in (15.0, 20.0) \
                    and re.match(r"^english\.(bjgk|hd|xc|cy|dc)[.-]", r["id"]) and usable(r):
                its.append(r)
    lim = next((int(a.split("=", 1)[1]) for a in sys.argv if a.startswith("--limit=")), 0)
    if lim:
        its = its[::max(1, len(its) // lim)][:lim]
    out = ROOT / "data/grader/enwrite.probe.json"
    old = json.loads(out.read_text(encoding="utf-8")) if out.exists() and "--resume" in sys.argv else []
    done = {(r["item"], r["variant"], r["model"]) for r in old}
    jobs = [(it, v, t, m) for it in its for v, t in variants(it).items() for m in models if (it["id"], v, m) not in done]
    print("jobs", len(jobs), "kept", len(old), flush=True)
    with ThreadPoolExecutor(3) as ex:   # fewer workers: 6 produced call errors (429) on 13 / 40 opus items
        res = list(ex.map(lambda j: (j[0]["id"], j[0]["score"], j[1], j[3], grade(j[0], j[2], j[3])), jobs))
    rows = old + [dict(item=i, total=t, variant=v, model=m, score=s) for i, t, v, m, s in res if s is not None]
    out.write_text(json.dumps(rows, indent=0), encoding="utf-8")
    for m in models:
        R = [r for r in rows if r["model"] == m]
        by = {}
        for r in R:
            by.setdefault(r["item"], {})[r["variant"]] = r["score"] / r["total"]
        comp = {k: v for k, v in by.items() if all(x in v for x in ("full", "drop1", "errors", "weak"))}
        tri = sum(v["drop1"] < v["full"] and v["errors"] < v["full"] and v["weak"] < v["errors"] for v in comp.values()) / max(1, len(comp))
        print(f"{m}: complete {len(comp)} / {len(by)}  all three in order {tri:.0%}")
        full_ok = sum(v.get("full", 0) >= 0.8 for v in by.values()) / len(by)
        order = sum(v.get("weak", 1) < v.get("drop1", 0) <= v.get("full", 0) + 1e-9 for v in by.values()) / len(by)
        order2 = sum(v.get("weak", 1) < min(v.get("drop1", 0), v.get("errors", 0)) and max(v.get("drop1", 1), v.get("errors", 1)) <= v.get("full", 0) + 1e-9 for v in by.values()) / len(by)
        mean = {k: sum(v[k] for v in by.values() if k in v) / len(by) for k in ("full", "drop1", "errors", "weak")}
        print(f"{m}: items {len(by)}  full >= 80 % of total {full_ok:.0%}  order weak<drop1<=full {order:.0%}  "
              f"weak < both mid <= full {order2:.0%}  mean share " + " ".join(f"{k} {x:.2f}" for k, x in mean.items()))


if __name__ == "__main__":
    main()

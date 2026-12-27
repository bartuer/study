#!/usr/bin/env python3
"""traps: how the WRONG options of Beijing comprehension items are built (owner Feishu 2026-12-27T09:33Z, translated:
"summarise the setting patterns of the options of these comprehension questions in the bank, especially the
distractors, so elimination can use them").

    traps.py build [subject]     # classify the wrong option(s) of every comprehension / appreciation choice item that
                                 # has an official explanation -> data/traps.<subject>.json (cached; one fleet-model call
                                 # per item, the explanation is the evidence -- the model only names the pattern)
    traps.py report [subject]    # counts per trap type and section, 2 real examples each -> stdout (json)

Trap types are fixed (TYPES) so counts are comparable; "other" holds the rest."""
import glob, json, os, sys, urllib.request
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LSERVER = os.environ.get("KB_LSERVER", "http://127.0.0.1:11434/v1/chat/completions")
TYPES = ["subject_swap", "cause_effect", "fabricated", "overgeneralize", "absolute", "time_order", "mistranslate",
         "technique_wrong", "emotion_wrong", "context_wrong", "other"]
PROMPT = """You classify how the WRONG option of a Chinese gaokao reading question was built.  Use the official
explanation as the evidence; do not re-solve.  Trap types (pick 1-2 per wrong option):
subject_swap = attributes words/acts to the wrong person or object (zhang guan li dai);
cause_effect = invents or reverses a cause / purpose / result;
fabricated = adds content the text does not say (wu zhong sheng you);
overgeneralize = narrows or widens the scope, part for whole (yi pian gai quan, kuo da fan wei);
absolute = turns a hedged / partial statement into an absolute one, or exaggerates degree;
time_order = wrong time, sequence or tense (e.g. future as done);
mistranslate = a key word or sentence misread;
technique_wrong = wrong rhetorical / poetic technique named;
emotion_wrong = wrong feeling / attitude / theme of the author or poem;
context_wrong = wrong background, comparison or link to another text;
other.
Return ONLY JSON: [{"option":"C","types":["absolute"],"evidence":"<=30 Chinese characters from the explanation"}]
Question: {stem}
Options:
{choices}
Key: {key}
Official explanation:
{sol}"""


def cache(sub):
    return ROOT / f"data/traps.{sub}.json"


def wanted(it):
    st = it.get("stem") or ""
    return bool(it.get("choices")) and it.get("section") in ("classical-chinese", "poetry") and not any(
        w in st for w in ("\u52a0\u70b9", "\u8bed\u53e5", "\u7ffb\u8bd1", "\u65ad\u53e5"))   # not dotted word / sentence / translate / punctuation


def sol(it):
    return next((s["text"] for s in it.get("solutions") or [] if len(s.get("text") or "") > 40), "")


def chat(prompt):
    body = json.dumps({"model": os.environ.get("TRAPS_MODEL", "gpt-6.1-sol"), "messages": [{"role": "user", "content": prompt}],
                       "temperature": 0}).encode()
    req = urllib.request.Request(LSERVER, body, {"Authorization": "Bearer x", "Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=180))["choices"][0]["message"]["content"]


def build(sub="chinese"):
    items = [json.loads(l) for f in sorted(glob.glob(str(ROOT / f"kb/{sub}/items/*.jsonl"))) for l in open(f, encoding="utf-8")]
    items = [r for r in items if wanted(r) and sol(r)]
    out = json.loads(cache(sub).read_text(encoding="utf-8")) if cache(sub).exists() else {}
    todo = [r for r in items if r["id"] not in out]

    def one(r):
        p = (PROMPT.replace("{stem}", r.get("stem") or "").replace("{choices}", "\n".join(r["choices"]))
             .replace("{key}", str(r.get("answer"))).replace("{sol}", sol(r)[:3000]))
        for _ in range(3):
            try:
                t = chat(p).strip()
                t = t[t.find("["): t.rfind("]") + 1]
                rows = [x for x in json.loads(t) if isinstance(x, dict)]
                for x in rows:
                    x["types"] = [y if y in TYPES else "other" for y in (x.get("types") or ["other"])][:2]
                return r["id"], {"section": r["section"], "stem": r.get("stem"), "key": r.get("answer"), "wrong": rows}
            except Exception:
                continue
        return r["id"], None

    with ThreadPoolExecutor(8) as ex:
        for i, v in ex.map(one, todo):
            if v:
                out[i] = v
    cache(sub).write_text(json.dumps(out, ensure_ascii=False, indent=0) + "\n", encoding="utf-8")
    print(json.dumps({"items": len(items), "classified": len(out), "failed": len(items) - len(out)}))


def report(sub="chinese"):
    d = json.loads(cache(sub).read_text(encoding="utf-8"))
    n, by, ex = Counter(), defaultdict(Counter), defaultdict(list)
    opts = 0
    for i, v in d.items():
        for w in v["wrong"]:
            opts += 1
            for t in w["types"]:
                n[t] += 1; by[v["section"]][t] += 1
                if len(ex[t]) < 2:
                    ex[t].append({"item": i, "option": w.get("option"), "evidence": w.get("evidence")})
    print(json.dumps({"items": len(d), "wrong_options": opts, "types": n.most_common(),
                      "by_section": {s: c.most_common() for s, c in by.items()}, "examples": ex}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    a = sys.argv[1:] or ["report"]
    {"build": build, "report": report}[a[0]](*(a[1:2] or ["chinese"]))

#!/usr/bin/env python3
"""Write an overall description ("intro") into every generated card set (lab/bank/trial/<file>.json).

Owner 2026-11-30T03:55Z (translated from Chinese, with a screenshot of deck.html): "the root is not highlighted, and a
card set lacks an overall description -- there used to be an info button i".  The sample sets carry one, e.g.
lab/bank/cards-ject.json intro: what the root means, how the prefix sets the direction, how to use the cards.

    python3 bin/setintro.py          # one LLM call per set (local lserver), skips sets that already have an intro
    /tmp/tts-venv/bin/python bin/tts.py --lines <(...intros...) --jobs 6   # the page speaks it (printed command)
"""
import json
import os
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TRIAL = ROOT / "lab/bank/trial"
LLM_URL = os.environ.get("STEMS_LLM_URL", "http://127.0.0.1:11434/v1/chat/completions")
MODEL = os.environ.get("STEMS_LLM_MODEL", "gpt-6.1-sol")
SAMPLE = json.loads((ROOT / "lab/bank/cards-ject.json").read_text())["intro"]
PROMPT = """Write the spoken introduction (in Chinese, 50-90 characters, 2-3 sentences, for a narrator) of an English
flash-card set for Chinese high-school students.  {kind_rule}  End with one short sentence on how to use the cards
(hear the Chinese meaning, pick the English word).  Example of the tone for a root set:
{sample}
Set: {name}
{detail}
Words: {words}
Return ONLY the introduction text."""
ROOT_RULE = "Say which word root(s) the set shares, what each root means in Chinese, and that prefixes and suffixes change the direction or the part of speech."
SEM_RULE = "Say what the theme is and what kind of words it collects (things, actions, feelings ...), with one vivid hint."


def llm(prompt):
    body = json.dumps({"model": MODEL, "reasoning_effort": "low", "messages": [{"role": "user", "content": prompt}]}).encode()
    with urllib.request.urlopen(urllib.request.Request(LLM_URL, body, {"content-type": "application/json"}), timeout=300) as r:
        return json.loads(r.read())["choices"][0]["message"]["content"].strip()


def one(f):
    d = json.loads(f.read_text())
    if d.get("intro"):
        return f.name, d["intro"]
    roots = sorted({c.get("root") for c in d["cards"] if c.get("root")})
    detail = ("Roots: " + "; ".join(roots)) if d["kind"] == "root" else f'Theme: {d.get("name_zh", "")} ({d.get("name", "")})'
    p = PROMPT.format(kind_rule=ROOT_RULE if d["kind"] == "root" else SEM_RULE, sample=SAMPLE, name=f'{d.get("name_zh", "")} {d.get("name", "")}',
                      detail=detail, words=", ".join(c["word"] for c in d["cards"]))
    d["intro"] = llm(p).splitlines()[0].strip().strip('"')
    f.write_text(json.dumps(d, ensure_ascii=False))
    return f.name, d["intro"]


def main():
    files = sorted(f for f in TRIAL.glob("[rt]_*.json") if not f.name.endswith(".scenes.json"))
    with ThreadPoolExecutor(6) as ex:
        res = list(ex.map(one, files))
    json.dump([t for _, t in res], open("/tmp/set-intros.json", "w"), ensure_ascii=False)
    for n, t in res[:3]:
        print(n, t)
    print(f"{len(res)} intros; speak them: /tmp/tts-venv/bin/python bin/tts.py --lines /tmp/set-intros.json --jobs 6", file=sys.stderr)


if __name__ == "__main__":
    main()

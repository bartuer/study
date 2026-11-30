#!/usr/bin/env python3
"""Generate ONE card set (a leaf of data/stem-tree.json) with the box's own LLM -- the unit of the full card build.

Owner 2026-11-30T02:18Z (translated from Chinese): "Start a trial run of generating the full card set: pick 20 abstract
root groups and 20 concept groups and run them distributed.  In the end there will be a few hundred words; see how many
resources it actually takes."

Stdlib only, so it runs on any fleet box without the study repo:
    python3 cardgen.py SET.json > CARDS.json          # SET = {"id","kind","name","name_zh","words":[{word,ipa,gloss_zh,split?,root?,meaning?}]}
It calls the LOCAL lserver (http://127.0.0.1:11434, model gpt-6.1-sol, as bin/stems.py), one request per set, and
prints {"id", "cards":[{word, ipa, zh, why, split?}], "_meta":{box, seconds, llm_calls, tokens_in, tokens_out, cpu_s}}.
`bin/cardrun.py` builds the SET inputs, fans them over the fleet and collects the results.
"""
import json
import os
import resource
import socket
import sys
import time
import urllib.request

LLM_URL = os.environ.get("CARDGEN_LLM_URL", "http://127.0.0.1:11434/v1/chat/completions")
MODEL = os.environ.get("CARDGEN_MODEL", "gpt-6.1-sol")
PROMPT = """You write flash cards for Chinese high-school students learning English (gaokao word list).  Card set: {title}.
{kind_rule}
For EVERY word below return one JSON object per line, nothing else:
{{"word": "<as given>", "zh": "<the most common Chinese meaning as in a dictionary, 1-3 senses separated by \uff1b, max 10 characters>", "why": "<ONE Chinese sentence, 18-45 characters, spoken aloud by a narrator: {why_rule}>"}}
Words (word | dictionary gloss{extra_hdr}):
{rows}"""
ROOT_RULE = "Every word shares the word root(s) named in the rows; the prefix gives the direction or manner."
ROOT_WHY = "how root + prefix (+ suffix) build the meaning, naming the root's Chinese meaning, like 'ject \u662f\u6254\uff0cre \u5f80\u56de\u6254\uff1a...' (ject = throw, re = back: throwing back what is handed to you = reject)"
SEM_RULE = "The words share one theme; make each card concrete and visual."
SEM_WHY = "a vivid picture or everyday scene that makes the meaning stick, optionally one collocation in English"


def llm(prompt, timeout=600):
    body = json.dumps({"model": MODEL, "reasoning_effort": "low", "messages": [{"role": "user", "content": prompt}]}).encode()
    req = urllib.request.Request(LLM_URL, body, {"content-type": "application/json"})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read())
        except Exception as e:                       # noqa: BLE001 -- 429/5xx push-back: back off and retry
            if attempt == 3:
                raise
            time.sleep(10 * (attempt + 1))
            print(f"cardgen: retry {attempt + 1}: {e}", file=sys.stderr)


def jsonl(text):
    out = []
    for line in text.splitlines():
        line = line.strip().rstrip(",")
        if line.startswith("{"):
            try:
                out.append(json.loads(line))
            except ValueError:
                pass
    return out


def make(S):
    t0, calls, tin, tout = time.time(), 0, 0, 0
    is_root = S["kind"] == "root"
    rows = "\n".join(f'{w["word"]} | {w.get("gloss_zh", "")}' + (f' | root {w["root"]} = {w.get("meaning", "")}, split {w.get("split", "")}' if is_root else "")
                     for w in S["words"])
    p = PROMPT.format(title=f'{S.get("name_zh") or ""} {S["name"]}'.strip(), kind_rule=ROOT_RULE if is_root else SEM_RULE,
                      why_rule=ROOT_WHY if is_root else SEM_WHY, extra_hdr=" | root = meaning, split" if is_root else "", rows=rows)
    want = {w["word"] for w in S["words"]}
    got = {}
    for _ in range(2):                                # one call per set; a second call only for words it dropped
        missing = [w for w in S["words"] if w["word"] not in got]
        if not missing:
            break
        if len(missing) < len(S["words"]):
            p = p.split("Words (")[0] + "Words (" + p.split("Words (")[1].split("\n")[0] + "\n" + "\n".join(
                l for l in rows.splitlines() if l.split(" | ")[0] in {w["word"] for w in missing})
        r = llm(p); calls += 1
        u = r.get("usage") or {}; tin += u.get("prompt_tokens", 0); tout += u.get("completion_tokens", 0)
        for o in jsonl(r["choices"][0]["message"]["content"]):
            if o.get("word") in want and o.get("zh") and o.get("why"):
                got[o["word"]] = o
    cards = []
    for w in S["words"]:
        o = got.get(w["word"])
        if not o:
            continue
        c = {"word": w["word"], "ipa": w.get("ipa", ""), "zh": o["zh"].strip(), "why": o["why"].strip()}
        if w.get("split"):
            c["split"] = w["split"]
        if w.get("root"):
            c["root"] = w["root"]
        cards.append(c)
    ru = resource.getrusage(resource.RUSAGE_SELF)
    return {"id": S["id"], "kind": S["kind"], "name": S["name"], "name_zh": S.get("name_zh", ""), "cards": cards,
            "_meta": {"box": socket.gethostname(), "model": MODEL, "seconds": round(time.time() - t0, 1), "llm_calls": calls,
                      "tokens_in": tin, "tokens_out": tout, "cpu_s": round(ru.ru_utime + ru.ru_stime, 2),
                      "max_rss_mb": round(ru.ru_maxrss / 1024, 1), "words_in": len(S["words"]), "cards_out": len(cards)}}


if __name__ == "__main__":
    S = json.load(open(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1] != "-" else sys.stdin)
    print(json.dumps(make(S), ensure_ascii=False))

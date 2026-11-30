#!/usr/bin/env python3
"""Sort a chunk of list words into human-activity PLACES (picture-dictionary scenes) with the box's own LLM.

Owner 2026-11-30T06:31Z (translated from Chinese): "I remember a dictionary that organised nouns by scene -- a pharmacy,
a library and so on.  We can organise the vocabulary the same way, by scenes of human activity; then one scene model
demonstrates many words, e.g. a bank.  Use LEGO: the basic principle is to use LEGO wherever LEGO can be used."

Stdlib only (runs on a fleet box like cardgen.py):  python3 placegen.py CHUNK.json > OUT.json
CHUNK = {"id", "places": {id: "english name | chinese"}, "words": [[word, gloss_zh], ...]}
Each word gets ONE place id where a learner would naturally meet / see / do it, or "none" for words with no
physical scene (function words, most abstract words); plus "show": a 2-6 word English description of what in that
scene stands for the word (the object, person or action to point at).
"""
import json
import os
import socket
import sys
import time
import urllib.request

LLM_URL = os.environ.get("CARDGEN_LLM_URL", "http://127.0.0.1:11434/v1/chat/completions")
MODEL = os.environ.get("CARDGEN_MODEL", "gpt-6.1-sol")
PROMPT = """A picture dictionary groups words by PLACES of everyday human activity, so one 3D scene of the place can
show many words.  Places (id | name):
{places}
For EVERY word below choose the ONE place where a Chinese high-school student would most naturally see, meet or do
it, and say what in that scene shows it.  Use "none" when the word has no physical scene (function words, most
abstract or grammatical words); do not force a word into a place.
One JSON object per line, nothing else: {{"w": "<word>", "p": "<place id or none>", "show": "<2-6 English words: the object / person / action in the scene>"}}
Words (word | gloss):
{rows}"""


def llm(prompt):
    body = json.dumps({"model": MODEL, "reasoning_effort": "low", "messages": [{"role": "user", "content": prompt}]}).encode()
    for attempt in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(LLM_URL, body, {"content-type": "application/json"}), timeout=900) as r:
                return json.loads(r.read())
        except Exception as e:                       # noqa: BLE001
            if attempt == 3:
                raise
            print(f"placegen: retry {attempt + 1}: {e}", file=sys.stderr); time.sleep(10 * (attempt + 1))


def main():
    C = json.load(open(sys.argv[1]))
    t0, calls, tin, tout, out = time.time(), 0, 0, 0, {}
    places = "\n".join(f"{k} | {v}" for k, v in C["places"].items())
    for _ in range(3):
        todo = [w for w in C["words"] if w[0] not in out]
        if not todo:
            break
        r = llm(PROMPT.format(places=places, rows="\n".join(f"{w} | {g}" for w, g in todo))); calls += 1
        u = r.get("usage") or {}; tin += u.get("prompt_tokens", 0); tout += u.get("completion_tokens", 0)
        for line in r["choices"][0]["message"]["content"].splitlines():
            line = line.strip().rstrip(",")
            if not line.startswith("{"):
                continue
            try:
                o = json.loads(line)
            except ValueError:
                continue
            if o.get("w") in {w for w, _ in todo} and (o.get("p") in C["places"] or o.get("p") == "none"):
                out[o["w"]] = {"p": o["p"], "show": str(o.get("show", ""))[:60]}
    print(json.dumps({"id": C["id"], "words": out, "_meta": {"box": socket.gethostname(), "seconds": round(time.time() - t0, 1),
                      "llm_calls": calls, "tokens_in": tin, "tokens_out": tout, "in": len(C["words"]), "out": len(out)}}, ensure_ascii=False))


if __name__ == "__main__":
    main()

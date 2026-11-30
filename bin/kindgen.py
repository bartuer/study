#!/usr/bin/env python3
"""Classify a chunk of list words by what a 3D scene can show (owner 2026-11-30T06:41Z, see bin/kinds.py).

Stdlib only, runs on a fleet box:  python3 kindgen.py CHUNK.json > OUT.json
CHUNK = {"id", "words": [[word, gloss_zh, place_or_none], ...], "models": [names in lab/props]}
Per word: kind, and for concrete nouns whether ONE physical object shows it and which library model fits (or none).
"""
import json
import os
import socket
import sys
import time
import urllib.request

LLM_URL = os.environ.get("CARDGEN_LLM_URL", "http://127.0.0.1:11434/v1/chat/completions")
MODEL = os.environ.get("CARDGEN_MODEL", "gpt-6.1-sol")
KINDS = ["object", "animal", "plant_food", "person", "place", "body", "vehicle", "action", "quality", "abstract", "function", "name"]
PROMPT = """Classify English words of the Chinese gaokao list by what a 3D picture can show.  kind is ONE of:
object (a man-made thing you can hold or place: cup, desk, laptop), animal, plant_food (plants, fruit, dishes,
drinks), person (people by role / relation: doctor, aunt), place (a building or area: bank, park), body (body part),
vehicle, action (a verb you can act out), quality (adjective / adverb you can show: big, red, quickly), abstract
(a noun or verb with no physical form: idea, freedom, decide), function (grammar words: the, of, although), name
(proper nouns: China, Monday, Christmas).
"single": true when ONE physical model can show the word on its own (cup, dog, doctor, car; NOT idea, run, big).
"model": the closest name from this 3D model library if one fits the word well, else "none":
{models}
One JSON object per line, nothing else: {{"w": "<word>", "kind": "<kind>", "single": true|false, "model": "<name or none>"}}
Words (word | gloss | everyday place):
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
            print(f"kindgen: retry {attempt + 1}: {e}", file=sys.stderr); time.sleep(10 * (attempt + 1))


def main():
    C = json.load(open(sys.argv[1]))
    models = set(C["models"])
    t0, calls, tin, tout, out = time.time(), 0, 0, 0, {}
    for _ in range(3):
        todo = [w for w in C["words"] if w[0] not in out]
        if not todo:
            break
        r = llm(PROMPT.format(models=", ".join(C["models"]), rows="\n".join(f"{w} | {g} | {p}" for w, g, p in todo))); calls += 1
        u = r.get("usage") or {}; tin += u.get("prompt_tokens", 0); tout += u.get("completion_tokens", 0)
        names = {w for w, _, _ in todo}
        for line in r["choices"][0]["message"]["content"].splitlines():
            line = line.strip().rstrip(",")
            if not line.startswith("{"):
                continue
            try:
                o = json.loads(line)
            except ValueError:
                continue
            if o.get("w") in names and o.get("kind") in KINDS:
                out[o["w"]] = {"kind": o["kind"], "single": bool(o.get("single")), "model": o.get("model") if o.get("model") in models else None}
    print(json.dumps({"id": C["id"], "words": out, "_meta": {"box": socket.gethostname(), "seconds": round(time.time() - t0, 1),
                      "llm_calls": calls, "tokens_in": tin, "tokens_out": tout, "in": len(C["words"]), "out": len(out)}}, ensure_ascii=False))


if __name__ == "__main__":
    main()

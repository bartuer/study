#!/usr/bin/env python3
"""Write a 3D SCENE (lab/scene3d.js vocabulary) + an English example for every card of one set, with the box's own LLM.

Owner 2026-11-30T03:19Z (translated from Chinese): "the cards must be of the quality of the noun and root sample sets";
03:20Z: "one empty-shell set is meaningless".  The sample cards (lab/bank/cards-food.json, cards-ject.json) have, per
word: meaning, a narrated explanation, AND a 3D back that shows the meaning.  The trial sets (bin/cardgen.py) had only
the first two.  This adds the third for concept sets: per card {scene:{objects:[...]}, example_en, example_zh}.

Stdlib only; runs on a fleet box like cardgen.py:
    python3 scenegen.py SET.json > SET.scenes.json        # SET = lab/bank/trial/<file>.json
Validation is local and strict: unknown types/poses/anims are dropped, coordinates clamped to the stage, 2-8 objects,
a card whose scene is empty after cleaning is retried once.  Prints {"id", "scenes":{word: {...}}, "_meta":{...}}.
"""
import json
import os
import socket
import sys
import time
import urllib.request

LLM_URL = os.environ.get("CARDGEN_LLM_URL", "http://127.0.0.1:11434/v1/chat/completions")
MODEL = os.environ.get("CARDGEN_MODEL", "gpt-6.1-sol")
TYPES = ["person", "box", "ball", "cylinder", "cone", "ring", "heart", "star", "arrow", "cloud", "tree", "house", "table",
         "chair", "book", "door", "sign", "coin", "flag", "mountain", "water", "sun", "moon", "rain", "bubble", "text"]
POSES = ["stand", "walk", "run", "sit", "arms_up", "wave", "point", "hug", "bow", "cry", "think", "lie", "jump", "kneel", "shrug"]
ANIMS = ["bob", "spin", "pulse", "shake", "float", "fall", "grow", "move", "blink"]
COLORS = ["red", "orange", "yellow", "green", "blue", "purple", "pink", "brown", "grey", "black", "white", "gold", "teal", "navy"]
MODELS = []   # filled from lab/props/manifest.json (passed in the set file as "_models" when run on a fleet box)
PROMPT = """You design tiny animated 3D scenes that SHOW the meaning of English words for Chinese students (theme: {theme}).
A renderer draws the scene from JSON objects; it has ONLY these building blocks:
  types: {types}
  person poses: {poses}
  anims: {anims} ("move" needs "to":[x,y,z])
  colors: {colors}
Stage: x from -3 to 3 (left/right), z from -2 to 2 (back/front), y up (0 = ground; sun/moon/cloud/star float at y 2-3).
"label" puts a short tag over an object (use it sparingly, max 1 per scene, Chinese or English, <= 6 chars); "sign",
"bubble" (speech bubble) and "text" show their label as content.
REAL 3D MODELS (owner: "the models are far too simple, boring" -> use these, not primitives): an object may be
{{"model": "<name>", "at": [...], "anim": ..., "size": ...}} with a name from this list (CC0 Kenney models):
{models}
Rules: 2-7 objects; AT LEAST TWO objects must be real models from the list; a person only when a human is really
needed (at most 2 people), pick props, animals, food, vehicles, buildings, nature instead of more figures; the scene
must make THIS word's meaning recognisable without reading (objects + poses + motion), and differ from the other
words of the set; never just write the word itself as the only content.
Also give a natural short English example sentence (6-12 words, gaokao level) with its Chinese translation.
For EVERY word return one JSON object per line, nothing else:
{{"word": "...", "scene": {{"objects": [{{"type": "person", "at": [-1, 0, 0], "pose": "cry", "color": "blue"}}, ...]}}, "example_en": "...", "example_zh": "..."}}
Words (word | Chinese meaning | narration):
{rows}"""


def llm(prompt, timeout=900):
    body = json.dumps({"model": MODEL, "reasoning_effort": "low", "messages": [{"role": "user", "content": prompt}]}).encode()
    req = urllib.request.Request(LLM_URL, body, {"content-type": "application/json"})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read())
        except Exception as e:                       # noqa: BLE001 -- lserver push-back: back off, retry
            if attempt == 3:
                raise
            print(f"scenegen: retry {attempt + 1}: {e}", file=sys.stderr)
            time.sleep(10 * (attempt + 1))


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


def clamp(v, lo, hi):
    try:
        return max(lo, min(hi, float(v)))
    except (TypeError, ValueError):
        return 0.0


def clean(scene):
    objs = []
    for o in (scene or {}).get("objects", [])[:8]:
        if not isinstance(o, dict):
            continue
        if o.get("model") in MODELS:
            o.setdefault("type", "box")                        # kscene.js draws the model; type is the primitive fallback
        elif o.get("type") not in TYPES:
            continue
        at = o.get("at") or [0, 0, 0]
        at = [at[0], 0, at[1]] if len(at) == 2 else (list(at) + [0, 0, 0])[:3]
        c = {"type": o["type"], "at": [clamp(at[0], -3, 3), clamp(at[1], 0, 3.2), clamp(at[2], -2, 2)]}
        if o.get("pose") in POSES and o["type"] == "person":
            c["pose"] = o["pose"]
        if o.get("anim") in ANIMS:
            c["anim"] = o["anim"]
            if o["anim"] == "move":
                to = o.get("to") or []
                if len(to) >= 2:
                    to = [to[0], 0, to[1]] if len(to) == 2 else to[:3]
                    c["to"] = [clamp(to[0], -3, 3), clamp(to[1], 0, 3.2), clamp(to[2], -2, 2)]
                else:
                    del c["anim"]
        if o.get("color") in COLORS:
            c["color"] = o["color"]
        if o.get("label"):
            c["label"] = str(o["label"])[:8]
        if o.get("size"):
            c["size"] = clamp(o["size"], .4, 2)
        if o.get("rot") is not None:
            c["rot"] = clamp(o["rot"], -180, 180)
        if o.get("model") in MODELS:
            c["model"] = o["model"]
        objs.append(c)
    labels = [o for o in objs if o.get("label") and o["type"] not in ("sign", "bubble", "text")]
    for o in labels[1:]:
        del o["label"]
    return {"objects": objs}


def make(S):
    t0, calls, tin, tout = time.time(), 0, 0, 0
    rows_all = {c["word"]: f'{c["word"]} | {c["zh"]} | {c["why"]}' for c in S["cards"]}
    out = {}
    for _ in range(3):
        todo = [w for w in rows_all if w not in out]
        if not todo:
            break
        p = PROMPT.format(theme=f'{S.get("name_zh", "")} {S.get("name", "")}'.strip(), types=", ".join(TYPES), poses=", ".join(POSES),
                          anims=", ".join(ANIMS), colors=", ".join(COLORS), models=", ".join(MODELS), rows="\n".join(rows_all[w] for w in todo))
        r = llm(p); calls += 1
        u = r.get("usage") or {}; tin += u.get("prompt_tokens", 0); tout += u.get("completion_tokens", 0)
        for o in jsonl(r["choices"][0]["message"]["content"]):
            w = o.get("word")
            if w in rows_all and w not in out:
                sc = clean(o.get("scene"))
                if len(sc["objects"]) >= 2 and sum(1 for x in sc["objects"] if x.get("model")) >= 2 and o.get("example_en"):
                    out[w] = {"scene": sc, "example_en": str(o["example_en"])[:160], "example_zh": str(o.get("example_zh", ""))[:120]}
    return {"id": S["id"], "scenes": out,
            "_meta": {"box": socket.gethostname(), "model": MODEL, "seconds": round(time.time() - t0, 1), "llm_calls": calls,
                      "tokens_in": tin, "tokens_out": tout, "cards": len(rows_all), "scenes": len(out)}}


if __name__ == "__main__":
    S = json.load(open(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1] != "-" else sys.stdin)
    MODELS[:] = S.get("_models") or []
    if not MODELS:
        mf = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "lab", "props", "manifest.json")
        if os.path.exists(mf):
            MODELS[:] = sorted(json.load(open(mf))["models"])
    print(json.dumps(make(S), ensure_ascii=False))

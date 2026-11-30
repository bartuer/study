#!/usr/bin/env python3
"""One LEGO place per LEGO deck of data/decks.json (plan 05 C.2): every word = one small vignette on a baseplate grid.

    python3 bin/legodeck.py [--only p_zoo_0,...]      # -> lab/lego/<file>.mpd + <file>.spots.json + <file>.words.json

1. MAP (local lserver, gpt-6.1-sol): per word pick ONE vignette from a fixed catalogue of LDraw.org parts that exist in
   /tmp/ldraw (checked at start): a minifig (hat/hair, torso and leg colours, beard, a prop next to it), a group of
   minifigs (couple, team, queue), an animal mould, or a brick-built thing (house, cage, tree, flag, car ...).  A word
   the catalogue cannot show gets null: it stays a chip (hear + read) but is not asked in the tap quiz.
2. BUILD: bin/legoscene.py Scene -- each vignette in its own 5x5-stud cell of a 32x32 baseplate, its parts recorded as
   the word's spot; bin/ldraw-pack.mjs packs the .ldr into one .mpd (one fetch on the iPad).
lab/legoplace.html?set=<file> loads it through lab/placeui.js (learn: tap a word -> ring + glide; quiz: hear the
English word, tap the thing).
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import legoscene as L  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "lab/lego"
LLM_URL = os.environ.get("STEMS_LLM_URL", "http://127.0.0.1:11434/v1/chat/completions")
MODEL = os.environ.get("STEMS_LLM_MODEL", "gpt-6.1-sol")

HAT = {"none": None, "short hair": "62810", "male hair": "3901", "tousled hair": "40233", "combed hair": "92081",
       "long curly hair": "11255", "ponytail": "15427", "pigtails": "3625", "shoulder-length hair": "4530",
       "police hat": "3624", "construction helmet": "3833", "fire helmet": "3834", "captain hat": "12895",
       "cap": "86035", "beanie": "10164", "crown": "71015", "tiara": "33322", "wizard hat": "6131", "top hat": "3878",
       "cowboy hat": "3629", "wide flat hat": "30167", "pith helmet": "30172", "knight helmet": "3896"}
PROP = {"none": None, "key": "40359a", "ring": "11010", "camera": "30089a", "suitcase": "4449-f1", "gun": "30132",
        "trophy": "10172", "microphone": "90370p01", "book": "24093", "magnifying glass": "10830", "sword": "3847",
        "shield": "3846", "staff": "95049", "goblet": "2343", "radio": "3962b", "backpack": "2524", "crowbar": "92585",
        "apple": "33051", "loudhailer": "4349", "frying pan": "4528", "chest": "30150", "flag": "2335",
        "barrel": "2489", "rubbish bin": "92926"}
ANIMAL = {"cow": "64452p02", "ox": "64452p01", "horse": "4493c01", "pig": "87621p01", "lamb": "1569p01",
          "goat": "95341p01", "chicken": "95342p01", "duck": "49661p01", "frog": "33320", "rabbit": "29685p01",
          "dog": "93088", "cat": "11602", "bear": "14732", "lion": "14734", "monkey": "14736", "seal": "3399",
          "shark": "14518c01", "snake": "30115", "wolf": "48812", "eagle": "11467p01", "camel": "88291p01",
          "crocodile": "18904c01", "turtle": "11603", "dolphin": "13392p01", "seagull": "12891p01", "crow": "13665",
          "squirrel": "11568p01", "beetle": "95827"}
THING = ["house", "tall building", "castle", "pyramid", "cage", "beehive", "tree", "fence", "flag", "car", "garage",
         "wall", "gate", "field", "water", "sand", "firewood", "table", "chair", "bench", "podium", "window", "door",
         "box", "barrel", "sign"]
COLOR = {"red": 4, "blue": 1, "yellow": 14, "green": 2, "black": 0, "white": 15, "brown": 70, "tan": 19, "grey": 71,
         "dark grey": 72, "orange": 25, "purple": 85, "pink": 5, "dark red": 320, "azure": 321, "gold": 297}
PROMPT = """A LEGO scene teaches English words: each word is shown by ONE small vignette made of real LEGO parts; a
student hears the word and taps the vignette.  Deck: {title}.  Words: {words}
For EVERY word choose one vignette from this catalogue, and make vignettes of different words easy to tell apart
(different hats, colours, props; a family word like grandma = grey hair; a baby = a small figure):
  {{"t":"figure","hat":<one of {hats}>,"torso":<colour>,"legs":<colour>,"beard":true|false,"prop":<one of {props}>}}
  {{"t":"group","n":2-4,"hat":...,"torso":...,"legs":...}}       (couple, crew, team, audience, queue ...)
  {{"t":"animal","a":<one of {animals}>}}
  {{"t":"thing","what":<one of {things}>,"color":<colour>}}
  null   ONLY when none of these can show the word at all (a feeling, a body part like nose or tear)
Prefer showing: a person word (competitor, sponsor, record holder, victim, suspect, tutor ...) = a figure with a telling
hat/colour/prop; an event or prize (match = a group of two teams, medal / gold medal = a figure holding a trophy in
gold, stadium = a podium) -- a near picture is better than none.
colours: {colors}
Return JSON only: {{"<word>": <vignette or null>, ...}} with every word as a key exactly as given."""


def llm(prompt):
    body = json.dumps({"model": MODEL, "reasoning_effort": "low", "messages": [{"role": "user", "content": prompt}]}).encode()
    for k in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(LLM_URL, body, {"content-type": "application/json"}), timeout=300) as r:
                return json.loads(r.read())["choices"][0]["message"]["content"]
        except Exception:   # noqa: BLE001
            if k == 3:
                raise
            time.sleep(8 * (k + 1))


def plan(d):
    txt = llm(PROMPT.format(title=f'{d["title_en"]} / {d["title_zh"]}', words=", ".join(d["words"]), hats=list(HAT),
                            props=list(PROP), animals=list(ANIMAL), things=THING, colors=list(COLOR)))
    return json.loads(re.search(r"\{.*\}", txt, re.S).group(0))


def col(c, default=4):
    return COLOR.get(str(c).lower(), default)


def figure(s, x, z, v, turn=0):
    hat = HAT.get(v.get("hat"), "62810")
    hair_c = 71 if v.get("hat") in ("short hair", "male hair", "tousled hair", "combed hair", "long curly hair", "ponytail",
                                     "pigtails", "shoulder-length hair") and v.get("grey") else {"crown": 297, "tiara": 297,
                                     "police hat": 0, "construction helmet": 14, "fire helmet": 4, "captain hat": 15,
                                     "top hat": 0, "wizard hat": 1, "knight helmet": 71}.get(v.get("hat"), 70)
    if v.get("hair_color"):
        hair_c = col(v["hair_color"], hair_c)
    s.minifig(x, 0, z, turn, torso=col(v.get("torso"), 4), legs=col(v.get("legs"), 1), hair=hat, hair_c=hair_c)
    if v.get("beard"):
        s.part("6132", 70, [x, -96, z], L.rot_y(turn))
    p = PROP.get(v.get("prop"))
    if p:
        s.on(p, {"10172": 297, "2343": 297, "11010": 297, "40359a": 297, "2335": 4, "30150": 70, "2489": 70}.get(p, 0), x + 30, z - 10)


def thing(s, x, z, what, c):
    on = s.on
    if what in ("house", "garage", "tall building"):
        h = 6 if what == "tall building" else 3
        for r in range(h):
            on("3001", c, x, z, -24 * r)
        on("3039", 320 if what != "tall building" else 72, x, z, -24 * h)
        if what == "garage":
            on("3010", 72, x, z - 30, 0)
    elif what == "castle":
        for dx in (-20, 20):
            for r in range(4):
                on("3005", 71, x + dx, z, -24 * r)
        on("3010", 71, x, z + 20, 0); on("3010", 71, x, z + 20, -24); on("2335", 4, x, z, -96)
    elif what == "pyramid":
        on("3031", 19, x, z, 0); on("3039", 19, x - 10, z - 10, -8); on("3039", 19, x + 10, z + 10, -8)
        on("3039", 19, x + 10, z - 10, -8); on("3039", 19, x - 10, z + 10, -8)
    elif what == "cage":
        on("3031", 72, x, z, 0)
        for dx in (-30, 30):
            for dz in (-30, 30):
                on("2453a", 0, x + dx, z + dz, -8)
        on("3031", 72, x, z, -128)
    elif what == "beehive":
        on("35574", 14, x, z, 0)
    elif what == "tree":
        on("2435", 2, x, z, 0)
    elif what == "fence":
        on("3633", 70, x, z, 0)
    elif what == "flag":
        on("3957a", 71, x, z, 0); s.part("2335", c, [x + 10, -96, z])
    elif what == "car":
        on("6157", 0, x, z - 20, 0); on("6157", 0, x, z + 20, 0)
        on("3020", c, x, z, -16); on("3004", 0, x, z, -24); on("3001", c, x, z + 10, -24)
    elif what in ("wall", "gate", "door", "window"):
        on("3010", c, x, z, 0); on("3010", c, x, z, -24)
        if what == "window":
            on("60592", 15, x, z - 10, -48)
        if what == "door" or what == "gate":
            on("3004", 70, x, z - 12, -48)
    elif what in ("field", "water", "sand"):
        on("3031", {"field": 2, "water": 1, "sand": 19}[what], x, z, 0)
        if what == "field":
            for dx in (-20, 20):
                on("6255", 2, x + dx, z, -8)
    elif what == "firewood":
        for r, dz in ((0, -10), (0, 10), (-8, 0)):
            on("30136", 70, x, z + dz, r)
    elif what in ("table", "bench", "podium"):
        on("3005", 70, x - 20, z, 0); on("3005", 70, x + 20, z, 0); on("3020", c if what == "podium" else 70, x, z, -24)
    elif what == "chair":
        on("4079", c, x, z, 0)
    elif what == "box":
        on("30150", 70, x, z, 0)
    elif what == "barrel":
        on("2489", 70, x, z, 0)
    elif what == "sign":
        on("3957a", 71, x, z, 0); s.part("4864a", 15, [x, -80, z])
    else:
        return False
    return True


def build(d, P):
    s = L.Scene(f'{d["file"]} -- {d["title_en"]} (plan 05 C.2, bin/legodeck.py)')
    s.part("3811", 2, [0, 0, 0])                                  # 32x32 baseplate
    words = [w for w in d["words"] if isinstance(P.get(w), dict)]
    n = len(words); cols = 5 if n <= 25 else 6; cell = 600 // cols
    used = []
    for i, w in enumerate(words):
        v = P[w]; x = -300 + cell // 2 + (i % cols) * cell; z = 300 - cell // 2 - (i // cols) * cell
        s.spot(w)
        try:
            t = v.get("t")
            if t == "figure":
                figure(s, x, z, v)
            elif t == "group":
                k = max(2, min(4, int(v.get("n", 2))))
                for j in range(k):
                    figure(s, x - 30 * (k - 1) / 2 + 30 * j, z, {**v, "prop": "none"})
            elif t == "animal" and v.get("a") in ANIMAL:
                p = ANIMAL[v["a"]]; s.on(p, {"3399": 71, "14518c01": 71, "30115": 2, "48812": 71, "14732": 70, "14734": 14,
                                              "14736": 70, "11602": 0, "88291p01": 19, "18904c01": 2, "11603": 2,
                                              "13392p01": 71, "12891p01": 15, "13665": 0, "11568p01": 70, "95827": 0,
                                              "11467p01": 70}.get(p, 15), x, z)
            elif t == "thing" and thing(s, x, z, v.get("what"), col(v.get("color"), 4)):
                pass
            else:
                s.spot(None); continue
            used.append(w)
        except Exception as e:   # noqa: BLE001 -- a part the bbox walker cannot read: drop that word only
            print(f"legodeck: {d['file']} {w}: {e}", file=sys.stderr)
    s.spot(None)
    ldr = OUT / f'{d["file"]}.ldr'; s.save(str(ldr))
    subprocess.run(["node", str(ROOT / "bin/ldraw-pack.mjs"), L.LDRAW, str(ldr), str(OUT / f'{d["file"]}.mpd')], check=True,
                   capture_output=True)
    ldr.unlink()
    sp = OUT / f'{d["file"]}.spots.json'
    (OUT / f'{d["file"]}.words.json').write_text(json.dumps({"deck": d["id"], "plan": {w: P.get(w) for w in d["words"]},
                                                             "shown": used}, ensure_ascii=False))
    return {"deck": d["file"], "words": len(d["words"]), "shown": len(used), "spots": len(json.loads(sp.read_text())) if sp.exists() else 0,
            "kb": (OUT / f'{d["file"]}.mpd').stat().st_size // 1024}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="")
    ap.add_argument("--replan", action="store_true")
    a = ap.parse_args()
    missing = [p for p in [*HAT.values(), *PROP.values(), *ANIMAL.values()] if p and not L._index().get(p.lower() + ".dat")]
    if missing:
        raise SystemExit(f"legodeck: parts not in {L.LDRAW}: {missing}")
    ds = [d for d in json.loads((ROOT / "data/decks.json").read_text())["decks"] if d["form"] == "lego"]
    if a.only:
        ds = [d for d in ds if d["file"] in a.only.split(",")]

    def one(d):
        wf = OUT / f'{d["file"]}.words.json'
        P = json.loads(wf.read_text())["plan"] if wf.exists() and not a.replan else plan(d)
        r = build(d, P); print(json.dumps(r), flush=True); return r

    with ThreadPoolExecutor(4) as ex:
        res = list(ex.map(one, ds))
    print(json.dumps({"decks": len(res), "words": sum(r["words"] for r in res), "shown": sum(r["shown"] for r in res)}))


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Hand-drawn place illustrations with hotspots (owner 2026-11-30, translated from Chinese): 07:52Z "the 3D scenes may
have rendering problems; our Aliyun API has image models -- would a generated hand-drawn illustration display much
faster?"; 07:53Z "redo the kitchen example as a hand-drawn illustration instead of the LEGO 3D model, run the
experiment"; 08:03Z "I still want to see how a 2D illustration from the image engine looks".

    python3 bin/illus.py kitchen [--model wan2.7-image]      # draw + locate -> lab/illus/kitchen.{webp,json}
    python3 bin/illus.py bank --model qwen-image-3.0-pro

1. DRAW: the owner's Aliyun Token Plan (key in .api_key/ali.md, never printed) -> wan2.7-image (or qwen-image-3.0-pro),
   one prompt listing every object the place must show, hand-drawn picture-book style, no text in the picture.
2. LOCATE: qwen4-max (vision; MEASURED 08:3xZ on a synthetic image: exact pixel boxes) is shown the picture and asked
   for a box per word, normalised 0..1000; a word it cannot see gets null and is left out of the page.
3. Writes lab/illus/<place>.webp (1024 px, small for the iPad) and <place>.json {image, model, prompt, words: [{word,
   box:[x0,y0,x1,y1] in 0..1 of the image}]}.  lab/illus.html?p=<place> shows it.
"""
import argparse
import base64
import io
import json
import re
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "lab/illus"
# plan 16 P.2: the host comes with the key (bin/aliyun.py: pay-as-you-go on dashscope first, the Token Plan second)

# place -> (scene sentence, word -> what to draw for it).  Only words a single drawn object can show.
PLACES = {
    "kitchen": ("a warm family kitchen seen from the front, a counter along the back wall and a small table in front", {
        "fridge": "a tall refrigerator at the left", "cupboard": "wall cupboards above the counter",
        "stove": "a gas stove with a blue flame", "pot": "a cooking pot on the stove", "lid": "a lid on the pot",
        "pan": "a frying pan on the stove", "kettle": "a kettle with steam", "sink": "a sink with a tap and running water",
        "knife": "a knife on a chopping board", "onion": "an onion on the chopping board",
        "garlic": "garlic on the chopping board", "oil": "a bottle of cooking oil", "salt": "a salt shaker",
        "sugar": "a jar labelled SUGAR", "jar": "a glass jar of honey", "toast": "a toaster with toast popping up",
        "egg": "a bowl of eggs on the table", "milk": "a glass of milk on the table", "bread": "a loaf of bread",
        "pie": "a pie on the table", "cookie": "a plate of cookies", "flour": "a bag of flour",
        "a garbage can": "a garbage can by the counter", "cook": "a cook in an apron stirring the pot",
        "rag": "a cloth hanging on the oven door", "thermos": "a thermos flask on the counter",
        "bacon": "bacon in the frying pan", "water": "water running from the tap"}),
    # owner 08:50Z (translated): "as a test, besides the kitchen add a bank"; 09:00Z "this (kitchen2d) design largely
    # removes the boundary problem, because the view is almost straight-on, with no perspective" -> same frontal style
    "bank": ("the inside of a small bank seen straight from the front, flat frontal view with no perspective, a long "
             "counter across the middle with two service windows", {
        "counter": "a long service counter", "window": "a glass service window on the counter", "clerk": "a bank clerk "
        "behind the counter", "customer": "a customer at the counter", "queue": "three people standing in a queue",
        "computer": "a computer on the counter", "cash": "a stack of paper money on the counter", "coin": "a small pile "
        "of gold coins", "safe": "a big steel safe with a round dial", "gold": "gold bars inside the open safe",
        "card": "a bank card in a hand", "form": "a paper form on a small desk", "pen": "a pen on a chain on the desk",
        "signature": "a person signing the form", "wallet": "a brown wallet", "clock": "a round wall clock",
        "door": "a glass entrance door", "guard": "a security guard in uniform by the door", "camera": "a security "
        "camera on the wall", "plant": "a potted plant", "chair": "a row of waiting chairs", "sign": "a sign above the "
        "counter with a coin symbol", "receipt": "a small paper receipt", "envelope": "an envelope",
        "telephone": "a desk telephone"}),
}
STYLE = ("hand-drawn children's picture-book illustration, soft coloured pencil and watercolour, clean outlines, warm "
         "light, every object clearly separated and easy to point at, front view, no text, no letters, no labels")


def post(path, body, model, units, timeout=180):
    """one Aliyun call with the first usable key (bin/aliyun.py) + one ledger row (plan 16 P.3)"""
    import aliyun
    return aliyun.post(path, body, script="illus", model=model, units=units, timeout=timeout)


def draw(prompt, model, size="1024*1024"):
    """-> png bytes.  MEASURED 08:2xZ: wan2.7-image 17 s, qwen-image-3.0-pro 60 s for 1024x1024."""
    r = post("/api/v1/services/aigc/multimodal-generation/generation",
             {"model": model, "input": {"messages": [{"role": "user", "content": [{"text": prompt}]}]}, "parameters": {"size": size}},
             model, {"images": 1})
    url = next(c["image"] for c in r["output"]["choices"][0]["message"]["content"] if c.get("image"))
    return urllib.request.urlopen(url, timeout=60).read()


def locate(png, things, model="qwen4-max"):
    """{word: [x0,y0,x1,y1] 0..1} for the words the vision model can see"""
    url = "data:image/png;base64," + base64.b64encode(png).decode()
    ask = ("This is a 1000 x 1000 picture.  For each item give the bounding box of that object as [x0, y0, x1, y1] in "
           "pixels (0..1000, origin top-left).  If the object is not in the picture, give null.  Reply with JSON only, "
           "keys exactly as given:\n" + json.dumps({w: d for w, d in things.items()}, ensure_ascii=False))
    r = post("/compatible-mode/v1/chat/completions", {"model": model, "messages": [{"role": "user", "content": [
        {"type": "image_url", "image_url": {"url": url}}, {"type": "text", "text": ask}]}]}, model, __import__("aliyun").chat_tokens)
    txt = r["choices"][0]["message"]["content"]
    j = json.loads(re.search(r"\{.*\}", txt, re.S).group(0))
    out = {}
    for w, b in j.items():
        if w in things and isinstance(b, list) and len(b) == 4 and b[2] > b[0] and b[3] > b[1]:
            out[w] = [round(max(0, min(1000, v)) / 1000, 4) for v in b]
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("place", choices=sorted(PLACES))
    ap.add_argument("--model", default="wan2.7-image")
    ap.add_argument("--size", default="1024*1024")
    ap.add_argument("--png", help="reuse an already drawn picture instead of drawing")
    a = ap.parse_args()
    scene, things = PLACES[a.place]
    prompt = f"{scene}. It shows: " + "; ".join(things.values()) + ". " + STYLE
    t0 = time.time()
    png = Path(a.png).read_bytes() if a.png else draw(prompt, a.model, a.size)
    t1 = time.time()
    boxes = locate(png, things)
    t2 = time.time()
    from PIL import Image
    im = Image.open(io.BytesIO(png)).convert("RGB")
    OUT.mkdir(parents=True, exist_ok=True)
    im.save(OUT / f"{a.place}.webp", "WEBP", quality=82, method=6)
    meta = {"image": f"{a.place}.webp", "size": im.size, "model": a.model, "locator": "qwen4-max", "prompt": prompt,
            "words": [{"word": w, "draw": things[w], "box": boxes[w]} for w in things if w in boxes],
            "missing": [w for w in things if w not in boxes], "seconds": {"draw": round(t1 - t0, 1), "locate": round(t2 - t1, 1)}}
    (OUT / f"{a.place}.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1))
    Path(f"/tmp/illus-{a.place}-{int(t0)}.png").write_bytes(png)          # the lossless original, not committed
    kb = (OUT / f"{a.place}.webp").stat().st_size / 1024
    print(f"{a.place}: drew {t1 - t0:.0f} s, located {len(boxes)}/{len(things)} in {t2 - t1:.0f} s, webp {kb:.0f} KB; missing {meta['missing']}")


if __name__ == "__main__":
    try:
        sys.exit(main())
    except RuntimeError as e:
        if type(e).__name__ != "OutOfQuota":   # plan 16 P.2: every Aliyun key out -> one clear line, exit 3
            raise
        print(e, file=sys.stderr); sys.exit(3)

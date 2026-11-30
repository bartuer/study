#!/usr/bin/env python3
"""One hand-drawn picture per 2D deck of data/decks.json (plan 05 C.3): plan -> draw -> locate -> blind check.

    python3 bin/place2d.py [--only p_kitchen_0,...] [--jobs 4] [--model qwen-image-3.0-pro]
    -> lab/illus/<file>.webp + <file>.json {image, size, model, locator, prompt, words:[{word, draw, box}], missing, checked}
       + <file>.spots.json {image, w, h, spots:{word:[[x0,y0,x1,y1] px]}} for bin/sam-outline.cjs (polygons)

1. PLAN (local lserver, gpt-6.1-sol): for the deck's words write ONE frontal scene sentence and, per word, what to draw
   for it (a single visible object or person), or null when a picture cannot show it.
2. DRAW + LOCATE: bin/illus.py draw() (Aliyun qwen-image-3.0-pro) and locate() (qwen4-max boxes, 0..1000).
3. BLIND CHECK (as fix.archive/21 did by hand): every located box is cropped onto one numbered contact sheet and
   qwen4-max says, per tile, whether it shows what was asked; a box that fails is dropped (the word stays a chip).
A word without a box is still a card on the page (chip: hear it, read it) but is not asked in the tap quiz.
"""
import argparse
import io
import json
import os
import re
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import illus  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "lab/illus"
LLM_URL = os.environ.get("STEMS_LLM_URL", "http://127.0.0.1:11434/v1/chat/completions")
MODEL = os.environ.get("STEMS_LLM_MODEL", "gpt-6.1-sol")
PLAN = """A children's picture-book illustration of ONE place will teach English words: a student taps the object for a word.
Place: {place} ({zh}).  Words: {words}
Return JSON only: {{"scene": "<one sentence: the place seen straight from the front, flat frontal view, no perspective, where
the main things stand>", "draw": {{"<word>": "<what to draw for it: ONE concrete visible object, animal or person, with where it
is, max 12 words>" or null}}}}
Rules: every word as a key, exactly as given; for a word a picture cannot show as one separate object (an abstract word,
a whole building that is the scene itself, a word whose only meaning is an action) give null; at most 28 non-null items;
objects must be clearly separated and not hidden behind each other; no text, letters or numbers in the picture."""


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
    words = d["words"]
    txt = llm(PLAN.format(place=re.sub(r"\s+\d+$", "", d["title_en"]), zh=re.sub(r"\s+\d+$", "", d["title_zh"]), words=", ".join(words)))
    j = json.loads(re.search(r"\{.*\}", txt, re.S).group(0))
    draw = {w: j.get("draw", {}).get(w) for w in words}
    return j["scene"], {w: v for w, v in draw.items() if isinstance(v, str) and v.strip()}


def check(png, boxes, things):
    """blind crop check: one contact sheet of numbered crops -> qwen4-max says which tiles show what was asked"""
    from PIL import Image, ImageDraw
    im = Image.open(io.BytesIO(png)).convert("RGB"); W, H = im.size
    ws = list(boxes); T = 192; cols = 6; rows = (len(ws) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * T, rows * (T + 24)), "white"); dr = ImageDraw.Draw(sheet)
    for i, w in enumerate(ws):
        x0, y0, x1, y1 = boxes[w]
        c = im.crop((int(x0 * W), int(y0 * H), max(int(x1 * W), int(x0 * W) + 2), max(int(y1 * H), int(y0 * H) + 2)))
        c.thumbnail((T - 8, T - 8)); X, Y = (i % cols) * T, (i // cols) * (T + 24)
        sheet.paste(c, (X + 4, Y + 24)); dr.text((X + 6, Y + 4), str(i + 1), fill="black")
    buf = io.BytesIO(); sheet.save(buf, "PNG")
    import base64
    url = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()
    ask = ("Each numbered tile is a crop of a larger picture.  For each number, answer whether the tile mainly shows the "
           "thing described (true/false).  Reply JSON only, {\"1\": true, ...}.\n" +
           "\n".join(f"{i + 1}: {things[w]}" for i, w in enumerate(ws)))
    r = illus.post("/compatible-mode/v1/chat/completions", {"model": "qwen4-max", "messages": [{"role": "user", "content": [
        {"type": "image_url", "image_url": {"url": url}}, {"type": "text", "text": ask}]}]})
    j = json.loads(re.search(r"\{.*\}", r["choices"][0]["message"]["content"], re.S).group(0))
    return {w: bool(j.get(str(i + 1), True)) for i, w in enumerate(ws)}


def one(d, model, redo=False):
    f = d["file"]; meta_f = OUT / f"{f}.json"
    if meta_f.exists() and not redo:
        return {"deck": f, "skip": True}
    t0 = time.time()
    scene, things = plan(d)
    prompt = f"{scene}. It shows: " + "; ".join(things.values()) + ". " + illus.STYLE
    t1 = time.time(); png = illus.draw(prompt, model)
    t2 = time.time(); boxes = illus.locate(png, things)
    t3 = time.time(); ok = check(png, boxes, things) if boxes else {}
    t4 = time.time()
    keep = {w: b for w, b in boxes.items() if ok.get(w)}
    from PIL import Image
    im = Image.open(io.BytesIO(png)).convert("RGB")
    if max(im.size) > 1024:
        im.thumbnail((1024, 1024))
    OUT.mkdir(parents=True, exist_ok=True)
    im.save(OUT / f"{f}.webp", "WEBP", quality=80, method=6)
    meta = {"image": f"{f}.webp", "size": list(im.size), "model": model, "locator": "qwen4-max", "deck": d["id"], "prompt": prompt,
            "words": [{"word": w, "draw": things[w], "box": keep[w]} for w in d["words"] if w in keep],
            "missing": [w for w in d["words"] if w not in keep],
            "dropped": [w for w in boxes if w not in keep],
            "checked": f"blind contact-sheet check (qwen4-max): {len(keep)}/{len(boxes)} match",
            "seconds": {"plan": round(t1 - t0, 1), "draw": round(t2 - t1, 1), "locate": round(t3 - t2, 1), "check": round(t4 - t3, 1)}}
    meta_f.write_text(json.dumps(meta, ensure_ascii=False, indent=1))
    W, H = im.size
    spots = {"image": f"{f}.webp", "w": W, "h": H, "model": "qwen4-max",
             "spots": {w: [[round(b[0] * W), round(b[1] * H), round(b[2] * W), round(b[3] * H)]] for w, b in keep.items()}}
    (OUT / f"{f}.spots.json").write_text(json.dumps(spots))
    kb = (OUT / f"{f}.webp").stat().st_size // 1024
    return {"deck": f, "words": len(d["words"]), "asked": len(things), "located": len(boxes), "kept": len(keep), "kb": kb,
            "s": round(t4 - t0, 1)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="")
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--model", default="qwen-image-3.0-pro")
    ap.add_argument("--redo", action="store_true")
    a = ap.parse_args()
    ds = [d for d in json.loads((ROOT / "data/decks.json").read_text())["decks"] if d["form"] == "2d"]
    if a.only:
        ds = [d for d in ds if d["file"] in a.only.split(",")]

    def safe(d):
        for k in range(3):
            try:
                r = one(d, a.model, a.redo)
                print(json.dumps(r), flush=True); return r
            except Exception as e:   # noqa: BLE001 -- one bad place must not stop the wave
                print(json.dumps({"deck": d["file"], "try": k + 1, "error": str(e)[:200]}), flush=True)
                time.sleep(10)
        return {"deck": d["file"], "error": "gave up"}

    with ThreadPoolExecutor(a.jobs) as ex:
        res = list(ex.map(safe, ds))
    print(json.dumps({"decks": len(res), "ok": sum(1 for r in res if "error" not in r),
                      "kept": sum(r.get("kept", 0) for r in res), "words": sum(r.get("words", 0) for r in res)}))


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Generate EVERY deck of data/decks.json (plan 05 Phase C, goals G1 + G2) -- the full-bank version of the 40-set trial.

    python3 bin/deckgen.py sets              # data/decks.json -> run/decks/sets/<file>.json (only words with no card yet)
    python3 bin/deckgen.py cards  [--boxes]  # bin/cardgen.py on the odsp boxes, one deck per box at a time -> run/decks/out
    python3 bin/deckgen.py merge             # trial cards + generated cards -> lab/bank/deck/<file>.json (one per deck)
    python3 bin/deckgen.py scenes [--boxes]  # bin/scenegen.py for every scenes.html / kscenes.html deck -> <file>.scenes.json
    python3 bin/deckgen.py intros            # one spoken Chinese intro per deck (local lserver), kept in the deck file
    python3 bin/deckgen.py lines             # every line a deck page speaks -> run/decks/lines.{zh,en}.json (for tts)
    python3 bin/deckgen.py pages             # lab/d/<file>.html: one stub per 2D / LEGO deck (Lark drops the query)
    python3 bin/deckgen.py status            # per form: decks with a complete data file

Deck file (lab/bank/deck/<file>.json, read by deck.html / scenes.html / kscenes.html / place2d.html / lego.html):
    {id, file, kind, form, name, name_zh, intro, cards:[{word, ipa, zh, why, split?, root?}]}
Cards are deck-agnostic, so the 875 trial cards (lab/bank/trial, run 20261130T022630Z) are reused as they are; only the
other words go to the LLM.  Model placement follows R-BENCHPLACE (odsp boxes c00-c08 + c17, one job per box).
"""
import argparse
import json
import os
import re
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cardrun  # noqa: E402  (ssh_job: one generator + its input over one ssh stdin)

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
TRIAL = ROOT / "lab/bank/trial"
DECK = ROOT / "lab/bank/deck"
RUN = ROOT / "run/decks"
ODSP = cardrun.ODSP
SCENE_PAGES = ("scenes.html", "kscenes.html")


def load(p):
    return json.loads(Path(p).read_text())


def decks():
    return load(DATA / "decks.json")["decks"]


def trial_cards():
    out = {}
    for f in sorted(TRIAL.glob("[rt]_*.json")):
        if f.name.endswith(".scenes.json"):
            continue
        for c in load(f)["cards"]:
            out.setdefault(c["word"], c)
    return out


def trial_scenes():
    out = {}
    for f in sorted(TRIAL.glob("t_*.scenes.json")):
        for w, s in load(f).get("scenes", {}).items():
            out.setdefault(w, s)
    return out


def kind_of(d):
    return d.get("kind") or "place"


def name_of(d):
    return re.sub(r"\s+\d+$", "", d["title_en"]), re.sub(r"\s+\d+$", "", d["title_zh"])


def split_map():
    """word -> (split, root, root meaning) from the root piles of data/stem-taxonomy.json"""
    m = {}
    for p in load(DATA / "stem-taxonomy.json")["piles"]:
        if p["kind"] == "root":
            for w in p["words"]:
                m.setdefault(w["word"], (w.get("split"), p["root"], p.get("root_meaning", "")))
    return m


def cmd_sets(a):
    bank = {w["word"]: w for w in load(DATA / "gaokao3500.json")["words"]}
    tc, sp = trial_cards(), split_map()
    d_ = RUN / "sets"; d_.mkdir(parents=True, exist_ok=True)
    n_sets = n_words = 0
    for d in decks():
        todo = [w for w in d["words"] if w not in tc]
        f = d_ / f'{d["file"]}.json'
        if not todo:
            f.unlink(missing_ok=True)
            continue
        en, zh = name_of(d)
        rows = []
        for w in todo:
            b = bank.get(w, {})
            r = {"word": w, "ipa": b.get("ipa", ""), "gloss_zh": b.get("gloss_zh", "")}
            if kind_of(d) == "root" and w in sp:
                s, root, mean = sp[w]
                r.update(split=s, root=root, meaning=mean)
            rows.append(r)
        S = {"id": d["id"], "kind": "root" if kind_of(d) == "root" else "semantic",
             "name": en + (" (a place)" if d["source"] == "place" else " (word family)" if kind_of(d) == "family" else ""),
             "name_zh": zh, "words": rows}
        f.write_text(json.dumps(S, ensure_ascii=False))
        n_sets += 1; n_words += len(rows)
    print(json.dumps({"sets": n_sets, "words": n_words, "reused_trial_cards": len(tc)}))


def fan(jobs, gen, boxes):
    """jobs = [(input file, output file)]; one ssh job per box at a time (R-BENCHPLACE)"""
    queue, res, t0 = list(jobs), [], time.time()

    def worker(box):
        while queue:
            try:
                i, o = queue.pop(0)
            except IndexError:
                break
            r = cardrun.ssh_job(box, i, o, gen); res.append(r)
            print(json.dumps({k: r[k] for k in ("set", "box", "rc", "wall_s")}), flush=True)

    with ThreadPoolExecutor(len(boxes)) as ex:
        list(ex.map(worker, boxes))
    return res, round(time.time() - t0, 1)


def cmd_cards(a):
    outd = RUN / "out"; outd.mkdir(parents=True, exist_ok=True)
    jobs = [(s, outd / s.name) for s in sorted((RUN / "sets").glob("*.json")) if not (outd / s.name).exists()]
    res, wall = fan(jobs, "cardgen.py", a.boxes.split(","))
    print(json.dumps({"jobs": len(res), "ok": sum(r["rc"] == 0 for r in res), "wall_s": wall}))


def cmd_merge(a):
    tc = trial_cards()
    gen = {}
    for f in sorted((RUN / "out").glob("*.json")):
        for c in load(f)["cards"]:
            gen.setdefault(c["word"], c)
    DECK.mkdir(parents=True, exist_ok=True)
    miss, n = [], 0
    for d in decks():
        f = DECK / f'{d["file"]}.json'
        old = load(f) if f.exists() else {}
        cards = []
        for w in d["words"]:
            c = tc.get(w) or gen.get(w)
            if c:
                cards.append(c)
            else:
                miss.append(w)
        D = {"id": d["id"], "file": d["file"], "kind": kind_of(d), "form": d["form"], "name": d["title_en"], "name_zh": d["title_zh"],
             "intro": old.get("intro", ""), "cards": cards}
        if d.get("place"):
            D["place"] = d["place"]
        f.write_text(json.dumps(D, ensure_ascii=False))
        n += 1
    print(json.dumps({"decks": n, "cards": sum(len(load(f)["cards"]) for f in DECK.glob("*.json") if not f.name.endswith(".scenes.json")),
                      "missing": len(miss), "sample": miss[:10]}))
    return 1 if miss else 0


def scene_decks():
    return [d for d in decks() if d["page"].split("?")[0] in SCENE_PAGES]


def cmd_scenes(a):
    ts = trial_scenes()
    models = sorted(load(ROOT / "lab/props/manifest.json")["models"])
    jobs = []
    tmp = RUN / "scn"; tmp.mkdir(parents=True, exist_ok=True)
    for d in scene_decks():
        D = load(DECK / f'{d["file"]}.json')
        out = DECK / f'{d["file"]}.scenes.json'
        have = load(out)["scenes"] if out.exists() else {}
        for c in D["cards"]:
            if c["word"] not in have and c["word"] in ts:
                have[c["word"]] = ts[c["word"]]
        out.write_text(json.dumps({"id": d["id"], "scenes": have}, ensure_ascii=False))
        todo = [c for c in D["cards"] if c["word"] not in have]
        if todo:
            i = tmp / f'{d["file"]}.json'
            i.write_text(json.dumps({**D, "cards": todo, "_models": models}, ensure_ascii=False))
            jobs.append((i, tmp / f'{d["file"]}.out.json'))
    print(json.dumps({"scene_decks": len(scene_decks()), "jobs": len(jobs)}), flush=True)
    res, wall = fan(jobs, "scenegen.py", a.boxes.split(","))
    for d in scene_decks():
        o = tmp / f'{d["file"]}.out.json'
        if o.exists():
            out = DECK / f'{d["file"]}.scenes.json'
            S = load(out); S["scenes"].update(load(o).get("scenes", {})); out.write_text(json.dumps(S, ensure_ascii=False))
    short = []
    for d in scene_decks():
        D, S = load(DECK / f'{d["file"]}.json'), load(DECK / f'{d["file"]}.scenes.json')["scenes"]
        short += [c["word"] for c in D["cards"] if c["word"] not in S]
    print(json.dumps({"jobs": len(res), "ok": sum(r["rc"] == 0 for r in res), "wall_s": wall, "cards_without_scene": len(short), "sample": short[:8]}))


# ---- intros (bin/setintro.py prompt, every deck; a place deck gets a place rule)
LLM_URL = os.environ.get("STEMS_LLM_URL", "http://127.0.0.1:11434/v1/chat/completions")
MODEL = os.environ.get("STEMS_LLM_MODEL", "gpt-6.1-sol")
PLACE_RULE = ("This deck is a picture of one place: say what place it is and what students will find in it, with one vivid hint.  "
              "End with how to use it: tap a word to see where it is and hear it; in the quiz hear the English word and tap the thing.")


def llm(prompt):
    body = json.dumps({"model": MODEL, "reasoning_effort": "low", "messages": [{"role": "user", "content": prompt}]}).encode()
    for k in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(LLM_URL, body, {"content-type": "application/json"}), timeout=300) as r:
                return json.loads(r.read())["choices"][0]["message"]["content"].strip()
        except Exception:   # noqa: BLE001 -- lserver push-back: back off, retry
            if k == 3:
                raise
            time.sleep(8 * (k + 1))


def cmd_intros(a):
    import setintro
    files = [DECK / f'{d["file"]}.json' for d in decks()]

    def one(f):
        D = load(f)
        if D.get("intro") and not a.redo:
            return 0
        roots = sorted({c.get("root") for c in D["cards"] if c.get("root")})
        if D["kind"] == "root":
            rule, detail = setintro.ROOT_RULE, "Roots: " + "; ".join(roots)
        elif D["kind"] == "place":
            rule, detail = PLACE_RULE, f'Place: {D["name_zh"]} ({D["name"]})'
        else:
            rule, detail = setintro.SEM_RULE, f'Theme: {D["name_zh"]} ({D["name"]})'
        p = setintro.PROMPT.format(kind_rule=rule, sample=setintro.SAMPLE, name=f'{D["name_zh"]} {D["name"]}', detail=detail,
                                   words=", ".join(c["word"] for c in D["cards"]))
        t = llm(p).splitlines()[0].strip().strip('"').strip()
        D = load(f); D["intro"] = t; f.write_text(json.dumps(D, ensure_ascii=False))
        return 1

    with ThreadPoolExecutor(a.jobs) as ex:
        n = sum(ex.map(one, files))
    print(json.dumps({"decks": len(files), "new_intros": n, "empty": sum(1 for f in files if not load(f).get("intro"))}))


# ---- every line a deck page speaks (mirrors what the pages hand to clip.play)
def gloss_map():
    """lab/placeui.js glossMap(): first sense of gloss_zh, SENSE overrides -- the Chinese a place page shows and speaks"""
    src = (ROOT / "lab/placeui.js").read_text()
    sense = dict(re.findall(r'([\w-]+|"[^"]+"): "([^"]+)"', re.search(r"const SENSE = \{(.*?)\};", src, re.S).group(1)))
    sense = {k.strip('"'): v for k, v in sense.items()}

    def clean(s):
        s = re.sub(r"^\s*\([^)]*\)\s*", "", s or "")
        s = re.sub(r"^[/\s]*(?:(?:n|v|vt|vi|adj|adv|prep|conj|pron|int|num|art|aux|modal)\.\s*/?\s*)+", "", s, flags=re.I)
        s = re.sub(r"^\([^)]*\)", "", s)
        return re.split(r"[;\uff1b,\uff0c]", s)[0].strip()
    g = {w["word"]: clean(w["gloss_zh"]) for w in load(DATA / "gaokao3500.json")["words"]}
    g.update(sense)
    return g


def page_lines(d, gl=None):
    """(zh lines, en lines) one deck page can speak"""
    D = load(DECK / f'{d["file"]}.json')
    zh, en = [], []
    if D.get("intro"):
        zh.append(D["intro"])
    page = d["page"].split("?")[0]
    for c in D["cards"]:
        en.append(c["word"])
        if d["form"] in ("2d", "lego"):            # picture2d.js / legoplace.html speak glossMap(word) || card zh
            zh.append((gl or {}).get(c["word"]) or c["zh"])
        else:
            zh.append(c["zh"])
            if c.get("why"):
                zh.append(c["why"])
    if page in SCENE_PAGES:
        sf = DECK / f'{d["file"]}.scenes.json'
        for s in (load(sf)["scenes"].values() if sf.exists() else []):
            if s.get("example_en"):
                en.append(s["example_en"])
    return [x for x in zh if x], [x for x in en if x]


def cmd_lines(a):
    zh, en = [], []
    gl = gloss_map()
    for d in decks():
        z, e = page_lines(d, gl)
        zh += z; en += e
    zh, en = list(dict.fromkeys(zh)), list(dict.fromkeys(en))
    import hashlib
    idx = load(ROOT / "lab/tts/index.json")
    key = lambda t: hashlib.sha1(t.encode()).hexdigest()[:16]   # noqa: E731
    mz, me = [t for t in zh if key(t) not in idx], [t for t in en if key(t) not in idx]
    RUN.mkdir(parents=True, exist_ok=True)
    (RUN / "lines.zh.json").write_text(json.dumps(mz, ensure_ascii=False))
    (RUN / "lines.en.json").write_text(json.dumps(me, ensure_ascii=False))
    print(json.dumps({"zh": len(zh), "en": len(en), "missing_zh": len(mz), "missing_en": len(me),
                      "files": [str(RUN / "lines.zh.json"), str(RUN / "lines.en.json")]}))


STUB = {"2d": "place2d.html", "lego": "legoplace.html"}


SHARE_COLOUR = {"2d": "#b5651d", "lego": "#2f9e44"}


def share_tags(d):
    """WeChat / Lark link card for a deck stub: icon lab/icon/d_<file>.png (one character on the form's tile)."""
    sys.path.insert(0, str(ROOT / "bin"))
    import pageicons
    icon = ROOT / "lab/icon" / f'd_{d["file"]}.png'
    if not icon.exists():
        ch = d["title_zh"].strip()[0]
        pageicons.render(ch, SHARE_COLOUR[d["form"]], 512).convert("RGB").save(icon, optimize=True)
        pageicons.render(ch, SHARE_COLOUR[d["form"]], 180).save(icon.with_name(icon.stem + "-180.png"), optimize=True)
    kind = "\u624b\u7ed8\u63d2\u56fe" if d["form"] == "2d" else "\u4e50\u9ad8\u573a\u666f"
    desc = f'\u573a\u666f\u8bcd\u5178\u00b7{d["title_zh"]}\uff1a{kind}\uff0c\u4e00\u4e2a\u573a\u666f\u5b66 {d["n"]} \u4e2a\u8bcd\uff0c\u542c\u82f1\u6587\u70b9\u7269\u4f53'
    t = pageicons.head_tags(f'd/{d["file"]}.html', None, desc, f'\u573a\u666f\u8bcd\u5178 \u00b7 {d["title_zh"]}')
    return t.replace(f'icon/d/{d["file"]}', f'icon/d_{d["file"]}')


def cmd_pages(a):
    """owner 09:46Z (picture2d.js): the Lark link card drops "?p=bank" -> a place needs its own file.  lab/d/<file>.html is the
    deck's page with <base href="../"> (every relative URL, import map and import.meta.url resolve in lab/), and the script
    reads the deck id from the file name."""
    out = ROOT / "lab/d"; out.mkdir(exist_ok=True)
    n = 0
    for d in decks():
        src = STUB.get(d["form"])
        if not src:
            continue
        h = (ROOT / "lab" / src).read_text()
        h = h.replace("<meta charset=\"utf-8\">", "<meta charset=\"utf-8\">\n<base href=\"../\">", 1)
        h = re.sub(r"<title>.*?</title>", f"<title>\u573a\u666f\u8bcd\u5178 \u00b7 {d['title_zh']}</title>", h, count=1)
        # owner 12-01 02:23Z (a WeChat screenshot: the shared deck link showed a blank grey card) -> every stub carries the
        # share tags of bin/pageicons.py: the place's first character on its form's tile + "<n> words" description.
        h = re.sub(r"<!-- share:begin.*?<!-- share:end -->\n?", "", h, flags=re.S)
        h = re.sub(r"(<title>[^<]*</title>)", lambda m: m.group(1) + "\n" + share_tags(d), h, count=1)
        (out / f'{d["file"]}.html').write_text(h)
        n += 1
    keep = {f'{d["file"]}.html' for d in decks() if d["form"] in STUB}
    for f in out.glob("*.html"):
        if f.name not in keep:
            f.unlink()
    print(json.dumps({"stubs": n, "dir": "lab/d"}))


def cmd_status(a):
    from collections import Counter
    ok, tot = Counter(), Counter()
    for d in decks():
        tot[d["form"]] += 1
        f = DECK / f'{d["file"]}.json'
        if f.exists() and len(load(f)["cards"]) == len(d["words"]) and load(f).get("intro"):
            ok[d["form"]] += 1
    print(json.dumps({f: f"{ok[f]}/{tot[f]}" for f in tot}))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("sets")
    p = sub.add_parser("cards"); p.add_argument("--boxes", default=ODSP)
    sub.add_parser("merge")
    p = sub.add_parser("scenes"); p.add_argument("--boxes", default=ODSP)
    p = sub.add_parser("intros"); p.add_argument("--jobs", type=int, default=6); p.add_argument("--redo", action="store_true")
    sub.add_parser("lines")
    sub.add_parser("pages")
    sub.add_parser("status")
    a = ap.parse_args()
    return {"sets": cmd_sets, "cards": cmd_cards, "merge": cmd_merge, "scenes": cmd_scenes, "intros": cmd_intros,
            "lines": cmd_lines, "pages": cmd_pages, "status": cmd_status}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())

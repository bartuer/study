#!/usr/bin/env python3
"""Deck manifest: every gaokao list word in exactly ONE primary deck, each deck with one form and one page URL
(plan 05 Phase A, goal G1).

    python3 bin/decks.py build     # data/stem-tree.json + places-words.json + word-kinds.json -> data/decks.json
    python3 bin/decks.py check     # the G1 test tool: 3849/3849, 0 duplicates, sizes 12-32, form + page per deck
    python3 bin/decks.py index     # write the deck list into lab/decks.html + lab/bank/decks-search.json

Rule (plan 05 Context "Deck"): a word's PRIMARY deck is its place deck when it is a single object placed in a place
with >= 12 such objects; otherwise its stem-tree leaf.  Place word lists are cut into chunks near the size target;
stem leaves that shrink below 12 after losing their place words are merged with a neighbour (same topic first, then
same branch), and a merge above 32 is cut in two.  Order (A.4 recommendation, reversible: one sort key) = stem-tree
path order; a place deck sits right after the stem leaf that gave it most of its words.

Form (one per deck, by its dominant word kind -- plan 05 Context "Form per word"):
    block   abstract / quality / action / function words, root and family leaves  -> deck.html (root/family) or
            scenes.html (semantic leaves)
    kenney  >= half the words have a Kenney model (word-kinds.json `model`)          -> kscenes.html
    lego    animals, people, vehicles dominate                                       -> d/<file>.html (legoplace.html)
    2d      other concrete nouns (objects, food, body, places): a 2D picture        -> d/<file>.html (place2d.html)
"""
import argparse
import html
import json
import math
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
OUT = DATA / "decks.json"
TRIAL = ROOT / "lab/bank/trial"
PAGE = ROOT / "lab/decks.html"
SEARCH = ROOT / "lab/bank/decks-search.json"
MIN, MAX, TARGET = 12, 32, 22
PLACE_MIN = 12                      # a place deck needs >= 12 single objects
ABSTRACT = {"abstract", "quality", "action", "function", "name"}
LEGO = {"animal", "person", "vehicle"}
PAGES = {"block": "deck.html?set={f}", "scenes": "scenes.html?set={f}", "kenney": "kscenes.html?set={f}",
         "lego": "d/{f}.html", "2d": "d/{f}.html"}     # lego / 2d: one stub per deck (bin/deckgen.py pages; Lark drops "?p=")
DECKF = ROOT / "lab/bank/deck"       # plan 05 C: bin/deckgen.py writes one card file per deck
ZH_FIX = {"t:plant": "\u690d\u7269", "t:weather": "\u5929\u6c14"}     # topics whose name_zh is empty in stem-tree.json


def load(name):
    return json.loads((DATA / name).read_text())


def file_id(deck_id):
    return re.sub(r"[^a-z0-9]+", "_", deck_id.lower()).strip("_")


def leaves_of(tree):
    """Leaves in path order with their branch and topic ids."""
    out = []

    def walk(n, anc):
        if "words" in n:
            out.append({"leaf": n, "branch": anc[1] if len(anc) > 1 else None, "topic": anc[-1]})
            return
        for c in n["children"]:
            walk(c, anc + [n])
    walk(tree, [])
    for o in out:
        o["branch"] = o["branch"]["id"] if o["branch"] else None
        o["topic_zh"] = o["topic"].get("name_zh") or ZH_FIX.get(o["topic"]["id"], "")
        o["topic"] = o["topic"]["id"]
    return out


def chunks(words, n_min=MIN, n_max=MAX, target=TARGET):
    """Cut a list into k near-equal chunks, each in [n_min, n_max], k closest to len/target."""
    n = len(words)
    k = max(1, round(n / target), math.ceil(n / n_max))
    k = min(k, max(1, n // n_min))
    size, extra = divmod(n, k)
    out, i = [], 0
    for j in range(k):
        m = size + (1 if j < extra else 0)
        out.append(words[i:i + m]); i += m
    return out


def form_of(words, kinds, leaf_kind=None):
    if leaf_kind in ("root", "family"):
        return "block"
    c = Counter(kinds[w]["kind"] for w in words)
    modelled = sum(1 for w in words if kinds[w].get("model"))
    abstract = sum(v for k, v in c.items() if k in ABSTRACT)
    if abstract * 2 >= len(words):
        return "block"
    if modelled * 2 >= len(words):
        return "kenney"
    lego = sum(v for k, v in c.items() if k in LEGO)
    concrete = len(words) - abstract
    if lego * 2 >= concrete:
        return "lego"
    return "2d"


def page_of(form, leaf_kind, f):
    if form == "block":
        return PAGES["block" if leaf_kind in ("root", "family") else "scenes"].format(f=f)
    return PAGES[form].format(f=f)


def build():
    tree, pw, wk = load("stem-tree.json"), load("places-words.json"), load("word-kinds.json")
    bank = [w["word"] for w in load("gaokao3500.json")["words"]]
    kinds = wk["words"]
    leaves = leaves_of(tree["tree"])
    leaf_of = {w: i for i, L in enumerate(leaves) for w in L["leaf"]["words"]}

    # 1. place decks: single objects of places with >= PLACE_MIN of them
    place_words = {}
    for pid, p in pw["places"].items():
        ws = [x["word"] for x in p["words"] if kinds[x["word"]]["single"]]
        if len(ws) >= PLACE_MIN:
            place_words[pid] = ws
    moved = {w for ws in place_words.values() for w in ws}
    decks = []
    for pid, ws in place_words.items():
        p = pw["places"][pid]
        parts = chunks(ws)
        anchor = Counter(leaf_of[w] for w in ws).most_common(1)[0][0]
        for j, part in enumerate(parts):
            suffix = f" {j + 1}" if len(parts) > 1 else ""
            did = f"p:{pid}:{j}"
            decks.append({"id": did, "source": "place", "place": pid, "leaves": [],
                          "title_en": p["name"].replace("_", " ") + suffix, "title_zh": p["name_zh"] + suffix,
                          "words": part, "_sort": (anchor, 1, pid, j)})

    # 2. stem decks: leaves minus moved words, small ones merged with a neighbour
    groups = []
    for i, L in enumerate(leaves):
        ws = [w for w in L["leaf"]["words"] if w not in moved]
        if ws:
            groups.append({"idx": [i], "words": ws})

    def scope_ok(a, b, level):
        la, lb = leaves[a["idx"][0]], leaves[b["idx"][0]]
        return level == 2 or (la["topic"] == lb["topic"] if level == 0 else la["branch"] == lb["branch"])

    changed = True
    while changed:
        changed = False
        small = sorted((g for g in groups if len(g["words"]) < MIN), key=lambda g: len(g["words"]))
        for g in small:
            i = groups.index(g)
            for level in (0, 1, 2):
                nb = [j for j in (i - 1, i + 1) if 0 <= j < len(groups) and scope_ok(g, groups[j], level)]
                if nb:
                    j = min(nb, key=lambda j: len(groups[j]["words"]))
                    a, b = sorted((i, j))
                    merged = {"idx": groups[a]["idx"] + groups[b]["idx"], "words": groups[a]["words"] + groups[b]["words"]}
                    if len(merged["words"]) > MAX:
                        p1, p2 = chunks(merged["words"])
                        groups[a:b + 1] = [{"idx": merged["idx"], "words": p1, "half": 0},
                                           {"idx": merged["idx"], "words": p2, "half": 1}]
                    else:
                        groups[a:b + 1] = [merged]
                    changed = True
                    break
            if changed:
                break
    for g in groups:
        ls = [leaves[i] for i in g["idx"]]
        first = ls[0]["leaf"]
        did = first["id"] + (f"/{g['half']}" if "half" in g else "")
        names = list(dict.fromkeys(L["leaf"]["name"] for L in ls))
        zh = []
        for L in ls:
            leaf = L["leaf"]
            z = leaf.get("name_zh") or (L["topic_zh"] if leaf["kind"] == "semantic" else
                                        leaf["name"].replace(" ", " \u8bcd\u65cf ", 1) if leaf["kind"] == "family" else leaf["name"])
            if z not in zh:
                zh.append(z)
        decks.append({"id": did, "source": "stem", "kind": first["kind"], "leaves": [L["leaf"]["id"] for L in ls],
                      "title_en": " / ".join(names), "title_zh": " / ".join(zh), "words": g["words"],
                      "_sort": (g["idx"][0], 0, "", g.get("half", 0))})

    decks.sort(key=lambda d: d["_sort"])
    for n, d in enumerate(decks):
        d.pop("_sort")
        d["order"] = n
        d["file"] = file_id(d["id"])
        d["form"] = form_of(d["words"], kinds, d.get("kind"))
        d["page"] = page_of(d["form"], d.get("kind"), d["file"])
        trial_file = next((file_id(x) for x in d["leaves"] if (TRIAL / f"{file_id(x)}.json").exists()), None)
        d["built"] = built(d)
        d["preview"] = page_of(d["form"], d.get("kind"), trial_file) if trial_file and not d["built"] else None
        d["n"] = len(d["words"])
    trial = {s["id"]: next((d["id"] for d in decks if s["id"] in d["leaves"]), None)
             for s in json.loads((TRIAL / "index.json").read_text())["sets"]}
    forms = Counter(d["form"] for d in decks)
    sizes = sorted(d["n"] for d in decks)
    out = {"source": {"stem_tree": "data/stem-tree.json", "places": "data/places-words.json", "kinds": "data/word-kinds.json",
                      "rule": "primary deck = place deck when the word is a single object in a place with >= "
                              f"{PLACE_MIN} of them, else its stem leaf; sizes {MIN}-{MAX} (target {TARGET}); "
                              "order = stem-tree path, place deck after the leaf that gave most of its words",
                      "builder": "bin/decks.py build"},
           "count": {"words": len(bank), "decks": len(decks), "place_decks": sum(d["source"] == "place" for d in decks),
                     "stem_decks": sum(d["source"] == "stem" for d in decks), "place_words": len(moved),
                     "forms": dict(forms), "words_by_form": {f: sum(d["n"] for d in decks if d["form"] == f) for f in forms},
                     "size_min": sizes[0], "size_median": sizes[len(sizes) // 2], "size_max": sizes[-1],
                     "built": sum(d["built"] for d in decks), "preview": sum(bool(d["preview"]) for d in decks)},
           "trial": trial,
           "decks": decks}
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n")
    c = out["count"]
    print(f"data/decks.json: {c['decks']} decks ({c['stem_decks']} stem, {c['place_decks']} place), sizes "
          f"{c['size_min']}/{c['size_median']}/{c['size_max']}, forms {c['forms']}, words by form {c['words_by_form']}")


def built(d):
    """a deck is built when its page has every input (plan 05 C): the card file with every word + an intro, and the
    form's scene data -- scenes for scenes/kscenes pages, the picture for 2d, the .mpd for lego"""
    f = DECKF / f'{d["file"]}.json'
    if not f.exists():
        return False
    D = json.loads(f.read_text())
    if sorted(c["word"] for c in D["cards"]) != sorted(d["words"]) or not D.get("intro"):
        return False
    pg = d["page"].split("?")[0]
    if pg in ("scenes.html", "kscenes.html"):
        sf = DECKF / f'{d["file"]}.scenes.json'
        return sf.exists() and set(json.loads(sf.read_text())["scenes"]) >= set(d["words"])
    if d["form"] == "2d":
        return (ROOT / "lab/illus" / f'{d["file"]}.json').exists() and (ROOT / "lab/d" / f'{d["file"]}.html').exists()
    if d["form"] == "lego":
        return (ROOT / "lab/lego" / f'{d["file"]}.mpd').exists() and (ROOT / "lab/d" / f'{d["file"]}.html').exists()
    return True


def check():
    bank = [w["word"] for w in load("gaokao3500.json")["words"]]
    m = json.loads(OUT.read_text())
    decks = m["decks"]
    seen = Counter(w for d in decks for w in d["words"])
    dup = sorted(w for w, n in seen.items() if n > 1)
    missing = sorted(set(bank) - set(seen))
    extra = sorted(set(seen) - set(bank))
    bad_size = [(d["id"], d["n"]) for d in decks if not MIN <= len(d["words"]) <= MAX or d["n"] != len(d["words"])]
    no_page = [d["id"] for d in decks if d.get("form") not in ("block", "kenney", "lego", "2d") or not d.get("page")
               or not d.get("title_zh") or not d.get("title_en")]
    ids = Counter(d["id"] for d in decks) + Counter(d["file"] for d in decks)
    dup_ids = sorted(k for k, n in ids.items() if n > 1)
    trial_sets = [s["id"] for s in json.loads((TRIAL / "index.json").read_text())["sets"]]
    by_id = {d["id"]: d for d in decks}
    trial_bad = [t for t in trial_sets if m["trial"].get(t) not in by_id or t not in by_id[m["trial"][t]]["leaves"]]
    order_bad = [d["id"] for i, d in enumerate(decks) if d["order"] != i]
    in_deck = len(set(bank) & set(seen))
    unbuilt = [d["id"] for d in decks if not built(d)]
    print(f"decks with a generated page (cards + intro + scene data): {len(decks) - len(unbuilt)}/{len(decks)}")
    print(f"words {in_deck}/{len(bank)} in a deck, {len(dup)} duplicates, {len(missing)} missing, {len(extra)} not in list")
    print(f"decks {len(decks)}: sizes {MIN}-{MAX} -> {len(decks) - len(bad_size)}/{len(decks)} in range; "
          f"{len(no_page)} decks without a form/page/title; {len(dup_ids)} duplicate ids")
    print(f"trial sets mapped onto a deck {len(trial_sets) - len(trial_bad)}/{len(trial_sets)}; forms {dict(Counter(d['form'] for d in decks))}")
    errs = [x for x in (dup[:5] and f"duplicates {dup[:5]}", missing[:5] and f"missing {missing[:5]}",
                        extra[:5] and f"extra {extra[:5]}", bad_size[:5] and f"size {bad_size[:5]}",
                        no_page[:5] and f"no page {no_page[:5]}", dup_ids[:5] and f"dup ids {dup_ids[:5]}",
                        trial_bad[:5] and f"trial {trial_bad[:5]}", order_bad[:5] and f"order {order_bad[:5]}",
                        unbuilt[:5] and f"not built {unbuilt[:5]}") if x]
    if errs or len(bank) != len(set(bank)):
        print("FAIL: " + "; ".join(errs))
        return 1
    print(f"PASS {in_deck}/{len(bank)}, 0 duplicates, sizes in range")
    return 0


ICON = {"block": "shapes", "kenney": "box", "lego": "toy-brick", "2d": "image"}
FORM_ZH = {"block": "\u79ef\u6728", "kenney": "\u6a21\u578b", "lego": "\u4e50\u9ad8", "2d": "\u56fe\u753b"}


def index():
    """decks.html list (plain links, zero fetches; owner 03:43Z) + lazy search file."""
    m = json.loads(OUT.read_text())
    bank = {w["word"]: w for w in load("gaokao3500.json")["words"]}
    splits = load("stem-splits.json")
    rows, search = [], []
    last = None
    branch_zh = {"people": "\u4eba\u7269", "life": "\u751f\u6d3b", "world": "\u4e16\u754c", "time-number": "\u65f6\u95f4\u6570\u91cf",
                 "society": "\u793e\u4f1a", "describe-act": "\u63cf\u8ff0\u4e0e\u52a8\u4f5c", "roots": "\u8bcd\u6839",
                 "word-building": "\u6784\u8bcd"}
    tree = load("stem-tree.json")
    leaf_branch = {L["leaf"]["id"]: L["branch"] for L in leaves_of(tree["tree"])}
    for d in m["decks"]:
        br = leaf_branch[d["leaves"][0]] if d["leaves"] else last
        if br != last:
            rows.append(f"<h2>{branch_zh.get(br, br)}</h2>"); last = br
        icon = f'<i class="i i-{ICON[d["form"]]}" aria-label="{FORM_ZH[d["form"]]}"></i>'
        words = " \u00b7 ".join(html.escape(w) for w in d["words"][:4])
        zh = d["title_zh"].split(" / ")
        title = " / ".join(zh[:2]) + (" \u2026" if len(zh) > 2 else "")
        body = (f'<span class="n">{html.escape(title)}</span><span class="c">{d["n"]} \u8bcd</span>{icon}'
                f'<div class="w">{words}</div>')
        href = d["page"] if d["built"] else d["preview"]
        if href:
            rows.append(f'<a class="set" href="{html.escape(href)}" data-f="{d["file"]}">{body}</a>')
        else:
            rows.append(f'<a class="set todo" data-f="{d["file"]}" aria-disabled="true">{body}</a>')
        for w in d["words"]:
            b = bank.get(w, {})
            search.append([w.lower(), b.get("gloss_zh", ""), (splits.get(w, {}).get("root_key") or "").lower(), d["file"]])
    SEARCH.write_text(json.dumps(search, ensure_ascii=False, separators=(",", ":")))
    p = PAGE.read_text(encoding="utf-8")
    block = "<!-- list:begin (bin/decks.py index) -->\n" + "\n".join(rows) + "\n<!-- list:end -->"
    p = re.sub(r"<!-- list:begin.*?<!-- list:end -->", lambda _: block, p, count=1, flags=re.S)
    c = m["count"]
    p = re.sub(r'<span class="sub">.*?</span></h1>',
               f'<span class="sub">\u00b7 {c["decks"]} \u5957 \u00b7 {c["words"]} \u8bcd</span></h1>', p, count=1)
    PAGE.write_text(p, encoding="utf-8")
    print(f"decks.html: {len(m['decks'])} decks inline ({c['built']} built, {c['preview']} trial preview); {SEARCH.relative_to(ROOT)}: {len(search)} words, "
          f"{SEARCH.stat().st_size} bytes")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("cmd", choices=["build", "check", "index"])
    a = ap.parse_args()
    if a.cmd == "build":
        build()
    elif a.cmd == "index":
        index()
    else:
        sys.exit(check())


if __name__ == "__main__":
    main()

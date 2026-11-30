#!/usr/bin/env python3
"""Write the card-set list INTO lab/decks.html and one small search file, so the index renders with zero fetches.

Owner 2026-11-30T03:43Z (translated from Chinese, with a screenshot of decks.html showing only the header and an empty
list): "it did not render; the index page must be as simple as possible and load fast".  The page used to wait for 41
fetches (index.json + every set file) before drawing anything; in the Lark webview one slow fetch left it empty.

    python3 bin/decksindex.py      # rerun after lab/bank/trial changes
Writes: lab/decks.html between <!-- list:begin --> and <!-- list:end --> (plain <a> links, works without JS), and
lab/bank/trial/search.json (word, zh, root -> set file; loaded only when the user types in the search box).
Concept sets link to scenes.html (3D scenes, fix.archive/14), root sets to deck.html.
"""
import html
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TRIAL = ROOT / "lab/bank/trial"
PAGE = ROOT / "lab/decks.html"


def main():
    sets = json.loads((TRIAL / "index.json").read_text())["sets"]
    rows, search, last = [], [], ""
    for s in sorted(sets, key=lambda s: (s["kind"] != "root", s["file"])):
        grp = "\u8bcd\u6839\u7ec4" if s["kind"] == "root" else "\u4e3b\u9898\u7ec4"
        if grp != last:
            rows.append(f"<h2>{grp}</h2>"); last = grp
        page = "deck.html" if s["kind"] == "root" or not (TRIAL / f'{s["file"]}.scenes.json').exists() else "scenes.html"
        words = " \u00b7 ".join(html.escape(w) for w in s["first"])
        root = f'\u3000\u8bcd\u6839 {html.escape(" / ".join(s["root"]))}' if s.get("root") else ""
        rows.append(f'<a class="set" href="{page}?set={s["file"]}" data-f="{s["file"]}"><span class="n">{html.escape(s.get("name_zh") or s["name"])}</span>'
                    f'<span class="c">{s["n"]} \u8bcd</span><div class="w">{words}{root}</div></a>')
        d = json.loads((TRIAL / f'{s["file"]}.json').read_text())
        for c in d["cards"]:
            search.append([c["word"].lower(), c["zh"], (c.get("root") or "").lower(), s["file"]])
    (TRIAL / "search.json").write_text(json.dumps(search, ensure_ascii=False, separators=(",", ":")))
    p = PAGE.read_text(encoding="utf-8")
    block = "<!-- list:begin (bin/decksindex.py) -->\n" + "\n".join(rows) + "\n<!-- list:end -->"
    p = re.sub(r"<!-- list:begin.*?<!-- list:end -->", lambda m: block, p, count=1, flags=re.S)
    PAGE.write_text(p, encoding="utf-8")
    print(f"decks.html: {len(sets)} sets inline; search.json: {len(search)} words, {(TRIAL / 'search.json').stat().st_size} bytes")


if __name__ == "__main__":
    main()

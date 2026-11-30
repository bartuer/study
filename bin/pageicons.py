#!/usr/bin/env python3
"""One single-character icon per lab page, for chat link previews and home-screen icons.

Owner 2026-11-30T02:02Z (translated from Chinese, with a screenshot of a WeChat chat full of our links): "When we share
these links in WeChat, there is no icon saying what the thing is.  Can we make an icon of a single Chinese character or
symbol, so the cards are clear at a glance in WeChat?"

    /tmp/tts-venv/bin/python bin/pageicons.py          # needs Pillow; fetches each glyph's font subset once (cached)

For every page in lab/icon/pages.json: lab/icon/<page>.png (512 px, og:image / WeChat card thumb) and lab/icon/<page>-180.png
(apple-touch-icon / favicon), one character on a coloured rounded tile; then it writes the share tags into the page
<head> between <!-- share:begin --> and <!-- share:end --> (idempotent).  og:image must be an absolute https URL, so
BASE is the public devtunnel origin.  Glyph font: Noto Serif SC Black (SIL OFL 1.1), per-character subset from the
Google Fonts css2 text= API, cached in /tmp/pageicons-font.
"""
import hashlib
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LAB = ROOT / "lab"
OUT = LAB / "icon"
BASE = "https://2td98m2q-8088.jpe1.devtunnels.ms/lab/"
CACHE = Path("/tmp/pageicons-font")
PAGES_JSON = OUT / "pages.json"     # page -> [glyph, tile colour, Chinese og:description] (user-facing text lives in data)
PAGES = {k: tuple(v) for k, v in __import__("json").loads(PAGES_JSON.read_text(encoding="utf-8")).items() if not k.startswith("_")}


def glyph_font(ch):
    """Noto Serif SC 900 subset containing just `ch` (Google Fonts css2 text= API); cached by character."""
    CACHE.mkdir(exist_ok=True)
    f = CACHE / (hashlib.sha1(ch.encode()).hexdigest()[:12] + ".ttf")
    if not f.exists():
        css_url = "https://fonts.googleapis.com/css2?family=Noto+Serif+SC:wght@900&text=" + urllib.parse.quote(ch)
        css = urllib.request.urlopen(urllib.request.Request(css_url, headers={"User-Agent": "Mozilla/5.0"}), timeout=30).read().decode()
        url = re.search(r"url\((https://[^)]+)\)", css).group(1)
        f.write_bytes(urllib.request.urlopen(url, timeout=30).read())
    return f


def render(ch, colour, size):
    from PIL import Image, ImageDraw, ImageFont
    S = size * 4                                                   # supersample, then downscale for smooth edges
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([0, 0, S - 1, S - 1], radius=int(S * .22), fill=colour)
    font = ImageFont.truetype(str(glyph_font(ch)), int(S * .66))
    l, t, r, b = d.textbbox((0, 0), ch, font=font)
    d.text(((S - (r - l)) / 2 - l, (S - (b - t)) / 2 - t), ch, font=font, fill="#fffdf9")
    return im.resize((size, size), Image.LANCZOS)


def head_tags(page, ch, desc, title):
    name = page[:-5]
    img = f"{BASE}icon/{name}.png"
    return "\n".join([
        "<!-- share:begin (bin/pageicons.py; owner 11-30 02:02Z: a one-character icon per page for WeChat link cards) -->",
        f'<meta property="og:title" content="{title}">',
        f'<meta property="og:description" content="{desc}">',
        f'<meta property="og:image" content="{img}">',
        '<meta property="og:image:width" content="512"><meta property="og:image:height" content="512">',
        f'<meta property="og:url" content="{BASE}{page}">',
        '<meta property="og:type" content="website">',
        f'<meta name="description" content="{desc}">',
        f'<link rel="icon" type="image/png" href="icon/{name}-180.png">',
        f'<link rel="apple-touch-icon" href="icon/{name}-180.png">',
        "<!-- share:end -->"])


def main():
    OUT.mkdir(exist_ok=True)
    only = set(sys.argv[1:])
    for page, (ch, colour, desc) in PAGES.items():
        if only and page not in only:
            continue
        p = LAB / page
        html = p.read_text(encoding="utf-8")
        title = (re.search(r"<title>([^<]*)</title>", html) or [None, page])[1].strip()
        name = page[:-5]
        render(ch, colour, 512).convert("RGB").save(OUT / f"{name}.png", optimize=True)   # JPG/PNG without alpha: WeChat thumbs
        render(ch, colour, 180).save(OUT / f"{name}-180.png", optimize=True)
        tags = head_tags(page, ch, desc, title)
        if "<!-- share:begin" in html:
            html = re.sub(r"<!-- share:begin.*?<!-- share:end -->", lambda m: tags, html, count=1, flags=re.S)
        else:
            html = re.sub(r"(<title>[^<]*</title>)", lambda m: m.group(1) + "\n" + tags, html, count=1)
        p.write_text(html, encoding="utf-8")
        print(f"{page:15s} {ch} {colour}  icon/{name}.png")


if __name__ == "__main__":
    main()

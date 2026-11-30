#!/usr/bin/env python3
"""Generated picture -> SVG whose objects are real groups (owner 2026-11-30, translated from Chinese): 08:49Z "the art of the
SVG drawn directly is not good; if we first generate a picture and then convert the picture to SVG, wouldn't we get very
precise boundaries?"; 08:50Z "generate the picture first, then do object recognition AND vectorisation at the same time,
and finally get the exact boundary of each object".

    /tmp/tts-venv/bin/python bin/vectorize.py lab/illus/kitchen-qwen-image-3.0-pro.spots.json

Steps (all offline on c16 once the picture exists):
1. VECTORISE: vtracer (colour mode, stacked) turns the raster into filled colour regions -- the picture's own art.
2. RECOGNISE: the spots file already holds, per word, the vision model's box (qwen4-max) and the SlimSAM outline
   (bin/sam-outline.cjs, c16_yiqine_1).  Each outline is rasterised to a mask.
3. COMBINE: each object is cut out of the picture by its mask (transparent elsewhere) and traced ON ITS OWN, so the
   object's vector edge is exactly the recognised boundary, drawn in the picture's own colours.  (MEASURED first try:
   tracing the whole picture and assigning paths to objects by overlap gave IoU 0.03-0.95 vs the SAM mask -- big
   colour regions straddle object edges, e.g. tap 0.05, bowl 0.07 -- so per-object tracing replaced it.)
4. WRITE lab/illus/<name>.vec.svg: <g class="bg"> (the whole picture traced) + one <g data-word="..."> per object,
   big objects first so a small one on top (lid on pot) is what a tap hits.  Paths carry absolute coordinates (no
   transform) -- the format lab/flat.html?src=vec reads.  Replaces c16_yiqine_1's bin/vec-group.cjs + bin/vectorise.py
   (whole-picture patches grouped by outline), agreed in the room 09:13Z.
"""
import json
import re
import time
import sys
from pathlib import Path

import cv2
import numpy as np
import vtracer
from svgelements import Path as SvgPath

ROOT = Path(__file__).resolve().parents[1]


def mask_of_poly(polys, w, h):
    m = np.zeros((h, w), np.uint8)
    for p in polys:
        if not p: continue
        cv2.fillPoly(m, [np.array(p, np.int32).reshape(-1, 2)], 1)
    return m


def trace(rgba, cfg, dx=0, dy=0):
    """vtracer on an RGBA image (transparent = keyed out) -> list of (d, fill); the crop offset (dx, dy) is added to the
    first M of every subpath (vtracer writes absolute M then relative segments), so the paths need no transform --
    lab/flat.html builds Path2D from the raw d for its hit tests"""
    ok, buf = cv2.imencode(".png", cv2.cvtColor(rgba, cv2.COLOR_RGBA2BGRA))
    svg = cfg.convert_bytes(buf.tobytes(), "png")
    out = []
    for d, fill, extra in re.findall(r'<path d="([^"]+)" fill="([^"]+)"([^>]*)/>', svg):
        m = re.search(r'translate\(([-\d.]+),\s*([-\d.]+)\)', extra)
        ox, oy = dx + (float(m.group(1)) if m else 0), dy + (float(m.group(2)) if m else 0)
        if ox or oy:     # vtracer mixes absolute M/C with relative c/m: translate the parsed path, write it absolute
            pth = SvgPath(d) * f"translate({ox},{oy})"; pth.reify(); d = pth.d()
            d = re.sub(r"(\d+\.\d{1,1})\d+", r"\1", d)            # 0.1 px is plenty
        out.append((d, fill))
    return out


def main():
    spots_path = Path(sys.argv[1])
    sp = json.loads(spots_path.read_text())
    img = spots_path.parent / sp["image"]
    w, h = sp["w"], sp["h"]
    rgb = cv2.cvtColor(cv2.imread(str(img)), cv2.COLOR_BGR2RGB)
    cfg = vtracer.Config(clustering="color-cluster", hierarchical="stacked", mode="spline", filter_speckle=4, color_precision=6,
                         layer_difference=16, corner_threshold=60, length_threshold=4.0, splice_threshold=45, path_precision=0)
    polys = {k: [p for p in v if p] for k, v in sp["polys"].items() if v and any(v)}    # SAM found no outline -> no group
    masks = {k: mask_of_poly(v, w, h) for k, v in polys.items()}
    # paint order: big objects first, small ones on top (lid over pot, egg over pan) -- tap hits the top one
    words = sorted(masks, key=lambda k: -int(masks[k].sum()))
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}">',
           "<!-- bin/vectorize.py: the generated picture traced by vtracer; each <g data-word> is that object cut out by "
           "its SlimSAM mask (lab/illus/*.spots.json) and traced on its own, so its edge IS the recognised boundary -->"]
    t0 = time.time()
    # background: coarser (it is never tapped); objects keep the fine trace
    cfg_bg = vtracer.Config(clustering="color-cluster", hierarchical="stacked", mode="spline", filter_speckle=10, color_precision=5,
                            layer_difference=28, corner_threshold=60, length_threshold=6.0, splice_threshold=45, path_precision=0)
    bg = trace(np.dstack([rgb, np.full((h, w), 255, np.uint8)]), cfg_bg)
    out.append('<g class="bg">' + "".join(f'<path d="{d}" fill="{f}"/>' for d, f in bg) + "</g>")
    stats = {}
    for k in words:
        m = masks[k]; ys, xs = np.nonzero(m)
        x0, x1, y0, y1 = max(0, xs.min() - 2), min(w, xs.max() + 3), max(0, ys.min() - 2), min(h, ys.max() + 3)
        crop = np.dstack([rgb[y0:y1, x0:x1], (m[y0:y1, x0:x1] * 255).astype(np.uint8)])
        ps = trace(crop, cfg, x0, y0)
        # first path = the SAM outline, invisible: an exact, gap-free hit target (vtracer leaves hairline gaps between
        # colour regions; measured tap-at-focus 26/28 without it)
        hit = " ".join("M" + " L".join(f"{x},{y}" for x, y in p) + "Z" for p in polys[k])
        out.append(f'<g data-word="{k}"><path d="{hit}" fill="#000" fill-opacity="0"/>' + "".join(f'<path d="{d}" fill="{f}"/>' for d, f in ps) + "</g>")
        stats[k] = {"paths": len(ps), "px": int(m.sum())}
    out.append("</svg>")
    dst = spots_path.with_name(spots_path.name.replace(".spots.json", ".vec.svg"))
    dst.write_text("\n".join(out))
    print(f"{dst.name}: background {len(bg)} paths + {len(words)} objects ({sum(v['paths'] for v in stats.values())} paths) "
          f"in {time.time() - t0:.1f} s, {dst.stat().st_size / 1024:.0f} KB; no outline: {[k for k in sp['polys'] if k not in polys]}")


if __name__ == "__main__":
    main()

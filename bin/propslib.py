#!/usr/bin/env python3
"""Grow lab/props/ (CC0 Kenney models, manifest.json) from the downloaded kits to a broad prop library.

Owner 2026-11-30 (translated from Chinese): 04:12Z "these models are far too simple, even really boring"; 04:15Z "we very
much need a set of open-source 3D models".  c16_yiqine_1 chose Kenney.nl (CC0, small GLB, animated characters) and
vendored 57 models (fix.archive/16).  This adds the rest of the useful OBJECTS from the 14 downloaded kits: structural
pieces (tiles, walls, rails, road and cliff segments) and near-duplicate variants are dropped, one model per name stem.

    python3 bin/propslib.py [/tmp/ml]     # kits unpacked by c16_yiqine_1 (kenney.nl, one zip per kit)
Writes lab/props/<kit>/<name>.glb (+ the kit's Textures/colormap.png and License.txt) and adds each name to
manifest.json "models" with a one-line "tags" index the scene writer (bin/scenegen.py) chooses from.
"""
import json
import os
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROPS = ROOT / "lab/props"
SRC = Path(sys.argv[1] if len(sys.argv) > 1 else "/tmp/ml")
MAX_BYTES = 200_000
SKIP = re.compile(r"(^block|spline|^supports?|rail|ramp|^wall|fence|^tile|corner|overhang|^edge|cliff|^path|^ground|^platform|^road|"
                  r"roof|stairs|^floor|^side|curve|straight|-half|_end|^cap|gate|cabin-|trainset|track|^hole|bend|narrow|^bump|crops_|"
                  r"debris|bridge|building-type|building-[a-z]$|^detail|driveway|^column|^door-rotate|^doorway|planter|^grass|^rock_|"
                  r"^stone_|sign-|lamp-|paneling|metal-panel|structure|obstacle|spike|split|^start$|^open$|^race|^poles$|^pipe$|"
                  r"kitchenCabinet|kitchenBar|low-detail|tunnel|^support|lever|button-|resource-|patch-|snow-flat|snow-bunker|"
                  r"wheel-|-raw$|-wrapper$|-lid$|-stick$|-cane$|-empty$|-slice$|-cut$|_dark|_fall|darkh|Detailed|Tall[A-D]|"
                  r"Small[0-9A-D]|Round[A-F]|Default[AB]|Ground[AB]|-[a-c]$|-upgraded$|-deluxe$)")


def stem(n):
    """near-duplicate key: tree_pineTallA -> tree_pine, rock-flat-grass -> rock, chairModernCushion -> chair"""
    s = re.sub(r"([a-z])([A-Z])", r"\1_\2", n).lower().replace("-", "_")
    parts = s.split("_")
    keep2 = {"tree", "plant", "cup", "bowl", "plate", "ice", "soda", "bottle", "character", "animal", "tool", "weapon", "kitchen",
             "bed", "lamp", "table", "lounge", "bathroom", "computer", "television", "shopping", "cash", "coin", "ball", "present",
             "train", "tent", "aid", "meat", "burger", "donut", "candy", "sushi", "maki", "pizza", "cake", "cookie", "popsicle",
             "sock", "snowman", "wreath", "statue", "stump", "log", "mushroom", "chair", "sofa", "rug", "pillow", "speaker", "cooking",
             "utensil", "loaf", "pan", "pot", "wine", "shaker", "flag", "club"}
    return "_".join(parts[:2]) if parts[0] in keep2 and len(parts) > 1 else parts[0]


def main():
    man = json.loads((PROPS / "manifest.json").read_text())
    have = dict(man["models"])
    best = {}
    for p in SRC.glob("*/Models/*/*.glb"):
        n, kit = p.stem, p.parts[len(SRC.parts)]
        if SKIP.search(n) or p.stat().st_size > MAX_BYTES:
            continue
        k = stem(n)
        cur = best.get(k)
        if n in have or cur is None or (cur[0] not in have and len(n) < len(cur[0])):
            best[k] = (n, kit, p)
    added = 0
    for k, (n, kit, p) in sorted(best.items()):
        if n in have:
            continue
        dst = PROPS / kit; dst.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, dst / p.name)
        tex = p.parent / "Textures"
        if tex.is_dir() and not (dst / "Textures").exists():
            shutil.copytree(tex, dst / "Textures")
        lic = SRC / kit / "License.txt"
        if lic.exists() and not (dst / "License.txt").exists():
            shutil.copy2(lic, dst / "License.txt")
        have[n] = f"{kit}/{p.name}"; added += 1
    man["models"] = dict(sorted(have.items()))
    man["tags"] = {n: re.sub(r"([a-z])([A-Z])", r"\1 \2", n).replace("-", " ").replace("_", " ").lower() for n in man["models"]}
    (PROPS / "manifest.json").write_text(json.dumps(man, ensure_ascii=False, indent=1))
    size = sum(f.stat().st_size for f in PROPS.rglob("*") if f.is_file())
    print(f"props: +{added} models -> {len(man['models'])} named models + {len(man['types'])} types; lab/props {size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()

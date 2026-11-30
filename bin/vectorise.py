#!/usr/bin/env python3
"""Raster picture -> colour SVG with vtracer (owner 11-30 08:49Z: "generate a picture first, then convert it to SVG").
    pip install vtracer   (1.0, Rust; a venv on c16: /tmp/wnvenv)
    python3 bin/vectorise.py in.jpg out.svg [--speckle 10]
MEASURED on the 1664x928 kitchen: speckle 10 -> 622 patches, 507 KB, 1.8 s.  bin/vec-group.cjs then groups the patches by
word (SAM outlines)."""
import argparse
import vtracer

ap = argparse.ArgumentParser()
ap.add_argument("src"); ap.add_argument("dst"); ap.add_argument("--speckle", type=int, default=10)
a = ap.parse_args()
vtracer.convert_file(a.src, a.dst, vtracer.Config(filter_speckle=a.speckle, color_precision=6, layer_difference=16))
s = open(a.dst).read()
print(f"vectorise: {s.count('<path')} paths, {len(s) // 1024} KB -> {a.dst}")

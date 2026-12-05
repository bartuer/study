#!/usr/bin/env python3
"""Precompute lab/geo/data.json for lab/geo.html -- the geospatial-index lesson (owner 2026-12-05T11:34Z, Lark group
oc_08aad: explain everything this group discussed about geo indexing -- geohash, S2 covering, polygon tests, BKD,
the Doris geo-index fork -- with WebGL + formulas + highlighted code + narration, on real map data).

    /tmp/tts-venv/bin/python bin/geo_lesson.py        # needs s2sphere + shapely (pip into /tmp/tts-venv)

Inputs (fetched once into /workspace/tmp_c16y1/geo-src or $GEO_SRC):
  DataV GeoAtlas (Aliyun) Beijing district outlines 110000_full.json, Haidian 110108.json;
  Natural Earth ne_110m_land.geojson (public domain) for the globe.
Everything the page animates is computed HERE with the same algorithms the narration explains, so the numbers
shown on the page are measured, not drawn by hand:
  - geohash cells (own encoder) at precision 5 and 6, classified INTERIOR / BOUNDARY / OUTSIDE against Haidian;
  - S2 cells (s2sphere) and a greedy RegionCoverer (max_cells, max_level) recorded wave by wave;
  - the Hilbert order of level-12 cells over Haidian's bbox, and the cover -> merged BIGINT ranges of cover.cpp;
  - ray-casting crossings for one inside and one outside point;
  - 3000 sample points with exact / covering verdicts (how many need the exact recheck).
"""
import json, math, os, random, urllib.request
from pathlib import Path

import s2sphere as s2
from shapely.geometry import LineString, Point, Polygon, shape, box
from shapely.ops import unary_union

ROOT = Path(__file__).resolve().parents[1]
SRC = Path(os.environ.get("GEO_SRC", "/workspace/tmp_c16y1/geo-src")); SRC.mkdir(parents=True, exist_ok=True)
OUT = ROOT / "lab/geo/data.json"
URLS = {"bj": "https://geo.datav.aliyun.com/areas_v3/bound/110000_full.json",
        "hd": "https://geo.datav.aliyun.com/areas_v3/bound/110108.json",
        "land": "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/ne_110m_land.geojson"}
R6 = lambda v: round(v, 5)


def load(name):
    f = SRC / f"{name}.json"
    if not f.exists():
        f.write_bytes(urllib.request.urlopen(urllib.request.Request(URLS[name], headers={"User-Agent": "Mozilla/5.0"}), timeout=60).read())
    return json.loads(f.read_text())


def rings(geom, tol):
    g = geom.simplify(tol, preserve_topology=True)
    polys = [g] if g.geom_type == "Polygon" else list(g.geoms)
    return [[[R6(x), R6(y)] for x, y in p.exterior.coords] for p in polys]


# ---------------- geohash (own encoder: interleave lon/lat bits, lon first, base32) ----------------
B32 = "0123456789bcdefghjkmnpqrstuvwxyz"


def gh_encode(lat, lon, n):
    lo, la, bits, out, even = [-180.0, 180.0], [-90.0, 90.0], 0, "", True
    for i in range(n * 5):
        r, v = (lo, lon) if even else (la, lat)
        mid = (r[0] + r[1]) / 2
        if v >= mid: bits = bits * 2 + 1; r[0] = mid
        else: bits = bits * 2; r[1] = mid
        even = not even
        if i % 5 == 4: out += B32[bits]; bits = 0
    return out


def gh_box(h):
    lo, la, even = [-180.0, 180.0], [-90.0, 90.0], True
    for c in h:
        d = B32.index(c)
        for k in range(4, -1, -1):
            r = lo if even else la
            mid = (r[0] + r[1]) / 2
            if (d >> k) & 1: r[0] = mid
            else: r[1] = mid
            even = not even
    return lo[0], la[0], lo[1], la[1]


def gh_children(h):
    return [h + c for c in B32]


def classify(geom, poly, prep_inner):
    if not geom.intersects(poly): return "o"
    return "i" if poly.contains(geom) else "b"


# ---------------- S2 helpers ----------------
def cell_poly(cid):
    c = s2.Cell(cid)
    pts = []
    for k in range(4):
        ll = s2.LatLng.from_point(c.get_vertex(k)); pts.append((ll.lng().degrees, ll.lat().degrees))
    return Polygon(pts)


def cell_rec(cid, st):
    p = cell_poly(cid)
    return {"t": cid.to_token(), "l": cid.level(), "s": st, "v": [[R6(x), R6(y)] for x, y in list(p.exterior.coords)[:4]]}


def greedy_cover(poly, start_level, max_level, max_cells):
    """S2RegionCoverer-style greedy, recorded per wave: split the largest BOUNDARY cells while the result still fits."""
    minx, miny, maxx, maxy = poly.bounds
    rect = s2.LatLngRect.from_point_pair(s2.LatLng.from_degrees(miny, minx), s2.LatLng.from_degrees(maxy, maxx))
    cov = s2.RegionCoverer(); cov.min_level = cov.max_level = start_level; cov.max_cells = 1000
    cells = []
    for cid in cov.get_covering(rect):
        st = classify(cell_poly(cid), poly, None)
        if st != "o": cells.append((cid, st))
    waves = [[cell_rec(c, s) for c, s in cells]]
    level = start_level
    while level < max_level:
        bnd = [c for c, s in cells if s == "b" and c.level() == level]
        if not bnd: break
        n, split = len(cells), {}
        for c in bnd:                                   # S2: refine while the result still fits in max_cells
            kids = [(k, classify(cell_poly(k), poly, None)) for k in c.children()]
            kids = [(k, s) for k, s in kids if s != "o"]
            if n + len(kids) - 1 > max_cells: break
            n += len(kids) - 1; split[c.id()] = kids
        if not split: break
        new = []
        for c, s in cells:
            new.extend(split[c.id()] if c.id() in split else [(c, s)])
        cells = new; level += 1
        waves.append([cell_rec(c, s) for c, s in cells])
        if len(split) < len(bnd): break
    return cells, waves


def ranges_at(cells, level):
    """cover.cpp: every covering cell -> [range_min.parent(level), range_max.parent(level)], merged when adjacent."""
    out = []
    for c, _ in sorted(cells, key=lambda x: x[0].id()):
        first = c.range_min().parent(level); last = c.range_max().parent(level)
        if out and first.id() <= out[-1][1].next().id(): out[-1][1] = last
        else: out.append([first, last])
    return out


def main():
    bj, hd, land = load("bj"), load("hd"), load("land")
    hd_geom = unary_union([shape(f["geometry"]) for f in hd["features"]])
    hd_poly = max(hd_geom.geoms, key=lambda g: g.area) if hd_geom.geom_type == "MultiPolygon" else hd_geom
    hd_poly = hd_poly.simplify(0.0008, preserve_topology=True)
    districts = [{"n": f["properties"]["name"], "r": rings(shape(f["geometry"]), 0.003)} for f in bj["features"]]
    world = [r for f in land["features"] for r in rings(shape(f["geometry"]), 0.4)]
    lon0, lat0 = hd_poly.centroid.x, hd_poly.centroid.y
    minx, miny, maxx, maxy = hd_poly.bounds
    D = {"origin": [R6(lon0), R6(lat0)], "haidian": [[R6(x), R6(y)] for x, y in hd_poly.exterior.coords],
         "bbox": [R6(minx), R6(miny), R6(maxx), R6(maxy)], "districts": districts, "world": world}
    km2 = lambda g: g.area * (111.32 ** 2) * math.cos(math.radians(lat0))
    D["areas"] = {"poly_km2": round(km2(hd_poly)), "bbox_km2": round(km2(box(minx, miny, maxx, maxy)))}

    # geohash precision 5 over the bbox, then precision 6 inside the boundary ones
    seen, g5 = set(), []
    lat = miny
    while lat <= maxy + 0.05:
        lon = minx
        while lon <= maxx + 0.05:
            h = gh_encode(lat, lon, 5)
            if h not in seen:
                seen.add(h); x0, y0, x1, y1 = gh_box(h); g5.append((h, classify(box(x0, y0, x1, y1), hd_poly, None)))
            lon += 0.02
        lat += 0.02
    g5 = [(h, s) for h, s in g5 if s != "o"]
    g6 = []
    for h, s in g5:
        if s != "b": continue
        for k in gh_children(h):
            x0, y0, x1, y1 = gh_box(k); st = classify(box(x0, y0, x1, y1), hd_poly, None)
            if st != "o": g6.append((k, st))
    D["gh5"] = [{"h": h, "s": s, "b": [R6(v) for v in gh_box(h)]} for h, s in g5]
    D["gh6"] = [{"h": h, "s": s, "b": [R6(v) for v in gh_box(h)]} for h, s in g6]
    D["gh_demo"] = {"lat": 39.9928, "lon": 116.3055, "h": gh_encode(39.9928, 116.3055, 7)}   # Peking University east gate area

    # S2 greedy covering of Haidian (max 64 cells, like Doris kDefaultMaxCells) and a fine interior/boundary band
    cells, waves = greedy_cover(hd_poly, 9, 16, 64)
    D["s2_waves"] = waves
    rng = ranges_at(cells, 16)
    last = D["s2_waves"][-1]
    for rec, (c, _) in zip(last, cells):           # which merged BIGINT range each covering cell falls in
        f = c.range_min().parent(16).id()
        rec["r"] = next(k for k, (a, b) in enumerate(rng) if a.id() <= f <= b.id())
    D["s2_cover"] = {"cells": len(cells), "interior": sum(1 for _, s in cells if s == "i"), "ranges16": len(rng),
                     "levels": sorted({c.level() for c, _ in cells}),
                     "range_sample": [[str(s2_bigint(a.id())), str(s2_bigint(b.id()))] for a, b in rng[:3]]}
    fine, fwaves = greedy_cover(hd_poly, 9, 13, 100000)
    D["s2_fine"] = [cell_rec(c, s) for c, s in fine]

    # Hilbert order: level-12 cells over the bbox, sorted by id
    cov = s2.RegionCoverer(); cov.min_level = cov.max_level = 12; cov.max_cells = 5000
    rect = s2.LatLngRect.from_point_pair(s2.LatLng.from_degrees(miny, minx), s2.LatLng.from_degrees(maxy, maxx))
    hil = sorted(cov.get_covering(rect), key=lambda c: c.id())
    D["hilbert"] = [[R6(s2.LatLng.from_point(s2.Cell(c).get_center()).lng().degrees), R6(s2.LatLng.from_point(s2.Cell(c).get_center()).lat().degrees)] for c in hil]
    D["hilbert_l"] = 12

    # S2 face grid on the globe: level-2 cell outlines (96 cells), sampled along edges
    lv2 = []
    c = s2.CellId.begin(2)
    while c != s2.CellId.end(2):
        cell = s2.Cell(c); pts = []
        for k in range(4):
            a, b = cell.get_vertex(k), cell.get_vertex((k + 1) % 4)
            for t in range(8):
                p = [a[i] * (1 - t / 8) + b[i] * t / 8 for i in range(3)]; n = math.sqrt(sum(v * v for v in p))
                pts.append([round(v / n, 4) for v in p])
        lv2.append({"f": c.face(), "p": pts}); c = c.next()
    D["s2_grid2"] = lv2

    # ray casting: one point inside (Peking University), one outside (Chaoyang, Sanlitun)
    def ray(px, py):
        line = LineString([(px, py), (maxx + 0.05, py)])
        x = line.intersection(hd_poly.exterior)
        pts = [] if x.is_empty else ([x] if x.geom_type == "Point" else [g for g in getattr(x, "geoms", []) if g.geom_type == "Point"])
        return {"p": [px, py], "x": [[R6(q.x), R6(q.y)] for q in sorted(pts, key=lambda q: q.x)],
                "inside": hd_poly.contains(Point(px, py))}
    D["rays"] = [ray(116.3055, 39.9928), ray(116.200, 39.9800 + 0.0003)]
    D["rays"][1] = ray(116.12, 40.02) if D["rays"][1]["inside"] else D["rays"][1]

    # sample "vehicle" points: exact vs covering verdicts
    random.seed(7)
    bx0, by0, bx1, by1 = minx - 0.08, miny - 0.06, maxx + 0.08, maxy + 0.06
    lookup = {c.id(): s for c, s in cells}
    pts, stat = [], {"in": 0, "cand": 0, "sure": 0, "recheck": 0}
    for _ in range(3000):
        x, y = random.uniform(bx0, bx1), random.uniform(by0, by1)
        leaf = s2.CellId.from_lat_lng(s2.LatLng.from_degrees(y, x))
        st = "o"
        for c, s in cells:
            if c.contains(leaf): st = s; break
        exact = hd_poly.contains(Point(x, y))
        stat["in"] += exact; stat["cand"] += st != "o"; stat["sure"] += st == "i"; stat["recheck"] += st == "b"
        pts.append([R6(x), R6(y), st, 1 if exact else 0])
    D["points"] = pts; D["point_stat"] = stat

    # geodesic vs planar edge (city polygon of the Doris bench: 116.2 39.75 -> 116.55 39.75)
    a, b = s2.LatLng.from_degrees(40.05, 116.2).to_point(), s2.LatLng.from_degrees(40.05, 116.55).to_point()
    m = s2.LatLng.from_point((a + b).normalize())
    D["bulge_m"] = round((m.lat().degrees - 40.05) * 111320, 1)
    D["thin"] = [[115.5, 39.5], [117.5, 40.9], [117.49, 40.91], [115.49, 39.51]]

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(D, ensure_ascii=False, separators=(",", ":")))
    print(f"geo_lesson: {OUT} {OUT.stat().st_size // 1024} KB; gh5 {len(g5)} gh6 {len(g6)}; s2 cover {D['s2_cover']}; "
          f"fine {len(fine)}; hilbert {len(hil)}; points {stat}; bulge {D['bulge_m']} m; areas {D['areas']}")


def s2_bigint(u):
    v = u ^ (1 << 63)
    return v - (1 << 64) if v >= (1 << 63) else v


if __name__ == "__main__":
    main()

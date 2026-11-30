#!/usr/bin/env python3
"""LEGO scenes for concept cards, built from real LDraw.org parts (owner 2026-11-30T04:30Z, on the 'band' card:
"a LEGO model set is acceptable too, but it must fit").  Each scene = an .ldr file of official parts placed in LDU
(1 stud = 20 LDU, 1 brick = 24 LDU, -y is up, minifig faces -z); bin/ldraw-pack.mjs packs it into one .mpd.
    python3 bin/legoscene.py OUTDIR          # writes OUTDIR/<word>.ldr for every scene below
    python3 bin/legoscene.py OUTDIR farm     # only the named scene(s); place scenes also write <name>.spots.json
Place scenes (farm) record which part lines stand for which word ("spots"), in type-1 line order, so lab/place.html can
group the loaded parts into hotspots.  Parts are set ON a surface by their measured bounding box (LDRAW env, default
/tmp/ldraw/ldraw), so an animal whose origin is mid-body still stands on the baseplate.
"""
import functools
import json
import math
import os
import sys

SKIN, BLACK, WHITE, RED, BLUE, YELLOW, GREEN = 14, 0, 15, 4, 1, 14, 2
LBG, DBG, BROWN, TAN, GOLD, DPINK, ORANGE, DRED, PURPLE, AZURE = 71, 72, 70, 19, 297, 5, 25, 320, 85, 321


def rot_y(deg):
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return [[c, 0, s], [0, 1, 0], [-s, 0, c]]


def rot_x(deg):
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return [[1, 0, 0], [0, c, -s], [0, s, c]]


def rot_z(deg):
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return [[c, -s, 0], [s, c, 0], [0, 0, 1]]


def mul(a, b):
    return [[sum(a[i][k] * b[k][j] for k in range(3)) for j in range(3)] for i in range(3)]


def app(a, v):
    return [sum(a[i][k] * v[k] for k in range(3)) for i in range(3)]


I3 = [[1, 0, 0], [0, 1, 0], [0, 0, 1]]


LDRAW = os.environ.get("LDRAW", "/tmp/ldraw/ldraw")


@functools.lru_cache(None)
def _index():
    idx = {}
    for d, pre in (("parts", ""), ("p", ""), ("parts/s", "s/"), ("p/48", "48/")):
        if os.path.isdir(f"{LDRAW}/{d}"):
            for f in os.listdir(f"{LDRAW}/{d}"):
                idx.setdefault((pre + f).lower(), f"{LDRAW}/{d}/{f}")
    return idx


@functools.lru_cache(None)
def _box(name):
    """(min, max) per axis of a part, recursing into sub-files; LDU."""
    path = _index().get(name.lower().replace("\\", "/"))
    lo, hi = [1e9] * 3, [-1e9] * 3
    if not path:
        return lo, hi
    for line in open(path, errors="ignore"):
        t = line.split()
        if not t:
            continue
        if t[0] in ("3", "4"):
            v = list(map(float, t[2:2 + 3 * int(t[0])]))
            for i in range(0, len(v), 3):
                for a in range(3):
                    lo[a] = min(lo[a], v[i + a]); hi[a] = max(hi[a], v[i + a])
        elif t[0] == "1" and len(t) >= 15:
            o = list(map(float, t[2:5])); m = list(map(float, t[5:14]))
            clo, chi = _box(" ".join(t[14:]))
            if clo[0] > chi[0]:
                continue
            for cx in (clo[0], chi[0]):
                for cy in (clo[1], chi[1]):
                    for cz in (clo[2], chi[2]):
                        for a in range(3):
                            v = o[a] + m[3 * a] * cx + m[3 * a + 1] * cy + m[3 * a + 2] * cz
                            lo[a] = min(lo[a], v); hi[a] = max(hi[a], v)
    return lo, hi


class Scene:
    def __init__(self, title):
        self.lines = [f"0 {title}", "0 Name: scene.ldr", "0 Author: study lab (bin/legoscene.py) from LDraw.org parts, CC BY 4.0"]
        self.n = 0                 # type-1 lines so far = index of the next part in the loaded group
        self.spots = {}            # spot name -> [part indices]
        self.cur = None

    def spot(self, name):
        """parts added after this call belong to hotspot `name` (None = scenery)"""
        self.cur = name
        return self

    def part(self, name, color, at, m=I3):
        x, y, z = at
        f = " ".join(f"{v:.4g}" for row in m for v in row)
        self.lines.append(f"1 {color} {x:.4g} {y:.4g} {z:.4g} {f} {name}.dat")
        if self.cur:
            self.spots.setdefault(self.cur, []).append(self.n)
        self.n += 1

    def on(self, name, color, x, z, floor=0, turn=0):
        """set a part ON the surface at height `floor` (-y is up): its lowest point (max y after rotation) touches it"""
        R = rot_y(turn)
        lo, hi = _box(name + ".dat")
        bottom = max(app(R, [cx, hi[1], cz])[1] for cx in (lo[0], hi[0]) for cz in (lo[2], hi[2]))
        self.part(name, color, [x, floor - bottom, z], R)

    def minifig(self, x, floor_y, z, turn=0, torso=RED, legs=BLUE, hair="62810", hair_c=BROWN, head="3626cp01",
                hold=None, arms_up=False):
        """Standard minifig, feet on `floor_y` (top surface of what it stands on). hold = (part, color, local offset,
        local matrix) in torso frame -- e.g. a guitar across the chest."""
        R = rot_y(turn)
        o = [x, floor_y - 72, z]           # torso origin; legs end 72 LDU below it

        def put(name, c, local, m=I3):
            p = app(R, local)
            self.part(name, c, [o[0] + p[0], o[1] + p[1], o[2] + p[2]], mul(R, m))
        put("973", torso, [0, 0, 0])
        arm_l, arm_r = (rot_x(0), rot_x(0))
        put("3818", torso, [-15.552, 9, 0], [[0.985, -0.17, 0], [0.17, 0.985, 0], [0, 0, 1]])
        put("3819", torso, [15.552, 9, 0], [[0.985, 0.17, 0], [-0.17, 0.985, 0], [0, 0, 1]])
        put("3820", SKIN, [-23.69, 26.774, -9.898], [[0.985, -0.12, 0.12], [0.17, 0.696, -0.696], [0, 0.707, 0.707]])
        put("3820", SKIN, [23.69, 26.774, -9.898], [[0.985, 0.12, -0.12], [-0.17, 0.696, -0.696], [0, 0.707, 0.707]])
        put("3815", legs, [0, 32, 0])
        put("3816", legs, [0, 44, 0])
        put("3817", legs, [0, 44, 0])
        put(head, SKIN, [0, -24, 0])
        if hair:
            put(hair, hair_c, [0, -24, 0])
        if hold:
            name, c, local, m = hold
            put(name, c, local, m)

    def save(self, path):
        open(path, "w").write("\n".join(self.lines) + "\n")
        if self.spots:
            open(path[:-4] + ".spots.json", "w").write(json.dumps(self.spots, indent=0) + "\n")


def stage(s, w_studs=20, d_studs=12, top=0, color=DBG):
    """A raised stage: plates 6x10 tiled, 1 brick high, top surface at y=top (studs above)."""
    for ix in range(0, w_studs, 10):
        for iz in range(0, d_studs, 6):
            cx = (ix + 5 - w_studs / 2) * 20
            cz = (iz + 3 - d_studs / 2) * 20
            s.part("3033", color, [cx, top, cz])
    for ix in range(-w_studs // 2 + 2, w_studs // 2, 4):       # front skirt of 2x4 bricks under the stage edge
        s.part("3001", BLACK, [ix * 20, top + 8, -(d_studs / 2 - 1) * 20])


def speaker(s, x, z, top):
    for k in range(3):
        s.part("3003", BLACK, [x, top - 24 * (k + 1) + 24 - 24, z])
    for k in range(3):
        s.part("3070bp0i", BLACK, [x, top - 24 * k - 12, z - 20], rot_x(-90))


def mic_stand(s, x, top, z):
    s.part("4150", BLACK, [x, top - 8, z])                 # round tile base (top at top-8)
    s.part("87994", LBG, [x, top - 8 - 60, z])            # bar 3L as the pole: top-68 .. top-8
    s.part("90370p01", BLACK, [x, top - 68 - 18, z])      # microphone, head at mouth height (~top-93)


def drum_kit(s, x, top, z):
    s.part("3941", WHITE, [x, top - 20, z - 4], rot_x(90))           # bass drum, face to the audience
    s.part("4150", RED, [x, top - 20, z - 16], rot_x(90))            # its front head
    s.part("3941", WHITE, [x - 34, top - 24, z - 6])                 # snare (left)
    s.part("4150", WHITE, [x - 34, top - 24 - 8, z - 6])
    s.part("3941", WHITE, [x + 34, top - 24, z - 6])                 # floor tom (right)
    s.part("4150", WHITE, [x + 34, top - 24 - 8, z - 6])
    for cx in (x - 58, x + 58):                                       # two cymbals on stands
        s.part("3957a", LBG, [cx, top - 8, z - 4])
        s.part("4150", BLACK, [cx, top - 8 + 0, z - 4])
        s.part("4740", GOLD, [cx, top - 8 - 88 - 8, z - 4])


def keyboard(s, x, top, z):
    for dx in (-30, 30):                                   # two 1x1 legs, keys at hand height (~top-50)
        s.part("3005", BLACK, [x + dx, top - 24, z])
    s.part("3010", BLACK, [x, top - 48, z])
    s.part("2431px0", WHITE, [x, top - 56, z])


GUITAR_ACROSS = lambda part, c: (part, c, [0, 22, -16], mul(rot_z(-55), rot_y(180)))


def band(out):
    s = Scene("band -- a rock band on a stage: singer, guitarist, keyboard, drummer")
    top = 0
    stage(s, 20, 12, top)
    mic_stand(s, 0, top, -60)
    s.minifig(0, top, -30, hair="92083", hair_c=BLACK, torso=WHITE, legs=BLACK)                 # singer behind the mic
    s.minifig(-110, top, -30, turn=20, hair="62810", hair_c=BROWN, torso=BLACK, legs=BLUE,
              hold=GUITAR_ACROSS("11640p01", RED))                                               # guitarist
    keyboard(s, 110, top, -50)
    s.minifig(110, top, -30, turn=0, hair="62810", hair_c=BLACK, torso=AZURE, legs=DBG)         # keyboard player
    drum_kit(s, 0, top, 60)
    s.minifig(0, top - 24, 100, hair="62810", hair_c=ORANGE, torso=GREEN, legs=BLACK)           # drummer on a riser
    s.part("3001", BLACK, [0, top - 24, 100])            # riser the drummer stands on
    s.part("3001", BLACK, [0, top - 24, 100], rot_y(90))
    speaker(s, -180, -60, top)
    speaker(s, 180, -60, top)
    s.save(os.path.join(out, "band.ldr"))


def guitar(out):
    s = Scene("guitar -- one guitarist playing an acoustic guitar")
    stage(s, 10, 6, 0, TAN)
    s.minifig(0, 0, 0, hair="62810", hair_c=BROWN, torso=BLUE, legs=BLACK, hold=GUITAR_ACROSS("25975p01", ORANGE))
    s.save(os.path.join(out, "guitar.ldr"))


def drum(out):
    s = Scene("drum -- a drum kit with a drummer behind it")
    stage(s, 10, 6, 0, DBG)
    drum_kit(s, 0, 0, -20)
    s.minifig(0, -24, 30, hair="62810", hair_c=BLACK, torso=RED, legs=BLACK)
    s.part("3001", BLACK, [0, -24, 30])
    s.save(os.path.join(out, "drum.ldr"))


def piano(out):
    s = Scene("piano -- a keyboard player")
    stage(s, 10, 6, 0, BROWN)
    keyboard(s, 0, 0, -20)
    s.minifig(0, 0, 0, hair="92083", hair_c=BROWN, torso=PURPLE, legs=BLACK)
    s.save(os.path.join(out, "piano.ldr"))


def farm(out):
    """Place scene for lab/farm.html (owner 11-30 06:53Z, translated: "make two examples, a kitchen scene and farm
    livestock, to see how the models look").  32x32 baseplate; front = -z (minifigs face the camera)."""
    s = Scene("farm -- a farm with a barn, a fenced pasture, livestock, poultry, a pond and a crop field")
    s.part("3811", GREEN, [0, 0, 0])                                   # 32x32 baseplate, top surface y=0
    # barn (back right): red walls 6 bricks high with a wide door, stepped dark-red roof
    s.spot("barn")
    for r in range(6):
        y = -24 * r
        for x in (180, 260):
            s.on("3010", RED, x, 260, y)                                 # back wall
        for z in (140, 220):
            s.on("3010", RED, 140, z, y, 90); s.on("3010", RED, 300, z, y, 90)
        s.on("3004", RED, 160, 100, y); s.on("3004", RED, 280, 100, y)  # front wall either side of the door
        if r >= 4:
            s.on("3010", RED, 220, 100, y)                              # lintel over the door
    for k in range(4):
        y = -24 * (6 + k)
        for x in (180, 260):
            s.on("3010", DRED, x, 110 + 20 * k, y); s.on("3010", DRED, x, 250 - 20 * k, y)
    s.spot("hay")
    for x, z, y in ((40, 170, 0), (80, 170, 0), (60, 170, -24)):
        s.on("3003", YELLOW, x, z, y)
    # pasture: lattice fence 3x3 runs, cows and a horse inside
    s.spot("fence")
    for x in (-260, -180, -100):
        s.on("3633", BROWN, x, -100, 0); s.on("3633", BROWN, x, 140, 0)
    for z in (-60, 20, 100):
        s.on("3633", BROWN, -300, z, 0, 90); s.on("3633", BROWN, -60, z, 0, 90)
    s.spot("cow").on("64452p02", WHITE, -250, 30, 0)
    s.spot("cattle").on("64452p01", BROWN, -170, 50, 0)
    s.spot("horse").on("4493c01", BROWN, -100, 20, 0)
    # sheep and a goat grazing in front of the pasture
    s.spot("lamb").on("1569p01", WHITE, -260, -170, 0, 20)
    s.spot("sheep").on("1569p01", WHITE, -210, -200, 0, -15)
    s.spot("goat").on("95341p01", WHITE, -130, -170, 0, 10)
    # pig in a mud patch
    s.spot("mud").on("3036", BROWN, 10, -10, 0)
    s.spot("pig").on("87621p01", 13, 10, -10, -8)
    # poultry in front of the barn
    s.spot("hen").on("95342p01", WHITE, 120, 40, 0, -20)
    s.spot("rooster").on("95342p01", BROWN, 175, 30, 0, 25)
    s.spot("chick").on("3918", YELLOW, 100, -10, 0); s.on("3918", YELLOW, 135, -20, 0, 30)
    # pond (front right) with a duck and a frog
    s.spot("pond")
    for x in (220, 260):
        for z in (-260, -220, -180):
            s.on("3068b", BLUE, x, z, 0)
    s.spot("duck").on("49661p01", YELLOW, 245, -215, -8)
    s.spot("frog").on("33320", GREEN, 195, -170, 0, 30)
    s.spot("rabbit").on("29685p01", WHITE, 280, -60, 0, -30)
    # crop field (front middle): brown soil plates with green plants in rows, a pumpkin, a spade stuck in the soil
    s.spot("soil")
    for x in (-60, 60):
        s.on("3036", BROWN, x, -240, 0, 90)
    s.spot("crop")
    for x in (-110, -60, -10, 40, 90):
        for z in (-290, -240):
            s.on("6255", GREEN, x, z, -8)
    s.spot("pumpkin").on("51270", ORANGE, 120, -280, -8)
    s.spot("spade").on("3837", LBG, 125, -225, -8)
    # farmer with a pitchfork, and the farm dog
    s.spot("farmer")
    s.minifig(20, 0, -140, hair="30167", hair_c=TAN, torso=BLUE, legs=BLUE)
    s.on("4496", BROWN, 50, -150, 0)
    s.spot("dog").on("93088", TAN, -45, -150, 0, 20)
    s.spot(None)
    s.save(os.path.join(out, "farm.ldr"))


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else "."
    os.makedirs(out, exist_ok=True)
    want = set(sys.argv[2:])
    for f in (band, guitar, drum, piano, farm):
        if not want or f.__name__ in want:
            f(out)
    print("wrote", out)

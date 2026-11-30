#!/usr/bin/env python3
"""LEGO scenes for concept cards, built from real LDraw.org parts (owner 2026-11-30T04:30Z, on the 'band' card:
"a LEGO model set is acceptable too, but it must fit").  Each scene = an .ldr file of official parts placed in LDU
(1 stud = 20 LDU, 1 brick = 24 LDU, -y is up, minifig faces -z); bin/ldraw-pack.mjs packs it into one .mpd.
    python3 bin/legoscene.py OUTDIR          # writes OUTDIR/<word>.ldr for every scene below
"""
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


class Scene:
    def __init__(self, title):
        self.lines = [f"0 {title}", "0 Name: scene.ldr", "0 Author: study lab (bin/legoscene.py) from LDraw.org parts, CC BY 4.0"]

    def part(self, name, color, at, m=I3):
        x, y, z = at
        f = " ".join(f"{v:.4g}" for row in m for v in row)
        self.lines.append(f"1 {color} {x:.4g} {y:.4g} {z:.4g} {f} {name}.dat")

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


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else "."
    os.makedirs(out, exist_ok=True)
    for f in (band, guitar, drum, piano):
        f(out)
    print("wrote", out)

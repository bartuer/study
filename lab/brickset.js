// lab/brickset.js -- LEGO-style building blocks for place scenes (owner 11-30 06:31Z, translated: "one scene model can
// demonstrate many words, e.g. a bank ... use LEGO wherever LEGO can be used").  Parts: Kenney Brick Kit (CC0,
// lab/props/brick-kit, round studs, low-poly): bricks 1x1..2x8, plates 1x1..4x8, slopes, round 1x1.  One stud = 0.0795
// model units; here the whole set is scaled so 1 stud = STUD stage units.  The kit is textured with one colormap, so
// colour is applied by tinting a per-colour material clone (multiply), which keeps the studs' shading.
//
//   import { Bricks } from "./brickset.js";
//   const B = new Bricks(); await B.ready;
//   group.add(B.brick("2x4", "red", x, layer, z, rotY))     // x, z in studs, layer in brick heights (plates = 1/3)
//   group.add(B.wall(len, height, "white", x, z, rotY))     // a run of 1xN bricks, staggered like a real build
//   group.add(B.floor(w, d, "green", x, z))                 // tiled 4x8 plates
import * as THREE from "three";
import { GLTFLoader } from "./vendor/three@0.170.0/loaders/GLTFLoader.js";

export const STUD = 0.2;                          // stage units per stud
const K = STUD / 0.0795;                          // kit units -> stage units
const BRICK_H = 0.114 * K, PLATE_H = 0.05 * K;    // ~0.287, ~0.126
export const LEGO = { red: 0xc91a09, blue: 0x0055bf, yellow: 0xf2cd37, green: 0x237841, white: 0xf4f4f4, black: 0x1b2a34,
  grey: 0xa0a5a9, darkgrey: 0x6c6e68, tan: 0xe4cd9e, brown: 0x582a12, orange: 0xfe8a18, lime: 0xbbe90b, azure: 0x36aebf,
  pink: 0xfc97ac, purple: 0x81007b, darkblue: 0x0a3463, transparent: 0x9ad8f0 };
const PARTS = ["brick-1x1", "brick-1x2", "brick-1x4", "brick-1x6", "brick-1x8", "brick-2x2", "brick-2x4", "brick-2x6", "brick-2x8",
  "brick-1x1-round", "brick-slope-2x2", "brick-slope-2x4", "brick-slope-3x2", "plate-1x1", "plate-1x2", "plate-1x4", "plate-2x2",
  "plate-2x4", "plate-4x4", "plate-4x8", "plate-1x1-round"];

export class Bricks {
  constructor(base = new URL("./props/brick-kit/", import.meta.url)) {
    this.geo = {}; this.mats = {}; this.base = base;
    const L = new GLTFLoader();
    this.ready = Promise.all(PARTS.map(n => L.loadAsync(new URL(n + ".glb", base).href).then(g => {
      g.scene.traverse(o => { if (o.isMesh && !this.geo[n]) { this.geo[n] = o.geometry; this.tex ??= o.material.map; } });
    }).catch(() => {})));
  }
  mat(c) {
    const key = String(c);
    if (!this.mats[key]) {
      const col = LEGO[c] ?? (typeof c === "number" ? c : 0xa0a5a9);
      this.mats[key] = new THREE.MeshStandardMaterial({ color: col, roughness: .35, metalness: 0, transparent: c === "transparent", opacity: c === "transparent" ? .55 : 1 });
    }
    return this.mats[key];
  }
  // one part; size "2x4" etc; kind brick | plate | slope | round
  part(name, color, x = 0, y = 0, z = 0, rot = 0) {
    const g = this.geo[name] || this.geo["brick-1x1"];
    const m = new THREE.Mesh(g, this.mat(color)); m.castShadow = true; m.receiveShadow = true;
    m.scale.setScalar(K); m.position.set(x * STUD, y, z * STUD); m.rotation.y = rot; return m;
  }
  brick(size, color, x, layer = 0, z = 0, rot = 0) { return this.part("brick-" + size, color, x, layer * BRICK_H, z, rot); }
  plate(size, color, x, y = 0, z = 0, rot = 0) { return this.part("plate-" + size, color, x, y, z, rot); }
  // a floor of 4x8 plates covering w x d studs, centred
  floor(w, d, color, x0 = 0, z0 = 0) {
    const g = new THREE.Group();
    for (let i = 0; i < w; i += 8) for (let j = 0; j < d; j += 4)
      g.add(this.plate("4x8", color, x0 - w / 2 + i + 4, 0, z0 - d / 2 + j + 2));
    return g;
  }
  // a wall `len` studs long (along x before rotation), `rows` bricks high, staggered 1x4 bricks; windows: [[from,to,rowFrom,rowTo]]
  wall(len, rows, color, x0 = 0, z0 = 0, rot = 0, { windows = [], y0 = PLATE_H } = {}) {
    const g = new THREE.Group();
    const hole = (a0, a1, r) => windows.some(([a, b, ra, rb]) => a1 > a && a0 < b && r >= ra && r <= rb);
    for (let r = 0; r < rows; r++) {
      const segs = []; let i = 0;
      if (r % 2 && len > 2) { segs.push([0, 2]); i = 2; }          // stagger every other row like a real build
      while (i < len) { const n = len - i >= 4 ? 4 : len - i >= 2 ? 2 : 1; segs.push([i, n]); i += n; }
      for (const [a, n] of segs) if (!hole(a, a + n, r)) g.add(this.part("brick-1x" + n, color, a + n / 2 - len / 2, y0 + r * BRICK_H, 0));
    }
    for (const [a, b, ra, rb] of windows) {                   // glass panes in the openings
      const pane = new THREE.Mesh(new THREE.BoxGeometry((b - a) * STUD, (rb - ra + 1) * BRICK_H, .02), this.mat("transparent"));
      pane.position.set(((a + b) / 2 - len / 2) * STUD, y0 + (ra + rb + 1) / 2 * BRICK_H, 0); g.add(pane);
    }
    g.position.set(x0 * STUD, 0, z0 * STUD); g.rotation.y = rot; return g;
  }
}
export const H = { BRICK: BRICK_H, PLATE: PLATE_H };

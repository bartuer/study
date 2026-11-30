// lab/rootscene.js -- the 3D back of a ROOT card, generated from data instead of hand-built per set.
// Owner 11-30 03:19Z/03:20Z (translated): "these cards need the quality of the noun and root sample sets" and
// "generating only an empty shell of a set is meaningless".  The hand-built samples (rootcards ject/port) show ONE
// idea: the ROOT is an action, the PREFIX is the direction of that action.  This module turns that idea into a rule so
// every root card of every set gets a scene:
//   root  -> scenes-root.json {verb | thing | count, zh}: what the figure does (throw, take, speak, stand, ...)
//            or what object the word is built on (room, day, light, ...);
//   prefix -> DIRS below: where it goes (re = back, ex = out, in = into, sub = under, con = together, ...), or "not";
//   a native compound prefix (bath-room, sun-light) becomes a label on the object.
// Same paper palette, lights, OrbitControls and camera as nouncards/rootcards (R-STUDY-STYLE).
// API: const s = mountRootScene(canvas, rootMap); s.play(card); s.state() -> {kind, dir, verb, labels}.
import * as THREE from "three";
import { OrbitControls } from "./vendor/three@0.170.0/OrbitControls.js";

// prefix -> direction key + the Chinese direction word shown in the scene
const DIRS = {
  re: ["back", "回"], with: ["back", "回"], retro: ["back", "回"],
  pro: ["forward", "向前"], pre: ["before", "预先"], fore: ["before", "预先"], post: ["after", "之后"],
  ex: ["out", "出"], e: ["out", "出"], ef: ["out", "出"], out: ["out", "出"], extra: ["out", "出"],
  in: ["into", "进"], im: ["into", "进"], en: ["into", "进"], em: ["into", "进"], into: ["into", "进"], intro: ["into", "进"],
  sub: ["under", "下"], sup: ["under", "下"], sus: ["under", "下"], sug: ["under", "下"], suc: ["under", "下"], under: ["under", "下"],
  super: ["over", "上"], sur: ["over", "上"], over: ["over", "超过"], up: ["over", "上"],
  ob: ["against", "对着"], op: ["against", "对着"], oc: ["against", "对着"], of: ["against", "对着"], contra: ["against", "反"], anti: ["against", "反"], counter: ["against", "反"],
  con: ["together", "一起"], com: ["together", "一起"], col: ["together", "一起"], cor: ["together", "一起"], co: ["together", "一起"], sym: ["together", "一起"], syn: ["together", "一起"],
  dis: ["apart", "分开"], di: ["apart", "分开"], dif: ["apart", "分开"], se: ["apart", "分开"],
  ab: ["away", "离开"], de: ["down", "向下"], a: ["toward", "在"],
  ad: ["toward", "向"], ac: ["toward", "向"], af: ["toward", "向"], ap: ["toward", "向"], as: ["toward", "向"], at: ["toward", "向"], ag: ["toward", "向"], to: ["toward", "向"], be: ["toward", "使"],
  trans: ["across", "跨过"], per: ["across", "穿过"], dia: ["across", "穿过"], through: ["across", "穿过"],
  inter: ["between", "之间"], intel: ["between", "之间"],
  circum: ["around", "周围"], peri: ["around", "周围"],
  un: ["not", "不"], non: ["not", "不"], mis: ["wrong", "错"], multi: ["many", "多"], bene: ["good", "好"],
};
// "in/im/dis/un" mean NOT when the gloss says so (impossible = not possible, disagree = not agree)
const NEG = new Set(["in", "im", "il", "ir", "un", "dis", "non"]);
const negGloss = zh => /^(不|无|非|没|失|未)/.test(zh || "");

export function dirOf(card) {
  const pre = card.split?.prefix || [];
  for (const p of pre) {
    const k = p.toLowerCase();
    if (NEG.has(k) && negGloss(card.zh)) return { dir: "not", zh: "不", p: k };
    if (DIRS[k]) return { dir: DIRS[k][0], zh: DIRS[k][1], p: k };
  }
  const word = pre.find(p => p.length > 2 && !DIRS[p.toLowerCase()]);     // native compound: bath-room, sun-light
  return { dir: "none", zh: "", p: "", compound: word || "" };
}

export function mountRootScene(cv, ROOTS) {
  const renderer = new THREE.WebGLRenderer({ canvas: cv, antialias: true });
  renderer.setPixelRatio(Math.min(2, devicePixelRatio)); renderer.shadowMap.enabled = true; renderer.outputColorSpace = THREE.SRGBColorSpace;
  const scene = new THREE.Scene(); scene.background = new THREE.Color(0xf3efe6); scene.fog = new THREE.Fog(0xf3efe6, 16, 32);
  const cam = new THREE.PerspectiveCamera(42, 1, .1, 100); const HOME = new THREE.Vector3(0, 3.4, 10.5);
  cam.position.copy(HOME);
  const ctl = new OrbitControls(cam, cv); ctl.target.set(0, 1.4, 0); ctl.enableDamping = true; ctl.enablePan = false;
  ctl.minDistance = 4; ctl.maxDistance = 20; ctl.maxPolarAngle = Math.PI / 2 - .05; ctl.update();
  let userView = false; ctl.addEventListener("start", () => { userView = true; });
  scene.add(new THREE.HemisphereLight(0xffffff, 0xb8a888, 1.3));
  const sun = new THREE.DirectionalLight(0xffffff, 1.7); sun.position.set(4, 8, 5); sun.castShadow = true; sun.shadow.mapSize.set(1024, 1024);
  Object.assign(sun.shadow.camera, { left: -8, right: 8, top: 8, bottom: -8 }); scene.add(sun);
  const ground = new THREE.Mesh(new THREE.PlaneGeometry(40, 40), new THREE.MeshStandardMaterial({ color: 0xe4dccb, roughness: .95 }));
  ground.rotation.x = -Math.PI / 2; ground.receiveShadow = true; scene.add(ground);
  const M = (c, o = {}) => new THREE.MeshStandardMaterial({ color: c, roughness: .55, metalness: .05, ...o });
  const mesh = (g, m, f) => { const x = new THREE.Mesh(g, m); x.castShadow = true; x.receiveShadow = true; f && f(x); return x; };
  const P = (x, y, z = 0) => new THREE.Vector3(x, y, z);

  // ---- label sprites (Chinese action / direction words, compound part)
  function label(text, color = "#1d1d1f", size = .9) {
    const c = document.createElement("canvas"), x = c.getContext("2d"); const f = 96;
    x.font = `700 ${f}px -apple-system, "PingFang SC", system-ui, sans-serif`; const w = Math.ceil(x.measureText(text).width) + 48;
    c.width = w; c.height = f + 40; x.font = `700 ${f}px -apple-system, "PingFang SC", system-ui, sans-serif`;
    x.fillStyle = "#fffdf9e6"; x.beginPath(); x.roundRect(0, 0, w, f + 40, 36); x.fill();
    x.fillStyle = color; x.textBaseline = "middle"; x.fillText(text, 24, (f + 40) / 2 + 4);
    const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace;
    const s = new THREE.Sprite(new THREE.SpriteMaterial({ map: t, depthTest: false })); s.renderOrder = 10;
    s.scale.set(size * w / (f + 40), size, 1); return s;
  }

  // ---- the figure (same build as rootcards), a second person, props
  function person(color) {
    const g = new THREE.Group();
    const body = mesh(new THREE.CapsuleGeometry(.38, 1.1, 8, 16), M(color), m => m.position.y = 1.2); g.add(body);
    g.add(mesh(new THREE.SphereGeometry(.32, 24, 16), M(0xf2c9a0), m => m.position.y = 2.25));
    const sh = new THREE.Group(); sh.position.set(.42, 1.75, 0); g.add(sh);
    sh.add(mesh(new THREE.CapsuleGeometry(.11, .8, 6, 12), M(color), m => m.position.y = -.5));
    g.userData = { body, sh }; return g;
  }
  const man = person(0x3b82f6), other = person(0x16a34a); scene.add(man, other);
  const tokenMat = M(0xe8590c, { emissive: 0x331100 });
  const token = mesh(new THREE.SphereGeometry(.22, 24, 16), tokenMat), token2 = mesh(new THREE.SphereGeometry(.22, 24, 16), tokenMat);
  scene.add(token, token2);
  const trail = new THREE.Line(new THREE.BufferGeometry(), new THREE.LineDashedMaterial({ color: 0xe8590c, dashSize: .2, gapSize: .12 })); scene.add(trail);
  const arrow = new THREE.ArrowHelper(P(1, 0, 0), P(0, .05, 1.8), 3, 0x1d4ed8, .5, .3); scene.add(arrow);
  const wall = mesh(new THREE.BoxGeometry(.3, 2.6, 3), M(0x94a3b8), m => m.position.set(3, 1.3, 0));
  const shelf = mesh(new THREE.BoxGeometry(3.4, .16, 2), M(0x64748b), m => m.position.set(2.4, 1.9, 0));
  const box = new THREE.Group();
  { const mat = M(0xb45309, { transparent: true, opacity: .6 }), t = .08, s = 1.6;
    for (const [w, h, d, x, y, z] of [[s, t, s, 0, 0, 0], [t, s, s, -s / 2, s / 2, 0], [t, s, s, s / 2, s / 2, 0], [s, s, t, 0, s / 2, -s / 2], [s, s, t, 0, s / 2, s / 2]])
      box.add(mesh(new THREE.BoxGeometry(w, h, d), mat, m => m.position.set(x, y, z))); }
  const river = mesh(new THREE.PlaneGeometry(2.4, 6), M(0x3b82f6, { transparent: true, opacity: .75, roughness: .2 }), m => { m.rotation.x = -Math.PI / 2; m.position.set(.6, .02, 0); });
  const posts = new THREE.Group(); for (const x of [.2, 3.2]) posts.add(mesh(new THREE.CylinderGeometry(.14, .14, 2.4, 16), M(0x8b5a2b), m => m.position.set(x, 1.2, 0)));
  const pit = mesh(new THREE.CylinderGeometry(1, 1, .04, 32), M(0x5b4a3a), m => m.position.set(2.6, .02, 0));
  const cross = label("✕", "#e03131", 2.2);
  scene.add(wall, shelf, box, river, posts, pit, cross);
  const PROPS = { wall, shelf, box, river, posts, pit, other, cross };

  // ---- objects for "thing" roots (built from primitives, like nouncards)
  const things = new THREE.Group(); scene.add(things);
  function buildThing(kind, n) {
    const g = new THREE.Group();
    if (kind === "container" || kind === "box") {
      const s = kind === "box" ? 1.4 : 2.4;
      g.add(mesh(new THREE.BoxGeometry(s, s * .8, s), M(kind === "box" ? 0xc2873a : 0xf4e3c3), m => m.position.y = s * .4));
      if (kind === "container") g.add(mesh(new THREE.ConeGeometry(s * .85, s * .6, 4), M(0xb45309), m => { m.position.y = s * .8 + s * .3; m.rotation.y = Math.PI / 4; }));
      g.add(mesh(new THREE.BoxGeometry(s * .3, s * .45, .05), M(0x6b4b1f), m => m.position.set(0, s * .225, s / 2 + .03)));
    } else if (kind === "time") {
      g.add(mesh(new THREE.CylinderGeometry(1.1, 1.1, .15, 48), M(0xfffdf9), m => { m.rotation.x = Math.PI / 2; m.position.y = 1.9; }));
      g.add(mesh(new THREE.TorusGeometry(1.1, .07, 8, 48), M(0x1d1d1f), m => m.position.y = 1.9));
      const hand = new THREE.Group(); hand.position.set(0, 1.9, .1); hand.add(mesh(new THREE.BoxGeometry(.06, .85, .04), M(0xe8590c), m => m.position.y = .4)); g.add(hand); g.userData.hand = hand;
      g.add(mesh(new THREE.CylinderGeometry(.06, .06, 1.2), M(0x8b5a2b), m => m.position.y = .6));
      const s = mesh(new THREE.SphereGeometry(.4, 24, 16), M(0xfbbf24, { emissive: 0x664400 }), m => m.position.set(-3, 3.5, -1)); g.add(s); g.userData.sun = s;
    } else if (kind === "end") {
      g.add(mesh(new THREE.CylinderGeometry(.06, .06, 2.2), M(0x8b5a2b), m => m.position.set(0, 1.1, 0)));
      const c = document.createElement("canvas"); c.width = c.height = 64; const x = c.getContext("2d");
      for (let i = 0; i < 8; i++) for (let j = 0; j < 8; j++) { x.fillStyle = (i + j) % 2 ? "#111" : "#fff"; x.fillRect(i * 8, j * 8, 8, 8); }
      const t = new THREE.CanvasTexture(c); t.magFilter = THREE.NearestFilter;
      g.add(mesh(new THREE.PlaneGeometry(1.1, .7), new THREE.MeshStandardMaterial({ map: t, side: THREE.DoubleSide }), m => m.position.set(.55, 1.85, 0)));
      g.add(mesh(new THREE.BoxGeometry(.08, .02, 4), M(0xffffff), m => m.position.set(0, .02, 0)));
    } else if (kind === "path") {
      g.add(mesh(new THREE.BoxGeometry(9, .04, 1.4), M(0x6b6b6b), m => m.position.y = .02));
      for (let i = -4; i <= 4; i += 1.2) g.add(mesh(new THREE.BoxGeometry(.6, .05, .08), M(0xffffff), m => m.position.set(i, .03, 0)));
    } else if (kind === "line") {
      g.add(mesh(new THREE.BoxGeometry(6, .04, .12), M(0xe8590c), m => m.position.set(0, .03, 0)));
    } else if (kind === "person") {
      const p = person(0x7c3aed); g.add(p); g.add(mesh(new THREE.CylinderGeometry(.3, .38, .3, 24), M(0x1d1d1f), m => m.position.y = 2.6));
    } else if (kind === "spark") {
      const pts = [P(0, 3.4), P(.5, 2.6), P(-.1, 2.3), P(.6, 1.2), P(.1, 1.1), P(.7, .1)];
      for (let i = 0; i < pts.length - 1; i++) { const a = pts[i], b = pts[i + 1], len = a.distanceTo(b);
        g.add(mesh(new THREE.BoxGeometry(.16, len, .16), M(0xfacc15, { emissive: 0x806000 }), m => { m.position.copy(a).add(b).multiplyScalar(.5); m.lookAt(b); m.rotateX(Math.PI / 2); })); }
    } else if (kind === "lamp") {
      g.add(mesh(new THREE.CylinderGeometry(.06, .06, 2.4), M(0x333333), m => m.position.y = 1.2));
      const b = mesh(new THREE.SphereGeometry(.45, 24, 16), M(0xfff3b0, { emissive: 0xffd24a, emissiveIntensity: 1.2 }), m => m.position.y = 2.7); g.add(b);
      const l = new THREE.PointLight(0xffd24a, 6, 6); l.position.y = 2.7; g.add(l); g.userData.glow = b;
    } else if (kind === "flask") {
      const pts = [[.001, 0], [.7, 0], [.75, .1], [.7, .6], [.25, 1.2], [.22, 1.8], [.28, 1.85]].map(([r, y]) => new THREE.Vector2(r, y));
      g.add(mesh(new THREE.LatheGeometry(pts, 32), M(0xdbeafe, { transparent: true, opacity: .5, roughness: .1 })));
      g.add(mesh(new THREE.CylinderGeometry(.62, .7, .5, 32), M(0x22c55e, { transparent: true, opacity: .8 }), m => m.position.y = .27));
      g.userData.bubbles = [0, 1, 2].map(i => { const b = mesh(new THREE.SphereGeometry(.08, 12, 8), M(0xbbf7d0), m => m.position.set((i - 1) * .12, .5, 0)); g.add(b); return b; });
    } else if (kind === "pendulum") {
      g.add(mesh(new THREE.BoxGeometry(2.4, .12, .12), M(0x64748b), m => m.position.y = 3.2));
      const arm = new THREE.Group(); arm.position.y = 3.2; arm.add(mesh(new THREE.CylinderGeometry(.02, .02, 2.2), M(0x333333), m => m.position.y = -1.1));
      arm.add(mesh(new THREE.SphereGeometry(.3, 24, 16), M(0xe8590c), m => m.position.y = -2.3)); g.add(arm); g.userData.arm = arm;
    } else if (kind === "book") {
      for (const s of [-1, 1]) g.add(mesh(new THREE.BoxGeometry(1.2, .08, 1.6), M(0xfffdf9), m => { m.position.set(s * .62, .9, 0); m.rotation.z = -s * .18; }));
      g.add(mesh(new THREE.BoxGeometry(2.6, .06, 1.7), M(0x1d4ed8), m => m.position.y = .82));
      g.add(mesh(new THREE.BoxGeometry(.4, .8, .4), M(0x8b5a2b), m => m.position.y = .4));
    } else if (kind === "count") {
      for (let i = 0; i < n; i++) g.add(mesh(new THREE.BoxGeometry(.5, .5, .5), M(i % 2 ? 0xe8590c : 0x1d4ed8), m => { m.position.set((i - (n - 1) / 2) * .7, .25, 0); m.scale.setScalar(.01); }));
    }
    return g;
  }

  // ---- paths per direction (token keyframes); the figure stands at x = -2.4 facing +x
  const H = P(-1.98, 1.95);
  const PATHS = {
    none: [H, P(-.6, 2.6), P(.6, 2.0)],
    forward: [H, P(0, 3.8), P(2.8, 3.6), P(5.6, .3)],
    before: [H, P(0, 3.2), P(2.4, 1.0), P(3.6, .25)],
    after: [P(5, .25), P(3, 1.2), P(1.2, 2.2), H],
    back: [H, P(.6, 3.0), P(3.0, 2.2), P(1.2, 3.2), H],
    against: [H, P(.4, 2.7), P(2.7, 2.0), P(2.3, .25)],
    into: [H, P(0, 3.6), P(2.6, 3.0), P(2.6, .25)],
    out: [P(0, .25), P(0, 2.2), P(2.0, 3.2), P(4.6, .25)],
    under: [H, P(-.4, 1.2), P(1.6, .5), P(4.6, .3)],
    over: [H, P(.4, 4.6), P(3.4, 4.8), P(5.4, .3)],
    toward: [H, P(.4, 2.8), P(2.6, 2.0)],
    together: [H, P(-.4, 2.6), P(.5, 1.9)],
    apart: [P(.4, 1.9), P(-1.6, 2.6), P(-3.6, .3)],
    away: [H, P(1.4, 3.0), P(5, 2.2), P(9, .3)],
    down: [H, P(1, 2.6), P(2.6, 1.4), P(2.6, -.6)],
    across: [H, P(-.6, 2.8), P(2.2, 2.8), P(3.6, .25)],
    between: [H, P(.4, 2.8), P(1.7, 1.2)],
    around: null, not: [H, P(-.6, 2.6), P(.6, 2.0)], wrong: [H, P(1, 3.4), P(2.4, 2.0), P(1.4, .25)],
    many: [H, P(0, 3.4), P(2.8, .25)], good: [H, P(.4, 2.8), P(2.6, 2.0)],
  };
  const PROPS_OF = { against: ["wall"], into: ["box"], out: ["box"], under: ["shelf"], over: ["wall"], toward: ["other"], together: ["other"],
    across: ["river"], between: ["posts"], down: ["pit"], back: [], good: ["other"], before: [] };
  // verbs where the token comes TO the figure (take, gather, seek) or the figure itself moves (come, stand, sit, ...)
  const REVERSE = new Set(["take", "gather", "seek", "hold"]);
  const SELF = new Set(["come", "stand", "sit", "hang", "lift"]);

  let cur = null, t0 = 0, curve = null, curve2 = null, labels = [], frames = 0;
  function clear() {
    for (const l of labels) scene.remove(l); labels = [];
    things.clear(); for (const p of Object.values(PROPS)) p.visible = false;
    token.visible = token2.visible = true; token.scale.setScalar(1); token2.visible = false; trail.visible = true; arrow.visible = true;
    man.visible = true; man.position.set(-2.4, 0, 0); man.rotation.set(0, 0, 0); man.userData.body.position.y = 1.2; man.userData.sh.rotation.z = 0;
    other.position.set(3.2, 0, 0); other.rotation.y = Math.PI; wall.position.set(3, 1.3, 0); box.position.set(2.6, 0, 0); shelf.position.set(2.4, 1.9, 0);
  }
  function addLabel(text, pos, color, size) { const l = label(text, color, size); l.position.copy(pos); scene.add(l); labels.push(l); return l; }

  function play(card) {
    clear();
    const info = ROOTS[card.root] || ROOTS[card.split?.root] || { verb: "put", zh: card.split?.root || "" };
    const d = dirOf(card);
    cur = { card, info, d, kind: info.thing ? "thing" : info.count ? "count" : "action" };
    if (cur.kind !== "action") {
      const g = buildThing(info.thing || "count", info.count); things.add(g); cur.g = g; man.visible = false; token.visible = false; trail.visible = false; arrow.visible = false;
      if (info.thing === "person" || info.thing === "container" || info.thing === "box") { man.visible = info.thing !== "person"; man.position.x = -3.4; }
      addLabel(info.zh, P(0, info.thing === "container" ? 3.9 : 4.0), "#e8590c", 1);
      if (d.compound) addLabel(d.compound, P(0, -.0 + (info.thing === "path" || info.thing === "line" ? 1.2 : 0.6), 1.6), "#1d4ed8", .8);
      if (d.dir !== "none") addLabel(`${d.p} = ${d.zh}`, P(2.8, 3.2), "#1d4ed8", .75);
      t0 = performance.now(); return;
    }
    const verb = info.verb, dir = d.dir in PATHS ? d.dir : "none";
    for (const p of PROPS_OF[dir] || []) PROPS[p].visible = true;
    if (dir === "out") box.position.set(0, 0, 0);
    if (dir === "over") wall.position.set(1.4, 1.3, 0);
    // token look per verb: speech = white bubble, know = light bulb, the rest = the orange ball
    tokenMat.color.set(verb === "speak" ? 0xffffff : verb === "know" ? 0xfde68a : 0xe8590c);
    tokenMat.emissive.set(verb === "know" ? 0x806000 : verb === "speak" ? 0x222222 : 0x331100);
    let path = PATHS[dir] || PATHS.none;
    if (dir === "around") path = Array.from({ length: 13 }, (_, i) => { const a = i / 12 * Math.PI * 2; return P(-2.4 + Math.cos(a) * 1.6, 1.6 + Math.sin(a * 2) * .2, Math.sin(a) * 1.6); });
    if (REVERSE.has(verb)) path = [...path].reverse();
    curve = new THREE.CatmullRomCurve3(path); curve2 = null;
    if (dir === "together") { curve2 = new THREE.CatmullRomCurve3([P(2.8, 1.95), P(1.6, 2.6), P(.9, 1.9)]); token2.visible = true; }
    if (dir === "apart") { curve2 = new THREE.CatmullRomCurve3([P(.4, 1.9), P(2.4, 2.6), P(4.4, .3)]); token2.visible = true; man.visible = false; }
    if (dir === "many") { token2.visible = true; curve2 = new THREE.CatmullRomCurve3([H, P(0, 2.4, 1.2), P(2.8, .25, 1.4)]); }
    if (SELF.has(verb)) { token.visible = false; }
    const pts = (SELF.has(verb) ? new THREE.CatmullRomCurve3(path.map(p => P(p.x, .05, p.z))) : curve).getPoints(80);
    trail.geometry.setFromPoints(pts); trail.computeLineDistances(); trail.geometry.setDrawRange(0, 0);
    const end = path[path.length - 1], dx = end.x - path[0].x;
    arrow.setDirection(P(Math.sign(dx) || 1, 0, 0)); arrow.position.set(dx < 0 ? 1.5 : -1.5, .05, 2.1); arrow.visible = dir !== "none" && dir !== "around";
    if (dir === "down") { arrow.setDirection(P(0, -1, 0)); arrow.position.set(3.8, 2.6, 0); }
    addLabel(info.zh, P(-2.4, 3.3), "#e8590c", .95);
    if (d.zh) addLabel(`${d.p} = ${d.zh}`, P(dir === "around" ? .4 : 2.4, 4.2), "#1d4ed8", .75);
    if (d.compound) addLabel(d.compound, P(2.4, 4.2), "#1d4ed8", .75);
    t0 = performance.now();
  }

  const DUR = 2600;
  renderer.setAnimationLoop(() => {
    const r = cv.getBoundingClientRect();
    if (r.width && cv.width !== Math.round(r.width * renderer.getPixelRatio())) {
      renderer.setSize(r.width, r.height, false); cam.aspect = r.width / r.height;
      cam.fov = cam.aspect < .75 ? 58 : 42; cam.updateProjectionMatrix(); }
    if (cur) {
      const t = performance.now() - t0, p = Math.min(1, t / DUR), e = p * p * (3 - 2 * p);
      if (cur.kind === "action") {
        const verb = cur.info.verb, dir = cur.d.dir, sh = man.userData.sh;
        if (SELF.has(verb)) {                     // the figure itself moves along the path, then takes the pose
          const pts = curve.points, a = pts[0], b = pts[pts.length - 1];
          man.position.x = -2.4 + (dir === "none" ? 0 : (b.x - a.x) * e * .8); man.position.z = dir === "around" ? Math.sin(e * Math.PI * 2) * 1.4 : 0;
          if (verb === "sit") man.userData.body.position.y = 1.2 - .45 * e;
          if (verb === "lift" || verb === "hang") sh.rotation.z = -2.9 * e;
          if (verb === "stand") man.userData.body.scale.y = 1 + .08 * Math.sin(e * Math.PI);
          if (verb === "lift") { token.visible = true; token.position.set(man.position.x + .42, 2.7 + .5 * e, 0); }
          trail.geometry.setDrawRange(0, Math.floor(81 * e));
        } else {
          const a = p < .18 ? -1.9 * (p / .18) : p < .32 ? -1.9 + 3.2 * ((p - .18) / .14) : 1.3 - .9 * Math.min(1, (p - .32) / .3);
          sh.rotation.z = REVERSE.has(verb) ? -1.3 * e : verb === "speak" || verb === "know" ? -.6 : a;
          const q = REVERSE.has(verb) ? e : p < .25 ? 0 : (p - .25) / .75;
          token.position.copy(curve.getPoint(Math.min(1, q))); trail.geometry.setDrawRange(0, Math.floor(81 * Math.min(1, q)));
          if (verb === "speak") token.scale.set(1.6, 1.1, .6); else if (verb === "break" && q > .9) token.scale.setScalar(Math.max(.2, 1 - (q - .9) * 8));
          else if (verb === "make") token.scale.setScalar(.4 + .8 * Math.min(1, q)); else token.scale.setScalar(1);
          if (curve2) token2.position.copy(curve2.getPoint(Math.min(1, q)));
          if (dir === "away") tokenMat.opacity = 1;
        }
        cross.visible = dir === "not" && p > .7; if (cross.visible) cross.position.set(.6, 2.2, .5);
        if (dir === "wrong" && p > .8) cross.visible = true, cross.position.set(1.4, 1.4, .5);
      } else if (cur.g) {
        const u = cur.g.userData, s = (performance.now() - t0) / 1000;
        if (u.hand) u.hand.rotation.z = -s * 2; if (u.sun) u.sun.position.set(-4 + 8 * ((s / 6) % 1), 2.4 + Math.sin(((s / 6) % 1) * Math.PI) * 2.4, -1.5);
        if (u.arm) u.arm.rotation.z = Math.sin(s * 2.2) * .6; if (u.glow) u.glow.material.emissiveIntensity = 1 + .4 * Math.sin(s * 3);
        if (u.bubbles) u.bubbles.forEach((b, i) => { b.position.y = .5 + ((s * .8 + i / 3) % 1) * 1.4; });
        if (cur.kind === "count") cur.g.children.forEach((c, i) => c.scale.setScalar(Math.min(1, Math.max(.01, (s * 3 - i * .5)))));
        cur.g.rotation.y = cur.kind === "thing" && !["path", "line", "time", "pendulum"].includes(cur.info.thing) ? Math.sin(s * .5) * .35 : 0;
      }
    }
    if (!userView) { cam.position.x = Math.sin((performance.now() - t0) / 4000) * 1.0; cam.lookAt(0, 1.6, 0); } else ctl.update();
    renderer.render(scene, cam); frames++;
  });
  return {
    play, reset() { userView = false; cam.position.copy(HOME); ctl.target.set(0, 1.4, 0); ctl.update(); },
    state: () => cur && { kind: cur.kind, dir: cur.d.dir, verb: cur.info.verb || cur.info.thing || "count", root: cur.card.root,
      labels: labels.length, token: token.visible ? token.position.toArray().map(v => +v.toFixed(2)) : null, frames },
  };
}

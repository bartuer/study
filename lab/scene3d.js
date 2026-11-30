// lab/scene3d.js -- render a card's 3D scene from a small JSON description (owner 11-30 03:19Z, translated: "the cards
// must be of the quality of the noun and root sample sets"; 03:20Z "one empty-shell set is meaningless").
// The noun sample (nouncards.html) hand-builds one model per word; that does not scale to 3849 words.  Here the model
// (bin/scenegen.py, on the fleet) writes a SCENE per card in a small vocabulary and this file draws it -- same warm
// paper stage, same lighting, same OrbitControls as the sample pages.
//
//   import { createStage } from "./scene3d.js";
//   const stage = createStage(canvas);            // renderer + camera + controls + loop
//   stage.show(scene);                             // scene = {objects:[...], camera?:"front"|"side"|"top"}
//
// Object: {type, at:[x,y?,z], color?, size?, rot?, label?, pose?, anim?, to?}
//   type   person | box | ball | cylinder | cone | ring | heart | star | arrow | cloud | tree | house | table | chair
//          | book | door | sign | coin | flag | mountain | water | sun | moon | rain | bubble | text
//   pose   (person) stand | walk | run | sit | arms_up | wave | point | hug | bow | cry | think | lie | jump | kneel | shrug
//   anim   bob | spin | pulse | shake | float | fall | grow | move (with to:[x,y,z]) | blink
//   label  text drawn on a floating tag (sign / text / bubble use it as their content)
// Stage: x -3..3, z -2..2, y up, ground at 0.  Unknown types/poses are drawn as a small grey box, never thrown.
import * as THREE from "three";
import { OrbitControls } from "./vendor/three@0.170.0/OrbitControls.js";

export const TYPES = ["person", "box", "ball", "cylinder", "cone", "ring", "heart", "star", "arrow", "cloud", "tree", "house", "table",
  "chair", "book", "door", "sign", "coin", "flag", "mountain", "water", "sun", "moon", "rain", "bubble", "text"];
export const POSES = ["stand", "walk", "run", "sit", "arms_up", "wave", "point", "hug", "bow", "cry", "think", "lie", "jump", "kneel", "shrug"];
export const ANIMS = ["bob", "spin", "pulse", "shake", "float", "fall", "grow", "move", "blink"];

const PALETTE = { red: 0xe03131, orange: 0xf08c00, yellow: 0xfab005, green: 0x2f9e44, blue: 0x1c7ed6, purple: 0x7048e8, pink: 0xe64980,
  brown: 0x8b5a2b, grey: 0x868e96, gray: 0x868e96, black: 0x212529, white: 0xf8f9fa, gold: 0xf2b705, skin: 0xf2c9a0, teal: 0x0c8599, navy: 0x1d3a6e };
const col = c => typeof c === "number" ? c : (PALETTE[String(c || "").toLowerCase()] ?? (/^#?[0-9a-f]{6}$/i.test(c || "") ? parseInt(String(c).replace("#", ""), 16) : 0x868e96));
const M = (c, o = {}) => new THREE.MeshStandardMaterial({ color: col(c), roughness: .55, ...o });
const mesh = (g, m) => { const x = new THREE.Mesh(g, m); x.castShadow = true; x.receiveShadow = true; return x; };

function tag(text, { bg = "#fffdf9", fg = "#1d1d1f", size = 1 } = {}) {
  const c = document.createElement("canvas"), x = c.getContext("2d"), F = 64;
  x.font = `600 ${F}px -apple-system, "PingFang SC", system-ui, sans-serif`;
  const w = Math.min(1024, Math.ceil(x.measureText(text).width) + 48); c.width = w; c.height = F + 36;
  x.font = `600 ${F}px -apple-system, "PingFang SC", system-ui, sans-serif`;
  x.fillStyle = bg; x.beginPath(); x.roundRect(0, 0, w, c.height, 22); x.fill();
  x.fillStyle = fg; x.textBaseline = "middle"; x.fillText(text, 24, c.height / 2 + 2);
  const tex = new THREE.CanvasTexture(c); tex.colorSpace = THREE.SRGBColorSpace;
  const s = new THREE.Sprite(new THREE.SpriteMaterial({ map: tex, depthTest: false })); s.renderOrder = 10;
  const h = .38 * size; s.scale.set(h * w / c.height, h, 1); return s;
}

// a stylised person: torso, head, two arms (pivot at shoulder), two legs (pivot at hip); pose = joint angles
function person(o) {
  const g = new THREE.Group(), c = o.color || "blue", s = o.size || 1;
  const hip = new THREE.Group(); hip.position.y = .9; g.add(hip);
  const torso = mesh(new THREE.CapsuleGeometry(.22, .5, 6, 12), M(c)); torso.position.y = .42; hip.add(torso);
  const head = mesh(new THREE.SphereGeometry(.2, 20, 14), M("skin")); head.position.y = .98; hip.add(head);
  const limb = (len, r, m) => { const p = new THREE.Group(); const l = mesh(new THREE.CapsuleGeometry(r, len, 4, 8), m); l.position.y = -len / 2 - r; p.add(l); return p; };
  const armL = limb(.42, .07, M(c)), armR = limb(.42, .07, M(c)); armL.position.set(-.29, .72, 0); armR.position.set(.29, .72, 0); hip.add(armL, armR);
  const legL = limb(.5, .09, M("navy")), legR = limb(.5, .09, M("navy")); legL.position.set(-.12, .02, 0); legR.position.set(.12, .02, 0); hip.add(legL, legR);
  const P = { // [armL.z, armR.z, armL.x, armR.x, legL.x, legR.x, hip.y, torso tilt x, head tilt x]
    stand: [.1, -.1, 0, 0, 0, 0, .9, 0, 0], walk: [.1, -.1, .5, -.5, -.4, .4, .9, 0, 0], run: [.2, -.2, 1.1, -1.1, -.8, .8, .85, -.2, 0],
    sit: [.1, -.1, -.6, -.6, -1.5, -1.5, .55, 0, 0], arms_up: [2.7, -2.7, 0, 0, 0, 0, .9, 0, -.2], wave: [.1, -2.6, 0, 0, 0, 0, .9, 0, 0],
    point: [.1, -1.5, 0, -.2, 0, 0, .9, 0, 0], hug: [.3, -.3, -1.4, -1.4, 0, 0, .9, 0, 0], bow: [.1, -.1, -.3, -.3, 0, 0, .9, .9, .3],
    cry: [.4, -.4, -2.4, -2.4, 0, 0, .9, .3, .5], think: [.1, -.4, 0, -2.3, 0, 0, .9, 0, .15], lie: [.1, -.1, 0, 0, 0, 0, .25, 1.57, 0],
    jump: [2.5, -2.5, 0, 0, -.5, -.5, 1.3, 0, -.2], kneel: [.1, -.1, -.4, -.4, -1.5, -.1, .55, .2, .2], shrug: [.9, -.9, -.3, -.3, 0, 0, .9, 0, 0] };
  const a = P[o.pose] || P.stand;
  armL.rotation.z = a[0]; armR.rotation.z = a[1]; armL.rotation.x = a[2]; armR.rotation.x = a[3]; legL.rotation.x = a[4]; legR.rotation.x = a[5];
  hip.position.y = a[6]; hip.rotation.x = a[7]; head.rotation.x = a[8];
  if (o.pose === "lie") hip.position.z = -.5;
  if (o.pose === "cry") { for (const sx of [-.08, .08]) { const t = mesh(new THREE.SphereGeometry(.035, 8, 6), M("blue", { emissive: 0x113355 })); t.position.set(sx, .9, .18); t.userData.tear = true; hip.add(t); } }
  g.scale.setScalar(s); return g;
}

const BUILD = {
  person,
  box: o => mesh(new THREE.BoxGeometry(.8, .8, .8), M(o.color || "brown")),
  ball: o => mesh(new THREE.SphereGeometry(.4, 28, 18), M(o.color || "red", { roughness: .35 })),
  cylinder: o => mesh(new THREE.CylinderGeometry(.35, .35, .8, 28), M(o.color || "grey")),
  cone: o => mesh(new THREE.ConeGeometry(.4, .9, 28), M(o.color || "orange")),
  ring: o => mesh(new THREE.TorusGeometry(.4, .09, 12, 40), M(o.color || "gold", { metalness: .5, roughness: .3 })),
  heart: o => { const s = new THREE.Shape(); s.moveTo(0, -.45); s.bezierCurveTo(-.55, -.05, -.55, .45, 0, .25); s.bezierCurveTo(.55, .45, .55, -.05, 0, -.45);
    const m = mesh(new THREE.ExtrudeGeometry(s, { depth: .18, bevelEnabled: true, bevelSize: .05, bevelThickness: .05 }), M(o.color || "red", { roughness: .3 })); m.geometry.center(); return m; },
  star: o => { const s = new THREE.Shape(); for (let i = 0; i <= 10; i++) { const r = i % 2 ? .2 : .48, a = Math.PI / 2 + i * Math.PI / 5; i ? s.lineTo(Math.cos(a) * r, Math.sin(a) * r) : s.moveTo(Math.cos(a) * r, Math.sin(a) * r); }
    const m = mesh(new THREE.ExtrudeGeometry(s, { depth: .14, bevelEnabled: false }), M(o.color || "gold", { emissive: 0x332200 })); m.geometry.center(); return m; },
  arrow: o => { const g = new THREE.Group(); const sh = mesh(new THREE.CylinderGeometry(.06, .06, .9, 12), M(o.color || "blue")); sh.rotation.z = Math.PI / 2; g.add(sh);
    const hd = mesh(new THREE.ConeGeometry(.16, .3, 16), M(o.color || "blue")); hd.rotation.z = -Math.PI / 2; hd.position.x = .55; g.add(hd); return g; },
  cloud: o => { const g = new THREE.Group(); for (const [x, y, r] of [[-.35, 0, .3], [0, .12, .38], [.38, 0, .3], [.1, -.08, .3]]) { const b = mesh(new THREE.SphereGeometry(r, 18, 12), M(o.color || "white", { roughness: .9 })); b.position.set(x, y, 0); g.add(b); } return g; },
  tree: o => { const g = new THREE.Group(); const t = mesh(new THREE.CylinderGeometry(.08, .12, .7, 10), M("brown")); t.position.y = .35; g.add(t);
    const c = mesh(new THREE.SphereGeometry(.45, 18, 12), M(o.color || "green", { roughness: .8 })); c.position.y = 1; g.add(c); return g; },
  house: o => { const g = new THREE.Group(); const b = mesh(new THREE.BoxGeometry(1.2, .9, 1), M(o.color || "white")); b.position.y = .45; g.add(b);
    const r = mesh(new THREE.ConeGeometry(.95, .6, 4), M("red")); r.position.y = 1.2; r.rotation.y = Math.PI / 4; g.add(r);
    const d = mesh(new THREE.BoxGeometry(.25, .45, .02), M("brown")); d.position.set(0, .23, .51); g.add(d); return g; },
  table: o => { const g = new THREE.Group(); const t = mesh(new THREE.BoxGeometry(1.2, .08, .7), M(o.color || "brown")); t.position.y = .7; g.add(t);
    for (const [x, z] of [[-.5, -.28], [.5, -.28], [-.5, .28], [.5, .28]]) { const l = mesh(new THREE.BoxGeometry(.06, .7, .06), M(o.color || "brown")); l.position.set(x, .35, z); g.add(l); } return g; },
  chair: o => { const g = new THREE.Group(); const s = mesh(new THREE.BoxGeometry(.5, .06, .5), M(o.color || "brown")); s.position.y = .45; g.add(s);
    const b = mesh(new THREE.BoxGeometry(.5, .5, .06), M(o.color || "brown")); b.position.set(0, .72, -.22); g.add(b);
    for (const [x, z] of [[-.2, -.2], [.2, -.2], [-.2, .2], [.2, .2]]) { const l = mesh(new THREE.BoxGeometry(.05, .45, .05), M(o.color || "brown")); l.position.set(x, .22, z); g.add(l); } return g; },
  book: o => { const g = new THREE.Group(); const c = mesh(new THREE.BoxGeometry(.6, .1, .45), M(o.color || "blue")); g.add(c);
    const p = mesh(new THREE.BoxGeometry(.56, .08, .42), M("white")); p.position.set(.02, 0, 0); g.add(p); return g; },
  door: o => { const g = new THREE.Group(); const f = mesh(new THREE.BoxGeometry(.8, 1.6, .08), M(o.color || "brown")); f.position.y = .8; g.add(f);
    const k = mesh(new THREE.SphereGeometry(.05, 10, 8), M("gold", { metalness: .6 })); k.position.set(.28, .8, .06); g.add(k); return g; },
  sign: o => { const g = new THREE.Group(); const p = mesh(new THREE.CylinderGeometry(.04, .04, 1.2, 8), M("grey")); p.position.y = .6; g.add(p);
    const t = tag(o.label || "?", { size: 1.2 }); t.position.y = 1.35; g.add(t); return g; },
  coin: o => { const m = mesh(new THREE.CylinderGeometry(.3, .3, .06, 32), M(o.color || "gold", { metalness: .7, roughness: .25 })); m.rotation.x = Math.PI / 2; return m; },
  flag: o => { const g = new THREE.Group(); const p = mesh(new THREE.CylinderGeometry(.03, .03, 1.5, 8), M("grey")); p.position.y = .75; g.add(p);
    const f = mesh(new THREE.BoxGeometry(.7, .45, .02), M(o.color || "red")); f.position.set(.36, 1.25, 0); g.add(f); return g; },
  mountain: o => { const m = mesh(new THREE.ConeGeometry(1.1, 1.6, 6), M(o.color || "grey", { flatShading: true })); m.position.y = .8; const g = new THREE.Group(); g.add(m);
    const s = mesh(new THREE.ConeGeometry(.36, .5, 6), M("white", { flatShading: true })); s.position.y = 1.36; g.add(s); return g; },
  water: o => { const m = mesh(new THREE.CylinderGeometry(1, 1, .04, 40), M(o.color || "blue", { transparent: true, opacity: .75, roughness: .15 })); m.position.y = .02; return m; },
  sun: o => { const m = new THREE.Mesh(new THREE.SphereGeometry(.4, 24, 16), new THREE.MeshBasicMaterial({ color: col(o.color || "yellow") })); return m; },
  moon: o => { const m = new THREE.Mesh(new THREE.SphereGeometry(.32, 24, 16), new THREE.MeshStandardMaterial({ color: 0xf1f3f5, emissive: 0x555544 })); return m; },
  rain: o => { const g = new THREE.Group(); for (let i = 0; i < 24; i++) { const d = mesh(new THREE.CylinderGeometry(.015, .015, .18, 5), M("blue")); d.position.set((Math.random() - .5) * 1.6, Math.random() * 1.4, (Math.random() - .5) * .8); d.userData.drop = true; g.add(d); } return g; },
  bubble: o => { const t = tag(o.label || "…", { bg: "#ffffff", size: 1.1 }); return t; },
  text: o => tag(o.label || "", { bg: "#fffdf9", fg: "#e8590c", size: o.size || 1.3 }),
};

export function build(o) {
  const f = BUILD[o.type]; let obj;
  try { obj = f ? f(o) : mesh(new THREE.BoxGeometry(.3, .3, .3), M("grey")); } catch { obj = mesh(new THREE.BoxGeometry(.3, .3, .3), M("grey")); }
  const g = new THREE.Group(); g.add(obj);
  const [x = 0, y = 0, z = 0] = o.at && o.at.length === 2 ? [o.at[0], 0, o.at[1]] : (o.at || []);
  g.position.set(+x || 0, +y || 0, +z || 0);
  if (o.type !== "person" && o.size) obj.scale.multiplyScalar(+o.size || 1);
  if (o.rot != null) g.rotation.y = (+o.rot || 0) * Math.PI / 180;
  if (o.label && !["sign", "bubble", "text"].includes(o.type)) { const t = tag(o.label, { size: .8 }); const b = new THREE.Box3().setFromObject(obj); t.position.y = (b.max.y - g.position.y) + .35; g.add(t); }
  g.userData = { anim: ANIMS.includes(o.anim) ? o.anim : null, base: g.position.clone(), to: o.to ? new THREE.Vector3(...o.to.length === 2 ? [o.to[0], y, o.to[1]] : o.to) : null };
  return g;
}

export function createStage(canvas, { background = 0xf3efe6 } = {}) {
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true });
  renderer.setPixelRatio(Math.min(2, devicePixelRatio)); renderer.shadowMap.enabled = true; renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  renderer.outputColorSpace = THREE.SRGBColorSpace; renderer.toneMapping = THREE.ACESFilmicToneMapping;
  const scene = new THREE.Scene(); scene.background = new THREE.Color(background);
  const cam = new THREE.PerspectiveCamera(40, 1, .05, 60); const HOME = new THREE.Vector3(0, 2.6, 7);
  const ctl = new OrbitControls(cam, canvas); ctl.enableDamping = true; ctl.enablePan = false; ctl.minDistance = 3; ctl.maxDistance = 14; ctl.maxPolarAngle = Math.PI / 2 - .04;
  let spin = true; ctl.addEventListener("start", () => { spin = false; });
  scene.add(new THREE.HemisphereLight(0xffffff, 0xb8a888, 1.3));
  const sun = new THREE.DirectionalLight(0xffffff, 2); sun.position.set(3, 7, 5); sun.castShadow = true; sun.shadow.mapSize.set(1024, 1024);
  Object.assign(sun.shadow.camera, { left: -5, right: 5, top: 5, bottom: -5 }); scene.add(sun);
  const ground = new THREE.Mesh(new THREE.CircleGeometry(4.2, 64), new THREE.MeshStandardMaterial({ color: 0xe4dccb, roughness: .9 }));
  ground.rotation.x = -Math.PI / 2; ground.receiveShadow = true; scene.add(ground);
  const root = new THREE.Group(); scene.add(root);
  let t0 = performance.now(), objs = [];
  function frame() {
    const b = new THREE.Box3().setFromObject(root); if (b.isEmpty()) b.set(new THREE.Vector3(-1, 0, -1), new THREE.Vector3(1, 1.5, 1));
    const c = b.getCenter(new THREE.Vector3()), sz = b.getSize(new THREE.Vector3());
    const r = Math.max(sz.x, sz.y * 1.2, sz.z, 2) / 2, fov = THREE.MathUtils.degToRad(cam.fov), fit = r / Math.sin(Math.min(fov, fov * cam.aspect) / 2);
    ctl.target.set(c.x, Math.max(.6, c.y), c.z); cam.position.set(c.x, c.y + fit * .35, c.z + fit * .95); ctl.update();
  }
  function show(spec) {
    root.clear(); objs = (spec?.objects || []).slice(0, 14).map(build); objs.forEach(o => root.add(o));
    t0 = performance.now(); spin = true; root.rotation.y = 0; frame();
    return { objects: objs.length };
  }
  renderer.setAnimationLoop(t => {
    const r = canvas.getBoundingClientRect();
    if (r.width && canvas.width !== Math.round(r.width * renderer.getPixelRatio())) { renderer.setSize(r.width, r.height, false); cam.aspect = r.width / r.height; cam.updateProjectionMatrix(); frame(); }
    const s = (t - t0) / 1000;
    for (const g of objs) { const u = g.userData, p = u.base;
      switch (u.anim) {
        case "bob": g.position.y = p.y + Math.abs(Math.sin(s * 3)) * .25; break;
        case "spin": g.rotation.y = s * 1.6; break;
        case "pulse": g.scale.setScalar(1 + .12 * Math.sin(s * 5)); break;
        case "shake": g.position.x = p.x + Math.sin(s * 40) * .04; break;
        case "float": g.position.y = p.y + .2 + Math.sin(s * 1.6) * .15; break;
        case "fall": g.position.y = Math.max(0, p.y + 2.2 - ((s * 1.4) % 3) * 1.4); break;
        case "grow": g.scale.setScalar(Math.min(1, .2 + s * .5)); break;
        case "blink": g.visible = Math.floor(s * 2) % 2 === 0; break;
        case "move": if (u.to) g.position.lerpVectors(p, u.to, (1 - Math.cos(Math.min(1, (s % 4) / 3) * Math.PI)) / 2); break;
      }
      g.traverse(o => { if (o.userData.drop) { o.position.y -= .03; if (o.position.y < 0) o.position.y = 1.4; } if (o.userData.tear) o.position.y = .9 - ((s * .5) % .25); });
    }
    if (spin) root.rotation.y = Math.sin(s * .4) * .35;
    ctl.update(); renderer.render(scene, cam);
  });
  return { show, renderer, scene, camera: cam, controls: ctl, home: () => { spin = true; frame(); } };
}

// lab/kscene.js -- the card scene drawn with REAL low-poly models instead of primitives.
// Owner 11-30 04:00Z (translated): "The WebGL semantic animation models of these word cards are too monotonous.  Can
// we first search a model library?  Not every concept can be a little figure; users will quickly lose interest."
// Library chosen (measured 04:10Z, fix.archive/15): Kenney.nl kits -- CC0, glTF binary, 5-40 KB per prop with one
// 10 KB colormap per kit, and characters that carry 30 animation clips (walk, sit, jump, pick-up, emote-yes/no, ...).
// lab/props/manifest.json maps the scene vocabulary of lab/scene3d.js (person, box, coin, flag, house, tree ...) and
// extra named models (apple, laptop, dog, ambulance ...) to the files under lab/props/<kit>/.
//
// Same scene JSON as scene3d.js ({objects:[{type, at, color, size, rot, label, pose, anim, to}]}) so bin/scenegen.py
// output renders unchanged; an object may also say {model:"laptop"} to pick any manifest model.  Anything without a
// model falls back to scene3d.js build() -- never a blank scene.  Models load lazily and are cached per page.
//   import { createKStage } from "./kscene.js";  const st = createKStage(canvas);  await st.show(scene);
import * as THREE from "three";
import { GLTFLoader } from "./vendor/three@0.170.0/loaders/GLTFLoader.js";
import { clone as skClone } from "./vendor/three@0.170.0/utils/SkeletonUtils.js";
import { OrbitControls } from "./vendor/three@0.170.0/OrbitControls.js";
import { build } from "./scene3d.js";

const BASE = new URL("./props/", import.meta.url);
let MAN = null; const cache = new Map(), loader = new GLTFLoader();
async function manifest() { return MAN ??= await (await fetch(new URL("manifest.json", BASE))).json(); }
function load(path) {
  if (!cache.has(path)) cache.set(path, loader.loadAsync(new URL(path, BASE).href).then(g => {
    g.scene.traverse(o => { if (o.isMesh) { o.castShadow = true; o.receiveShadow = true; } }); return g; }));
  return cache.get(path);
}
// scene3d pose -> Kenney character clip
const CLIP = { stand: "idle", walk: "walk", run: "sprint", sit: "sit", arms_up: "emote-yes", wave: "interact-right", point: "interact-right",
  hug: "holding-both", bow: "pick-up", cry: "emote-no", think: "idle", lie: "die", jump: "jump", kneel: "crouch", shrug: "emote-no" };
const PEOPLE = ["character-female-a", "character-male-a", "character-male-c", "character-female-d"];
// target heights (stage units) so models from different kits sit at one scale; person matches scene3d's ~1.9
const H = { person: 1.9, house: 2.2, tree: 2.2, box: .6, ball: .4, coin: .5, star: .6, heart: .55, flag: 1.4, book: .5, table: .9, chair: 1.1,
  door: 1.8, sign: 1.4, arrow: .6, cone: .6, mountain: 1.8, cylinder: .9, water: .6, _default: .9 };

function fit(obj, h) {
  const b = new THREE.Box3().setFromObject(obj), sz = b.getSize(new THREE.Vector3());
  const s = h / Math.max(sz.y, .001); obj.scale.multiplyScalar(s);
  const b2 = new THREE.Box3().setFromObject(obj); obj.position.y -= b2.min.y;   // stand on the ground
  return obj;
}

async function kbuild(o, i, mixers) {
  const m = await manifest();
  let path = null, isPerson = o.type === "person" && !o.model;
  if (o.model && m.models[o.model]) path = m.models[o.model];
  else if (isPerson) path = m.models[PEOPLE[i % PEOPLE.length]];
  else if (m.types[o.type]) path = m.types[o.type];
  if (!path) return build(o);                                   // primitive fallback (text, bubble, rain, sun, ...)
  let g;
  try { g = await load(path); } catch { return build(o); }
  const inner = isPerson ? skClone(g.scene) : g.scene.clone(true);
  fit(inner, (o.size ? +o.size : 1) * (H[isPerson ? "person" : o.type] ?? H._default));
  const holder = new THREE.Group(); holder.add(inner);
  if (isPerson && g.animations.length) {
    const mix = new THREE.AnimationMixer(inner), name = CLIP[o.pose] || "idle";
    const clip = g.animations.find(a => a.name === name) || g.animations.find(a => a.name === "idle");
    if (clip) { const a = mix.clipAction(clip); if (["jump", "pick-up", "die", "sit", "crouch"].includes(name)) { a.setLoop(THREE.LoopOnce); a.clampWhenFinished = true; } a.play(); }
    mixers.push(mix);
  }
  // reuse scene3d's placement / label / anim plumbing by building a stand-in and swapping its content
  const shell = build({ ...o, type: "__none", size: undefined, label: undefined });
  shell.children.slice().forEach(c => shell.remove(c));
  shell.add(holder); shell.userData.model = path;
  if (o.label) { const t = build({ type: "text", label: o.label, size: .8 }).children[0]; t.position.y = new THREE.Box3().setFromObject(holder).max.y + .35; shell.add(t); }
  if (o.color && !isPerson && o.type === "box") holder.traverse(c => { if (c.isMesh) { c.material = c.material.clone(); c.material.color.lerp(new THREE.Color(o.color), .35); } });
  return shell;
}

// The stage: same paper floor, lights, camera fit, OrbitControls and object anims as scene3d.js createStage(), but the
// objects are built asynchronously (models) and character clips are advanced by AnimationMixers.
export function createKStage(canvas, { background = 0xf3efe6 } = {}) {
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true });
  renderer.setPixelRatio(Math.min(2, devicePixelRatio)); renderer.shadowMap.enabled = true; renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  renderer.outputColorSpace = THREE.SRGBColorSpace; renderer.toneMapping = THREE.ACESFilmicToneMapping;
  const scene = new THREE.Scene(); scene.background = new THREE.Color(background);
  const cam = new THREE.PerspectiveCamera(40, 1, .05, 60);
  const ctl = new OrbitControls(cam, canvas); ctl.enableDamping = true; ctl.enablePan = false; ctl.minDistance = 3; ctl.maxDistance = 14; ctl.maxPolarAngle = Math.PI / 2 - .04;
  let spin = true; ctl.addEventListener("start", () => { spin = false; });
  scene.add(new THREE.HemisphereLight(0xffffff, 0xb8a888, 1.5));
  const sun = new THREE.DirectionalLight(0xffffff, 2); sun.position.set(3, 7, 5); sun.castShadow = true; sun.shadow.mapSize.set(1024, 1024);
  Object.assign(sun.shadow.camera, { left: -5, right: 5, top: 5, bottom: -5 }); scene.add(sun);
  const ground = new THREE.Mesh(new THREE.CircleGeometry(4.2, 64), new THREE.MeshStandardMaterial({ color: 0xe4dccb, roughness: .9 }));
  ground.rotation.x = -Math.PI / 2; ground.receiveShadow = true; scene.add(ground);
  const root = new THREE.Group(); scene.add(root);
  let t0 = performance.now(), objs = [], mixers = [], seq = 0, stats = null; const clock = new THREE.Clock();
  function frame() {
    const b = new THREE.Box3().setFromObject(root); if (b.isEmpty()) b.set(new THREE.Vector3(-1, 0, -1), new THREE.Vector3(1, 1.5, 1));
    const c = b.getCenter(new THREE.Vector3()), sz = b.getSize(new THREE.Vector3());
    const r = Math.max(sz.x, sz.y * 1.2, sz.z, 2) / 2, fov = THREE.MathUtils.degToRad(cam.fov), f = r / Math.sin(Math.min(fov, fov * cam.aspect) / 2);
    ctl.target.set(c.x, Math.max(.6, c.y), c.z); cam.position.set(c.x, c.y + f * .35, c.z + f * .95); ctl.update();
  }
  async function show(spec) {
    const my = ++seq, list = (spec?.objects || []).slice(0, 14), mx = [];
    const built = await Promise.all(list.map((o, i) => kbuild(o, i, mx)));
    if (my !== seq) return stats;                                // a newer card was shown meanwhile
    root.clear(); objs = built; mixers = mx; objs.forEach(o => root.add(o));
    t0 = performance.now(); spin = true; root.rotation.y = 0; frame();
    return stats = { objects: objs.length, models: objs.filter(o => o.userData.model).length, clips: mixers.length };
  }
  renderer.setAnimationLoop(t => {
    const r = canvas.getBoundingClientRect();
    if (r.width && canvas.width !== Math.round(r.width * renderer.getPixelRatio())) { renderer.setSize(r.width, r.height, false); cam.aspect = r.width / r.height; cam.updateProjectionMatrix(); frame(); }
    const s = (t - t0) / 1000, dt = clock.getDelta();
    for (const m of mixers) m.update(dt);
    for (const g of objs) { const u = g.userData, p = u.base; if (!p) continue;
      switch (u.anim) {
        case "bob": g.position.y = p.y + Math.abs(Math.sin(s * 3)) * .25; break;
        case "spin": g.rotation.y = s * 1.6; break;
        case "pulse": g.scale.setScalar(1 + .12 * Math.sin(s * 5)); break;
        case "shake": g.position.x = p.x + Math.sin(s * 40) * .04; break;
        case "float": g.position.y = p.y + .2 + Math.sin(s * 1.6) * .15; break;
        case "fall": g.position.y = Math.max(0, p.y + 2.2 - ((s * 1.4) % 3) * 1.4); break;
        case "grow": g.scale.setScalar(Math.min(1, .2 + s * .5)); break;
        case "blink": g.visible = Math.floor(s * 2) % 2 === 0; break;
        case "move": if (u.to) { g.position.lerpVectors(p, u.to, (1 - Math.cos(Math.min(1, (s % 4) / 3) * Math.PI)) / 2);
          if (u.to.x !== p.x) g.rotation.y = Math.atan2(u.to.x - p.x, u.to.z - p.z); } break;
      }
      g.traverse(o => { if (o.userData.drop) { o.position.y -= .03; if (o.position.y < 0) o.position.y = 1.4; } if (o.userData.tear) o.position.y = .9 - ((s * .5) % .25); });
    }
    if (spin) root.rotation.y = Math.sin(s * .4) * .35;
    ctl.update(); renderer.render(scene, cam);
  });
  return { show, renderer, scene, camera: cam, controls: ctl, home: () => { spin = true; frame(); }, stats: () => stats };
}

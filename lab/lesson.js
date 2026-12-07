// lab/lesson.js -- the lesson player (plan 12 A.2).  Loads lab/lesson/<subject>/<id>.json (schema lab/lesson/schema.json),
// builds the figure with the renderer its kind names, then runs solid.html's step engine unchanged: step i shows
// steps[i].show, typesets steps[i].tex in the pane, puts steps[i].say in the subtitle and plays its prerendered clip
// (lab/clip.js, key sha1(say)[:16]); the clip end advances the step.  Renderer interface (as lab/mathlib/*.js):
// init(el, L) -> { show(keys), resize(), home(), spin?(on), labels? } .
const $ = id => document.getElementById(id);
const q = new URLSearchParams(location.search), ID = q.get("id") || "li5.p3", SUBJ = q.get("subject") || "math";
const sub = s => $("sub").textContent = s;

// ---- renderers ----------------------------------------------------------------------------------------------------
async function solid3d(el, L) {
  const THREE = await import("three"), { OrbitControls } = await import("./vendor/three@0.170.0/OrbitControls.js");
  const O = L.objects, P3 = ([x, y, z]) => new THREE.Vector3(x, z, -y);          // solution frame (z up) -> three.js (y up)
  const PT = {}; for (const n in O.points) PT[n] = P3(O.points[n]);
  const cv = document.createElement("canvas"); el.append(cv);
  const renderer = new THREE.WebGLRenderer({ canvas: cv, antialias: true, alpha: true }); renderer.setPixelRatio(Math.min(2, devicePixelRatio));
  const scene = new THREE.Scene(), cam = new THREE.PerspectiveCamera(40, 1, 0.1, 100);
  // frame the figure: target = bounding-box centre, camera on the solid.html diagonal scaled to the box
  const box = new THREE.Box3().setFromPoints(Object.values(PT)), c = box.getCenter(new THREE.Vector3()), r = box.getSize(new THREE.Vector3()).length();
  // objects.view {home, target} (solution frame) pins the camera; else frame the bounding box
  const TARGET = O.view ? P3(O.view.target) : c, HOME = O.view ? P3(O.view.home) : c.clone().add(new THREE.Vector3(8, 5.6, 8).normalize().multiplyScalar(r * 2.1));
  cam.position.copy(HOME); const ctl = new OrbitControls(cam, cv); ctl.target.copy(TARGET); ctl.enableDamping = true; ctl.update();
  scene.add(new THREE.AmbientLight(0xffffff, 1.6)); const dl = new THREE.DirectionalLight(0xffffff, 1.6); dl.position.set(5, 10, 7); scene.add(dl);
  const mat = (col, o = 1) => new THREE.MeshPhongMaterial({ color: col, transparent: o < 1, opacity: o, side: THREE.DoubleSide, depthWrite: o >= 1 });
  const add = m => (scene.add(m), m);
  function draw([k, a, b, col, w]) {
    if (k === "seg") { const d = new THREE.Vector3().subVectors(PT[b], PT[a]), rad = w === 2 ? .035 : .025;   // cylinders: WebGL lineWidth is 1 on iPad
      const m = new THREE.Mesh(new THREE.CylinderGeometry(rad, rad, d.length(), 10), mat(col || "#334155"));
      m.position.copy(PT[a].clone().add(d.clone().multiplyScalar(.5))); m.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), d.normalize()); return add(m); }
    if (k === "dash") { const l = new THREE.Line(new THREE.BufferGeometry().setFromPoints([PT[a], PT[b]]), new THREE.LineDashedMaterial({ color: col || "#64748b", dashSize: .15, gapSize: .1 }));
      l.computeLineDistances(); return add(l); }
    if (k === "dot") { const m = new THREE.Mesh(new THREE.SphereGeometry(b ? .08 : .07, 16, 12), mat(b || "#111827")); m.position.copy(PT[a]); return add(m); }
    if (k === "face") { const v = a.map(n => PT[n]), tri = []; for (let i = 1; i + 1 < v.length; i++) tri.push(v[0], v[i], v[i + 1]);
      const g = new THREE.BufferGeometry().setFromPoints(tri); g.computeVertexNormals(); return add(new THREE.Mesh(g, mat(b, col))); }
    if (k === "sphere") { const m = new THREE.Mesh(new THREE.SphereGeometry(b, 48, 32), mat(col, w)); m.position.copy(PT[a]); return add(m); }
    throw new Error("solid3d: unknown op " + k);
  }
  (O.base || []).forEach(draw);
  for (const n of O.labels || []) if (!O.items?.[n]) draw(["dot", n]);       // plain vertices: a small dark dot
  const G = {}; for (const k in O.items || {}) G[k] = draw(O.items[k]);
  const view = el.parentElement, tags = {};
  for (const n of O.labels || []) { const d = document.createElement("div"); d.className = "lbl"; d.textContent = n; view.append(d); tags[n] = d; }
  let spin = false; window.__frames = 0;
  renderer.setAnimationLoop(() => {
    if (spin) { const p = cam.position.clone().sub(ctl.target); p.applyAxisAngle(new THREE.Vector3(0, 1, 0), 0.006); cam.position.copy(ctl.target).add(p); }
    ctl.update(); renderer.render(scene, cam); window.__frames++;
    const r = view.getBoundingClientRect();
    for (const n in tags) { if (tags[n].hidden) continue; const v = PT[n].clone().project(cam);
      tags[n].style.left = ((v.x + 1) / 2 * r.width) + "px"; tags[n].style.top = ((1 - v.y) / 2 * r.height) + "px"; }
  });
  return {
    name: "three.js webgl", webgl: renderer.capabilities.isWebGL2 ? 2 : 1,
    show(keys) { for (const k in G) G[k].visible = keys.includes(k);
      for (const n in tags) tags[n].hidden = !(!G[n] || G[n].visible); },                 // a point with its own dot item: label with the dot
    resize() { const r = el.getBoundingClientRect(); renderer.setSize(r.width, r.height, false); cam.aspect = r.width / Math.max(1, r.height); cam.updateProjectionMatrix(); },
    home() { cam.position.copy(HOME); ctl.target.copy(TARGET); ctl.update(); },
    spin(on) { spin = on; },
  };
}

async function plane2d(el, L) {
  await import("./vendor/jsxgraph@1.14.3/jsxgraphcore.js");
  const JXG = window.JXG, O = L.objects; JXG.Options.text.cssDefaultStyle = "font: italic 600 18px 'Times New Roman', serif";
  el.innerHTML = '<div id="jxg" class="jxgbox" style="border:0"></div>';
  const xs = Object.values(O.points).map(p => p[0]), ys = Object.values(O.points).map(p => p[1]);
  const pad = Math.max(1, (Math.max(...xs) - Math.min(...xs) + Math.max(...ys) - Math.min(...ys)) * .15);
  const BB = [Math.min(...xs) - pad, Math.max(...ys) + pad, Math.max(...xs) + pad, Math.min(...ys) - pad];
  const board = JXG.JSXGraph.initBoard("jxg", { boundingbox: BB, keepaspectratio: true, axis: !!O.axis, showNavigation: false, showCopyright: false,
    pan: { enabled: true, needTwoFingers: true }, zoom: { enabled: true, pinch: true, wheel: true } });
  const P = {}; for (const n in O.points) P[n] = board.create("point", O.points[n], { name: (O.labels || []).includes(n) ? n : "", size: 2, fixed: true,
    strokeColor: "#111827", fillColor: "#111827", label: { offset: [6, 8] } });
  function draw([k, a, b, col, w]) {
    if (k === "seg") return board.create("segment", [P[a], P[b]], { strokeColor: col || "#334155", strokeWidth: w === 2 ? 4 : 2 });
    if (k === "dash") return board.create("segment", [P[a], P[b]], { strokeColor: col || "#64748b", strokeWidth: 2, dash: 2 });
    if (k === "dot") { const d = board.create("point", P[a].coords.usrCoords.slice(1), { name: "", size: 4, fixed: true, strokeColor: b, fillColor: b }); return d; }
    if (k === "face") return board.create("polygon", a.map(n => P[n]), { fillColor: b, fillOpacity: col, borders: { visible: false }, vertices: { visible: false } });
    if (k === "circle") return board.create("circle", [P[a], b], { strokeColor: col, fillColor: col, fillOpacity: w ?? 0 });
    if (k === "curve") return board.create("functiongraph", [board.jc.snippet(a, true, "x", true)], { strokeColor: b || "#2563eb", strokeWidth: col === 2 ? 4 : 2 });
    throw new Error("plane2d: unknown op " + k);
  }
  (O.base || []).forEach(draw); const G = {}; for (const k in O.items || {}) G[k] = draw(O.items[k]);
  const home = () => board.setBoundingBox(BB, true);
  return { name: "JSXGraph 2D",
    show(keys) { for (const k in G) G[k].setAttribute({ visible: keys.includes(k) }); board.update(); },
    resize() { const r = el.getBoundingClientRect(); board.resizeContainer(r.width, r.height, false, true); home(); }, home };
}

async function text() { $("wrap").classList.add("text"); $("reset").hidden = $("spin").hidden = true; $("hint").textContent = "点字幕 播放/暂停 · 字幕左右滑 换步";
  return { name: "text", show() {}, resize() {}, home() {} }; }

// ---- load + step engine (solid.html's) ----------------------------------------------------------------------------
let L;
try { const r = await fetch(`lesson/${SUBJ}/${ID}.json`, { cache: "no-cache" }); if (!r.ok) throw new Error(r.status); L = await r.json(); }
catch (e) { $("h1").textContent = "找不到讲解"; sub(`lesson ${SUBJ}/${ID}: ${e.message}`); throw e; }
document.title = (L.title || ID) + " · 讲解"; $("h1").textContent = L.title || ID; $("stem").textContent = L.stem || "";
const STEPS = L.steps.map(s => s.say), TEX = L.steps.map(s => s.tex || []), TITLES = L.steps.map(s => s.title), SHOW = L.steps.map(s => s.show || []);
window.__narration = STEPS;                                                               // check_audio audits these lines
const R = await ({ solid3d, plane2d, text }[L.kind] || text)($("fig"), L);
if (!R.spin) $("spin").hidden = true;
if (L.kind === "plane2d") $("hint").textContent = "双指缩放 · 点图 播放/暂停 · 字幕左右滑 换步";
let i = 0;
function apply() { R.show(SHOW[i]); sub(STEPS[i]); $("step").textContent = `第 ${i + 1} / ${STEPS.length} 步`; pane(i); }
let mjOk = 0, mjErr = 0;
// MathJax loads async: on the first step startup.promise may not exist yet (solid.html then left step 1 as raw TeX) -> poll <= 15 s
const mjReady = (t0 = Date.now()) => new Promise((ok, no) => { const f = () => window.MathJax?.startup?.promise ? ok(MathJax.startup.promise)
  : Date.now() - t0 > 15000 ? no(new Error("no MathJax")) : setTimeout(f, 100); f(); });
async function pane(k) {
  const text = L.kind === "text", b = text ? $("tpane") : $("pbody"); $("ptitle").textContent = TITLES[k] ?? "解题";
  b.replaceChildren(...(text && TITLES[k] ? [Object.assign(document.createElement("h3"), { textContent: TITLES[k] })] : []),
    ...TEX[k].map(t => { const d = document.createElement("div"); d.className = "ln"; d.textContent = "\\(" + t + "\\)"; return d; }));
  try { await mjReady();
    MathJax.typesetClear?.([b]); await MathJax.typesetPromise([b]);
    const e = b.querySelectorAll("mjx-merror,[data-mjx-error]").length; mjErr += e; mjOk += TEX[k].length - e;
  } catch { /* MathJax missing: raw TeX stays readable */ }
}
$("tog").onclick = () => { const p = $("pane"); p.classList.toggle("min"); $("tog").innerHTML = `<i class="i i-panel-top-${p.classList.contains("min") ? "open" : "close"}"></i>`; };
addEventListener("resize", () => R.resize()); R.resize();
const t0 = performance.now();
let playing = false, ended = false, token = 0; const spoken = [];
async function say(k) { const my = ++token; const src = window.clip ? await clip.play(STEPS[k], { rate: 1 }) : "none"; spoken.push(src);
  if (!playing || my !== token) return; if (i + 1 < STEPS.length) { i++; apply(); say(i); } else stop(true); }
function go(k) { i = Math.max(0, Math.min(STEPS.length - 1, k)); apply(); if (playing) say(i); }
function stop(done) { playing = false; token++; window.clip?.stop(); $("pause").hidden = true; $("play").hidden = false; ended = done; $("play").innerHTML = `<i class="i i-${done ? "repeat" : "play"}"></i>`; if (done) report(); }
$("play").onclick = () => { window.clip?.unlock(); playing = true; $("play").hidden = true; $("pause").hidden = false; if (ended) { i = 0; ended = false; } apply(); say(i); };
$("pause").onclick = () => stop(false);
$("prev").onclick = () => go(i - 1); $("next").onclick = () => go(i + 1);
$("reset").onclick = () => R.home();
$("spin").onclick = () => { const on = !$("spin").classList.contains("on"); $("spin").classList.toggle("on", on); R.spin?.(on); };
// gestures: a still tap on the figure (or the subtitle, text kind) = play / pause; a swipe on the subtitle = change step
{ let g = null; const on = (el, f) => { el.addEventListener("pointerdown", e => { if (e.isPrimary && !e.target.closest("button,#pane")) g = { x: e.clientX, y: e.clientY, t: performance.now(), el }; }, true);
    el.addEventListener("pointerup", e => { if (!g || g.el !== el) return; const dx = e.clientX - g.x, dy = e.clientY - g.y, dt = performance.now() - g.t; g = null; f(dx, dy, dt); }, true); };
  const tap = (dx, dy, dt) => Math.abs(dx) < 6 && Math.abs(dy) < 6 && dt < 350;
  on($("view"), (dx, dy, dt) => { if (tap(dx, dy, dt)) (playing ? $("pause") : $("play")).onclick(); });
  on($("sub"), (dx, dy, dt) => { if (Math.abs(dx) > 40 && Math.abs(dx) > 1.5 * Math.abs(dy) && dt < 800) go(i + (dx < 0 ? 1 : -1));
    else if (L.kind === "text" && tap(dx, dy, dt)) (playing ? $("pause") : $("play")).onclick(); }); }
async function report() {
  const secs = (performance.now() - t0) / 1000;
  try { await fetch("/report", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({
    kind: "runtime", page: "lab/lesson", lesson: `${SUBJ}/${ID}`, timestamp: new Date().toISOString(), userAgent: navigator.userAgent, renderer: R.name,
    container: /MicroMessenger/i.test(navigator.userAgent) ? "ipad-wechat" : /Lark|Feishu/i.test(navigator.userAgent) ? "ipad-lark" : "ipad-safari",
    metrics: { steps: STEPS.length, spoken: spoken.length, clips: spoken.filter(s => s === "clip").length, fps: Math.round((window.__frames || 0) / secs) }, status: "complete" }) }); } catch {}
}
apply();
window.__ready = { kind: L.kind, renderer: R.name, webgl: R.webgl, steps: STEPS.length };
window.__mj = () => ({ ok: mjOk, err: mjErr });

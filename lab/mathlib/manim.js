// lab/mathlib/manim.js -- manim-web 0.42 adapter for mathlib.html (a TypeScript port of 3Blue1Brown's Manim; "Manim.js" on
// npm is unpublished).  A ThreeDScene with orbit controls; each step PLAYS Manim animations (Create / FadeIn / FadeOut),
// so objects grow in instead of popping.  Its own three.js copy ships inside the bundle.
import * as M from "../vendor/manim-web@0.42.0/manim-web.browser.js";
export async function init(el, D) {
  el.innerHTML = "";
  const r = el.getBoundingClientRect();
  const scene = new M.ThreeDScene(el, { width: r.width, height: r.height, backgroundOpacity: 0, phi: 1.15, theta: -0.55, distance: 14,
    enableOrbitControls: true, orbitControlsUp: "z", autoResize: true });
  const p = n => { const [x, y, z] = D.PT[n]; return [x - 1, y - 2, z - 1.5]; };   // centre the pyramid on the origin
  function make([kind, a, b, c, d]) {
    if (kind === "seg") return new M.Line3D({ start: p(a), end: p(b), color: c || "#334155", lineWidth: d === 2 ? 0.05 : 0.03 });
    if (kind === "dash") return new M.Line3D({ start: p(a), end: p(b), color: "#94a3b8", lineWidth: 0.02, opacity: .8 });
    if (kind === "dot") return new M.Dot3D({ point: p(a), color: b, radius: 0.09 });
    if (kind === "face") return new M.ThreeDVMobject ? polyFace(a, b, c) : null;
    if (kind === "sphere") return new M.Sphere({ center: p(a), radius: b, color: c, opacity: d, resolution: 32 });
  }
  function polyFace(names, color, op) { return new M.Polygon({ vertices: names.map(p), color, fillOpacity: Math.max(.25, op), strokeWidth: 0 }); }
  const base = D.BASE.map(make).filter(Boolean); scene.add(...base);
  const tag = {}; for (const n of D.LABELS) { const t = new M.MathTex({ latex: n, fontSize: 30, color: "#111111" });
    const [x, y, z] = p(n); t.moveTo?.([x, y, z + 0.35]); tag[n] = t; }
  const always = ["A", "B", "C", "D", "P"]; scene.add(...always.map(n => tag[n])); scene.addFixedOrientationMobjects?.(...always.map(n => tag[n]));
  const G = {}; for (const k in D.OBJ) G[k] = make(D.OBJ[k]);
  let on = new Set(), busy = Promise.resolve();
  return {
    name: "manim-web 0.42 (Manim API, WebGL)",
    show(keys) { busy = busy.then(async () => {
      const want = new Set(keys), out = [...on].filter(k => !want.has(k)), inn = keys.filter(k => !on.has(k) && G[k]);
      const outT = out.flatMap(k => D.LABELS.includes(k) && !always.includes(k) ? [G[k], tag[k]] : [G[k]]);
      const inT = inn.flatMap(k => D.LABELS.includes(k) && !always.includes(k) ? [G[k], tag[k]] : [G[k]]);
      if (outT.length) { await scene.play(...outT.map(m => new M.FadeOut(m, { duration: .3 }))); scene.remove(...outT); }
      if (inT.length) { scene.addFixedOrientationMobjects?.(...inT.filter(m => m instanceof M.MathTex));
        await scene.play(...inT.map(m => m instanceof M.Line3D || m instanceof M.Polygon ? new M.Create(m, { duration: .8 }) : new M.FadeIn(m, { duration: .6 }))); }
      on = want; }).catch(e => console.error("manim show", e)); return busy; },
    resize() {},
    dispose() { scene.dispose(); },
    home() { scene.setCameraOrientation(1.15, -0.55, 14); },
  };
}

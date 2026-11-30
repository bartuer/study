// lab/mathlib/mbox.js -- MathBox 2.3 adapter for mathlib.html.  MathBox is a UMD build on a global THREE and is pinned to
// three.js r137 (its README's CDN line).  MEASURED with the shared three 0.170: RGB float textures fail (GL_INVALID_OPERATION
// 0x1907) and shaded surfaces fail to compile (dFdx) -> nothing drawn.  So it loads its own vendored three 0.137 as classic
// scripts; z of the solution frame maps to MathBox's y (up).
const load = src => new Promise((ok, no) => { const s = document.createElement("script"); s.src = new URL(src, import.meta.url).href; s.onload = ok; s.onerror = no; document.head.append(s); });
export async function init(el, D) {
  if (!window.MathBox) { await load("../vendor/three@0.137.0/three.min.js"); await load("../vendor/three@0.137.0/OrbitControls.js");
    await load("../vendor/mathbox@2.3.2-rc1/mathbox.min.js"); }
  const THREE = window.THREE;
  if (!document.querySelector("link[data-mbox]")) { const l = document.createElement("link"); l.rel = "stylesheet"; l.dataset.mbox = 1;
    l.href = new URL("../vendor/mathbox@2.3.2-rc1/mathbox.css", import.meta.url).href; document.head.append(l); }
  el.innerHTML = "";
  const mb = MathBox.mathBox({ element: el, plugins: ["core", "controls", "cursor"], controls: { klass: THREE.OrbitControls } });
  mb.three.renderer.setClearColor(new THREE.Color(0xffffff), 0);
  const v3 = n => { const [x, y, z] = D.PT[n]; return [x, z, -y]; };
  mb.camera({ proxy: true, position: [2.4, 1.5, 2.6], lookAt: [0, 0, 0] });   // view units: the cartesian range maps to about +-1.5
  const view = mb.cartesian({ range: [[-1, 3], [-1, 5], [-5, 1]], scale: [1, 1.5, 1.5] });
  const css = c => new THREE.Color(c || "#334155");
  function draw([kind, a, b, c, d], id) {
    const g = view.group({ id });
    if (kind === "seg" || kind === "dash") g.array({ data: [v3(a), v3(b)], channels: 3, live: false })
      .line({ width: kind === "dash" ? 3 : d === 2 ? 8 : 5, color: kind === "dash" ? "#64748b" : css(c), stroke: kind === "dash" ? "dashed" : "solid", zBias: 1 });
    if (kind === "dot") g.array({ data: [v3(a)], channels: 3, live: false }).point({ size: 14, color: b, zBias: 2 });
    if (kind === "face") { const p = a.map(v3); g.array({ data: p.length === 3 ? [p[0], p[1], p[2]] : [p[0], p[1], p[2], p[0], p[2], p[3]], channels: 3, items: 3, live: false })
      .face({ color: b, opacity: Math.max(.25, c), shaded: false }); }
    if (kind === "sphere") { const [cx, cy, cz] = v3(a), r = b;
      g.area({ width: 33, height: 17, rangeX: [0, 2 * Math.PI], rangeY: [0, Math.PI], channels: 3, live: false,
        expr: (emit, u, w) => emit(cx + r * Math.sin(w) * Math.cos(u), cy + r * Math.cos(w), cz + r * Math.sin(w) * Math.sin(u)) })
       .surface({ color: c, opacity: .14, shaded: true, lineX: true, lineY: true, width: 1 }); }
    return g;
  }
  D.BASE.forEach((o, k) => draw(o, "base" + k)); for (const k in D.OBJ) draw(D.OBJ[k], "o_" + k);
  for (const n of D.LABELS) view.group({ id: "l_" + n }).array({ data: [v3(n)], channels: 3, live: false })
    .text({ data: [n], font: "Times New Roman", style: "italic", weight: "bold" }).label({ color: "#111", size: 20, offset: [0, 18], outline: 2 });
  const always = ["A", "B", "C", "D", "P"];
  return {
    name: "MathBox 2.3 (WebGL, three.js 0.170)",
    show(keys) { for (const k in D.OBJ) mb.select("#o_" + k).set("visible", keys.includes(k));
      for (const n of D.LABELS) mb.select("#l_" + n).set("visible", always.includes(n) || keys.includes(n)); },
    resize() { mb.three.Size?.queue?.(); window.dispatchEvent(new Event("resize")); },
    dispose() { mb.three.destroy(); },
    home() { mb.three.camera.position.set(2.4, 1.5, 2.6); mb.three.controls?.update?.(); },
  };
}

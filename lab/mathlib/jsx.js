// lab/mathlib/jsx.js -- JSXGraph 1.14 view3d adapter for mathlib.html.  SVG renderer, parallel projection, z up = the
// solution's own frame (no axis swap).  Drag the empty area to turn (az / el), points carry their own names.
import "../vendor/jsxgraph@1.14.3/jsxgraphcore.js";
export async function init(el, D) {
  el.innerHTML = '<div id="jxg" class="jxgbox" style="width:100%;height:100%;border:0"></div>';
  const JXG = window.JXG; JXG.Options.text.cssDefaultStyle = "font: italic 600 18px 'Times New Roman', serif";
  const board = JXG.JSXGraph.initBoard("jxg", { boundingbox: [-6, 6, 6, -6], keepaspectratio: true, axis: false, showNavigation: false,
    showCopyright: false, pan: { enabled: false }, zoom: { enabled: false } });
  const view = board.create("view3d", [[-4.6, -4.6], [9.2, 9.2], [[-1, 3], [-1, 5], [-1, 5]]], {
    projection: "parallel", axesPosition: "none", trackball: { enabled: true },
    xPlaneRear: { visible: false }, yPlaneRear: { visible: false }, zPlaneRear: { visible: false },
    az: { slider: { visible: false, start: -0.9 } }, el: { slider: { visible: false, start: 0.35 } }, depthOrder: { enabled: true } });
  const P = {}; for (const n in D.PT) P[n] = view.create("point3d", D.PT[n], { name: D.LABELS.includes(n) ? n : "", size: 3, fixed: true,
    strokeColor: "#111827", fillColor: "#111827", withLabel: true, label: { offset: [6, 8] }, visible: "ABCDP".includes(n) });
  function draw([kind, a, b, c, d]) {
    if (kind === "seg") return view.create("line3d", [P[a], P[b]], { strokeColor: c || "#334155", strokeWidth: d === 2 ? 4 : 2 });
    if (kind === "dash") return view.create("line3d", [P[a], P[b]], { strokeColor: "#64748b", strokeWidth: 2, dash: 2 });
    if (kind === "dot") { P[a].setAttribute({ strokeColor: b, fillColor: b, size: 4 }); return P[a]; }
    if (kind === "face") return view.create("polygon3d", a.map(n => P[n]), { fillColor: b, fillOpacity: c, borders: { visible: false } });
    if (kind === "sphere") return view.create("sphere3d", [P[a], b], { strokeColor: c, strokeOpacity: .5, fillColor: c, fillOpacity: d, gradient: null });
  }
  D.BASE.forEach(draw); const G = {}; for (const k in D.OBJ) G[k] = draw(D.OBJ[k]);
  return {
    name: "JSXGraph 1.14 (SVG, view3d)",
    show(keys) { for (const k in G) G[k].setAttribute({ visible: keys.includes(k) }); board.update(); },
    resize() { board.resizeContainer(el.clientWidth, el.clientHeight, false, true); board.update(); },
    dispose() { window.JXG.JSXGraph.freeBoard(board); },
    home() { view.az_slide.setValue(-0.9); view.el_slide.setValue(0.35); board.update(); },
  };
}

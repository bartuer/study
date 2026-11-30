// bin/sam-outline.cjs -- trace real object outlines on a picture with SlimSAM (owner 11-30 08:46Z, translated: "the 2D
// look is much better than 3D, but can the object boundary be a polygon?  The boxes sometimes don't cover it well ...
// an algorithm that draws the object boundary would be great, much more accurate").
// Offline on c16 in headless Chromium (transformers.js 3.8.1 + Xenova/slimsam-77-uniform, quantized, from lab/models):
// for every word box in <spots.json> -> SAM mask prompted by the box (+ its centre point) -> largest contour -> a
// simplified polygon in picture pixels.  Writes the polygons back into the spots file as "polys" so the page draws and
// hit-tests exact shapes with no model download on the iPad.
//   CHROMIUM=... NODE_PATH=/tmp/node_modules node bin/sam-outline.cjs lab/illus/kitchen-qwen-image-3.0-pro.spots.json
const { chromium } = require(process.env.PLAYWRIGHT_CORE || 'playwright-core');
const fs = require('fs'), path = require('path');
(async () => {
  const spotsF = process.argv[2], base = process.argv[3] || 'http://127.0.0.1:8088';
  const S = JSON.parse(fs.readFileSync(spotsF, 'utf8'));
  const imgUrl = base + '/lab/' + path.relative(path.join(__dirname, '..', 'lab'), path.join(path.dirname(spotsF), S.image)).split(path.sep).join('/');
  const b = await chromium.launch(process.env.CHROMIUM ? { executablePath: process.env.CHROMIUM } : {});
  const p = await b.newPage(); p.on('console', m => { if (m.type() === 'error') console.error('page:', m.text()); });
  await p.goto(base + '/lab/index.html');
  const t0 = Date.now();
  const out = await p.evaluate(async ([imgUrl, S]) => {
    const T = await import('./vendor/transformers@3.8.1/transformers.min.js');
    T.env.allowRemoteModels = false; T.env.allowLocalModels = true; T.env.localModelPath = new URL('./models/', location.href).href;
    T.env.backends.onnx.wasm.wasmPaths = new URL('./vendor/transformers@3.8.1/', location.href).href;
    const id = 'Xenova/slimsam-77-uniform';
    const model = await T.SamModel.from_pretrained(id, { dtype: 'q8' }), proc = await T.AutoProcessor.from_pretrained(id);
    const raw = await T.RawImage.fromURL(imgUrl), W = raw.width, H = raw.height;
    const inputs = await proc(raw); const emb = await model.get_image_embeddings(inputs);
    // contour of the largest 4-connected blob in a binary mask -> polygon (Moore boundary trace + Douglas-Peucker)
    function blob(m, w, h, sx, sy) {
      const lab = new Int32Array(w * h), q = []; let best = 0, bestId = 0, id = 0;
      for (let i = 0; i < w * h; i++) if (m[i] && !lab[i]) { id++; let n = 0; q.push(i); lab[i] = id;
        while (q.length) { const j = q.pop(); n++; const x = j % w, y = (j / w) | 0;
          for (const k of [x > 0 ? j - 1 : -1, x < w - 1 ? j + 1 : -1, y > 0 ? j - w : -1, y < h - 1 ? j + w : -1]) if (k >= 0 && m[k] && !lab[k]) { lab[k] = id; q.push(k); } }
        if (n > best) { best = n; bestId = id; } }
      if (!best) return null;
      const inside = (x, y) => x >= 0 && y >= 0 && x < w && y < h && lab[y * w + x] === bestId;
      let s = -1; for (let i = 0; i < w * h; i++) if (lab[i] === bestId) { s = i; break; }
      const sx0 = s % w, sy0 = (s / w) | 0, D = [[1, 0], [1, 1], [0, 1], [-1, 1], [-1, 0], [-1, -1], [0, -1], [1, -1]];
      const pts = [[sx0, sy0]]; let cx = sx0, cy = sy0, dir = 7, guard = 0;
      do { let found = false;
        for (let t = 0; t < 8; t++) { const d = (dir + 6 + t) % 8, nx = cx + D[d][0], ny = cy + D[d][1];
          if (inside(nx, ny)) { cx = nx; cy = ny; dir = d; pts.push([cx, cy]); found = true; break; } }
        if (!found) break;
      } while ((cx !== sx0 || cy !== sy0) && ++guard < 200000);
      const dp = (P, eps) => { if (P.length < 3) return P; let dm = 0, im = 0; const [a, z] = [P[0], P[P.length - 1]];
        for (let i = 1; i < P.length - 1; i++) { const [x, y] = P[i], d = Math.abs((z[1] - a[1]) * x - (z[0] - a[0]) * y + z[0] * a[1] - z[1] * a[0]) / (Math.hypot(z[1] - a[1], z[0] - a[0]) || 1); if (d > dm) { dm = d; im = i; } }
        return dm > eps ? [...dp(P.slice(0, im + 1), eps).slice(0, -1), ...dp(P.slice(im), eps)] : [a, z]; };
      // a closed contour starts and ends on the same pixel: split it at the point farthest from the start, simplify both halves
      let far = 0, fd = -1; for (let i = 0; i < pts.length; i++) { const d = (pts[i][0] - sx0) ** 2 + (pts[i][1] - sy0) ** 2; if (d > fd) { fd = d; far = i; } }
      const poly = [...dp(pts.slice(0, far + 1), 1.5).slice(0, -1), ...dp(pts.slice(far), 1.5).slice(0, -1)];
      return { area: best, poly: poly.map(([x, y]) => [Math.round(x * sx), Math.round(y * sy)]) };
    }
    const res = {}, stats = [];
    for (const [word, boxes] of Object.entries(S.spots)) {
      res[word] = [];
      for (const bx0 of boxes) {
        const bx = [bx0[0] * W / S.w, bx0[1] * H / S.h, bx0[2] * W / S.w, bx0[3] * H / S.h];
        const cxy = [(bx[0] + bx[2]) / 2, (bx[1] + bx[3]) / 2];
        const pin = await proc(raw, { input_boxes: [[bx]], input_points: [[[cxy]]], input_labels: [[[1n]]] });
        const o = await model({ ...emb, input_boxes: pin.input_boxes, input_points: pin.input_points, input_labels: pin.input_labels });
        const masks = await proc.post_process_masks(o.pred_masks, pin.original_sizes, pin.reshaped_input_sizes);
        const sc = o.iou_scores.data, M = masks[0], mh = M.dims[2], mw = M.dims[3], data = M.data, n = mh * mw;
        // keep each mask inside a slightly grown box so a fused neighbour cannot run away with it
        const g = 0.12, bw = bx[2] - bx[0], bh = bx[3] - bx[1], X0 = bx[0] - g * bw, X1 = bx[2] + g * bw, Y0 = bx[1] - g * bh, Y1 = bx[3] + g * bh;
        const ds = 2, w = Math.ceil(mw / ds), h = Math.ceil(mh / ds), boxArea = (bx0[2] - bx0[0]) * (bx0[3] - bx0[1]), k2 = (ds * S.w / W) * (ds * S.h / H);
        // of SAM's 3 proposals keep the most confident one that covers 25-120 % of the located box; none -> null (page uses the box)
        let pick = null;
        for (let mi = 0; mi < sc.length; mi++) {
          const m = new Uint8Array(w * h);
          for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) { const X = x * ds, Y = y * ds;
            if (X >= X0 && X <= X1 && Y >= Y0 && Y <= Y1 && data[mi * n + Y * mw + X]) m[y * w + x] = 1; }
          const r = blob(m, w, h, ds * S.w / W, ds * S.h / H); if (!r || r.poly.length < 3) continue;
          const fill = r.area * k2 / boxArea;
          if (fill >= .25 && fill <= 1.2 && (!pick || sc[mi] > pick.iou)) pick = { iou: sc[mi], fill, poly: r.poly };
        }
        stats.push({ word, iou: pick ? +pick.iou.toFixed(3) : 0, fill: pick ? +pick.fill.toFixed(2) : 0, pts: pick ? pick.poly.length : 0 });
        res[word].push(pick ? pick.poly : null);
      }
    }
    return { res, stats, W, H };
  }, [imgUrl, S]);
  await b.close();
  S.polys = out.res; S.polys_by = 'Xenova/slimsam-77-uniform q8, box + centre-point prompt, best IoU of 3, contour + Douglas-Peucker 1.5 px';
  fs.writeFileSync(spotsF, JSON.stringify(S));
  const st = out.stats, ok = st.filter(s => s.pts >= 3);
  console.log(`sam-outline: ${ok.length}/${st.length} polygons in ${((Date.now() - t0) / 1000).toFixed(1)} s; IoU median ${st.map(s => s.iou).sort()[st.length >> 1]}; fill(box) median ${st.map(s => s.fill).sort()[st.length >> 1]}`);
  console.log(JSON.stringify(st));
})().catch(e => { console.error('sam-outline:', e.message); process.exit(1); });

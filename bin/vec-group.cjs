// bin/vec-group.cjs -- picture -> SVG with one clickable group per word (owner 11-30 08:49Z, translated: "the art of the
// SVG drawn by the LLM is not good; what if we generate a picture first and then convert it to SVG -- wouldn't we then
// have very precise boundaries?").  MEASURED first: vtracer turns the kitchen picture into 622 colour patches (filter
// speckle 10, 507 KB) in 1.8 s, but a patch knows its colour, not its object (median 8 patches per object, up to 122).
// So the object comes from the SAM outline (bin/sam-outline.cjs, polys in the spots file): every traced patch whose
// centre lies inside a word's outline moves into <g data-word=WORD>; the rest stays as background.  Precise visible
// edges (vector) + object membership (SAM) = clickable vector picture.
//   CHROMIUM=... NODE_PATH=/tmp/node_modules node bin/vec-group.cjs in.svg spots.json out.svg
const { chromium } = require(process.env.PLAYWRIGHT_CORE || 'playwright-core');
const fs = require('fs');
(async () => {
  const [inSvg, spotsF, outSvg] = process.argv.slice(2), S = JSON.parse(fs.readFileSync(spotsF, 'utf8')), txt = fs.readFileSync(inSvg, 'utf8');
  const b = await chromium.launch(process.env.CHROMIUM ? { executablePath: process.env.CHROMIUM } : {}), p = await b.newPage();
  await p.setContent('<!doctype html><body style="margin:0">' + txt + '</body>');
  const r = await p.evaluate(S => {
    const svg = document.querySelector('svg'), W = +svg.getAttribute('width'), H = +svg.getAttribute('height');
    const kx = W / S.w, ky = H / S.h;
    const inPoly = (P, x, y) => { let k = false; for (let i = 0, j = P.length - 1; i < P.length; j = i++) {
      const [xi, yi] = P[i], [xj, yj] = P[j]; if ((yi > y) !== (yj > y) && x < (xj - xi) * (y - yi) / (yj - yi) + xi) k = !k; } return k; };
    const area = P => Math.abs(P.reduce((s, [x, y], i) => { const [u, v] = P[(i + 1) % P.length]; return s + x * v - u * y; }, 0)) / 2;
    // shapes: SAM polygon, else the box; smallest first so a pan's egg claims its patches before the pan
    const shapes = [];
    for (const [w, bs] of Object.entries(S.spots)) bs.forEach(([a, b2, c, d], i) => {
      const P = (S.polys?.[w]?.[i] || [[a, b2], [c, b2], [c, d], [a, d]]).map(([x, y]) => [x * kx, y * ky]); shapes.push({ w, P, A: area(P) }); });
    shapes.sort((a, b) => a.A - b.A);
    const groups = {}; let moved = 0; const paths = [...svg.querySelectorAll('path')];
    for (const e of paths) {
      const bb = e.getBBox(), t = /translate\(([-\d.]+),\s*([-\d.]+)\)/.exec(e.getAttribute('transform') || ''), dx = t ? +t[1] : 0, dy = t ? +t[2] : 0;
      const cx = bb.x + bb.width / 2 + dx, cy = bb.y + bb.height / 2 + dy;
      const s = shapes.find(s => inPoly(s.P, cx, cy) && bb.width * bb.height <= s.A * 1.15);
      if (!s) continue;
      let g = groups[s.w]; if (!g) { g = groups[s.w] = document.createElementNS('http://www.w3.org/2000/svg', 'g'); g.setAttribute('data-word', s.w); g.id = 'w-' + s.w.replace(/\s+/g, '_'); }
      g.append(e); moved++;
    }
    for (const g of Object.values(groups)) svg.append(g);   // object groups paint above the background, in stacking order of area
    return { paths: paths.length, moved, words: Object.keys(groups).length, per: Object.fromEntries(Object.entries(groups).map(([w, g]) => [w, g.childElementCount])), out: svg.outerHTML };
  }, S);
  await b.close(); fs.writeFileSync(outSvg, r.out);
  console.log(`vec-group: ${r.words} word groups, ${r.moved}/${r.paths} patches assigned, ${(r.out.length / 1024).toFixed(0)} KB -> ${outSvg}`);
  console.log(JSON.stringify(r.per));
})().catch(e => { console.error('vec-group:', e.message); process.exit(1); });

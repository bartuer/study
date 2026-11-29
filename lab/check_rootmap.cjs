// lab/check_rootmap.cjs -- plan 04 D gate for lab/rootmap.html, headless Chromium (swiftshader) on c16:
// both iPad viewports (1180x820, 820x1180): every city renders (circle in the DOM with a non-zero box), 20 random taps
// (cities + words) each play a lab/tts clip (0 device TTS), 0 requests leave 127.0.0.1, rAF frame p95 < 16 ms
// (page work per frame: rAF timestamp -> a task posted inside rAF, i.e.
// after style/layout/paint; sampled while tapping + panning + zooming).  The rAF interval p95 is printed too: headless
// shell's frame clock is 16.7 ms with vsync and 17.6 ms without even on a blank page (measured), so it cannot be the gate.  Prints one JSON line per viewport and exits 1 when any gate fails.
// usage: node lab/check_rootmap.cjs [--base http://127.0.0.1:8088] [--seed 4]   (PLAYWRIGHT_CORE, CHROMIUM as bin/tts-en.cjs)
const { chromium } = require(process.env.PLAYWRIGHT_CORE || 'playwright-core');
const arg = (n, d) => { const i = process.argv.indexOf(n); return i > 0 ? process.argv[i + 1] : d; };
const base = arg('--base', 'http://127.0.0.1:8088'); let seed = +arg('--seed', 4);
const rnd = () => (seed = (seed * 1103515245 + 12345) % 2147483648) / 2147483648;
(async () => {
  const b = await chromium.launch({ ...(process.env.CHROMIUM ? { executablePath: process.env.CHROMIUM } : {}),
    args: ['--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--autoplay-policy=no-user-gesture-required',
] });
  let ok = true;
  for (const [w, h] of [[1180, 820], [820, 1180]]) {
    const ctx = await b.newContext({ viewport: { width: w, height: h }, hasTouch: true });
    const ext = []; await ctx.route(u => !u.href.startsWith('http://127.0.0.1'), r => { ext.push(r.request().url()); r.abort(); });
    await ctx.route('**/report', r => r.fulfill({ status: 200, body: 'ok' }));
    await ctx.addInitScript(() => {   // count clip plays and device TTS; speed clips up so 20 taps finish fast
      window.__m4a = []; window.__tts = 0; const P = HTMLMediaElement.prototype, pl = P.play;
      P.play = function () { if (this.src && this.src.endsWith('.m4a')) window.__m4a.push(this.src.split('/').pop()); this.playbackRate = 16; return pl.call(this); };
      if (window.speechSynthesis) { const sp = speechSynthesis.speak.bind(speechSynthesis); speechSynthesis.speak = u => { window.__tts++; sp(u); }; }
    });
    const p = await ctx.newPage(); const errs = []; p.on('pageerror', e => errs.push(e.message));
    p.on('console', m => { if (m.type() === 'error') errs.push(m.text()); });
    await p.goto(base + '/lab/rootmap.html', { waitUntil: 'networkidle' });
    await p.waitForFunction(() => window.__ready, null, { timeout: 30000 });
    const ready = await p.evaluate(() => window.__ready);
    const drawn = await p.$$eval('.city circle', cs => cs.filter(c => { const r = c.getBoundingClientRect(); return r.width > 0 && r.height > 0; }).length);
    // 20 random taps: odd = a city on the map (real pointer tap after focusing it), even = a word in the open city
    const taps = []; await p.evaluate(() => { window.rootmap.frames.length = 0; window.rootmap.deltas.length = 0; });
    for (let k = 0; k < 20; k++) {
      const before = await p.evaluate(() => window.__m4a.length);
      if (k % 2 === 0) {
        const i = Math.floor(rnd() * ready.cities);
        await p.evaluate(i => window.rootmap.focus(i), i); await p.waitForTimeout(50);
        const g = p.locator('.city').nth(i).locator('circle'); const bx = await g.boundingBox();
        await p.mouse.click(bx.x + bx.width / 2, bx.y + bx.height / 2); taps.push('city:' + i);
      } else {
        const n = await p.locator('#info .w').count(), j = Math.floor(rnd() * n);
        await p.locator('#info .w').nth(j).click(); taps.push('word:' + (await p.locator('#info .w').nth(j).textContent()));
      }
      await p.waitForFunction(n => window.__m4a.length > n, before, { timeout: 5000 }).catch(() => {});
      await p.waitForTimeout(150);
    }
    // pan + zoom for frame sampling
    await p.evaluate(() => window.rootmap.fit());
    const box = await p.locator('#svg').boundingBox(), cx = box.x + box.width / 2, cy = box.y + box.height / 2;
    for (let k = 0; k < 3; k++) { await p.mouse.move(cx, cy); await p.mouse.down(); await p.mouse.move(cx + 150, cy + 60, { steps: 30 }); await p.mouse.up();
      await p.mouse.wheel(0, -200); await p.waitForTimeout(100); }
    const m = await p.evaluate(() => ({ m4a: window.__m4a.length, tts: window.__tts, stats: window.rootmap.stats, f: window.rootmap.frames.slice(), d: window.rootmap.deltas.slice() }));
    const f = m.f.slice(1).sort((a, b) => a - b), p95 = f.length ? f[Math.floor(0.95 * (f.length - 1))] : null;
    const tapsPlayed = m.m4a;
    const pass = drawn === ready.cities && tapsPlayed >= 20 && m.tts === 0 && ext.length === 0 && p95 !== null && p95 < 16 && !errs.length;
    ok = ok && pass;
    console.log(JSON.stringify({ viewport: `${w}x${h}`, cities: ready.cities, cities_drawn: drawn, words: ready.words, rails: ready.rails,
      taps: taps.length, clips_played: tapsPlayed, clip_src: m.stats.clip, device_tts: m.tts, external_requests: ext.length,
      frames: f.length, frame_p50_ms: f.length ? +f[Math.floor(0.5 * (f.length - 1))].toFixed(2) : null, frame_p95_ms: p95 && +p95.toFixed(2),
      raf_interval_p95_ms: m.d.length ? +m.d.sort((a, b) => a - b)[Math.floor(0.95 * (m.d.length - 1))].toFixed(2) : null,
      raf_over_20ms: m.d.filter(x => x > 20).length,
      errors: errs.slice(0, 3), pass }));
    await p.screenshot({ path: `/tmp/rootmap-${w}x${h}.png` });
    await ctx.close();
  }
  await b.close(); process.exit(ok ? 0 : 1);
})().catch(e => { console.error('check_rootmap:', e.message); process.exit(1); });

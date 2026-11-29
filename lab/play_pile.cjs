// lab/play_pile.cjs -- plan 04 Z browser half: open the root map with ?deck=<STUDENT>.pile, tap one city (action clip),
// follow "Study my next pile", play every card of the flashcard deck (flip -> knew, or missed for --miss N cards), take
// the downloaded <STUDENT>.pile.result.json.  Prints one JSON line.  Driven by lab/check_pile_e2e.py.
// usage: node lab/play_pile.cjs --student S --out RESULT.json [--base http://127.0.0.1:8088] [--miss 0]
const { chromium } = require(process.env.PLAYWRIGHT_CORE || 'playwright-core');
const fs = require('node:fs');
const arg = (n, d) => { const i = process.argv.indexOf(n); return i > 0 ? process.argv[i + 1] : d; };
const base = arg('--base', 'http://127.0.0.1:8088'), student = arg('--student'), out = arg('--out'), miss = +arg('--miss', 0);
(async () => {
  const b = await chromium.launch({ ...(process.env.CHROMIUM ? { executablePath: process.env.CHROMIUM } : {}),
    args: ['--autoplay-policy=no-user-gesture-required'] });
  const ctx = await b.newContext({ viewport: { width: 1180, height: 820 }, hasTouch: true, acceptDownloads: true });
  const ext = []; await ctx.route(u => !u.href.startsWith('http://127.0.0.1'), r => { ext.push(r.request().url()); r.abort(); });
  await ctx.route('**/report', r => r.fulfill({ status: 200, body: 'ok' }));
  await ctx.addInitScript(() => { window.__m4a = []; const P = HTMLMediaElement.prototype, pl = P.play;
    P.play = function () { if (this.src && this.src.endsWith('.m4a')) window.__m4a.push(this.src.split('/').pop()); this.playbackRate = 16; return pl.call(this); }; });
  const p = await ctx.newPage(); const errs = []; p.on('pageerror', e => errs.push(e.message));
  await p.goto(`${base}/lab/rootmap.html?deck=${student}.pile`, { waitUntil: 'networkidle' });
  await p.waitForFunction(() => window.__ready, null, { timeout: 30000 });
  await p.evaluate(() => window.rootmap.openCity(0, true)); await p.waitForTimeout(300);
  const mapClips = await p.evaluate(() => window.__m4a.length), city = await p.evaluate(() => window.rootmap.D.cities[0].root);
  const link = await p.getAttribute('#pile', 'href');
  await Promise.all([p.waitForURL(/\/lab\/play\/.*\.html$/), p.click('#pile')]);
  const items = await p.evaluate(() => JSON.parse(document.getElementById('deck').textContent).items.length);
  const first = await p.textContent('#prompt'), hint = await p.textContent('#hint');
  for (let i = 0; i < items; i++) {
    await p.click('#reveal'); await p.click(i < miss ? '#missed' : '#knew');
  }
  const [dl] = await Promise.all([p.waitForEvent('download'), p.click('#download')]);
  await dl.saveAs(out);
  const r = JSON.parse(fs.readFileSync(out, 'utf8'));
  const res = { city, map_clips: mapClips, link, items, first, hint, file: dl.suggestedFilename(), attempts: r.attempts.length,
    knew: r.attempts.filter(a => a.correct).length, external_requests: ext.length, errors: errs };
  res.pass = mapClips > 0 && items > 0 && r.attempts.length === items && !ext.length && !errs.length;
  console.log(JSON.stringify(res)); await b.close(); process.exitCode = res.pass ? 0 : 1;
})().catch(e => { console.error(e); process.exitCode = 1; });

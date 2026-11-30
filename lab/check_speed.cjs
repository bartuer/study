#!/usr/bin/env node
// lab/check_speed.cjs -- plan 05 Phase D (G3): is every deck page fast and does a tap answer at once?
// Owner 11-30 10:51Z (translated): "the highest-quality audio, the fastest rendering, an immediate response to the
// user's taps".  Budget (plan 05 G3): usable <= 4 s cold / <= 2 s warm on the iPad, a tap answered <= 100 ms.
//
//   node lab/check_speed.cjs [--only a.html,d/p_bank_0.html] [--base http://127.0.0.1:8088] [--json] [-j 1]   (~13 min for 187)
//     (PLAYWRIGHT_CORE, CHROMIUM env as lab/check_mobile.cjs)
//
// Per deck page of data/decks.json, in headless Chromium with the owner's iPad viewport (1024x1366) and a throttled
// network (4 Mbit/s down, 80 ms RTT -- the devtunnel from the owner's home, cf. the 07:29Z loadbar measurement):
//   cold  = fresh context, empty cache: navigation start -> READY
//   warm  = same context, second load (HTTP cache: vendor/, props, icons are cached for a day by lab/serve.py)
//   READY = the page's own "usable" signal (window.__place / __scenes / __deck set) AND no .loadbar overlay left
//   tap   = the first interactive control (a word chip, a choice button, the speaker) clicked by a real pointer event;
//           time from the event to the first visible reaction: a DOM mutation (highlight, text) OR a clip.play() call
//           (the sound request), whichever comes first -- measured inside the page with performance.now()
//   bytes = transferred bytes until READY (the network log, compressed sizes)
// Exit 0 = every row within budget.  --json prints one JSON row per page (for fix.archive).
const { chromium } = require(process.env.PLAYWRIGHT_CORE || 'playwright-core');
const fs = require('fs'), path = require('path');
const arg = (n, d) => { const i = process.argv.indexOf(n); return i > 0 ? process.argv[i + 1] : d; };
const BASE = arg('--base', 'http://127.0.0.1:8088'), JOBS = +arg('-j', 1),   // 1: one device loads one page; MEASURED -j 2 doubles LEGO parse on swiftshader (CPU contention, not the page)
  JSONOUT = process.argv.includes('--json');
const BUDGET = { cold: 4000, warm: 2000, tap: 100 };
const NET = { offline: false, latency: 80, downloadThroughput: 4e6 / 8, uploadThroughput: 1e6 / 8 };
const decks = JSON.parse(fs.readFileSync(path.join(__dirname, '..', 'data', 'decks.json'), 'utf8')).decks;
let pages = [...new Set(decks.map(d => d.page).filter(Boolean))];
const only = arg('--only'); if (only) pages = only.split(',');
const formOf = Object.fromEntries(decks.map(d => [d.page, d.form]));

async function ready(p) {
  await p.waitForFunction(() => (window.__place || window.__scenes || window.__deck) && !document.querySelector('.loadbar'), null, { timeout: 30000, polling: 50 });
}
async function load(p, url) {
  const t0 = Date.now(); let bytes = 0;
  const onResp = r => r.request().sizes().then(s => { bytes += (s.responseBodySize || 0) + (s.responseHeadersSize || 0); }).catch(() => {});
  p.on('response', onResp);
  await p.goto(url, { waitUntil: 'commit', timeout: 30000 });
  await ready(p); const ms = Date.now() - t0;
  await p.waitForTimeout(150); p.off('response', onResp);
  return { ms, bytes };
}
// a page-side probe: the first reaction after a real pointer click on the first control
async function tap(p) {
  return p.evaluate(() => new Promise(res => {
    const el = document.querySelector('.chips button, #choices button, .choices button, #speak, #quizB');
    if (!el) return res({ ms: null, what: 'no control' });
    let t0 = 0, done = false;
    const finish = what => { if (done || !t0) return; done = true; mo.disconnect(); res({ ms: +(performance.now() - t0).toFixed(1), what, el: el.textContent.trim().slice(0, 16) }); };
    const mo = new MutationObserver(() => finish('dom'));
    if (window.clip) { const orig = window.clip.play; window.clip.play = (...a) => { finish('sound'); return orig(...a); }; }
    el.addEventListener('pointerdown', () => { t0 = performance.now(); mo.observe(document.body, { subtree: true, childList: true, attributes: true, characterData: true }); }, { capture: true, once: true });
    const r = el.getBoundingClientRect(), x = r.x + r.width / 2, y = r.y + r.height / 2;
    // real pointer sequence (dispatched, so it carries no network/driver latency)
    for (const type of ['pointerdown', 'mousedown', 'pointerup', 'mouseup', 'click'])
      el.dispatchEvent(new (type.startsWith('pointer') ? PointerEvent : MouseEvent)(type, { bubbles: true, cancelable: true, clientX: x, clientY: y, isPrimary: true, pointerType: 'touch' }));
    setTimeout(() => finish('none within 1 s'), 1000);
  }));
}

(async () => {
  const b = await chromium.launch({ executablePath: process.env.CHROMIUM, args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader'] });
  const rows = [], queue = [...pages];
  async function worker() {
    while (queue.length) {
      const pg = queue.shift(), url = `${BASE}/lab/${pg}${pg.includes('?') ? '&' : '?'}u=_check_speed`;
      const ctx = await b.newContext({ viewport: { width: 1024, height: 1366 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true,
        userAgent: 'Mozilla/5.0 (iPad; CPU iPhone OS 17_7_11 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.7.11 Mobile/15E148 Safari/604.1 Lark/7.69.24 check_speed' });
      await ctx.addInitScript(() => { try { localStorage.setItem('who.user', '_check_speed'); } catch {} });
      const p = await ctx.newPage(); const errors = []; p.on('pageerror', e => errors.push(e.message.slice(0, 80)));
      const cdp = await ctx.newCDPSession(p); await cdp.send('Network.enable'); await cdp.send('Network.emulateNetworkConditions', NET);
      const row = { page: pg, form: formOf[pg] || '?' };
      try {
        const c = await load(p, url); row.cold = c.ms; row.kb = Math.round(c.bytes / 1024);
        const t = await tap(p); row.tap = t.ms; row.tap_what = t.what;
        // warm = the next visit: a NEW tab in the same browser profile (HTTP cache warm), the old tab closed first --
        // re-navigating the same tab would also time the old page's WebGL teardown (MEASURED: lego warm 9.0 s vs cold 3.6 s)
        await p.close();
        const p2 = await ctx.newPage(); p2.on('pageerror', e => errors.push(e.message.slice(0, 80)));
        const cdp2 = await ctx.newCDPSession(p2); await cdp2.send('Network.enable'); await cdp2.send('Network.emulateNetworkConditions', NET);
        const w = await load(p2, url); row.warm = w.ms; row.warm_kb = Math.round(w.bytes / 1024);
      } catch (e) { row.error = e.message.split('\n')[0].slice(0, 100); }
      if (errors.length) row.errors = errors.slice(0, 2);
      row.ok = !row.error && row.cold <= BUDGET.cold && row.warm <= BUDGET.warm && row.tap != null && row.tap <= BUDGET.tap;
      rows.push(row); await ctx.close().catch(() => {});
      if (JSONOUT) console.log(JSON.stringify(row));
    }
  }
  await Promise.all(Array.from({ length: JOBS }, worker));
  await b.close();
  rows.sort((a, z) => (a.ok - z.ok) || (z.cold || 0) - (a.cold || 0));
  if (!JSONOUT) {
    console.log('PAGE'.padEnd(34) + 'FORM    COLD  WARM   KB  TAP_MS  ' + 'OK');
    for (const r of rows) console.log(r.page.padEnd(34) + (r.form).padEnd(7) + String(r.cold ?? '-').padStart(5) + String(r.warm ?? '-').padStart(6)
      + String(r.kb ?? '-').padStart(5) + String(r.tap ?? '-').padStart(8) + '  ' + (r.ok ? 'ok' : 'SLOW ' + (r.error || r.tap_what || '')));
  }
  const q = k => { const v = rows.map(r => r[k]).filter(x => x != null).sort((a, b) => a - b); return v.length ? v[Math.floor(.95 * (v.length - 1))] : null; };
  const bad = rows.filter(r => !r.ok).length;
  console.log(JSON.stringify({ summary: true, pages: rows.length, over_budget: bad, p95_cold: q('cold'), p95_warm: q('warm'), p95_tap: q('tap'), budget: BUDGET }));
  process.exit(bad ? 1 : 0);
})();

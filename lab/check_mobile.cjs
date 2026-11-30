// lab/check_mobile.cjs -- owner 11-30 01:04Z (translated): "all our web apps may run on iPad AND iPhone, adapt them well".
// Loads every lab/*.html at iPhone SE (375x667), iPhone 14 (390x844), a short in-app webview (375x560) and iPad (820x1180,
// 1180x820) and reports, per page x viewport:
//   hscroll   -- the document is wider than the viewport (sideways scrolling / zoomed-out page)
//   wide      -- visible elements whose right edge passes the viewport (first 3)
//   overlap   -- a visible button covering another visible button or text block (first 3)
//   input<16  -- text inputs with font-size < 16px (iOS Safari zooms the page on focus)
//   errors    -- uncaught page errors
// usage: node lab/check_mobile.cjs [--base http://127.0.0.1:8088] [--only a.html,b.html]   (PLAYWRIGHT_CORE, CHROMIUM env as
// in check_rootmap.cjs).  Exit 1 when any page x viewport has a finding; prints one JSON line per row.
const { chromium } = require(process.env.PLAYWRIGHT_CORE || 'playwright-core');
const fs = require('node:fs'), path = require('node:path');
const arg = (n, d) => { const i = process.argv.indexOf(n); return i > 0 ? process.argv[i + 1] : d; };
const BASE = arg('--base', 'http://127.0.0.1:8088');
const SKIP = new Set(['index.html']);                     // plain link list
const pages = (arg('--only') ? arg('--only').split(',') : fs.readdirSync(__dirname).filter(f => f.endsWith('.html') && !SKIP.has(f))).sort();
const VIEWS = [[375, 667, true], [390, 844, true], [375, 560, true], [820, 1180, true], [1180, 820, true], [1024, 1366, true]];   // + iPad Pro 12.9" (owner 03:12Z screenshot)

(async () => {
  const b = await chromium.launch({ ...(process.env.CHROMIUM ? { executablePath: process.env.CHROMIUM } : {}),
    args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--autoplay-policy=no-user-gesture-required'] });
  let bad = 0;
  for (const pg of pages) for (const [w, h, touch] of VIEWS) {
    const ctx = await b.newContext({ viewport: { width: w, height: h }, deviceScaleFactor: 2, isMobile: w < 600, hasTouch: touch,
      userAgent: w < 600 ? 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1'
                         : 'Mozilla/5.0 (iPad; CPU OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1' });
    const p = await ctx.newPage(); const errors = [];
    p.on('pageerror', e => errors.push(String(e).slice(0, 120)));
    // plan 05 B.1: a returning user, so who.js's first-visit name sheet (a deliberate modal) does not cover the page under test
    await p.addInitScript(() => { try { localStorage.setItem('who.user', '_check_mobile'); } catch {} });
    await p.addInitScript(() => { try { Object.defineProperty(window, 'speechSynthesis', { value: { speak(u) { setTimeout(() => u.onend && u.onend(), 5); }, cancel() {}, getVoices() { return []; }, addEventListener() {} } }); } catch {} });
    try { await p.goto(`${BASE}/lab/${pg}`, { waitUntil: 'load', timeout: 30000 }); } catch (e) { errors.push('load: ' + e.message.slice(0, 80)); }
    await p.waitForTimeout(1500);
    const r = await p.evaluate(() => {
      const W = innerWidth, vis = e => { const r = e.getBoundingClientRect(), s = getComputedStyle(e);
        return r.width > 1 && r.height > 1 && s.visibility !== 'hidden' && s.display !== 'none' && +s.opacity > .05 && !e.closest('[hidden],.back,[aria-hidden=true]'); };
      const name = e => (e.id ? '#' + e.id : e.tagName.toLowerCase() + (e.className && typeof e.className === 'string' ? '.' + e.className.split(' ')[0] : '')) + (e.textContent || '').trim().slice(0, 12).replace(/\s+/g, ' ');
      const all = [...document.body.querySelectorAll('*')].filter(vis);
      // an element counts as "wide" only if no ancestor clips it (overflow hidden/auto/scroll)
      const clipped = e => { for (let a = e.parentElement; a && a !== document.body; a = a.parentElement) { const o = getComputedStyle(a); if (/(hidden|auto|scroll|clip)/.test(o.overflowX + o.overflow)) return true; } return false; };
      const wide = all.filter(e => e.getBoundingClientRect().right > W + 1 && getComputedStyle(e).position !== 'fixed' && !clipped(e)).map(name).slice(0, 3);
      const btns = all.filter(e => e.matches('button,a,[role=button],select,input'));
      const texts = all.filter(e => !e.matches('button,a,input,select,canvas,svg,svg *') && [...e.childNodes].some(n => n.nodeType === 3 && n.textContent.trim()));
      const overlap = [];
      // the part of an element actually on screen: its box cut by every ancestor that clips overflow (a scrolled-away
      // sentence inside a scroll region is not "under" a toolbar below that region)
      const visRect = e => { let r = e.getBoundingClientRect(), L = r.left, T = r.top, R = r.right, B = r.bottom;
        for (let a = e.parentElement; a && a !== document.body; a = a.parentElement) { const o = getComputedStyle(a);
          if (/(hidden|auto|scroll|clip)/.test(o.overflow + o.overflowY + o.overflowX)) { const q = a.getBoundingClientRect(); L = Math.max(L, q.left); T = Math.max(T, q.top); R = Math.min(R, q.right); B = Math.min(B, q.bottom); } }
        return R - L > 1 && B - T > 1 ? { left: L, top: T, right: R, bottom: B } : null; };
      const inter = (a, c) => Math.min(a.right, c.right) - Math.max(a.left, c.left) > 3 && Math.min(a.bottom, c.bottom) - Math.max(a.top, c.top) > 3;
      const onTop = (e, r) => { const x = (Math.max(r.left, 0) + Math.min(r.right, W)) / 2, y = (r.top + r.bottom) / 2; const t = document.elementFromPoint(x, y); return t && (t === e || e.contains(t)); };
      for (const bt of btns) { const a = bt.getBoundingClientRect(); if (a.bottom < 0 || a.top > innerHeight) continue;
        for (const t of btns.concat(texts)) { if (t === bt || t.contains(bt) || bt.contains(t)) continue;
          const c = visRect(t); if (!c || !inter(a, c)) continue;
          // a real cover: the button wins the hit test at the centre of the shared area
          const x = (Math.max(a.left, c.left) + Math.min(a.right, c.right)) / 2, y = (Math.max(a.top, c.top) + Math.min(a.bottom, c.bottom)) / 2;
          const top = document.elementFromPoint(x, y); if (top && (top === bt || bt.contains(top)) && !(t.contains(top))) overlap.push(name(bt) + ' over ' + name(t)); }
        if (overlap.length >= 3) break; }
      const smallInput = [...document.querySelectorAll('input:not([type=checkbox]):not([type=radio]):not([type=range]):not([type=file]),textarea,select')].filter(vis)
        .filter(e => parseFloat(getComputedStyle(e).fontSize) < 16).map(name).slice(0, 3);
      return { hscroll: document.documentElement.scrollWidth > W + 1 ? document.documentElement.scrollWidth : 0, wide, overlap: [...new Set(overlap)].slice(0, 3), smallInput };
    }).catch(e => ({ evalError: e.message.slice(0, 80) }));
    const row = { page: pg, view: `${w}x${h}`, ...r, errors };
    const fail = row.hscroll || row.wide?.length || row.overlap?.length || row.smallInput?.length || errors.length || row.evalError;
    if (fail) bad++;
    console.log(JSON.stringify({ ok: !fail, ...row }));
    await ctx.close();
  }
  await b.close();
  console.log(JSON.stringify({ summary: true, pages: pages.length, views: VIEWS.length, failing_rows: bad }));
  process.exit(bad ? 1 : 0);
})();

// lab/print_pdf.cjs -- print one lab page to an A4 PDF next to it (same headless Chromium path as bin/print-bank.cjs and
// lab/report14d.pdf).  All <details> are opened before printing so the PDF shows every block.
// usage: node lab/print_pdf.cjs drift.html [BASE_URL=http://127.0.0.1:8088]  -> lab/drift.pdf   (CHROMIUM, PLAYWRIGHT_CORE env as
// in check_mobile.cjs).  Exit 1 on a page error.
const { chromium } = require(process.env.PLAYWRIGHT_CORE || 'playwright-core');
const path = require('path');
(async () => {
  const page = process.argv[2] || 'drift.html', base = process.argv[3] || 'http://127.0.0.1:8088';
  const out = path.join(__dirname, page.replace(/\.html$/, '.pdf'));
  const b = await chromium.launch(process.env.CHROMIUM ? { executablePath: process.env.CHROMIUM } : {});
  const p = await b.newPage(); p.setDefaultTimeout(0); const errs = [];
  p.on('pageerror', e => errs.push(e.message));
  await p.goto(`${base}/lab/${page}`, { waitUntil: 'networkidle' });
  await p.evaluate(() => document.querySelectorAll('details').forEach(d => (d.open = true)));
<<<<<<< Updated upstream
  // a page that loads MathJax sets window.__mathReady when typesetting is done (owner 12-08 15:28Z, translated: "many LaTeX
  // not rendered" in drift.pdf -- it printed before MathJax ran); pages without MathJax print as before
  // lazy images inside the just-opened <details> are not fetched until scrolled to: load them all before printing
  await p.evaluate(async () => {
    const im = [...document.images]; im.forEach(i => { i.loading = 'eager'; });
    await Promise.all(im.map(i => i.complete && i.naturalWidth ? 0 : new Promise(r => { i.onload = i.onerror = r; setTimeout(r, 15000); })));
  });
  const hasMJ = await p.evaluate(() => !!window.MathJax);
  if (hasMJ) {
    await p.waitForFunction(() => window.__mathReady === true, null, { timeout: 120000 });
    const bad = await p.evaluate(() => document.querySelectorAll('mjx-merror').length);
    console.log('print_pdf: MathJax ready,', await p.evaluate(() => document.querySelectorAll('mjx-container').length), 'formulas,', bad, 'errors');
  }
=======
  // drift.html: open + typeset every pair (MathJax) and wait for the figures before printing
  const t0 = Date.now();
  await p.evaluate(async () => { if (window.__drift_all) { for (let i = 0; i < 100 && !(window.MathJax && MathJax.typesetPromise); i++) await new Promise(r => setTimeout(r, 150)); await window.__drift_all(); } });
  // figures are loading="lazy" on the page (iPad): make them eager, and never wait on one image more than 30 s in total
  await p.evaluate(() => Promise.race([Promise.all([...document.images].map(i => { i.loading = 'eager'; return i.complete ? 0 : new Promise(r => { i.onload = i.onerror = r; }); })),
                                       new Promise(r => setTimeout(r, 30000))]));
  console.log('print_pdf: typeset + figures', Math.round((Date.now() - t0) / 1000), 's');
>>>>>>> Stashed changes
  await p.emulateMedia({ media: 'print' });
  await p.pdf({ path: out, format: 'A4', preferCSSPageSize: true, printBackground: true });
  console.log('print_pdf:', page, '->', out, errs.length ? 'ERRORS ' + JSON.stringify(errs) : '0 page errors');
  await b.close(); if (errs.length) process.exit(1);
})().catch(e => { console.error('print_pdf:', e.message); process.exit(1); });

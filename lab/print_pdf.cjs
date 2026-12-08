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
  const p = await b.newPage(); const errs = [];
  p.on('pageerror', e => errs.push(e.message));
  await p.goto(`${base}/lab/${page}`, { waitUntil: 'networkidle' });
  await p.evaluate(() => document.querySelectorAll('details').forEach(d => (d.open = true)));
  await p.emulateMedia({ media: 'print' });
  await p.pdf({ path: out, format: 'A4', preferCSSPageSize: true, printBackground: true });
  console.log('print_pdf:', page, '->', out, errs.length ? 'ERRORS ' + JSON.stringify(errs) : '0 page errors');
  await b.close(); if (errs.length) process.exit(1);
})().catch(e => { console.error('print_pdf:', e.message); process.exit(1); });

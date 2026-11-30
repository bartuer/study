// bin/print-bank.cjs -- render lab/problem.html?bank=ID to the same clean A4 PDFs the page's 🖨 print buttons produce
// (owner 2026-11-29T13:25Z step 3) -> lab/bank/ID.pdf (problems only) + lab/bank/ID-ans.pdf (problems + answers and explanations).
// The page links them as "download PDF" for containers where window.print() does nothing (e.g. some in-app webviews).
// usage: node bin/print-bank.cjs ID [BASE_URL=http://127.0.0.1:8088]   (needs playwright-core + its headless chromium)
const { chromium } = require(process.env.PLAYWRIGHT_CORE || 'playwright-core');
const path = require('path');
(async () => {
  const id = process.argv[2] || 'li5', base = process.argv[3] || 'http://127.0.0.1:8088';
  const out = path.join(__dirname, '..', 'lab', 'bank');
  const b = await chromium.launch(process.env.CHROMIUM ? { executablePath: process.env.CHROMIUM } : {});
  const p = await b.newPage();
  await p.goto(`${base}/lab/problem.html?bank=${id}`, { waitUntil: 'networkidle' });
  await p.waitForFunction(() => window.__ready, null, { timeout: 60000 });
  const r = await p.evaluate(() => window.__ready); if (r.error || r.err) throw new Error('page not clean: ' + JSON.stringify(r));
  await p.emulateMedia({ media: 'print' });
  await p.pdf({ path: path.join(out, id + '.pdf'), format: 'A4', preferCSSPageSize: true });
  await p.evaluate(() => document.body.classList.add('withAns'));
  await p.pdf({ path: path.join(out, id + '-ans.pdf'), format: 'A4', preferCSSPageSize: true });
  console.log('print-bank:', id, JSON.stringify(r), '->', out); await b.close();
})().catch(e => { console.error('print-bank:', e.message); process.exit(1); });

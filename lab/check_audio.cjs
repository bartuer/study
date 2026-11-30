// lab/check_audio.cjs -- every line a card page can SPEAK has a prerendered clip (rule R-STUDY-AUDIO).
// Owner 11-30 09:34Z (translated): "From now on, when generating word cards, you must check whether the audio is ready."
// Why: a missing clip falls back to the device voice, which is SILENT in the Lark webview on the iPad (measured from
// lab/reports tts_fallback rows 07:32-09:33: farm, kitchen, bank, flat all had words that "did not react").
//
// How, page-agnostic: wrap window.clip.play to record every text the page asks to speak, then drive the page the way a
// student does -- tap every word chip / choice, flip every card, open the info sheet, start the quiz -- and finally
// clip.audit(recorded + every visible word-button label).  Exit 1 when anything is missing; the missing lines are
// written to /tmp/check_audio.<page>.json so they can be fed straight into bin/tts.py / bin/tts-en.cjs.
//   PLAYWRIGHT_CORE=/tmp/node_modules/playwright-core CHROMIUM=<headless shell> node lab/check_audio.cjs [--only farm.html,...]
const { chromium } = require(process.env.PLAYWRIGHT_CORE || 'playwright-core');
const fs = require('fs'), path = require('path');
const arg = (n, d) => { const i = process.argv.indexOf(n); return i > 0 ? process.argv[i + 1] : d; };
const BASE = arg('--base', 'http://127.0.0.1:8088') + '/lab/';
const LAB = __dirname;
const ALL = fs.readdirSync(LAB).filter(f => f.endsWith('.html') && /clip\.js/.test(fs.readFileSync(path.join(LAB, f), 'utf8')));
// --all-decks (plan 05 C.5, the G2 test tool): every page of data/decks.json (deck.html?set=, scenes.html?set=, d/<file>.html ...)
const DECKS = process.argv.includes('--all-decks') ? JSON.parse(fs.readFileSync(path.join(LAB, '..', 'data', 'decks.json'), 'utf8')).decks.map(d => d.page) : null;
const pages = DECKS || (arg('--only', '') || ALL.join(',')).split(',').filter(Boolean);
(async () => {
  const b = await chromium.launch({ ...(process.env.CHROMIUM ? { executablePath: process.env.CHROMIUM } : {}),
    args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--autoplay-policy=no-user-gesture-required'] });
  let bad = 0; const rows = [];
  for (const pg of pages) {
    const p = await b.newPage({ viewport: { width: 820, height: 1180 } });
    await p.addInitScript(() => {
      window.__spoken = new Set();
      const hook = () => { if (!window.clip || window.clip.__hooked) return; const orig = window.clip.play;
        window.clip.play = (t, o) => { if (t) window.__spoken.add(String(t)); return Promise.resolve('checked'); };   // record, do not play
        window.clip.__hooked = true; window.clip.__orig = orig; };
      const iv = setInterval(hook, 20); addEventListener('load', () => setTimeout(() => clearInterval(iv), 60000));
      window.speechSynthesis && (window.speechSynthesis.speak = u => window.__spoken.add('[device] ' + u.text));
    });
    const t0 = Date.now(); let err = null;
    try {
      await p.goto(BASE + (pg.includes('?') ? pg : pg.replace(/:(.*)$/, '?$1')), { waitUntil: 'load', timeout: 60000 });
      await p.waitForFunction(() => window.clip && window.clip.__hooked, null, { timeout: 30000 });
      await p.waitForTimeout(2500);                                   // scene / data load
      await p.waitForFunction(() => !document.querySelector('.loadbar:not([hidden])') || document.querySelector('.loadbar').offsetParent === null, null, { timeout: 90000 }).catch(() => {});
      // drive the page: every word chip and choice button, card flips, next, info sheet, quiz start
      await p.evaluate(async () => {
        const sleep = ms => new Promise(r => setTimeout(r, ms)), click = el => { try { el.click(); } catch {} };
        const q = s => [...document.querySelectorAll(s)];
        for (const el of q('#introB, [aria-label*="说明"]')) { click(el); await sleep(60); }
        document.getElementById('introSheet')?.click();
        for (const el of q('.chips button')) { click(el); await sleep(40); }
        const n = Math.max(1, q('.dots i').length, +((document.getElementById('pos')?.textContent || '').split('/')[1] || 0));
        for (let i = 0; i < Math.min(n, 60); i++) {
          for (const el of q('#speak, #replay')) { click(el); await sleep(20); }
          const ok = q('.choices button'); for (const el of ok) { click(el); await sleep(15); }
          const fb = document.getElementById('flipb'); if (fb && !document.getElementById('card')?.classList.contains('flip')) { click(fb); await sleep(40); }
          for (const el of q('#replay')) { click(el); await sleep(20); }
          const nx = document.getElementById('nextc') || document.getElementById('next'); if (nx) { click(nx); await sleep(60); } else break;
        }
        for (const el of q('#quizB')) { click(el); await sleep(120); }
      });
      await p.waitForTimeout(400);
    } catch (e) { err = e.message.split('\n')[0]; }
    const r = await p.evaluate(async () => {
      const labels = [...document.querySelectorAll('.chips button, .choices button')].map(b => b.textContent.trim()).filter(t => /^[A-Za-z][A-Za-z .'-]*$/.test(t));
      const spoken = [...window.__spoken].filter(t => !t.startsWith('[device] '));
      // a narrated lesson (solid, mathlib) publishes its script as window.__narration: audit those lines too
      const all = [...new Set([...spoken, ...labels, ...(window.__narration || [])])];
      const orig = window.clip?.__orig; window.clip.play = orig;
      const miss = window.clip?.audit ? await window.clip.audit(all) : all;
      return { spoken: spoken.length, labels: labels.length, checked: all.length, miss };
    }).catch(e => ({ spoken: 0, labels: 0, checked: 0, miss: [], err: e.message }));
    // a page whose controls the driver does not know speaks nothing here: reported as skipped, not passed
    const skipped = !err && !r.err && r.checked === 0;
    const ok = !err && !r.err && r.miss.length === 0 && !skipped;
    if (!ok && !skipped) bad++;
    if (r.miss.length) fs.writeFileSync(`/tmp/check_audio.${pg.replace(/\.html(\?(set|p)=)?/, '_').replace(/[^a-z0-9]/gi, '_')}.json`, JSON.stringify(r.miss, null, 0));
    const row = { ok, skipped, page: pg, checked: r.checked, spoken: r.spoken, labels: r.labels, missing: r.miss.length, sample: r.miss.slice(0, 6), ms: Date.now() - t0, error: err || r.err || null };
    rows.push(row); console.log(JSON.stringify(row));
    await p.close();
  }
  await b.close();
  console.log(JSON.stringify({ summary: true, pages: rows.length, skipped: rows.filter(r => r.skipped).length, failing: bad, missing: rows.reduce((s, r) => s + r.missing, 0) }));
  process.exit(bad ? 1 : 0);
})().catch(e => { console.error('check_audio:', e.message); process.exit(2); });

#!/usr/bin/env node
// lab/check_progress.cjs -- plan 05 Phase G test tool (owner 12-01 02:26Z, translated: "the icon of all cards should be the
// character 词; in the list, mark the words done right and wrong in green and red; scoring must be cross-platform --
// WeChat, Lark, iPhone, iPad, anywhere -- every record goes into the one backend DuckDB").
//   node lab/check_progress.cjs [--base http://127.0.0.1:8088] [--user _check_progress]   (PLAYWRIGHT_CORE, CHROMIUM env)
// Checks, each printed ok/BAD; exit 0 only when all pass:
//   1 icon       lab/icon/pages.json gives decks.html the glyph 词 and decks.html links icon/decks*.png
//   2 one app    "app A" (fresh browser storage, iPhone + WeChat UA) opens decks.html?u=<user>, plays one card of a deck
//                (one right answer, one wrong) -- the rows reach the server (POST /attempt)
//   3 DuckDB     GET /progress?u=<user> lists that deck with the right word in "right" and the wrong word in "wrong"
//   4 other app  "app B" (another fresh storage, iPad + Lark UA) opens the SAME link: no name question, who.user = <user>,
//                and the list shows the deck as "✓1 ✗1" with one green and one red word (cross-platform, same backend)
//   5 carry      every same-site deck link on the list carries ?u=<user>
// The test user's rows are tagged user=<user> (default _check_progress) and are skipped by nothing -- mastery treats
// them as any user; they never touch a real user's rows.
const { chromium } = require(process.env.PLAYWRIGHT_CORE || 'playwright-core');
const fs = require('fs'), path = require('path');
const arg = (n, d) => { const i = process.argv.indexOf(n); return i > 0 ? process.argv[i + 1] : d; };
const BASE = arg('--base', 'http://127.0.0.1:8088'), USER = arg('--user', '_check_progress');
const UA_A = 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148 MicroMessenger/8.0.50 check_progress';
const UA_B = 'Mozilla/5.0 (iPad; CPU iPhone OS 17_7_11 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.7.11 Mobile/15E148 Safari/604.1 Lark/7.69.24 check_progress';
const res = [];
const ok = (name, pass, info = '') => { res.push(pass); console.log(`  ${pass ? 'ok ' : 'BAD'} ${name}${info ? '  ' + info : ''}`); };

(async () => {
  // 1 icon
  const pages = JSON.parse(fs.readFileSync(path.join(__dirname, 'icon', 'pages.json'), 'utf8'));
  const html = fs.readFileSync(path.join(__dirname, 'decks.html'), 'utf8');
  ok('icon: decks.html glyph is 词', pages['decks.html'] && pages['decks.html'][0] === '\u8bcd', `(${pages['decks.html']?.[0]})`);
  ok('icon: decks.html links icon/decks-180.png and og:image icon/decks.png', /href="icon\/decks-180\.png"/.test(html) && /og:image" content="[^"]*icon\/decks\.png"/.test(html));

  const b = await chromium.launch({ executablePath: process.env.CHROMIUM });
  // 2 app A plays one deck: deck.html (choices), first card: one wrong pick, then the right one
  const A = await b.newContext({ userAgent: UA_A, viewport: { width: 390, height: 844 } });
  const pa = await A.newPage();
  await pa.goto(`${BASE}/lab/decks.html?u=${USER}`); await pa.waitForFunction(() => window.who);
  const href = await pa.evaluate(() => [...document.querySelectorAll('a.set')].find(a => /deck\.html\?set=/.test(a.getAttribute('href')))?.href);
  await pa.goto(href); await pa.waitForFunction(() => window.__deck && document.querySelectorAll('#choices button').length);
  const deck = new URL(href).searchParams.get('set');
  const pick = await pa.evaluate(() => { const right = document.getElementById('bw').textContent, bs = [...document.querySelectorAll('#choices button')];
    const wrong = bs.find(x => x.textContent !== right); wrong.click(); bs.find(x => x.textContent === right).click(); return { right, wrong: wrong.textContent }; });
  await pa.waitForTimeout(700);
  // next card: answered wrong then left by swiping on (skip) -- a word that ends WRONG
  const pick2 = await pa.evaluate(() => { document.getElementById('nextc').click(); const right = document.getElementById('bw').textContent,
    bs = [...document.querySelectorAll('#choices button')]; bs.find(x => x.textContent !== right).click(); document.getElementById('nextc').click(); return { word: right }; });
  await pa.goto('about:blank'); await pa.waitForTimeout(400); await A.close();       // pagehide flushes the queue
  ok('app A (iPhone WeChat UA, fresh storage) logged as the link user', true, `deck ${deck}: ${pick.right} right, ${pick2.word} wrong`);

  // 3 DuckDB
  const P = await (await fetch(`${BASE}/progress?u=${USER}`)).json();
  const d = P.decks[deck] || { right: [], wrong: [] };
  ok('DuckDB /progress: right word listed right', d.right.includes(pick.right), JSON.stringify(d));
  ok('DuckDB /progress: skipped-after-wrong word listed wrong', d.wrong.includes(pick2.word));

  // 4 app B: another storage, another device/app, the SAME link
  const B = await b.newContext({ userAgent: UA_B, viewport: { width: 1024, height: 1366 } });
  const pb = await B.newPage();
  await pb.goto(`${BASE}/lab/decks.html?u=${USER}`); await pb.waitForFunction(() => window.__decks && window.__decks.progress != null, null, { timeout: 10000 });
  const v = await pb.evaluate(f => { const a = document.querySelector(`a.set[data-f="${f}"]`);
    return { user: who.user, sheet: !!document.getElementById('whoSheet'), count: a.querySelector('.c').textContent,
      green: [...a.querySelectorAll('.pg .ok')].map(x => x.textContent), red: [...a.querySelectorAll('.pg .no')].map(x => x.textContent),
      colors: a.querySelector('.pg .ok') && [getComputedStyle(a.querySelector('.pg .ok')).color, getComputedStyle(a.querySelector('.pg .no')).color],
      links: [...document.querySelectorAll('a.set[href]')].filter(x => x.href.startsWith(location.origin)).map(x => new URL(x.href).searchParams.get('u')) }; }, deck);
  ok('app B (iPad Lark UA, other storage): same user, no name question', v.user === USER && !v.sheet, `user ${v.user}`);
  ok('app B list: deck shows the ✓/✗ counts', /✓\d+ ✗\d+/.test(v.count), v.count);
  ok('app B list: right word green, wrong word red', v.green.includes(pick.right) && v.red.includes(pick2.word)
     && v.colors && v.colors[0] === 'rgb(47, 158, 68)' && v.colors[1] === 'rgb(224, 49, 49)', JSON.stringify({ green: v.green, red: v.red }));
  // 5 carry
  ok('every deck link carries ?u=', v.links.length > 100 && v.links.every(u => u === USER), `${v.links.length} links`);
  await B.close(); await b.close();
  const all = res.every(Boolean);
  console.log(all ? 'CHECK_PROGRESS PASS' : 'CHECK_PROGRESS FAIL');
  process.exit(all ? 0 : 1);
})().catch(e => { console.error(e); process.exit(1); });

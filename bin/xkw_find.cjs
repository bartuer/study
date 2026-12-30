// xkw_find -- owner 12-03 23:19Z: "searching is where the time goes; find the exact paper so I only click and pay".
// zxxk itself answers 405 to every fleet box (Aliyun WAF), so search engines are the only window: one headless Bing
// query per missing row of lab/xkw3.html, result titles matched on district + year + round + subject; zxxk.com/soft
// pages become the row's direct link, free mirrors (gaokzx, jingyou, ...) are kept as alternatives.
//   CHROMIUM=... node bin/xkw_find.cjs [--from N --to M] [--refine]   -> lab/xkw3-links.json (merged, re-runnable)
//   --engine so: query so.com (360) instead of cn.bing (bing answered c16 with empty pages 12-04)
//   --rows 18,20 --deep --out F: chosen rows, new query wordings, results merged into F (shard, then merge)
//   --refine: only rows with no zxxk soft page yet, zxxk-title-worded + site: queries, keeps earlier alt links
const fs = require('fs'), path = require('path');
const {chromium} = require(process.env.PLAYWRIGHT_CORE || '/tmp/node_modules/playwright-core');
// --page xkw-cydc: another list page (lab/<page>.html), default links file lab/<page>-links.json (owner 12-30 10:51Z: update the
// whole 60-paper cy/dc page at once, not link by link)
const PGI = process.argv.indexOf('--page'), PAGE = PGI > 0 ? process.argv[PGI + 1] : 'xkw3';
const LAB = path.join(__dirname, '..', 'lab'), OUTI = process.argv.indexOf('--out'), OUT = OUTI > 0 ? process.argv[OUTI + 1] : path.join(LAB, PAGE + '-links.json');
const html = fs.readFileSync(path.join(LAB, PAGE + '.html'), 'utf8');
const i = html.indexOf('const ROWS=') + 'const ROWS='.length;
let depth = 0, j = i; for (; j < html.length; j++) { if (html[j] === '[') depth++; if (html[j] === ']' && --depth === 0) break; }
const ROWS = JSON.parse(html.slice(i, j + 1));
const arg = k => { const x = process.argv.indexOf(k); return x > 0 ? +process.argv[x + 1] : null; };
const FROM = arg('--from') || 1, TO = arg('--to') || 1e9;
// --rows 18,20,21: only these rows; --deep: new wordings (year-first, 第一次模拟, 学年度, per-subject lizong) beyond --refine
const RI = process.argv.indexOf('--rows'), ONLY = RI > 0 ? new Set(process.argv[RI + 1].split(',').map(Number)) : null;
const DEEP = process.argv.includes('--deep');
const SUBJ = ['语文', '数学', '英语', '物理', '化学', '生物'];
const FREE = /wenku\.so\.com\/d\/|gaokzx\.com|jingyou|zhongkaozx|bjeea|koolearn|xdf\.cn|eol\.cn|gaokao\.com/;
function want(r) {
  const y = +r.year, subs = (r.subj.match(/语文|数学|英语|物理|化学|生物/g) || []), lz = /理综/.test(r.subj);
  return {y, subs, lz, dist: r.dist + '区'};
}
// title test -> 0 reject, else score
function score(t, r) {
  const w = want(r); if (!t.includes(r.dist)) return 0;
  if (/反馈|变式|汇编|专题|分类|汇总|合集|三年|两年|五年|近\d年|年高考|初[一二三]|高[一二]/.test(t)) return 0;
  const yy = t.match(/20\d\d/g) || []; const ys = new Set(yy.map(Number));
  let ok;
  if (r.rnd === '期末') ok = /上学期|第一学期|期末/.test(t) && !/下学期|第二学期/.test(t) &&
      (ys.has(w.y) && (ys.has(w.y - 1) || /届/.test(t) || ys.size === 1));
  else if (r.rnd === '一模') ok = /一模|第一次模拟|期中练习|统一测试\s*[（(]?一|4月/.test(t) && !/二模|第二次/.test(t) && ys.has(w.y);
  else ok = /二模|第二次模拟|期末练习|5月/.test(t) && !/一模|第一次|上学期|第一学期/.test(t) && ys.has(w.y);
  if (!ok) return 0;
  if (w.lz) { const named = SUBJ.filter(s => t.includes(s));
    if (!/理综|理科综合/.test(t) && !w.subs.some(s => t.includes(s))) return 0;
    if (named.length && !named.some(s => w.subs.includes(s))) return 0; }
  else if (!w.subs.some(s => t.includes(s))) return 0;
  else if (SUBJ.filter(s => !w.subs.includes(s)).some(s => t.includes(s))) return 0;
  return 1 + (/精品解析/.test(t) ? 2 : 0) + (/解析/.test(t) ? 1 : 0);
}
function queries(r) {
  const w = want(r), s = w.lz ? '理综' + (w.subs.length === 1 ? w.subs[0] : '') : w.subs.join('');
  const qm = r.rnd === '期末' ? `${w.y - 1}-${w.y}学年高三上学期期末` : `${w.y}届高三${r.rnd}`;
  const base = [`学科网 精品解析 北京市${w.dist}${qm}${s}试题`, `zxxk 北京市${w.dist}${qm} ${s}`];
  if (DEEP) {   // owner 12-05 01:47Z 'crawl the rest again for more direct download links' (translated)
    const subs = w.lz ? w.subs : [w.subs.join('')], d = '北京市' + w.dist, out = [];
    for (const z of subs) {
      if (r.rnd === '期末') out.push(`${d}${w.y}届高三上学期期末考试${z}试题`, `${d}${w.y - 1}-${w.y}学年度第一学期期末 高三${z}`, `${w.y}北京${r.dist}高三期末${z} 学科网`);
      else if (r.rnd === '一模') out.push(`${d}${w.y}届高三下学期第一次模拟考试${z}`, `${d}${w.y}届高三第一次模拟${w.lz ? '理综' : ''}${z}`, `${w.y}北京${r.dist}高三一模${z} 学科网`, `${d}${w.y}届高三4月统一练习${z}`);
      else out.push(`${d}${w.y}届高三第二次模拟${z}`, `${w.y}北京${r.dist}高三二模${z} 学科网`);
    }
    return out;
  }
  if (!REFINE) return base;
  // owner 12-04 01:02Z 'the new download list must have direct links' (translated): rows with no zxxk soft page get
  // site-restricted variants in zxxk's own title wording (yimo = second-semester midterm / April, qimo = first-semester final, lizong split by subject)
  const subj = w.lz ? (w.subs.length === 1 ? w.subs[0] : '理综') : w.subs.join('');
  const alt = r.rnd === '期末' ? [`${w.y - 1}-${w.y}学年第一学期期末 高三${subj}`, `${w.y}届高三上学期期末${subj}`]
            : r.rnd === '一模' ? [`${w.y - 1}-${w.y}学年第二学期期中练习 高三${subj}`, `${w.y}届高三4月一模${subj}`, `${w.y}届高三一模${subj}`]
            : [`${w.y}届高三二模${subj}`, `${w.y - 1}-${w.y}学年第二学期期末练习 高三${subj}`];
  return [...alt.map(a => `site:zxxk.com/soft 北京市${w.dist} ${a}`), ...alt.map(a => `精品解析 北京市${w.dist}${a}`)];
}
const REFINE = process.argv.includes('--refine');
const ENGINE = (process.argv.indexOf('--engine') > 0 ? process.argv[process.argv.indexOf('--engine') + 1] : 'bing');
(async () => {
  const db = fs.existsSync(OUT) ? JSON.parse(fs.readFileSync(OUT, 'utf8')) : {rows: {}};
  const b = await chromium.launch({executablePath: process.env.CHROMIUM});
  const p = await b.newPage({userAgent: 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36', locale: 'zh-CN'});
  for (const r of ROWS) {
    if (r.n < FROM || r.n > TO || (ONLY && !ONLY.has(r.n))) continue;
    const prev = (db.rows || {})[r.n];
    if (REFINE && prev && prev.soft && prev.soft.length) continue;
    const rec = (REFINE || DEEP) && prev ? {soft: [], alt: prev.alt || [], q: prev.q || []} : {soft: [], alt: [], q: []};
    for (const q of queries(r)) {
      rec.q.push(q);
      for (let k = 0; k < 3; k++) try {
        await p.waitForTimeout(4000 + 4000 * k + Math.random() * 3000);   // MEASURED: back-to-back queries -> ERR_CONNECTION_CLOSED after ~90
        let hits;
        if (ENGINE === 'so') {   // 12-04 16:18Z: cn.bing returns an empty page to c16 now; so.com (360) answers, links are /link?m= redirects
          await p.goto('https://www.so.com/s?q=' + encodeURIComponent(q), {waitUntil: 'domcontentloaded', timeout: 45000});
          await p.waitForTimeout(2500);
          hits = await p.$$eval('h3 a', as => as.map(a => [a.textContent.trim(), a.getAttribute('data-mdurl') || a.href]));
          for (const h of hits) if (/so\.com\/link/.test(h[1])) try {
            const rs = await p.context().request.get(h[1], {maxRedirects: 0, timeout: 15000});
            let loc = rs.headers()['location'] || '';
            if (!loc) { const m = (await rs.text()).match(/URL='([^']+)'|location\.replace\("([^"]+)"\)/); loc = m ? (m[1] || m[2]) : ''; }
            if (loc) h[1] = loc;
          } catch (e) { /* keep the redirect */ }
        } else {
          await p.goto('https://cn.bing.com/search?q=' + encodeURIComponent(q), {waitUntil: 'domcontentloaded', timeout: 45000});
          await p.waitForTimeout(2500);
          hits = await p.$$eval('#b_results h2 a', as => as.map(a => [a.textContent.trim(), a.href]));
        }
        for (const [t, u] of hits) {
          const sc = score(t, r); if (!sc) continue;
          const m = u.match(/zxxk\.com\/soft\/(\d+)/);
          if (m) { const url = 'https://www.zxxk.com/soft/' + m[1] + '.html'; if (!rec.soft.some(x => x.u === url)) rec.soft.push({t, u: url, s: sc}); }
          else if (FREE.test(u) && !rec.alt.some(x => x.u === u)) rec.alt.push({t, u, s: sc});
        }
        delete rec.err; break;
      } catch (e) { rec.err = String(e).slice(0, 120); await p.waitForTimeout(30000); }
      if (rec.soft.length) break;
    }
    rec.soft.sort((a, b) => b.s - a.s); rec.alt.sort((a, b) => b.s - a.s);
    db.rows[r.n] = {...rec, key: r.subj + '|' + r.dist + '|' + r.rnd + '|' + r.year, ts: new Date().toISOString()};
    console.log(r.n, r.subj, r.dist, r.rnd, r.year, 'soft', rec.soft.length, rec.soft[0] ? rec.soft[0].t : '-', '| alt', rec.alt.length);
    fs.writeFileSync(OUT, JSON.stringify(db, null, 0));
  }
  await b.close();
})();

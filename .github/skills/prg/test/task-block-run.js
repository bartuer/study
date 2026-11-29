// plan 126 E5a (ask-write-126e5.test.sh): run the OA writer's taskBlockJs + finalArtifactJs(answer) against a tiny fake
// Office.js workbook: lay out out.task.sections, lay out again (idempotent), final check on the empty sections, fill
// one figure under each section, final check again.  usage: node task-block-run.js WRITER ANSWER.json -> JSON
const [W, AJ] = process.argv.slice(2);
const m = require(W), ans = JSON.parse(require('fs').readFileSync(AJ, 'utf8'));
const A1 = (a) => { const x = /^([A-Z]+)(\d+)$/.exec(a); let c = 0; for (const ch of x[1]) c = c * 26 + ch.charCodeAt(0) - 64; return [Number(x[2]) - 1, c - 1]; };
const items = [], out = [];
const sheet = (name, values) => { const s = { name, visibility: 'Visible', _v: values, load() {}, pivotTables: { getCount: () => ({ value: 0 }) }, activate() {},
  getUsedRangeOrNullObject() { const V = s._v.filter(Boolean); if (!V.length || !s._v.some((r) => r && r.some((v) => v !== '' && v != null))) return { isNullObject: true, load() {} };
    const w = Math.max(...s._v.map((r) => (r || []).length)), vv = s._v.map((r) => { const x = (r || []).slice(); while (x.length < w) x.push(''); return x; });
    return { isNullObject: false, load() {}, values: vv, formulas: vv, numberFormat: vv.map((r) => r.map(() => 'General')), rowIndex: 0, columnIndex: 0, rowCount: vv.length, columnCount: w }; },
  getRange(a) { const format = { font: { load() {} }, fill: {}, load() {}, autofitColumns() {} }; if (!a || a.includes(':')) return { format, load() {}, conditionalFormats: { getCount: () => ({ value: 0 }) } };
    const [i, j] = A1(a); return { format, load() {}, set numberFormat(_) {}, set values(v) { while (s._v.length <= i) s._v.push([]); s._v[i] = s._v[i] || []; while (s._v[i].length <= j) s._v[i].push(''); s._v[i][j] = v[0][0]; } }; } };
  items.push(s); return s; };
sheet('Source 1', [['Year', 2025], ['Revenue', 100]]);
const ctx = { workbook: { worksheets: { items, load() {}, add: (n) => sheet(n, []) } }, sync: async () => {} };
const run = async (js) => { const n = out.length; const AF = Object.getPrototypeOf(async function () {}).constructor;
  await new AF('Excel', 'console', js)({ run: async (f) => f(ctx) }, { log: (x) => out.push(JSON.parse(x)) }); return out.slice(n); };
(async () => {
  const tj = m.taskBlockJs(ans);
  const t1 = tj && (await run(tj)).find((o) => o.task), t2 = tj && (await run(tj)).find((o) => o.task);
  const f1 = (await run(m.finalArtifactJs(ans))).find((o) => o.final);
  const s = items.find((x) => x.name === ans.out.sheet);
  if (s) for (const sec of ans.out.task.sections) { const i = s._v.findIndex((r) => r && r.some((v) => v === sec)); const j = s._v[i].indexOf(sec); s._v.splice(i + 1, 0, Array(j).fill('').concat(['v', 1])); }
  const f2 = (await run(m.finalArtifactJs(ans))).find((o) => o.final);
  console.log(JSON.stringify({ tj: !!tj, t1: t1 && t1.task, t2: t2 && t2.task, f1: f1 && f1.final, f2: f2 && f2.final, sheet: s ? s._v : null }));
})().catch((e) => { console.log(JSON.stringify({ error: String(e && e.stack || e) })); process.exit(1); });

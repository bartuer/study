// plan 124 H (S9 of af03-out-spec.test.sh): run the OA writer's finalArtifactJs(answer) against a fake Office.js
// workbook built from a measured c2 final (fixtures/124h/<case>.json: the asked sheet's used range / numFmt / bold,
// every sheet's visibility + pivot + cf counts), then score the repaired workbook in rule03 terms:
//   vis   = asked sheet Visible        piv = a sheet with a PivotTable is Visible
//   nf    = share of numeric cells on the asked sheet with a non-General numFmt (rule03 numfmt passes at >= 0.5)
//   bold  = header bold               cf  = the asked sheet carries >= 1 conditional format
// usage: node final-artifact-run.js WRITER FIXTURE [--before]  -> {final, before:{...}, after:{...}}
const [W, FX] = process.argv.slice(2);
const m = require(W); const fx = JSON.parse(require('fs').readFileSync(FX, 'utf8'));
const S = fx.sheets.map((s) => ({ ...s, nf: s.nf.map((r) => r.slice()) }));
const score = () => {
  const s = S.find((x) => x.name.trim().toLowerCase() === fx.out.sheet.toLowerCase());
  let n = 0, f = 0; if (s) s.values.forEach((r, i) => r.forEach((v, j) => { if (typeof v === 'number') { n++; if (s.nf[i][j] && s.nf[i][j] !== 'General') f++; } }));
  return { vis: !!s && s.visibility === 'Visible', piv: S.some((x) => x.pivots > 0 && x.visibility === 'Visible'),
    nf: n ? +(f / n).toFixed(2) : 0, bold: !!s && !!s.bold, cf: !!s && s.cf > 0 };
};
const items = S.map((s) => {
  const sh = { name: s.name, load() {} };
  Object.defineProperty(sh, 'visibility', { get: () => s.visibility, set: (v) => { s.visibility = v; } });
  sh.pivotTables = { getCount: () => ({ get value() { return s.pivots; } }) };
  sh.getUsedRangeOrNullObject = () => {
    const u = { isNullObject: !s.values.length, values: s.values, rowIndex: 0, columnIndex: 0, rowCount: s.values.length, columnCount: (s.values[0] || []).length, load() {} };
    Object.defineProperty(u, 'numberFormat', { get: () => s.nf, set: (v) => { s.nf = v.map((r) => r.slice()); } });
    return u;
  };
  sh.getRange = (a) => ({ load() {},
    conditionalFormats: { getCount: () => ({ get value() { return s.cf; } }), add: () => { s.cf++; return { colorScale: {} }; } },
    format: { font: { get bold() { return s.bold; }, set bold(v) { if (a) s.bold = v; } } } });
  return sh;
});
const Excel = { run: async (f) => f({ workbook: { worksheets: { items, load() {} } }, sync: async () => {} }) };
let line = ''; const before = score();
const js = m.finalArtifactJs({ out: fx.out });
const AF = Object.getPrototypeOf(async function () {}).constructor;
(js ? new AF('Excel', 'console', 'return ' + js)(Excel, { log: (x) => { line = x; } }) : Promise.resolve()).then(() => {
  console.log(JSON.stringify({ case: fx.case, final: line ? JSON.parse(line).final : null, before, after: score() }));
});

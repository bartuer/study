#!/usr/bin/env node
// 87 C.4: whereJs handles TRIM/UPPER/LOWER/CAST (7371 shape) and every translated WHERE selects the same rows as sqlite.
// Model-free.  Run: node .github/skills/prg/test/ask-js.test.js
'use strict';
const { execFileSync } = require('child_process');
const { whereJs } = require('../ask-js.js');
const hdr = ['id', 'region', 'Unit', 'amt', 'ts'];
const rows = [[1, ' North ', 'kw', '12.5', '2024-01-01'], [2, 'south', 'KW', '99,990', null], [3, 'East', 'mw', '7', '2024-02-03'],
  [4, null, 'Kw ', '0', '2024-03-04'], [5, 'NORTH', 'kw', 'x', '2023-12-31']];
const sq = (v) => (v == null ? 'NULL' : typeof v === 'number' ? v : `'${String(v).replace(/'/g, "''")}'`);
const ddl = `CREATE TABLE t(${hdr.map((h) => `"${h}"`).join(',')});` + rows.map((r) => `INSERT INTO t VALUES(${r.map(sq).join(',')});`).join('');
const cases = [
  `TRIM(t."region") = 'North'`,
  `UPPER(TRIM(t."Unit")) = 'KW'`,
  `LOWER(t.region) IN ('north','south')`,
  `CAST(t."amt" AS REAL) > 10`,
  `CAST(t."amt" AS INTEGER) = 0 AND t."id" > 3`,
  `CAST(t."id" AS TEXT) = '3'`,
  `TRIM(t."region") IS NOT NULL AND NOT t."id" = 1`,
  `t."ts" LIKE '2024-%'`,
];
let pass = 0, fail = 0;
const ok = (n, c) => { if (c) pass++; else { fail++; console.log('FAIL', n); } };
for (const w of cases) {
  const js = whereJs(w, hdr);
  if (js == null) { ok(`${w}: whereJs null`, false); continue; }
  const f = new Function('x', `return ${js}`);
  const got = rows.filter((x) => f(x)).map((x) => x[0]).join(',');
  const want = execFileSync('sqlite3', [':memory:', `${ddl} SELECT id FROM t WHERE ${w.replace(/\bt\./g, '')} ORDER BY id;`]).toString().trim().split('\n').filter(Boolean).join(',');
  ok(`${w}: js [${got}] vs sqlite [${want}]`, got === want);
}
ok('unknown fn -> null', whereJs(`SUBSTR(t.region,1,2) = 'No'`, hdr) === null);
ok('CAST AS BLOB -> null', whereJs(`CAST(t.amt AS BLOB) = 1`, hdr) === null);
console.log(`ask-js.test: ${pass} pass, ${fail} fail`);
process.exit(fail ? 1 : 0);

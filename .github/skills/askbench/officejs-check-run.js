#!/usr/bin/env node
// officejs-check-run.js CHECK.js MOCK.json -- run an officejs_check string against a
// read-only fake whose sheet holds MOCK.json's grid (l3-grid.js output); prints the result.
'use strict';
const fs = require('fs');
const [chk, mock] = process.argv.slice(2);
if (!chk || !mock) { console.error('usage: officejs-check-run.js CHECK.js MOCK.json'); process.exit(2); }
const m = JSON.parse(fs.readFileSync(mock, 'utf8'));
const ws = { isNullObject: false, getUsedRange: () => ({ formulas: m.grid, load() {} }) };
const context = { workbook: { worksheets: { getItemOrNullObject: (n) => (n === (m.sheet || 'ctxcore') ? ws : { isNullObject: true }) } }, sync: async () => {} };
const Excel = { run: async (fn) => fn(context) };
new Function('Excel', `return (async () => { ${fs.readFileSync(chk, 'utf8')} })();`)(Excel)
  .then((r) => { process.stdout.write(JSON.stringify(r) + '\n'); process.exit(r && r.passed ? 0 : 1); },
        (e) => { process.stdout.write(JSON.stringify({ passed: false, error: String(e) }) + '\n'); process.exit(1); });

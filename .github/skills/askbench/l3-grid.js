#!/usr/bin/env node
// l3-grid.js MOCK W.JS -- run one ctxcore --answer program in OfficeAgent's
// tests/helpers/ctxcore-excel-mock.js and print what landed as ONE JSON line:
// {mock:"PASS"|"FAIL", why[], sheet, at, grid[][]}.  Grading is in grade-l3.py.
'use strict';
const [mockPath, prog] = process.argv.slice(2);
if (!mockPath || !prog) { console.error('usage: l3-grid.js MOCK.js W.js'); process.exit(2); }
const { runAgainstMock, checkAnswerWrite } = require(require('path').resolve(mockPath));
runAgainstMock(require('fs').readFileSync(prog, 'utf8')).then((w) => {
    const why = checkAnswerWrite(w);
    process.stdout.write(JSON.stringify({ mock: why.length ? 'FAIL' : 'PASS', why, sheet: w.sheet, at: w.at, grid: w.formulas || w.values || [] }) + '\n');
}, (e) => {
    process.stdout.write(JSON.stringify({ mock: 'FAIL', why: [String((e && e.message) || e)], grid: [] }) + '\n');
});

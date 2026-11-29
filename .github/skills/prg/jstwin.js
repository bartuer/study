#!/usr/bin/env node
// 84 J (Protocol v3.1 J1/J2): run one vanilla js twin on input rows.
// stdin {js, input:{name:[[header..],[row..]..]}} -> stdout rows JSON (header first); exit 1 + stderr on error/timeout.
// The twin is `(input) => rows`: no require, no I/O, no globals -- run in a fresh vm context, 5 s timeout.
'use strict';
const vm = require('vm');
let s = '';
process.stdin.on('data', d => (s += d)).on('end', () => {
  try {
    const { js, input } = JSON.parse(s);
    const ctx = vm.createContext({ input: JSON.parse(JSON.stringify(input)) });
    const rows = vm.runInContext(`(${js})(input)`, ctx, { timeout: +(process.env.JSTWIN_TIMEOUT_MS || 5000) });
    if (!Array.isArray(rows) || !rows.every(Array.isArray)) throw new Error('js twin must return a 2D array');
    process.stdout.write(JSON.stringify(rows) + '\n');
  } catch (e) { process.stderr.write(`jstwin: ${e.message}\n`); process.exit(1); }
});

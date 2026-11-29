#!/usr/bin/env node
// 87 D.1: ask-commits.js under PRG_ASK_COMMITS_V3=1 keeps one commit per ref pick (no op{kind:"batch"} unless
// PRG_ASK_COMMIT_REF_MERGE=1) and emits a built answer.shape as the final t_shape commit.
// Model-free (PRG_ASK_JS=0).  Fixture: z1 CIH-07 197207822.BLAaqH answer.json (synthetic twin when absent).
// Run: node .github/skills/prg/test/ask-commits.test.js
'use strict';
const fs = require('fs');
const os = require('os');
const path = require('path');
const crypto = require('crypto');
const { execFileSync } = require('child_process');
const AC = path.join(__dirname, '..', 'ask-commits.js');
const Z1 = process.env.Z1_CIH07 || '/workspace/askbench-eval/h4.debug/z1.onx.r1/S1__CIH-07/prg/CIH-07-1654170882/ask/197207822.BLAaqH/answer.json';
const WBK = 'CIH-07-Inbound-Containers.xlsx';
let pass = 0, fail = 0;
const ok = (n, c, why = '') => { if (c) { pass++; console.log('PASS', n); } else { fail++; console.log('FAIL', n, why); } };

// synthetic: 2 picks on sheets of the open workbook (both ref) + 1 non-workbook pick (value)
const pick = (q, file, sheet, table) => ({ q, file, sheet, table, sql: `SELECT rowid, * FROM "${table}"`, filter: null,
  rows_total: 2, rows_returned: 2, truncated: false, op: { kind: 'rows', table } });
const cell = (q, r, c, col, v) => ({ q, r, c, col, v });
const synth = {
  question: 'x', sql: [pick(0, WBK, 'Audit_Log', 'a'), pick(1, WBK, 'Source_Log', 'b'), pick(2, 'ref.xlsx', 'HS', 'h')],
  cells: [0, 1, 2].flatMap((q) => [1, 2].flatMap((r) => [cell(q, r, 1, 'rowid', r), cell(q, r, 2, 'k', `${q}${r}`)])),
  meta: {},
};
const run = (ans, env) => {
  const d = fs.mkdtempSync(path.join(os.tmpdir(), 'askc-'));
  const f = path.join(d, 'answer.json'); fs.writeFileSync(f, JSON.stringify(ans));
  execFileSync('node', [AC, f, d], { env: { ...process.env, PRG_ASK_COMMITS_V3: '1', PRG_ASK_JS: '0', PRG_ASK_WORKBOOK: WBK, ...env }, stdio: ['ignore', 'pipe', 'pipe'] });
  return { log: JSON.parse(fs.readFileSync(path.join(d, 'commits.json'), 'utf8')), d };
};
const batches = (log) => log.filter((l) => l.op && l.op.kind === 'batch').length;

const fixtures = [['synth', synth]];
if (fs.existsSync(Z1)) fixtures.push(['z1.CIH-07', JSON.parse(fs.readFileSync(Z1, 'utf8'))]);
else console.log('SKIP z1.CIH-07 fixture (absent):', Z1);
for (const [n, ans] of fixtures) {
  const { log } = run(ans, {});
  ok(`${n}.nobatch`, batches(log) === 0, JSON.stringify(log.map((l) => [l.name, l.op.kind])));
  ok(`${n}.refs`, log.filter((l) => l.data === 'ref').length >= 2);
  const m = run(ans, { PRG_ASK_COMMIT_REF_MERGE: '1' }).log;
  ok(`${n}.merge_optin`, batches(m) >= 1, JSON.stringify(m.map((l) => [l.name, l.op.kind])));
}

// 88 W2 (z87 CIH-07 r2): NO PRG_ASK_WORKBOOK -> every pick is data=value; 4 picks over 4 tables must NOT merge into
// one t_rows whose J.4 expression commit is a ref op{kind:"batch"}.  Value merges stay within one table.
const vpick = (q, t) => ({ ...pick(q, 'x.xlsx', `S${q}`, t) });
const vsyn = { question: 'x', sql: [vpick(0, 'a'), vpick(1, 'b'), vpick(2, 'c'), vpick(3, 'a')],
  cells: [0, 1, 2, 3].flatMap((q) => [1, 2].flatMap((r) => [cell(q, r, 1, 'rowid', r), cell(q, r, 2, `k${q}`, `${q}${r}`)])), meta: {} };
const vrun = (ans, env) => run(ans, { PRG_ASK_WORKBOOK: '', ...env }).log;
const vl = vrun(vsyn, {});
ok('value.nobatch', batches(vl) === 0, JSON.stringify(vl.map((l) => [l.name, l.op.kind])));
ok('value.onetable', vl.filter((l) => l.data === 'value').every((l) => l.input.length === 1), JSON.stringify(vl.map((l) => l.input)));
const Z87 = '/workspace/askbench-eval/h4.debug/z87.onx.r2/S1__CIH-07/prg/CIH-07-1654170882/ask/4128968855.x8DwHg/answer.json';
if (fs.existsSync(Z87)) { const zl = vrun(JSON.parse(fs.readFileSync(Z87, 'utf8')), {});
  ok('z87.CIH-07.nobatch', batches(zl) === 0, JSON.stringify(zl.map((l) => [l.name, l.op.kind]))); }
else console.log('SKIP z87.CIH-07 fixture (absent):', Z87);

// t_shape: a built answer.shape is the LAST commit, at its sheet; earlier commits are not the answer
const shaped = { ...synth, shape: { sheet: 'Audit_Log', at: 'A1', layout: 'table', headers: ['K'], rows: [['01'], ['02']], src: [] } };
const { log: sl, d: sd } = run(shaped, {});
const last = sl[sl.length - 1];
ok('shape.last', last.name === 't_shape' && last.step === 'shape' && last.sheet === 'Audit_Log' && last.check.rows === 2, JSON.stringify(last));
ok('shape.file', JSON.parse(fs.readFileSync(path.join(sd, last.answer), 'utf8')).shape.rows.length === 2);
ok('shape.parent', last.parent.length >= 1 && last.parent.every((p) => p < last.seq));
ok('shape.notanswer', sl.slice(0, -1).every((l) => l.sheet !== null));
ok('noshape.last', run(synth, {}).log.every((l) => l.name !== 't_shape'));

// 90 F.1: every log written above validates against schema/commits.schema.json (the ctxcore reader contract,
// fix.archive/90.commits.contract.md), and the reader limits are schema keywords (a js over CHUNK_CHARS is rejected).
const SCHEMA = path.join(__dirname, '..', 'schema', 'commits.schema.json');
const validate = (log) => {
  const r = require('child_process').spawnSync('python3', ['-c', 'import json,sys,jsonschema\nv=jsonschema.Draft202012Validator(json.load(open(sys.argv[1])))\ne=list(v.iter_errors(json.load(sys.stdin)))\nprint("; ".join("%s: %s" % (list(x.absolute_path), x.message[:120]) for x in e[:3]))\nsys.exit(1 if e else 0)', SCHEMA], { input: JSON.stringify(log), encoding: 'utf8' });
  return { ok: r.status === 0, why: (r.stdout || '') + (r.stderr || '') };
};
for (const [n, log] of [['synth', run(synth, {}).log], ['value', vl], ['shape', sl], ['merge', run(synth, { PRG_ASK_COMMIT_REF_MERGE: '1' }).log]]) {
  const v = validate(log); ok(`schema.${n}`, v.ok, v.why);
}
const jsc = sl.map((l) => ({ ...l }));
const k = jsc.findIndex((l) => l.data === 'value');
jsc[k] = { ...jsc[k], js_status: 'ok', js: 'x'.repeat(90001), js_bytes: 90001 };
ok('schema.js_maxLength', !validate(jsc).ok);
ok('schema.op_kind', !validate(sl.map((l, i) => (i === 0 ? { ...l, op: { ...l.op, kind: 'nope' } } : l))).ok);
ok('schema.at', !validate(sl.map((l) => (l.name === 't_shape' ? { ...l, at: 'a0' } : l))).ok);

// bin2md 15 F.2 (lever 2): a ref commit's src_sha never scans rows (no `SELECT *` -- 1M rows streamed ~0.5 GB per
// ask); it is sha256(name, DDL, COUNT, source sha) -- stable across runs, moved by a changed row count or source sha.
const b2m = (() => { try { return execFileSync('sh', ['-c', 'command -v bin2md'], { encoding: 'utf8' }).trim(); } catch (e) { return ''; } })();
const FX = path.join(__dirname, 'fixtures', 'f84.xlsx');
if (b2m && fs.existsSync(FX)) {
  const T = fs.mkdtempSync(path.join(os.tmpdir(), 'askc-src-')); const art = path.join(T, 'art'); const bin = path.join(T, 'bin');
  fs.mkdirSync(art); fs.mkdirSync(bin); fs.copyFileSync(FX, path.join(art, 'f84.xlsx'));
  execFileSync(b2m, ['--corpus', art], { stdio: 'ignore', env: { ...process.env, B2M_SCOPE_SEP: '__' } });
  const lg = path.join(T, 'args.log');
  fs.writeFileSync(path.join(bin, 'bin2md'), `#!/bin/sh\nprintf '%s\\n' "$*" >> '${lg}'\nexec '${b2m}' "$@"\n`, { mode: 0o755 });
  const fp = { ...pick(0, 'f84.xlsx', 'S', 'f84_xlsx_s') };
  const fa = { question: 'x', artifacts_dir: art, sql: [fp], cells: [1, 2].flatMap((r) => [cell(0, r, 1, 'rowid', r), cell(0, r, 2, 'item', `i${r}`)]), meta: {} };
  const env = { PATH: `${bin}:${process.env.PATH}`, PRG_ASK_WORKBOOK: 'f84.xlsx' };
  const refOf = (log) => log.find((l) => l.data === 'ref' && (l.input || []).some((x) => x.table === 'f84_xlsx_s'));
  const r1 = refOf(run(fa, env).log); const r2 = refOf(run(fa, env).log);
  const calls = fs.existsSync(lg) ? fs.readFileSync(lg, 'utf8') : '';
  ok('src.ref', !!r1, 'no ref commit over f84_xlsx_s');
  ok('src.queried', /--query .*sqlite_master/.test(calls), calls.slice(0, 300));
  ok('src.no_select_star', !/SELECT \*/i.test(calls), calls.slice(0, 300));
  ok('src.not_missing', r1 && r1.src_sha !== crypto.createHash('sha256').update(crypto.createHash('sha256').update('missing:f84_xlsx_s').digest('hex')).digest('hex'));
  ok('src.stable', r1 && r2 && r1.src_sha === r2.src_sha && r1.sha === r2.sha);
  execFileSync('sqlite3', [path.join(art, 'case.prg.db'), "INSERT INTO f84_xlsx_s(item) VALUES ('new')"]);
  const r3 = refOf(run(fa, env).log);
  ok('src.count_moves', r3 && r3.src_sha !== r1.src_sha);
  const md = path.join(art, 'f84.xlsx.prg.md'); fs.writeFileSync(md, fs.readFileSync(md, 'utf8').replace(/"sha256":"[0-9a-f]{64}"/, `"sha256":"${'0'.repeat(64)}"`));
  const r4 = refOf(run(fa, env).log);
  ok('src.source_moves', r4 && r4.src_sha !== r3.src_sha);
  ok('src.pattern', r4 && /^[0-9a-f]{64}$/.test(r4.src_sha));
  fs.rmSync(T, { recursive: true, force: true });
} else console.log('SKIP src_sha (no bin2md or f84 fixture)');

console.log(`ask-commits.test: ${pass} pass, ${fail} fail`);
process.exit(fail ? 1 : 0);

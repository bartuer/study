#!/usr/bin/env node
// plan 84 K.2 -- Contract v2 "commits" (84 Contract v2, cluster 457a5e3): prg ask answers in ONE sql first; when the
// final answer.json is over the LLM view (PRG_ASK_COMMIT_LIMIT, default 100000 chars) or 20 MB, this splits it --
// LOSSLESS, never a cut row (D-H1) -- into ordered steps in the ask dir, like a git log:
//   commits.json                      [{seq, step, sql, answer, parent:[seq..], rows, bytes, sha, sheet}]
//   sql.<uuid>.<seq2>_<step>.txt      the exact SQL of the step (replay: bin2md --query <artifacts>/case.prg.db "$(cat ..)")
//   answer.<uuid>.<seq2>_<step>.json  answer.schema + {id:"<uuid>.<seq2>", sql_id, step, seq, parent}
// Split = the plan's own steps (one per answer.sql[] pick: filter | rows | join | group); a step still over the limit
// is cut into keyset pages of the SAME sql (82 Mechanism): page1..pageN, `WHERE p._row BETWEEN lo AND hi` over the
// pick's own _row (rowid), or LIMIT/OFFSET when the pick has no monotone single-table _row (join/agg).
// Every cell keeps its v1 r/c/q, so union(commits cells) == v1 cells.  parent = seqs the step reads ([] = base, from
// the db): a group (agg) step reads the base steps of its table.  The LAST commit is the answer (sheet null = where
// the task asks); earlier commits carry sheet = their step name (placement hint, cj06 2c6ad4).  The v1 answer.json is
// kept (back-compat D5: meta.over_budget/rows_total stay) and gains meta.commits = <path of commits.json>.
// usage: ask-commits.js ANSWER.json ASKDIR   -> writes the layout + rewrites ANSWER.json with meta.commits; prints
//        commits.json path on stdout, or nothing when the answer fits (v1 unchanged, no file written).
'use strict';
const fs = require('fs');
const path = require('path');
const crypto = require('crypto');
const { compactCells, expandGroups } = require('./ask-groups.js');

const LIMIT = Number(process.env.PRG_ASK_COMMIT_LIMIT || 100000);
const MAXB = 20 * 1024 * 1024;
const [file, dir] = process.argv.slice(2);
if (!file || !dir) { process.stderr.write('usage: ask-commits.js ANSWER.json ASKDIR\n'); process.exit(2); }

const raw = fs.readFileSync(file, 'utf8').trim();
const OVER = raw.length > LIMIT || Buffer.byteLength(raw) > MAXB;
// 84 V3.8: under PRG_ASK_COMMITS_V3=1 EVERY committing ask (>= 1 sql pick with cells) goes through the v3 path, not
// only the over-budget ones, so the J.4 expression commits (n_<step>) and their J.2 js twins exist on every ask (dev D5
// r2: V3 hit 6/28 h4.28 asks, js twins 0/0).  A fitting ask is never paged/halved (OVER gates both); v2 (flag off) unchanged.
if (!OVER && process.env.PRG_ASK_COMMITS_V3 !== '1') process.exit(0); // fits: v1 only
const A = JSON.parse(raw);
// 84 L.2: steps are sized on cells + sql + the step envelope (scoped schema); token_stream/uncovered ride only on the last
// commit (trimmed there).  The evidence itself is capped upstream (prg-ask.sh PRG_ASK_EVIDENCE_K) so it no longer forces a split.
const grouped = Array.isArray(A.groups) && !Array.isArray(A.cells);
const cells = grouped ? expandGroups(A) : (A.cells || []);
const sqls = A.sql || [];
// 123 A.2: a cell whose formula reaches outside the carried cells (fo:1, 84 C.2 / 118 A.3 cached value) ships its cached
// v only -- its f lands on ctxcore_work where the referenced source cells do not exist and evaluates to 0 (f77 EBITDA
// 3808 -> 0 live).  A v that is itself formula text (no cached value) keeps its f.  The source formula stays in answer.json (the trace) for the agent to cite.
let foN = 0;
for (const c of cells) if (c.fo && typeof c.f === 'string' && c.v !== null && c.v !== undefined && c.v !== '' && !String(c.v).startsWith('=')) { delete c.f; foN++; }
if (foN) process.stderr.write(`prg-ask 123 A.2: ${foN} cached formula value(s) (fo, refs outside the answer) committed as values\n`);
if (!OVER && !(sqls.length && cells.length)) process.exit(0); // V3.8: nothing to commit (no pick / no cells): v1 only
const uuid = crypto.randomUUID();
// 84 V3.1 (Commits protocol v3, opt-in PRG_ASK_COMMITS_V3=1 until OA 54 V3 consumes it; v2 consumers check sha ==
// sha256(answer file)): EXPRESSION FIRST, FALL BACK TO DATA.  A pick is data=ref when every input (its file + its
// join srcs) is an xlsx sheet of the open workbook (PRG_ASK_WORKBOOK) -> one commit, op{} + input + check, NO rows;
// else data=value (base rows once, landed as Table t_<step>, plus the same op over it).
const V3 = process.env.PRG_ASK_COMMITS_V3 === '1';
const WB = path.basename(process.env.PRG_ASK_WORKBOOK || '');
const inputsOf = (s) => (s.srcs && typeof s.srcs === 'object' && !Array.isArray(s.srcs)
  ? Object.entries(s.srcs).map(([t, x]) => ({ table: t, file: x.file, sheet: x.sheet, at: x.at }))
  : [{ table: s.table, file: s.file, sheet: s.sheet, at: s.at }]);
const isRef = (s) => V3 && WB !== '' && /\.xls[xm]$/i.test(WB) && inputsOf(s).every((x) => x.file === WB && (x.sheet ?? '') !== '');

const stepOf = (s) => (s.kind === 'agg' ? 'group' : s.srcs ? 'join' : s.filter ? 'filter' : 'rows');
const byQ = new Map();
for (const c of cells) { const q = c.q ?? 0; if (!byQ.has(q)) byQ.set(q, []); byQ.get(q).push(c); }

// the envelope every step carries; token_stream/uncovered ride only on the last commit (they are the question's,
// not a step's, and can be big)
// 96 K.4: answer.shape rides ONCE as the final t_shape commit (87 D.1), never in each step's envelope -- 2041 (96k6a):
// a 101 KB shape in every page left room for 1 row/page -> 1998 commits, 208 MB.
const { cells: _c, groups: _g, sql: _s, meta: _m, shape: _sh, ...env } = A;
const shape = (cs) => (grouped ? { groups: compactCells(cs) } : { cells: cs });
// schema.tables (every table of the workbook set, can be 150k+) -> only the step's own tables (+ their join srcs)
const scoped = (sq) => {
  const T = env.schema && Array.isArray(env.schema.tables) ? env.schema.tables : null;
  if (!T) return {};
  const want = new Set(sq.flatMap((s) => [s.table, ...(Array.isArray(s.srcs) ? s.srcs.map((x) => x.table || x) : [])]));
  return { schema: { ...env.schema, tables: T.filter((t) => want.has(t.sqlname)) } };
};
const build = (x, sq, cs, last) => ({
  ...env, ...scoped(sq), ...(last ? {} : { token_stream: [], uncovered: [] }), ...(last && !V3 && A.shape ? { shape: A.shape } : {}), sql: sq, ...shape(cs),
  ...(A.meta ? { meta: { ...A.meta, bytes: JSON.stringify([cs, sq]).length } } : {}),
  id: `${uuid}.${x.seq2}`, sql_id: `sql.${uuid}.${x.seq2}_${x.step}`, step: x.step, seq: x.seq, parent: x.parent });
const size = (o) => JSON.stringify(o).length;

// rows of one pick in output order: [[r, cells..]..]
const rowsOf = (cs) => { const m = new Map(); for (const c of cs) { if (!m.has(c.r)) m.set(c.r, []); m.get(c.r).push(c); } return [...m].sort((a, b) => a[0] - b[0]); };
// rows keyed by pick + row: a merged commit (84 L.1 / V3.7 ref batch) holds several picks whose r restart at 1
const rowsOfQ = (cs) => { const m = new Map(); for (const c of cs) { const k = `${c.q ?? 0}:${c.r}`; if (!m.has(k)) m.set(k, []); m.get(k).push(c); } return [...m]; };
const rowid = (row) => { const c = row[1].find((x) => x.col === 'rowid' && x.c === 1); return c ? Number(c.v) : NaN; };

// plan steps: non-agg picks first (base), agg picks after (read their table's base steps); within, plan order
const order = sqls.map((s, q) => ({ s, q })).sort((a, b) => (a.s.kind === 'agg') - (b.s.kind === 'agg') || a.q - b.q);
const steps = []; // {step, sql, sq, cells, parentQ}
for (const { s, q } of order) {
  const cs = byQ.get(q) || [];
  const sq = [s];
  if (isRef(s)) { steps.push({ step: stepOf(s), sql: s.sql, sq, cells: cs, q, kind: s.kind, ref: true }); continue; }
  const test = build({ seq: 0, seq2: '00', step: stepOf(s), parent: [] }, sq, cs, false);
  const rows0 = rowsOf(cs).length;
  // over budget only via token_stream/uncovered with ONE pick: still >= 2 commits (contract) -> 2 halves
  const half = OVER && size(test) <= LIMIT && sqls.length === 1 && rows0 >= 2 ? Math.ceil(rows0 / 2) : 0;
  if (size(test) <= LIMIT && !half) { steps.push({ step: stepOf(s), sql: s.sql, sq, cells: cs, q, kind: s.kind }); continue; }
  // keyset pages of the same SQL
  const rows = rowsOf(cs);
  const ids = rows.map(rowid);
  const keyset = !s.srcs && s.kind !== 'agg' && ids.every((v, i) => Number.isFinite(v) && (i === 0 || v > ids[i - 1]));
  const page = (i, j, n) => {
    const pc = rows.slice(i, j).flatMap((r) => r[1]);
    const psql = keyset ? `SELECT * FROM (${s.sql}) p WHERE p._row BETWEEN ${ids[i]} AND ${ids[j - 1]}`
      : `SELECT * FROM (${s.sql}) p LIMIT ${j - i} OFFSET ${i}`;
    const psq = [{ ...s, sql: psql, rows_returned: j - i, page: { n, of: null, from: i, rows: j - i } }];
    return { pc, psql, psq, sz: size(build({ seq: 0, seq2: '00', step: `page${n}`, parent: [] }, psq, pc, false)) };
  };
  let i = 0; let n = 0; let prev = 0;
  while (i < rows.length) { // largest j with page(i, j) <= LIMIT (binary search on the real size; >= 1 row/page)
    n++;
    let lo = i + 1; let hi = prev ? Math.min(rows.length, i + 2 * prev) : (half || rows.length); // window: 2x the last page
    while (!(half && !prev) && hi < rows.length && page(i, hi, n).sz <= LIMIT) hi = Math.min(rows.length, i + 2 * (hi - i));
    if (page(i, hi, n).sz > LIMIT) {
      while (lo < hi) { const mid = Math.ceil((lo + hi) / 2); if (page(i, mid, n).sz <= LIMIT) lo = mid; else hi = mid - 1; }
    } else lo = hi;
    const { pc, psql, psq } = page(i, lo, n);
    steps.push({ step: `page${n}`, sql: psql, sq: psq, cells: pc, q, kind: s.kind, table: s.table, pick: stepOf(s) });
    prev = lo - i; i = lo;
  }
  for (const st of steps) if (st.q === q && st.sq[0].page) st.sq[0].page.of = n;
}

// 84 L.1 merge: adjacent small steps of the same class (base | agg; pages stay pages) pack into ONE commit up to LIMIT.
// A merged commit's sql file holds one statement per line (bin2md --query-loop replays it); its answer carries
// every merged pick in sql[] and their cells (each cell keeps its v1 q), step = the shared kind, else "batch".
// 160 picks x 600 B were 160 commits (one per pick, 54.commits-inflation 2061: 163); now ~2.  PRG_ASK_COMMIT_MERGE=0 off.
if (process.env.PRG_ASK_COMMIT_MERGE !== '0') {
  const merged = [];
  // 84 V3.7: data=ref steps (rows already in the open workbook, no answer file) pack too -- ref with ref only, one
  // ref commit with op {kind:"batch"} instead of one per sheet (2081: 18 -> 1).
  // 87 D.1: opt-in PRG_ASK_COMMIT_REF_MERGE=1 -- a ref batch is unrenderable at OA (CIH-07 n_rows op batch -> blank
  // rows 3-4); default each ref pick keeps its own commit (its own op, its own Name).
  const RM = V3 && process.env.PRG_ASK_COMMIT_REF_MERGE === '1';
  const one = (st) => (RM || !st.ref) && !/^page\d+$/.test(st.step) && !/\n/.test(st.sql);
  // 88 W2 (z87 CIH-07 r2): with no PRG_ASK_WORKBOOK every pick is data=value, so D.1 never fired: 4 picks over 4
  // sheets merged into ONE t_rows (15 mixed cols) and the J.4 expression commit over it came out data=ref
  // n_rows op{kind:"batch"} -> blank rows at OA.  V3: a value merge stays within ONE table (one Table, one schema).
  const tabOf = (s) => (s.sq || []).map((x) => x.table).join('|');
  const sameTab = (p, st) => !V3 || RM || st.ref || tabOf(p) === tabOf(st) || p.sq.every((x) => x.table === st.sq[0].table);
  for (const st of steps) {
    const p = merged[merged.length - 1];
    if (p && one(st) && p.mergeable && !p.ref === !st.ref && (p.kind === 'agg') === (st.kind === 'agg') && sameTab(p, st)) {
      const step = p.step === st.step ? p.step : 'batch';
      const sq = [...p.sq, ...st.sq]; const cs = [...p.cells, ...st.cells];
      if (st.ref || size(build({ seq: 0, seq2: '00', step, parent: [] }, sq, cs, false)) <= LIMIT) { // ref: no answer file
        Object.assign(p, { step, sq, cells: cs, sql: `${p.sql}\n${st.sql}`, qs: [...p.qs, st.q] }); continue;
      }
    }
    merged.push({ ...st, qs: [st.q], mergeable: one(st) });
  }
  // contract: an over-budget answer is >= 2 commits -- all steps in one would be a v1 copy: 2 halves (in step order)
  if (OVER && merged.length === 1 && steps.length >= 2) {
    const h = Math.ceil(steps.length / 2); const pack = (xs) => xs.reduce((p, st) => (p ? {
      ...p, step: p.step === st.step ? p.step : 'batch', sq: [...p.sq, ...st.sq], cells: [...p.cells, ...st.cells],
      sql: `${p.sql}\n${st.sql}`, qs: [...p.qs, st.q] } : { ...st, qs: [st.q] }), null);
    steps.splice(0, steps.length, pack(steps.slice(0, h)), pack(steps.slice(h)));
  } else steps.splice(0, steps.length, ...merged);
}
for (const st of steps) if (!st.qs) st.qs = [st.q];

// 84 V3.2/V3.3 entry fields.  name = t_<step> (value: a Table) | n_<step> (ref: a Name), + _<seq> when the step
// repeats.  op = L.7 op{} (ALWAYS); a step that reads earlier commits names them (op.table = parent name, never a seq).
// check = the sqlite result of sql {rows, cols, sha = sha256 of the rows (rowid/_row dropped unless they are all it has) sorted, canonical JSON}.
// src_sha = ref: sha256 of the inputs' identities in case.prg.db (DDL + row count + source file sha, 15 F.2 -- no row
// scan); value: check.sha (the shipped base rows);
// sha = sha256(canonical op + src_sha) (R5 content address);
// a value commit keeps its file hash in answer_sha.
const canon = (v) => (Array.isArray(v) ? `[${v.map(canon).join(',')}]` : v && typeof v === 'object'
  ? `{${Object.keys(v).sort().map((k) => `${JSON.stringify(k)}:${canon(v[k])}`).join(',')}}` : JSON.stringify(v ?? null));
const H = (x) => crypto.createHash('sha256').update(x).digest('hex');
const DB = A.artifacts_dir ? path.join(A.artifacts_dir, 'case.prg.db') : '';
// bin2md 15 F.2 (lever 2): the identity of an input table WITHOUT reading its rows.  Was sha256 of `SELECT *` -- on a
// 1M-row table one ask streamed ~0.5 GB of JSONL through bin2md and node (MEASURED 15.E: the top post-SQL cost).  Now
// sha256(name, DDL, COUNT(*), sha256 of the source file): the source sha is what bin2md wrote into <file>.prg.md's
// header line at build time, and a table's rows are a function of (source bytes, build: DDL incl. spec twins) -- so a
// changed source, column set or row count still moves src_sha.  One cheap query (sqlite_master + COUNT) per table.
let srcFiles = null;
const srcFileSha = (t) => {
  if (!srcFiles) {
    srcFiles = new Map();
    try {
      const sj = JSON.parse(fs.readFileSync(path.join(A.artifacts_dir, 'schema.prg.json'), 'utf8'));
      for (const x of sj.tables || []) if (x.sqlname && x.file && !srcFiles.has(x.sqlname)) srcFiles.set(x.sqlname, x.file);
    } catch (e) { /* no schema: DDL + count only */ }
  }
  const f = srcFiles.get(t);
  if (!f) return '';
  try {
    const fd = fs.openSync(path.join(A.artifacts_dir, `${f}.prg.md`), 'r'); const b = Buffer.alloc(4096);
    const n = fs.readSync(fd, b, 0, b.length, 0); fs.closeSync(fd);
    const m = /"sha256":"([0-9a-f]{64})"/.exec(b.slice(0, n).toString().split('\n')[0]);
    return m ? m[1] : '';
  } catch (e) { return ''; }
};
const srcSha = new Map();
const tableSha = (t) => {
  if (!srcSha.has(t)) {
    const q = t.replace(/"/g, '""'); const l = t.replace(/'/g, "''");
    let out = '';
    try {
      out = require('child_process').execFileSync('bin2md', ['--query', DB,
        `SELECT sql, (SELECT COUNT(*) FROM "${q}") FROM sqlite_master WHERE type IN ('table','view') AND name = '${l}'`],
      { maxBuffer: 1 << 24 }).toString();
    } catch (e) { out = ''; }
    // a table that does not answer (no db, no such table, no rows from sqlite_master) stays `missing:` as before
    srcSha.set(t, H(/"r":2,/.test(out) ? `${t}\n${out}\n${srcFileSha(t)}` : `missing:${t}`));
  }
  return srcSha.get(t);
};
const stepCount = {};
const v3 = (st, seq, parent, ref) => {
  const b = st.pick || st.step; // the pages of one pick land in ONE Table t_<pick step> (82 stream), page{n,of} says where
  const name = `${ref ? 'n' : 't'}_${b}${stepCount[b] > 1 ? `_${firstSeq.get(keyOf(st))}` : ''}`;
  // a parent is a usable input only when it holds the WHOLE input of this op (all its pages land in one Table): not a cite, not truncated,
  // and filtered by nothing or the same WHERE (re-applying it is a no-op).  None -> the op keeps the sqlite table
  // name and the consumer lands the commit's own rows (R6 values: no twin).
  const whole = (l) => l.qs.every((q) => sqls[q].kind !== 'cite' && !sqls[q].truncated
    && st.qs.every((m) => !sqls[q].filter || sqls[q].filter === sqls[m].filter));
  const pnames = [...new Set(parent.map((p) => log[p - 1]).filter(whole).map((l) => l.name))];
  // op.table: the parents' names; a single-pick value commit runs its op over its own landed Table t_<step> (R2)
  const own = !ref && !parent.length && st.qs.length === 1 ? name : null;
  const ops = st.qs.map((q) => { const o = { ...(sqls[q].op || { kind: 'rows', table: sqls[q].table }) };
    if (pnames.length) o.table = pnames.length === 1 ? pnames[0] : pnames; else if (own) o.table = own; return o; });
  const op = ops.length === 1 ? ops[0] : { kind: 'batch', ops };
  const input = [...new Map(st.qs.flatMap((q) => inputsOf(sqls[q])).map((x) => [x.table, x])).values()];
  // rowid/_row are dropped unless they are the whole commit (a cite ships only row ids)
  const key = (c) => c.col === 'rowid' || c.col === '_row';
  const keep = st.cells.every(key) ? () => true : (c) => !key(c);
  const cols = [...new Set(st.cells.filter(keep).map((c) => c.col))];
  const rs = rowsOfQ(st.cells).map(([, cs]) => cs.filter(keep).sort((a, b) => a.c - b.c).map((c) => c.v)).map(canon).sort();
  const check = { rows: rs.length, cols, sha: H(`[${rs.join(',')}]`) };
  // ref: the source is the workbook's input tables; value: the source is the base rows the commit ships
  const src_sha = ref ? H(input.map((x) => tableSha(x.table)).join(',')) : check.sha;
  const page = st.sq[0].page ? { page: { n: st.sq[0].page.n, of: st.sq[0].page.of } } : {};
  return { data: ref ? 'ref' : 'value', name, ...page, op, input, check, src_sha, sha: H(canon(op) + src_sha) };
};

// 84 J.4 (Protocol v3.1 J4, opt-out PRG_ASK_COMMITS_J4=0): data=value is TWO commits.  FIRST the data commit(s) (the
// pick's base rows -> Table t_<step>, pages share it; op = {kind:"rows", table:t_<step>}: land, compute nothing), THEN
// ONE expression commit {data:"ref", name:n_<step>, parent:[data seqs], op = the pick's op over t_<step>, sql, check,
// js, js_status, js_bytes}.  js = the pick's own sql[].js (J.2: the code agent writes it) else a template from op{};
// judged model-free by jstwin.js on exactly the rows the data commits ship (header = check.cols) == check rows.
// Red -> js_status "fail", js dropped (J2); no template / input column missing -> "none".  An agg step that reads
// earlier commits is already an expression over their Table: it keeps its parents (the data commits), unchanged.
const J4 = V3 && process.env.PRG_ASK_COMMITS_J4 !== '0';
const keyOf = (st) => `${st.pick || st.step}#${st.qs.join(',')}`;
if (J4) { // after the last page of each base value family, its expression commit
  const fam = new Map(); steps.forEach((st, k) => { if (!st.ref && st.kind !== 'agg') fam.set(keyOf(st), k); });
  const ex = [];
  steps.forEach((st, k) => { ex.push(st); if (fam.get(keyOf(st)) === k) ex.push({ expr: true, key: keyOf(st), step: st.pick || st.step, qs: st.qs, kind: st.kind, cells: [] }); });
  steps.splice(0, steps.length, ...ex);
}
// SQL WHERE (as L.7 op.where spells it) -> a JS predicate over row x, columns by header index; null = not renderable
// seq + parents + files
for (const k of new Set(steps.filter((st) => !st.expr).map(keyOf))) { const b = k.split('#')[0]; stepCount[b] = (stepCount[b] || 0) + 1; }
const firstSeq = new Map(); steps.forEach((st, k) => { if (!st.expr && !firstSeq.has(keyOf(st))) firstSeq.set(keyOf(st), k + 1); });
// 113/A.13: an agg pick's fx {alias: {fn, m, crit, t, k}} + the staged source picks (sql[].stage_of = the side table,
// landed as Table t_join[_<seq>] on ctxcore_work) -> each agg cell gets f = the Excel twin over the staged rows
// (AVERAGEIFS / COUNTIFS / SUMIFS / MINIFS / MAXIFS keyed on the row's own key cells [@key]); .v keeps the SQL value.
// OA ctxcore-officejs.js writes the f after the Table exists (structured refs).  No staged table -> no f (values).
const stageName = new Map();
steps.forEach((st) => { if (st.expr || st.ref) return; const b = st.pick || st.step;
  for (const q of st.qs) { const t = sqls[q] && sqls[q].stage_of; if (t && !stageName.has(t)) stageName.set(t, `t_${b}${stepCount[b] > 1 ? `_${firstSeq.get(keyOf(st))}` : ''}`); } });
const critLit = (v) => (typeof v === 'number' ? String(v) : `"=${String(v).replace(/[~*?]/g, '~$&').replace(/"/g, '""')}"`);
const fxOf = (x) => {
  const T = stageName.get(x.t); if (!T || !Array.isArray(x.k) || !x.k.length) return null;
  const pairs = [...x.k.map((k) => `${T}[${k}],[@${k}]`), ...(x.crit || []).map(([c, v]) => `${T}[${c}],${critLit(v)}`)].join(',');
  const m = x.m ? `${T}[${x.m}],` : '';
  switch (x.fn) {
    case 'count': return `COUNTIFS(${pairs})`;
    case 'sum': return `SUMIFS(${m}${pairs})`;
    case 'avg': return `IFERROR(AVERAGEIFS(${m}${pairs}),"")`;
    case 'min': return `MINIFS(${m}${pairs})`;
    case 'max': return `MAXIFS(${m}${pairs})`;
    default: return null;
  }
};
let fxN = 0;
if (stageName.size) for (const st of steps) if (st.kind === 'agg' && !st.expr) for (const c of st.cells) {
  const fx = sqls[c.q ?? 0] && sqls[c.q ?? 0].fx; const x = fx && fx[c.col];
  if (x && c.v !== null && c.v !== undefined && c.v !== '' && x.m !== undefined) { const f = fxOf(x); if (f) { c.f = f; fxN++; } }
}
const log = [];
// the question's token_stream/uncovered ride on the last commit that HAS an answer file (an expression commit has none)
let lastData = steps.length - 1;
// 87 D.1: a built answer.shape (ask-shape.js: the asked sheet/headers/rows) is the LAST commit t_shape (v3 only); then
// no data commit is the answer (sheet null), every one keeps its step sheet.
const SHAPE = V3 && A.shape && Array.isArray(A.shape.rows) && A.shape.rows.length ? A.shape : null;
if (J4) { lastData = -1; steps.forEach((st, k) => { if (!st.expr && !st.ref) lastData = k; }); if (lastData < 0) lastData = steps.length - 1; }
steps.forEach((st, k) => {
  const seq = k + 1; const seq2 = String(seq).padStart(2, '0');
  const tabs = new Set(st.qs.map((q) => sqls[q].table));
  const parent = st.expr ? log.filter((l) => l.key === st.key).map((l) => l.seq)
    : st.kind === 'agg' ? log.filter((l) => l.kind !== 'agg' && !l.expr && l.qs.some((q) => tabs.has(sqls[q].table))).map((l) => l.seq) : [];
  const last = k === steps.length - 1 && !SHAPE;
  const x = { seq, seq2, step: st.step, parent };
  const base = `${uuid}.${seq2}_${st.step}`;
  const meta = { qs: st.qs, kind: st.kind, key: keyOf(st) };
  if (st.expr) { // 84 J.4 expression commit over the data commits' Table
    const ds = log.filter((l) => l.key === st.key); const d0 = ds[0];
    const tname = d0.name; const op = d0.xop;
    const paged = ds.some((l) => l.page);
    const sql = paged ? sqls[st.qs[0]].sql : d0.xsql;
    fs.writeFileSync(path.join(dir, `sql.${base}.txt`), `${sql}\n`);
    const cs = ds.flatMap((l) => l.xcells);
    const cols = d0.check.cols; const kc = (c) => cols.includes(c.col === '_row' ? 'rowid' : c.col);
    const rows = rowsOf(cs).map(([, r]) => { const m = new Map(r.filter(kc).map((c) => [c.col === '_row' ? 'rowid' : c.col, c.v])); return cols.map((c) => (m.has(c) ? m.get(c) : null)); });
    st.cells = cs; // J.2 twin(): want = the family's rows, input = the same rows shipped by the data commits
    const rs = rows.map(canon).sort();
    const check = { rows: rows.length, cols, sha: H(`[${rs.join(',')}]`) };
    const src_sha = ds.length === 1 ? d0.src_sha : H(ds.map((l) => l.src_sha).join(','));
    log.push({ seq, step: st.step, sql: `sql.${base}.txt`, parent, rows: rows.length, sheet: last ? null : st.step, ...meta, expr: true,
      data: 'ref', name: `n_${tname.slice(2)}`, op, input: [{ table: tname, file: d0.answer }], check, src_sha, sha: H(canon(op) + src_sha),
    });
    return;
  }
  fs.writeFileSync(path.join(dir, `sql.${base}.txt`), `${st.sql}\n`);
  const rows = new Set(st.cells.map((c) => `${c.q ?? 0}:${c.r}`)).size;
  if (st.ref) { // 84 V3.2: data=ref -> op + input + check, no answer file (the rows are in the open workbook)
    log.push({ seq, step: st.step, sql: `sql.${base}.txt`, parent, rows, sheet: last ? null : st.step, ...meta, ...v3(st, seq, parent, true) });
    return;
  }
  let o = build(x, st.sq, st.cells, k === lastData);
  // the last commit carries the question's token_stream/uncovered; trim them (tail first) to stay <= LIMIT,
  // totals in meta.token_stream_total / meta.uncovered_total (steps were sized without them)
  if (k === lastData && size(o) > LIMIT) {
    const ts = A.token_stream || []; const un = A.uncovered || [];
    o = { ...o, meta: { ...(o.meta || {}), token_stream_total: ts.length, uncovered_total: un.length } };
    o.uncovered = []; o.token_stream = [];
    let lo = 0; let hi = ts.length;
    while (lo < hi) { const mid = Math.ceil((lo + hi) / 2); if (size({ ...o, token_stream: ts.slice(0, mid) }) <= LIMIT) lo = mid; else hi = mid - 1; }
    o.token_stream = ts.slice(0, lo);
    let ul = 0; let uh = un.length;
    while (ul < uh) { const mid = Math.ceil((ul + uh) / 2); if (size({ ...o, uncovered: un.slice(0, mid) }) <= LIMIT) ul = mid; else uh = mid - 1; }
    o.uncovered = un.slice(0, ul);
  }
  const body = `${JSON.stringify(o)}\n`;
  fs.writeFileSync(path.join(dir, `answer.${base}.json`), body);
  log.push({ seq, step: st.step, sql: `sql.${base}.txt`, answer: `answer.${base}.json`, parent,
    rows: new Set(st.cells.map((c) => `${c.q ?? 0}:${c.r}`)).size, bytes: body.length - 1,
    sha: crypto.createHash('sha256').update(body).digest('hex'), sheet: last ? null : st.step, ...meta });
  if (V3) {
    const l = log[log.length - 1]; l.answer_sha = l.sha; Object.assign(l, v3(st, seq, parent, false));
    if (J4 && st.kind !== 'agg') { // the data commit lands rows only; its op moves to the expression commit
      Object.assign(l, { xop: l.op, xsql: st.sql, xcells: st.cells, op: { kind: 'rows', table: l.name } });
      l.sha = H(canon(l.op) + l.src_sha);
    }
  }
});
// 84 J.2/J.3 (Protocol v3.1): a tested vanilla-JS twin per expression commit -> {js, js_status, js_bytes} (ask-js.js)
const J = V3 ? require('./ask-js.js').twin(log, steps, sqls, DB) : null;
if (SHAPE) { // 87 D.1 final t_shape (after the twins: no step behind it): the shaped rows land at shape.sheet/at (null = where the task asks), parent = every data commit
  const seq = log.length + 1; const seq2 = String(seq).padStart(2, '0'); const base = `${uuid}.${seq2}_shape`;
  const cols = SHAPE.headers || []; const rows = SHAPE.rows;
  fs.writeFileSync(path.join(dir, `sql.${base}.txt`), '-- 87 D.1 t_shape: rows built by ask-shape.js over the parent commits (no sql)\n');
  const body = `${JSON.stringify({ id: `${uuid}.${seq2}`, step: 'shape', seq, shape: SHAPE })}\n`;
  fs.writeFileSync(path.join(dir, `answer.${base}.json`), body);
  const rs = rows.map(canon).sort(); const check = { rows: rows.length, cols, sha: H(`[${rs.join(',')}]`) };
  const op = { kind: 'rows', table: 't_shape' };
  log.push({ seq, step: 'shape', sql: `sql.${base}.txt`, answer: `answer.${base}.json`,
    parent: log.filter((l) => !l.expr).map((l) => l.seq), rows: rows.length, bytes: body.length - 1, answer_sha: H(body),
    sheet: SHAPE.sheet || null, at: SHAPE.at || 'A1', layout: SHAPE.layout, data: 'value', name: 't_shape', op, input: [],
    check, src_sha: check.sha, js_status: 'none', sha: H(canon(op) + check.sha) });
}
const out = path.join(dir, 'commits.json');
fs.writeFileSync(out, `${JSON.stringify(log.map(({ qs, kind, key, expr, xop, xsql, xcells, ...l }) => l), null, 1)}\n`);
A.meta = { ...(A.meta || {}), commits: out };
fs.writeFileSync(file, `${JSON.stringify(A)}\n`);
process.stderr.write(`prg-ask commits (84 K): ${raw.length} chars ${OVER ? '>' : '<='} ${LIMIT}${OVER ? '' : ' (V3.8 every ask)'} -> ${log.length} commits, max ${Math.max(0, ...log.map((l) => l.bytes || 0))} chars${V3 ? ` (v3: ${log.filter((l) => l.data === "ref").length} ref)` : ""} -> ${out}\n`);
if (fxN) process.stderr.write(`prg-ask agg twins (113 A.13): ${fxN} cell formula(s) over ${stageName.size} staged source table(s) ${[...stageName.values()].join(',')}\n`);
if (J) process.stderr.write(`prg-ask js twins (84 J): ${J.ok}/${J.twins} ok, ${J.fail} fail, ${J.none} none, by ${J.by}${J.rounds ? ` (${J.rounds} rounds)` : ''}${J.cached ? `, ${J.cached} cached` : ''}, js_bytes median ${J.median} max ${J.max}\n`);
process.stdout.write(`${out}\n`);

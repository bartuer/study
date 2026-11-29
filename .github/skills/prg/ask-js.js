// plan 84 J.2/J.3 (Protocol v3.1 J1-J3): a tested vanilla-JS twin per expression commit, written by ask-commits.js (V3).
//   J.2 producer: the code agent writes js per commit next to its sql+op (ONE batched forced-tool call per ask round);
//       with no model round (PRG_ASK_NO_MODEL=1 / prg-llm exit 3) a per-kind template from op{} is the fallback.
//   judge (model-free): system node runs js via jstwin.js on the commit's input rows; its rows must equal the commit's
//       sqlite rows (check{rows, cols}; multiset, rowid/_row dropped, numbers compared at 12 significant digits).
//   J.3 fix loop: a red commit feeds its first 5 differing rows back to the agent -> rewrite -> rejudge, max 3 rounds;
//       still red -> js_status "fail", js dropped.  Then minimize (comments/whitespace out) and re-judge; the shorter
//       text is kept only when it is still green.  js_bytes = UTF-8 bytes of the shipped js.
//   input = {<op.table name>: [[header..],[row..]..]}: a ref commit's name / a sqlite table -> SELECT * from case.prg.db;
//       a value commit's name -> the base rows those commits ship (a single-pick value commit: its own rows).
//   js_status: ok | fail | none (none = no expression to twin: a cite of row ids, no template + no agent).
//   84 V3.8: a batch commit (op{kind:batch, ops[]}) twins too -- member templates concatenated under the union header.
// env: PRG_ASK_JS=0 off; PRG_ASK_JS_LLM=<cmd> agent command (default prg-llm.sh; set = agent on even with NO_MODEL);
//      PRG_ASK_JS_ROUNDS (3); PRG_ASK_JS_MAX_ROWS (200000 input rows, above -> none).
'use strict';
const fs = require('fs');
const os = require('os');
const path = require('path');
const { spawnSync, execFileSync } = require('child_process');

const HERE = __dirname;
const ROUNDS = Number(process.env.PRG_ASK_JS_ROUNDS || 3);
const MAXR = Number(process.env.PRG_ASK_JS_MAX_ROWS || 200000);
const isKey = (c) => c === 'rowid' || c === '_row';
const NUM = /^-?(0|[1-9]\d*)(\.\d+)?([eE][+-]?\d+)?$/;
const num = (v) => (typeof v === 'string' && NUM.test(v) ? Number(v) : v);
const norm = (v) => (v == null || v === '' ? null : typeof v === 'number' || (typeof v === 'string' && NUM.test(v))
  ? String(+Number(v).toPrecision(12)) : typeof v === 'boolean' ? String(+v) : String(v));
const bytes = (s) => Buffer.byteLength(s);

// ---- rows ------------------------------------------------------------------------------------------------------
const dbCache = new Map();
const dbTable = (db, t) => {
  if (!dbCache.has(t)) {
    let rows = null;
    try {
      const out = execFileSync('bin2md', ['--query', db, `SELECT * FROM "${t.replace(/"/g, '""')}"`], { maxBuffer: 1 << 30 }).toString();
      const h = []; const m = new Map();
      for (const l of out.split('\n')) { if (!l) continue; const c = JSON.parse(l); if (c.r === 1) h[c.c - 1] = c.v; else { if (!m.has(c.r)) m.set(c.r, []); m.get(c.r)[c.c - 1] = num(c.v); } }
      rows = [h, ...[...m].sort((a, b) => a[0] - b[0]).map(([, r]) => h.map((_, j) => (r[j] === undefined ? null : r[j])))];
    } catch (e) { rows = null; }
    dbCache.set(t, rows);
  }
  return dbCache.get(t);
};
// cells of one commit -> [[header], rows..] by column name (rowid/_row dropped unless they are all it has), full width
const cellRows = (cells, drop = true) => {
  const keep = drop && !cells.every((c) => isKey(c.col)) ? (c) => !isKey(c.col) : () => true;
  const cs = cells.filter(keep);
  const cols = []; const byQ = new Map();
  for (const c of cs) {
    if (!cols.includes(c.col)) cols.push(c.col);
    const k = `${c.q ?? 0}:${c.r}`; if (!byQ.has(k)) byQ.set(k, { q: c.q ?? 0, r: c.r, v: {} }); byQ.get(k).v[c.col] = c.v;
  }
  const rs = [...byQ.values()].sort((a, b) => a.q - b.q || a.r - b.r).map((x) => cols.map((c) => (x.v[c] === undefined ? null : num(x.v[c]))));
  return [cols, ...rs];
};
const outName = (c) => (c == null ? '' : c.startsWith('agg:') ? c.slice(4) : c); // null = unresolved provenance col

// ---- judge -----------------------------------------------------------------------------------------------------
// 96 J.9: in-process by default -- the same fresh vm context + JSTWIN_TIMEOUT_MS as jstwin.js and the same JSON round
// trip, without one node spawn per twin (soc-17-2061: 364 twins = 15.1 s of a 85 s ask, 7 asks hit the 600 s case
// timeout).  PRG_ASK_JS_SPAWN=1 = the old child process per twin (a twin that exhausts memory cannot take ask down).
const vm = require('vm');
const runJsIn = (js, input) => {
  try {
    const ctx = vm.createContext({ input: JSON.parse(JSON.stringify(input)) });
    const rows = vm.runInContext(`(${js})(input)`, ctx, { timeout: +(process.env.JSTWIN_TIMEOUT_MS || 5000) });
    if (!Array.isArray(rows) || !rows.every(Array.isArray)) throw new Error('js twin must return a 2D array');
    return { rows: JSON.parse(JSON.stringify(rows)) };
  } catch (e) { return { err: `jstwin: ${e && e.message}`.trim().slice(0, 300) }; }
};
const runJs = (js, input) => {
  if (process.env.PRG_ASK_JS_SPAWN !== '1') return runJsIn(js, input);
  const r = spawnSync(process.execPath, [path.join(HERE, 'jstwin.js')], { input: JSON.stringify({ js, input }), maxBuffer: 1 << 30, timeout: 60000 });
  if (r.status !== 0) return { err: String(r.stderr || r.error || 'jstwin failed').trim().slice(0, 300) };
  try { return { rows: JSON.parse(r.stdout) }; } catch (e) { return { err: 'jstwin: bad JSON' }; }
};
// js rows vs expected [[cols], rows..]: header width == cols, data rows equal as a multiset (normalized)
const judge = (js, input, want) => {
  const got = runJs(js, input);
  if (got.err) return { ok: false, diff: got.err };
  const [h, ...g] = got.rows; const [cols, ...w] = want;
  if (!Array.isArray(h) || h.length !== cols.length) return { ok: false, diff: `header ${JSON.stringify(h)} != ${cols.length} cols ${JSON.stringify(cols.map(outName))}` };
  const k = (r) => JSON.stringify(r.map(norm));
  const m = new Map(); for (const r of w) m.set(k(r), (m.get(k(r)) || 0) + 1);
  const extra = [];
  for (const r of g) { const x = k(r); if (m.get(x)) m.set(x, m.get(x) - 1); else extra.push(x); }
  const miss = []; for (const [x, n] of m) for (let i = 0; i < n; i++) miss.push(x);
  if (!extra.length && !miss.length) return { ok: true };
  return { ok: false, diff: `rows ${g.length} vs expected ${w.length}; expected-not-got ${miss.slice(0, 5).join(' ')} ; got-not-expected ${extra.slice(0, 5).join(' ')}`.slice(0, 2000) };
};

// ---- template fallback (no model round): per-kind js from op{} ---------------------------------------------------
// SQL WHERE (alias-prefixed, quoted idents) -> JS boolean over row x; null when it uses anything not handled.
const whereJs = (w, hdr) => {
  if (w == null || w === '') return '';
  const re = /\s+|'(?:[^']|'')*'|"(?:[^"]|"")*"|[A-Za-z_]\w*\.(?=["A-Za-z_])|<=|>=|<>|!=|==|=|<|>|\(|\)|,|-?\d+(?:\.\d+)?|[A-Za-z_]\w*|\S/g;
  const T = (w.match(re) || []).filter((t) => !/^\s+$/.test(t) && !/^[A-Za-z_]\w*\.$/.test(t));
  let p = 0; const peek = () => T[p]; const up = () => (T[p] || '').toUpperCase();
  const eat = (u) => { if (up() === u) { p++; return true; } return false; };
  const col = (n) => { const i = hdr.findIndex((h) => String(h).toLowerCase() === n.toLowerCase()); if (i < 0) throw 0; return `x[${i}]`; };
  const prim = () => {
    const t = peek(); if (t === undefined) throw 0;
    if (t === '(') { p++; const e = or(); if (!eat(')')) throw 0; return `(${e})`; }
    p++;
    if (t[0] === "'") return JSON.stringify(t.slice(1, -1).replace(/''/g, "'"));
    if (t[0] === '"') return col(t.slice(1, -1).replace(/""/g, '"'));
    if (/^-?\d/.test(t)) return String(Number(t));
    if (/^NULL$/i.test(t)) return 'null';
    // 87 C.4: scalar fns sqlite emits in plan WHEREs (TRIM/UPPER/LOWER/CAST) -> JS, else whereJs null -> no twin
    const F = { TRIM: (e) => `String(${e}??'').trim()`, LTRIM: (e) => `String(${e}??'').trimStart()`, RTRIM: (e) => `String(${e}??'').trimEnd()`,
      UPPER: (e) => `String(${e}??'').toUpperCase()`, LOWER: (e) => `String(${e}??'').toLowerCase()` }[t.toUpperCase()];
    if (F && peek() === '(') { p++; const e = add(); if (!eat(')')) throw 0; return `(${e}==null?null:${F(e)})`; }
    if (/^CAST$/i.test(t) && peek() === '(') {
      p++; const e = add(); if (!eat('AS')) throw 0; const ty = up(); p++; if (!eat(')')) throw 0;
      if (/^(TEXT|VARCHAR|CHAR)$/.test(ty)) return `(${e}==null?null:String(${e}))`;
      if (/^(REAL|NUMERIC|FLOAT|DOUBLE)$/.test(ty)) return `(${e}==null?null:(parseFloat(String(${e}))||0))`;
      if (/^(INTEGER|INT)$/.test(ty)) return `(${e}==null?null:Math.trunc(parseFloat(String(${e}))||0))`;
      throw 0;
    }
    if (/^[A-Za-z_]\w*$/.test(t) && !/^(AND|OR|NOT|IN|BETWEEN|IS|LIKE|AS)$/i.test(t)) return col(t);
    throw 0;
  };
  function add() { return prim(); }
  const list = () => { if (!eat('(')) throw 0; const xs = [prim()]; while (eat(',')) xs.push(prim()); if (!eat(')')) throw 0; return `[${xs.join(',')}]`; };
  const cmp = () => {
    const a = prim(); const neg = eat('NOT');
    if (eat('IN')) return `${neg ? '!' : ''}${list()}.includes(${a})`;
    if (eat('BETWEEN')) { const lo = prim(); if (!eat('AND')) throw 0; const hi = prim(); return `${neg ? '!' : ''}(${a}>=${lo}&&${a}<=${hi})`; }
    if (eat('LIKE')) {
      const t = peek(); if (!t || t[0] !== "'") throw 0; p++;
      const rx = t.slice(1, -1).replace(/''/g, "'").replace(/[.*+?^${}()|[\]\\/]/g, '\\$&').replace(/%/g, '.*').replace(/_/g, '.');
      return `${neg ? '!' : ''}/^${rx}$/i.test(${a})`;
    }
    if (neg) throw 0;
    if (eat('IS')) { const n = eat('NOT'); if (!eat('NULL')) throw 0; return `${a}${n ? '!=' : '=='}null`; }
    const o = { '=': '==', '==': '==', '<>': '!=', '!=': '!=', '<': '<', '<=': '<=', '>': '>', '>=': '>=' }[peek()];
    if (!o) return a; p++;
    return `${a}${o}${prim()}`;
  };
  const not = () => (eat('NOT') ? `!(${not()})` : cmp());
  const and = () => { let e = not(); while (eat('AND')) e = `${e}&&${not()}`; return e; };
  function or() { let e = and(); while (eat('OR')) e = `(${e}||${and()})`; return e; }
  try { const e = or(); return p === T.length ? e : null; } catch (e) { return null; }
};
// SELECT list of an agg pick: [{fn, col, as}] (MIN(t.rowid) AS _row skipped)
const aggsOfSql = (sql) => {
  const m = /^\s*SELECT\s+([\s\S]*?)\s+FROM\s/i.exec(sql || ''); if (!m) return [];
  const out = [];
  for (const it of m[1].split(/,(?![^()]*\))/)) {
    const a = /^\s*(COUNT|SUM|MIN|MAX|AVG|TOTAL)\s*\(\s*(DISTINCT\s+)?(\*|(?:[A-Za-z_]\w*\.)?(?:"((?:[^"]|"")*)"|([A-Za-z_]\w*)))\s*\)\s*(?:AS\s+)?(?:"((?:[^"]|"")*)"|([A-Za-z_]\w*))?\s*$/i.exec(it);
    if (!a) { out.push(null); continue; }
    const col = a[3] === '*' ? '*' : (a[4] ?? a[5]); const as = a[6] ?? a[7] ?? null;
    if (a[2] || isKey(as || '') || col === 'rowid') { if (!isKey(as || '') && col !== 'rowid') out.push(null); continue; }
    out.push({ fn: a[1].toLowerCase() === 'total' ? 'sum' : a[1].toLowerCase(), col, as });
  }
  return out;
};
const acc = (s) => (/^[A-Za-z_$][\w$]*$/.test(s) ? `i.${s}` : `i[${JSON.stringify(s)}]`);
const template = (op, sql, input, cols) => {
  if (!op || typeof op.table !== 'string' || !input[op.table]) return null;
  const hdr = input[op.table][0]; const ix = (c) => hdr.findIndex((h) => String(h).toLowerCase() === String(c).toLowerCase());
  const W = whereJs(op.where, hdr); if (W === null) return null;
  const H = JSON.stringify(cols.map(outName));
  const src = `${acc(op.table)}.slice(1)${W ? `.filter(x=>${W})` : ''}`;
  if (['rows', 'filter', 'sort', 'distinct'].includes(op.kind)) {
    const pj = cols.map(ix); if (pj.some((j) => j < 0)) return null;
    const ord = (op.order || []).filter((o) => !isKey(o.col)).map((o) => ({ j: ix(o.col), d: /desc/i.test(o.dir || '') ? -1 : 1 }));
    if (ord.some((o) => o.j < 0)) return null;
    const so = ord.length ? `.sort((a,b)=>${ord.map((o) => `(a[${o.j}]<b[${o.j}]?${-o.d}:a[${o.j}]>b[${o.j}]?${o.d}:0)`).join('||')})` : '';
    const lim = Number.isInteger(op.limit) ? `.slice(0,${op.limit})` : '';
    const id = pj.length === hdr.length && pj.every((j, k) => j === k);
    const map = id ? '' : `.map(x=>[${pj.map((j) => `x[${j}]`).join(',')}])`;
    if (op.kind === 'distinct') return `i=>{const s=new Set;return[${H},...${src}${so}${map}.filter(r=>{const k=JSON.stringify(r);return!s.has(k)&&s.add(k)})${lim}]}`;
    return `i=>[${H},...${src}${so}${lim}${map}]`;
  }
  if (op.kind === 'group') {
    const keys = (op.keys || []).map(ix); if (keys.some((j) => j < 0)) return null;
    let aggs = Array.isArray(op.aggs) && op.aggs.length ? op.aggs.map((a) => ({ fn: String(a.fn).toLowerCase(), col: a.col, as: a.as })) : aggsOfSql(sql);
    if (aggs.some((a) => !a)) return null;
    // output col -> [1, key k] | [0, agg j]; an agg col is matched by alias, else by position among the non-key cols
    let pos = 0; const O = [];
    for (const c of cols) {
      const n = outName(c); const k = (op.keys || []).findIndex((x) => String(x).toLowerCase() === n.toLowerCase());
      if (k >= 0 && !c.startsWith('agg:')) { O.push([1, k]); continue; }
      let j = aggs.findIndex((a) => a.as && a.as.toLowerCase() === n.toLowerCase()); if (j < 0) j = pos; pos++;
      if (!aggs[j]) return null; O.push([0, j]);
    }
    const A = aggs.map((a) => [a.fn, a.col === '*' ? -1 : ix(a.col)]); if (A.some((a) => a[1] < -1 || !/^(count|sum|min|max|avg)$/.test(a[0]))) return null;
    return `i=>{const r=${src},K=${JSON.stringify(keys)},A=${JSON.stringify(A)},O=${JSON.stringify(O)},g=new Map,z=()=>A.map(()=>({n:0,s:null,m:null}));`
      + 'for(const x of r){const k=JSON.stringify(K.map(j=>x[j]));let s=g.get(k);if(!s)g.set(k,s={k:K.map(j=>x[j]),a:z()});'
      + 'A.forEach(([f,c],j)=>{const v=c<0?1:x[c],a=s.a[j];if(v==null||v==="")return;a.n++;if(f=="sum"||f=="avg")a.s=(a.s??0)+ +v;'
      + 'if(f=="min"&&(a.m==null||v<a.m)||f=="max"&&(a.m==null||v>a.m))a.m=v})}if(!K.length&&!g.size)g.set("",{k:[],a:z()});'
      + `return[${H},...[...g.values()].map(s=>O.map(([t,j])=>{if(t)return s.k[j];const a=s.a[j],f=A[j][0];return f=="count"?a.n:f=="avg"?(a.n?a.s/a.n:null):f=="sum"?a.s:a.m}))]}`;
  }
  return null;
};
// 84 V3.8 batch twin: one template per member (op, its pick's cols), each member's rows projected onto the union header H
// (a column the member lacks -> null, as cellRows fills the commit's expected rows); null when any member has no template
const batchTemplate = (members, input, cols) => {
  const H = cols.map(outName);
  const fs_ = members.map((m) => (m.cols.length ? template(m.op, m.sql, input, m.cols) : null));
  if (!fs_.length || fs_.some((f) => !f)) return null;
  const P = members.map((m) => m.cols.map(outName).map((c) => H.indexOf(c)));
  if (P.some((p) => p.some((j) => j < 0))) return null;
  return `i=>{const H=${JSON.stringify(H)},P=${JSON.stringify(P)};return[H,...[${fs_.join(',')}].flatMap((f,m)=>f(i).slice(1).map(x=>{const o=H.map(()=>null);P[m].forEach((j,k)=>{o[j]=x[k]});return o}))]}`;
};

// ---- J.3 minimize: comments + whitespace out (strings/regex literals kept); kept only if the judge stays green ------
const minify = (js) => {
  let o = ''; let i = 0; let last = '';
  const word = (c) => /[\w$]/.test(c || '');
  while (i < js.length) {
    const c = js[i];
    if (c === '"' || c === "'" || c === '`') { let j = i + 1; while (j < js.length && js[j] !== c) j += js[j] === '\\' ? 2 : 1; o += js.slice(i, j + 1); i = j + 1; last = c; continue; }
    if (c === '/' && js[i + 1] === '/') { while (i < js.length && js[i] !== '\n') i++; continue; }
    if (c === '/' && js[i + 1] === '*') { const j = js.indexOf('*/', i + 2); i = j < 0 ? js.length : j + 2; continue; }
    if (c === '/' && !/[\w$)\]]/.test(last)) { // regex literal
      let j = i + 1; let cls = false; while (j < js.length && (cls || js[j] !== '/')) { if (js[j] === '\\') j++; else if (js[j] === '[') cls = true; else if (js[j] === ']') cls = false; j++; }
      j++; while (word(js[j])) j++; o += js.slice(i, j); i = j; last = '/'; continue;
    }
    if (/\s/.test(c)) {
      let j = i; let nl = false; while (j < js.length && /\s/.test(js[j])) { nl = nl || js[j] === '\n'; j++; }
      const n = js[j]; const a = o[o.length - 1];
      if ((word(a) && word(n)) || (a === '+' && n === '+') || (a === '-' && n === '-')) o += ' ';
      else if (nl && a && n && !/[{}(\[,;:=+\-*/&|!?<>.]/.test(a) && !/[}\]),;:.?=+\-*/&|<>]/.test(n)) o += ';'; // ASI boundary
      i = j; continue;
    }
    o += c; last = c; i++;
  }
  return o.replace(/;}/g, '}');
};

// ---- agent (J.2 writer + J.3 fixer): one batched forced-tool call per round --------------------------------------
const TOOL = {
  type: 'object', required: ['items'], additionalProperties: false,
  properties: { items: { type: 'array', items: { type: 'object', required: ['id', 'js'], additionalProperties: false,
    properties: { id: { type: 'string' }, js: { type: 'string' } } } } },
};
const EXAMPLES = (() => { try { return JSON.parse(fs.readFileSync(path.join(HERE, 'test/fixtures/ops84/ops.json'), 'utf8')).ops.slice(0, 3).map((o) => ({ sql: o.sql, op: o.op, js: o.js })); } catch (e) { return []; } })();
const agentCmd = () => {
  if (process.env.PRG_ASK_JS_LLM) return process.env.PRG_ASK_JS_LLM;
  if (process.env.PRG_ASK_NO_MODEL === '1') return null;
  return path.join(HERE, 'prg-llm.sh');
};
let agentDown = false;
const agent = (cmd, items, fix) => {
  if (agentDown || !items.length) return {};
  const prompt = [
    fix ? 'Your previous js twins FAILED the judge (system node vs sqlite). Rewrite each one so its rows equal the expected rows.'
      : 'Write one vanilla JavaScript twin per item: ONE pure arrow function `(input) => rows` that computes exactly what the item\'s SQL computes.',
    'Rules: input is {<name>: [[header...], [row...], ...]} (numbers are numbers); return a 2D array, header row first, then data rows',
    '(row order does not matter; header = the expected column names); no require, no I/O, no globals, no comments; shortest correct code.',
    'Reply ONLY via the tool: {items:[{id, js}]}, one entry per item id.',
    `Examples (sql -> js): ${JSON.stringify(EXAMPLES)}`,
    `ITEMS ${JSON.stringify(items)}`,
  ].join('\n');
  const tf = path.join(os.tmpdir(), `ask-js-tool.${process.pid}.json`);
  fs.writeFileSync(tf, JSON.stringify(TOOL));
  const r = spawnSync(cmd, ['-', '--tool-schema', tf, '--max-tokens', String(Math.min(16000, 600 + 500 * items.length))],
    { input: prompt, maxBuffer: 1 << 28, timeout: Number(process.env.PRG_ASK_JS_TIMEOUT_MS || 180000) });
  try { fs.unlinkSync(tf); } catch (e) { /* tmp */ }
  if (r.status !== 0) { if (r.status === 3 || r.error) agentDown = true; return {}; }
  try {
    const o = JSON.parse(String(r.stdout).trim());
    return Object.fromEntries((o.items || []).filter((x) => x && typeof x.js === 'string').map((x) => [String(x.id), x.js]));
  } catch (e) { return {}; }
};

// ---- entry -------------------------------------------------------------------------------------------------------
// log: commits.json entries (v3 fields set); sts[k]: the step behind log[k] ({cells, qs, sql}); sqls: answer.sql[]; db path
const twin = (log, sts, sqls, db) => {
  if (process.env.PRG_ASK_JS === '0') return null;
  const cmd = agentCmd();
  // input rows per name: ref commit name -> its sqlite table; value name -> the shipped base rows of every commit with it
  const byName = new Map(); log.forEach((l, k) => { if (!byName.has(l.name)) byName.set(l.name, []); byName.get(l.name).push(k); });
  const rowsOfName = (n, k) => {
    const ks = byName.get(n);
    if (!ks) return db ? dbTable(db, n) : null;
    if (log[ks[0]].data === 'ref') return db ? dbTable(db, log[ks[0]].input[0].table) : null;
    const own = ks.includes(k) ? [k] : ks; // a value commit over its own Table reads only its own rows (a page is one chunk)
    return cellRows(own.flatMap((j) => sts[j].cells));
  };
  const jobs = [];
  log.forEach((l, k) => {
    const st = sts[k]; l.js_status = 'none';
    const cols = l.check && l.check.cols;
    if (!l.op || !cols || cols.every(isKey)) return;
    const batch = l.op.kind === 'batch';
    if (batch ? !Array.isArray(l.op.ops) || l.op.ops.length !== st.qs.length : st.qs.length !== 1) return;
    const tabs = (o) => (Array.isArray(o.table) ? o.table : [o.table]).filter((n) => typeof n === 'string');
    const names = [...new Set(batch ? l.op.ops.flatMap((o) => (o ? tabs(o) : [])) : tabs(l.op))];
    const input = {};
    for (const n of names) { const r = rowsOfName(n, k); if (!r || r.length - 1 > MAXR) return; input[n] = r; }
    if (!names.length) return;
    const want = cellRows(st.cells);
    // 84 V3.8: a batch commit (V3.7 ref merge / a merged value family) twins member by member: member m = op.ops[m] over
    // its own pick's cells (q = st.qs[m]); the batch js returns every member's rows under the commit's union header
    // a truncated pick (sql[].truncated: first rows only, rows_returned of rows_total) read from case.prg.db twins as its
    // op + limit = the rows it ships (never a silent LIMIT: the cut is already declared on sql[]); the judge still decides
    const fromDb = names.every((n) => !byName.has(n) || log[byName.get(n)[0]].data === 'ref');
    const cut = (o, q) => { const s = sqls[q]; if (!fromDb || !s || !s.truncated || !o) return o;
      const n = new Set(st.cells.filter((c) => (c.q ?? 0) === q).map((c) => c.r)).size;
      return { ...o, limit: Number.isInteger(o.limit) ? Math.min(o.limit, n) : n }; };
    const members = batch ? l.op.ops.map((o, m) => ({ op: cut(o, st.qs[m]), q: st.qs[m], sql: sqls[st.qs[m]].sql,
      cols: cellRows(st.cells.filter((c) => (c.q ?? 0) === st.qs[m]))[0] })) : null;
    const top = batch ? null : cut(l.op, st.qs[0]);
    jobs.push({ k, id: String(l.seq), l, input, want, sql: batch ? members.map((x) => x.sql).join('\n') : sqls[st.qs[0]].sql, members, top });
  });
  // J.2: agent writes (one batched call); no model -> template from op{}
  const item = (j) => ({ id: j.id, sql: j.sql, op: j.l.op, expected_header: j.want[0].map(outName),
    input: Object.fromEntries(Object.entries(j.input).map(([n, r]) => [n, { header: r[0], rows: r.length - 1, sample: r.slice(1, 4) }])) });
  // pages of one pick share op + input shape: ask once per (op, names, cols) group
  const gkey = (j) => JSON.stringify([j.l.op, Object.keys(j.input), j.want[0], j.sql]);
  const groups = new Map(); for (const j of jobs) { if (!groups.has(gkey(j))) groups.set(gkey(j), []); groups.get(gkey(j)).push(j); }
  const G = [...groups.values()].map((js, g) => ({ id: `c${g + 1}`, jobs: js }));
  const useAgent = Boolean(cmd);
  const stats = { agent: 0, template: 0, rounds: 0 };
  let drafts = {};
  // batch commits are composed from member templates (model-free); the agent writes the single-op twins only
  const isB = (g) => Boolean(g.jobs[0].members);
  const verdict = (g, js) => { for (const j of g.jobs) { const v = judge(js, j.input, j.want); if (!v.ok) return v; } return { ok: true }; };
  // 153 C.2: a plan-cache hit carrying commits.json (PRG_ASK_JS_CACHE) -> reuse its js for the same op when the judge still
  // passes it; the agent call goes only to groups with no cached twin (0 calls when all hit)
  const cache = new Map();
  try { for (const c of JSON.parse(fs.readFileSync(process.env.PRG_ASK_JS_CACHE || '', 'utf8'))) if (c && c.js && c.op) cache.set(JSON.stringify(c.op), c.js); } catch (e) { /* no cache */ }
  for (const g of G) { const js = !isB(g) && cache.get(JSON.stringify(g.jobs[0].l.op)); if (js && verdict(g, js).ok) g.cached = js; }
  stats.cached = G.filter((g) => g.cached).length;
  if (useAgent) drafts = agent(cmd, G.filter((g) => !isB(g) && !g.cached).map((g) => ({ ...item(g.jobs[0]), id: g.id })), false);
  if (useAgent && agentDown) drafts = {};
  const viaAgent = useAgent && !agentDown;
  let red = [];
  for (const g of G) {
    const j0 = g.jobs[0];
    if (isB(g)) {
      g.js = batchTemplate(j0.members, j0.input, j0.l.check.cols);
      if (!g.js) { g.status = 'none'; continue; }
      const v = verdict(g, g.js); g.status = v.ok ? 'ok' : 'fail'; g.diff = v.diff; continue; // no agent fix for a batch
    }
    g.js = g.cached || (viaAgent ? drafts[g.id] : template(j0.top, j0.sql, j0.input, j0.l.check.cols));
    if (!g.js) { g.status = viaAgent ? 'fail' : 'none'; if (viaAgent) red.push(g); g.diff = 'no js returned'; continue; }
    const v = verdict(g, g.js); g.status = v.ok ? 'ok' : 'fail'; g.diff = v.diff; if (!v.ok) red.push(g);
  }
  // J.3 fix loop: first 5 differing rows back to the agent, rewrite, rejudge; rounds count the first write
  for (let round = 2; viaAgent && red.length && round <= ROUNDS && !agentDown; round++) {
    stats.rounds = round;
    const fixes = agent(cmd, red.map((g) => ({ ...item(g.jobs[0]), id: g.id, previous_js: g.js || null, judge: g.diff })), true);
    const still = [];
    for (const g of red) {
      const js = fixes[g.id]; if (!js) { still.push(g); continue; }
      g.js = js; const v = verdict(g, js); g.status = v.ok ? 'ok' : 'fail'; g.diff = v.diff; if (!v.ok) still.push(g);
    }
    red = still;
  }
  // J.3 minimize + write
  for (const g of G) {
    if (g.status === 'ok') {
      const m = minify(g.js); if (m.length < g.js.length && verdict(g, m).ok) g.js = m;
      stats[viaAgent && !isB(g) ? 'agent' : 'template']++;
    }
    for (const j of g.jobs) {
      j.l.js_status = g.status;
      if (process.env.PRG_ASK_JS_DEBUG === '1' && g.status !== 'ok') j.l.js_diff = String(g.diff || '').slice(0, 600);
      if (g.status === 'ok') { j.l.js = g.js; j.l.js_bytes = bytes(g.js); }
    }
  }
  const ok = log.filter((l) => l.js_status === 'ok'); const bs = ok.map((l) => l.js_bytes).sort((a, b) => a - b);
  const twins = jobs.length;
  return { twins, ok: ok.length, fail: log.filter((l) => l.js_status === 'fail').length, none: log.length - twins,
    median: bs.length ? bs[(bs.length - 1) >> 1] : 0, max: bs.length ? bs[bs.length - 1] : 0, by: viaAgent ? 'agent' : 'template', ...stats };
};

module.exports = { twin, template, batchTemplate, whereJs, minify, judge, cellRows };

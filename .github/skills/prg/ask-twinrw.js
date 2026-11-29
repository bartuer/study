#!/usr/bin/env node
// bin2md plan 15 C.1 -- a plan WHERE/agg runs on the indexed twin, not a wrapped raw column (no model).
// 117 Z.1 RC1: UPPER(TRIM(t."customer"))='C-0007' missed every 'c0007' row (553863.03 vs gold 829850.99) and no index
// can serve a function of a column; t."customer__key"='C7' is the same filter, complete and indexed.  Rewrites, on any
// alias whose table carries the twin (schema text = SQLT incl. the 15 C.3 "-- clean spec added" lines):
//   key   UPPER|LOWER|TRIM(...t."c"...) = 'X'  |  t."c" = 'X'  |  t."c" LIKE '%X%'  |  ... IN ('X','Y')
//         -> a."c__key" = '<canon X>'  (IN list), when c__key exists and EVERY literal canonicalizes (bin2md idcanon.h:
//         trim; P = 1..6 letters, D = digits after [-_ ]; key = upper(P) || ltrim(D,'0')); else left alone
//   date  a."c" <op>|BETWEEN 'YYYY-MM-DD..'  (also date(a."c"))  -> a."c__dt" <op> ...  when c__dt exists
//   semi  EXISTS (SELECT 1 FROM "X" [AS] b WHERE b."k__key" = t."k__key" [AND rest])
//         -> t."k__key" IN (SELECT b."k__key" FROM "X" b [WHERE rest])   (no CORRELATED subquery; 15-wide-gate (p))
// usage: ask-twinrw.js SCHEMA_SQL_FILE < plan.json > out.json   out = {plan, rw:[{table, col, to, site}]}
'use strict';
const fs = require('fs');
const sqlt = fs.readFileSync(process.argv[2] || '/dev/null', 'utf8');
const plan = JSON.parse(fs.readFileSync(0, 'utf8') || '{}');

// table -> Set(columns), from CREATE TABLE blocks + "-- clean spec added (tbl): a, b" lines
const COLS = {};
{ let cur = null;
  for (const l of sqlt.split('\n')) {
    let m = l.match(/^\s*CREATE TABLE\s+(?:"((?:[^"]|"")+)"|([A-Za-z_][A-Za-z0-9_]*))/);
    if (m) { cur = (m[1] || m[2]).replace(/""/g, '"'); COLS[cur] = COLS[cur] || new Set(); continue; }
    if (cur && /^\s*\);?\s*$/.test(l)) { cur = null; continue; }
    if (cur && (m = l.match(/^\s*"((?:[^"]|"")+)"\s+[A-Za-z]+/))) COLS[cur].add(m[1].replace(/""/g, '"'));
    if ((m = l.match(/^-- clean spec added \(([^)]+)\): (.*)$/))) {
      COLS[m[1]] = COLS[m[1]] || new Set(); for (const c of m[2].split(/,\s*/)) if (c) COLS[m[1]].add(c);
    }
  } }

function canon(s) {
  const T = s.replace(/^[\s]+|[\s]+$/g, '');
  const P = T.replace(/[0-9\-_\s]+$/, '');
  const D = T.slice(P.length).replace(/^[\-_\s]+/, '');
  if (P.length < 1 || P.length > 6 || /[^A-Za-z]/.test(P) || D === '' || /[^0-9]/.test(D)) return null;
  return P.toUpperCase() + (D.replace(/^0+/, '') || '0');
}
const lit = (s) => "'" + s.replace(/'/g, "''") + "'";
const unlit = (s) => s.slice(1, -1).replace(/''/g, "'");
const ISO = /^'\d{4}-\d{2}-\d{2}(?:[ T][0-9:.]+)?'$/;

const RW = [];
function rewrite(s, tbl, site) {
  if (typeof s !== 'string' || !s.trim()) return s;
  // alias.ident -> alias."ident" outside string literals (the model writes both)
  s = s.split(/('(?:[^']|'')*')/).map((p, k) => (k % 2 ? p
    : p.replace(/\b([A-Za-z_][A-Za-z0-9_]*)\.([A-Za-z_][A-Za-z0-9_]*)\b(?!\s*\()/g, (all, a, c) => `${a}."${c}"`))).join('');
  // alias -> table: t = the plan table; FROM/JOIN "X" [AS] a
  const AL = { t: tbl };
  for (const m of s.matchAll(/\b(?:FROM|JOIN)\s+"((?:[^"]|"")+)"\s+(?:AS\s+)?([A-Za-z_][A-Za-z0-9_]*)/gi)) {
    if (!/^(WHERE|ON|JOIN|LEFT|INNER|GROUP|ORDER|LIMIT)$/i.test(m[2])) AL[m[2]] = m[1].replace(/""/g, '"');
  }
  const has = (a, c) => { const T = COLS[AL[a]]; return !!(T && T.has(c)); };
  const note = (a, c, to) => RW.push({ table: AL[a], col: c, to, site });
  const REF = String.raw`([A-Za-z_][A-Za-z0-9_]*)\."((?:[^"]|"")+)"`;
  const WRAP = String.raw`(?:(?:UPPER|LOWER|TRIM|LTRIM|RTRIM)\s*\(\s*)*` + REF + String.raw`(?:\s*\))*`;
  const LIT = String.raw`'(?:[^']|'')*'`;
  // hide nothing: literals are matched explicitly below; a twin column name never matches (has(c__key) on c__key fails)
  // key: wrapped/raw ref = 'X'
  s = s.replace(new RegExp(WRAP + String.raw`\s*=\s*(` + LIT + ')', 'gi'), (all, a, c, L) => {
    if (/__(key|dt|num|sec)$/.test(c) || !has(a, c + '__key')) return all;
    const k = canon(unlit(L)); if (k === null) return all;
    note(a, c, c + '__key'); return `${a}."${c}__key" = ${lit(k)}`;
  });
  // key: ref LIKE '%X%'
  s = s.replace(new RegExp(WRAP + String.raw`\s+LIKE\s+(` + LIT + ')', 'gi'), (all, a, c, L) => {
    if (/__(key|dt|num|sec)$/.test(c) || !has(a, c + '__key')) return all;
    const k = canon(unlit(L).replace(/^%+|%+$/g, '')); if (k === null || /[%_]/.test(unlit(L).replace(/^%+|%+$/g, '').replace(/[-_\s]/g, ''))) return all;
    note(a, c, c + '__key'); return `${a}."${c}__key" = ${lit(k)}`;
  });
  // key: ref IN ('X','Y')
  s = s.replace(new RegExp(WRAP + String.raw`\s+IN\s*\(\s*(` + LIT + String.raw`(?:\s*,\s*` + LIT + String.raw`)*)\s*\)`, 'gi'), (all, a, c, Ls) => {
    if (/__(key|dt|num|sec)$/.test(c) || !has(a, c + '__key')) return all;
    const ks = (Ls.match(new RegExp(LIT, 'g')) || []).map((x) => canon(unlit(x)));
    if (!ks.length || ks.some((k) => k === null)) return all;
    note(a, c, c + '__key'); return `${a}."${c}__key" IN (${[...new Set(ks)].map(lit).join(', ')})`;
  });
  // date: [date(]ref[)] op|BETWEEN 'ISO'
  s = s.replace(new RegExp(String.raw`(?:\bdate\s*\(\s*)?` + REF + String.raw`(?:\s*\))?(\s*(?:<=|>=|<>|!=|=|<|>|(?:NOT\s+)?BETWEEN\s)\s*)(` + LIT + ')', 'gi'),
    (all, a, c, op, L) => {
      if (/__(key|dt|num|sec)$/.test(c) || !has(a, c + '__dt') || !ISO.test(L)) return all;
      note(a, c, c + '__dt'); return `${a}."${c}__dt"${op}${L}`;
    });
  // reversed date: 'ISO' op ref
  s = s.replace(new RegExp('(' + LIT + String.raw`)(\s*(?:<=|>=|<|>|=)\s*)(?:\bdate\s*\(\s*)?` + REF + String.raw`(?:\s*\))?`, 'gi'),
    (all, L, op, a, c) => {
      if (/__(key|dt|num|sec)$/.test(c) || !has(a, c + '__dt') || !ISO.test(L)) return all;
      note(a, c, c + '__dt'); return `${L}${op}${a}."${c}__dt"`;
    });
  // semi: EXISTS (SELECT 1 FROM "X" [AS] b WHERE b."k" = t."k" [AND rest]) -> t."k" IN (SELECT b."k" FROM "X" b [WHERE rest])
  let out = '', i = 0;
  const ex = /\bEXISTS\s*\(\s*SELECT\s+1\s+FROM\s+("(?:[^"]|"")+")\s+(?:AS\s+)?([A-Za-z_][A-Za-z0-9_]*)\s+WHERE\s+/gi;
  let m;
  while ((m = ex.exec(s))) {
    // find the matching close paren of EXISTS (
    const open = s.indexOf('(', m.index); let d = 0, q = false, j = open;
    for (; j < s.length; j++) {
      const ch = s[j];
      if (q) { if (ch === "'") { if (s[j + 1] === "'") j++; else q = false; } continue; }
      if (ch === "'") q = true; else if (ch === '(') d++; else if (ch === ')') { d--; if (d === 0) break; }
    }
    if (j >= s.length) break;
    const body = s.slice(m.index + m[0].length, j), b = m[2];
    const cm = body.match(new RegExp(String.raw`^\s*(?:` + b + String.raw`\."((?:[^"]|"")+)"\s*=\s*t\."((?:[^"]|"")+)"|t\."((?:[^"]|"")+)"\s*=\s*` + b + String.raw`\."((?:[^"]|"")+)")\s*(?:AND\s+|$)`, 'i'));
    if (!cm) continue;
    const bc = cm[1] || cm[4], tc = cm[2] || cm[3], rest = body.slice(cm[0].length).trim();
    if (new RegExp(String.raw`\bt\.`).test(rest)) continue;   // still correlated: leave it
    out += s.slice(i, m.index) + `t."${tc}" IN (SELECT ${b}."${bc}" FROM ${m[1]} ${b}${rest ? ' WHERE ' + rest : ''})`;
    RW.push({ table: tbl, col: tc, to: 'IN', site: site + ':semi' });
    i = j + 1; ex.lastIndex = j + 1;
  }
  return out + s.slice(i);
}

for (const T of plan.tables || []) {
  for (const k of ['where', 'agg', 'wagg']) if (typeof T[k] === 'string') T[k] = rewrite(T[k], T.table, k);
}
const seen = new Set();
process.stdout.write(JSON.stringify({ plan, rw: RW.filter((r) => { const k = JSON.stringify(r); return seen.has(k) ? false : seen.add(k); }) }) + '\n');

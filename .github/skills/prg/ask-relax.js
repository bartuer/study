#!/usr/bin/env node
// plan 97 C.1 -- deterministic 0-row repair ladder (no model round).  A plan WHERE that matched 0 rows used to
// cost a refine round (+15..25 s per round, 97 root cause 2).  This prints the relaxed WHEREs to try, in order,
// one per line (NUL-free, newlines folded); prg-ask runs each as SELECT count(*) and keeps the first that matches:
//   1 like   every `= 'lit'` / `= "lit"` comparison -> UPPER(TRIM(CAST(x AS TEXT))) LIKE '%LIT%' (codes, names, spacing)
//   2 nodate the top-level AND terms that name a date (date()/strftime/julianday, a YYYY-MM-DD / MM/DD/YYYY literal,
//            a BETWEEN over one) are dropped -- a wrong period or a date stored as text is the usual 0-row cause
//   3 like+nodate
//   4 key    only the first top-level AND term (the key the question names), relaxed as in 1
// A variant equal to the input or to an earlier one is skipped; an empty variant is never printed (an empty
// WHERE = the whole read, which is prg-ask's own last rung, +zero).
// usage: ask-relax.js "WHERE"  -> variants on stdout (tab: name<TAB>where)
'use strict';
const w = (process.argv[2] || '').trim();
if (!w) process.exit(0);

// split on a top-level keyword (AND), outside quotes and parentheses
function splitTop(s, kw) {
  const out = []; let depth = 0; let q = null; let start = 0;
  const re = new RegExp(`^\\s${kw}\\s`, 'i');
  for (let i = 0; i < s.length; i++) {
    const ch = s[i];
    if (q) { if (ch === q) { if (s[i + 1] === q) i++; else q = null; } continue; }
    if (ch === "'" || ch === '"') { q = ch; continue; }
    if (ch === '(') depth++;
    else if (ch === ')') depth--;
    else if (depth === 0 && re.test(s.slice(i, i + kw.length + 2))) {
      // BETWEEN a AND b: the first AND after a BETWEEN belongs to it
      const seg = s.slice(start, i);
      if ((seg.match(/\bBETWEEN\b/gi) || []).length > (seg.match(/\bAND\b/gi) || []).length) continue;
      out.push(s.slice(start, i).trim()); start = i + kw.length + 1;
    }
  }
  out.push(s.slice(start).trim());
  return out.filter((x) => x.length);
}
// strip one pair of wrapping parentheses: "(a AND b)" -> "a AND b"
function unwrap(s) {
  let t = s.trim();
  while (t.startsWith('(') && t.endsWith(')')) {
    let d = 0; let ok = true; let q = null;
    for (let i = 0; i < t.length; i++) {
      const ch = t[i];
      if (q) { if (ch === q) q = null; continue; }
      if (ch === "'" || ch === '"') { q = ch; continue; }
      if (ch === '(') d++; else if (ch === ')') { d--; if (d === 0 && i < t.length - 1) { ok = false; break; } }
    }
    if (!ok) break; t = t.slice(1, -1).trim();
  }
  return t;
}
const DATE = /\b(date|datetime|strftime|julianday)\s*\(|'\d{4}-\d{2}(-\d{2})?|'\d{1,2}\/\d{1,2}\/\d{2,4}'|\b(date|month|year|period|time|day|_dt|ts)\b[^']*\b(BETWEEN|>=|<=|>|<)/i;
const TYPED_DATE = /\b[A-Za-z0-9_]+__(dt|start|end)\b/i;
const isDate = (t) => DATE.test(t) || TYPED_DATE.test(t);
const typedDate = TYPED_DATE.test(w);
// `expr = 'lit'` (expr = column ref or a function of one) -> UPPER(TRIM(CAST(col AS TEXT))) LIKE '%LIT%'
function like(t) {
  return t.replace(/((?:UPPER|LOWER|TRIM|CAST)\s*\()*\s*t\."?([A-Za-z0-9_]+)"?\s*(?:AS\s+TEXT\s*)?\)*\s*(=|==)\s*'((?:[^']|'')*)'/gi,
    (m, _f, col, _op, lit) => {
      const v = lit.trim().toUpperCase();
      return v ? `UPPER(TRIM(CAST(t."${col}" AS TEXT))) LIKE '%${v}%'` : m;
    });
}
const terms = splitTop(unwrap(w), 'AND');
const seen = new Set([w]);
const out = [];
const add = (name, x) => { const v = (x || '').replace(/\s+/g, ' ').trim(); if (v && !seen.has(v)) { seen.add(v); out.push(`${name}\t${v}`); } };
// A typed date is an answering constraint, not a guess to remove for a nonempty result.
add('like', typedDate ? terms.map((t) => `(${isDate(t) ? t : like(t)})`).join(' AND ') : like(w));
const nod = terms.filter((t) => !isDate(t));
if (!typedDate && nod.length && nod.length < terms.length) {
  add('nodate', nod.map((t) => `(${t})`).join(' AND '));
  add('like+nodate', nod.map((t) => `(${like(t)})`).join(' AND '));
}
if (!typedDate && terms.length > 1) add('key', like(nod.length ? nod[0] : terms[0]));
if (out.length) process.stdout.write(`${out.join('\n')}\n`);

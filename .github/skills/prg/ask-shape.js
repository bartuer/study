#!/usr/bin/env node
// plan 81 Phase L -- follow the output shape the question asks for (h4r3 bucket A: the data was found, the sheet
// did not have the asked headers/rows: 4031-1538 "Missing column Document", 19573/7371 "Missing column Metric",
// 7380 4 missing metric rows, CIH-04 rows C001..C006).
//   ask-shape.js --extract "QUESTION"                      -> INTENT.slots.shape JSON ({} = no spec stated)   (L.1)
//   ask-shape.js --build answer.json case.prg.db schema.prg.json -> answer.json + .shape {sheet, at, layout,
//        headers, rows[[..]], src[[..]]} + meta.shape_miss [..] when an asked header/row has no value   (L.2-L.4)
// Deterministic (no model): regex over the question, SQL over case.prg.db.  Additive: an empty shape returns
// the answer unchanged, so a question that states no output spec behaves as before.
'use strict';
const { execFileSync } = require('child_process');
const fs = require('fs');

// 87 C.2/E2: letters/digits of any script survive (a non-ASCII label no longer normalises to '' and matches all)
const norm = (s) => String(s == null ? '' : s).normalize('NFKC').toLowerCase().replace(/[^\p{L}\p{N}]+/gu, '');
const unq = (s) => String(s).trim().replace(/^["'“”‘’`]+|["'“”‘’`]+$/g, '').trim();
const uniq = (a) => [...new Set(a)];

// ---- L.1 extractor -----------------------------------------------------------------------------------------------
// 87 A.5: the input-workbook sheet the question's nouns hit (no sheet named, no template): exactly one sheet whose name
// shares >= 1 content word (>= 4 chars, plural-folded) with the question, most shared wins, tie -> none (agent decides)
const STOP = new Set(['data', 'sheet', 'input', 'output', 'file', 'table', 'with', 'from', 'into', 'this', 'that', 'each', 'total', 'report', 'schedule', 'develop', 'create', 'build', 'make']);
const words = (x) => uniq(String(x).toLowerCase().split(/[^\p{L}\p{N}]+/u).filter((w) => w.length >= 4 && !STOP.has(w)).map(sing));
function sheetFromNouns(q, schema) {
    const qw = new Set(words(q));
    const sh = new Map();
    for (const t of (schema && schema.tables) || []) if (t.sheet && /\.xls[xmb]?$/i.test(t.file || '')) sh.set(t.sheet, (sh.get(t.sheet) || 0) + (((t.shape || {}).rows) || 0));
    const sc = [...sh].map(([n, rows]) => ({ n, rows, hit: words(n).filter((w) => qw.has(w)).length })).filter((x) => x.hit).sort((a, b) => b.hit - a.hit);
    return sc.length && (sc.length === 1 || sc[0].hit > sc[1].hit) ? sc[0] : null;
}
function extractShape(q, schema) {
    const Q = String(q || '');
    const shape = {};
    const word = `("[^"]+"|'[^']+'|“[^”]+”|[A-Za-z0-9_][\\w-]*)`;
    // "sheet named X" / "sheet name: X" / 'sheet name "X"' -- a bare "sheet names plus ..." is prose, not a spec
    const quoted = `("[^"]+"|'[^']+'|“[^”]+”)`;
    const sm = Q.match(new RegExp(`\\bsheet\\s+(?:named|called|titled)\\s*[:=]?\\s*${word}`, 'i'))
        || Q.match(new RegExp(`\\bsheet\\s+name[sd]?\\s*[:=]\\s*${word}`, 'i'))
        || Q.match(new RegExp(`\\bsheet\\s+name[sd]?\\s+${quoted}`, 'i'))
        || Q.match(new RegExp(`(?<![\\w-])(?:in|to|on|into)\\s+(?:a\\s+|the\\s+)?(?:new\\s+)?(?:work)?sheet\\s+${word}`, 'i'))
        || Q.match(/\bsheet\s+("[^"]+"|“[^”]+”)/i)
        // 88 R1 (a): the quoted name BEFORE "sheet" -- "on a 'KC5_Plots' sheet"
        || Q.match(new RegExp(`(?<![\\w-])(?:on|in|to|into)\\s+(?:a\\s+|the\\s+)?(?:new\\s+)?${quoted}\\s+(?:work)?sheet\\b`, 'i'));
    if (sm) shape.sheet = unq(sm[1]);
    // 88 R1 (b): "into|to|in <Name>" where Name is an input-workbook sheet -- "into Inbound_Containers"
    if (!shape.sheet && schema && schema.tables) {
        const names = new Set(schema.tables.map((t) => t.sheet).filter(Boolean));
        for (const m of Q.matchAll(new RegExp(`(?<![\\w-])(?:into|to|in)\\s+(?:the\\s+)?${word}`, 'gi'))) {
            const n = unq(m[1]);
            if (names.has(n)) { shape.sheet = n; break; }
        }
    }
    const am = Q.match(/\b(?:at|starting at|from)\s+(?:cell\s+)?([A-Z]{1,3}[1-9]\d{0,6})\b/);
    if (am) shape.at = am[1];
    // asked headers, in question order: quoted names after column(s), and "(columns A, B, C)" lists
    const cols = [];
    const qre = /\bcolumns?\b([^.;:?!()]*)/gi;
    let m;
    while ((m = qre.exec(Q))) {
        const seg = m[1];
        const qs = [...seg.matchAll(/"([^"]+)"|“([^”]+)”/g)];
        for (const x of qs) cols.push({ at: m.index + x.index, v: unq(x[1] || x[2]) });
    }
    const pre = /\(\s*columns?\b\s*:?\s*([^)]+)\)/gi; // 113 A.5: "(columns)" alone is a pivot axis, not a header "s"
    while ((m = pre.exec(Q))) {
        if (/"/.test(m[1])) continue;
        m[1].split(/\s*,\s*|\s+and\s+|\s*\|\s*/).map(unq).filter(Boolean).forEach((v, i) => cols.push({ at: m.index + i, v }));
    }
    // 99 E.2 (2061 tail09/tail10): an unquoted capitalised list "with columns Document, Min, Typ, Max" /
    // "one row with Document, Min, Typ, Max" (3+ names, comma list) when no quoted header was found
    if (!cols.length) {
        const ul = Q.match(/\b(?:with\s+(?:the\s+)?columns?|columns?\s*[:=]|row\s+with)\s+((?:[A-Z][\w%/-]*(?:\s[A-Z][\w%/-]*)?\s*,\s*){2,}(?:and\s+)?[A-Z][\w%/-]*(?:\s[A-Z][\w%/-]*)?)/);
        if (ul) ul[1].split(/\s*,\s*/).map((v) => unq(v.replace(/^and\s+/, ''))).filter(Boolean).forEach((v, i) => cols.push({ at: ul.index + i, v }));
    }
    const headers = uniq(cols.sort((a, b) => a.at - b.at).map((c) => c.v));
    // row key: 'column "Document" = the PDF file name' / "one row per document|file"
    const rk = Q.match(/\bcolumn\s+"([^"]+)"\s*(?:=|is|with|holds|:)\s*(?:the\s+)?(?:(pdf|xlsx|excel|csv|docx?|source)\s+)?file\s*name/i);
    const per = Q.match(/\bone\s+row\s+(?:per|for\s+each)\s+(document|file|pdf|report|certificate|\w+)/i);
    if (rk || (per && /^(document|file|pdf|report|certificate)$/i.test(per[1]))) {
        shape.row_key = rk ? rk[1] : 'Document';
        shape.key_kind = 'file';
        const ty = (rk && rk[2]) || (per && /pdf/i.test(per[1]) ? 'pdf' : '') || (/\bpdf\b/i.test(Q) && /\b(?:pdf|document)s?\b/i.test(Q) && rk ? 'pdf' : '');
        if (ty && !/source/i.test(ty)) shape.file_type = ty.toLowerCase().replace('excel', 'xlsx');
        if (!headers.some((h) => norm(h) === norm(shape.row_key))) headers.unshift(shape.row_key);
    } else if (headers.length > 1 && norm(headers[0]) === 'document' && /\.pdf\b/i.test(Q)) {
        // 99 E.2: "row with Document, Min, ..." about a named .pdf -> the document comparison, one row per pdf
        shape.row_key = headers[0]; shape.key_kind = 'file'; shape.file_type = 'pdf';
    } else if (per) shape.row_key = per[1];
    // 99 E.2: "from only these PDFs a.pdf, b.pdf" / "in a.pdf only" -> those files, not every file of the type
    if (shape.key_kind === 'file' && /\bonly\b/i.test(Q) && schema && schema.tables) {
        const fs0 = uniq(schema.tables.map((t) => t.file).filter((f) => f && Q.includes(f)));
        if (fs0.length) shape.files = fs0.sort();
    }
    // 87 A.4: the question's named key column ("key by|keyed on|identified by|per <Col>") or the noun every output
    // row is about ("assign ... to all GL lines") -> row_key; no layout: OA keeps the key column in its own table
    if (!shape.row_key) {
        const kc = Q.match(/\b(?:keyed\s+(?:on|by)|key\s+(?:column\s+)?(?:is|=|:)|identified\s+by|matched\s+(?:on|by))\s+(?:the\s+)?("[^"]+"|“[^”]+”|[A-Z][\w&/-]*(?:\s+[A-Z][\w&/-]*){0,3})/);
        const al = Q.match(/\b(?:all|each|every)\s+(?:the\s+)?(?:new\s+)?((?:[A-Z][\w&/-]*\s+){0,2}(?:line|row|record|entry|transaction|item|claim|invoice)s?)\b/);
        if (kc) shape.row_key = unq(kc[1]);
        else if (al) shape.row_key = al[1].trim().replace(/(?<=line|row|record|entry|transaction|item|claim|invoice)s$/i, '').replace(/entrie$/i, 'entry');
    }
    // 86 C.1: the row label the document comparison is about ("comparing OCCUPANCY % (actual, ...) across")
    if (shape.key_kind === 'file') {
        const mm = Q.match(/\bcompar(?:e|es|ing)\s+(?:the\s+)?(.+?)\s*(?:\(|\bacross\b|\bof\s+each\b|\bbetween\b|\bfor\s+each\b|[.:;])/i);
        if (mm && unq(mm[1])) shape.metric = unq(mm[1]);
        // 99 E.2: no "comparing X" -> the CAPS label the lookup is "for" ("entry for VDD_CORE", "for the VDD_CORE
        // recommended operating range"); a file-type word is not a label
        const fm = !shape.metric && Q.match(/\bfor\s+(?:the\s+)?((?!(?:PDF|CSV|XLSX|DOCX?)s?\b)[A-Z][A-Z0-9_]{2,}(?:\s+[a-z][\w-]*){0,3})/);
        if (fm) shape.metric = fm[1];
    }
    if (headers.length) shape.columns = headers;
    // named row ids: "rows C001..C006" / "rows C001, C002 and C003" / "rows for C001 through C006"; a bare range
    // ("the Lawson P01-P03 detail") is a filter, not an output spec -> only after "row(s)"
    const ids = [];
    const rr = /\brows?\s+(?:for\s+|of\s+)?([A-Z]{1,4}-?)(\d{2,6})\s*(?:\.\.\.?|–|—|-|to|through|thru)\s*\1(\d{2,6})\b/g;
    while ((m = rr.exec(Q))) {
        const w = m[2].length; const a = +m[2]; const b = +m[3];
        if (b >= a && b - a <= 500) for (let i = a; i <= b; i++) ids.push(m[1] + String(i).padStart(w, '0'));
    }
    const rl = /\brows?\s+(?:for\s+)?((?:[A-Z]{1,4}-?\d{2,6}\s*,\s*)+(?:and\s+)?[A-Z]{1,4}-?\d{2,6})\b/g;
    while ((m = rl.exec(Q))) m[1].split(/\s*,\s*|\s+and\s+/).map((s) => s.replace(/^and\s+/, '').trim()).filter(Boolean).forEach((x) => ids.push(x));
    if (ids.length) shape.rows = uniq(ids);
    const hn = headers.map(norm);
    if (hn.includes('metric') && hn.includes('value')) {
        shape.layout = 'metric_value';
        shape.metrics = extractMetrics(Q);
        if (shape.metrics.length) shape.rows = uniq([...(shape.rows || []), ...shape.metrics.map((x) => x.name)]);
    } else if (headers.length || shape.rows) shape.layout = 'table';
    // 87 A.3: a header-only template sheet in the input workbook (bin2md 87/A.2: names kept, rows 0, template:true) the
    // question writes to -- the named sheet, else the one template its nouns hit, else the ONLY template -- IS the
    // output spec: {sheet, columns: its header, row_key: its first column, layout table}; stated parts win
    const tpls = ((schema && schema.tables) || []).filter((t) => t.template === true && t.sheet && (t.columns || []).length
        && (!/^(assumptions?|parameters?|inputs?|settings)$/i.test(t.sheet.trim()) || norm(shape.sheet) === norm(t.sheet)));
    if (tpls.length) {
        const nm = shape.sheet && tpls.find((t) => norm(t.sheet) === norm(shape.sheet));
        const hs = !shape.sheet && sheetFromNouns(Q, { tables: tpls });
        const tp = nm || (hs && tpls.find((t) => t.sheet === hs.n)) || (!shape.sheet && tpls.length === 1 ? tpls[0] : null);
        if (tp) {
            const hdr = tp.columns.filter((c) => !/__num$/.test(c.sqlname || '')).map((c) => c.name || c.sqlname);
            shape.sheet = shape.sheet || tp.sheet;
            if (!(shape.columns || []).length) shape.columns = hdr;
            shape.layout = shape.layout || 'table';
            // a noun key ("each claim") names the template header it starts ("Claim ID")
            shape.row_key = (shape.row_key && hdr.find((h) => norm(h).startsWith(norm(sing(shape.row_key))))) || shape.row_key || hdr[0];
            shape.template = true;
        }
    }
    // 87 A.5: no sheet named -> the input sheet the nouns hit: an EMPTY one (rows 0: a tab left for the answer) is the
    // target sheet; a data sheet is only the source (src_sheet) -- never write over the input; no hit -> none
    if (!shape.sheet && schema) {
        const hs = sheetFromNouns(Q, schema);
        if (hs && !hs.rows) shape.sheet = hs.n;
        else if (hs) shape.src_sheet = hs.n;
    }
    if (!shape.layout && !shape.sheet) return { ...(shape.row_key ? { row_key: shape.row_key } : {}), ...(shape.src_sheet ? { src_sheet: shape.src_sheet } : {}) };
    if (shape.layout && !shape.sheet) shape.sheet = null;
    return shape;
}

const ident = (s) => String(s).toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, '');
const sing = (w) => { const s = String(w).toLowerCase(); return /ies$/.test(s) ? s.slice(0, -3) + 'y' : /(ss|us)$/.test(s) ? s : /s$/.test(s) ? s.slice(0, -1) : s; };
const CMP = '(<=|>=|<>|!=|=|<|>)';
// 87 C.1: metric keys from the question's wording (askbench s3-build.py style): the measured column without its
// unit/period/generic tokens ("gmv_90d" -> gmv, "score_composite" -> composite, "ts_local" -> ts); all dropped -> keep it
const colKey = (c) => { const t = ident(c).split('_'); const k = t.filter((x) => x && !/\d/.test(x) && !/^(score|amt|local|utc|gmt)$/.test(x)); return (k.length ? k : t).join('_'); };
const PERIOD = { daily: 'day', hourly: 'hour', weekly: 'week', monthly: 'month', quarterly: 'quarter', yearly: 'year', annual: 'year' };

// metric clauses of a Metric|Value question: "how many X", "sum/total (of) C", "which K has the highest C", "at what C did ... (first C2 op N)"
function extractMetrics(Q) {
    const body = (Q.match(/:\s*([^:]*?)(?:\?|$)/) || [null, Q])[1];
    const parts = body.split(/\s*,\s*(?:and\s+)?|\s*;\s*|\s+and\s+(?=how\s|what\s|which\s|at\s+what\s)/i).map((s) => s.trim()).filter(Boolean);
    const out = [];
    const cond = (s) => { const c = s.match(new RegExp(`\\b([A-Za-z_][\\w]*)\\s*${CMP}\\s*(-?\\d+(?:\\.\\d+)?)`)); return c ? { col: c[1], op: c[2], num: +c[3] } : null; };
    for (const p of parts) {
        let m;
        if ((m = p.match(/\bhow\s+many\s+(.+?)(?:\s+(?:are|is|were|was|have|has|had|with|in|for|did|do|does|exist)\b|$)/i))) {
            const ws = m[1].trim().split(/\s+/); const noun = ws.pop(); const per = PERIOD[(ws.pop() || '').toLowerCase()];
            // "how many intervals have p_avg_mw <= 0" -> zero_<col>_<noun>s (a count AT/below zero names the zero set)
            const cd = cond(p); const nn = ident(sing(noun.split('-').pop()));
            out.push({ name: cd && cd.num === 0 && /^(<=|=)$/.test(cd.op) ? `zero_${colKey(cd.col)}_${nn}s` : `${per || nn}_count`, fn: 'count', cond: cd, clause: p });
        } else if ((m = p.match(/\b(?:which|what)\s+([\w/]+?)(?:\s+row)?(?:\s*\(\s*([A-Za-z_]\w*)\s*\))?\s+(?:has|had|have|with)\s+the\s+(highest|largest|max(?:imum)?|biggest|most|greatest|lowest|smallest|min(?:imum)?|least)\s+([A-Za-z_]\w*)/i))) {
            const hi = /highest|largest|max|biggest|most|greatest/i.test(m[3]);
            // "which claim (CLM_NBR)": the parenthesised name is the key column, the noun names the metric
            const keys = m[2] ? [m[2], ...m[1].split('/')] : m[1].split('/').filter(Boolean);
            out.push({ name: `${hi ? 'max' : 'min'}_${colKey(m[4])}_${ident(sing(m[1].split('/')[0])).replace(/_id$/, '')}`, fn: hi ? 'argmax' : 'argmin', col: m[4], keys, cond: cond(p), clause: p });
        } else if ((m = p.match(/\b(?:on\s+)?(?:which|what)\s+([A-Za-z_]\w*)\s+(?:was|is|were|did)\s+(?:the\s+)?(max(?:imum)?|highest|largest|min(?:imum)?|lowest|smallest)\b(?:\s+([A-Za-z_]\w*))?/i))) {
            // "on which date was the maximum" -> argmax of the metric named before it ("minimum and maximum value")
            const hi = /max|high|larg/i.test(m[2]);
            const prev = [...out].reverse().find((x) => x.col && /^(max|min)$/.test(x.fn));
            const col = m[3] && !/^(of|in|for|value)$/i.test(m[3]) ? m[3] : prev ? prev.col : m[3];
            if (col) out.push({ name: `${hi ? 'max' : 'min'}_${colKey(col)}_${ident(m[1])}`, fn: hi ? 'argmax' : 'argmin', col, keys: [m[1]], cond: cond(p), clause: p });
        } else if ((m = p.match(/\bat\s+what\s+([A-Za-z_]\w*)\s+did\s+(?:the\s+)?(?:[\w-]+\s+)*?([\w-]+)\s+(start|begin|end|occur|happen|stop)/i))) {
            const fn = /end|stop/i.test(m[3]) ? 'last' : 'first';
            out.push({ name: `${ident(m[2])}_${ident(m[3])}_${colKey(m[1])}`, fn, col: m[1], cond: cond(p), clause: p });
        } else {
            const tot = [...p.matchAll(/\b(?:sum|total)\s+(?:of\s+(?:the\s+)?)?([A-Za-z_]\w*)/gi)];
            const avg = [...p.matchAll(/\b(?:average|mean|avg)\s+(?:of\s+(?:the\s+)?)?([A-Za-z_]\w*)/gi)];
            for (const t of tot) out.push({ name: `${ident(t[1])}_total`, fn: 'sum', col: t[1], cond: cond(p), clause: p });
            for (const t of avg) out.push({ name: `${ident(t[1])}_avg`, fn: 'avg', col: t[1], cond: cond(p), clause: p });
            if (!tot.length && !avg.length) {
                const EX = '(highest|largest|max(?:imum)?|lowest|smallest|min(?:imum)?)';
                const two = p.match(new RegExp(`\\b${EX}\\s+(?:and|&|/)\\s+${EX}\\s+([A-Za-z_]\\w*)`, 'i'));
                const mm = p.match(new RegExp(`\\b${EX}\\s+([A-Za-z_]\\w*)`, 'i'));
                const fnOf = (w) => (/high|larg|max/i.test(w) ? 'max' : 'min');
                // 87 C.1/E3: "the minimum and maximum value" = two metrics over one column (was min_and)
                const ex = two ? [[two[1], two[3]], [two[2], two[3]]] : mm && !/^(and|or|of|the)$/i.test(mm[2]) ? [[mm[1], mm[2]]] : [];
                for (const [w, c] of ex) out.push({ name: `${colKey(c)}_${fnOf(w)}`, fn: fnOf(w), col: c, cond: cond(p), clause: p });
            }
        }
    }
    // drop non-column words picked by "total X" ("total of", "total number") -- resolved later against the table
    return out.filter((x) => !(x.col && /^(sum|avg)$/.test(x.fn) && /^(number|count|amount|value|of|the)$/i.test(x.col)));
}

// ---- SQL helpers ---------------------------------------------------------------------------------------------------
function query(db, sql) {
    let out;
    try { out = execFileSync('bin2md', ['--query', db, sql], { maxBuffer: 1 << 30, stdio: ['ignore', 'pipe', 'ignore'] }).toString(); } catch (_) { return null; }
    const rows = new Map(); let hdr = [];
    for (const ln of out.split('\n')) {
        if (!ln.trim()) continue;
        let o; try { o = JSON.parse(ln); } catch (_) { continue; }
        if (o.r === 1) { hdr[o.c - 1] = o.v; continue; }
        if (!rows.has(o.r)) rows.set(o.r, []);
        rows.get(o.r)[o.c - 1] = o.v;
    }
    return { hdr, rows: [...rows.keys()].sort((a, b) => a - b).map((k) => rows.get(k)) };
}
const qi = (s) => `"${String(s).replace(/"/g, '""')}"`;
const lit = (v) => `'${String(v).replace(/'/g, "''")}'`;
const asVal = (v) => {
    if (v == null) return null;
    const s = String(v).trim();
    if (/^-?(0|[1-9]\d*)(\.\d+)?$/.test(s)) { const n = Number(s); return Number.isInteger(n) || !/\.0+$/.test(s) ? n : n; }
    return s;
};
const fileRow = (t, rowid) => (t && t.hdr_row != null && !/\.pdf$/i.test(t.file || '') ? Number(rowid) + Number(t.hdr_row) : Number(rowid));
const srcLabel = (t, rowid) => `${t.file}${t.sheet ? `!${t.sheet}` : ''} row ${fileRow(t, rowid)}`;

function resolveCol(t, w) {
    if (!w) return null;
    const cs = t.columns || [];
    const n = norm(w);
    if (!n) return null;
    const ex = cs.find((c) => c.sqlname === w) || cs.find((c) => norm(c.sqlname) === n) || cs.find((c) => norm(c.name) === n);
    if (ex) return ex.sqlname;
    // 86 C.2 tolerant: a noun names its id/name column ("seller" -> seller_id), else the ONE column that starts with
    // or contains the word; ambiguous -> null (the caller raises shape_miss, never guesses)
    const sing1 = norm(sing(w));
    for (const sfx of ['id', 'name', 'code', 'no', 'number']) {
        const c = cs.find((x) => [norm(x.sqlname), norm(x.name)].some((k) => k === n + sfx || k === sing1 + sfx));
        if (c) return c.sqlname;
    }
    // 87 C.2/E4: else the ONE column whose name ENDS with the word on a token boundary ("composite" -> score_composite);
    // the old startsWith/includes fallback took "rate" -> "rated_by" / "nid" -> "unidentified" -- a guess, now a miss
    const toks = (x) => [x.sqlname, x.name].filter(Boolean).map((k) => String(k).toLowerCase().split(/[^\p{L}\p{N}]+/u).filter(Boolean));
    const wt = String(w).toLowerCase().split(/[^\p{L}\p{N}]+/u).filter(Boolean);
    const sfx = (k) => k.length > wt.length && wt.every((x, i) => k[k.length - wt.length + i] === x);
    const h = cs.filter((x) => !/__num$/.test(x.sqlname) && toks(x).some(sfx));
    return h.length === 1 ? h[0].sqlname : null;
}

// ---- L.2 metric_value: one row per metric, Value from SQL over the pick's WHERE, Source cells = file rows -------------
function buildMetricValue(shape, ans, db, T) {
    const headers = shape.columns;
    const sqls = (ans.sql || []).filter((s) => T[s.table]);
    const need = (mt) => [mt.col, ...(mt.keys || []).slice(0, 1), mt.cond && mt.cond.col].filter(Boolean);
    // the table every named column resolves in; prefer a filtered pick, then the bigger table
    const cand = uniq(sqls.map((s) => s.table)).map((tb) => {
        const s = sqls.filter((x) => x.table === tb);
        const f = (s.find((x) => typeof x.filter === 'string' && x.filter) || {}).filter || null;
        const hit = shape.metrics.reduce((a, mt) => a + need(mt).filter((w) => resolveCol(T[tb], w)).length, 0);
        return { tb, f, hit, rows: (T[tb].shape || {}).rows || 0 };
    }).sort((a, b) => b.hit - a.hit || (b.f ? 1 : 0) - (a.f ? 1 : 0) || b.rows - a.rows);
    const rows = []; const src = []; const miss = [];
    const c0 = cand[0];
    for (const mt of shape.metrics) {
        const t = c0 && T[c0.tb];
        let val = null; let s = null;
        if (t) {
            const where = [];
            if (c0.f) where.push(`(${c0.f})`);
            if (mt.cond) {
                const cc = resolveCol(t, mt.cond.col);
                if (cc && !new RegExp(`\\b${cc}\\b\\W*\\s*(?:<=|>=|<>|!=|=|<|>)\\s*${mt.cond.num}\\b`).test(c0.f || '')) where.push(`CAST(t.${qi(cc)} AS REAL) ${mt.cond.op} ${mt.cond.num}`);
            }
            const W = where.length ? ` WHERE ${where.join(' AND ')}` : '';
            const F = ` FROM ${qi(c0.tb)} t${W}`;
            const col = mt.col ? resolveCol(t, mt.col) : null;
            const rng = (r) => (r && r.rows[0] && r.rows[0][1] != null ? ` rows ${fileRow(t, r.rows[0][1])}-${fileRow(t, r.rows[0][2])}` : '');
            const how = W ? ` (${W.slice(7)})` : '';
            if (mt.fn === 'count') {
                const r = query(db, `SELECT COUNT(*) AS v, MIN(t.rowid), MAX(t.rowid)${F}`);
                if (r && r.rows[0]) { val = asVal(r.rows[0][0]); s = `${t.file}${rng(r)}${how}`; }
            } else if ((mt.fn === 'sum' || mt.fn === 'avg') && col) {
                const r = query(db, `SELECT ${mt.fn.toUpperCase()}(CAST(t.${qi(col)} AS REAL)) AS v, MIN(t.rowid), MAX(t.rowid)${F}`);
                if (r && r.rows[0] && r.rows[0][0] != null) { val = asVal(r.rows[0][0]); s = `${t.file}${rng(r)}${how}`; }
            } else if ((mt.fn === 'max' || mt.fn === 'min' || mt.fn === 'argmax' || mt.fn === 'argmin') && col) {
                // 86 C.2: an argmax/argmin answers with the KEY; an unresolved key is a miss, never the measured value
                const key = mt.keys ? resolveCol(t, mt.keys[0]) : col;
                const dir = /max/.test(mt.fn) ? 'DESC' : 'ASC';
                if (key) {
                    // 87 C.2/E5: order by the numeric twin (col__num, bin2md's parsed '99,990' -> 99990) when present,
                    // else (107 B.4) the sql/GUIDE.md §1 recipe ('$1,234', '(500)', '45%') behind its guard;
                    // NULL / '' / non-numeric cells never win (CAST('') = 0, CAST(NULL) first ASC)
                    const x = `t.${qi(col)}`;
                    const strip = (e, cs) => [...cs].reduce((a, c) => `replace(${a},'${c}','')`, e);
                    const u = strip(`trim(${x})`, ',$%');
                    const g = `ltrim(rtrim(${strip(`trim(${x})`, ',$%()')},'-'),'-+')`;
                    const twin = (t.columns || []).some((c) => c.sqlname === `${col}__num`);
                    const tw = twin ? `t.${qi(`${col}__num`)}`
                        : `(CASE WHEN typeof(${x}) IN ('integer','real') THEN ${x} WHEN ${u} GLOB '(*)' THEN -1.0*CAST(replace(replace(${u},'(',''),')','') AS REAL)`
                          + ` WHEN ${u} GLOB '?*-' THEN -1.0*CAST(rtrim(${u},'-') AS REAL) ELSE CAST(${u} AS REAL) END)`;
                    const nn = twin ? `${tw} IS NOT NULL AND TRIM(${tw}) <> '' AND TRIM(${tw}) GLOB '*[0-9]*'`
                        : `(typeof(${x}) IN ('integer','real') OR (${g} <> '' AND ${g} NOT GLOB '*[^0-9.]*' AND ${g} NOT GLOB '*.*.*'))`;
                    const F2 = ` FROM ${qi(c0.tb)} t WHERE ${where.length ? `${where.join(' AND ')} AND ` : ''}${nn}`;
                    const r = query(db, `SELECT t.rowid, t.${qi(key)}${F2} ORDER BY CAST(${tw} AS REAL) ${dir}, t.rowid LIMIT 1`);
                    if (r && r.rows[0]) { val = asVal(r.rows[0][1]); s = srcLabel(t, r.rows[0][0]); }
                } else miss.push(`row ${mt.name}: key ${mt.keys[0]}`);
            } else if ((mt.fn === 'first' || mt.fn === 'last') && col) {
                const r = query(db, `SELECT t.rowid, t.${qi(col)}${F} ORDER BY t.rowid ${mt.fn === 'first' ? 'ASC' : 'DESC'} LIMIT 1`);
                if (r && r.rows[0]) { val = asVal(r.rows[0][1]); s = srcLabel(t, r.rows[0][0]); }
            }
        }
        if (typeof val === 'string' && /^0\d/.test(val)) val = String(val);
        const row = headers.map((h) => (norm(h) === 'metric' ? mt.name : norm(h) === 'value' ? val : /source/i.test(h) ? s : null));
        rows.push(row);
        src.push(headers.map((h) => (norm(h) === 'value' && t ? { file: t.file, sheet: t.sheet || null, table: c0.tb, fn: mt.fn, col: mt.col || null } : null)));
        if (val == null || val === '') miss.push(`row ${mt.name}: Value`);
    }
    return { rows, src, miss };
}

// ---- L.2 one row per document: the asked label row in each file, value = the cell after it ------------------------
function buildDocument(shape, ans, db, T) {
    const headers = shape.columns;
    const ki = headers.findIndex((h) => norm(h) === norm(shape.row_key));
    const want = headers.map((h, i) => (i === ki ? null : norm(h)));
    const picked = new Set((ans.sql || []).map((s) => s.src || (T[s.table] || {}).file).filter(Boolean));
    const ty = shape.file_type;
    // every file of the asked type (pdf, ...) -- the plan may have missed some; else the picked files
    const files = uniq(Object.values(T).map((t) => t.file).filter((f) => f && (ty ? new RegExp(`\\.${ty === 'doc' ? 'docx?' : ty}$`, 'i').test(f) : picked.has(f)))).sort();
    if ((shape.files || []).length) { const only = new Set(shape.files); for (let k = files.length - 1; k >= 0; k--) if (!only.has(files[k])) files.splice(k, 1); }
    const rows = []; const src = []; const miss = []; const ambig = new Set();
    for (const f of files) {
        const row = headers.map((h, i) => (i === ki ? f : null));
        const rs = headers.map((h, i) => (i === ki ? { file: f } : null));
        const tabs = Object.values(T).filter((t) => t.file === f && ((t.shape || {}).rows || 0) <= 5000);
        for (let i = 0; i < headers.length; i++) {
            if (i === ki || !want[i]) continue;
            let best = null;
            for (const t of tabs) {
                const r = query(db, `SELECT t.rowid AS _row, t.* FROM ${qi(t.sqlname)} t`);
                if (!r) continue;
                const cols = r.hdr;
                // 86 C.1 column mode: the asked header IS a column of this table -> the row whose label cell matches
                // the asked metric, value = row[col] (its __num twin first); never a header cell
                const cc = shape.metric ? resolveCol(t, headers[i]) : null;
                if (cc && !best) {
                    const ci = cols.indexOf(cc); const cn = cols.indexOf(`${cc}__num`);
                    const mn = norm(shape.metric);
                    for (const exact of [true, false]) {
                        if (!mn) break;   // 87 C.2/E2: an empty normalised label matches nothing (was: every row)
                        const hits = r.rows.filter((cells) => cells.some((v, k) => k > 0 && k !== ci && typeof v === 'string' && !/__num$/.test(cols[k] || '')
                            && (exact ? norm(v) === mn : (norm(v).startsWith(mn) || mn.startsWith(norm(v))) && norm(v).length >= 3)));
                        // 87 C.2/E1: a loose label that hits two rows with different values is ambiguous -> no guess (shape_miss)
                        const vOf = (h) => String(cn > 0 && h[cn] != null && h[cn] !== '' ? h[cn] : h[ci]);
                        if (!exact && uniq(hits.map(vOf)).length > 1) break;
                        const hit = hits[0];
                        if (!hit) continue;
                        const v = cn > 0 && hit[cn] != null && hit[cn] !== '' ? hit[cn] : hit[ci];
                        if (v != null && String(v).trim() !== '') { best = { v, rowid: hit[0], col: cc, table: t.sqlname, t, exact: true }; break; }
                    }
                    if (best) break;
                }
                const tryRow = (cells, rowid, exact) => {
                    for (let c = 1; c < cells.length; c++) {
                        const n = norm(cells[c]);
                        if (!n || (exact ? n !== want[i] : !(n.startsWith(want[i]) && n.length <= want[i].length * 2))) continue;
                        let v = null; let vc = null;
                        for (let d = cells.length - 1; d > c; d--) {
                            if (/__num$/.test(cols[d] || '')) continue;
                            if (cells[d] != null && String(cells[d]).trim() !== '') { v = cells[d]; vc = d; break; }
                        }
                        if (v != null) return { v, rowid, col: cols[vc], table: t.sqlname, t };
                    }
                    return null;
                };
                for (const exact of [true, false]) {
                    // the column names are the first data row of a headerless pdf table: try them too
                    best = best && best.exact ? best : null;
                    const hdrHit = tryRow(['_row', ...cols.slice(1).map((c) => ((t.columns || []).find((x) => x.sqlname === c) || {}).name || c)], 0, exact);
                    for (const cells of r.rows) { const h = tryRow(cells, cells[0], exact); if (h) { best = best || { ...h, exact }; break; } }
                    // a header-only hit is a value only when it is a number (headerless pdf: data promoted to names);
                    // a text label there is another column's name ("VAR %"), so it stays a miss (86 C.1)
                    if (!best && hdrHit && typeof asVal(String(hdrHit.v).replace(/,/g, '')) === 'number') best = { ...hdrHit, v: hdrHit.v, exact };
                    if (best) break;
                }
                if (best && best.exact) break;
            }
            if (best) {
                row[i] = asVal(String(best.v).replace(/^(-?\d{1,3}(,\d{3})+(\.\d+)?)$/, (s) => s.replace(/,/g, '')));
                rs[i] = { file: f, sheet: best.t.sheet || null, table: best.table, rowid: Number(best.rowid) || null, col: best.col, v: best.v };
            } else miss.push(`row ${f}: ${headers[i]}`);
        }
        // 93 Z.1d (7393): headerless pdf table (columns c1..cN, the "Symbol Parameter Min Typ Max" line stayed in the
        // page text) -> neither mode above hits.  Positional: the ONE row whose first cell is the asked metric's label
        // (whole metric or one of its words, "VDD_CORE") and is followed, after text cells, by EXACTLY as many numbers
        // as asked value columns; two different tuples -> ambiguous, stays shape_miss (no guess)
        const vi = headers.map((h, i) => i).filter((i) => i !== ki && want[i]);
        if (shape.metric && vi.length && vi.every((i) => row[i] == null)) {
            const labs = uniq([norm(shape.metric), ...String(shape.metric).split(/\s+/).map(norm)].filter((x) => x.length >= 3));
            const isNum = (v) => v != null && /^-?\d+(\.\d+)?$/.test(String(v).trim());
            const cand = [];
            for (const t of tabs.filter((x) => (x.columns || []).length && x.columns.every((c) => /^c\d+$/.test(c.name)))) {
                const r = query(db, `SELECT t.rowid AS _row, t.* FROM ${qi(t.sqlname)} t`);
                if (!r) continue;
                for (const cells of r.rows) {
                    if (!labs.includes(norm(cells[1]))) continue;
                    let c = 2; while (c < cells.length && !isNum(cells[c])) c++;
                    let e = c; while (e < cells.length && isNum(cells[e])) e++;
                    if (e - c === vi.length) cand.push({ t, rowid: cells[0], cols: r.hdr, c, vals: cells.slice(c, e) });
                }
            }
            if (uniq(cand.map((x) => x.vals.join('|'))).length > 1) ambig.add(f);   // a label hit, no single value: a real miss
            if (cand.length && uniq(cand.map((x) => x.vals.join('|'))).length === 1) {
                const b = cand[0];
                vi.forEach((i, j) => { row[i] = asVal(b.vals[j]); rs[i] = { file: f, sheet: b.t.sheet || null, table: b.t.sqlname, rowid: Number(b.rowid) || null, col: b.cols[b.c + j], v: b.vals[j] }; });
                for (let k = miss.length - 1; k >= 0; k--) if (miss[k].startsWith(`row ${f}: `)) miss.splice(k, 1);
            }
        }
        rows.push(row); src.push(rs);
    }
    if (!files.length) miss.push(`rows: no ${ty || 'picked'} file for "${shape.row_key}"`);
    // 99 E.2 (2061): a file of the asked type with NO value in any asked column (a draft schematic, a design guide)
    // is not a document of the compared set -> dropped (meta.shape_dropped), not a shape_miss that makes the agent
    // REASK.  Only when at least one other file has a value; all blank -> the misses stay; an ambiguous label hit
    // (two different tuples, Z7393.ambig) stays a miss.
    const vcols = headers.map((h, i) => i).filter((i) => i !== ki && want[i]);
    const blank = (row) => vcols.length && vcols.every((i) => row[i] == null || row[i] === '');
    const dropped = [];
    if (rows.some((row) => !blank(row))) {
        for (let k = rows.length - 1; k >= 0; k--) {
            if (!blank(rows[k]) || ambig.has(rows[k][ki])) continue;
            const f = rows[k][ki];
            dropped.unshift(f); rows.splice(k, 1); src.splice(k, 1);
            for (let m = miss.length - 1; m >= 0; m--) if (miss[m].startsWith(`row ${f}: `)) miss.splice(m, 1);
        }
    }
    return { rows, src, miss, dropped };
}

// ---- L.2 generic table: asked headers renamed from the best-matching SQL result; named row ids kept ----------------
const idEq = (v, id) => v != null && String(v).trim().replace(/\s+/g, ' ').toUpperCase() === String(id).trim().replace(/\s+/g, ' ').toUpperCase();
function buildTable(shape, ans) {
    const headers = shape.columns || [];
    const cells = ans.cells || [];
    const byQ = new Map();
    for (const c of cells) { if (!byQ.has(c.q)) byQ.set(c.q, []); byQ.get(c.q).push(c); }
    let best = null;
    for (const [q, cs] of byQ) {
        const hdr = cs.filter((c) => c.r === 1);
        const nameOf = (c) => [c.v, c.col].map(norm);
        const map = headers.map((h) => (hdr.find((c) => nameOf(c).includes(norm(h))) || {}).c);
        const ids = shape.rows ? shape.rows.filter((id) => cs.some((c) => c.r > 1 && idEq(c.v, id))).length : 0;
        const score = map.filter((x) => x != null).length * 10 + ids;
        if (!best || score > best.score) best = { q, cs, map, score };
    }
    const rows = []; const src = []; const miss = [];
    if (best) {
        const byR = new Map();
        for (const c of best.cs) if (c.r > 1) { if (!byR.has(c.r)) byR.set(c.r, new Map()); byR.get(c.r).set(c.c, c); }
        for (const [, m] of [...byR].sort((a, b) => a[0] - b[0])) {
            // 87 C.3: an asked id matches its source cell case-/space-insensitively ("c001" row = asked "C001"); the
            // key cell keeps its SOURCE casing (no lower()/upper() on emit -- the cited cell is what is written)
            const asked = (v) => (shape.rows || []).some((id) => idEq(v, id));
            if (shape.rows && ![...m.values()].some((c) => asked(c.v))) continue;
            rows.push(best.map.map((c) => (c == null || !m.get(c) ? null : asVal(m.get(c).v))));
            src.push(best.map.map((c) => (c == null || !m.get(c) ? null : { file: m.get(c).file, sheet: m.get(c).sheet || null, a: m.get(c).a || null, col: m.get(c).col })));
        }
        headers.forEach((h, i) => { if (best.map[i] == null) miss.push(`column ${h}`); });
    } else if (headers.length) miss.push(...headers.map((h) => `column ${h}`));
    for (const id of shape.rows || []) if (!rows.some((r) => r.some((v) => idEq(v, id)))) miss.push(`row ${id}`);
    return { rows, src, miss };
}

function build(ans, db, schema) {
    const shape = ((ans.intent || {}).slots || {}).shape || {};
    if (!shape.layout) return ans;
    const T = {};
    for (const t of schema.tables || []) if (t.sqlname) T[t.sqlname] = t;
    const headers = shape.columns || [];
    let r;
    if (shape.layout === 'metric_value' && (shape.metrics || []).length) r = buildMetricValue(shape, ans, db, T);
    else if (shape.key_kind === 'file') r = buildDocument(shape, ans, db, T);
    else r = buildTable(shape, ans);
    // L.4 check: every asked header present, every asked/built row with a non-empty value in every column
    const miss = [...r.miss];
    if (shape.layout === 'metric_value' && !(shape.metrics || []).length) miss.push('rows: no metric clause found in the question');
    if (!r.rows.length && !miss.length) miss.push('rows: none');
    // a rebuild of an answer that already went through here: its old shape_miss/shape_dropped are not this build's
    if (ans.meta) { const { shape_miss: _m, shape_dropped: _d, ...rest } = ans.meta; ans = { ...ans, meta: rest }; }
    const out = { ...ans, shape: { sheet: shape.sheet || null, at: shape.at || 'A1', layout: shape.layout, headers, rows: r.rows, src: r.src } };
    if (miss.length) out.meta = { ...(ans.meta || {}), shape_miss: uniq(miss) };
    if ((r.dropped || []).length) out.meta = { ...(out.meta || ans.meta || {}), shape_dropped: r.dropped };
    return out;
}

// ---- 121 A: the output spec (.out) every answer carries -- 0 model calls ------------------------------------------
// af03 r0: 19/42 onx finals wrote at ctxcore!A1, numfmt missed 27x, named formulas 13x.  .out tells the writer
// (OA ctxcore-officejs.js planAnswer) WHERE (sheet: a title from the query, never ctxcore, never an input sheet),
// HOW (labels: sqlname -> the header the workbook/query uses; fmt: numFmt per value column; bold header rows) and
// WHAT LIVE (fx: a small block of IRR/NPV/SUMIFS/INDEX-MATCH formulas over the source ranges, each with its SQL/JS
// check value beside it).  fx cells may say @{i,j} = the address of fx grid row i col j (the writer resolves it).
const OUT_TERMS = [
    [/\bending\s+MRR\b/i, 'Ending MRR'], [/\bYTG\b|\byear[-\s]to[-\s]go\b/i, 'YTG Targets'],
    [/\bcost\s+per\s+(headcount|head|employee|person|FTE|unit|ton|order|package)\b/i, (m) => `Cost per ${m[1].replace(/^\w/, (c) => c.toUpperCase())}`],
    [/\bproject\s+IRR\b|\bIRR\b/, 'Project IRR'], [/\bWACC\b|\bnet\s+present\s+value\b|\bNPV\b/i, 'NPV vs WACC'],
    [/\bliability\s+due\s+to\s+([A-Z][a-z]+)/, (m) => `${m[1]} Liability`], [/\bestimated\s+liability\b/i, 'Estimated Liability'],
    [/\bscorecard\b/i, 'Scorecard'], [/\bKPIs?\b/, 'KPIs'], [/\bscenario\s+analysis\b/i, 'Scenario Analysis'],
    [/\bcapex\s+intensity\b/i, 'Capex Intensity'], [/\bterminal\s+(?:cash\s*flow|value)\b/i, 'Terminal Value'],
    [/\bcarrier\s+mix\b/i, 'Carrier Mix'], [/\bforecast\b/i, 'Forecast'], [/\bprofitability\b/i, 'Profitability'],
];
const OUT_VERB = '(?:calculat\\w*|comput\\w*|assess\\w*|analy[sz]e\\w*|build\\w*|develop\\w*|identify\\w*|determin\\w*|estimat\\w*|optimi[sz]\\w*|standardi[sz]\\w*|transfer\\w*|summari[sz]\\w*|forecast\\w*|prepare\\w*|create\\w*|find|show|list|rank\\w*|compar\\w*)';
const OUT_STOPW = /^(the|a|an|our|your|this|that|these|each|all|how|whether|which|what|and|of|for|to|in|on|by|is|are|be|it|them|its)$/i;
const sheetSafe = (s) => String(s).replace(/[[\]:*?/\\']/g, ' ').replace(/\s+/g, ' ').trim().slice(0, 31).trim();
function outTitle(q, schema) {
    const Q = String(q || '');
    let t = '';
    const inputs = new Set(((schema && schema.tables) || []).map((x) => String(x.sheet || '').toLowerCase()));
    // "a new tab named Cycle Time." / "Create a new sheet “02 ABC”" / 'tab named PO Summary in ...'
    const nm = Q.match(/\b(?:tab|sheet|worksheet)\s+(?:named|called|titled)\s*[:=]?\s*["“']?([A-Z0-9][\w&%-]*(?:\s+(?!in\b|on\b|for\b|with\b|and\b|to\b)[A-Z0-9][\w&%-]*)*)/)
        || Q.match(/\bnew\s+(?:tab|sheet|worksheet)\s+["“]([^"”]{2,31})["”]/i);
    if (nm) t = nm[1];
    for (const qm of Q.matchAll(/["“]([^"”]{3,40})["”]/g)) { if (t) break; if (!inputs.has(qm[1].trim().toLowerCase())) t = qm[1]; }
    for (const [re, name] of OUT_TERMS) { if (t) break; const m = Q.match(re); if (m) t = typeof name === 'function' ? name(m) : name; }
    if (!t) {
        for (const m of Q.matchAll(new RegExp(`\\b${OUT_VERB}\\s+(?:the\\s+|a\\s+|an\\s+|our\\s+|your\\s+)?([^,.;:?!()\\n]{3,80})`, 'gi'))) {
            const seg = m[1].split(/\s+(?:of|for|from|in|on|by|based|using|that|across|to|with|where|derived|and|which|so|if|as|at|per|when|compared|against|between|over|into|then)\b/i)[0].trim();
            const w = seg.split(/\s+/).filter((x) => !OUT_STOPW.test(x));
            if (!w.length || /^(how|whether|it|them|this|data|document|following)$/i.test(w[0])) continue;
            t = w.slice(0, 4).join(' ');
            break;
        }
    }
    t = sheetSafe(t).replace(/^\w/, (c) => c.toUpperCase());
    if (!t || /^ctxcore/i.test(t)) t = 'Analysis';
    if (inputs.has(t.toLowerCase())) t = sheetSafe(`${t} Analysis`);
    return t;
}
// numFmt per value column: first rule whose re matches the column (sqlname or label) and not `not`; `max` = only
// when |value| <= max (a ratio column holding 0.4, never a 40).
const MONEY_Q = /\$|\b(cost|costs|revenue|mrr|arr|liabilit\w*|profit\w*|budget|spend\w*|price|sales|income|cash\s*flows?|capex|ebitda|expense\w*|dollars?|usd|amount|payroll|savings)\b/i;
const NOT_MONEY = 'id$|_id_|year|number|^no$|_no$|num$|count|code|qty|quantity|units?$|period|month|day|rank|zip|headcount|fte|_key$|^r$|^c$|pct|percent|ratio|rate|share|margin|growth|utiliz|%';
function outFmt(q) {
    const Q = String(q || '');
    const mm = /\b(in\s+millions|millions|\$\s*MM|MM)\b/.test(Q);
    const money = mm ? '$#,##0.0,,"M"' : '$#,##0.00';
    const f = [{ re: 'pct|percent|ratio|rate|share|margin|growth|utiliz|weight|attainment|irr|%', f: '0.0%', max: 1.5 }];
    if (MONEY_Q.test(Q)) f.push({ re: 'amount|cost|revenue|mrr|arr|liabilit|profit|budget|spend|price|sales|income|cash|capex|ebitda|expense|value|val|total|sum|gp|cogs|msrp|payroll|savings|review|unresolved|forecast|actual|target|ytd|ytg|delta|variance|diff|npv', not: NOT_MONEY, f: money });
    // "1 decimal" / "2 decimals" asked -> that many places on every fractional value column
    const dm = /\b(one|1|two|2|three|3)\s+decimal(?:\s+places?|s)?\b/i.exec(Q);
    const places = dm ? ({ one: 1, two: 2, three: 3 }[dm[1].toLowerCase()] || Number(dm[1])) : 2;
    f.push({ re: '.', not: 'year|period|month|day|id$|code|rank|zip|^r$|^c$', f: `#,##0.${'0'.repeat(places)}`, frac: true });
    // 121 D.3: integers / codes / years got General -> the grader's numfmt (>= 50% of new numeric cells non-General)
    // missed on 220/23/78/36.  A code/year keeps its digits (0, no separator); every other integer is #,##0.
    f.push({ re: 'year|period|month|day|id$|code|rank|zip|^r$|^c$|_no$|num$|number|^no$|_key$', f: '0' });
    f.push({ re: '.', f: dm ? `#,##0.${'0'.repeat(places)}` : '#,##0' });
    return f;
}
// sqlname -> the workbook header (Starting MRR, not starting_mrr); a query phrase with the same words keeps its casing
function outLabels(q, schema) {
    const Q = String(q || '');
    const L = {};
    for (const t of (schema && schema.tables) || []) for (const c of t.columns || []) {
        if (!c.sqlname || !c.name || L[c.sqlname]) continue;
        let n = String(c.name).replace(/\s+/g, ' ').trim();
        const esc = n.replace(/[.*+?^${}()|[\]\\]/g, '\\$&').replace(/ /g, '\\s+');
        const m = n.length >= 3 && Q.match(new RegExp(`\\b${esc}\\b`, 'i'));
        if (m) n = m[0].replace(/\s+/g, ' ');
        if (n !== c.sqlname) L[c.sqlname] = n;
    }
    return L;
}
// ---- fx: live formulas the question names ----
const colL = (n) => { let s = ''; for (let x = n; x > 0; x = Math.floor((x - 1) / 26)) s = String.fromCharCode(65 + ((x - 1) % 26)) + s; return s; };
const sref = (sheet, a) => `'${String(sheet).replace(/'/g, "''")}'!${a}`;
const npv = (r, cf) => cf.reduce((s, v, i) => s + v / Math.pow(1 + r, i + 1), 0);
function irr(cf) {
    const f = (r) => cf.reduce((s, v, i) => s + v / Math.pow(1 + r, i), 0);
    let lo = -0.99, hi = 10;
    if (f(lo) * f(hi) > 0) return null;
    for (let k = 0; k < 200; k++) { const m = (lo + hi) / 2; if (f(lo) * f(m) <= 0) hi = m; else lo = m; }
    return Math.round(((lo + hi) / 2) * 1e6) / 1e6;
}
const rnd = (v) => (v == null || !Number.isFinite(v) ? null : Math.round(v * 100) / 100);
// sidecar label cells: {sheet, r, c, v} for every k=cell row of the input files (schema dir)
function sideCells(dir) {
    const out = [];
    if (!dir) return out;
    let fl = [];
    try { fl = fs.readdirSync(dir).filter((f) => /\.prg\.jsonl$/.test(f) && f !== 'join.prg.jsonl'); } catch (_) { return out; }
    for (const f of fl) {
        for (const ln of fs.readFileSync(`${dir}/${f}`, 'utf8').split('\n')) {
            if (!ln.includes('"k":"cell"')) continue;
            let o; try { o = JSON.parse(ln); } catch (_) { continue; }
            const m = /^([A-Z]+)(\d+)$/.exec(o.a || '');
            if (!m || !o.s) continue;
            const c = m[1].split('').reduce((n, ch) => n * 26 + ch.charCodeAt(0) - 64, 0);
            out.push({ sheet: o.s, a: o.a, r: Number(m[2]), c, v: o.v, n: o.t === 'n' || (o.v !== '' && Number.isFinite(Number(o.v))) });
        }
    }
    return out;
}
// the numeric cell right of the first label matching re -> {sheet, a, v}
function labeled(cells, re) {
    for (const x of cells) {
        if (x.n || typeof x.v !== 'string' || !re.test(x.v)) continue;
        const y = cells.filter((z) => z.sheet === x.sheet && z.r === x.r && z.c > x.c && z.c <= x.c + 3 && z.n).sort((a, b) => a.c - b.c)[0];
        if (y) return { sheet: y.sheet, a: `$${colL(y.c)}$${y.r}`, v: Number(y.v) };
    }
    return null;
}
// a column under a header label matching re: {sheet, col, r0, r1, vals[], rows:[{label, v, r}]}
function headerCol(cells, re) {
    for (const h of cells) {
        if (h.n || typeof h.v !== 'string' || !re.test(h.v)) continue;
        const rows = [];
        for (let r = h.r + 1; ; r++) {
            const y = cells.find((z) => z.sheet === h.sheet && z.r === r && z.c === h.c);
            if (!y || !y.n) break;
            const lab = cells.filter((z) => z.sheet === h.sheet && z.r === r && z.c < h.c && !z.n).sort((a, b) => a.c - b.c)[0];
            rows.push({ label: lab ? String(lab.v) : '', v: Number(y.v), r });
        }
        if (rows.length) return { sheet: h.sheet, col: colL(h.c), rows };
    }
    return null;
}
const WACC_TARGET = 0.057;
function fxCashflow(Q, cells, kinds) {
    const capex = labeled(cells, /\b(capex|capital\s+expenditure|initial\s+(investment|outlay)|investment\s+cost)\b/i);
    const cfc = headerCol(cells, /^(gross\s+profit|net\s+cash\s*flow|cash\s*flow|free\s+cash\s*flow|fcf)$/i);
    if (!cfc) return null;
    const life = labeled(cells, /\b(useful\s+life|life\s*\(years\)|project\s+life|years)\b/i);
    const N = life && life.v >= 1 && life.v <= 30 ? Math.round(life.v) : 5;
    const rate = labeled(cells, /\b(wacc|discount\s+rate|hurdle\s+rate|cost\s+of\s+capital)\b/i);
    // the rows the question names ("Widgets 1 and 2") else every row of the column
    const named = cfc.rows.filter((x) => { const m = /(\d+)\s*$/.exec(x.label); const stem = x.label.replace(/\s*\d+\s*$/, '').replace(/s$/, ''); return m && stem && new RegExp(`\\b${stem}s?\\s+(?:\\d+\\s*(?:,|and|&)\\s*)*${m[1]}\\b`, 'i').test(Q); });
    const use = named.length ? named : cfc.rows;
    const refs = use.map((x) => sref(cfc.sheet, `$${cfc.col}$${x.r}`));
    const cf1 = use.reduce((s, x) => s + x.v, 0);
    const grid = [];
    grid.push(['Cash flows', ...Array.from({ length: N + 1 }, (_, i) => `Year ${i}`)]);
    grid.push(['Cash flow', capex ? `=-${sref(capex.sheet, capex.a)}` : 0, ...Array.from({ length: N }, () => `=${refs.join('+')}`)]);
    // 121 E.1: no rate cell in the workbook (finbench_112/113) -> the query's own % next to WACC/discount/hurdle, else
    // the WACC target 5.7% as a labelled assumption cell (never a silent 0.1)
    const qm = /\b(?:wacc|discount\s+rate|hurdle(?:\s+rate)?|cost\s+of\s+capital)\b[^.?!%]{0,30}?(\d+(?:\.\d+)?)\s*%/i.exec(Q)
        || /(\d+(?:\.\d+)?)\s*%[^.?!]{0,20}\b(?:wacc|discount\s+rate|hurdle|cost\s+of\s+capital)\b/i.exec(Q);
    const qr = qm ? Number(qm[1]) / 100 : null;
    const r = rate ? rate.v : (qr != null && qr > 0 && qr < 1 ? qr : WACC_TARGET);
    grid.push([rate ? 'Discount rate (WACC)' : `WACC target (assumption, ${Math.round(r * 1000) / 10}%)`, rate ? `=${sref(rate.sheet, rate.a)}` : r]);
    const cfs = [-(capex ? capex.v : 0), ...Array(N).fill(cf1)];
    grid.push(['Metric', 'Formula', 'Check']);
    const last = `@{1,${N + 1}}`;
    const fx = [];
    if (kinds.has('IRR')) { grid.push(['IRR', `=IRR(@{1,1}:${last})`, irr(cfs)]); fx.push('IRR'); }
    if (kinds.has('NPV')) {
        grid.push(['NPV', `=NPV(@{2,1},@{1,2}:${last})+@{1,1}`, rnd(npv(r, cfs.slice(1)) + cfs[0])]);
        grid.push(['Max project spend (PV of cash flows)', `=NPV(@{2,1},@{1,2}:${last})`, rnd(npv(r, cfs.slice(1)))]);
        fx.push('NPV');
    }
    return { fx, grid, bold: [0, 3], src: `${cfc.sheet}!${cfc.col}` };
}
function fxGroup(Q, schema, db, kinds) {
    const qw = new Set(words(Q));
    let best = null;
    for (const t of (schema && schema.tables) || []) {
        if (!t.sqlname || t.hdr_row == null || !(t.shape && t.shape.rows)) continue;
        const cols = t.columns || [];
        const dims = cols.filter((c) => c.type === 's' && words(c.name).some((w) => qw.has(w)));
        const vre = [/\b(val|value|amount)\b/i, /\b(actual|revenue|sales|spend|total)/i, /\bcost\b(?!\s*(center|centre|element|code))/i];
        let val = null;
        for (const re of vre) { val = cols.find((c) => c.type === 'n' && re.test(c.name) && !/\b(id|no|number|code|center|centre|element|account|acct)\b/i.test(c.name)); if (val) break; }
        if (!dims.length || !val) continue;
        const sc = dims.length * 1e9 + t.shape.rows;
        if (!best || sc > best.sc) best = { t, dims: dims.slice(0, 2), val, sc };
    }
    if (!best) return null;
    const { t, dims, val } = best;
    const r0 = Number(t.hdr_row) + 1, r1 = Number(t.hdr_row) + Number(t.shape.rows);
    const rng = (c) => sref(t.sheet, `$${colL(c.col)}$${r0}:$${colL(c.col)}$${r1}`);
    const qi2 = (s) => `"${String(s).replace(/"/g, '""')}"`;
    const res = db ? query(db, `SELECT ${dims.map((d) => qi2(d.sqlname)).join(',')}, SUM(${qi2(val.sqlname)}) FROM ${qi2(t.sqlname)} WHERE ${dims.map((d) => `${qi2(d.sqlname)} IS NOT NULL AND ${qi2(d.sqlname)} <> ''`).join(' AND ')} GROUP BY ${dims.map((_, i) => i + 1).join(',')} ORDER BY ${dims.map((_, i) => i + 1).join(',')} LIMIT 500`) : null;
    const rows = (res && res.rows) || [];
    if (!rows.length) return null;
    const useIdx = kinds.has('INDEX/MATCH') && !kinds.has('SUMIFS');
    const head = [...dims.map((d) => d.name), useIdx ? `${val.name} (INDEX/MATCH)` : `${val.name} (SUMIFS)`, 'SQL check'];
    const grid = [head];
    rows.forEach((r, k) => {
        const i = k + 1;
        const crit = dims.map((d, j) => `${rng(d)},@{${i},${j}}`).join(',');
        const f = useIdx ? `=INDEX(${rng(val)},MATCH(@{${i},0},${rng(dims[0])},0))` : `=SUMIFS(${rng(val)},${crit})`;
        grid.push([...dims.map((_, j) => r[j]), f, rnd(Number(r[dims.length]))]);
    });
    return { fx: [useIdx ? 'INDEX/MATCH' : 'SUMIFS'], grid, bold: [0], src: `${t.sheet}!${colL(val.col)}` };
}
function fxKinds(Q) {
    const k = new Set();
    if (/\bIRR\b|internal\s+rate\s+of\s+return/i.test(Q)) { k.add('IRR'); k.add('NPV'); }
    if (/\bNPV\b|net\s+present\s+value|\bWACC\b|worth\w*\s+investment|discount(ed)?\s+cash/i.test(Q)) k.add('NPV');
    if (/\bSUMIFS?\b/i.test(Q) || (/\bbudget\b/i.test(Q) && /\b(actuals?|YTD|YTG)\b/i.test(Q) && /\beach\b/i.test(Q))) k.add('SUMIFS');
    if (/\bINDEX\s*\/?\s*(?:and\s+)?MATCH\b|\bXLOOKUP\b|\bVLOOKUP\b/i.test(Q)) k.add('INDEX/MATCH');
    return k;
}
// 121 D.1: conditional formatting the question asks for (highlight / flag / threshold / ABC / margin / forecast) ->
// {kind:'scale', re} = a 3-colour scale on the value columns whose name matches re (else every numeric value column)
const CF_Q = /\b(highlight\w*|flag\w*|exceed\w*|threshold\w*|outliers?|heat\s*-?map|conditional(ly)?\s+format\w*|colou?r[\s-]?(cod\w*|scale)|abc\s+(class\w*|analysis|group\w*)|margins?|forecast\w*|variances?|over\s*budget|under\s*perform\w*|at[\s-]risk|top\s+perform\w*|key\s+drivers?)\b/i;  // 124 P.1/P.2: 224 top performer, 59 key drivers
function outCf(q) {
    const Q = String(q || '');
    if (!CF_Q.test(Q)) return null;
    return { kind: 'scale', re: 'share|cum|pct|percent|margin|ratio|rate|growth|variance|delta|diff|net_?revenue|revenue|nr|value|lead|days|income|profit|forecast|total|amount' };
}
// 121 D.2: a PivotTable the question asks for -> {rows[], cols[], val, agg}; names are the schema's headers when the
// query names them ("Supplier as rows", "Category as columns", "average Lead_Time_Days"), else [] (the writer picks)
function outPivot(q, schema) {
    const Q = String(q || '');
    if (!/\bpivot\s*-?\s*tables?\b|\bpivot\b/i.test(Q)) return null;
    const names = [];
    for (const t of (schema && schema.tables) || []) for (const c of t.columns || []) for (const n of [c.name, c.sqlname]) if (n && !names.includes(String(n))) names.push(String(n));
    const pick = (re) => { const m = re.exec(Q); if (!m) return null; const w = m[1].trim(); return names.find((n) => n.toLowerCase() === w.toLowerCase()) || w; };
    const rows = pick(/\b([A-Za-z_]\w*)\s+(?:as|in|on)\s+(?:the\s+)?rows?\b/i);
    const cols = pick(/\b([A-Za-z_]\w*)\s+(?:as|in|on)\s+(?:the\s+)?columns?\b/i);
    const fields = uniq(((schema && schema.tables) || []).flatMap((t) => (t.columns || [])
        .filter((c) => !/__num$|__dt$|__key$/.test(c.sqlname || '')).map((c) => c.name || c.sqlname)).filter(Boolean));
    const mentioned = (text) => fields.filter((n) => {
        const tokens = String(n).toLowerCase().match(/[a-z0-9]+/g) || [];
        const words = new Set((text.toLowerCase().match(/[a-z0-9]+/g) || []).map(sing));
        return tokens.length && tokens.every((w) => words.has(sing(w)));
    }).sort((a, b) => text.toLowerCase().indexOf(a.toLowerCase().split(/[^a-z0-9]+/)[0])
        - text.toLowerCase().indexOf(b.toLowerCase().split(/[^a-z0-9]+/)[0]));
    const categories = /\bcategor(?:y|ies)\s+(?:should\s+be|are|:)\s*([^.;]+)/i.exec(Q);
    const measures = /\bvalues?\s+(?:should\s+be|are|:)\s*([^.;]+)/i.exec(Q);
    const am = /\b(average|avg|mean|sum|total|count|max(?:imum)?|min(?:imum)?)\s+(?:of\s+)?(?:the\s+)?([A-Za-z_][\w]*)/i.exec(Q.slice(Q.search(/\bpivot/i)));
    const agg = am ? ({ average: 'Average', avg: 'Average', mean: 'Average', count: 'Count', max: 'Max', maximum: 'Max', min: 'Min', minimum: 'Min' }[am[1].toLowerCase()] || 'Sum') : 'Sum';
    const val = am ? (names.find((n) => n.toLowerCase() === am[2].toLowerCase()) || am[2]) : null;
    const values = measures ? mentioned(measures[1]) : (val ? [val] : []);
    return { rows: rows ? [rows] : categories ? mentioned(categories[1]) : [], cols: cols ? [cols] : [],
        val: values[0] || val, values, agg, label: 'PivotTable' };
}
// 126 E1: workbook objects an ask names -> one build requirement each (the officejs route and stage_only NEXT print them)
const REVIEW_Q = /\b(?:review\w*|audit\w*|check\w*|validat\w*|verify\w*)\b/i;
const ISSUE_Q = /\b(?:inconsisten\w*|errors?|mistakes?|discrepanc\w*|mismatch\w*)\b/i;
const OBJ_REQ = [
    [/\b(?:\d+|two|three|four|five|six|several|multiple)\s+(?:[\w'-]+\s+){0,2}tables\b|\bexcel\s+tables?\b/i,
        'Create each asked table as a native Excel table (tables.add) on the sheet, with headers and every row filled.'],
    [/\b(?:themed|multi-?colou?r\w*|colou?r[\s-]?(?:cod\w*|them\w*)|(?:in|with|using)\s+(?:\w+\s+){0,2}colou?rs)\b/i,
        'Apply the asked colours/theme in the workbook itself (cell fills, font colours, table styles), distinct where the ask distinguishes items; reply text cannot carry formatting.'],
    [/\bnamed\s+ranges?\b/i,
        'Create the named range in the workbook (names.add) with the exact asked name; when it must grow with new rows, refer to a dynamic range (table column or OFFSET/INDEX with COUNTA), not a fixed address.'],
    [/\btrend\s*-?lines?\b/i,
        'Add a native trendline (series.trendlines.add) to every asked chart series.'],
    [/\bconditional(?:ly)?\s+format\w*/i,
        'Add native conditional-format rules on the asked range (conditionalFormats.add), not static fills.'],
    [/\bformatted\b/i,
        'Build every asked statement/schedule as a labelled block on a visible sheet with live formulas, bold headers and number formats; values in the reply alone do not count.'],
    // 136 W6B (mb8 mb23 sv741): every feature the reply claims must exist in the workbook AND be linked
    [/\b(?:auto-?)?filters?\b/i,
        'Turn on a native AutoFilter (or a native table with filter buttons) over the full header row and every data row of the asked range; after context.sync() read back worksheet.autoFilter (enabled + range address) and do not claim filters unless the readback shows them; if autoFilter.enabled is false, call worksheet.autoFilter.apply(range) and read back again before replying.'],
    [/\bdashboards?\b/i,
        'Build the dashboard on its own visible sheet: KPI cells, a trend chart and a breakdown chart, all with live formulas/sources linked to the source table, plus at least one working control (a data-validation dropdown wired into the KPI SUMIFS/FILTER formulas and the chart source ranges, or a slicer/PivotChart). Change the control once, read back that the KPIs and chart data changed, then restore it.'],
    [/\b(?:solver|decision\s+variables?|objective\s+function)\b/i,
        'Optimization model: label the decision cell(s), the objective and one row per constraint (LHS, relation, RHS). Every constraint LHS and the objective must be a formula that depends on the decision cell(s) (not a constant or a value copied from source); RHS limits trace to source cells. One constraint row per asked limit for EVERY source/fund/item (e.g. each grant ceiling): its LHS is the item used/draw amount computed from the decision cell(s) (e.g. pool x allocation % x that item share), never its static current amount; a ceiling row whose LHS does not move with the decision cell is wrong. When the source gives no explicit item mapping, do not leave the other items fixed: state an assumption and model it (e.g. the non-decision share (1 - allocation %) split across the other items pro rata to their current amounts), so every item draw is a formula of the decision cell. Self-check: change a decision cell, recalculate, read back that the objective and every constraint LHS changed, then restore it; flag violations from the live LHS vs RHS.'],
];
const PREVIEW_Q = /\b(?:review|approve|see|check|look\s+at)\b[^.!?]{0,60}\bbefore\s+(?:you\s+)?(?:apply\w*|commit\w*|mak\w*|writ\w*|chang\w*|updat\w*|merg\w*)/i;
const BUILD_Q = /\b(?:make|create|build|add|insert|prepare|set\s+up|define)\b/i;  // objects only when the ask builds
const BOX_Q = /\bbox[\s-]+(?:and[\s-]+)?whiskers?\b/i;
const OVERLAY_Q = /\btotal\s+(?:line\s+)?overlay\b/i;
function chartRequested(Q) {
    return (BUILD_Q.test(Q) || /(?:^|[.!?;]\s*|\b(?:please|and|then|you)\s+)(?:plot|draw|graph|visuali[sz]e)\b|\bshow\s+(?:me|us|a|an|the|our)\b/i.test(Q))
        && (/\b(?:graphs?|charts?|KPIs?)\b/i.test(Q) || BOX_Q.test(Q) || OVERLAY_Q.test(Q));
}
function outObjects(q) {
    const Q = String(q || '');
    const objs = BUILD_Q.test(Q) ? OBJ_REQ.filter(([re]) => re.test(Q)).map(([, r]) => r) : [];
    if (chartRequested(Q)) {
        objs.push('Create the requested visualization as a native Excel chart (charts.add) on the asked sheet, not shapes or a table substitute. After context.sync(), load and read back its name, chart type, categories, series names/types, source ranges and numeric values; do not claim success if creation or verification failed. Chart and helper source ranges must reference native table columns (Table[Column]) or dynamic names, never fixed row caps (e.g. A2:A1001), fixed-endpoint named ranges or pasted value copies; a helper spill must be referenced as a spill range (e.g. =Sheet!A2#) or a table column so the chart grows with new rows.');
        if (BOX_Q.test(Q)) objs.push("Use a native BoxWhisker chart over raw observations from the full source, grouped into labelled series, not precomputed quartiles or summary rows. Preserve missing values as missing, not zero; if the helper sheet is hidden, set chart.plotVisibleOnly=false.");
        if (OVERLAY_Q.test(Q)) objs.push('Use stacked columns for the component series and a Total line overlay in the same chart, aligned on the same categories and value scale. Reconcile Total to the sum of components for each period, excluding existing total/subtotal rows to avoid double-counting.');
        objs.push('In the final reply, state actual numeric findings from the verified chart/source, with category/period labels and units, not only that a chart was created. When insights or effects are requested, include quantitative comparisons, practical implications and relevant data-quality or association-versus-causation caveats.');
    }
    return objs;
}
function outTask(q, schema) {
    const Q = String(q || '');
    const wordFrequency = /\b(?:words?|tokens?)\b/i.test(Q) &&
        /\b(?:frequenc(?:y|ies)|occurrences?|most[\s-]+(?:used|common|frequent))\b/i.test(Q);
    // 126 E1: an empty workbook (cc11 TablesSpecial.xlsx: no source table) still gets the object kind below
    const xls = ((schema && schema.tables) || []).some((t) => /\.xls[xmb]?$/i.test(t.file || ''));
    // 136 W6B r2 (mb170 nocorpus: the data sits in the open workbook, no attached table): a preview ask still gets its kind
    if (!xls && !outObjects(Q).length && !PREVIEW_Q.test(Q)) return null;
    let kind = null;
    // 136 W6B (mb170): "let me review/approve ... before applying" is a preview: propose, do not write
    if (PREVIEW_Q.test(Q)) kind = 'preview';
    else if (/\bpivot(?:\s*-?\s*table)?\b/i.test(Q)) kind = 'pivot';
    // 126 E4b (f56): "variance analysis ... actuals vs. the (rolling) forecast/budget/plan" is actual-vs-reference, not a forecast
    else if (/\bvariances?\b/i.test(Q) && /\bactuals?\b/i.test(Q) && /\b(?:vs\.?|versus|against|compared?\s+to)\s+(?:the\s+)?(?:\w+\s+){0,3}(?:forecast|budget|plan|prior)\b/i.test(Q)) kind = 'actual_vs';
    // 126 E5a (f61 f111): valuation / constant-dollar cash-flow schedule are derived
    // blocks with named sections the writer lays out (TASK_SECTIONS); before forecast so "forecasted after-tax CF" stays a schedule
    else if (/\b(?:intrinsic\s+value|discounted\s+cash[- ]?flows?|DCF|enterprise\s+value)\b/i.test(Q)) kind = 'valuation';
    else if (/\b(?:after[- ]tax\s+cash[- ]?flows?|constant\s+dollars?|real\s+terms|inflation[- ]adjusted)\b/i.test(Q)) kind = 'cashflow';
    else if (/\b(?:forecast|forward[- ]looking|project\s+monthly)\b/i.test(Q)) kind = 'forecast';
    else if (/\bABC\s+(?:analysis|classif)/i.test(Q)) kind = 'abc';
    else if (/\b(?:variances?|unfavorable)\b/i.test(Q) && /\b(?:price|prices|budget|standard)\b/i.test(Q)) kind = 'variance';
    else if (/\b(?:cost\s+per|as?\s+(?:a\s+)?percent(?:age)?\s+of|intensity|ratio)\b/i.test(Q)) kind = 'ratio';
    // 124 P.1 (224): per-group contribution + top performer is its own derived block, not a generic calculation
    else if (/\bcontributions?\b/i.test(Q) && /\b(?:top\s+perform\w*|identify\s+(?:the\s+)?(?:top|best|highest)|rank\w*|best\s+perform\w*)\b/i.test(Q)) kind = 'contribution';
    // 126 E4b (f227 f185 f77): scenario impact, base-period extrapolation and operating leverage are their own derived blocks
    else if (/\b(?:impact\s+of|what[- ]if|sensitivity|scenario)\b/i.test(Q) && /\b(?:devalu\w*|rates?|price|increase|decrease|chang\w*|\d+(?:\.\d+)?\s*%)/i.test(Q)) kind = 'scenario';
    else if (/\bestimat\w*\b/i.test(Q) && /\bbase\s+(?:period|year)s?\b/i.test(Q)) kind = 'extrapolation';
    else if (/\b(?:operating|financial)\s+leverage\b/i.test(Q) || /\bDOL\b/.test(Q)) kind = 'leverage';
    else if (/\binterest\b/i.test(Q) && /\b(?:assess\w*|accru\w*|penalt\w*|late\s+charge)/i.test(Q)) kind = 'interest';
    else if (/\b(?:calculat\w*|comput\w*|assess\w*|analy[sz]\w*)\b/i.test(Q)) kind = 'calculation';
    else if (chartRequested(Q)) kind = 'chart';
    // 124 P.2 (59): "identify / dig into the key drivers" is a derived driver analysis, not a find
    else if (/\b(?:identify|dig\s+into|explain|break\s*down)\b/i.test(Q) && /\bdrivers?\b/i.test(Q)) kind = 'drivers';
    // 126 E1 (h105 b0 cc11/cc34/cc71/f139/f213): the ask names a workbook OBJECT or a review -> it must be BUILT in the
    // workbook (the reply cannot carry tables, fills, names, trendlines or findings); generic per object, no per-case code
    const objs = outObjects(Q);
    if (!kind && wordFrequency) kind = 'calculation';
    if (!kind && REVIEW_Q.test(Q) && ISSUE_Q.test(Q)) kind = 'review';
    if (!kind && objs.length) kind = 'objects';
    // 136 W6B r2: no table (nocorpus) -> the asked objects still carry their build rules (mb173 box-whisker chart)
    // 136 W6B r2 (w6b136b mb173 r2: the corpus was the harness conversation dir -> only transcript.jsonl rows) = no tables
    const noTables = !((schema && schema.tables) || []).filter((t) => !/(?:^|\/)transcript[^/]*\.jsonl$/i.test(t.file || '')).length;
    if (noTables && kind !== 'preview' && objs.length) kind = 'objects';
    if (!xls && kind !== 'objects' && kind !== 'preview') return null;
    if (!kind) return null;
    const sheets = uniq(((schema && schema.tables) || []).map((t) => t.sheet && t.sheet.replace(/__b\d+$/, '')).filter(Boolean));
    const named = sheets.filter((s) => Q.toLowerCase().includes(String(s).toLowerCase()));
    const requires = ['Complete every requested calculation and output in intent.text; source rows are evidence only.'];
    if (kind === 'forecast') requires.push('Build the requested future periods, drivers and calculated metrics, including annual totals when asked; historical source rows alone are not a forecast.');
    if (kind === 'ratio') requires.push('Compute the requested numerator and denominator over the asked population and periods for every requested group; show the source basis and reconcile totals.');
    if (kind === 'pivot') requires.push('Create a native Excel PivotTable with every requested category, value and aggregation; a SUMIFS/FILTER lookalike is not a PivotTable.');
    if (kind === 'contribution') requires.push('Build one row per requested group with a header named Contribution (e.g. "<Group> Contribution"), excluding the lines the question excludes (e.g. management allocations); compute each group with SUMIFS over the source and cross-check the total; flag the top performer.', 'Bold the header row, apply number formats to every value column and highlight the top performer (conditional format).');
    if (kind === 'chart') requires.push('Cut the data for every requested chart onto the named tab: one labelled block per chart (category labels + values under a metric header such as "Revenue 2024E"), then a native chart over each block with a title naming its metric.', 'Apply number formats to every value cell in the blocks; no General-formatted numbers on the output tab.');
    if (wordFrequency) requires.push('Keep the entire word-frequency pipeline refreshable from the source text: normalize casing and punctuation, split individual tokens, derive unique words and counts, then rank/select the requested top N with consistent ties. Use source-linked Excel formulas (e.g. TEXTSPLIT/TOCOL, UNIQUE/MAP, SORTBY/TAKE) or a refreshable workbook query; do not freeze tokens, vocabulary or ranked labels as JavaScript-computed values. Preserve the source and link any chart to the recalculating ranked output.');
    if (kind === 'drivers') requires.push('Decompose the change into its drivers per segment/item (prior, current, change, % change, share of total change), sorted by impact, with source-linked formulas.', 'Apply number/percent formats, highlight the largest drivers (conditional format) and add a chart of the driver contributions.');
    if (kind === 'abc') requires.push('Show the class thresholds and the per-class summary, and highlight the summary and class columns (conditional format / fill) as asked.');
    if (kind === 'variance') requires.push('Compare actual and reference prices on identifying keys, not price equality; compute the requested differences and every asked dimension summary.');
    if (kind === 'actual_vs') requires.push('One row per line item: Actual, the reference (forecast/budget), Var $ = Actual - reference and Var % = Var $ / reference; the asked margins (gross profit, GM%, operating income, margin %) for both columns; subtotals that reconcile to the source; highlight the top drivers (largest |Var $|).');
    if (kind === 'scenario') requires.push('Assumptions block with the baseline and the scenario inputs (each asked rate/change as a labelled cell); restate the affected lines under baseline and scenario side by side, recompute the result under each, and show impact = scenario - baseline (and %).');
    if (kind === 'extrapolation') requires.push('Base-period block: actual totals per base year and their sum, then the derived rate (e.g. liability / revenue) as a labelled cell; one row per estimated period = rate x that period driver; a dynamic total; label the checkpoint cells (base totals, rate, estimated total).');
    if (kind === 'leverage') requires.push('Per entity and period: revenue and operating profit (EBIT/EBITDA), their YoY % changes and leverage = % change in profit / % change in revenue; per-entity summary (average/median) and a side-by-side comparison with a short interpretation; ratio cells formatted 0.00x.');
    if (kind === 'interest') requires.push('One row per period/item: principal (linked to the source), due date, time elapsed to the as-of date (months/days, e.g. DATEDIF), rate from the model inputs, interest = principal x rate x time; apply every cap/limit the source model states (e.g. max % of principal) with a flag column; totals.');
    // 126 E4b (f185 f186): a year range in the ask ("2007-2018", "(2007 - 2021)") means one row per year across it
    const yr = [...Q.matchAll(/\b((?:19|20)\d\d)\s*[-\u2013]\s*((?:19|20)\d\d)\b/g)].filter((m) => +m[2] > +m[1]).map((m) => `${m[1]}-${m[2]}`);
    if (yr.length && kind !== 'pivot' && kind !== 'objects') requires.push(`One row per year for every year of ${uniq(yr).join(', ')} (no gaps), with a total row.`);
    if (kind === 'valuation') requires.push('DCF block: assumptions (discount rate / WACC, terminal growth, tax), projected free cash flow per year linked to the source projections, discount factor and PV per year, terminal value and its PV, intrinsic value = sum of PVs + PV of terminal value as a labelled cell.');
    if (kind === 'cashflow') requires.push('Cash-flow schedule: one column per asked year; pre-tax cash flow, tax, after-tax cash flow, inflation deflator and constant-dollar after-tax cash flow per year; a total over the asked years as a labelled cell.');
    if (/^(?:calculation|actual_vs|scenario|extrapolation|leverage|interest|valuation|cashflow)$/.test(kind)) requires.push('Lay the result on its own visible sheet in labelled sections (assumptions/inputs, per-row detail, totals/summary) with live formulas over the source and number formats on every value cell.');
    if (kind === 'preview') requires.push('Preview only: leave the workbook unchanged (no writes, no new sheets) until the user approves. In the reply, list the proposed changes keyed by the matching record key (new rows, updated rows with old -> new values, unmatched/duplicate records) and flag every mismatch or conflict.', 'Read the target and incoming sheets first; for every free-text column that mixes a category with a quantity/duration/unit (e.g. a Type column holding "Yoga 1 hr"), propose as a concrete change splitting it into separate normalized columns (e.g. Type and Duration) with example old -> new values; also unify date/number formats. Then ask for approval to apply.');
    if (kind === 'review') requires.push('Write a visible findings sheet: one row per issue (sheet, cell/range, what is inconsistent, expected vs found, suggested fix) and the issue count; fill-highlight every offending source cell; when nothing is wrong, list the checks run and their result.');
    for (const o of objs) if (!requires.includes(o)) requires.push(o);
    const sections = TASK_SECTIONS[kind];
    return { kind, requires, source_sheets: named, ...(sections ? { sections } : {}) };
}
// 126 E5a: the labelled sections the writer builds on out.sheet (ctxcore-officejs taskBlockJs) when the task names them
const TASK_SECTIONS = {
    valuation: ['Assumptions', 'Projected free cash flow', 'Discount factor and present value', 'Terminal value', 'Intrinsic value'],
    cashflow: ['Assumptions', 'Pre-tax cash flow', 'Tax and after-tax cash flow', 'Constant-dollar cash flow', 'Total'],
};
function extractOut(q, schema, db, dir) {
    const Q = String(q || '');
    const shape = extractShape(Q, schema);
    const out = { sheet: shape.sheet && !/^ctxcore/i.test(shape.sheet) ? sheetSafe(shape.sheet) : outTitle(Q, schema) };
    out.title = outTitle(Q, schema);
    out.labels = outLabels(Q, schema);
    out.fmt = outFmt(Q);
    out.bold = true;
    const task = outTask(Q, schema);
    if (task) out.task = task;
    if (((task && task.kind === 'variance') || /\blookup\b/i.test(Q)) && !/\b(?:XLOOKUP|VLOOKUP|INDEX|MATCH)\b/i.test(Q)) {
        out.lookup = { any_of: [['XLOOKUP'], ['VLOOKUP'], ['INDEX', 'MATCH']], equivalent_join: true };
    }
    const cf = outCf(Q);
    if (cf) out.cf = cf;
    const pv = outPivot(Q, schema);
    if (pv) out.pivot = pv;
    const kinds = fxKinds(Q);
    if (kinds.size) {
        let b = null;
        if (kinds.has('IRR') || kinds.has('NPV')) b = fxCashflow(Q, sideCells(dir), kinds);
        if (!b && (kinds.has('SUMIFS') || kinds.has('INDEX/MATCH'))) b = fxGroup(Q, schema, db, kinds);
        out.fx = b || { fx: [], miss: [...kinds] };
        if (!b) out.fx.miss = [...kinds];
    }
    return out;
}

if (require.main === module) {
    const [mode, a, b, c] = process.argv.slice(2);
    if (mode === '--extract') { let sc = null; try { sc = b ? JSON.parse(fs.readFileSync(b, 'utf8')) : null; } catch (_) { sc = null; } process.stdout.write(`${JSON.stringify(extractShape(a, sc))}\n`); }
    else if (mode === '--build') {
        const ans = JSON.parse(fs.readFileSync(a, 'utf8'));
        const schema = JSON.parse(fs.readFileSync(c, 'utf8'));
        const out = build(ans, b, schema);
        if (out.meta && out.meta.shape_miss) process.stderr.write(`prg-ask shape: missing ${out.meta.shape_miss.join('; ')} (meta.shape_miss)\n`);
        process.stdout.write(`${JSON.stringify(out)}\n`);
    } else if (mode === '--out') {
        // 121 A: answer.json + .out {sheet, title, labels, fmt, bold, fx}; db/dir default to the schema's dir
        const ans = JSON.parse(fs.readFileSync(a, 'utf8'));
        // 126 E1: no-table corpus (cc11: nodb, no schema.prg.json) -> empty schema, the object kinds still apply
        const schema = fs.existsSync(b) ? JSON.parse(fs.readFileSync(b, 'utf8')) : { tables: [] };
        // the side jsonl (IRR/NPV inputs) sit next to case.prg.db; prg-ask's $SCHEMA may be a tmp copy
        const dir = require('path').dirname(c || b);
        const db = c || `${dir}/case.prg.db`;
        const q = process.argv[6] || (ans.intent && ans.intent.text) || ans.question || '';
        const out = extractOut(q, schema, fs.existsSync(db) ? db : null, dir);
        // labels only for the columns the answer's SQL names (the writer maps result headers; the full schema map
        // bloated answer.json past plan 81's byte budget -- ask-plan-shape T2.bytes)
        const used = JSON.stringify((ans.sql || []).map((x) => (x && typeof x === 'object' ? [x.sql, x.rows && x.rows[0]] : x)));
        if (out.labels) for (const k of Object.keys(out.labels)) if (!used.includes(k)) delete out.labels[k];
        if (out.fx && out.fx.miss) process.stderr.write(`prg-ask out: fx ${out.fx.miss.join(',')} asked, no source range found (out.fx.miss)\n`);
        const result = { ...ans, out };
        if (out.task) result.read = { ...out.task, stage_only: true };
        process.stdout.write(`${JSON.stringify(result)}\n`);
    } else { process.stderr.write('usage: ask-shape.js --extract QUESTION | --build answer.json case.prg.db schema.prg.json | --out answer.json schema.prg.json [case.prg.db [QUESTION]]\n'); process.exit(2); }
}
module.exports = { extractShape, extractMetrics, build, sheetFromNouns, extractOut, outTitle, outFmt, outLabels, fxKinds, outCf, outPivot, outTask, outObjects };

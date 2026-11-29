#!/usr/bin/env node
// plan 53 M.2/M.3: answer.json cells[] <-> groups[] (grouped meta + source-row dedup).
// Verbatim port of OA agents/excel-agent/src/prompts/1.0.0/scripts/ctxcore-officejs.js compactCells/expandGroups
// (OA 4fd1bf031b0; that file's header comment above compactCells is the shape doc).
// Contract: expandGroups({groups: compactCells(cells)}) deep-equals cells.  test/ask-groups.test.sh checks both copies agree.
// usage: ask-groups.js --compact|--expand < answer.json > answer.json   (other shape passes through unchanged)
'use strict';
const ADDR = /^([A-Z]+)(\d+)$/;
const wantA = (g, i, n) => (g.L[i] && n != null ? `${g.L[i]}${n}` : undefined);
const wantAt = (g, i, n) => (g.AC && g.AC[i] != null && n != null ? { tbl: g.T, r: n, c: g.AC[i] } : undefined);

function slotOf(x, g, i, n) {
    const a = wantA(g, i, n);
    const at = wantAt(g, i, n);
    const atOk = JSON.stringify(x.at) === JSON.stringify(at);
    if (typeof x.v === 'string' && x.a === a && atOk && x.f === undefined && x.fo === undefined) return x.v;
    const o = { v: x.v };
    if (x.f !== undefined) o.f = x.f; // OA 54 B.3: formula body rides in the slot object
    if (x.fo !== undefined) o.fo = x.fo; // plan 84 C.2: formula reaches outside the answer
    if (x.a !== a) o.a = x.a === undefined ? null : x.a;
    if (!atOk) o.at = x.at === undefined ? null : x.at;
    return o;
}

function compactCells(cells, opts = {}) {
    const dedup = opts.dedup !== false;
    const groups = [];
    const gix = new Map();
    for (const x of cells || []) {
        const k = JSON.stringify([x.q, x.src, x.file, x.sheet]);
        if (!gix.has(k)) { gix.set(k, groups.length); groups.push({ q: x.q, src: x.src, file: x.file, sheet: x.sheet, cells: [] }); }
        groups[gix.get(k)].cells.push(x);
    }
    const seen = new Map(); // file|sheet|n -> [[g, i]..] non-dup rows
    const done = [];
    groups.forEach((grp, gi) => {
        const cs = [...new Set(grp.cells.map((x) => x.c))].sort((a, b) => a - b);
        const pos = new Map(cs.map((c, i) => [c, i]));
        const g = { q: grp.q, src: grp.src, file: grp.file, sheet: grp.sheet, c: cs, cols: cs.map(() => null), L: cs.map(() => null) };
        const AC = cs.map(() => null);
        const byR = new Map();
        for (const x of grp.cells) {
            const i = pos.get(x.c);
            if (g.cols[i] === null) g.cols[i] = x.col;
            const m = typeof x.a === 'string' && ADDR.exec(x.a);
            if (m && g.L[i] === null) g.L[i] = m[1];
            if (x.at && g.T === undefined) g.T = x.at.tbl;
            if (x.at && x.at.tbl === g.T && AC[i] === null) AC[i] = x.at.c;
            if (!byR.has(x.r)) byR.set(x.r, []);
            byR.get(x.r).push(x);
        }
        if (g.T !== undefined) g.AC = AC;
        const rows = [];
        for (const [r, xs] of [...byR].sort((a, b) => a[0] - b[0])) {
            let n = null;
            for (const x of xs) {
                const i = pos.get(x.c);
                const m = typeof x.a === 'string' && ADDR.exec(x.a);
                if (m && m[1] === g.L[i]) { n = Number(m[2]); break; }
                if (x.at && x.at.tbl === g.T && x.at.c === AC[i]) { n = x.at.r; break; }
            }
            const slots = cs.map(() => null);
            for (const x of xs) { const i = pos.get(x.c); slots[i] = slotOf(x, g, i, n); }
            const key = n != null && JSON.stringify([g.file, g.sheet, n]);
            const d = dedup && key ? findDup(done, seen.get(key) || [], g, slots, n) : null;
            if (d) { rows.push([r, n, d]); continue; }
            if (key) { if (!seen.has(key)) seen.set(key, []); seen.get(key).push([gi, rows.length]); }
            rows.push([r, n, ...slots]);
        }
        g.rows = rows;
        done.push(g);
    });
    return done;
}

/** M.3: the cell {v,a,at,f?} a slot stands for, or null. */
function cellOf(g, i, n, s) {
    if (s === null || s === undefined) return null;
    const o = typeof s === 'object' ? s : { v: s };
    const c = { v: o.v, a: 'a' in o ? o.a : wantA(g, i, n), at: 'at' in o ? o.at : wantAt(g, i, n) };
    if ('f' in o) c.f = o.f;
    if ('fo' in o) c.fo = o.fo;
    return c;
}

/** M.3: an earlier non-dup row of the same file/sheet/n carrying every non-rowid cell of this row. */
function findDup(done, cands, g, slots, n) {
    for (const [sg, si] of cands) {
        const G = done[sg];
        const src = G.rows[si].slice(2);
        const x = {};
        let ok = true;
        g.cols.forEach((col, i) => {
            if (!ok) return;
            const j = G.cols.indexOf(col);
            const mine = JSON.stringify(cellOf(g, i, n, slots[i]));
            const theirs = j < 0 ? 'null' : JSON.stringify(cellOf(G, j, n, src[j]));
            if (mine === theirs) return;
            if (col === 'rowid' || slots[i] === null) x[i] = slots[i];
            else ok = false;
        });
        if (ok) return Object.keys(x).length ? { dup: [sg, si], x } : { dup: [sg, si] };
    }
    return null;
}

function expandGroups(answer) {
    if (!answer || !Array.isArray(answer.groups)) return (answer && answer.cells) || [];
    const gs = answer.groups;
    const out = [];
    for (const g of gs) {
        for (const row of g.rows || []) {
            const [r, n] = row;
            let slots = row.slice(2);
            if (slots.length === 1 && slots[0] && slots[0].dup) {
                const { dup: [dg, di], x = {} } = slots[0];
                const G = gs[dg];
                const src = G.rows[di].slice(2);
                slots = g.cols.map((col, i) => {
                    if (i in x) return x[i];
                    const j = G.cols.indexOf(col);
                    const c = j < 0 ? null : cellOf(G, j, n, src[j]);
                    if (!c) return null;
                    const o = { v: c.v };
                    if ('f' in c) o.f = c.f;
                    if ('fo' in c) o.fo = c.fo;
                    if (c.a !== wantA(g, i, n)) o.a = c.a ?? null;
                    if (JSON.stringify(c.at) !== JSON.stringify(wantAt(g, i, n))) o.at = c.at ?? null;
                    return Object.keys(o).length === 1 && typeof o.v === 'string' ? o.v : o;
                });
            }
            slots.forEach((s, i) => {
                if (s === null || s === undefined) return;
                const o = typeof s === 'object' ? s : { v: s };
                const x = { q: g.q, r, c: g.c[i], v: o.v };
                const a = 'a' in o ? o.a : wantA(g, i, n);
                if (a != null) x.a = a;
                if ('f' in o) x.f = o.f;
                if ('fo' in o) x.fo = o.fo;
                Object.assign(x, { src: g.src, col: g.cols[i], file: g.file, sheet: g.sheet });
                const at = 'at' in o ? o.at : wantAt(g, i, n);
                if (at != null) x.at = at;
                out.push(x);
            });
        }
    }
    return out.sort((a, b) => (a.q - b.q) || (a.r - b.r) || (a.c - b.c));
}


if (require.main === module) {
    const mode = process.argv[2];
    if (mode !== '--compact' && mode !== '--expand') { process.stderr.write('usage: ask-groups.js --compact|--expand < answer.json\n'); process.exit(2); }
    const answer = JSON.parse(require('fs').readFileSync(0, 'utf8'));
    let out = answer;
    if (mode === '--compact' && Array.isArray(answer.cells)) { const { cells, ...rest } = answer; out = { ...rest, groups: compactCells(cells) }; }
    if (mode === '--expand' && Array.isArray(answer.groups)) { const { groups, ...rest } = answer; out = { ...rest, cells: expandGroups(answer) }; }
    process.stdout.write(`${JSON.stringify(out)}\n`);
}
module.exports = { compactCells, expandGroups };

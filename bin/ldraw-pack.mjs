#!/usr/bin/env node
// Pack an LDraw scene (.ldr) with every part/sub-part/primitive it uses into ONE self-contained .mpd that three's
// LDrawLoader reads with no further fetches (owner 04:30Z: "a LEGO model set is acceptable too, but it must fit").
// Library: LDraw.org official parts (CC BY 2.0/4.0, attribution in lab/lego/LICENSE.txt).
//   node bin/ldraw-pack.mjs LDRAW_DIR in.ldr out.mpd
// Same search order as three/utils/packLDrawModel.mjs: parts/, p/, models/, parts/s/, p/48/.
import fs from 'fs';
import path from 'path';
const [lib, inFile, outFile] = process.argv.slice(2);
if (!outFile) { console.error('usage: ldraw-pack.mjs LDRAW_DIR in.ldr out.mpd'); process.exit(2); }
const index = new Map();                      // lower-case relative name -> abs path (built once, case-insensitive)
for (const d of ['parts', 'p', 'models', 'parts/s', 'p/48', 'p/8']) {
  const abs = path.join(lib, d);
  if (!fs.existsSync(abs)) continue;
  const pre = d === 'parts/s' ? 's/' : d === 'p/48' ? '48/' : d === 'p/8' ? '8/' : '';
  for (const f of fs.readdirSync(abs)) if (/\.dat$|\.ldr$/i.test(f)) { const k = (pre + f).toLowerCase(); if (!index.has(k)) index.set(k, path.join(abs, f)); }
}
const seen = new Map(); const missing = new Set();
function walk(name) {
  const key = name.replace(/\\/g, '/').toLowerCase();
  if (seen.has(key)) return;
  const abs = index.get(key);
  if (!abs) { missing.add(name); seen.set(key, null); return; }
  const text = fs.readFileSync(abs, 'utf8');
  seen.set(key, text);
  for (const line of text.split(/\r?\n/)) {
    const t = line.trim().split(/\s+/);
    if (t[0] === '1' && t.length >= 15) walk(t.slice(14).join(' '));
  }
}
const scene = fs.readFileSync(inFile, 'utf8');
const subs = [];
for (const line of scene.split(/\r?\n/)) { const t = line.trim().split(/\s+/); if (t[0] === '1' && t.length >= 15) walk(t.slice(14).join(' ')); }
// colours: only the LDConfig !COLOUR lines whose codes the packed files use (LDrawLoader resolves 16/24 itself)
const used = new Set();
for (const t of [scene, ...[...seen.values()].filter(Boolean)]) for (const l of t.split(/\r?\n/)) { const m = /^\s*[1-5]\s+(\d+)/.exec(l); if (m) used.add(m[1]); }
const cfg = fs.readFileSync(path.join(lib, 'LDConfig.ldr'), 'utf8').split(/\r?\n/).filter(l => { const m = /^0 !COLOUR\s+\S+\s+CODE\s+(\d+)/.exec(l); return m && (used.has(m[1]) || m[1] === '16' || m[1] === '24'); });
let out = `0 FILE ${path.basename(inFile)}\n${cfg.join('\n')}\n${scene.trim()}\n`;
for (const [k, text] of seen) if (text != null) {
  let ty = 'Part'; if (k.startsWith('s/')) ty = 'Subpart'; else if (!index.get(k).includes('/parts/')) ty = 'Primitive';
  const fname = k.startsWith('s/') ? 'parts/' + k : /^48\//.test(k) ? 'p/' + k : k;   // LDrawLoader rewrites s/ -> parts/s/, 48/ -> p/48/; 8/ stays 8/ (MEASURED plan 05 C.2: p/8/ -> 'Subobject 8/1-4edge.dat could not be loaded')
  // type-5 lines (optional/conditional edges) are dropped: ~half the bytes of a packed scene, ~1/3 of the parse
  // (plan 05 D.2, MEASURED p_family_home_0: 1.79 -> 0.90 MB, parse 884 -> 561 ms, render PSNR 34.4 dB, 0.6 % pixels)
  out += `\n0 FILE ${fname}\n0 !LDRAW_ORG ${ty}\n` + text.split(/\r?\n/).filter(l => !/^0 !LDRAW_ORG/.test(l) && !/^\s*5\s/.test(l)).join('\n').trim() + '\n';
}
fs.writeFileSync(outFile, out);
console.error(`${outFile}: ${seen.size - missing.size} files, ${(out.length / 1024).toFixed(0)} KB${missing.size ? ', MISSING ' + [...missing].join(' ') : ''}`);

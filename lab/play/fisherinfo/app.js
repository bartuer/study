// faq fisherinfo v2 (owner Feishu 12-15T04:28-04:36Z): ONE logit curve on one plane -- climbing = pushing points along the logit.
// WebGL (three.js ortho) draws the sigmoid theta = sigma(x), its slope I = theta(1-theta) on a twin axis, the 235 real FinBench cases at
// their shrunk theta, a tracked case's Beta posterior band, the H line, the subset window and guards.  Every curve is a ribbon rebuilt
// per frame from the audio clock.  CUES: each sentence lists {anim, en token, zh token}; an animation starts when its token is SPOKEN
// (offset = clip duration x char index / text length, per language) and eases over a fixed audio time.  Things not being talked
// about fade.  LaTeX cards: MathJax SVG at build time, manim Write; one card on screen at a time.  Free pan / zoom; Fit returns.
import * as THREE from './three.module.min.js';

const $ = s => document.querySelector(s);
const TEST = new URLSearchParams(location.search).has('test');
const [scene, script, cardsDoc] = await Promise.all(['scene.json', 'script.json', 'cards/cards.json'].map(f => fetch(f).then(r => r.json())));
const LANGS = ['en', 'zh'];
// owner 12-14T05:35Z (Feishu, translated): "the voice must be unified; English cannot use several TTS" -> ONE voice per language,
// no voice choice: en = Edge en-US-AriaNeural (native English), zh = Aliyun longanhuan (native Mandarin).
const VOICE_OF = { en: 'aliyun', zh: 'aliyun' };   // owner 12-14T05:35Z: one TTS engine for both languages (Aliyun longanhuan_v3.6)
// owner 12-14T04:51Z: two languages -- zh clips live in audio/<voice>-zh/, en in audio/<voice>/ (unchanged)
const AK = (v, l) => l === 'zh' ? `${v}-zh` : v;
const timing = Object.fromEntries(await Promise.all(LANGS.map(l => AK(VOICE_OF[l], l)).map(async k => [k, await fetch(`audio/${k}/timing.json`).then(r => r.json())])));
const S = script.chapters.flatMap(c => c.sentences.map(s => ({ ...s, chapter: c.id, ctitle: c.title, ctitle_zh: c.title_zh || c.title })));
const idx = Object.fromEntries(S.map((s, i) => [s.id, i]));

// ---- timeline (pure) -------------------------------------------------------------------------------------------
const durs = v => S.map(s => timing[AK(v, lang)].clips[s.id].dur);
const starts = v => durs(v).reduce((a, d, i) => (a.push(i ? a[i - 1] + durs(v)[i - 1] : 0), a), []);
const total = v => durs(v).reduce((a, b) => a + b, 0);
function at(v, t) { const st = starts(v); let i = st.length - 1; while (i > 0 && st[i] > t) i--; return { i, off: Math.max(0, t - st[i]) }; }

// ---- renderer + ONE logit plane --------------------------------------------------------------------------------
const canvas = $('#gl'), ov = $('#ov'), g2 = ov.getContext('2d');
const renderer = new THREE.WebGLRenderer({ canvas, antialias: true });
const DPR = Math.min(devicePixelRatio || 1, 2);
renderer.setPixelRatio(DPR);
const world = new THREE.Scene(); world.background = new THREE.Color(0x0b0f14);
const cam = new THREE.OrthographicCamera(-1, 1, 1, -1, -10, 10);
const BLUE = 0x58C4DD, YEL = 0xFFD33D, GRN = 0x83C167, RED = 0xFC6255, PUR = 0xB189F5, GREY = 0x6e7681;
const hex = c => '#' + c.toString(16).padStart(6, '0');
function rrect(w, h, r) {
  const s = new THREE.Shape(), x = -w / 2, y = -h / 2;
  s.moveTo(x + r, y); s.lineTo(x + w - r, y); s.quadraticCurveTo(x + w, y, x + w, y + r); s.lineTo(x + w, y + h - r);
  s.quadraticCurveTo(x + w, y + h, x + w - r, y + h); s.lineTo(x + r, y + h); s.quadraticCurveTo(x, y + h, x, y + h - r);
  s.lineTo(x, y + r); s.quadraticCurveTo(x, y, x + r, y); return s;
}
{ const pts = []; for (let k = -60; k <= 60; k += 2) { pts.push(k, -60, -1, k, 60, -1, -60, k, -1, 60, k, -1); }
  const g = new THREE.BufferGeometry(); g.setAttribute('position', new THREE.Float32BufferAttribute(pts, 3));
  world.add(new THREE.LineSegments(g, new THREE.LineBasicMaterial({ color: 0x1b2633 }))); }
// a polyline drawn as a ribbon of constant SCREEN width (manim stroke), rebuilt every frame from the audio clock
const ribbons = [];
function ribbon(color, N, px = 3.2, z = 0.1, opacity = 1) {
  const pos = new Float32Array(N * 2 * 3), idxs = [];
  for (let k = 0; k < N - 1; k++) { const a = 2 * k; idxs.push(a, a + 1, a + 2, a + 1, a + 3, a + 2); }
  const g = new THREE.BufferGeometry(); g.setAttribute('position', new THREE.BufferAttribute(pos, 3)); g.setIndex(idxs);
  const mat = new THREE.MeshBasicMaterial({ color, transparent: true, opacity, side: THREE.DoubleSide, depthTest: false });
  const mesh = new THREE.Mesh(g, mat); mesh.frustumCulled = false; mesh.renderOrder = z * 10;
  const r = { mesh, mat, g, N, px, z, pts: new Float32Array(N * 2), alpha: opacity,
    set(f) { for (let k = 0; k < N; k++) { const [x, y] = f(k / (N - 1)); r.pts[2 * k] = x; r.pts[2 * k + 1] = y; } return r; },
    create(f, p) { const tip = f(Math.max(0, Math.min(1, p))); return r.set(u => u <= p ? f(u) : tip); },
    build() {
      const w = r.px * view.upp / 2; let nx = 0, ny = 1;
      for (let k = 0; k < N; k++) {
        const a = Math.max(0, k - 1), b = Math.min(N - 1, k + 1), dx = r.pts[2 * b] - r.pts[2 * a], dy = r.pts[2 * b + 1] - r.pts[2 * a + 1], L = Math.hypot(dx, dy);
        if (L > 1e-6) { nx = -dy / L; ny = dx / L; }
        const x = r.pts[2 * k], y = r.pts[2 * k + 1];
        pos.set([x + nx * w, y + ny * w, r.z, x - nx * w, y - ny * w, r.z], 6 * k);
      }
      g.attributes.position.needsUpdate = true; mat.opacity = r.alpha; mesh.visible = r.alpha > 0.01;
    } };
  ribbons.push(r); return r;
}
const dotGeo = new THREE.CircleGeometry(1, 24), dots = [];
function dot(color, px = 7, z = 0.3) {
  const m = new THREE.Mesh(dotGeo, new THREE.MeshBasicMaterial({ color, transparent: true, depthTest: false })); m.renderOrder = z * 10;
  const d = { m, px, x: 0, y: 0, s: 1, alpha: 0 }; m.position.z = z; dots.push(d); world.add(m); return d;
}
const sig = u => 1 / (1 + Math.exp(-u)), logit = p => Math.log(p / (1 - p)), clampx = x => Math.max(-6, Math.min(6, x));
const DELTA = scene.delta, TH = scene.thetas, BA = scene.beta.a, BB = scene.beta.b;
const panels = {};
const P0 = scene.panels[0];
{ const group = new THREE.Group(); world.add(group);
  const [x0, y0, x1, y1] = P0.box;
  const plate = new THREE.Mesh(new THREE.ShapeGeometry(rrect(x1 - x0, y1 - y0, 0.6), 8), new THREE.MeshBasicMaterial({ color: 0x161d27, transparent: true, opacity: 0.75 }));
  plate.position.set((x0 + x1) / 2, (y0 + y1) / 2, -0.5); group.add(plate);
  const X = v => P0.x.w0 + (v - P0.x.min) / (P0.x.max - P0.x.min) * (P0.x.w1 - P0.x.w0), Y = v => P0.y.w0 + v * (P0.y.w1 - P0.y.w0);
  const YI = v => v / P0.i.max * P0.i.h;                                 // twin axis: information I on the same plane
  const ax = [P0.x.w0, 0, 0, P0.x.w1 + 0.3, 0, 0, X(0), 0, 0, X(0), P0.y.w1 + 0.3, 0, P0.x.w1, 0, 0, P0.x.w1, YI(0.25) + 0.3, 0];
  for (const t of P0.x.ticks) ax.push(X(t), -0.12, 0, X(t), 0.12, 0);
  for (const t of P0.y.ticks) ax.push(X(0) - 0.12, Y(t), 0, X(0) + 0.12, Y(t), 0);
  for (const t of P0.i.ticks) ax.push(P0.x.w1 - 0.12, YI(t), 0, P0.x.w1 + 0.12, YI(t), 0);
  const ag = new THREE.BufferGeometry(); ag.setAttribute('position', new THREE.Float32BufferAttribute(ax, 3));
  group.add(new THREE.LineSegments(ag, new THREE.LineBasicMaterial({ color: 0x8b949e })));
  panels.P = { P: P0, group, X, Y, YI, curves: [], dots: [] }; }
const PN = panels.P, X = PN.X, Y = PN.Y, YI = PN.YI;
const addR = r => (PN.curves.push(r), PN.group.add(r.mesh), r);
const fSig = u => { const x = -6 + 12 * u; return [X(x), Y(sig(x))]; };
const fI = u => { const x = -6 + 12 * u, p = sig(x); return [X(x), YI(p * (1 - p))]; };
const sigCurve = addR(ribbon(BLUE, 200, 4)), iCurve = addR(ribbon(GRN, 160, 3, 0.09));
const endI = [dot(GRN, 8, 0.4), dot(GRN, 8, 0.4)];
const endTan = [addR(ribbon(RED, 2, 3, 0.2)), addR(ribbon(RED, 2, 3, 0.2))], midTan = addR(ribbon(YEL, 2, 3, 0.2));
const demo = TH.map(p => ({ p, d: dot(0xffffff, 7, 0.35), ghost: dot(GREY, 5, 0.3), ibar: addR(ribbon(GRN, 2, 5, 0.18)),
  arr: addR(ribbon(0xffffff, 2, 2, 0.2)), bar: addR(ribbon(YEL, 2, 5, 0.22)), halo: addR(ribbon(RED, 40, 2, 0.16)) }));
// the bench: 235 real FinBench it34+ cases (k, n) at their shrunk theta (logit-canvas data, cluster 207.legs/theory/s9.py)
const bench = scene.cases.map(([k, n]) => { const t = (k + BA) / (n + BA + BB); return { k, n, t, x: logit(t), d: dot(GREY, 4.2, 0.26) }; });
const meanI = sh => bench.reduce((a, c) => { const p = sig(c.x + sh); return a + p * (1 - p); }, 0) / bench.length;
const H0 = meanI(0), H1 = meanI(DELTA);
const hLine = addR(ribbon(PUR, 2, 2.4, 0.12)), steepBox = addR(ribbon(YEL, 5, 2, 0.13)), guardBox = addR(ribbon(PUR, 5, 2, 0.13));
const cut = [...bench].sort((a, b) => (b.t * (1 - b.t)) - (a.t * (1 - a.t)))[59].t; const steepX = [Math.min(...bench.filter(c => c.t * (1 - c.t) >= cut * (1 - cut)).map(c => c.x)), Math.max(...bench.filter(c => c.t * (1 - c.t) >= cut * (1 - cut)).map(c => c.x))];
// one tracked case for the Beta story: observed 0/4 -> posterior mean 0.24 -> after 0/14 0.10
const trk = { d: dot(RED, 9, 0.5), raw: dot(GREY, 7, 0.45), band: addR(ribbon(RED, 60, 12, 0.14, 0.35)), ib: addR(ribbon(GRN, 2, 5, 0.46)) };
const bMean = (k, n) => (k + BA) / (n + BA + BB), bSd = (k, n) => { const a = BA + k, b = BB + n - k; return Math.sqrt(a * b / ((a + b) ** 2 * (a + b + 1))); };

// ---- cue clock: each anim starts when the narrator SAYS its token -- offset = clip duration x (char index / length),
// per language; it then eases over DUR s of that sentence's audio time (pauses, seeks and rate-changes with the audio)
const FIRE = {}; S.forEach((s, k) => (s.cues || []).forEach(c => { FIRE[c.anim] = { k, c }; }));
const cueT = (a, l = lang) => { const f = FIRE[a]; if (!f) return 0; const s = S[f.k], txt = l === 'zh' ? s.zh : s.text, tok = f.c[l === 'zh' ? 'zh' : 'en'];
  return timing[AK(VOICE_OF[l], l)].clips[s.id].dur * Math.max(0, txt.indexOf(tok)) / txt.length; };
const DUR = { sig: 2.4, cases: 1.6, ends: 1.4, endsI: 1.2, Ibars: 1.8, mid: 1.2, delta: 1.6, bars: 1.8, flip: 1.2, fisher: 1.4, mid2: 1.2,
  bench: 1.6, Hline: 1.4, Hcount: 1.6, bcount: 1.6, dhat: 1.6, Rcount: 1.8, climb: 2.4, obs: 1.2, obsFlat: 1.2, band: 1.4, slide: 2.0, obsI: 1.0,
  shrink: 1.8, newpos: 2.0, steep: 1.4, guards: 1.4, save: 1.4, loop: 2.4 };
let clockK = 0, clockT = 0;
const started = {};                                     // test hook: audio time at which each cue's anim first moved (live play)
const pr = a => { const f = FIRE[a]; if (!f) return 0; if (f.k < clockK) return 1; if (f.k > clockK) return 0;
  const v = (clockT - cueT(a)) / (DUR[a] || 1.5); if (v > 0 && playing && started[a] == null) started[a] = { at: audio.currentTime, want: cueT(a), rate: audio.playbackRate, lang };
  return v <= 0 ? 0 : smooth(Math.min(1, v)); };
const lerp = (a, b, u) => a + (b - a) * u;
const SI = id => idx[id];                                // sentence-range visibility (fade what is not talked about)
const live = (from, to) => { const k = clockK; return k >= SI(from) && k <= SI(to); };
let alphaT = {}; const fade = (key, on) => { alphaT[key] = (alphaT[key] ?? 0) + ((on ? 1 : 0) - (alphaT[key] ?? 0)) * 0.12; return alphaT[key]; };
let labels = [];
function animate() {
  labels = [];
  const L = (x, y, t, c = '#e6edf3', s = 0.4, al = 'center') => labels.push([x, y, t, c, s, al]);
  const zh = lang === 'zh';
  sigCurve.create(fSig, pr('sig')); sigCurve.alpha = 1;
  if (pr('sig') > 0.8 && clockK <= SI('c1s2')) L(X(2.2), Y(sig(2.2)) - 0.9, 'θ = σ(x)', '#58C4DD', 0.45, 'left');
  // ends: flat tangents, slope 0, I = 0
  const pE = pr('ends'), aE = fade('ends', live('c1s3', 'c1s4'));
  [[-5, 0], [5, 1]].forEach(([x, j]) => { const y = Y(sig(x)), hw = 1.4 * pE; endTan[j].set(u => [X(x) + (u * 2 - 1) * hw, y]); endTan[j].alpha = aE * (pE > 0 ? 1 : 0);
    if (aE > 0.3 && pE > 0.5) L(X(x), y + (j ? -0.55 : 0.6), zh ? (j ? '恒过：斜率 0' : '恒挂：斜率 0') : (j ? 'always-pass: slope 0' : 'always-fail: slope 0'), '#FC6255', 0.38);
    const pEI = pr('endsI'); endI[j].x = X(x); endI[j].y = YI(0) + 0.0; endI[j].alpha = aE * (pEI > 0 ? 1 : 0); endI[j].s = 0.3 + 0.9 * pEI;
    if (aE > 0.3 && pEI > 0.5) L(X(x), y + (j ? -1.15 : 1.2), 'I = 0', '#83C167', 0.42); });
  // I curve (the slope, on the twin axis) and the middle
  const pI = pr('Ibars'); iCurve.create(fI, pI); iCurve.alpha = fade('icurve', clockK >= SI('c1s5') && clockK <= SI('c3s2') || live('c5s1', 'c5s1')) * (pI > 0 ? 1 : 0) * (0.55 + 0.45 * (clockK === SI('c2s4') ? pr('fisher') : 0));
  iCurve.px = 3 + 3 * (clockK === SI('c2s4') ? pr('fisher') : 0);   // 'information': the I curve thickens as it is named
  if (iCurve.alpha > 0.3) L(X(3.6), YI(sig(3.6) * (1 - sig(3.6))) + 0.45, zh ? 'I = θ(1−θ)：斜率' : 'I = θ(1−θ): the slope', '#83C167', 0.36, 'left');
  const pM = Math.max(pr('mid') * fade('m1', live('c1s5', 'c1s5')), pr('mid2') * fade('m2', live('c2s5', 'c2s5')));
  const ks = 0.25 * (P0.y.w1 - P0.y.w0) / ((P0.x.w1 - P0.x.w0) / (P0.x.max - P0.x.min));   // world slope of sigma at 0
  midTan.set(u => [X(0) + (u * 2 - 1) * 1.6, Y(0.5) + ks * (u * 2 - 1) * 1.6]); midTan.alpha = pM;
  if (pM > 0.4) L(X(0) - 0.3, Y(0.5) + 1.1, zh ? '最陡：I = 0.25' : 'steepest: I = 0.25', '#FFD33D', 0.42, 'right');
  // demo cases (2 % .. 98 %)
  const aD = fade('demo', live('c1s2', 'c2s5')), pC = pr('cases'), pDl = pr('delta'), pB = pr('bars'), pF = pr('flip');
  demo.forEach((c, k) => {
    const x0 = logit(c.p), stag = Math.max(0, Math.min(1, pC * 1.6 - k * 0.1)), x = x0 + DELTA * pDl, y = Y(sig(x));
    const I0 = c.p * (1 - c.p);
    c.d.x = X(x); c.d.y = y; c.d.alpha = aD * (stag > 0 ? 1 : 0); c.d.s = 0.5 + 0.5 * stag;
    c.d.m.material.color.setHex(I0 > 0.2 ? YEL : I0 > 0.05 ? GRN : RED);
    c.ghost.x = X(x0); c.ghost.y = Y(c.p); c.ghost.alpha = aD * (pDl > 0 ? 0.8 : 0);
    c.ibar.set(u => [X(x0), YI(u * I0 * pI)]); c.ibar.alpha = aD * fade('ib', live('c1s5', 'c1s5')) * (pI > 0 ? 0.9 : 0);
    c.arr.set(u => [X(x0) + u * (X(x0 + DELTA * pDl) - X(x0)), Y(c.p)]); c.arr.alpha = aD * (pDl > 0 && clockK === SI('c2s1') ? 0.8 : 0);
    const q = sig(x0 + DELTA); c.bar.set(u => [X(x0 + DELTA) , Y(c.p + u * pB * (q - c.p))]); c.bar.alpha = aD * (pB > 0 && clockK === SI('c2s2') ? 1 : 0);
    if (pB > 0.6 && clockK === SI('c2s2') && (k === 3 || k === 5 || k === 1)) L(X(x0 + DELTA) + 0.2, Y((c.p + q) / 2) + 0.2, `+${(100 * (q - c.p)).toFixed(1)}`, '#FFD33D', 0.4, 'left');
    // flip: a coin halo whose radius ~ q = 2I, flickering
    const rr = (0.25 + 2.4 * 2 * I0) * pF * (1 + 0.12 * Math.sin(clockT * 9 + k)); c.halo.set(u => [X(x) + rr * Math.cos(u * 6.2832), y + rr * Math.sin(u * 6.2832)]);
    c.halo.alpha = aD * (pF > 0 && clockK === SI('c2s3') ? 0.85 : 0);
    if (pF > 0.6 && clockK === SI('c2s3') && (k === 3 || k === 5)) L(X(x) + rr + 0.2, y, `q = ${(2 * I0).toFixed(2)}`, '#FC6255', 0.38, 'left');
  });
  if (pr('delta') > 0.3 && clockK === SI('c2s1')) L(X(-3), Y(0.5) + 2.2, zh ? '每个 logit + δ' : 'every logit + δ', '#e6edf3', 0.42);
  // the bench on the curve, H line on the I axis, counts
  const aBn = fade('bench', live('c3s1', 'c3s6') || live('c4s6', 'c5s4')), pBn = pr('bench');
  const shC = DELTA * pr('climb') * (clockK <= SI('c3s6') ? 1 : 0) + DELTA * pr('newpos') + DELTA * 0.5 * pr('loop') * (0.5 - 0.5 * Math.cos(clockT * 2));
  const pSt = pr('steep'), pG = pr('guards');
  bench.forEach((c, k) => { const x = clampx(c.x + shC), p = sig(c.x + shC), I = p * (1 - p);
    c.d.x = X(x); c.d.y = Y(p); c.d.alpha = aBn * Math.max(0, Math.min(1, pBn * 3 - (k % 30) / 15)) * 0.9;
    const inSteep = c.x >= steepX[0] && c.x <= steepX[1], guard = c.t > 0.8;
    c.d.m.material.color.setHex(pSt > 0.3 && inSteep ? YEL : pG > 0.3 && guard ? PUR : I > 0.2 ? 0x9fd18b : I > 0.1 ? 0x6c8f63 : GREY); });
  const Hn = lerp(H0, H1, pr('climb') * (clockK <= SI('c3s6') ? 1 : 0)) * (0.195 / H0), aH = fade('H', live('c3s1', 'c3s6')) * (pr('Hline') > 0 ? 1 : 0);
  hLine.set(u => [X(-6) + u * (X(6) - X(-6)) * pr('Hline'), YI(Hn)]); hLine.alpha = aH;
  if (aH > 0.3) L(X(6) - 0.2, YI(Hn) + 0.35, `H = ${(pr('Hcount') * 0.195 * (Hn / 0.195)).toFixed(3)}${pr('climb') > 0 && clockK === SI('c3s6') ? (zh ? '  ↓ 爬坡后' : '  ↓ after the climb') : ''}`, '#B189F5', 0.46, 'right');
  if (clockK === SI('c3s3') || clockK === SI('c3s4') || clockK === SI('c3s5')) {
    if (pr('bcount') > 0) L(X(-3.4), Y(0.82), `b = ±${(3.2 * pr('bcount')).toFixed(1)}  (242×3)`, '#e6edf3', 0.46);
    if (pr('dhat') > 0) L(X(-3.4), Y(0.72), `Var(δ̂) = 2 / (R·Ī_S)`, '#e6edf3', 0.42);
    if (pr('Rcount') > 0) L(X(-3.4), Y(0.62), (zh ? `R ≈ ${Math.round(1660 * pr('Rcount'))} 次/臂（+3 分）` : `R ≈ ${Math.round(1660 * pr('Rcount'))} runs/arm (+3 pt)`), '#FFD33D', 0.46);
  }
  // Beta: tracked case.  obs 0/4 (on the flat end) -> posterior band -> mean slides to 0.24 -> after 0/14: 0.10, band narrower
  const aT = fade('trk', live('c4s1', 'c4s5')), pS = pr('slide'), pSh = pr('shrink');
  const m = lerp(lerp(0.0015, bMean(0, 4), pS), bMean(0, 14), pSh), sd = lerp(bSd(0, 4), bSd(0, 14), pSh), xm = clampx(logit(m));
  trk.raw.x = X(-6); trk.raw.y = Y(sig(-6)); trk.raw.alpha = aT * (pr('obsFlat') > 0 ? 1 : 0);
  trk.d.x = X(xm); trk.d.y = Y(sig(xm)); trk.d.alpha = aT * (pr('obs') > 0 ? 1 : 0); trk.d.s = 1 + 0.2 * Math.sin(clockT * 4) * (pS > 0 && pS < 1 ? 1 : 0);
  const pBd = pr('band'), lo = Math.max(0.004, m - sd * pBd), hi = Math.min(0.996, m + sd * pBd);
  trk.band.set(u => { const x = clampx(logit(lerp(lo, hi, u))); return [X(x), Y(sig(x))]; }); trk.band.alpha = aT * (pBd > 0 ? 0.4 : 0);
  const Im = m * (1 - m); trk.ib.set(u => [X(xm), YI(u * Im * pr('obsI'))]); trk.ib.alpha = aT * (pr('obsI') > 0 ? 1 : 0);
  if (aT > 0.3 && pr('obs') > 0) L(X(xm) + 0.3, Y(sig(xm)) + 0.8, pS < 0.05 ? (zh ? '观测 0/4 → θ = 0，斜率 0' : 'observed 0/4 → θ = 0, slope 0') : (pSh > 0.5 ? `0/14 → θ̃ = ${m.toFixed(2)}` : `0/4 → θ̃ = ${m.toFixed(2)},  I = ${Im.toFixed(2)}`), '#FC6255', 0.42, 'left');
  if (aT > 0.3 && pBd > 0.5) L(X(xm) + 0.3, Y(sig(xm)) + 1.5, `Beta(${(BA).toFixed(2)} + k, ${(BB).toFixed(2)} + n − k)`, '#e6edf3', 0.38, 'left');
  if (pr('newpos') > 0.3 && clockK === SI('c4s6')) L(X(0), Y(0.97), zh ? '曲线不变，点换位置' : 'same curve, new positions', '#e6edf3', 0.44);
  // subset: steep window + guards
  const aS = fade('sub', live('c5s1', 'c5s3'));
  const box = (r, x0, x1, y0, y1, p) => r.set(u => { const t = u * 4, k = Math.floor(Math.min(3.999, t)), f = t - k; const c = [[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]];
    return [lerp(c[k][0], c[k + 1][0], f * p + 0), lerp(c[k][1], c[k + 1][1], f * p)]; });
  box(steepBox, X(steepX[0]) - 0.2, X(steepX[1]) + 0.2, Y(0.15), Y(0.85), 1); steepBox.alpha = aS * pSt;
  box(guardBox, X(logit(0.8)), X(6) + 0.2, Y(0.78), Y(1) + 0.2, 1); guardBox.alpha = aS * pG;
  if (aS * pSt > 0.4) L(X(steepX[0]) - 0.3, Y(0.6), zh ? '选子集：陡的中间' : 'subset: the steep middle', '#FFD33D', 0.42, 'right');
  if (aS * pG > 0.4) L(X(4.2), Y(1) + 0.6, zh ? '守门 29 个' : '29 guards', '#B189F5', 0.42);
  if (aS * pr('save') > 0.3) L(X(-3.4), Y(0.82), zh ? `最多省 ${Math.round(22 * pr('save'))}%` : `saves ≤ ${Math.round(22 * pr('save'))} %`, '#e6edf3', 0.46);
  if (pr('loop') > 0.2 && clockK === SI('c5s4')) L(X(-3.4), Y(0.82), zh ? '定位 → 选点 → 平移 → 验证' : 'locate → pick → push → verify', '#e6edf3', 0.46);
}
// ---- LaTeX cards (build-time MathJax glyph paths).  ONE card on screen at a time: the latest one the narration reached,
// above the curve (left on desktop, centred and scaled up on phones so its glyphs stay readable) --------------------
let EM = 0.3 / 1000, PAD = 0.38, TITLE = 0.62;
const cards = {};
for (const c of cardsDoc.cards) {
  const [vx, vy] = c.vb, items = c.items.map(it => ({ ...it, path: new Path2D(it.d) }));
  cards[c.id] = { ...c, items, w: 0, h: 0, x: 0, y: 0, mid: null, vx, vy, t: 0, shown: 0, drawn: 0 };
}
function layoutCards() {   // owner 12-15T05:42Z: formulas OVERLAY the plot (top-left, where the sigmoid is low), so the curve fills the screen
  const [x0, , , y1] = P0.box, narrow = innerWidth < 600;
  const room = narrow ? (P0.box[2] - P0.box[0]) * 0.98 : (P0.box[2] - P0.box[0]) * 0.52;   // card may use ~half the panel width
  for (const c of Object.values(cards)) {
    const k = Math.min(room / (c.vb[2] * 0.3 / 1000 + 2 * 0.38), narrow ? 9 : 1.4);
    c.EM = 0.3 / 1000 * k; c.PAD = 0.38 * k; c.TITLE = 0.62 * k;
    c.w = c.vb[2] * c.EM + 2 * c.PAD; c.h = c.vb[3] * c.EM + 2 * c.PAD + c.TITLE;
    c.x = narrow ? (x0 + P0.box[2]) / 2 : x0 + 0.5 + c.w / 2; c.y = narrow ? y1 + 0.3 + c.h / 2 : y1 - 0.4 - c.h / 2; }   // phone: tall screen -> card above the plot
}
const cardOf = s => s.card && cards[s.card];
const cardAt = k => { for (let j = k; j >= 0; j--) if (S[j].card) return cards[S[j].card]; return null; };
// ---- view: camera centre + world units per CSS px; user pan / zoom ---------------------------------------------
let W = innerWidth, H = innerHeight;
const view = { cx: 0, cy: 0, upp: 0.05 };
let camFrom = null, camTo = null, camT0 = 0, camMs = 900, userMoved = false;
const smooth = t => t * t * t * (t * (6 * t - 15) + 10);          // manim's smooth (smootherstep)
function usable() {                       // screen rect between the top bar and the caption bar
  const t = $('#top').getBoundingClientRect().bottom, b = $('#bar').getBoundingClientRect().top;
  return { x0: 8, x1: W - 8, y0: t + 4, y1: Math.max(t + 60, b - 4) };
}
function frameBox(x0, y0, x1, y1) {
  const u = usable(), uw = u.x1 - u.x0, uh = u.y1 - u.y0;
  const upp = Math.max((x1 - x0) / uw, (y1 - y0) / uh, 0.012);
  // put the box centre at the usable rect's centre
  const sx = (u.x0 + u.x1) / 2, sy = (u.y0 + u.y1) / 2;
  return { cx: (x0 + x1) / 2 - (sx - W / 2) * upp, cy: (y0 + y1) / 2 + (sy - H / 2) * upp, upp };
}
function goTo(f, ms = 900) { camFrom = { ...view }; camTo = f; camT0 = performance.now(); camMs = ms; }
const toScreen = (x, y) => [(x - view.cx) / view.upp + W / 2, H / 2 - (y - view.cy) / view.upp];
const toWorld = (sx, sy) => [view.cx + (sx - W / 2) * view.upp, view.cy - (sy - H / 2) * view.upp];
function zoomAt(sx, sy, k) {              // zoom by k about a screen point (that world point stays put)
  const [wx, wy] = toWorld(sx, sy);
  view.upp = Math.min(0.5, Math.max(0.004, view.upp / k));
  view.cx = wx - (sx - W / 2) * view.upp; view.cy = wy + (sy - H / 2) * view.upp;
}
function userTouch() { userMoved = true; camTo = null; $('#fit').hidden = false; }
const ptrs = new Map(); let pinch = null;
ov.addEventListener('pointerdown', e => { ov.setPointerCapture(e.pointerId); ptrs.set(e.pointerId, [e.clientX, e.clientY]);
  if (ptrs.size === 2) { const [a, b] = [...ptrs.values()]; pinch = { d: Math.hypot(a[0] - b[0], a[1] - b[1]), m: [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2] }; } });
ov.addEventListener('pointermove', e => {
  if (!ptrs.has(e.pointerId)) return;
  const prev = ptrs.get(e.pointerId); ptrs.set(e.pointerId, [e.clientX, e.clientY]);
  if (ptrs.size === 1) { view.cx -= (e.clientX - prev[0]) * view.upp; view.cy += (e.clientY - prev[1]) * view.upp; userTouch(); }
  else if (ptrs.size === 2 && pinch) {
    const [a, b] = [...ptrs.values()], d = Math.hypot(a[0] - b[0], a[1] - b[1]), m = [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
    view.cx -= (m[0] - pinch.m[0]) * view.upp; view.cy += (m[1] - pinch.m[1]) * view.upp;
    zoomAt(m[0], m[1], d / Math.max(1, pinch.d)); pinch = { d, m }; userTouch();
  }
});
const up = e => { ptrs.delete(e.pointerId); if (ptrs.size < 2) pinch = null; };
ov.addEventListener('pointerup', up); ov.addEventListener('pointercancel', up);
ov.addEventListener('wheel', e => { e.preventDefault(); zoomAt(e.clientX, e.clientY, Math.exp(-e.deltaY * (e.ctrlKey ? 0.01 : 0.0015))); userTouch(); }, { passive: false });
['gesturestart', 'gesturechange'].forEach(t => document.addEventListener(t, e => e.preventDefault()));   // iOS Safari page zoom

function focusFrame(s) {
  let [x0, y0, x1, y1] = P0.box;
  const c = innerWidth < 600 && cardAt(idx[s.id]); if (c) y1 = Math.max(y1, c.y + c.h / 2);
  const m = 0.4; return frameBox(x0 - m, y0 - m, x1 + m, y1 + m);
}
// ---- focus engine ----------------------------------------------------------------------------------------------
let focusIds = [], activeCard = null;
function applyFocus(s) {
  focusIds = s.focus || [];
  activeCard = cardOf(s) || null;
  const keep = cardAt(idx[s.id]);
  for (const c of Object.values(cards)) c.shown = c === keep ? 1 : 0;
  userMoved = false; $('#fit').hidden = true;
  goTo(focusFrame(s));
}
// ---- audio (the clock) -----------------------------------------------------------------------------------------
const audio = new Audio(); audio.preload = 'auto';
let speed = 1, i = 0, playing = false;
let lang = new URLSearchParams(location.search).get('lang') || localStorage.getItem('arch.lang') || (/^zh/i.test(navigator.language || '') ? 'zh' : 'en');
if (!LANGS.includes(lang)) lang = 'en';
let voice = VOICE_OF[lang];
let capsOn = localStorage.getItem('arch.caps') !== '0';
const TXT = s => lang === 'zh' ? (s.zh || s.text) : s.text, CT = s => lang === 'zh' ? s.ctitle_zh : s.ctitle;
const UI = { en: { title: 'Why the logit slope is the information', chapters: 'Chapters', sent: 'sentences', speed: 'Speed', lang: 'Language', caps: 'Captions', on: 'On', off: 'Off', voice: 'Voice', start: 'Start', hint: 'drag . wheel / pinch', fit: 'Fit' },
             zh: { title: '为什么 logit 斜率就是信息', chapters: '章节', sent: '句', speed: '语速', lang: '语言', caps: '字幕', on: '开', off: '关', voice: '声音', start: '开始', hint: '拖动 . 滚轮 / 双指缩放', fit: '复位' } };
let captionAt = 0, playingAt = 0;
const fmt = t => `${Math.floor(t / 60)}:${String(Math.floor(t % 60)).padStart(2, '0')}`;
function caption(k) {
  const s = S[k];
  $('#cap').textContent = TXT(s); $('#chap').textContent = CT(s);
  document.querySelectorAll('#chapters li').forEach(li => li.classList.toggle('on', li.dataset.c === s.chapter));
  captionAt = performance.now();
}
function load(k, off = 0, autoplay = playing) {
  i = Math.max(0, Math.min(S.length - 1, k));
  const clip = timing[AK(voice, lang)].clips[S[i].id];
  audio.src = `audio/${AK(voice, lang)}/${clip.file}`;
  audio.playbackRate = speed; audio.defaultPlaybackRate = speed;
  if (off) audio.addEventListener('loadedmetadata', () => { try { audio.currentTime = off; } catch {} }, { once: true });
  pendingShow = autoplay ? i : -1;
  if (!autoplay) show(i);
  if (autoplay) audio.play().catch(() => show(i));
}
let pendingShow = -1, showN = 0;
function show(k) { showN++; caption(k); applyFocus(S[k]); }
audio.addEventListener('playing', () => { playingAt = performance.now(); if (pendingShow >= 0) { show(pendingShow); pendingShow = -1; } });
audio.addEventListener('ended', () => { if (i < S.length - 1) load(i + 1, 0, true); else { playing = false; $('#play').innerHTML = '&#9654;'; } });
const gtime = () => starts(voice)[i] + (audio.currentTime || 0);

// ---- controls --------------------------------------------------------------------------------------------------
const ol = $('#chapters');
function buildChapters() {
  ol.textContent = '';
  for (const c of script.chapters) {
    const li = document.createElement('li'); li.dataset.c = c.id;
    li.innerHTML = `${lang === 'zh' ? (c.title_zh || c.title) : c.title}<small>${c.sentences.length} ${UI[lang].sent} . ${fmt(starts(voice)[idx[c.sentences[0].id]])}</small>`;
    li.onclick = () => { jump(c.id); $('#drawer').classList.remove('open'); };
    ol.append(li);
  }
  document.querySelectorAll('#chapters li').forEach(li => li.classList.toggle('on', li.dataset.c === S[i].chapter));
}
function applyUI() {
  const u = UI[lang]; document.documentElement.lang = lang === 'zh' ? 'zh-CN' : 'en';
  document.title = u.title; $('#top h1').textContent = u.title; $('#drawer h2').textContent = u.chapters; $('#hint').textContent = u.hint;
  $('#fit').textContent = u.fit; if ($('#go')) $('#go').innerHTML = `&#9654; ${u.start}`;   // #go is gone after Start
  for (const [k, id] of [['speed', 'lSpeed'], ['lang', 'lLang'], ['caps', 'lCaps']]) $('#' + id).textContent = u[k];
  $('#caps').textContent = capsOn ? u.on : u.off; $('#caps').setAttribute('aria-pressed', String(capsOn));
  $('#cap').hidden = !capsOn; $('#lang').value = lang; buildChapters();
}
buildChapters();
function jump(cid) { const c = script.chapters.find(x => x.id === cid); load(idx[c.sentences[0].id], 0, playing); return S[i].id; }
function setPlaying(p) { playing = p; $('#play').innerHTML = p ? '&#10074;&#10074;' : '&#9654;'; if (p) audio.play().catch(() => {}); else audio.pause(); }
$('#play').onclick = () => setPlaying(!playing);
$('#prev').onclick = () => load(audio.currentTime > 1.5 ? i : i - 1, 0, playing);
$('#next').onclick = () => load(i + 1, 0, playing);
$('#menu').onclick = () => $('#drawer').classList.toggle('open');
$('#fit').onclick = () => { userMoved = false; $('#fit').hidden = true; goTo(focusFrame(S[i]), 600); };
$('#speed').onchange = e => { speed = +e.target.value; audio.playbackRate = speed; audio.defaultPlaybackRate = speed; };
// language switch keeps the sentence (like the voice switch): audio, caption, chapter titles and UI strings all follow
function switchLang(l) { const keep = S[i].id; lang = l; voice = VOICE_OF[l]; localStorage.setItem('arch.lang', l); applyUI(); load(idx[keep], 0, playing); return S[i].id; }
$('#lang').onchange = e => switchLang(e.target.value);
$('#caps').onclick = () => { capsOn = !capsOn; localStorage.setItem('arch.caps', capsOn ? '1' : '0'); applyUI(); };
$('#gear').onclick = e => { e.stopPropagation(); const m = $('#gearmenu'); m.hidden = !m.hidden; $('#gear').setAttribute('aria-expanded', String(!m.hidden)); };
addEventListener('pointerdown', e => { if (!e.target.closest('#gearmenu,#gear')) { $('#gearmenu').hidden = true; $('#gear').setAttribute('aria-expanded', 'false'); } });
applyUI();
$('#prog').onclick = e => { const r = e.currentTarget.getBoundingClientRect(), p = at(voice, (e.clientX - r.left) / r.width * total(voice)); load(p.i, p.off, playing); };
$('#go').onclick = () => { $('#start').remove(); load(0, 0, true); setPlaying(true); };
if (TEST) $('#start').remove();
addEventListener('keydown', e => {
  if (e.key === ' ') { e.preventDefault(); setPlaying(!playing); }
  if (e.key === 'ArrowRight') $('#next').click(); if (e.key === 'ArrowLeft') $('#prev').click();
  if (e.key === '+' || e.key === '=') { zoomAt(W / 2, H / 2, 1.25); userTouch(); } if (e.key === '-') { zoomAt(W / 2, H / 2, 0.8); userTouch(); }
});

function drawCard(c, now) {
  const [sx, sy] = toScreen(c.x - c.w / 2, c.y + c.h / 2), pw = c.w / view.upp, ph = c.h / view.upp;
  if (sx > W || sy > H || sx + pw < 0 || sy + ph < 0) { c.drawn = 0; return; }
  const active = c === activeCard;
  // write-on progress: manim Write over ~2.2 s of sentence audio time (pauses with the audio), lag ratio over glyphs
  const p = active ? Math.min(1, c.t / 2.2) : c.shown ? 1 : 1;
  const alpha = active ? 1 : (c.shown ? 0.62 : 0.32);
  g2.save(); g2.globalAlpha = alpha;
  // connector from the arrow's midpoint to the card (dashed, manim DashedLine)
  if (c.mid) {
    const [mx, my] = toScreen(c.mid.x, c.mid.y), [cx, cy] = toScreen(Math.max(c.x - c.w / 2, Math.min(c.mid.x, c.x + c.w / 2)), Math.max(c.y - c.h / 2, Math.min(c.mid.y, c.y + c.h / 2)));
    g2.setLineDash([6, 5]); g2.strokeStyle = active ? '#ffd33d' : '#6e7681'; g2.lineWidth = 1.5;
    g2.beginPath(); g2.moveTo(mx, my); g2.lineTo(cx, cy); g2.stroke(); g2.setLineDash([]);
    g2.fillStyle = active ? '#ffd33d' : '#6e7681'; g2.beginPath(); g2.arc(mx, my, 3.5, 0, 7); g2.fill();
  }
  const bp = active ? smooth(Math.min(1, p * 3)) : 1;          // the frame draws first (Create), then the glyphs (Write)
  g2.fillStyle = 'rgba(13,17,23,0.92)'; g2.strokeStyle = active ? '#ffd33d' : '#30363d'; g2.lineWidth = active ? 2 : 1;
  g2.beginPath(); g2.roundRect(sx, sy, pw * bp, ph, 8); g2.fill(); g2.stroke();
  const fs = c.TITLE * 0.52 / view.upp;
  if (fs > 4) { g2.fillStyle = active ? '#ffd33d' : '#8b949e'; g2.font = `600 ${fs}px -apple-system,Segoe UI,Roboto,Arial,sans-serif`;
    g2.textBaseline = 'middle'; g2.fillText(lang === 'zh' && c.title_zh ? c.title_zh : c.title, sx + c.PAD / view.upp, sy + (c.PAD * 0.6 + c.TITLE / 2) / view.upp, pw - 2 * c.PAD / view.upp); }
  // glyphs: TeX units -> world -> screen.  TeX y is already flipped by MathJax's scale(1,-1) inside item.m
  const k = c.EM / view.upp, ox = sx + c.PAD / view.upp - c.vx * k, oy = sy + (c.PAD + c.TITLE) / view.upp - c.vy * k;
  if (!active || p >= 1) {                     // finished card: a cached bitmap, re-rendered only when zoom crosses 2^n
    const bm = cardBitmap(c, c.vb[2] * k * DPR);                  // (MEASURED: drawing ~1,700 glyph paths per frame cost 160-1240 ms frames on swiftshader)
    g2.drawImage(bm.cv, ox + c.vx * k, oy + c.vy * k, c.vb[2] * k, c.vb[3] * k);
    g2.restore(); c.drawn = c.items.length; return;
  }
  // manim Write, cheap: a pen sweeps the typeset bitmap left to right (smooth rate); only GLYPH pixels near the pen glow
  // yellow (source-atop on a scratch canvas), then settle to their colour.  MEASURED on swiftshader: per-glyph dashed
  // strokes cost 168-320 ms per frame and per-glyph fills 93-347 ms (a 2.3-2.75 s focus stall); this is 3 draw calls.
  const bm = cardBitmap(c, c.vb[2] * k * DPR), e = smooth(p), bw = bm.cv.width, bh = bm.cv.height, pen = e * 1.15 * bw;
  const g = scratch.getContext('2d');
  if (scratch.width < bw || scratch.height < bh) { scratch.width = Math.max(scratch.width, bw); scratch.height = Math.max(scratch.height, bh); }
  g.globalCompositeOperation = 'source-over'; g.clearRect(0, 0, scratch.width, scratch.height);
  if (pen > 0) g.drawImage(bm.cv, 0, 0, Math.min(bw, pen), bh, 0, 0, Math.min(bw, pen), bh);
  const band = 0.12 * bw, grd = g.createLinearGradient(pen - band, 0, pen, 0);
  grd.addColorStop(0, 'rgba(255,211,61,0)'); grd.addColorStop(1, 'rgba(255,240,170,1)');
  g.globalCompositeOperation = 'source-atop'; g.fillStyle = grd; g.fillRect(Math.max(0, pen - band), 0, band, bh);
  g2.drawImage(scratch, 0, 0, bw, bh, ox + c.vx * k, oy + c.vy * k, c.vb[2] * k, c.vb[3] * k);
  const drawn = Math.round(c.items.length * Math.min(1, pen / bw));
  g2.setTransform(DPR, 0, 0, DPR, 0, 0);
  g2.restore(); c.drawn = drawn;
}
const scratch = document.createElement('canvas');
function cardBitmap(c, px) {                  // two FIXED levels per card, built at startup (rebuilding on zoom MEASURED
  if (!c.bm) c.bm = [1, 0.22].map(f => {       // 150-1800 ms focus stalls on swiftshader); the small one serves zoomed-out views
    const s = Math.min(2200 / c.vb[2], 760 / c.vb[3]) * f, cv = document.createElement('canvas');
    cv.width = Math.max(1, Math.ceil(c.vb[2] * s)); cv.height = Math.max(1, Math.ceil(c.vb[3] * s));
    const g = cv.getContext('2d');
    for (const it of c.items) { const m = it.m; g.setTransform(s * m[0], s * m[1], s * m[2], s * m[3], s * (m[4] - c.vx), s * (m[5] - c.vy));
      g.fillStyle = it.fill || '#e6edf3'; g.fill(it.path); }
    return { s, cv };
  });
  return px != null && px <= c.bm[1].cv.width * 1.3 ? c.bm[1] : c.bm[0];
}
// ---- overlay drawing: axis labels, panel titles, live plot labels, cards ----------------------------------------
function drawOverlay(now) {
  g2.setTransform(DPR, 0, 0, DPR, 0, 0); g2.clearRect(0, 0, W, H);
  const F = '-apple-system,Segoe UI,Roboto,Arial,sans-serif';
  { const p = PN, P = P0, fs = Math.min(26, 0.5 / view.upp), ts = Math.max(W < 600 ? 10 : 0, Math.min(18, 0.34 / view.upp));
    const [tx, ty] = toScreen(P.box[0] + 0.5, P.box[3] - 0.35);
    g2.fillStyle = '#c9d1d9'; g2.font = `600 ${Math.max(W < 600 ? 11 : 0, fs)}px ${F}`; g2.textAlign = 'left'; g2.textBaseline = 'top';
    g2.fillText(lang === 'zh' ? P.title_zh : P.title, tx, ty, (P.box[2] - P.box[0] - 1) / view.upp);
    g2.fillStyle = '#8b949e'; g2.font = `${ts}px ${F}`; g2.textAlign = 'center'; g2.textBaseline = 'top';
    for (const t of P.x.ticks) { const [x, y] = toScreen(p.X(t), -0.2); g2.fillText(String(t), x, y); }
    g2.textAlign = 'right'; g2.textBaseline = 'middle';
    for (const t of P.y.ticks) { const [x, y] = toScreen(p.X(0) - 0.2, p.Y(t)); g2.fillText(`${t * 100}%`, x, y); }
    g2.textAlign = 'left'; g2.fillStyle = '#83C167';
    for (const t of P.i.ticks) { const [x, y] = toScreen(P.x.w1 + 0.22, p.YI(t)); g2.fillText(String(t), x, y); }
    g2.font = `italic ${ts * 1.1}px Georgia,serif`; g2.fillStyle = '#8b949e'; g2.textAlign = 'right'; g2.textBaseline = 'bottom';
    { const [x, y] = toScreen(P.x.w1 - 0.2, 0.25); g2.fillText(P.x.label, x, y); }
    g2.textAlign = 'left'; { const [x, y] = toScreen(p.X(0) + 0.25, P.y.w1 + 0.25); g2.fillText(P.y.label, x, y); }
    g2.fillStyle = '#83C167'; { const [x, y] = toScreen(P.x.w1 + 0.1, p.YI(0.25) + 0.75); g2.fillText(P.i.label, x, y); } }
  g2.globalAlpha = 1;
  for (const [x, y, t, c, s, al] of labels) {
    const fs = Math.max(W < 600 ? 10 : 0, Math.min(24, s / view.upp)); if (fs < 4) continue;
    const [sx, sy] = toScreen(x, y); g2.fillStyle = c; g2.font = `600 ${fs}px ${F}`; g2.textAlign = al; g2.textBaseline = 'middle'; g2.fillText(t, sx, sy);
  }
  g2.textAlign = 'left';
  for (const c of Object.values(cards)) if (c !== activeCard && c.shown) drawCard(c, now);
  for (const c of Object.values(cards)) if (!c.shown) c.drawn = 0;
  if (activeCard) drawCard(activeCard, now);
}

// ---- render loop -----------------------------------------------------------------------------------------------
function barh() { document.documentElement.style.setProperty('--barh', Math.ceil(innerHeight - $('#bar').getBoundingClientRect().top) + 'px'); }
new ResizeObserver(barh).observe($('#bar'));
function resize() {
  barh(); W = innerWidth; H = innerHeight; layoutCards(); renderer.setSize(W, H, false);
  ov.width = Math.round(W * DPR); ov.height = Math.round(H * DPR); ov.style.width = W + 'px'; ov.style.height = H + 'px';
  if (!userMoved && S[i]) { const f = focusFrame(S[i]); Object.assign(view, f); camTo = null; }
}
addEventListener('resize', resize);
let focusFrameAt = 0, lastFocusKey = '';
function tick(now) {
  if (camTo) { const k = Math.min(1, (now - camT0) / camMs), e = smooth(k);
    view.cx = camFrom.cx + (camTo.cx - camFrom.cx) * e; view.cy = camFrom.cy + (camTo.cy - camFrom.cy) * e;
    view.upp = Math.exp(Math.log(camFrom.upp) + (Math.log(camTo.upp) - Math.log(camFrom.upp)) * e); if (k === 1) camTo = null; }
  cam.left = -W / 2 * view.upp; cam.right = W / 2 * view.upp; cam.top = H / 2 * view.upp; cam.bottom = -H / 2 * view.upp;
  cam.position.set(view.cx, view.cy, 5); cam.updateProjectionMatrix();
  const key = focusIds.join(',') + '|' + i + '|' + showN;
  if (key !== lastFocusKey) { lastFocusKey = key; focusFrameAt = now; }
  const t = audio.currentTime || 0;
  // the clock: sentence index + its audio time.  Paused (not playing) on a sentence = its animations shown finished, as a still.
  clockK = i; clockT = playing || frozenT == null ? t : frozenT;
  if (!playing && frozenT == null && !TEST) clockT = Math.max(t, 9);
  animate();
  for (const r of ribbons) r.build();
  for (const d of dots) { d.m.position.x = d.x; d.m.position.y = d.y; d.m.scale.setScalar(d.px * view.upp * d.s); d.m.material.opacity = d.alpha; d.m.visible = d.alpha > 0.01; }
  if (activeCard) activeCard.t = (S[i] && cardOf(S[i]) === activeCard) ? (playing ? t : (TEST ? 9 : Math.max(t, 9))) : 9;
  const g = gtime(), T = total(voice);
  $('#prog i').style.width = `${(g / T * 100).toFixed(2)}%`; $('#time').textContent = `${fmt(g)} / ${fmt(T)}`;
  renderer.render(world, cam); drawOverlay(now);
  frames.push(now); requestAnimationFrame(tick);
}
let frozenT = null;                         // test hook: pin the sentence clock to a given audio time
const frames = [];
renderer.compile(world, cam); renderer.render(world, cam);
Object.values(cards).forEach(c => { cardBitmap(c); c.bm.forEach(b => g2.drawImage(b.cv, 0, 0, 1, 1)); }); g2.clearRect(0, 0, ov.width, ov.height);
layoutCards(); resize(); show(0); Object.assign(view, focusFrame(S[0])); camTo = null;
requestAnimationFrame(tick);

// ---- test hooks (arch/check.cjs) -------------------------------------------------------------------------------
const nextFrame = () => new Promise(r => requestAnimationFrame(r));
window.__arch = {
  ready: false,                            // set once frames settle (below)
  stats() {
    const gl = renderer.getContext(), dbg = gl.getExtension('WEBGL_debug_renderer_info');
    return { webgl: !!gl, renderer: dbg ? gl.getParameter(dbg.UNMASKED_RENDERER_WEBGL) : gl.getParameter(gl.RENDERER),
             meshes: Object.keys(panels).filter(id => panels[id].group.parent === world && panels[id].curves.length > 0), ortho: cam.isOrthographicCamera === true };
  },
  view: () => ({ ...view }),
  async measureFps(ms) {
    frames.length = 0; await new Promise(r => setTimeout(r, ms));
    const dt = frames.slice(1).map((t, k) => t - frames[k]).sort((a, b) => a - b);
    return dt.length ? 1000 / dt[Math.floor(dt.length / 2)] : 0;
  },
  // LaTeX cards: show the sentence that owns card `id` (paused), let the write-on finish, then count the glyph paths
  // drawn and the lit overlay pixels inside the card's screen rect
  async cardProbe(id) {
    const k = S.findIndex(s => s.card === id); if (k < 0) return { id, ok: false, why: 'no sentence' };
    setPlaying(false); load(k, 0, false); for (let f = 0; f < 70; f++) await nextFrame();
    const c = cards[id], [sx, sy] = toScreen(c.x - c.w / 2, c.y + c.h / 2), pw = c.w / view.upp, ph = c.h / view.upp;
    const x0 = Math.max(0, Math.round(sx * DPR)), y0 = Math.max(0, Math.round(sy * DPR)), w = Math.min(ov.width - x0, Math.round(pw * DPR)), h = Math.min(ov.height - y0, Math.round(ph * DPR));
    let lit = 0; if (w > 0 && h > 0) { const d = g2.getImageData(x0, y0, w, h).data; for (let p = 0; p < d.length; p += 4) if (d[p] + d[p + 1] + d[p + 2] > 380 && d[p + 3] > 200) lit++; }
    const vis = sx >= -1 && sy >= -1 && sx + pw <= W + 1 && sy + ph <= H + 1;
    return { id, paths: c.items.length, drawn: c.drawn, lit, inView: vis, tex: c.tex.length, engine: cardsDoc.engine };
  },
  cardIds: () => Object.keys(cards),
  async probeSync(id, sp) {
    speed = sp; $('#speed').value = String(sp);
    playing = true; playingAt = 0;
    const t0 = performance.now(); load(idx[id], 0, true);
    while (!playingAt && performance.now() - t0 < 4000) await nextFrame();
    await nextFrame(); await nextFrame();
    const out = { id, speed: sp, rate: audio.playbackRate, played: !!playingAt,
                  caption_ms: playingAt ? Math.abs(captionAt - playingAt) : 9999, focus_ms: playingAt ? Math.abs(focusFrameAt - playingAt) : 9999,
                  caption_ok: $('#cap').textContent === TXT(S[idx[id]]), focus_ok: focusIds.join() === (S[idx[id]].focus || []).join() };
    if (!out.caption_ok || !out.focus_ok || out.rate !== sp) out.caption_ms = 9999;
    setPlaying(false); return out;
  },
  jumpChapter: jump,
  // owner 12-14T04:51Z: language switch keeps the sentence and swaps audio + caption + chapter title + chapter list
  langSwitchKeeps() {
    const before = S[Math.min(5, S.length - 1)].id; load(idx[before], 0, false); const l0 = lang, other = l0 === 'en' ? 'zh' : 'en';
    const after = switchLang(other), s = S[idx[after]];
    const mid = { audio: audio.src.includes(`/audio/${AK(voice, other)}/`), cap: $('#cap').textContent === (other === 'zh' ? s.zh : s.text),
                  chap: $('#chap').textContent === (other === 'zh' ? s.ctitle_zh : s.ctitle), list: $('#chapters li').textContent.startsWith(other === 'zh' ? script.chapters[0].title_zh : script.chapters[0].title),
                  h1: $('#top h1').textContent === UI[other].title };
    const back = switchLang(l0);
    return { ok: after === before && back === before && Object.values(mid).every(Boolean) && lang === l0, before, after, back, ...mid };
  },
  captionToggle() { const a = $('#cap').hidden; $('#caps').click(); const b = $('#cap').hidden; $('#caps').click(); const c = $('#cap').hidden;
    const cs = getComputedStyle($('#cap')); return { ok: a === false && b === true && c === false && +cs.opacity === 1 && /rgba\(0, 0, 0, 0\.5\)/.test(cs.backgroundColor), bg: cs.backgroundColor }; },
  gearHas: () => ['#speed', '#lang', '#caps'].every(q => $('#gearmenu').contains($(q))) && !$('#voice'),
  oneVoice: () => ({ ok: LANGS.every(l => Object.keys(timing).filter(k => k === l || k.endsWith('-' + l) || (l === 'en' && !k.includes('-'))).length === 1), keys: Object.keys(timing), voice_of: VOICE_OF }),
};

// plot scene: the panel's curves; and for a sentence with cues, sampled curve / dot positions just before its first cue and
// after its last cue (audio time) must differ -- the plot animates from the audio clock
window.__arch.panels = () => ({ P: { kind: P0.kind, curves: PN.curves.length, visible: PN.group.parent === world, vertices: PN.curves.reduce((a, r) => a + r.N, 0), bench: bench.length } });
window.__arch.panelAnim = async sid => {
  setPlaying(false); load(idx[sid], 0, false);
  const as = (S[idx[sid]].cues || []).map(c => c.anim), t0 = Math.max(0, Math.min(...as.map(a => cueT(a))) - 0.05), t1 = Math.max(...as.map(a => cueT(a) + (DUR[a] || 1.5) * 0.7));
  const snap = async t => { frozenT = t; for (let f = 0; f < 3; f++) await nextFrame();
    return [...ribbons.flatMap(r => Array.from(r.pts.filter((_, k) => k % 5 === 0 || k >= r.pts.length - 2))), ...dots.flatMap(d => [d.x, d.y, d.alpha, d.s])]; };
  const a = await snap(t0), b = await snap(t1); frozenT = null;
  return { id: sid, anim: as, t0: +t0.toFixed(2), t1: +t1.toFixed(2), moved: { P: a.reduce((m, x, k) => Math.max(m, Math.abs(x - b[k])), 0) } };
};
// cue sync (owner 04:36Z): play each cued sentence live at `sp`; every cue's animation must start within 300 ms (wall) of the
// spoken position of its token (char-proportional estimate of the clip).  Returns per-cue lag in ms.
window.__arch.cueSync = async (l, sp = 1) => {
  if (lang !== l) switchLang(l);
  speed = sp; $('#speed').value = String(sp);
  const rows = [];
  for (const s of S.filter(s => (s.cues || []).length)) {
    for (const c of s.cues) delete started[c.anim];
    playing = true; load(idx[s.id], 0, true);
    const t0 = performance.now(), need = s.cues.map(c => c.anim), last = Math.max(...need.map(a => cueT(a)));
    while (performance.now() - t0 < (last / sp + 3) * 1000 && !need.every(a => started[a])) await nextFrame();
    for (const a of need) { const st = started[a]; rows.push({ id: s.id, anim: a, want_s: +cueT(a).toFixed(2),
      lag_ms: st ? Math.round((st.at - st.want) / st.rate * 1000) : 9999 }); }
    setPlaying(false);
  }
  const worst = Math.max(...rows.map(r => Math.abs(r.lag_ms)));
  return { ok: worst <= 300 && rows.length === Object.keys(FIRE).length, lang: l, speed: sp, cues: rows.length, worst_ms: worst, over: rows.filter(r => Math.abs(r.lag_ms) > 300) };
};
window.__arch.hold = (sid, t) => { setPlaying(false); load(idx[sid], 0, false); frozenT = t; return S[i].id; };

// caption_clear: for the LONGEST caption of each language, the caption box must end above the control bar and fit 3 lines
window.__arch.captionClear = async () => {
  const keep = S[i].id, l0 = lang, res = {};
  for (const l of LANGS) {
    if (lang !== l) switchLang(l);
    const s = S.reduce((a, x) => (TXT(x).length > TXT(a).length ? x : a), S[0]); load(idx[s.id], 0, false);
    for (let f = 0; f < 4; f++) await nextFrame();
    const c = $('#cap').getBoundingClientRect(), b = $('#bar').getBoundingClientRect(), cap = $('#cap');
    res[l] = { id: s.id, cap_top: Math.round(c.top), cap_bottom: Math.round(c.bottom), bar_top: Math.round(b.top),
      lines: Math.round((cap.clientHeight - 12) / parseFloat(getComputedStyle(cap).lineHeight)), clipped: cap.scrollHeight > cap.clientHeight + 1 };
    res[l].ok = c.bottom <= b.top && !res[l].clipped && c.top >= $('#top').getBoundingClientRect().bottom - 1;
  }
  if (lang !== l0) switchLang(l0); load(idx[keep], 0, false);
  return { ok: LANGS.every(l => res[l].ok), ...res };
};
window.__arch.audioTotals = () => Object.fromEntries(LANGS.map(l => [l, +S.reduce((a, s) => a + timing[AK(VOICE_OF[l], l)].clips[s.id].dur, 0).toFixed(1)]));
// ready = the renderer has settled: 1.2 s of frames with no gap > 100 ms (cap 8 s).  MEASURED c16 swiftshader: ONE
// 2.3-2.6 s frame stall ~0.9 s after load even on an idle page (gone with the GL pass off) -- a one-time GL settle that a
// person sits through on the Start screen; the sync gate measures the steady state after it (as v1's warm-up probe).
{ const t0 = performance.now(); let last = t0, calm = t0;
  const f = t => { if (t - last > 100) calm = t; last = t;
    if (t - calm > 1200 || t - t0 > 8000) window.__arch.ready = true; else requestAnimationFrame(f); };
  requestAnimationFrame(f); }

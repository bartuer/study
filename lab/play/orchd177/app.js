// faq plan 01 C+D: three.js architecture explainer.  Audio is the clock: one clip per sentence, the active sentence is the
// clip that plays, and everything on screen (caption, focus, camera, flows) is a function of (sentence, audio.currentTime).
// Speed = audio.playbackRate; seek / chapter jump / voice switch only pick a clip and an offset, so nothing can drift.
import * as THREE from './three.module.min.js';

const $ = s => document.querySelector(s);
const TEST = new URLSearchParams(location.search).has('test');
// owner 12-14T04:51Z/04:52Z: two languages (English / Chinese), YouTube-style caption (50 % black, bottom, on/off), and a gear
// menu (font icon) holding speed, language and captions; chapter titles follow the language.  Same sentence ids in both
// scripts, so a language switch keeps the sentence (like a voice switch).  zh = script.zh.json + zh.json + audio/zh (Aliyun longanhuan, same voice as English since 12-14T06:0xZ).
const [scene, script, scriptZh, zhL] = await Promise.all(['scene.json', 'script.json', 'script.zh.json', 'zh.json'].map(f => fetch(f).then(r => r.json())));
const VOICES = ['aliyun', 'zh'];       // audio dirs; one TTS for both languages (owner 12-14T05:35Z: unify; aliyun longanhuan)
const timing = Object.fromEntries(await Promise.all(VOICES.map(async v => [v, await fetch(`audio/${v}/timing.json`).then(r => r.json())])));
const flat = sc => sc.chapters.flatMap(c => c.sentences.map(s => ({ ...s, chapter: c.id, ctitle: c.title })));
const SL = { en: flat(script), zh: flat(scriptZh) };
const UI = { en: { title: script.title, chapters: 'Chapters', sent: 'sentences', start: 'Start', speed: 'Speed', lang: 'Language', captions: 'Captions', voice: 'Voice', on: 'On', off: 'Off' },
             zh: { title: zhL.title || scriptZh.title, chapters: '章节', sent: '句', start: '开始', speed: '速度', lang: '语言', captions: '字幕', voice: '配音', on: '开', off: '关' } };
const qs = new URLSearchParams(location.search);
let lang = qs.get('lang') || localStorage.getItem('arch.lang') || (/^zh/i.test(navigator.language || '') ? 'zh' : 'en');
if (!SL[lang]) lang = 'en';
let S = SL[lang];
const idx = Object.fromEntries(SL.en.map((s, i) => [s.id, i]));
if (SL.en.map(s => s.id).join() !== SL.zh.map(s => s.id).join()) console.warn('en/zh sentence ids differ');

// ---- timeline (pure) -------------------------------------------------------------------------------------------
const durs = v => S.map(s => timing[v].clips[s.id].dur);
const starts = v => durs(v).reduce((a, d, i) => (a.push(i ? a[i - 1] + durs(v)[i - 1] : 0), a), []);
const total = v => durs(v).reduce((a, b) => a + b, 0);
function at(v, t) {                         // global time -> {i, off}
  const st = starts(v);
  let i = st.length - 1; while (i > 0 && st[i] > t) i--;
  return { i, off: Math.max(0, t - st[i]) };
}

// ---- renderer + scene ------------------------------------------------------------------------------------------
const canvas = $('#gl');
const renderer = new THREE.WebGLRenderer({ canvas, antialias: true });
renderer.setPixelRatio(Math.min(devicePixelRatio || 1, 2));
const world = new THREE.Scene();
world.background = new THREE.Color(0x0d1117);
world.fog = new THREE.Fog(0x0d1117, 40, 90);
const cam = new THREE.PerspectiveCamera(42, 1, 0.1, 200);
world.add(new THREE.HemisphereLight(0xcfe3ff, 0x202030, 1.1));
const sun = new THREE.DirectionalLight(0xffffff, 1.4); sun.position.set(6, 14, 8); world.add(sun);
const grid = new THREE.GridHelper(60, 30, 0x30363d, 0x21262d); grid.position.y = -0.6; world.add(grid);

const gcolor = Object.fromEntries(scene.groups.map(g => [g.id, new THREE.Color(g.color)]));
const nodes = {};                           // id -> {mesh, mat, pos, size, label el, h (highlight 0..1)}
for (const n of scene.nodes) {
  const [w, h, d] = n.size, c = gcolor[n.group];
  const mat = new THREE.MeshStandardMaterial({ color: c, emissive: c, emissiveIntensity: 0.12, roughness: 0.5, metalness: 0.1, transparent: true, opacity: 1 });
  const mesh = new THREE.Mesh(new THREE.BoxGeometry(w * 0.92, h, d * 0.85), mat);
  mesh.position.set(...n.pos); mesh.userData.id = n.id; world.add(mesh);
  const edge = new THREE.LineSegments(new THREE.EdgesGeometry(mesh.geometry), new THREE.LineBasicMaterial({ color: 0xffffff, transparent: true, opacity: 0.35 }));
  mesh.add(edge);
  const el = document.createElement('div'); el.className = 'lab'; el.innerHTML = `<b></b>`; $('#labels').append(el);
  nodes[n.id] = { mesh, mat, edge, el, pos: new THREE.Vector3(...n.pos), size: n.size, h: 0, dim: 1, label: { en: n.label, zh: zhL.nodes?.[n.id]?.label || n.label } };
}
// group plates: translucent planes under each layer
for (const g of scene.groups) {
  const box = new THREE.Box3(); scene.nodes.filter(n => n.group === g.id).forEach(n => box.expandByObject(nodes[n.id].mesh));
  const s = box.getSize(new THREE.Vector3()), c = box.getCenter(new THREE.Vector3());
  const plate = new THREE.Mesh(new THREE.PlaneGeometry(s.x + 1, s.z + 1), new THREE.MeshBasicMaterial({ color: gcolor[g.id], transparent: true, opacity: 0.07, side: THREE.DoubleSide }));
  plate.rotation.x = -Math.PI / 2; plate.position.set(c.x, box.min.y - 0.05, c.z); world.add(plate);
}
// edges: curved tubes, lifted in the middle; dashed ones (answers / effects back) are blue and arc higher
const edges = {};
for (const e of scene.edges) {
  const a = nodes[e.from].pos.clone(), b = nodes[e.to].pos.clone();
  const m = a.clone().lerp(b, 0.5); m.y += e.dashed ? 3.2 : 1.2 + a.distanceTo(b) * 0.06;
  const curve = new THREE.QuadraticBezierCurve3(a, m, b);
  const col = e.dashed ? 0x58a6ff : 0x8b949e;
  const mat = new THREE.MeshStandardMaterial({ color: col, emissive: col, emissiveIntensity: 0.2, transparent: true, opacity: 0.55 });
  const tube = new THREE.Mesh(new THREE.TubeGeometry(curve, 40, e.dashed ? 0.045 : 0.06, 6, false), mat);
  world.add(tube);
  const head = new THREE.Mesh(new THREE.ConeGeometry(0.16, 0.4, 10), mat);
  head.position.copy(curve.getPoint(0.97)); head.lookAt(curve.getPoint(1)); head.rotateX(Math.PI / 2); world.add(head);
  edges[e.id] = { curve, mat, e, h: 0 };
}
// packets: small glowing spheres that run along an edge for `flow:` cues
const packetGeo = new THREE.SphereGeometry(0.17, 12, 10);
const packets = Array.from({ length: 10 }, () => {
  const p = new THREE.Mesh(packetGeo, new THREE.MeshBasicMaterial({ color: 0xffd33d })); p.visible = false; world.add(p); return p;
});
const FLOW_ALL = ['e_notes_inbox', 'e_inbox_log', 'e_log_orchd', 'e_orchd_shell', 'e_shell_dispatch', 'e_dispatch_pool', 'e_pool_mchat'];

// ---- focus engine ----------------------------------------------------------------------------------------------
const view = { az: -0.55, el: 0.72, drag: 0 };
let camFrom = null, camTo = null, camT0 = 0;
function frame(ids) {                       // camera target/distance that fits the focus nodes (all when empty)
  const box = new THREE.Box3();
  (ids.length ? ids : Object.keys(nodes)).forEach(id => box.expandByObject(nodes[id].mesh));
  const c = box.getCenter(new THREE.Vector3()), r = box.getSize(new THREE.Vector3()).length() / 2;
  const fov = cam.fov * Math.PI / 180, fit = Math.max(r / Math.sin(fov / 2), r / Math.sin(Math.atan(Math.tan(fov / 2) * cam.aspect)));
  return { c, d: Math.max(9, fit * 0.95) };
}
let focusIds = [], focusAt = 0, flowIds = [];
function applyFocus(s) {
  focusIds = s.focus || [];
  const set = new Set(focusIds);
  for (const [id, n] of Object.entries(nodes)) { n.hT = set.has(id) ? 1 : 0; n.dimT = !set.size || set.has(id) ? 1 : 0.25; }
  flowIds = s.cue === 'flow_all' ? FLOW_ALL : s.cue && s.cue.startsWith('flow:') ? [s.cue.slice(5)] : [];
  for (const [id, e] of Object.entries(edges)) {
    const touch = set.has(e.e.from) && set.has(e.e.to);
    e.hT = flowIds.includes(id) || touch ? 1 : 0; e.dimT = !set.size || set.has(e.e.from) || set.has(e.e.to) ? 1 : 0.25;
  }
  camFrom = { ...current() }; camTo = frame(focusIds); camT0 = performance.now();
  focusAt = performance.now();
}
let cur = frame([]);
const current = () => ({ c: cur.c.clone(), d: cur.d });
const ease = t => t < .5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;

// ---- audio (the clock) -----------------------------------------------------------------------------------------
const audio = new Audio(); audio.preload = 'auto';
let enVoice = 'aliyun';   // Edge dropped (owner 12-14T05:35Z: one TTS)
let voice = lang === 'zh' ? 'zh' : enVoice, speed = +(localStorage.getItem('arch.speed') || 1), i = 0, playing = false;
let capOn = localStorage.getItem('arch.cap') !== 'off';
let captionAt = 0, playingAt = 0;
const fmt = t => `${Math.floor(t / 60)}:${String(Math.floor(t % 60)).padStart(2, '0')}`;
function caption(k) {
  const s = S[k];
  $('#cap').textContent = s.text;
  $('#chap').textContent = s.ctitle;
  document.querySelectorAll('#chapters li').forEach(li => li.classList.toggle('on', li.dataset.c === s.chapter));
  captionAt = performance.now();
}
function load(k, off = 0, autoplay = playing) {
  i = Math.max(0, Math.min(S.length - 1, k));
  const clip = timing[voice].clips[S[i].id];
  audio.src = `audio/${voice}/${clip.file}`;
  audio.playbackRate = speed; audio.defaultPlaybackRate = speed;
  const seek = () => { try { audio.currentTime = off; } catch {} };
  if (off) audio.addEventListener('loadedmetadata', seek, { once: true });
  // the clip is the clock: when it plays, caption + focus switch on its 'playing' event (sync check <= 150 ms);
  // paused or not yet playable, they switch now so a jump / seek is visible at once
  pendingShow = autoplay ? i : -1;
  if (!autoplay) show(i);
  if (autoplay) audio.play().catch(() => show(i));
}
let pendingShow = -1, shown = -1;
let showN = 0;
function show(k) { shown = k; showN++; caption(k); applyFocus(S[k]); }   // always re-stamp: replaying the same sentence is a switch too
audio.addEventListener('playing', () => { playingAt = performance.now(); if (pendingShow >= 0) { show(pendingShow); pendingShow = -1; } });
audio.addEventListener('ended', () => {
  if (i < S.length - 1) load(i + 1, 0, true); else { playing = false; $('#play').innerHTML = '&#9654;'; }
});
const gtime = () => starts(voice)[i] + (audio.currentTime || 0);

// ---- controls --------------------------------------------------------------------------------------------------
const ol = $('#chapters');
function buildChapters() {
  ol.innerHTML = '';
  const sc = lang === 'zh' ? scriptZh : script, u = UI[lang];
  for (const c of sc.chapters) {
    const li = document.createElement('li'); li.dataset.c = c.id;
    const t0 = starts(voice)[idx[c.sentences[0].id]];
    li.innerHTML = `${c.title}<small>${c.sentences.length} ${u.sent} · ${fmt(t0)}</small>`;
    li.onclick = () => { jump(c.id); $('#drawer').classList.remove('open'); };
    ol.append(li);
  }
  if (S[i]) document.querySelectorAll('#chapters li').forEach(li => li.classList.toggle('on', li.dataset.c === S[i].chapter));
}
function applyLangUI() {
  const u = UI[lang];
  document.documentElement.lang = lang === 'zh' ? 'zh-CN' : 'en';
  document.title = u.title; $('#ttl').textContent = u.title; $('#chh').textContent = u.chapters;
  const g = $('#gotxt'); if (g) g.textContent = u.start;
  document.querySelectorAll('#menu2 [data-t]').forEach(e => { e.textContent = u[e.dataset.t]; });
  $('#caps [data-v=on]').textContent = u.on; $('#caps [data-v=off]').textContent = u.off;
  for (const n of Object.values(nodes)) n.el.firstChild.textContent = n.label[lang];
  $('#voicerow').style.display = 'none';   // single voice: no choice to offer
  segOn('#langs', lang); segOn('#voices', enVoice); segOn('#speeds', String(speed)); segOn('#caps', capOn ? 'on' : 'off');
  buildChapters();
}
function segOn(sel, v) { document.querySelectorAll(`${sel} button`).forEach(b => b.classList.toggle('on', b.dataset.v === v)); }
function jump(cid) { const c = script.chapters.find(x => x.id === cid); load(idx[c.sentences[0].id], 0, playing); return S[i].id; }   // i = the clip now loaded
function setPlaying(p) {
  playing = p; $('#play').innerHTML = p ? '<i class="i i-pause"></i>' : '<i class="i i-play"></i>';
  if (p) audio.play().catch(() => {}); else audio.pause();
}
$('#play').onclick = () => setPlaying(!playing);
$('#prev').onclick = () => load(audio.currentTime > 1.5 ? i : i - 1, 0, playing);
$('#next').onclick = () => load(i + 1, 0, playing);
$('#menu').onclick = () => $('#drawer').classList.toggle('open');
function setSpeed(v) { speed = +v; audio.playbackRate = speed; audio.defaultPlaybackRate = speed; localStorage.setItem('arch.speed', String(speed)); segOn('#speeds', String(speed)); }
function setCaptions(on) { capOn = !!on; document.body.classList.toggle('nocap', !capOn); localStorage.setItem('arch.cap', capOn ? 'on' : 'off');
  segOn('#caps', capOn ? 'on' : 'off'); $('#capbtn').style.opacity = capOn ? 1 : 0.45; }
function switchVoice(v) {                   // English voice; keep the sentence, restart it in the new voice
  if (lang === 'zh') { enVoice = v; localStorage.setItem('arch.voice', v); segOn('#voices', v); return S[i].id; }
  const keep = S[i].id; enVoice = voice = v; localStorage.setItem('arch.voice', v); segOn('#voices', v); load(idx[keep], 0, playing); return S[i].id;
}
function switchLang(l) {                    // keep the sentence; captions, chapter titles, labels, narration all follow
  if (!SL[l]) return S[i].id;
  const keep = S[i].id; lang = l; localStorage.setItem('arch.lang', l); S = SL[l]; voice = l === 'zh' ? 'zh' : enVoice;
  applyLangUI(); load(idx[keep], 0, playing); return S[i].id;
}
document.querySelectorAll('#speeds button').forEach(b => b.onclick = () => setSpeed(b.dataset.v));
document.querySelectorAll('#langs button').forEach(b => b.onclick = () => switchLang(b.dataset.v));
document.querySelectorAll('#caps button').forEach(b => b.onclick = () => setCaptions(b.dataset.v === 'on'));
document.querySelectorAll('#voices button').forEach(b => b.onclick = () => switchVoice(b.dataset.v));
$('#gear').onclick = e => { e.stopPropagation(); $('#menu2').classList.toggle('open'); };
$('#capbtn').onclick = () => setCaptions(!capOn);
$('#menu2').addEventListener('click', e => e.stopPropagation());
addEventListener('click', () => $('#menu2').classList.remove('open'));
applyLangUI(); setCaptions(capOn); setSpeed(speed);
$('#prog').onclick = e => {
  const r = e.currentTarget.getBoundingClientRect(), t = (e.clientX - r.left) / r.width * total(voice);
  const p = at(voice, t); load(p.i, p.off, playing);
};
$('#go').onclick = () => { $('#start').remove(); load(0, 0, true); setPlaying(true); };
if (TEST) $('#start').remove();
addEventListener('keydown', e => { if (e.key === ' ') { e.preventDefault(); setPlaying(!playing); } if (e.key === 'c') setCaptions(!capOn); if (e.key === 'ArrowRight') $('#next').click(); if (e.key === 'ArrowLeft') $('#prev').click(); });

// touch / mouse drag turns the view around the focus
let dragX = null;
canvas.addEventListener('pointerdown', e => { dragX = e.clientX; canvas.setPointerCapture(e.pointerId); });
canvas.addEventListener('pointermove', e => { if (dragX != null) { view.drag += (e.clientX - dragX) * 0.005; dragX = e.clientX; } });
canvas.addEventListener('pointerup', () => { dragX = null; });

// ---- render loop -----------------------------------------------------------------------------------------------
function resize() {
  const w = innerWidth, h = innerHeight; renderer.setSize(w, h, false); cam.aspect = w / h; cam.updateProjectionMatrix();
}
addEventListener('resize', resize); resize();
// caption sits just above the control bar, whose height changes when the controls wrap (phone): measure, do not guess
const placeCap = () => { $('#capwrap').style.bottom = `${$('#bar').getBoundingClientRect().height + 8}px`; };
addEventListener('resize', placeCap); new ResizeObserver(placeCap).observe($('#bar')); placeCap();
let focusFrameAt = 0, lastFocusKey = '';
const v3 = new THREE.Vector3();
function tick(now) {
  // camera: tween to the focus frame in 600 ms, then a slow idle orbit
  if (camTo) {
    const k = Math.min(1, (now - camT0) / 600), e = ease(k);
    cur = { c: camFrom.c.clone().lerp(camTo.c, e), d: camFrom.d + (camTo.d - camFrom.d) * e };
    if (k === 1) camTo = null;
  }
  const az = view.az + view.drag + Math.sin(now / 7000) * 0.12;
  cam.position.set(cur.c.x + Math.sin(az) * Math.cos(view.el) * cur.d, cur.c.y + Math.sin(view.el) * cur.d, cur.c.z + Math.cos(az) * Math.cos(view.el) * cur.d);
  cam.lookAt(cur.c);
  // highlight / dim (smoothed); the first frame that shows the new focus is the focus switch time
  const key = focusIds.join(',') + '|' + i + '|' + showN;   // every show is a switch, even of the same sentence
  if (key !== lastFocusKey) { lastFocusKey = key; focusFrameAt = now; }
  for (const n of Object.values(nodes)) {
    n.h += ((n.hT ?? 0) - n.h) * 0.2; n.dim += ((n.dimT ?? 1) - n.dim) * 0.2;
    n.mat.emissiveIntensity = 0.12 + n.h * (0.55 + 0.25 * Math.sin(now / 260));
    n.mat.opacity = n.dim; n.edge.material.opacity = 0.35 * n.dim + 0.5 * n.h;
    n.mesh.scale.setScalar(1 + n.h * 0.06);
    v3.copy(n.pos); v3.y += n.size[1] / 2 + 0.25; v3.project(cam);
    const vis = v3.z < 1;
    n.el.style.left = `${(v3.x + 1) / 2 * innerWidth}px`; n.el.style.top = `${(1 - v3.y) / 2 * innerHeight}px`;
    n.el.style.opacity = vis ? (0.35 + 0.65 * n.dim) : 0; n.el.style.fontSize = n.h > 0.5 ? '14px' : '12px';
  }
  for (const e of Object.values(edges)) {
    e.h += ((e.hT ?? 0) - e.h) * 0.2; e.dim = e.dim ?? 1; e.dim += ((e.dimT ?? 1) - e.dim) * 0.2;
    e.mat.opacity = 0.55 * e.dim + 0.4 * e.h; e.mat.emissiveIntensity = 0.2 + e.h * 0.8;
  }
  // packets run along the flow edges, their phase tied to the sentence's audio time (pauses with the audio)
  const t = audio.currentTime || 0;
  packets.forEach((p, k) => {
    const id = flowIds[k % Math.max(1, flowIds.length)];
    p.visible = !!flowIds.length && k < Math.max(3, flowIds.length * 2);
    if (p.visible) { const u = ((t * 0.6 + k * 0.37) % 1); p.position.copy(edges[id].curve.getPoint(u)); }
  });
  // progress
  const g = gtime(), T = total(voice);
  $('#prog i').style.width = `${(g / T * 100).toFixed(2)}%`;
  $('#time').textContent = `${fmt(g)} / ${fmt(T)}`;
  renderer.render(world, cam);
  frames.push(now);
  requestAnimationFrame(tick);
}
const frames = [];
show(0);
requestAnimationFrame(tick);

// ---- test hooks (arch/check.cjs) -------------------------------------------------------------------------------
const nextFrame = () => new Promise(r => requestAnimationFrame(r));
window.__arch = {
  ready: true,
  stats() {
    const gl = renderer.getContext(), dbg = gl.getExtension('WEBGL_debug_renderer_info');
    return { webgl: !!gl, renderer: dbg ? gl.getParameter(dbg.UNMASKED_RENDERER_WEBGL) : gl.getParameter(gl.RENDERER),
             meshes: Object.keys(nodes).filter(id => nodes[id].mesh.parent === world) };
  },
  async measureFps(ms) {
    frames.length = 0; await new Promise(r => setTimeout(r, ms));
    const dt = frames.slice(1).map((t, k) => t - frames[k]).sort((a, b) => a - b);
    return dt.length ? 1000 / dt[Math.floor(dt.length / 2)] : 0;
  },
  // play sentence `id` at `sp`; caption + focus lag measured against the clip's 'playing' event
  async probeSync(id, sp) {
    speed = sp; if ($('#speed')) $('#speed').value = String(sp);
    playing = true; playingAt = 0;
    const t0 = performance.now(); load(idx[id], 0, true);
    while (!playingAt && performance.now() - t0 < 4000) await nextFrame();
    await nextFrame(); await nextFrame();
    const out = { id, speed: sp, rate: audio.playbackRate, played: !!playingAt,
                  caption_ms: playingAt ? Math.abs(captionAt - playingAt) : 9999, focus_ms: playingAt ? Math.abs(focusFrameAt - playingAt) : 9999,
                  caption_ok: $('#cap').textContent === S[idx[id]].text, focus_ok: focusIds.join() === (S[idx[id]].focus || []).join() };
    if (!out.caption_ok || !out.focus_ok || out.rate !== sp) out.caption_ms = 9999;
    setPlaying(false); return out;
  },
  jumpChapter: jump,
  langSwitchKeeps() {
    const before = S[Math.min(5, S.length - 1)].id; load(idx[before], 0, false);
    const other = lang === 'en' ? 'zh' : 'en', l0 = lang, after = switchLang(other), cap1 = $('#cap').textContent, back = switchLang(l0);
    return { ok: after === before && back === before && cap1 === SL[other][idx[before]].text, before, after, back, lang };
  },
  setCaptions, setSpeed, switchLang, get lang() { return lang; },
  voiceSwitchKeeps() {
    const before = S[Math.min(5, S.length - 1)].id; load(idx[before], 0, false);
    const after = switchVoice('aliyun'), back = switchVoice('aliyun');   // one voice now: re-selecting it must keep the sentence
    return { ok: after === before && back === before && audio.src.includes(`/audio/${voice}/`), before, after, back, voice };
  },
};

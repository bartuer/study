// lab/picture2d.js -- the hand-drawn place page (kitchen2d.html, bank2d.html): picture + traced outlines + learn/quiz.
import { glossMap } from "./placeui.js";
const $ = id => document.getElementById(id);
const say = (t, o) => window.clip ? clip.play(t, o) : Promise.resolve("none");
const sayEn = t => say(t, { voice: { lang: "en-US" } });
// ?p=bank (owner 08:50Z, translated: "as a test, besides the kitchen add a bank"); ?v=wan = the kitchen drawn by wan2.7-image
// owner 09:46Z (translated): "the link points to the kitchen, not the bank" -- the Lark link card drops "?p=bank", so the
// bank has its own file lab/bank2d.html (a copy of this page, bin/pageicons.py keeps both heads) and the place is read
// from the file name first
// plan 05 C.3: every 2D deck of data/decks.json is a hand-drawn place (bin/place2d.py -> illus/<file>.{webp,json,spots.json}).
// The deck comes from the FILE NAME first (lab/2d/<file>.html, one stub per deck, because the Lark link card drops the
// query), then from ?p=<file> (place2d.html); the first two pictures keep their old names (kitchen2d, bank2d).
const Q = new URLSearchParams(location.search), FN = location.pathname.split("/").pop().replace(/\.html$/, "");
const LEGACY = { kitchen2d: "kitchen", bank2d: "bank" }, P0 = /^[a-z]_[a-z0-9_]+$/.test(FN) ? FN : LEGACY[FN] ? (FN === "kitchen2d" && Q.get("p") === "bank" ? "bank" : LEGACY[FN]) : (Q.get("p") || "kitchen").replace(/[^\w-]/g, "");
const P = P0 === "kitchen" && Q.get("v") === "wan" ? "kitchen-wan" : P0;
const DK = await fetch(`bank/deck/${P}.json`).then(r => r.ok ? r.json() : null).catch(() => null);   // cards + intro of a generated deck
const NAME = DK?.name_zh || { kitchen: "厨房", "kitchen-wan": "厨房", bank: "银行" }[P] || P;
const INTRO = DK?.intro || `这是一张手绘的${NAME}插图。学习时点下面的英文单词，图上会框出那个东西，并读英文和中文。小测时会显示并读出英文单词，你在图上点出那个东西。`;
const DECK = { kitchen: "p_kitchen_0", "kitchen-wan": "p_kitchen_0", bank: "p_bank_0" }[P] || P;   // data/decks.json "file"
addEventListener("pagehide", () => { if (quiz?.rec && !quiz.rec.done) quiz.rec.leave(); });
document.getElementById("pname").textContent = NAME; document.title = `场景词典 · ${NAME}（手绘）`; document.getElementById("img").alt = NAME + "插图";
const a3 = document.querySelector('a[href="kitchen.html"]'); if (a3) { if (P === "bank") a3.href = "place.html"; else if (P !== "kitchen" && P !== "kitchen-wan") a3.remove(); }
const [meta, gl, sam] = await Promise.all([fetch(`illus/${P}.json`).then(r => r.json()),
  glossMap(),
  fetch(`illus/${P}.spots.json`).then(r => r.ok ? r.json() : null).catch(() => null)]);   // SlimSAM outlines (bin/sam-outline.cjs), if made
// deck pages: every deck word is a chip; a word with a checked box/outline is also a hotspot (and asked in the quiz)
const BOX = Object.fromEntries(meta.words.map(w => [w.word, w])), DC = Object.fromEntries((DK?.cards || []).map(c => [c.word, c]));
const W = DK ? DK.cards.map(c => ({ word: c.word, box: BOX[c.word]?.box || null, zh: gl[c.word] || c.zh }))
  : meta.words.map(w => ({ ...w, zh: gl[w.word] || "" }));
$("n").textContent = W.length;
$("src").textContent = `插图：${meta.model}（${meta.seconds?.draw ?? "?"} 秒）· 位置：${meta.locator} 识别并复核${sam ? " · 轮廓：SlimSAM" : ""}`;
const AR = meta.size ? meta.size[0] / meta.size[1] : 1;
function fit() { const r = document.querySelector(".pic").getBoundingClientRect(), w = Math.min(r.width, r.height * AR);
  Object.assign($("frame").style, { width: w + "px", height: w / AR + "px" }); }
new ResizeObserver(fit).observe(document.querySelector(".pic")); fit();
$("img").src = `illus/${meta.image}`;
// one shape per word: the SlimSAM outline when there is one (exact boundary, owner 08:46Z "polygon, not a box"), else the box
const NS = "http://www.w3.org/2000/svg", ov = document.createElementNS(NS, "svg");
ov.setAttribute("viewBox", "0 0 1000 1000"); ov.setAttribute("preserveAspectRatio", "none"); ov.classList.add("ov"); $("frame").append(ov);
const sx = sam ? 1000 / sam.w : 0, sy = sam ? 1000 / sam.h : 0;
W.forEach(w => { const pl = sam?.polys?.[w.word]?.filter(Boolean); w.poly = pl?.length ? pl.map(p => p.map(([x, y]) => [x * sx / 1000, y * sy / 1000])) : null; });
const spots = W.map((w, i) => { const g = document.createElementNS(NS, "g"); g.classList.add("spot");
  const shapes = w.poly || (w.box ? [[[w.box[0], w.box[1]], [w.box[2], w.box[1]], [w.box[2], w.box[3]], [w.box[0], w.box[3]]]] : []);   // no box: a chip only
  for (const p of shapes) { const e = document.createElementNS(NS, "polygon"); e.setAttribute("points", p.map(([x, y]) => `${x * 1000},${y * 1000}`).join(" ")); g.append(e); }
  ov.append(g); return g; });
const clear = () => spots.forEach(s => s.setAttribute("class", "spot"));
let quiz = null;
async function learn(i, b) {
  window.who?.log({ deck: DECK, form: "2d", card: W[i].word, mode: "learn", event: "show" });
  window.clip?.unlock(); quiz = null; clearTimeout(timer); document.querySelectorAll(".chips button").forEach(x => x.classList.toggle("cur", x === b));
  clear(); spots[i].setAttribute("class", "spot on"); $("w").textContent = W[i].word; $("zh").textContent = W[i].zh;
  await sayEn(W[i].word); await say(W[i].zh);
}
$("chips").replaceChildren(...W.map((w, i) => { const b = document.createElement("button"); b.textContent = w.word; b.onclick = () => learn(i, b); return b; }));
// quiz (owner 07:58Z): hear + read the ENGLISH word, tap the object; the Chinese appears when you find it
// every box under the finger, smallest first (lid sits inside pot, bacon inside pan, water inside sink)
function hitsAt(e) { const r = $("frame").getBoundingClientRect(), x = (e.clientX - r.left) / r.width, y = (e.clientY - r.top) / r.height, pad = .012;
  const inPoly = (P, x, y) => { let k = false; for (let i = 0, j = P.length - 1; i < P.length; j = i++) { const [xi, yi] = P[i], [xj, yj] = P[j];
    if ((yi > y) !== (yj > y) && x < (xj - xi) * (y - yi) / (yj - yi) + xi) k = !k; } return k; };
  const near = (P, x, y) => inPoly(P, x, y) || [[pad, 0], [-pad, 0], [0, pad], [0, -pad]].some(([a, b]) => inPoly(P, x + a, y + b));   // finger slack
  const inside = W.map((w, i) => [i, w.box]).filter(([i, b]) => b && x >= b[0] - pad && x <= b[2] + pad && y >= b[1] - pad && y <= b[3] + pad
    && (!W[i].poly || W[i].poly.some(P => near(P, x, y))));
  inside.sort((a, b) => (a[1][2] - a[1][0]) * (a[1][3] - a[1][1]) - (b[1][2] - b[1][0]) * (b[1][3] - b[1][1]));
  return inside.map(([i]) => i); }
$("frame").addEventListener("click", e => {
  const hits = hitsAt(e);
  if (!quiz) { if (hits.length) learn(hits[0], document.querySelectorAll(".chips button")[hits[0]]); return; }   // learn: tap the picture too
  const t = quiz.list[quiz.i], ok = hits.some(k => W[k] === t), i = hits.length ? hits[0] : -1;   // right if the target's box is anywhere under the finger
  if (quiz.done) return;
  clear();
  quiz.rec?.tap(i >= 0 ? W[i].word : "", ok);   // plan 05 B.3: who.js logs the tap (right -> answer row)
  if (ok) { clearTimeout(timer); quiz.done = true; quiz.ok += quiz.miss ? 0 : 1; spots[W.indexOf(t)].setAttribute("class", "spot ok"); $("w").textContent = t.word; $("zh").textContent = t.zh; $("hint").textContent = "对！";
    say(t.zh).then(() => setTimeout(next, 500)); }
  else { quiz.miss = true; arm(); if (i >= 0) spots[i].setAttribute("class", "spot no"); $("hint").textContent = "不对，再听一遍"; sayEn(t.word); }
});
// owner 09:58Z (translated): "after starting the quiz the sound did not play at once -- it should play immediately, and
// if I do not tap, move on to the next word by itself".  (The speak call had been commented out by the 08:27Z edit.)
// Each question: the word is shown and spoken at once, repeated once after 4 s; with no correct tap after WAIT ms the
// answer is shown (outline + Chinese) and the quiz moves on; any tap restarts the wait.
const WAIT = 9000;
let timer = null;
const arm = () => { clearTimeout(timer); timer = setTimeout(timeUp, WAIT); };
function timeUp() {
  if (!quiz || quiz.done) return; quiz.done = true; const t = quiz.list[quiz.i]; quiz.miss = true; clear(); quiz.rec?.reveal();
  spots[W.indexOf(t)].setAttribute("class", "spot on"); $("w").textContent = t.word; $("zh").textContent = t.zh; $("hint").textContent = "在这里 →";
  say(t.zh).then(() => setTimeout(next, 900));
}
function next() {
  clearTimeout(timer); if (quiz.rec && !quiz.rec.done) quiz.rec.leave(); quiz.i++; quiz.miss = false; quiz.done = false; clear();
  if (quiz.i >= quiz.list.length) { $("hint").textContent = `小测完成：一次答对 ${quiz.ok}/${quiz.list.length}`; $("w").textContent = ""; $("zh").textContent = ""; quiz = null; return; }
  const t = quiz.list[quiz.i], my = quiz.i;
  $("w").textContent = t.word + " 🔊"; $("zh").textContent = ""; $("hint").textContent = `第 ${quiz.i + 1}/${quiz.list.length} 题：在图上点出这个东西（点单词再听）`;   // owner 08:27Z: show the word
  quiz.rec = window.who?.card(DECK, "2d", t.word, "quiz");
  sayEn(t.word).then(() => { if (quiz && quiz.i === my) quiz.rec?.played(); }); arm();
  setTimeout(() => { if (quiz && quiz.i === my && !quiz.done) { sayEn(t.word); quiz.rec?.replay(); } }, 4000);
}
// tap the word to hear it again (the hint says so; this handler was lost when the page moved into this module)
$("w").style.cursor = "pointer";
$("w").addEventListener("click", () => { if (quiz && quiz.i >= 0 && quiz.i < quiz.list.length && !quiz.done) { sayEn(quiz.list[quiz.i].word); quiz.rec?.replay(); arm(); } });
$("quizB").onclick = () => { window.clip?.unlock(); quiz = { list: W.filter(w => w.box).sort(() => Math.random() - .5).slice(0, 8), i: -1, ok: 0 }; next(); };
$("introB").onclick = () => { window.clip?.unlock(); let sh = $("introSheet");
  if (!sh) { sh = document.createElement("div"); sh.id = "introSheet"; sh.innerHTML = '<div class="box"><b>这个场景</b><span></span></div>'; sh.onclick = () => { sh.hidden = true; window.clip?.stop(); }; document.body.append(sh); }
  sh.querySelector("span").textContent = INTRO; sh.hidden = false; say(INTRO); };
await new Promise(r => $("img").complete ? r() : ($("img").onload = r, $("img").onerror = r));
window.__place = { words: W.length, image: meta.image, outlines: W.filter(w => w.poly).length, pick: (x, y) => { const h = hitsAt({ clientX: x, clientY: y }); return h.map(i => W[i].word); }, learn: i => learn(i, document.querySelectorAll(".chips button")[i]), boxes: W.map(w => w.box) };

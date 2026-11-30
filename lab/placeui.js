// lab/placeui.js -- the learn/quiz UI shared by the place scenes (kitchen.html, farm.html; place.html = the bank keeps
// its own copy).  The page builds the 3D stage and a list of hotspots; this module adds the word chips, the camera
// glide + pulsing ring on a word, and the quiz (hear the Chinese, tap the object in the scene).
//
//   import { placeUI } from "./placeui.js";
//   placeUI({ THREE, renderer, scene, cam, ctl, root, words: [{ word, zh, obj }], intro, unit })
//     root  = the group the raycaster searches; obj = the Object3D that stands for the word
//     unit  = scene units per "metre" (ring size, glide distance); 1 for the GLB scenes, ~LDU*k for LDraw
const $ = id => document.getElementById(id);
const say = (t, o) => window.clip ? clip.play(t, o) : Promise.resolve("none");
const sayEn = t => say(t, { voice: { lang: "en-US" } });

// deck / form (plan 05 B.3): who.js logs each card as an event row; deck = data/decks.json "file"
export function placeUI({ THREE, renderer, scene, cam, ctl, root, words, intro, unit = 1, mixers = [], deck = "", form = "kenney" }) {
  deck ||= { "farm.html": "p_farm_0", "kitchen.html": "p_kitchen_0", "place.html": "p_bank_0" }[location.pathname.split("/").pop()] || "place";
  const cv = renderer.domElement;
  $("n").textContent = words.length;
  const ring = new THREE.Mesh(new THREE.TorusGeometry(.45 * unit, .05 * unit, 10, 40), new THREE.MeshBasicMaterial({ color: 0xe8590c }));
  ring.rotation.x = Math.PI / 2; ring.visible = false; scene.add(ring);
  let glide = null;
  function focus(w) {
    if (!w.obj.children.length && !w.obj.isMesh) { ring.visible = false; return; }   // chip-only word: no place in the scene
    const b = new THREE.Box3().setFromObject(w.obj), c = b.getCenter(new THREE.Vector3()), sz = b.getSize(new THREE.Vector3());
    ring.position.set(c.x, b.min.y + .03 * unit, c.z); ring.scale.setScalar(Math.max(.6, Math.max(sz.x, sz.z) / unit * 1.3)); ring.visible = true;
    const dir = cam.position.clone().sub(ctl.target).normalize(), dist = Math.max(2.4 * unit, sz.length() * 2.2);
    glide = { t0: performance.now(), fromT: ctl.target.clone(), toT: c.clone(), fromP: cam.position.clone(),
      toP: c.clone().add(dir.multiplyScalar(dist)).setY(Math.max(c.y + 1.2 * unit, c.y + dist * .55)) };
  }
  const clock = new THREE.Clock();
  renderer.setAnimationLoop(t => {
    const r = cv.getBoundingClientRect();
    if (r.width && cv.width !== Math.round(r.width * renderer.getPixelRatio())) { renderer.setSize(r.width, r.height, false); cam.aspect = r.width / r.height; cam.updateProjectionMatrix(); }
    const dt = clock.getDelta(); mixers.forEach(m => m.update(dt));
    if (ring.visible) ring.scale.multiplyScalar(1 + Math.sin(t / 160) * .004);
    if (glide) { const p = Math.min(1, (t - glide.t0) / 900), e = p * p * (3 - 2 * p); ctl.target.lerpVectors(glide.fromT, glide.toT, e); cam.position.lerpVectors(glide.fromP, glide.toP, e); if (p >= 1) glide = null; }
    ctl.update(); renderer.render(scene, cam);
  });
  let quiz = null;
  addEventListener("pagehide", () => { if (quiz?.rec && !quiz.rec.done) quiz.rec.leave(); });
  async function learn(i, b) {
    window.who?.log({ deck, form, card: words[i].word, mode: "learn", event: "show" });
    window.clip?.unlock(); if (quiz) { quiz = null; clearTimeout(timer); } document.querySelectorAll(".chips button").forEach(x => x.classList.toggle("cur", x === b));
    const w = words[i]; $("w").textContent = w.word; $("zh").textContent = w.zh; $("show").textContent = w.show || ""; focus(w);
    await sayEn(w.word); await say(w.zh);
  }
  $("chips").replaceChildren(...words.map((w, i) => { const b = document.createElement("button"); b.textContent = w.word; b.onclick = () => learn(i, b); return b; }));
  const ray = new THREE.Raycaster(), ndc = new THREE.Vector2(); let down = null;
  cv.addEventListener("pointerdown", e => { down = { x: e.clientX, y: e.clientY }; });
  cv.addEventListener("pointerup", e => {
    if (!quiz || !down || Math.hypot(e.clientX - down.x, e.clientY - down.y) > 8) return;
    const r = cv.getBoundingClientRect(); ndc.set((e.clientX - r.left) / r.width * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1); ray.setFromCamera(ndc, cam);
    const hit = ray.intersectObjects(root.children, true).find(h => h.object.isMesh); if (!hit) return;
    const target = quiz.list[quiz.i], hitW = words.find(w => { let o = hit.object; while (o) { if (o === w.obj) return true; o = o.parent; } return false; });
    if (quiz.done) return;
    quiz.rec?.tap(hitW ? hitW.word : "", !!(hitW && hitW.obj === target.obj));
    if (hitW && hitW.obj === target.obj) { clearTimeout(timer); quiz.done = true; quiz.ok += quiz.miss ? 0 : 1; $("hint").textContent = "对！"; $("w").textContent = target.word; $("zh").textContent = target.zh;
      focus(target); say(target.zh).then(() => setTimeout(nextQ, 400)); }
    else { quiz.miss = true; arm(); $("hint").textContent = "不对，再听一遍"; sayEn(target.word); }
  });
  // quiz (owner 11-30 07:58Z, translated: "the logic is wrong -- it should SAY ENGLISH and let me point at the object,
  // not say Chinese"): the English word is shown and spoken, the Chinese appears when it is found; tap the word to hear again
  // owner 09:58Z (translated): "the sound should start as soon as the quiz starts, and move on by itself if I don't tap":
  // spoken at once, again after 4 s; no correct tap within WAIT -> show where it is (ring + Chinese) and go on
  const WAIT = 9000; let timer = null;
  const arm = () => { clearTimeout(timer); timer = setTimeout(timeUp, WAIT); };
  function timeUp() {
    if (!quiz || quiz.done) return; quiz.done = true; quiz.miss = true; const t = quiz.list[quiz.i]; quiz.rec?.reveal();
    $("w").textContent = t.word; $("zh").textContent = t.zh; $("hint").textContent = "在这里 →"; focus(t); say(t.zh).then(() => setTimeout(nextQ, 900));
  }
  async function nextQ() {
    clearTimeout(timer); if (quiz.rec && !quiz.rec.done) quiz.rec.leave(); quiz.i++; quiz.miss = false; quiz.done = false;
    if (quiz.i >= quiz.list.length) { $("hint").textContent = `小测完成：一次答对 ${quiz.ok}/${quiz.list.length}`; $("w").textContent = ""; $("zh").textContent = ""; quiz = null; return; }
    // owner 08:27Z (translated): "only a sound icon shows, no information -- better show the English word": the word is
    // written AND spoken; the Chinese stays hidden until the object is found
    const w = quiz.list[quiz.i], my = quiz.i; $("w").textContent = w.word + " 🔊"; $("zh").textContent = ""; $("show").textContent = `第 ${quiz.i + 1}/${quiz.list.length} 题：在场景里点出这个东西（点单词再听）`;
    $("hint").textContent = "小测：听英文，在场景里点出那个东西"; ring.visible = false; quiz.rec = window.who?.card(deck, form, w.word, "quiz"); arm();
    setTimeout(() => { if (quiz && quiz.i === my && !quiz.done) { sayEn(w.word); quiz.rec?.replay(); } }, 4000);
    await sayEn(w.word); if (quiz && quiz.i === my) quiz.rec?.played();
  }
  $("w").style.pointerEvents = "auto"; $("w").style.cursor = "pointer";
  $("w").addEventListener("click", () => { if (quiz && quiz.i >= 0 && quiz.i < quiz.list.length) { sayEn(quiz.list[quiz.i].word); quiz.rec?.replay(); arm(); } });
  $("quizB").onclick = () => { window.clip?.unlock(); const uniq = [...new Map(words.filter(w => w.obj.children.length || w.obj.isMesh).map(w => [w.obj, w])).values()]   // plan 05 C.2: a chip-only word (empty group) is not asked.sort(() => Math.random() - .5).slice(0, 8);
    quiz = { list: uniq, i: -1, ok: 0 }; $("hint").textContent = "小测：听英文，在场景里点出那个东西"; nextQ(); };
  $("introB").onclick = () => { window.clip?.unlock(); let sh = document.getElementById("introSheet");
    if (!sh) { sh = document.createElement("div"); sh.id = "introSheet"; sh.innerHTML = '<div class="box"><b>这个场景</b><span></span></div>'; sh.onclick = () => { sh.hidden = true; window.clip?.stop(); }; document.body.append(sh); }
    sh.querySelector("span").textContent = intro; sh.hidden = false; say(intro); };
  return { learn: i => learn(i, document.querySelectorAll(".chips button")[i]), focus };
}

// gloss_zh "n. 母牛,奶牛" -> "母牛"; "(美check) n. 支票" -> "支票"; "v. / n. 订金,..." -> "订金".  SENSE overrides the first
// sense where the place means another one (bank: "(河海湖的)岸" -> 银行).
const SENSE = { bank: "银行", cook: "厨师", dollar: "美元", toast: "烤面包", hay: "干草", sheep: "绵羊", safe: "保险柜", clerk: "职员",
  gold: "黄金", guard: "保安", plant: "盆栽", telephone: "电话", computer: "电脑", queue: "排队", counter: "柜台", wallet: "钱包" };
export const cleanGloss = s => (s || "").replace(/^\s*\([^)]*\)\s*/, "").replace(/^[\/\s]*(?:(?:n|v|vt|vi|adj|adv|prep|conj|pron|int|num|art|aux|modal)\.\s*\/?\s*)+/i, "")
  .replace(/^\([^)]*\)/, "").split(/[;；,，]/)[0].trim();
// plan 05 D.2: the cleaned map is precomputed (bin/glossmap.cjs -> lab/gloss.json, 36 KB gz) instead of fetching the
// whole word list (97 KB gz) and cleaning it on every page load; same text, so the same prerendered clips.
export async function glossMap() {
  const r = await fetch("gloss.json").catch(() => null);
  if (r?.ok) return await r.json();
  const g = (await (await fetch("../data/gaokao3500.json")).json()).words;
  return { ...Object.fromEntries(g.map(w => [w.word, cleanGloss(w.gloss_zh)])), ...SENSE };
}
export const glossSource = () => ({ SENSE, cleanGloss });

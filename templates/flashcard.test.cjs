const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const {webcrypto} = require("node:crypto");

const html = fs.readFileSync(process.argv[2], "utf8");
const deck = JSON.parse(html.match(/id="deck">([\s\S]*?)<\/script>/)[1]);
const script = html.match(/<script>\s*([\s\S]*?)<\/script>/)[1];
let clock = 0, downloads = 0, shared = null;
class Element {
  constructor() { this.children = []; this.hidden = false; this.value = ""; this.classList = {add(){},remove(){}}; }
  replaceChildren() { this.children = []; }
  append(child) { this.children.push(child); }
  addEventListener() {}
  setPointerCapture() {}
  focus() {}
  click() { downloads++; }
}
const elements = new Map();
const get = id => {
  if (!elements.has(id)) elements.set(id, new Element());
  return elements.get(id);
};
get("deck").textContent = JSON.stringify(deck);
const context = vm.createContext({
  document: {getElementById:get,createElement:()=>new Element()},
  window: {addEventListener(){}}, navigator: {},
  crypto:webcrypto,performance:{now:()=>clock},Date,BigInt,Uint8Array,File,
  matchMedia:()=>({matches:true}),devicePixelRatio:1,
  URL:{createObjectURL:()=> "blob:result",revokeObjectURL(){}},
  requestAnimationFrame:callback=>{clock+=1;callback(clock);}
});
vm.runInContext(script,context);
const run = code => vm.runInContext(code,context);
function swipe(right, input="touch") {
  get("card").onpointerdown({isPrimary:true,button:0,pointerId:1,clientX:100,clientY:100,pointerType:input});
  clock+=120;
  get("card").onpointerup({pointerId:1,clientX:right?200:0,clientY:100});
}
async function check() {
  get("card").onpointerdown({isPrimary:true,button:0,pointerId:1,clientX:0,clientY:0,pointerType:"touch"});
  get("card").onpointercancel();
  get("card").onpointerup({pointerId:1,clientX:100,clientY:0});
  assert.equal(run("attempts.length"),0);
  get("reveal").onclick();
  assert.equal(get("answer").textContent,deck.items[0].expected);
  assert.equal(get("answer").hidden,false);
  // u4 07:08Z two-sided card: card 0 was flipped by the button; every other card needs one flip swipe first.
  for (let i=0;i<50;i++) {
    if (i>0) { swipe(false); assert.equal(run("attempts.length"),i); assert.equal(run("flipped"),true); assert.equal(get("answer").hidden,false); }
    swipe(i%2===0,i===0?"pen":"touch");
    assert.equal(run("flipped"),false);
  }
  assert.equal(run("attempts.length"),50);
  assert.equal(run("new Set(attempts.map(a=>a.id)).size"),50);
  assert.equal(run("attempts.filter(a=>a.correct).length"),25);
  assert.equal(run("attempts[0].input"),"pen");
  assert.equal(get("finish").hidden,false);
  assert.equal(get("play").hidden,true);
  assert.equal(run("percentile(swipeMs)"),1);
  await get("send").onclick();
  assert.equal(downloads,1);
  context.navigator.canShare=()=>true;
  context.navigator.share=async payload=>{shared=payload.files[0];};
  await get("send").onclick();
  const result=JSON.parse(await shared.text());
  assert.equal(result.attempts.length,50);
  assert.equal(result.metrics.swipe_p95_ms,1);
  fs.writeFileSync(process.argv[3],JSON.stringify(result));
  context.navigator.share=async()=>{const e=Error();e.name="AbortError";throw e;};
  await get("send").onclick();
  assert.match(get("status").textContent,/cancelled/);
  assert.equal(run("attempts.length"),50);

  run("deck.mode='choice';index=0;attempts.length=0;for(const item of deck.items)item.choices=['wrong',item.expected];render()");
  get("choices").children[0].onclick({pointerType:"touch"});
  assert.equal(run("attempts[0].correct"),false);
  run("deck.mode='spell';index=0;attempts.length=0;render()");
  get("response").value="  "+deck.items[0].expected.toUpperCase()+"  ";
  get("typing").onsubmit({preventDefault(){}});
  assert.equal(run("attempts[0].correct"),true);
  assert.equal(run("attempts[0].input"),"text");
  console.log("frontend PASS: 50 unique attempts, scoring, pen, cancelled gesture, share/download/cancel, choice/spell");
}
check().catch(error=>{console.error(error);process.exitCode=1;});

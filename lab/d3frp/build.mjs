// lab/d3frp/build.mjs -- builds lab/d3frp/index.html (one offline file: D3 7.9 + RxJS 7.8 + highlight.js 11 + 27 Aliyun clips inlined).
// usage (from lab/d3frp): D3_MIN=.../d3.min.js RX_MIN=.../rxjs.umd.min.js HLJS=.../highlight.js/lib/index.js HL_CSS=.../github.min.css
//   AUDIR=<dir of NN.mp3 rendered from src/narration.json> OUT=index.html node build.mjs   (npm pack d3@7 rxjs@7 highlight.js@11)
import fs from "fs";
import { createRequire } from "module";
const require = createRequire(import.meta.url);
const hljs = require(process.env.HLJS);
const d3 = fs.readFileSync(process.env.D3_MIN, "utf8");
const rx = fs.readFileSync(process.env.RX_MIN, "utf8");
const css = fs.readFileSync(process.env.HL_CSS, "utf8");
const AUDIR = process.env.AUDIR || "audio";
const AUD = fs.readdirSync(AUDIR).filter(f => f.endsWith(".mp3")).sort().map(f => "data:audio/mpeg;base64," + fs.readFileSync(AUDIR + "/" + f).toString("base64"));
const svg = (w, h) => `<svg viewBox="0 0 ${w} ${h}" width="100%" style="max-width:${w}px"></svg>`;
const EX = {
  "00-timeline":   { title: "D3 与 FRP 的十几年", stage: svg(480, 260) },
  "01-imperative": { title: "类 C：for + if", stage: svg(360, 135) },
  "02-declarative":{ title: "D3：数据 → 图形的映射", stage: svg(360, 135) },
  "03-join":       { title: "数据联接 enter / update / exit", stage: `<button>换一批数据</button><br>${svg(480, 165)}` },
  "04-drag":       { title: "FRP 拖拽", stage: `<div class="area"><div class="box">拖我</div></div>` },
  "05-search":     { title: "FRP 搜索联想", stage: `<input placeholder="输入 d / da / f / fr ..."><div class="out">（等待输入）</div>` },
  "06-live":       { title: "FRP + D3 实时曲线", stage: `<button>来一个尖峰</button><br>${svg(480, 165)}` },
};
for (const k in EX) {
  const src = fs.readFileSync(`src/${k}.js`, "utf8").replace(/\n$/, "");
  EX[k].src = src;
  EX[k].html = src.split("\n").map((l, i) =>
    `<div class="ln" data-n="${i + 1}"><span class="no">${i + 1}</span>${hljs.highlight(l, { language: "javascript" }).value || " "}</div>`).join("");
}
// 旁白：每一步 = [例子, 高亮行, 文字]
const S = (ex, lines, html) => `<section class="step" data-ex="${ex}" data-lines="${lines}">${html}</section>`;
const steps = [
S("00-timeline", "", `<h1>D3.js 与 FRP<br><small>不写 for 和 if 的编程</small></h1>
<p>往下滑。右边（手机上是上方）是<b>代码</b>和它的<b>运行效果</b>，旁白滑到哪里，代码就高亮到哪里。右上角 <i class="i i-refresh-cw"></i> 重跑，<i class="i i-volume-2"></i> 静音，<i class="i i-skip-forward"></i> 自动讲解。</p>`),
S("00-timeline", "1-11", `<h2>一点历史</h2>
<p>2009 年斯坦福的 Mike Bostock 做了 Protovis。2010 年他加入<b>纽约时报图形组</b>，2011 年发布 D3.js。之后几年 NYT 的大选、经济、体育互动图有大量是 D3 做的，D3 一度就是“新闻数据可视化”的代名词。</p>
<p>FRP 更早：1997 年 Conal Elliott 和 Paul Hudak 在 Haskell 里的 Fran 系统提出“随时间变化的值”这个抽象。</p>`),
S("00-timeline", "14,18-26", `<p>这条时间线本身就是 D3 画的。注意第 18 行：<code>selectAll("g").data(events).join("g")</code>，8 个事件变成 8 个分组，<b>没有 for</b>。颜色是第 14 行的 <code>scaleOrdinal</code> 按类别查出来的，<b>没有 if</b>。</p>`),
S("01-imperative", "", `<h2>1. 同一张柱状图，类 C 写法</h2><p>先看我们熟悉的样子：</p>`),
S("01-imperative", "4", `<p>第 4 行：重画之前得<b>手动清理</b>旧元素，不然会叠在一起。</p>`),
S("01-imperative", "5-10", `<p>第 5 行：<b>for 循环</b>，自己管下标 <code>i</code>，自己创建元素、一个属性一个属性地设置。</p>`),
S("01-imperative", "11-12", `<p>第 11–12 行：<b>if / else</b> 决定颜色。程序描述的是<b>“怎么做”</b>：一步一步地改状态。</p>`),
S("02-declarative", "", `<h2>2. 同一张图，D3 写法</h2><p>结果一模一样，但代码里<b>没有循环、没有分支、没有清理</b>。</p>`),
S("02-declarative", "3-4", `<p>第 3–4 行是两个<b>比例尺</b>。比例尺就是函数：<code>x(15)</code> 得到像素宽度，<code>color(23)</code> 得到 "tomato"。</p><p>原来的 <code>if (v&gt;20)</code> 被一个<b>阈值比例尺</b>吸收了：分支变成了数据（domain/range）。</p>`),
S("02-declarative", "6-9", `<p>第 8–9 行是 D3 的灵魂：<code>.data(data).join("rect")</code>。意思是“<b>让 rect 的集合和这个数组一一对应</b>”。缺几个补几个、多几个删几个，循环在库里，不在你的代码里。</p>`),
S("02-declarative", "10-13", `<p>第 10–13 行：每个属性都是<b>数据的函数</b>。<code>.attr("width", x)</code> 直接把比例尺函数传进去，相当于 <code>d ↦ x(d)</code>。</p><p>这就是本质差异：类 C 写<b>过程</b>，D3 写<b>映射</b>。</p>`),
S("03-join", "", `<h2>3. 数据变了怎么办？对账</h2><p>点右边的“换一批数据”多试几次：<span style="color:seagreen">绿色</span>是新来的，<span style="color:steelblue">蓝色</span>是留下的，<span style="color:tomato">红色</span>是要离开的。</p>`),
S("03-join", "8", `<p>第 8 行给数据一个 <b>key</b>（<code>d =&gt; d.id</code>）。D3 拿新数组和屏幕上已有的图形按 key 对账，算出三个集合。</p>`),
S("03-join", "10-16", `<p>第 10–16 行：对三个集合<b>分别声明它们应该是什么样</b>：enter 从底部长出、update 变蓝、exit 变红并缩回去再删除。</p><p>你不需要写“如果这个 id 以前存在就……否则……”，那个 if 由 join 替你做了。</p>`),
S("03-join", "18-19", `<p>第 18–19 行：过渡动画也是声明式的，只说“最终状态”，中间帧由 D3 插值。</p>`),
S("04-drag", "", `<h2>4. FRP：事件是随时间变化的数组</h2><p>FRP（函数式响应式编程）把鼠标、键盘、网络这些“一次次回调”看成一条条<b>流</b>。流和数组一样可以 map、filter、合并、截断。试试拖动右边的方块。</p>`),
S("04-drag", "7-9", `<p>第 7–9 行：三条流。按下 <code>down$</code>、移动 <code>move$</code>、松开 <code>up$</code>（结尾的 $ 是“流”的命名习惯）。</p>`),
S("04-drag", "11-20", `<p>第 11–20 行就是“拖拽”的完整定义：<b>每次按下，切换到之后的移动，直到松开为止</b>。</p><p>类 C 写法需要一个 <code>isDragging</code> 标志位，在三个回调里分别置真、判断、置假。这里没有标志位：<code>takeUntil(up$)</code> 让子流结束，<b>流的生命周期本身就是状态</b>。</p>`),
S("05-search", "", `<h2>5. FRP：回调地狱消失了</h2><p>在右边输入框里快速打 <code>d</code>、<code>da</code>、<code>f</code>。假接口会随机延迟，还有 20% 概率失败。</p>`),
S("05-search", "10-15", `<p>第 10–15 行是模拟的网络请求。这里的 if 是在模拟“外部世界会出错”，不是业务逻辑。</p>`),
S("05-search", "17-20", `<p>第 19 行 <code>debounceTime</code>：停手 250ms 才发请求。第 20 行 <code>distinctUntilChanged</code>：和上次一样就不发。回调写法要自己维护 timer 和 lastQuery。</p>`),
S("05-search", "21-25", `<p>第 21 行 <code>switchMap</code>：新输入来了，<b>自动取消</b>还没回来的旧请求，旧结果永远不会覆盖新结果。</p><p>第 22–25 行：超时、重试两次、出错兜底，全是算子。回调写法里这些就是一层套一层的缩进。</p>`),
S("06-live", "", `<h2>6. FRP + D3：状态 = 事件流的折叠</h2><p>右边的曲线每 200ms 走一步，点按钮插入一个尖峰。</p>`),
S("06-live", "11-13", `<p>第 11–13 行：两条事件流，定时的 <code>tick$</code> 和按钮的 <code>spike$</code>，各自被 map 成带类型的事件。</p>`),
S("06-live", "16-19", `<p>第 16–19 行：每种事件对应一个<b>纯函数</b>“旧状态 → 新状态”。用<b>查表</b> <code>step[ev.kind]</code> 代替了 switch / if。</p>`),
S("06-live", "21-23", `<p>第 21–23 行：<code>merge</code> 合并两条流，<code>scan</code> 把它们<b>折叠</b>成“最近 40 个点”。scan 就是随时间展开的 reduce：<b>状态不是你改出来的，是从事件流算出来的</b>。最后交给 D3 的 line 生成器画出来。</p>`),
S("06-live", "", `<h2>本质差异</h2>
<table><tr><th>类 C</th><th>D3 / FRP</th></tr>
<tr><td>for 循环</td><td>data().join()、map、scan</td></tr>
<tr><td>if / switch</td><td>比例尺、查表、filter、switchMap</td></tr>
<tr><td>可变变量、标志位</td><td>状态 = 事件流的折叠</td></tr>
<tr><td>手动创建 / 删除 / 对账</td><td>enter / update / exit</td></tr>
<tr><td>计时器、取消、重试</td><td>debounceTime、switchMap、retry</td></tr></table>
<p>for 和 if 并没有消失，只是被搬进了库里。你的代码只剩<b>“是什么”</b>，不再写<b>“怎么做”</b>。</p>
<p class="foot">D3 v7.9 · RxJS 7.8 已内嵌，可离线打开。严格意义的 FRP 区分连续的 Behavior 和离散的 Event；RxJS 属于“响应式流”，是工程上最常用的近似。</p>`),
].join("\n");

const html = `<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<link rel="stylesheet" href="../icons.css">
<title>D3.js 与 FRP：不写 for 和 if 的编程</title>
<style>${css}
*{box-sizing:border-box}
body{margin:0;font:16px/1.75 -apple-system,"PingFang SC","Noto Sans CJK SC","Microsoft YaHei",sans-serif;color:#222;background:#fff}
.wrap{display:flex;max-width:1280px;margin:0 auto}
.story{flex:0 0 40%;min-width:0;padding:0 28px 50vh}
.step{min-height:70vh;display:flex;flex-direction:column;justify-content:center;opacity:.3;transition:opacity .3s}
.step.on{opacity:1}
.step h1{font-size:30px;line-height:1.3}.step h1 small{font-size:20px;color:#666}
.step h2{font-size:22px;margin:0 0 .4em}
.step code{background:#f2f2f2;padding:1px 4px;border-radius:3px;font-size:.92em}
.panel{flex:1;min-width:0;position:sticky;top:0;height:100vh;display:flex;flex-direction:column;padding:16px;gap:10px}
.bar{display:flex;align-items:center;gap:10px}
.bar b{flex:1;font-size:15px;color:#555}

.code{position:relative;flex:1 1 55%;overflow:auto;background:#f8f8f8;border:1px solid #e5e5e5;border-radius:8px;font:13px/1.55 ui-monospace,Menlo,Consolas,monospace;padding:8px 0}
.ln{white-space:pre;padding:0 12px 0 0;transition:background .25s,opacity .25s}
.ln .no{display:inline-block;width:34px;text-align:right;margin-right:12px;color:#bbb;user-select:none}
.code.focus .ln{opacity:.35}.code.focus .ln.hi{opacity:1;background:#fff3c4}
.stage{flex:0 0 auto;min-height:180px;border:1px solid #e5e5e5;border-radius:8px;padding:12px;position:relative}
.stage::before{content:"运行效果";position:absolute;top:4px;right:10px;font-size:11px;color:#aaa}
table{border-collapse:collapse;width:100%;font-size:14px}td,th{border:1px solid #ddd;padding:5px 8px}th{background:#f3f3f3}
.area{position:relative;height:170px;background:repeating-linear-gradient(45deg,#fafafa 0 10px,#f0f0f0 10px 20px);border-radius:6px}
.box{position:absolute;left:20px;top:20px;width:60px;height:60px;background:steelblue;border-radius:8px;cursor:grab;touch-action:none;color:#fff;display:flex;align-items:center;justify-content:center;font-size:13px;user-select:none}
.stage input{font-size:16px;padding:6px 8px;width:100%;max-width:280px}.out{margin-top:8px;font-family:monospace}
.stage button{font-size:14px;padding:4px 12px}
.lk.off{color:#999;position:relative}.lk.off::after{content:"";position:absolute;left:25%;right:25%;top:50%;border-top:2px solid #c0392b;transform:rotate(-35deg)}.lk.on{color:#c0392b}
#hint{position:fixed;left:50%;bottom:18px;transform:translateX(-50%);background:#222;color:#fff;padding:8px 16px;border-radius:20px;font-size:14px;z-index:9;cursor:pointer;box-shadow:0 2px 10px rgba(0,0,0,.3)}
.foot{font-size:13px;color:#888}
@media (max-width:820px){
  .wrap{flex-direction:column-reverse}
  .panel{height:58vh;padding:8px;gap:6px;background:#fff;z-index:2;box-shadow:0 2px 8px rgba(0,0,0,.08)}
  .code{font-size:11px;flex-basis:50%}.ln .no{width:24px;margin-right:8px}
  .stage{min-height:0;max-height:45%;overflow:auto;padding:8px}
  .story{padding:0 16px 40vh}.step{min-height:60vh}
  .area{height:120px}
}
</style></head><body>
<div id="hint"><i class="i i-volume-2"></i> 轻点页面开启旁白，滑到哪段读哪段</div>
<div class="wrap">
  <div class="story">${steps}</div>
  <div class="panel">
    <div class="bar"><b id="title"></b><button id="tts" class="lk" aria-label="旁白开关"><i class="i i-volume-2"></i></button><button id="auto" class="lk" aria-label="自动讲解"><i class="i i-skip-forward"></i></button><button id="run" class="lk" aria-label="重新运行"><i class="i i-refresh-cw"></i></button></div>
    <div class="code" id="code"></div>
    <div class="stage" id="stage"></div>
  </div>
</div>
<script>${d3}</script>
<script>${rx}</script>
<script>
const EX = ${JSON.stringify(Object.fromEntries(Object.entries(EX).map(([k, v]) => [k, { title: v.title, stage: v.stage, src: v.src, html: v.html }])))};
const $code = document.getElementById("code"), $stage = document.getElementById("stage"), $title = document.getElementById("title");
let cur = null, subs = [];
function run() {
  subs.forEach(s => s.unsubscribe()); subs = [];
  d3.select($stage).selectAll("*").interrupt();
  $stage.innerHTML = EX[cur].stage;
  try { new Function("root", "keep", EX[cur].src)($stage, s => subs.push(s)); }
  catch (e) { $stage.insertAdjacentHTML("beforeend", '<pre style="color:red">' + e + '</pre>'); }
}
function show(ex, lines) {
  if (ex !== cur) { cur = ex; $title.textContent = EX[ex].title; $code.innerHTML = EX[ex].html; run(); }
  const hi = new Set();
  (lines || "").split(",").filter(Boolean).forEach(r => { const [a, b = a] = r.split("-").map(Number); for (let i = a; i <= b; i++) hi.add(i); });
  $code.classList.toggle("focus", hi.size > 0);
  $code.querySelectorAll(".ln").forEach(el => el.classList.toggle("hi", hi.has(+el.dataset.n)));
  const first = $code.querySelector(".ln.hi");
  if (first) $code.scrollTo({ top: first.offsetTop - $code.clientHeight / 3, behavior: "smooth" });
}
document.getElementById("run").onclick = run;
const steps = [...document.querySelectorAll(".step")];
var AUD = ${JSON.stringify(AUD)};
const audio = window.__audio = new Audio(); let narr = false, muted = false, unlocked = false, curStep = 0, autoScrolling = false;
const $tts = document.getElementById("tts"), $hint = document.getElementById("hint");
function speak(i) { if (muted) return; audio.pause(); audio.src = AUD[i]; audio.currentTime = 0; audio.play().catch(() => {}); }
audio.onended = () => {
  if (!narr || muted) return;
  if (curStep + 1 < steps.length) goStep(curStep + 1);
  else setNarr(false);
};
function setNarr(on) { narr = on; muted = false; unlocked = true; $tts.classList.remove("off"); $auto.classList.toggle("on", on); $auto.innerHTML = on ? '<i class="i i-pause"></i>' : '<i class="i i-skip-forward"></i>'; $hint.style.display = "none"; if (on) speak(curStep); }
function setMute(m) { muted = m; unlocked = true; $hint.style.display = "none"; $tts.classList.toggle("off", m); if (m) { audio.pause(); narr = false; $auto.classList.remove("on"); $auto.innerHTML = '<i class="i i-skip-forward"></i>'; } else speak(curStep); }
function goStep(i) {
  curStep = i; autoScrolling = true; clearTimeout(goStep.t);
  steps.forEach(s => s.classList.toggle("on", s === steps[i]));
  show(steps[i].dataset.ex, steps[i].dataset.lines); speak(i);
  steps[i].scrollIntoView({ behavior: "smooth", block: "center" });
  goStep.t = setTimeout(() => autoScrolling = false, 1500);
}
const $auto = document.getElementById("auto");
$tts.onclick = () => setMute(!muted);
$auto.onclick = () => setNarr(!narr);
const unlock = e => { if (unlocked || e.target.closest(".bar,#stage")) return; unlocked = true; $hint.style.display = "none"; speak(curStep); };
["pointerdown", "keydown", "touchstart"].forEach(t => addEventListener(t, unlock, { capture: true }));
$hint.onclick = () => { unlocked = true; $hint.style.display = "none"; speak(curStep); };
// typing in a demo (search box) opens the phone keyboard -> the viewport shrinks and scrolls -> another step crosses the
// centre line.  Freeze step switching while a stage input has focus, so the example under the user's thumb stays put.
let typing = false;
$stage.addEventListener("focusin", e => { if (e.target.matches("input,textarea")) typing = true; });
$stage.addEventListener("focusout", () => setTimeout(() => typing = $stage.contains(document.activeElement) && document.activeElement.matches("input,textarea"), 600));
const io = new IntersectionObserver(es => es.forEach(e => {
  if (!e.isIntersecting || autoScrolling || typing) return;
  steps.forEach(s => s.classList.toggle("on", s === e.target));
  show(e.target.dataset.ex, e.target.dataset.lines);
  const i = steps.indexOf(e.target); if (i !== curStep) { curStep = i; audio.pause(); clearTimeout(speak.t); speak.t = setTimeout(() => curStep === i && unlocked && speak(i), 350); }
}), { rootMargin: "-45% 0px -45% 0px" });
steps.forEach(s => io.observe(s));
show(steps[0].dataset.ex, ""); steps[0].classList.add("on");
</script></body></html>`;
fs.writeFileSync(process.env.OUT || "d3-frp-scrolly.html", html);
console.log(html.length);

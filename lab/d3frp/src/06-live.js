// FRP + D3：一条数据流驱动一张实时图。状态 = 对事件流的折叠 (scan)
const { interval, map, scan, merge, fromEvent } = rxjs;
const W = 480, H = 160, N = 40;
const svg = d3.select(root).select("svg");
const x = d3.scaleLinear().domain([0, N - 1]).range([0, W]);
const y = d3.scaleLinear().domain([0, 100]).range([H, 0]);
const line = d3.line().x((d, i) => x(i)).y(y).curve(d3.curveMonotoneX);
const path = svg.append("path").attr("fill", "none")
  .attr("stroke", "steelblue").attr("stroke-width", 2);

const tick$  = interval(200).pipe(map(() => ({ kind: "tick" })));
const spike$ = fromEvent(root.querySelector("button"), "click")
  .pipe(map(() => ({ kind: "spike" })));

// 每种事件对应一个“状态变换函数”，用查表代替 if/switch
const step = {
  tick:  s => [...s.slice(1), Math.max(0, Math.min(100, s.at(-1) + (Math.random() - 0.5) * 20))],
  spike: s => [...s.slice(1), 100],
};

keep(merge(tick$, spike$).pipe(
  scan((state, ev) => step[ev.kind](state), Array(N).fill(50))   // reduce over time
).subscribe(series => path.attr("d", line(series))));

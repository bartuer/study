// 开场：用 D3 自己画一条时间线（也是声明式：数据 → 图形）
const events = [
  { y: 1997, t: "Fran：Elliott & Hudak 提出 FRP", k: "frp" },
  { y: 2009, t: "Protovis（D3 的前身）", k: "d3" },
  { y: 2010, t: "Bostock 加入纽约时报图形组", k: "nyt" },
  { y: 2011, t: "D3.js 发布", k: "d3" },
  { y: 2012, t: "NYT 大选互动图《512 Paths to the White House》", k: "nyt" },
  { y: 2014, t: "NYT《Is It Better to Rent or Buy?》", k: "nyt" },
  { y: 2016, t: "RxJS 5：响应式流在前端普及", k: "frp" },
  { y: 2018, t: "Observable 上线（Bostock 离开 NYT 后）", k: "d3" },
];
const W = 480, H = 260;
const y = d3.scaleLinear().domain([1995, 2020]).range([16, H - 16]);
const color = d3.scaleOrdinal().domain(["frp", "d3", "nyt"]).range(["#8e44ad", "#e67e22", "#2c3e50"]);
const svg = d3.select(root).select("svg");

svg.append("line").attr("x1", 70).attr("x2", 70).attr("y1", 10).attr("y2", H - 10).attr("stroke", "#ccc");
const g = svg.selectAll("g").data(events).join("g")
  .attr("transform", d => `translate(0,${y(d.y)})`);
g.append("text").attr("x", 58).attr("dy", "0.35em").attr("text-anchor", "end")
  .attr("font-size", 12).attr("fill", "#666").text(d => d.y);
g.append("circle").attr("cx", 70).attr("r", 0).attr("fill", d => color(d.k))
  .transition().delay((d, i) => i * 150).attr("r", 6);
g.append("text").attr("x", 82).attr("dy", "0.35em").attr("font-size", 13)
  .attr("fill", d => color(d.k)).attr("opacity", 0).text(d => d.t)
  .transition().delay((d, i) => i * 150).attr("opacity", 1);

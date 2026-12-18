// enter / update / exit：数据变了，图形自己“对账”
const svg = d3.select(root).select("svg");
const x = d3.scaleBand().domain(d3.range(12)).range([0, 480]).padding(0.15);
const y = d3.scaleLinear().domain([0, 100]).range([160, 0]);

function render(data) {
  svg.selectAll("rect")
    .data(data, d => d.id)              // key：按 id 对账，而不是按下标
    .join(
      enter => enter.append("rect")     // 新来的：从底部长出来
        .attr("fill", "seagreen")
        .attr("x", d => x(d.id)).attr("width", x.bandwidth())
        .attr("y", 160).attr("height", 0),
      update => update.attr("fill", "steelblue"),          // 留下的：变蓝
      exit => exit.attr("fill", "tomato")                  // 离开的：变红后消失
        .transition().duration(600).attr("y", 160).attr("height", 0).remove()
    )
    .transition().duration(600)
      .attr("y", d => y(d.v)).attr("height", d => 160 - y(d.v));
}

const randomData = () =>
  d3.shuffle(d3.range(12)).slice(0, 4 + Math.floor(Math.random() * 8))
    .map(id => ({ id, v: 10 + Math.random() * 90 }));

render(randomData());
d3.select(root).select("button").on("click", () => render(randomData()));

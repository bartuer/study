// D3 写法：只声明“数据 ↔ 图形”的映射，没有 for，没有 if
const data = [4, 8, 15, 16, 23, 42];
const x = d3.scaleLinear().domain([0, 42]).range([0, 336]);   // 数值 → 像素
const color = d3.scaleThreshold().domain([20]).range(["steelblue", "tomato"]); // 阈值 → 颜色

d3.select(root).select("svg")
  .selectAll("rect")
  .data(data)                 // 把数组“绑定”到选择集
  .join("rect")               // 缺的补、多的删、在的更新
    .attr("y", (d, i) => i * 22)
    .attr("height", 18)
    .attr("width", x)         // 函数即映射：d ↦ x(d)
    .attr("fill", color);     // 分支被“阈值比例尺”这个函数吸收了

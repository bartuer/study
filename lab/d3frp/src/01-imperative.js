// 类 C 写法：自己管循环、下标、分支、旧元素的清理
const data = [4, 8, 15, 16, 23, 42];
const svg = root.querySelector("svg");
while (svg.firstChild) svg.removeChild(svg.firstChild);   // 手动清理
for (let i = 0; i < data.length; i++) {                   // 手动循环
  const r = document.createElementNS("http://www.w3.org/2000/svg", "rect");
  r.setAttribute("x", 0);
  r.setAttribute("y", i * 22);
  r.setAttribute("height", 18);
  r.setAttribute("width", data[i] * 8);
  if (data[i] > 20) r.setAttribute("fill", "tomato");      // 手动分支
  else r.setAttribute("fill", "steelblue");
  svg.appendChild(r);
}

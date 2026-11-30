// lab/solid-steps.js -- the li5 problem-3 lesson (pyramid P-ABCD) shared by solid.html's text and mathlib.html.
// Copied verbatim from solid.html so the narration lines hit the same prerendered clips (sha1(text) keys, lab/clip.js).
// Points in the solution's frame: A origin, x = AB, y = AD, z = AP.
export const PT = { A: [0,0,0], B: [2,0,0], C: [2,4,0], D: [0,4,0], P: [0,0,4], O: [1,2,0], M: [0,2,2], F: [1,1,1] };
// objects shown per step (same as solid.html SHOW)
export const SHOW = [[], ["bd","O","sphere","M"], ["bd","O","sphere","M","BM","PDh"], ["M","ABh","PAD","PDh"], ["M","BM","ABh","ABM","PCD","PDh"],
              ["M","ABM","PC","PDh"], ["M","ABM","O","OF","F","AO"]];
export const TEX = [
  ["\\text{已知：}PA\\perp \\text{平面}ABCD", "PA=AD=4,\\quad AB=2", "\\text{坐标：}A(0,0,0),\\,B(2,0,0),\\,D(0,4,0),\\,P(0,0,4)"],
  ["O=\\tfrac{B+D}{2}=(1,2,0),\\quad r=\\tfrac{|BD|}{2}=\\sqrt5", "M\\in PD,\\ |OM|=r\\ \\Rightarrow\\ M=(0,2,2)", "\\text{即 }M\\text{ 是 }PD\\text{ 的中点}"],
  ["M\\text{ 在以 }BD\\text{ 为直径的球面上}", "\\Rightarrow\\ \\angle BMD=90^\\circ", "\\Rightarrow\\ BM\\perp PD"],
  ["AB\\perp AD,\\quad AB\\perp PA", "AD\\cap PA=A", "\\Rightarrow\\ AB\\perp \\text{平面}PAD\\ \\Rightarrow\\ AB\\perp PD"],
  ["PD\\perp AB,\\ PD\\perp BM,\\ AB\\cap BM=B", "\\Rightarrow\\ PD\\perp \\text{平面}ABM", "PD\\subset \\text{平面}PCD\\ \\Rightarrow\\ \\text{平面}ABM\\perp\\text{平面}PCD"],
  ["\\vec n=\\overrightarrow{PD}\\ \\parallel\\ (0,1,-1)", "\\overrightarrow{PC}=(2,4,-4)", "\\sin\\theta=\\dfrac{|\\overrightarrow{PC}\\cdot\\vec n|}{|\\overrightarrow{PC}|\\,|\\vec n|}=\\dfrac{8}{6\\sqrt2}=\\dfrac{2\\sqrt2}{3}"],
  ["\\overrightarrow{AO}=(1,2,0),\\quad \\vec n=(0,1,-1)", "d=\\dfrac{|\\overrightarrow{AO}\\cdot\\vec n|}{|\\vec n|}=\\dfrac{2}{\\sqrt2}=\\sqrt2"],
];
export const TITLES = ["已知与坐标", "球与点 M", "第一问 ①", "第一问 ②", "第一问 结论", "第二问", "第三问"];
export const STEPS = ["这是一个四棱锥 P-ABCD。底面 ABCD 是矩形，AB 等于 2，AD 等于 4；侧棱 PA 垂直于底面，长度也是 4。你可以用手指转动这个模型，从各个角度看。", "O 是对角线 BD 的中点。以 BD 为直径作一个球，它和侧棱 PD 相交于点 M。算一下就会发现，M 正好是 PD 的中点。", "第一问，证明平面 ABM 垂直于平面 PCD。因为 M 在以 BD 为直径的球面上，所以角 BMD 是直角，也就是 BM 垂直于 PD。", "再看 AB：它既垂直于 AD，又垂直于 PA，所以 AB 垂直于整个平面 PAD，当然也垂直于 PD。", "PD 同时垂直于平面 ABM 里两条相交直线 AB 和 BM，所以 PD 垂直于平面 ABM。而 PD 在平面 PCD 里，所以两个平面互相垂直。", "第二问，求直线 PC 与平面 ABM 所成角的正弦值。建立坐标系，平面 ABM 的法向量就是 PD 的方向，零、一、负一。PC 等于二、四、负四。正弦值等于三分之二倍根号二。", "第三问，求点 O 到平面 ABM 的距离。O 的坐标是一、二、零，向量 AO 在法向量上的投影长度，就是距离，等于根号二。"];
// the figure as data, one entry per object; the renderer adapters in lab/mathlib/ draw these with their own library.
// seg = solid edge, dash = dashed edge, dot = point, face = filled polygon, sphere = centre + radius.  w: 1 thin, 2 thick.
export const BASE = [["seg","A","B"],["seg","B","C"],["seg","C","D"],["seg","D","A"],["seg","P","A"],["seg","P","B"],["seg","P","C"],["seg","P","D"],
  ["face",["A","B","C","D"],"#93c5fd",.18]];
export const LABELS = ["A","B","C","D","P","O","M","F"];
export const OBJ = {
  bd: ["dash","B","D"], O: ["dot","O","#dc2626"], sphere: ["sphere","O",Math.sqrt(5),"#f59e0b",.12], M: ["dot","M","#16a34a"],
  BM: ["seg","B","M","#16a34a",2], PDh: ["seg","P","D","#dc2626",2], ABh: ["seg","A","B","#7c3aed",2],
  PAD: ["face",["P","A","D"],"#c4b5fd",.35], ABM: ["face",["A","B","M"],"#86efac",.45], PCD: ["face",["P","C","D"],"#fca5a5",.30],
  PC: ["seg","P","C","#2563eb",2], AO: ["seg","A","O","#dc2626",2], OF: ["seg","O","F","#dc2626",2], F: ["dot","F","#dc2626"],
};

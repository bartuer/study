// lab/fx.js -- one full-screen WebGL2 particle layer for study pages (u4 07:04Z: "make the page render fancy
// by WebGL animation").  No buffers, no library: 6000 points from gl_VertexID, all motion in the vertex shader,
// so the CPU does one drawArrays per frame.  Events, not the mic, drive it: a second getUserMedia stream can
// break iOS SpeechRecognition, so the page calls fx.listen()/fx.hit()/fx.miss()/fx.progress() instead.
// Falls back to nothing (page unchanged) without WebGL2 or with prefers-reduced-motion.
const VS = `#version 300 es
precision highp float;
uniform float t, burstT, level, prog, aspect; uniform vec2 burstAt; uniform vec3 burstCol;
out vec3 col; out float alpha;
float h(float n){ return fract(sin(n*12.9898)*43758.5453); }
void main(){
  float id = float(gl_VertexID), a = h(id)*6.2831, r = sqrt(h(id+1.7)), sp = .05 + .15*h(id+3.1);
  // ambient: slow galaxy swirl, radius breathes with the listening level
  float ang = a + t*sp*(1.2 - r);
  vec2 p = vec2(cos(ang), sin(ang)) * r * (.95 + .08*level*sin(t*9. + id));
  vec3 c = mix(vec3(.25,.45,1.), vec3(.75,.35,1.), r);
  // progress ring: particles near the rim light up up to the done fraction
  float rim = smoothstep(.86, .9, r) * step(fract(a/6.2831 + .25), prog);
  c = mix(c, vec3(.3,1.,.9), rim);
  // burst: fly out from burstAt for 1.2 s after a result
  float bt = t - burstT;
  if (bt >= 0. && bt < 1.2 && h(id+9.) < .35) {
    vec2 v = vec2(cos(a*7.), sin(a*7.)) * (.4 + 1.2*h(id+5.));
    p = burstAt + v*bt - vec2(0., .6)*bt*bt;
    c = burstCol; alpha = 1. - bt/1.2;
  } else alpha = .35 + .5*rim + .3*level;
  col = c;
  gl_Position = vec4(p.x/aspect, p.y, 0., 1.);
  gl_PointSize = (1.5 + 2.5*h(id+2.)) * (bt >= 0. && bt < 1.2 ? 2.2 : 1.) * ${devicePixelRatio.toFixed(1)};
}`;
const FS = `#version 300 es
precision mediump float; in vec3 col; in float alpha; out vec4 o;
void main(){ float d = length(gl_PointCoord - .5); o = vec4(col, alpha * smoothstep(.5, .0, d)); }`;
export function startFx(N = 6000) {
  const stub = { listen() {}, hit() {}, miss() {}, progress() {}, frames: () => null };
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) return stub;
  const cv = document.createElement("canvas");
  cv.style.cssText = "position:fixed;inset:0;width:100vw;height:100vh;z-index:-1;pointer-events:none;background:#05060f";
  const gl = cv.getContext("webgl2", { antialias: false, alpha: false, powerPreference: "high-performance" });
  if (!gl) return stub;
  document.body.prepend(cv); document.documentElement.style.colorScheme = "dark"; document.body.style.color = "#e8ecff";
  const sh = (type, src) => { const s = gl.createShader(type); gl.shaderSource(s, src); gl.compileShader(s);
    if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s)); return s; };
  const pr = gl.createProgram(); gl.attachShader(pr, sh(gl.VERTEX_SHADER, VS)); gl.attachShader(pr, sh(gl.FRAGMENT_SHADER, FS));
  gl.linkProgram(pr); gl.useProgram(pr); gl.bindVertexArray(gl.createVertexArray());
  gl.enable(gl.BLEND); gl.blendFunc(gl.SRC_ALPHA, gl.ONE);
  const u = n => gl.getUniformLocation(pr, n);
  const U = Object.fromEntries("t burstT level prog aspect burstAt burstCol".split(" ").map(n => [n, u(n)]));
  let level = 0, burstT = -9, prog = 0, last = 0; const dts = []; const t0 = performance.now();
  const fit = () => { cv.width = innerWidth * devicePixelRatio; cv.height = innerHeight * devicePixelRatio; gl.viewport(0, 0, cv.width, cv.height); };
  addEventListener("resize", fit); fit();
  const burst = (col) => { burstT = (performance.now() - t0) / 1000; gl.uniform2f(U.burstAt, 0, .1); gl.uniform3f(U.burstCol, ...col); };
  (function frame(now) {
    if (last) { dts.push(now - last); if (dts.length > 600) dts.shift(); } last = now;
    level *= .94;
    gl.uniform1f(U.t, (now - t0) / 1000); gl.uniform1f(U.burstT, burstT); gl.uniform1f(U.level, level);
    gl.uniform1f(U.prog, prog); gl.uniform1f(U.aspect, cv.width / cv.height);
    gl.clearColor(.02, .024, .06, 1); gl.clear(gl.COLOR_BUFFER_BIT); gl.drawArrays(gl.POINTS, 0, N);
    requestAnimationFrame(frame);
  })(performance.now());
  return {
    listen() { level = Math.min(1, level + .5); },          // interim speech seen
    hit() { burst([.3, 1, .5]); }, miss() { burst([1, .3, .3]); },
    progress(f) { prog = f; },
    frames() { const s = [...dts].sort((a, b) => a - b); return s.length < 30 ? null :
      { n: s.length, p50_ms: +s[s.length >> 1].toFixed(2), p95_ms: +s[Math.floor(s.length * .95)].toFixed(2) }; },
  };
}

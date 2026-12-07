// bin/lesson_tex.cjs -- typeset LaTeX lines with MathJax in node, no browser (plan 12 B.2 check 2).
// stdin: JSON [[tag, tex], ...]   stdout: JSON [[tag, tex, error], ...] for every line that does not typeset.
// The page (lab/lesson.html) loads tex-svg.js, which autoloads every TeX package on demand, so here every package is
// loaded EXCEPT noundefined: in the browser noundefined paints an unknown macro red instead of failing, and a red
// "\foo" is exactly the defect this check is for.  mathjax-full 3.2.2 = the vendored lab/vendor/mathjax@3.2.2.
//   MATHJAX_FULL=/tmp/node_modules/mathjax-full node bin/lesson_tex.cjs < lines.json
const MJ = process.env.MATHJAX_FULL || '/tmp/node_modules/mathjax-full';
const { mathjax } = require(MJ + '/js/mathjax.js');
const { TeX } = require(MJ + '/js/input/tex.js');
const { SVG } = require(MJ + '/js/output/svg.js');
const { liteAdaptor } = require(MJ + '/js/adaptors/liteAdaptor.js');
const { RegisterHTMLHandler } = require(MJ + '/js/handlers/html.js');
const { AllPackages } = require(MJ + '/js/input/tex/AllPackages.js');

const adaptor = liteAdaptor(); RegisterHTMLHandler(adaptor);
let err = null;
const tex = new TeX({ packages: AllPackages.filter(p => p !== 'noundefined'),
  formatError: (jax, e) => { err = e.message; return jax.formatError(e); } });
const doc = mathjax.document('', { InputJax: tex, OutputJax: new SVG({ fontCache: 'none' }) });
const lines = JSON.parse(require('fs').readFileSync(0, 'utf8')), bad = [];
for (const [tag, t] of lines) {
  err = null;
  try {
    const node = doc.convert(t, { display: false });
    const html = adaptor.outerHTML(node);
    if (!err && /data-mjx-error|<merror/.test(html)) err = 'merror';
  } catch (e) { err = e.message; }
  if (err) bad.push([tag, t, err]);
}
process.stdout.write(JSON.stringify(bad) + '\n');

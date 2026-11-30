#!/bin/sh
# bin/vendor-mathlib.sh -- fetch the three math-animation libraries of lab/mathlib.html into lab/vendor (gitignored; c16 serves
# them, the Lark webview cannot reach a CDN reliably).  Idempotent.  Pins = the versions measured in fix.archive/23.
set -e
cd "$(dirname "$0")/../lab/vendor"
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
( cd "$T" && npm init -y >/dev/null && npm i --silent mathbox@2.3.2-rc1 jsxgraph@1.14.3 manim-web@0.42.0 && npm pack --silent three@0.137.0 >/dev/null && tar xzf three-0.137.0.tgz )
M=$T/node_modules
mkdir -p mathbox@2.3.2-rc1 jsxgraph@1.14.3 manim-web@0.42.0 three@0.137.0
cp "$M/mathbox/build/bundle/mathbox.min.js" "$M/mathbox/build/mathbox.css" mathbox@2.3.2-rc1/
cp "$M/jsxgraph/distrib/jsxgraphcore.js" "$M/jsxgraph/distrib/jsxgraph.css" jsxgraph@1.14.3/
rsync -a --delete --exclude '*.map' --exclude '*.d.ts' "$M/manim-web/dist/" manim-web@0.42.0/
cp "$T/package/build/three.min.js" "$T/package/examples/js/controls/OrbitControls.js" "$T/package/LICENSE" three@0.137.0/
du -sh mathbox@2.3.2-rc1 jsxgraph@1.14.3 manim-web@0.42.0 three@0.137.0

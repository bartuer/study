#!/usr/bin/env bash
# plan 53 M.2/M.3: ask-groups.js contract over real answers.
#   1) expand(compact(cells)) deep-equals cells   2) == OA ctxcore-officejs.js --compact (when OA present)   3) bytes
# usage: test/ask-groups.test.sh [DIR with **/answer.json]  (default askbench-eval/cihc.debug)
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
D="${1:-/workspace/askbench-eval/cihc.debug}"
OA_JS="${OA_JS:-/workspace/OfficeAgent/agents/excel-agent/src/prompts/1.0.0/scripts/ctxcore-officejs.js}"
mapfile -t FS < <(find "$D" -name answer.json -size +0 | sort)
# OA 54 B.3: one inline answer with formula cells (f) always rides along -- slots must keep f.
FX="$(mktemp -d)"; trap 'rm -rf "$FX"' EXIT
cat > "$FX/answer.json" <<'J'
{"cells":[{"q":0,"r":2,"c":1,"v":"1","a":"A2","src":"t","col":"qty","file":"f.xlsx","sheet":"S"},
{"q":0,"r":2,"c":2,"v":"=A2*2","a":"B2","f":"A2*2","src":"t","col":"total","file":"f.xlsx","sheet":"S"},
{"q":0,"r":3,"c":2,"v":"=SUM(B2:B2)","a":"B3","f":"SUM(B2:B2)","src":"t","col":"total","file":"f.xlsx","sheet":"S"},
{"q":1,"r":2,"c":2,"v":"=A2*2","a":"B2","f":"A2*2","src":"t","col":"total","file":"f.xlsx","sheet":"S"}]}
J
FS+=("$FX/answer.json")
[ "${#FS[@]}" -gt 0 ] || { echo "no answer.json under $D"; exit 2; }
node - "$HERE/ask-groups.js" "$OA_JS" "${FS[@]}" <<'JS'
const [, , lib, oa, ...fs] = process.argv;
const { compactCells, expandGroups } = require(lib);
const fsm = require('fs');
let ref = null; try { if (fsm.existsSync(oa)) { ref = require(oa); } } catch (e) { ref = null; }
let pass = 0, fail = 0, flat = 0, grp = 0, n = 0;
for (const f of fs) {
  let a; try { a = JSON.parse(fsm.readFileSync(f, 'utf8')); } catch { continue; }
  if (!Array.isArray(a.cells)) continue;
  n++;
  const g = compactCells(a.cells);
  const rt = JSON.stringify(expandGroups({ groups: g })) === JSON.stringify(a.cells);
  const same = !ref || !ref.compactCells || JSON.stringify(ref.compactCells(a.cells)) === JSON.stringify(g);
  flat += JSON.stringify(a.cells).length; grp += JSON.stringify(g).length;
  const fOk = !a.cells.some((c) => 'f' in c) || JSON.stringify(g).includes('"f":');
  if (rt && same && fOk) pass++; else { fail++; console.log(`FAIL ${f} roundtrip=${rt} oa_identical=${same}`); }
}
console.log(`ask-groups: ${pass}/${n} pass (oa_ref=${ref && ref.compactCells ? 'yes' : 'no'}); cells ${(flat / 1e6).toFixed(2)} MB -> groups ${(grp / 1e6).toFixed(2)} MB`);
process.exit(fail || !n ? 1 : 0);
JS

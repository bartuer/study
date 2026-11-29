#!/usr/bin/env bash
# assert-ask-apply.sh -- plan 153 C.1/C.3 :test_tool:.  PRG_ASK_APPLY knob on the plain "--apply now" NEXT branch.
# Model-free fixture ask (soc-17-2111 join fixture, as assert-ask-summary.sh) with a stub SCRIPTS_DIR whose fake
# ctxcore-officejs.js echoes {"apply":"pass"}:
#   A0 knob 0 (stub present): `prg-ask next:` byte-identical to a run with no SCRIPTS_DIR (today's text); stdout = answer only
#   A1 knob 1: NEXT says `applied (pass)` + `do NOT read or verify`; the JSON line on stdout and in summary.md
#   A2 knob 1 + stub echoing {"apply":"fail"}: NEXT falls back to today's text (prefixed `applied (fail)`)
#   A3 knob 1 + stub echoing {"apply":"incomplete","next":"BUILD-X"} (153 D.2): NEXT = `applied (incomplete): BUILD-X`, and it
#      does NOT carry the plain "--apply <ASK> now" text (w153f: 10/13 incomplete cases re-ran a duplicate --apply)
# Exit 0 all pass · 1 a check failed · 2 fixture corpus missing.
set -u
HERE="$(cd "$(dirname "$0")/.." && pwd)"; ROOT="$(cd "$HERE/../../.." && pwd)"
CASE="$ROOT/.github/skills/askbench/cihc/S4/soc-17-2111.00_task-21880_v2/case.json"
F="${S4_2111_DIR:-/workspace/datasets/microcosmo/crossapp-cases-1224/cases/soc-17-2111.00_task-21880_v2/files}"
[ -d "$F" ] && [ -f "$CASE" ] || { echo "SKIP: fixture corpus $F or $CASE missing"; exit 2; }
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
pass=0; fail=0
ok() { local n="$1"; shift; if "$@" >/dev/null 2>&1; then echo "PASS $n"; pass=$((pass+1)); else echo "FAIL $n"; fail=$((fail+1)); fi; }
Q="$(jq -r .query "$CASE")"
mkdir -p "$T/sp" "$T/sf"
echo 'console.log(JSON.stringify({apply:"pass"}))' > "$T/sp/ctxcore-officejs.js"
echo 'console.log(JSON.stringify({apply:"fail"})); process.exit(1)' > "$T/sf/ctxcore-officejs.js"
mkdir -p "$T/si"; echo 'console.log(JSON.stringify({apply:"incomplete",staged:"Analysis!A1 rows 4",next:"BUILD-X"}))' > "$T/si/ctxcore-officejs.js"
run() { local n="$1"; shift; env "$@" PRG_ASK_ANSWER_CACHE=0 PRG_ASK_NO_MODEL=1 "$HERE/prg-ask.sh" "$F" "$Q" > "$T/$n.out" 2> "$T/$n.err"; A="$(sed -n 's/^prg-ask summary: //p' "$T/$n.err" | tail -1)"; A="${A%/summary.md}"
  sed -n 's/^prg-ask next: //p' "$T/$n.err" | sed "s|$A|<ASK>|g" > "$T/$n.next"; }   # ask dir differs per run
run base -u SCRIPTS_DIR
run k0 SCRIPTS_DIR="$T/sp" PRG_ASK_APPLY=0
run k1 SCRIPTS_DIR="$T/sp" PRG_ASK_APPLY=1
run kf SCRIPTS_DIR="$T/sf" PRG_ASK_APPLY=1
run ki SCRIPTS_DIR="$T/si" PRG_ASK_APPLY=1
SUM() { sed -n 's/^prg-ask summary: //p' "$T/$1.err" | tail -1; }
ok A0.base_plain grep -q 'ctxcore-officejs.js --apply .* now (no --summary first' "$T/base.next"
ok A0.identical cmp -s "$T/base.next" "$T/k0.next"
ok A0.stdout_json jq -e .  "$T/k0.out"
ok A1.applied grep -q '^applied (pass): ' "$T/k1.next"
ok A1.donot grep -q 'do NOT read or verify the workbook again' "$T/k1.next"
ok A1.stdout bash -c "head -1 '$T/k1.out' | grep -qx '{\"apply\":\"pass\"}'"
ok A1.summary bash -c "S=\$(sed -n 's/^prg-ask summary: //p' '$T/k1.err' | tail -1); grep -qx '{\"apply\":\"pass\"}' \"\$S\" && sed -n 3p \"\$S\" | grep -q '^\*\*next:\*\* applied (pass)'"
ok A2.fallback bash -c "grep -q '^applied (fail): ' '$T/kf.next' && grep -qF \"\$(cat '$T/base.next')\" '$T/kf.next'"
ok A3.incomplete grep -q '^applied (incomplete): BUILD-X' "$T/ki.next"
ok A3.no_reapply bash -c "! grep -q -- '--apply <ASK> now' '$T/ki.next'"
echo "--- k0: $(cut -c1-140 "$T/k0.next")"; echo "--- k1: $(cut -c1-200 "$T/k1.next")"
echo "assert-ask-apply: $pass pass, $fail fail"
[ "$fail" = 0 ]

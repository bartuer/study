#!/usr/bin/env bash
# purl `fin` recipe, offline (file:// only): a case -> its pinned files + the derived EDGAR xbrl csv; a non-PDF body
# for a .pdf falls back to the Wayback copy; re-run fetches 0; recipes/fin.cases.jsonc carries every bin/fin_fetch.py
# case (14) and fin_svb's 5 files.
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"; PURL="$HERE/../purl.sh"; T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
pass=0 fail=0
ok() { if eval "$2"; then echo "PASS $1"; pass=$((pass+1)); else echo "FAIL $1  [$2]"; fail=$((fail+1)); fi; }
S="$T/src"; mkdir -p "$S/wb/file:$S"
printf '%%PDF-1.4 real\n%%%%EOF\n' > "$S/good.pdf"
echo '<html>Access Denied</html>' > "$S/blocked.pdf"                       # a host that 403s / serves an html page
printf '%%PDF-1.4 from wayback\n%%%%EOF\n' > "$S/wb/file:$S/blocked.pdf"   # FIN_WAYBACK + direct url = this path
echo '<html>filing</html>' > "$S/10k.htm"
jq -n '{facts: {"us-gaap": {Assets: {units: {USD: [
  {form: "10-K", end: "2021-12-31", val: 2000000000}, {form: "10-K", end: "2022-12-31", val: 3500000000},
  {form: "10-Q", end: "2022-12-31", val: 1}]}}}}}' > "$S/facts.json"
jq -n --arg s "$S" '{fin_t: {files: {"good.pdf": "file://\($s)/good.pdf", "blocked.pdf": "file://\($s)/blocked.pdf",
  "x_10k.htm": "file://\($s)/10k.htm"},
  xbrl: {cik: "1", tag: "tt", concepts: ["Assets"], unit: "USD", form: "10-K", years: [2021, 2022], round: 0, fy_start: false}}}' > "$T/cases.json"
export FIN_CASES="$T/cases.json" FIN_WAYBACK="file://$S/wb/" FIN_FACTS="file://$S/facts.json" PURL_NO_CORPUS=1
D="$T/out/files"
"$PURL" fin fin_t "$D" -n 50 > "$T/r1" 2> "$T/e1"; rc=$?
ok "run rc 0, 4 items fetched" '[ $rc = 0 ] && [ "$(jq .fetched "$T/r1")" = 4 ]'
ok "pinned names kept" '[ -s "$D/good.pdf" ] && [ -s "$D/x_10k.htm" ] && [ -s "$D/blocked.pdf" ]'
ok "non-PDF body -> Wayback copy" 'head -c 4 "$D/blocked.pdf" | grep -q "%PDF" && grep -q "from wayback" "$D/blocked.pdf"'
ok "companyfacts kept as .prg.json (bin2md skips it)" '[ -s "$D/tt_companyfacts_raw.prg.json" ]'
ok "xbrl csv derived: 10-K only, \$M by FY" '[ "$(cat "$D/tt_xbrl_fy2021_2022.csv")" = "$(printf "concept,2021,2022\r\nAssets,2000,3500\r")" ]'
"$PURL" fin fin_t "$D" -n 50 > "$T/r2" 2> "$T/e2"
ok "re-run fetches 0" '[ "$(jq .fetched "$T/r2")" = 0 ]'
ok "unknown case -> rc != 0, names the cases" '! "$PURL" fin fin_nope "$T/x" 2> "$T/e3" && grep -q "fin_t" "$T/e3"'
unset FIN_CASES
ok "shipped cases: all 14 fin_fetch cases, fin_svb 5 files + xbrl" \
   '[ "$(jq "keys|length" "$HERE/../recipes/fin.cases.jsonc")" = 14 ] && [ "$(jq ".fin_svb.files|length" "$HERE/../recipes/fin.cases.jsonc")" = 5 ] && [ "$(jq -r .fin_svb.xbrl.tag "$HERE/../recipes/fin.cases.jsonc")" = sivb ]'
echo "fin.test: $pass PASS $fail FAIL"; [ $fail = 0 ]

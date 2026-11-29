#!/usr/bin/env bash
# plan 170 A :test_tool: -- prg-ask stage 0 `source` (where each corpus dir came from). Offline, model-free.
# Three fixture SOURCE dirs, each asked once with PRG_STAGE_DIR set -> stage.0.source.md rows:
#  P  purl-landed:  P/purl.prg.jsonl (fin fin_svb, 2 files) + P/web/purl.prg.jsonl (web "svb collapse")
#                   + P/gh/ with a scout-layout P/_run/gh.summary.json (github "jev decision")
#                   -> rows `. | purl | purl fin fin_svb`, `web/ | purl | purl web svb collapse`, `gh/ | purl | purl github ..`
#  A  reuse alias:  A = explore/<case>/files -> upload/fin_x (symlink, manifest row method=reuse)
#                   + upload/fin_x/s1 with a manifest row {s:s1, method:url, src:https://..}
#                   -> `. | cache | cache fin_x <- ...`, `s1/ | url | https://..`
#  L  local:        a plain folder -> `. | local | <path>`
#  R  this run:     a stub purl (PRG_ASK_PURL) whose `intent` names `fin fin_svb` -> a `(this run) | purl intent` row
#  O  order:        stage.0.source is written first (its stderr line precedes `stage: intent`) and summary.md = header +
#                   stage.0..5 concatenated, `### source` first; no PRG_STAGE_DIR -> summary.md still leads with it
set -u
HERE="$(cd "$(dirname "$0")/.." && pwd)"
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
pass=0; fail=0
ok() { local n="$1"; shift; if "$@" >/dev/null 2>&1; then echo "PASS $n"; pass=$((pass+1)); else echo "FAIL $n"; fail=$((fail+1)); fi; }
row() { grep -qE "^\| $(printf '%s' "$2" | sed 's/[.[*^$/]/\\&/g') \| $3 \| $4" "$1"; }   # row FILE DIR HOW ORIGIN-ERE
export PRG_ASK_NO_MODEL=1 PRG_ASK_SCHEMA=off PRG_ASK_INTENT=0 PURL_HOME="$T/home"
Q="what is the amount for south?"

# ---- P: purl-landed ----
P="$T/P"; mkdir -p "$P/web" "$P/gh" "$P/_run"
printf 'region,amount\nnorth,10\nsouth,32\n' > "$P/sivb_xbrl.csv"; printf 'k,v\na,1\n' > "$P/fed.csv"
for f in sivb_xbrl.csv fed.csv; do
  printf '{"src":"fin","query":"fin_svb","url":"https://www.sec.gov/x/%s","file":"%s","bytes":1,"http":200,"sha256":"0","t":"2026-11-16T00:00:00Z"}\n' "$f" "$P/$f" >> "$P/purl.prg.jsonl"; done
printf '# SVB\ncollapse\n' > "$P/web/svb.md"
printf '{"src":"web","query":"svb collapse","url":"https://en.wikipedia.org/wiki/SVB","file":"%s","bytes":1,"http":200,"sha256":"0","t":"x"}\n' "$P/web/svb.md" > "$P/web/purl.prg.jsonl"
printf '# jev\n' > "$P/gh/a__b__README.md"
printf '{"src":"github","query":"jev decision","dir":"%s","items":5,"fetched":1,"files":1}\n' "$P/gh" > "$P/_run/gh.summary.json"
SD="$T/sdP"; PRG_STAGE_DIR="$SD" "$HERE/prg-ask.sh" "$P" "$Q" > "$T/aP.json" 2> "$T/eP"; rc=$?
S0="$SD/stage.0.source.md"
ok P.rc        [ $rc = 0 ]
ok P.file      test -s "$S0"
ok P.header    grep -q '^| dir | how | origin | files |$' "$S0"
ok P.dot       row "$S0" . purl 'purl fin fin_svb \| 2 \|'
ok P.web       row "$S0" web/ purl 'purl web svb collapse \| 1 \|'
ok P.run       row "$S0" gh/ purl 'purl github jev decision \| 1 \|'
ok P.nosidecar bash -c "! grep -q 'purl.prg.jsonl\|\.prg\.md' '$S0'"
ok P.json      jq -e '.rows | length == 3' "$(jq -r .ask_dir "$T/aP.json")/source.json"

# ---- A: reuse alias (explore-case H.1: CASE/files -> UPLOAD_HOME/<cache case>) ----
U="$T/upload/fin_x"; mkdir -p "$U/s1" "$T/explore/c0001"
printf 'region,amount\nsouth,32\n' > "$U/top.csv"; printf 'a,b\n1,2\n' > "$U/s1/page.csv"
printf '{"s": "s1", "method": "url", "src": "https://example.org/page.csv", "files": 1}\n' > "$U/manifest.jsonl"
printf '{"s": "files", "method": "reuse", "src": "reuse:fin_x", "files": 2}\n' >> "$U/manifest.jsonl"
ln -s "$U" "$T/explore/c0001/files"
SD="$T/sdA"; PRG_STAGE_DIR="$SD" "$HERE/prg-ask.sh" "$T/explore/c0001/files" "$Q" > "$T/aA.json" 2> "$T/eA"; rc=$?
S0="$SD/stage.0.source.md"
ok A.rc        [ $rc = 0 ]
ok A.cache     row "$S0" . cache "cache fin_x <- $U \(reuse:fin_x\) \| 1 \|"
ok A.s1        row "$S0" s1/ url 'https://example\.org/page\.csv \| 1 \|'
ok A.head      grep -q 'reuse alias -> cache fin_x' "$S0"

# ---- L: local ----
L="$T/L"; mkdir -p "$L"; printf 'region,amount\nsouth,32\n' > "$L/sales.csv"
SD="$T/sdL"; PRG_STAGE_DIR="$SD" "$HERE/prg-ask.sh" "$L" "$Q" > "$T/aL.json" 2> "$T/eL"; rc=$?
S0="$SD/stage.0.source.md"
ok L.rc        [ $rc = 0 ]
ok L.local     row "$S0" . local "$L \| 1 \|"
ok L.onlyrow   test "$(grep -c '^| [^d-]' "$S0")" = 1

# ---- R: a purl call this run made (106 T.3 intent), stub purl: lands one csv in PURL_HOME ----
cat > "$T/purl.sh" <<EOF
#!/usr/bin/env bash
case "\$1" in
  home) echo "$T/home";;
  intent) printf 'fin\tfin_svb\n';;
  each) cat >/dev/null; mkdir -p "$T/home/fin_1"; printf 'region,amount\nsouth,32\n' > "$T/home/fin_1/x.csv"
        printf '{"src":"fin","query":"fin_svb","url":"u","file":"$T/home/fin_1/x.csv"}\n' > "$T/home/fin_1/purl.prg.jsonl";;
  *) exit 0;;
esac
EOF
SD="$T/sdR"; PRG_ASK_INTENT=1 PRG_ASK_PURL="$T/purl.sh" PRG_STAGE_DIR="$SD" "$HERE/prg-ask.sh" "$Q" > "$T/aR.json" 2> "$T/eR"; rc=$?
S0="$SD/stage.0.source.md"
ok R.rc        [ $rc = 0 ]
ok R.thisrun   grep -qE '^\| \(this run\) \| purl intent \| purl fin fin_svb \| - \|$' "$S0"
ok R.landed    row "$S0" fin_1/ purl 'purl fin fin_svb \| 1 \|'

# ---- D: 170 Z follow-up -- SOURCE P already holds `fin fin_svb` (its purl.prg.jsonl) -> the intent target is NOT
#      re-fetched (no second copy, c04 cac0d svb T0 901 s), stage 0 names it `purl intent (cached)`
rm -rf "$T/home/fin_1"
SD="$T/sdD"; PRG_ASK_INTENT=1 PRG_ASK_PURL="$T/purl.sh" PRG_STAGE_DIR="$SD" "$HERE/prg-ask.sh" "$P" "$Q" > "$T/aD.json" 2> "$T/eD"; rc=$?
S0="$SD/stage.0.source.md"
ok D.rc        [ $rc = 0 ]
ok D.nofetch   test ! -e "$T/home/fin_1"
ok D.cached    grep -qE '^\| \(this run\) \| purl intent \(cached\) \| purl fin fin_svb \| - \|$' "$S0"
ok D.dot       row "$S0" . purl 'purl fin fin_svb \| 2 \|'

# ---- J: scout layout -- P/_run/gh.summary.json fetched github "jev decision" (no purl.prg.jsonl there); an intent
#      `github jev` is covered (every word in a held query) -> no fetch; an intent `github other` still fetches
cat > "$T/purlJ.sh" <<EOF2
#!/usr/bin/env bash
case "\$1" in
  home) echo "$T/home";;
  intent) printf 'github\tJev\n';;
  each) cat > "$T/eachJ"; mkdir -p "$T/home/gh_1";;
  *) exit 0;;
esac
EOF2
rm -f "$T/eachJ"
PRG_ASK_INTENT=1 PRG_ASK_PURL="$T/purlJ.sh" PRG_STAGE_DIR="$T/sdJ" "$HERE/prg-ask.sh" "$P" "$Q" > /dev/null 2> "$T/eJ"
ok J.covered   test ! -e "$T/eachJ"
ok J.cachedrow grep -qE '^\| \(this run\) \| purl intent \(cached\) \| purl github Jev \| - \|$' "$T/sdJ/stage.0.source.md"
sed -i 's/github\\tJev/github\\tother/' "$T/purlJ.sh"
PRG_ASK_INTENT=1 PRG_ASK_PURL="$T/purlJ.sh" PRG_STAGE_DIR="$T/sdJ2" "$HERE/prg-ask.sh" "$P" "$Q" > /dev/null 2>&1
ok J.uncovered test -e "$T/eachJ"

# ---- O: order + summary.md ----
SM="$(sed -n 's/^prg-ask summary: //p' "$T/eP" | tail -1)"
ok O.stderr    test "$(sed -n 's/^prg-ask stage: \([a-z]*\) .*/\1/p' "$T/eP" | paste -sd' ')" = "source intent ingest query answer commits"
ok O.sections  test "$(grep '^### ' "$SM" | cut -c5- | paste -sd' ')" = "source intent ingest query answer commits"
ok O.concat    bash -c "{ printf '## prg-ask summary\n\n'; cat '$T/sdP'/stage.[0-5].*.md; } | cmp -s - <(sed '3,4d' '$SM')"
"$HERE/prg-ask.sh" "$L" "$Q" > "$T/aN.json" 2> "$T/eN"
SN="$(sed -n 's/^prg-ask summary: //p' "$T/eN" | tail -1)"
ok O.nostage   test "$(grep '^### ' "$SN" | head -1)" = "### source"

echo "--- stage.0.source.md (P)"; cat "$T/sdP/stage.0.source.md"
echo "--- stage.0.source.md (A)"; cat "$T/sdA/stage.0.source.md"
echo "ask-stage-source: $pass pass, $fail fail"
[ "$fail" = 0 ]

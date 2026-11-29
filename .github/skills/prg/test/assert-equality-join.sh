#!/usr/bin/env bash
# assert-equality-join.sh -- plan 115 A.2/G2 gate: prg ask joins by EQUALITY only.
#
# Replays the 7 aug cases' saved plans (cd06 cd12 cd13 cd18 cd23 cd24 cd25; h114p = round-1 suite, h114q =
# round-2 suite; fixtures/115/<run>.<case>.plan.json, copied from the c00-c06 plan-cache of the 114 Phase C
# pilot) through prg ask's own SQL build: PRG_ASK_PLAN=<plan> PRG_ASK_NO_MODEL=1 (0 model calls).  Every
# emitted SQL with a JOIN is then checked:
#   FAIL  when any JOIN ... ON clause contains OR / LIKE (the m() TRIM= OR LIKE ' %' fuzzy key and the probe join)
# and per ask it prints: picks, joins, fuzzy joins, SQL exec sum (s, python sqlite3 on the replay's case.prg.db),
# and for the join picks rows(as emitted) vs rows(equality truth = the same SQL with every fuzzy ON reduced to
# its TRIM(a) = TRIM(b) term).
#
#   assert-equality-join.sh [CASE ...]      default: all 11 fixtures; CASE = cd25 etc. filters
# Env: H115_SUITE_P (default /workspace/.h4/h20a7r1) and H115_SUITE_Q (/workspace/.h4/h20a7) = the case folders
#      (files/j20/<case>_*/files) of the h114p / h114q runs; a missing suite -> that fixture is SKIP (not a pass).
# rc 0 = every replayed ask equality-only; 1 = any fuzzy ON (or a replay that failed); 2 = nothing replayed.
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PRG="$(cd "$HERE/.." && pwd)"
FX="$HERE/fixtures/115"
SP="${H115_SUITE_P:-/workspace/.h4/h20a7r1}"
SQ="${H115_SUITE_Q:-/workspace/.h4/h20a7}"
W="$(mktemp -d /tmp/aej115.XXXXXX)"; trap 'rm -rf "$W"' EXIT
fail=0; ran=0; skip=0
for plan in "$FX"/*.plan.json; do
  b="$(basename "$plan" .plan.json)"; run="${b%%.*}"; cs="${b#*.}"
  if [ $# -gt 0 ]; then m=0; for a in "$@"; do [ "$a" = "$cs" ] && m=1; done; [ $m = 1 ] || continue; fi
  case "$run" in h114p) S="$SP" ;; h114q) S="$SQ" ;; *) echo "SKIP $b: unknown run"; skip=$((skip+1)); continue ;; esac
  D="$(ls -d "$S"/files/j20/"$cs"_*/files 2>/dev/null | head -1)"
  [ -n "$D" ] || { echo "SKIP $b: no case folder under $S"; skip=$((skip+1)); continue; }
  t0=$(date +%s.%N)
  PRG_ASK_PLAN="$plan" PRG_ASK_NO_MODEL=1 PRG_ASK_PLAN_CACHE=0 PRG_STAGE_DIR= \
    bash "$PRG/prg-ask.sh" "$D" "plan 115 A.2 replay $b" > "$W/$b.json" 2> "$W/$b.err"
  rc=$?; t1=$(date +%s.%N)
  db="$(grep -o '/[^ ]*/ask/[^ /]*/summary.md' "$W/$b.err" | tail -1 | sed 's#/ask/[^/]*/summary.md$##')/case.prg.db"
  if [ $rc != 0 ] || ! jq -e '.sql|type=="array"' "$W/$b.json" >/dev/null 2>&1 || [ ! -s "$db" ]; then
    echo "FAIL $b: replay rc=$rc (db=$db)"; tail -3 "$W/$b.err" | sed 's/^/    /'; fail=1; continue
  fi
  ran=$((ran+1))
  python3 - "$b" "$W/$b.json" "$db" "$(echo "$t1 - $t0" | bc)" <<'PY' || fail=1
import json, re, sqlite3, sys, time
b, ans, db, wall = sys.argv[1], sys.argv[2], sys.argv[3], float(sys.argv[4])
con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
T = r"TRIM\([^()]*\)"
# m() form "(TRIM(x) = TRIM(y) OR TRIM(x) LIKE TRIM(y) || ' %' OR TRIM(y) LIKE TRIM(x) || ' %')" and the
# probe form (same three terms, no parens) -> the equality term alone
FZ = re.compile(rf"(\(\s*)?({T}\s*=\s*{T})\s+OR\s+{T}\s+LIKE\s+{T}\s*\|\|\s*' %'\s+OR\s+{T}\s+LIKE\s+{T}\s*\|\|\s*' %'(\s*\))?")
ON = re.compile(r"\bON\b(.*?)(?=\b(?:LEFT\s+JOIN|JOIN|WHERE|ORDER\s+BY|GROUP\s+BY|UNION|LIMIT)\b|$)", re.S | re.I)
def eq(s):
    return FZ.sub(lambda m: ("(" if m.group(1) else "") + m.group(2) + (")" if m.group(3) else ""), s)
def run(s):
    t = time.time()
    try:
        n = len(con.execute(s).fetchall())
    except Exception as e:
        n = f"ERR:{type(e).__name__}"
    return n, time.time() - t
sq = json.load(open(ans))["sql"]
tot = 0.0; joins = 0; fz = []; diff = []; rows_f = 0; rows_e = 0
for x in sq:
    s = x.get("sql") or ""
    n, dt = run(s); tot += dt
    if not re.search(r"\bJOIN\b", s, re.I):
        continue
    joins += 1
    ons = [m.group(1) for m in ON.finditer(s)]
    if any(re.search(r"\bOR\b|\bLIKE\b", o, re.I) for o in ons):
        fz.append(x.get("q"))
        e = eq(s); ne, _ = run(e)
        if isinstance(n, int): rows_f += n
        if isinstance(ne, int): rows_e += ne
        if ne != n: diff.append(f"q{x.get('q')}:{n}->{ne}")
    elif isinstance(n, int):
        rows_f += n; rows_e += n
st = "FAIL" if fz else "ok  "
print(f"{st} {b}: picks={len(sq)} joins={joins} fuzzy_on={len(fz)}"
      + (f" [q{','.join(map(str, fz))}]" if fz else "")
      + f" sql_exec_sum={tot:.3f}s ask_wall={wall:.1f}s join_rows={rows_f} eq_truth_rows={rows_e}"
      + (f" diff={' '.join(diff[:8])}" if diff else ""))
sys.exit(1 if fz else 0)
PY
done
echo "assert-equality-join: replayed=$ran skipped=$skip -> $([ $ran = 0 ] && echo 'NOTHING RUN' || { [ $fail = 0 ] && echo PASS || echo FAIL; })"
[ $ran = 0 ] && exit 2
exit $fail

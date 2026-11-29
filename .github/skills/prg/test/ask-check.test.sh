#!/usr/bin/env bash
# 81/C.0 gate: check() estimate vs the real compact cell stream, every cihc-24 case.
# check() runs BEFORE the cells are built (two bin2md queries) and writes $ask_dir/check.json .bytes;
# the real number is `jq -cj .cells answer.json | wc -c` -- the cell stream the budget governs (the token
# stream is the other stream, plan 81 * Mechanism, and is not what check() sizes).
# Arm: keyword (PRG_ASK_NO_MODEL=1) -- 0 model calls, and the widest picks (t.* whole tables, joins),
# so it stresses the estimate harder than precise plans do.  PASS = |est-real| <= 10% of real on all
# cases with a corpus; also answer.json is ONE line (rung 1: jq -nc).
# PRG_ASK_BUDGET is pinned huge (ASK_CHECK_BUDGET overrides): the 81/C.4 cap + ask-fit.jq trim .cells AFTER pass 2,
# so only an unfitted answer holds the stream check() sized (check() itself sees the capped SQL when caps apply).
# PRG_ASK_CELLS=flat (53/M.5 default is groups): check() sizes the flat cell stream; groups is a later re-encoding.
#   ASK_CHECK_J parallel cases (default nproc capped 8, 151 D.1; wall cj05 384-392 s rc=0, was rc=124 >400 s; cj11 load 2-6 @eb51aae7 319 s rc=0); ASK_CHECK_CASES="id ..." to run a subset.
set -u
HERE="$(cd "$(dirname "$0")/.." && pwd)"; ROOT="$(cd "$HERE/../../.." && pwd)"
SS="$ROOT/.github/skills/askbench/cihc/sql-score.py"
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
python3 - "$SS" > "$T/cases" <<'EOF'
import importlib.util, sys
sp = importlib.util.spec_from_file_location("ss", sys.argv[1]); m = importlib.util.module_from_spec(sp)
sys.argv = ["x"]; sp.loader.exec_module(m)
for k in m.cases():
    try: c = m.corpus(k)
    except Exception: c = ""
    print("\t".join([k["id"], c, k["query"].replace("\t", " ").replace("\n", " ")]))
EOF
[ -n "${ASK_CHECK_CASES:-}" ] && { grep -F -f <(tr ' ' '\n' <<<"$ASK_CHECK_CASES") "$T/cases" > "$T/c2"; mv "$T/c2" "$T/cases"; }
[ -s "$T/cases" ] || { echo "SKIP: no cases"; exit 2; }
# 151 D.1: longest first (corpus case.prg.db size desc) -- S3-19573-fl-hotel alone is ~330 s (220 s after 151 D eb51aae7); started late it ran past 400 s
while IFS=$'\t' read -r a b c; do printf '%s\t%s\t%s\t%s\n' "$(stat -c %s "$b/case.prg.db" 2>/dev/null || echo 0)" "$a" "$b" "$c"; done < "$T/cases" \
  | sort -t$'\t' -k1,1nr | cut -f2- > "$T/c2"; mv "$T/c2" "$T/cases"

one() {  # id corpus query -> "id est real pct ok lines" or "id SKIP why"
  local id="$1" c="$2" q="$3" o="$T/$1"
  [ -n "$c" ] && [ -f "$c/case.prg.db" ] || { echo "$id SKIP no-corpus"; return; }
  PRG_ASK_NO_MODEL=1 PRG_ASK_CELLS=flat PRG_ASK_BUDGET="${ASK_CHECK_BUDGET:-1000000000000}" PRG_ASK_OUT="$o.json" "$HERE/prg-ask.sh" "$c" "$q" >/dev/null 2>"$o.err" || { echo "$id ERR rc=$?"; return; }
  local ck; ck="$(jq -r .ask_dir "$o.json")/check.json"
  local est real lines; est="$(jq -r '.bytes // "null"' "$ck" 2>/dev/null)"; real="$(jq -cj .cells "$o.json" | wc -c)"
  lines="$(wc -l < "$o.json")"
  awk -v id="$id" -v e="$est" -v r="$real" -v l="$lines" 'BEGIN{
    if (e == "null" || e == "") { print id, "NOEST", r; exit }
    p = (r > 0 ? (e - r) / r * 100 : (e == r ? 0 : 100)); ok = (p <= 10 && p >= -10 && l == 1) ? "PASS" : "FAIL"
    printf "%s %s est=%d real=%d d=%+.2f%% lines=%d\n", ok, id, e, r, p, l }'
  rm -f "$o.json"
}
export -f one; export HERE T
tr '\t' '\037' < "$T/cases" | xargs -d '\n' -P "${ASK_CHECK_J:-$(n=$(nproc); echo $((n > 8 ? 8 : n)))}" -I{} bash -c 'IFS=$'"'"'\037'"'"' read -r a b c <<<"$1"; one "$a" "$b" "$c"' _ {} \
  | tee "$T/res"
# 151 D.1: SKIP (no corpus) is not FAIL; FAIL = FAIL / ERR / NOEST lines
pass=$(grep -c '^PASS' "$T/res"); skip=$(grep -c ' SKIP ' "$T/res"); fail=$(grep -Ec '^FAIL | ERR | NOEST ' "$T/res")
echo "ask-check: $pass PASS / $fail FAIL / $skip SKIP of $(wc -l < "$T/cases") cases (est within 10% of compact .cells bytes)"
[ "$fail" -eq 0 ]

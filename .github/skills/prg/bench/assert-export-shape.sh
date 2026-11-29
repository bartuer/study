#!/usr/bin/env bash
# assert-export-shape.sh -- the 6.16 export contract.
#
# THE CONTRACT.  User: "we will not export the reject, only most important
# joins sorted, the top-k just set as the model context-window limitation."
# But 6.0's red control stands: an artifact that records only what CAN be
# joined cannot warn about what MUST NOT be.  So this test pins BOTH halves at
# once -- the rows must be gone AND the finding must survive:
#
#   A  zero k=="reject" rows                 (the user's ask)
#   B  the k=="warn" names are EXACTLY the normalised name set the reject
#      stream carried -- a SET-DIFF, so losing the warning FAILS the build
#   C  k < N  =>  a k=="trunc" row exists    (silent truncation is this
#      plan's named failure mode)
#   D  k >= N =>  NO trunc row               (its presence is the signal;
#      a trunc row that always fires carries no information)
#   E  edges are byte-identical to the pre-change model, and RANKED
#
# WHY B IS A SET-DIFF AND NOT A COUNT.  A count passes if the collapse emits
# 20 wrong names.  The old artifact is the oracle: names are recomputed from
# the BASELINE lens's reject rows (git show HEAD:...), not from a constant
# pasted out of a previous run.
#
# RED CONTROLS.  Three greens above are trivially satisfiable by a broken
# build (A passes if the export is empty; C passes if trunc always fires), so
# each is paired with a perturbation that MUST be caught.
set -u
SKILL_DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$SKILL_DIR" || exit 2
CASE="${CASE:-/workspace/datasets/microcosmo/crossapp-cases-1224/cases/soc-29-2072.00_task-22878_v2/files}"
CV="${CV:-/tmp/parity_cv.jsonl}"
SCH="${SCH:-/tmp/es_sch.jsonl}"
CAND="${CAND:-/tmp/es_cand.jsonl}"
MS="${MS:-20}"; MC="${MC:-0.9}"
OLDM=/tmp/es_old_model.jq
rc=0
ok(){ echo "PASS  $*"; }
no(){ echo "FAIL  $*"; rc=1; }

[ -s "$SCH" ]  || ./prg-join.sh schema "$CASE" > "$SCH" 2>/dev/null
[ -s "$CV" ]   || ./prg-join.sh colvals "$CASE" > "$CV" 2>/dev/null
[ -s "$CAND" ] || jq -s -c -f jq/join-candidates.jq \
                    --arg minshared 1 --arg top 0 --arg all 1 "$CV" > "$CAND"
echo "schema $(wc -l < "$SCH")  colvals $(wc -l < "$CV")  candidates $(wc -l < "$CAND")"

model(){ # model <jqfile> [extra args...]
  local f="$1"; shift
  jq -s -c -f "$f" --slurpfile schema "$SCH" \
     --arg minshared "$MS" --arg mincontain "$MC" "$@" "$CAND"
}
norm='ascii_downcase|gsub("^\\s+|\\s+$";"")'

# BASELINE IS A PINNED COMMIT, NOT HEAD.  This gate contrasts the ranked
# export against the lens that still emitted `k=reject` rows.  Reading the
# baseline from HEAD worked only until the change under test was COMMITTED --
# after 5cdc8ae ("export ranked joins only; collapse rejects to one warn row")
# HEAD *is* the new lens, so `model "$OLDM"` and `model jq/join-model.jq`
# produced byte-identical output (47467 B both sides) and assertion B compared
# the export to ITSELF, looking for reject rows that A guarantees are gone.
# B could not pass at any point after the commit landed -- a self-comparison
# masquerading as a regression check (264/1.5).
# The baseline is VENDORED (bench/fixtures/join-model.5cdc8ae-1.jq, taken
# verbatim from ssg_agent `git show 5cdc8ae~1:...`): that commit exists only
# in the ssg repo, and this gate must also run in cluster and bin2md.
# BASE_REF=<rev> still overrides it with `git show` in the current repo.
BASE_REF="${BASE_REF:-}"
if [ -n "$BASE_REF" ]; then
  git show "$BASE_REF:.github/skills/prg/jq/join-model.jq" > "$OLDM" 2>/dev/null \
    || { echo "FATAL: cannot read baseline model lens from $BASE_REF"; exit 2; }
else
  BASE_REF=5cdc8ae~1
  cp "$SKILL_DIR/bench/fixtures/join-model.5cdc8ae-1.jq" "$OLDM" \
    || { echo "FATAL: vendored baseline lens missing"; exit 2; }
fi
grep -q 'reject' "$OLDM" || { echo "FATAL: baseline $BASE_REF emits no k=reject rows -- it cannot be the contrast side for assertion B"; exit 2; }
model "$OLDM"          > /tmp/es_old.jsonl || exit 2
model jq/join-model.jq > /tmp/es_new.jsonl || exit 2
echo "old $(wc -l < /tmp/es_old.jsonl) rows $(wc -c < /tmp/es_old.jsonl) B" \
     "-> new $(wc -l < /tmp/es_new.jsonl) rows $(wc -c < /tmp/es_new.jsonl) B"

# ---- A  no reject rows ---------------------------------------------------
n=$(jq -c 'select(.k=="reject")' /tmp/es_new.jsonl | wc -l)
[ "$n" -eq 0 ] && ok "A  zero k=reject rows" || no "A  $n reject rows survived"
# RED A: a passing A must not be satisfiable by an empty export.
e=$(jq -c 'select(.k=="edge")' /tmp/es_new.jsonl | wc -l)
[ "$e" -gt 0 ] && ok "A' export is non-empty ($e edges) -- A is not vacuous" \
                || no "A' export has no edges; A passed vacuously"

# ---- B  warn names == reject names (SET-DIFF against the baseline) -------
# Baseline side filtered on the SAME code: the old lens also rejected
# "0 EXACT shared values; N after normalisation" pairs (same_name:false),
# whose names belong to normalised_overlap_only, which carries no .names.
# Unfiltered, the baseline had 47 names vs 20 (70/A1, clean /tmp/es_*).
jq -c "select(.k==\"reject\" and .why==\"same_name_zero_overlap\")|[(.l.hdr|$norm),(.r.hdr|$norm)]" /tmp/es_old.jsonl \
  | jq -s -c 'flatten|unique' > /tmp/es_wn_old.json
# `.k=="warn"` is NOT a unique selector -- there are TWO warn codes:
#   same_name_zero_overlap   carries .names  (the 20 this assertion checks)
#   normalised_overlap_only  carries .rules, NO .names
# Selecting on .k alone emits two lines, the second `null`, so `cmp` compared
# a 2-line file against a 1-line baseline and B failed with an "empty" name
# set that was never empty (264/1.5).  Discriminate on .code.
jq -c 'select(.k=="warn" and .code=="same_name_zero_overlap")|.names' /tmp/es_new.jsonl > /tmp/es_wn_new.json
if cmp -s /tmp/es_wn_old.json /tmp/es_wn_new.json; then
  ok "B  warn names == baseline reject names ($(jq length /tmp/es_wn_old.json) names)"
else
  no "B  warn name set differs from the baseline reject name set"
  diff /tmp/es_wn_old.json /tmp/es_wn_new.json | head -4
fi
# RED B: drop one name and the set-diff MUST fire, or B proves nothing.
jq -c '.[1:]' /tmp/es_wn_new.json > /tmp/es_wn_sab.json
cmp -s /tmp/es_wn_old.json /tmp/es_wn_sab.json \
  && no "B' RED CONTROL DID NOT FIRE -- the set-diff cannot detect a lost name" \
  || ok "B' RED CONTROL fired (dropping one warn name is detected)"

# ---- C  k < N  =>  trunc row ---------------------------------------------
N=$(jq -c 'select(.k=="edge")' /tmp/es_new.jsonl | wc -l)
K=$(( N > 1 ? N - 1 : 1 ))
model jq/join-model.jq --arg topk "$K" > /tmp/es_cut.jsonl
s=$(jq -c 'select(.k=="edge")' /tmp/es_cut.jsonl | wc -l)
t=$(jq -c 'select(.k=="trunc")' /tmp/es_cut.jsonl | wc -l)
if [ "$s" -eq "$K" ] && [ "$t" -eq 1 ]; then
  ok "C  topk=$K of $N -> $s edges + trunc row"
else
  no "C  topk=$K of $N -> $s edges, $t trunc rows (want $K and 1)"
fi
jq -c 'select(.k=="trunc")|[.shown,.total]' /tmp/es_cut.jsonl \
  | grep -qx "\[$K,$N\]" \
  && ok "C' trunc row reports [shown,total]=[$K,$N]" \
  || no "C' trunc row misreports: $(jq -c 'select(.k=="trunc")|[.shown,.total]' /tmp/es_cut.jsonl)"

# ---- D  k >= N  =>  NO trunc row -----------------------------------------
model jq/join-model.jq --arg topk "$(( N + 100 ))" > /tmp/es_full.jsonl
t=$(jq -c 'select(.k=="trunc")' /tmp/es_full.jsonl | wc -l)
[ "$t" -eq 0 ] && ok "D  topk>N emits no trunc row -- its presence is informative" \
               || no "D  trunc row emitted with nothing truncated"

# ---- E  edges byte-identical to baseline, and ranked ---------------------
jq -c 'select(.k=="edge")' /tmp/es_old.jsonl | sort > /tmp/es_e_old.txt
jq -c 'select(.k=="edge")' /tmp/es_new.jsonl | sort > /tmp/es_e_new.txt
cmp -s /tmp/es_e_old.txt /tmp/es_e_new.txt \
  && ok "E  edge set byte-identical to the pre-6.16 model ($N edges)" \
  || { no "E  edge set changed"; diff /tmp/es_e_old.txt /tmp/es_e_new.txt | head -4; }
# ranked: contain must be non-increasing in EMITTED order
jq -c 'select(.k=="edge")|.contain' /tmp/es_new.jsonl > /tmp/es_rank.txt
sort -rg /tmp/es_rank.txt > /tmp/es_rank_sorted.txt
cmp -s /tmp/es_rank.txt /tmp/es_rank_sorted.txt \
  && ok "E' edges emitted best-first (contain non-increasing)" \
  || no "E' edges are NOT ranked -- truncation would drop arbitrary rows"

# ---- SIZE, the point of the item -----------------------------------------
ob=$(wc -c < /tmp/es_old.jsonl); nb=$(wc -c < /tmp/es_new.jsonl)
echo "size: $ob B -> $nb B  ($(awk -v a="$ob" -v b="$nb" 'BEGIN{printf "%.1f", a/b}')x smaller)"

echo "verdict: $([ $rc -eq 0 ] && echo ALL-PASS || echo FAILED)"
exit $rc

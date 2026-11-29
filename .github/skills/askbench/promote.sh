#!/usr/bin/env bash
# promote.sh -- plan 74 F1/F2: PROMOTE one fixed failure of CLASS into the bench ring.
# usage: promote.sh [--prev PITER] [--dry-run] ITER CLASS
#   ITER/PITER = iteration name (iter1) under $ASKBENCH_EVAL (default /workspace/askbench-eval),
#                an iteration dir, or a ledger.jsonl path.  PITER defaults to ITER's number - 1.
#   CLASS      = failure class (prg-ask-why: join-miss|pick-miss|filter-miss|...) or D3 question
#                class (xtype|norm-join|...); a row matches on prev .why, prev .class or cur .class.
#                A prev row whose .why is still "untriaged" is classified on the spot with
#                prg/prg-ask-why.sh over its kept run dir (model-free, no re-run).
# Candidates = (case,q) with verdict != PASS in PITER and PASS in ITER.  Pick = fewest source
#   files in the case, then fastest ITER run (answer.json .timing_ms.total), then case/q order.
# Adds ONE line to prg/bench/promoted.jsonl (the bench ring's promoted list, read by
#   ask-bench.sh), self-contained so any box can grade it:
#   {id,q,case,class,iter,prev_iter,promoted,srcs,total_ms,query,fids,join,gold:[jgold entries]}
# F2 cap: ring = ask-bench base (20) + promoted <= 40 questions.  When full, the oldest promoted
#   question of a class holding >= 2 entries is dropped; no such class -> exit 3 (ring full).
# Run dirs are `path@box` (ledger D4 .run); a remote one is rsync'd from its box.
# Prints the (progress) PROMOTE line: promote case=<id> q=<cN> class=<c> bench=<n>/40
# Exit 0 promoted (or already promoted), 1 no candidate, 2 usage, 3 ring full.
set -uo pipefail
export LC_ALL=C
H="$(cd "$(dirname "$0")" && pwd)"; PRG="$H/../prg"
EVAL="${ASKBENCH_EVAL:-/workspace/askbench-eval}"
RING="${PROMOTED:-$PRG/bench/promoted.jsonl}"
RING_MAX=40
ME="${FLEET_BOX:-$(hostname -s)}"
PREV=""; DRY=0
while [ $# -gt 0 ]; do case $1 in
  --prev) PREV=$2; shift 2;; --dry-run) DRY=1; shift;;
  -h|--help) sed -n '2,22p' "$0"; exit 0;; -*) echo "promote: bad flag $1" >&2; exit 2;; *) break;; esac; done
[ $# -eq 2 ] || { sed -n '2,22p' "$0" >&2; exit 2; }
IT=$1 CLASS=$2
ledger() {  # ITER|DIR|FILE -> ledger path
  if [ -f "$1" ]; then echo "$1"; elif [ -d "$1" ]; then echo "$1/ledger.jsonl"; else echo "$EVAL/$1/ledger.jsonl"; fi; }
if [ -z "$PREV" ]; then
  n=$(sed -nE 's/.*iter([0-9]+).*/\1/p' <<<"$IT")
  [ -n "$n" ] && [ "$n" -gt 0 ] || { echo "promote: cannot derive previous iter of $IT (use --prev)" >&2; exit 2; }
  PREV="iter$((n-1))"
fi
LC=$(ledger "$IT"); LP=$(ledger "$PREV")
for f in "$LC" "$LP"; do [ -s "$f" ] || { echo "promote: no ledger $f" >&2; exit 2; }; done
itn=$(jq -r 'select(.iter!="")|.iter' "$LC" | head -1); itn=${itn:-$IT}
ptn=$(jq -r 'select(.iter!="")|.iter' "$LP" | head -1); ptn=${ptn:-$PREV}
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT

# local_case RUN@BOX -> local copy of the run's CASE folder (<case>/<cN>/run.<ts>/../..);
# prints the local run dir.  Remote boxes are rsync'd once per case folder.
local_run() {
  local r=${1%@*} b=${1##*@} cd rel dst
  cd=$(dirname "$(dirname "$r")"); rel=${r#"$cd"/}
  if [ "$b" = "$ME" ] || [ "$b" = "$1" ]; then [ -d "$r" ] && { echo "$r"; return; }; fi
  dst="$T/fetch/$b$cd"
  if [ ! -d "$dst" ]; then
    mkdir -p "$dst"
    rsync -a -e 'ssh -o BatchMode=yes -o ConnectTimeout=10' "$b:$cd/" "$dst/" 2>/dev/null ||
      { rm -rf "$dst"; [ -d "$r" ] && { echo "$r"; return; }; return 1; }
  fi
  echo "$dst/$rel"
}

# --- candidates: FAIL(prev) -> PASS(cur)
jq -sc --slurpfile p "$LP" '
  ($p | map(select(.verdict != "PASS")) | map({key:"\(.case)\t\(.q)", value:.}) | from_entries) as $pf
  | .[] | select(.verdict == "PASS") | select($pf["\(.case)\t\(.q)"]) | {cur:., prev:$pf["\(.case)\t\(.q)"]}' "$LC" > "$T/cand.jsonl"
: > "$T/match.tsv"
while IFS= read -r c; do
  id=$(jq -r .cur.case <<<"$c"); q=$(jq -r .cur.q <<<"$c")
  why=$(jq -r '.prev.why // ""' <<<"$c")
  if [ "$why" = untriaged ] || [ -z "$why" ]; then
    pr=$(local_run "$(jq -r .prev.run <<<"$c")") &&
      why=$(bash "$PRG/prg-ask-why.sh" "$pr" 2>/dev/null | jq -r '.class // empty' | head -1)
  fi
  hit=0
  for k in "$why" "$(jq -r '.prev.class // ""' <<<"$c")" "$(jq -r '.cur.class // ""' <<<"$c")"; do
    [ -n "$k" ] && [ "$k" = "$CLASS" ] && hit=1; done
  [ $hit = 1 ] || continue
  cr=$(local_run "$(jq -r .cur.run <<<"$c")") || { echo "promote: skip $id $q: run dir unreachable" >&2; continue; }
  cdir=$(cd "$cr/../.." && pwd)
  [ -f "$cdir/questions.jsonl" ] || { echo "promote: skip $id $q: no questions.jsonl near $cr" >&2; continue; }
  ( . "$H/lib.sh"; ab_case "$id" ) > "$T/case" 2>/dev/null || { echo "promote: skip $id $q: case dir unknown" >&2; continue; }
  case_dir=$(cat "$T/case")
  srcs=$(find "$case_dir/files" -maxdepth 1 -type f ! -name '*.prg.*' ! -name 'case.prg.db' ! -name '*.prg.sql' ! -name '*.prg.json' 2>/dev/null | wc -l)
  tms=$(jq -r '.timing_ms.total // 999999' "$cr/answer.json" 2>/dev/null || echo 999999)
  printf '%s\t%s\t%s\t%s\t%s\t%s\n' "$srcs" "$tms" "$id" "$q" "$cdir" "$(basename "$case_dir")" >> "$T/match.tsv"
done < "$T/cand.jsonl"
[ -s "$T/match.tsv" ] || { echo "promote: no $CLASS question FAIL($ptn) -> PASS($itn) ($(wc -l < "$T/cand.jsonl") FAIL->PASS rows total)" >&2; exit 1; }

# already promoted?  (id,q) stays put: the bench already guards it
touch "$RING"
sort -t$'\t' -k1,1n -k2,2n -k3,3 -k4,4 "$T/match.tsv" > "$T/match.sorted"
read -r srcs tms id q cdir cname < <(head -1 "$T/match.sorted")
if jq -e --arg i "$id" --arg q "$q" 'select(.id==$i and .q==$q)' "$RING" >/dev/null 2>&1 &&
   [ -n "$(jq -c --arg i "$id" --arg q "$q" 'select(.id==$i and .q==$q)' "$RING")" ]; then
  n=$(bash "$PRG/bench/ask-bench.sh" --ring | wc -l)
  echo "promote case=$id q=$q class=$CLASS bench=$n/$RING_MAX (already promoted)"; exit 0
fi

# --- the entry: question + its jgold, self-contained
QL=$(jq -c --arg i "$id" --arg q "$q" 'select(.id==$i and .qid==$q)' "$cdir/questions.jsonl" | tail -1)
[ -n "$QL" ] || { echo "promote: $id $q not in $cdir/questions.jsonl" >&2; exit 1; }
JG="$cdir/jgold.json"; [ -s "$JG" ] || JG=$(jq -r '.join.jgold // empty' <<<"$QL")
[ -s "$JG" ] || JG="$EVAL/$itn/jgold/$id.json"
[ -s "$JG" ] || { echo "promote: no jgold for $id" >&2; exit 1; }
jq -c --argjson ql "$QL" --arg cls "$CLASS" --arg it "$itn" --arg pit "$ptn" --arg case "$cname" \
   --arg ts "$(date -u +%Y-%m-%dT%H:%M:%SZ)" --argjson srcs "$srcs" --argjson tms "$tms" '
  ($ql.fids // []) as $f
  | {id:$ql.id, q:$ql.qid, case:$case, class:$cls, iter:$it, prev_iter:$pit, promoted:$ts,
     srcs:$srcs, total_ms:$tms, query:$ql.query, fids:$f,
     join:($ql.join | del(.jgold)),
     gold:[.[] | select(.qid as $x | $f | index($x)) | {qid,files,tables,sql,addr}]}' "$JG" > "$T/entry.json"
[ "$(jq '.gold|length' "$T/entry.json")" -gt 0 ] || { echo "promote: $id $q: no gold for fids" >&2; exit 1; }

# --- F2 cap: base + promoted <= RING_MAX; drop oldest promoted of a class with >= 2 entries
cp "$RING" "$T/ring.new"; cat "$T/entry.json" >> "$T/ring.new"
base=$(PROMOTED=/dev/null bash "$PRG/bench/ask-bench.sh" --ring | wc -l)
dropped=""
while [ $((base + $(grep -c . "$T/ring.new"))) -gt "$RING_MAX" ]; do
  victim=$(jq -sc 'to_entries | group_by(.value.class) | map(select(length>=2)) | flatten
                  | sort_by(.value.promoted) | .[0].key // empty' "$T/ring.new")
  [ -n "$victim" ] || { echo "promote: ring full ($base+$(($(grep -c . "$T/ring.new")-1))/$RING_MAX) and no class has >= 2 promoted" >&2; exit 3; }
  dropped="$dropped $(jq -sr --argjson k "$victim" '.[$k]|"\(.id).\(.q)/\(.class)"' "$T/ring.new")"
  jq -sc --argjson k "$victim" 'del(.[$k])[]' "$T/ring.new" > "$T/ring.tmp" && mv "$T/ring.tmp" "$T/ring.new"
done
n=$((base + $(grep -c . "$T/ring.new")))
if [ $DRY = 0 ]; then cp "$T/ring.new" "$RING"; fi
echo "promote case=$id q=$q class=$CLASS bench=$n/$RING_MAX${dropped:+ dropped=${dropped# }}$([ $DRY = 1 ] && echo ' (dry-run)')"

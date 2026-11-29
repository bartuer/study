#!/usr/bin/env bash
# join-rank-bench.sh — SCALING bench for prg-join.sh, driven by the GYO RANK.
#
# WHY THIS EXISTS.  Every prior prg-join timing was taken on ONE hand-picked
# folder (/tmp/p3all, 54 sidecars) and that fixture LIED: it reported
# 5.78 ms/col, while the two hardest real cases both sit at 23.8 ms/col.
# Phase 6.0 concluded "roughly linear, ~2.4 ms/col" from it and deferred
# 6.1 on that basis.  A bench that picks its own easy fixture cannot find
# that class of error, so this one does NOT pick: it reads the corpus rank
# and takes the top of it.  As the corpus grows the bench gets HARDER by
# itself, with no edit here.
#
# HOW A CASE IS CHOSEN.  rank/gyo-sweep-multiformat.tsv scores every case
# under three key strategies (name / value / pk), each as verdict + edges:
#   verdict a=acyclic  c=cyclic  d=degenerate
# We take the largest case whose THREE verdicts are all `a` (a real acyclic
# join graph -- the case prg-join.sh actually claims to handle), ranked by
# n_tab.  Cyclic cases are Phase 2b's problem and are deliberately excluded
# here; degenerate ones prove nothing.
#
# :trap: DO NOT rank by file count.  Picking "worst" as `ls|wc` gives the
# 197-doc case, which is 187 near-copies of one template -- 153 sheets share
# one header and gyo scores it 122 tables but only 17 EDGES.  It is a big
# pile, not a big graph.  n_tab from the rank is the honest size signal.
#
# WHAT IS SCORED.
#   1. SCALING   — ms/col across the rank tiers.  The fixture-vs-real gap is
#                  the regression this bench exists to catch, so a case that
#                  silently gets 2x cheaper per column is as suspicious as
#                  one that gets slower: it usually means an empty stage.
#   2. NON-EMPTY — every stage must emit rows.  A 0-row stage makes a timing
#                  meaningless, and this ALREADY happened once (parsing with
#                  --blocks and no --cells gave 0 schemas / 0 pairs and a
#                  confident 4089 ms measurement of nothing).
#   3. ACYCLIC   — prg-join must find edges on a case gyo calls acyclic with
#                  N edges.  Finding ZERO there is a correctness failure, not
#                  a slow path.
#   4. BUDGET    — informational ceiling, printed not enforced by default,
#                  because the machine varies.  Set PRG_JOIN_BUDGET_MS to gate.
#
# Exit: 0 all pass · 2 deps/corpus absent · 1 a scored arm FAILED.
set -uo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TOOL="$HERE/../prg-join.sh"
ROOT="${PRG_CORPUS_ROOT:-/workspace/datasets/microcosmo/crossapp-cases-1224}"
RANK="$ROOT/rank/gyo-sweep-multiformat.tsv"
CASES="$ROOT/cases"
BIN2MD="${BIN2MD:-/workspace/research/bin2md/bin2md}"
TOPN="${PRG_JOIN_TOPN:-3}"
BUDGET="${PRG_JOIN_BUDGET_MS:-0}"

fail=0
ok(){  printf '  ok   %s\n' "$*"; }
bad(){ printf '  FAIL %s\n' "$*"; fail=1; }
ms(){ echo $(( ($2-$1)/1000000 )); }

command -v jq >/dev/null || { echo "join-rank-bench: jq required" >&2; exit 2; }
[ -x "$TOOL" ]   || { echo "join-rank-bench: $TOOL absent" >&2; exit 2; }
[ -s "$RANK" ]   || { echo "join-rank-bench: rank absent ($RANK)" >&2; exit 2; }
[ -d "$CASES" ]  || { echo "join-rank-bench: corpus absent ($CASES)" >&2; exit 2; }
[ -x "$BIN2MD" ] || { echo "join-rank-bench: bin2md absent ($BIN2MD)" >&2; exit 2; }

WORK="$(mktemp -d)"; trap 'rm -rf "$WORK"' EXIT

# --- pick the top-N largest fully-acyclic cases from the rank -------------
# The TSV is CRLF; strip it or every last field carries \r into the compare.
picked="$(tr -d '\r' < "$RANK" \
  | awk -F'\t' 'NR>1 && $4=="a" && $8=="a" && $12=="a" && $3+0>0 {
        print $3"\t"$1"\t"$5 }' \
  | sort -k1,1nr | head -n "$TOPN")"

[ -n "$picked" ] || { echo "join-rank-bench: rank yielded no acyclic case" >&2; exit 2; }

echo "join-rank-bench: top-$TOPN acyclic cases by n_tab (from gyo rank)"
printf '%s\n' "$picked" | awk -F'\t' '{printf "  n_tab=%-5s edges=%-5s %s\n",$1,$3,$2}'
echo

printf '%-30s %6s %6s %7s %9s %8s %7s\n' case n_tab cols pairs 'sum(p^2)' setup_ms ms/col
while IFS=$'\t' read -r n_tab case gyo_edges; do
  src="$CASES/$case/files"
  [ -d "$src" ] || { bad "$case: files/ absent"; continue; }

  # Copy out: sidecars land BESIDE the source, and the dataset is read-only
  # by convention -- never mutate the corpus to run a bench.
  d="$WORK/$case"; mkdir -p "$d"
  cp "$src"/* "$d"/ 2>/dev/null
  find "$d" -maxdepth 1 -type f -print0 > "$d.list"

  # --cells is OPT-IN and implies --blocks.  --blocks ALONE emits no k:"cell"
  # rows, so table-schema.jq sees nothing and every later stage is empty.
  # -j is refused in batch/block mode (block order is the contract).
  t0=$(date +%s%N)
  "$BIN2MD" --batch "$d.list" - -0 --cells >"$d.idx" 2>"$d.err"
  t1=$(date +%s%N); parse_ms=$(ms "$t0" "$t1")

  sc="$WORK/sc-$case"; mkdir -p "$sc"
  cp "$d"/*.prg.jsonl "$sc"/ 2>/dev/null
  n_side=$(ls "$sc"/*.prg.jsonl 2>/dev/null | wc -l)
  [ "$n_side" -gt 0 ] || { bad "$case: bin2md produced 0 sidecars"; continue; }

  t0=$(date +%s%N)
  "$TOOL" schema     "$sc"       2>/dev/null > "$d.sch"
  t1=$(date +%s%N)
  "$TOOL" colvals    "$sc"       2>/dev/null > "$d.cv"
  t2=$(date +%s%N)
  "$TOOL" candidates "$sc" --all 2>/dev/null > "$d.cand"
  t3=$(date +%s%N)

  n_sch=$(wc -l < "$d.sch"); n_cv=$(wc -l < "$d.cv"); n_cand=$(wc -l < "$d.cand")
  setup=$(ms "$t0" "$t3")
  sq=$(jq -r '.vals[]?' "$d.cv" 2>/dev/null | sort | uniq -c \
        | awk '{s+=$1*$1} END{print s+0}')
  mspc=$(awk -v a="$setup" -v b="$n_cv" 'BEGIN{printf "%.2f", (b>0)?a/b:0}')

  printf '%-30s %6s %6s %7s %9s %8s %7s\n' \
     "$(echo "$case" | cut -c1-30)" "$n_tab" "$n_cv" "$n_cand" "$sq" "$setup" "$mspc"

  # (2) NON-EMPTY -- the arm that would have caught the void 4089 ms figure.
  if [ "$n_sch" -gt 0 ] && [ "$n_cv" -gt 0 ] && [ "$n_cand" -gt 0 ]; then
    ok "$case: all stages non-empty (sch=$n_sch cv=$n_cv cand=$n_cand, parse ${parse_ms}ms)"
  else
    bad "$case: EMPTY stage (sch=$n_sch cv=$n_cv cand=$n_cand) -- timing is void"
  fi

  # (3) ACYCLIC -- gyo says this case has $gyo_edges joinable tables.
  if [ "$n_cand" -gt 0 ]; then
    ok "$case: found candidates on a gyo-acyclic case (gyo edges=$gyo_edges)"
  else
    bad "$case: gyo says acyclic/$gyo_edges edges but prg-join found NONE"
  fi

  # (4) BUDGET -- opt-in, because wall time is machine-dependent.
  if [ "$BUDGET" -gt 0 ]; then
    [ "$setup" -le "$BUDGET" ] \
      && ok "$case: setup ${setup}ms within budget ${BUDGET}ms" \
      || bad "$case: setup ${setup}ms EXCEEDS budget ${BUDGET}ms"
  fi
done <<< "$picked"

echo
echo "NOTE ms/col is the number to watch.  Measured 2026-08-29 on this corpus:"
echo "     p3all fixture 5.78 · 197-doc pile 15.8-23.8 · largest acyclic 19.0-23.9."
echo "     Cost tracks sum(postings^2), NOT column count -- a case whose"
echo "     ms/col drops sharply is usually an EMPTY stage, not a speedup."
echo "     Wall time varies ~25% run-to-run (page cache); ranges are real."
echo
[ "$fail" -eq 0 ] && echo "join-rank-bench: ALL PASS" || echo "join-rank-bench: FAILURES above"
exit "$fail"

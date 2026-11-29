#!/usr/bin/env bash
# assert-join-dag.sh — plan 261 item 4.1.  Run the whole join pipeline on the
# corpus fixture and assert the MEASURED facts: the header-row distribution
# BY AXIS, the two joins that must be REJECTED, an acyclic verified DAG, and
# a markdown render that still carries `.a`.
#
# WHY BY AXIS, AND WHY NOT THE OLD ORACLE.  The original gold standard
# (22/27/31/3/4/1, "the measured hdr_row distribution") assigned a header row
# to all 88 sheets.  8 of those sheets have NO header row: 7 are key-value
# forms whose schema runs DOWN column 1, and naming a data row as their header
# yields columns literally called `A` and `6:00-2:30`.  That oracle was
# WITHDRAWN (see fix.archive/hdr-row-oracle-reconciled.md).  A lens that
# invents headers for key-value forms REPRODUCES it exactly and is wrong, so
# the `null` half of this assertion is the load-bearing half -- asserting only
# the row-axis counts would pass the very regression this gate exists to catch.
#
#   THE REFUSAL IS THE ASSERTION.  `axis:"col", hdr_row:null` is a lens
#   declining to guess, not a missing value, and must stay countable.
#
# NUMBERS ARE MEASURED, NOT INHERITED.  Plan 4.1 was written against 88
# schemas / row-axis `1:21 2:21 3:32 4:2 5:4` and the reconciliation archive
# recorded `1:21 2:20 3:32 4:2 5:4 6:1`.  Neither reproduces today: the
# fixture's sidecars were REGENERATED (mtime Aug 29) after both were taken,
# and the corpus is read-only, so the inputs moved under the oracle.  Measured
# from a clean `git archive HEAD` extract of this skill -- i.e. with every
# uncommitted edit excluded -- the answer is identical to the worktree's, so
# this is a corpus change and not a lens regression.  The constants below are
# what the pipeline actually produces today.  If they drift again, RE-MEASURE
# and find out which sheet moved before editing a number; a gate silently
# retuned to whatever it printed last asserts nothing.
#
# 261/7.2 (2026-10-02, re-measured): 87 -> 88.  The moved sheet is
# `schedule 6-10 POSTED.pdf` (row/1 20->21, nodes 87->88).  Reproduced by
# rebuilding bin2md@f9ad298 (the Aug-29 regen) on a /tmp copy: that build
# emits 0 cells for this PDF, so it had no schema -> 87.  The 2026-09-05
# regen emits a 24-cell table for it -> 88.  CORPUS, not lens: the lens is
# unchanged and labels what it is given correctly.  NB the 24 cells are a
# 3-row FRAGMENT (Alvarez/Fitzgerald/Moreau) of a 13-row roster whose real
# header row (NAME|ROLE|MON..) is dropped -- a bin2md PDF table-detection
# defect, upstream, not this gate's to fix.
#
# 70/A1 (2026-10-03, re-measured): 88 -> 172.  LENS, not corpus.  The merge
# took cluster's jq/table-schema.jq, which groups by (sheet,tbl) exactly as
# bin2md catalog.c does (06/5.9), so a sheet's 2nd..Nth regions become
# tables.  Native parity on this fixture: `bin2md --corpus` on a /tmp copy
# writes 172 `k=="table"` rows to join.prg.jsonl; this lens emits 172.  The
# ssg lens (sheet only) gave 88.  Every constant below was re-measured with
# the merged lens: nodes 172, edges 17, kept-by-pk 15, pruned 863.
#
# Run standalone, unpiped (a gate behind `| head` dies of SIGPIPE at rc=141
# and reads as a failure):  bash bench/assert-join-dag.sh
#
# Env:
#   CASE   case `files/` dir to test  (default: the 261 fixture)
set -uo pipefail

PRG="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CASE="${CASE:-/workspace/datasets/microcosmo/crossapp-cases-1224/cases/soc-11-1021.00_task-20701_v2/files}"

# BUILD INTO /tmp, NEVER BESIDE THE SOURCE.  The corpus is read-only and
# shared; same convention as assert-wpx-commands.sh.
SCH=/tmp/join-dag-schema.jsonl
MODEL=/tmp/join-dag-model.jsonl
EDGES=/tmp/join-dag-edges.tsv
DAGDIR=/tmp/join-dag-verify

pass=0; fail=0
ok()   { pass=$((pass+1)); printf 'PASS  %s\n' "$1"; }
bad()  { fail=$((fail+1)); printf 'FAIL  %s\n    expected: %s\n    actual:   %s\n' "$1" "$2" "$3"; }
eq()   { [ "$2" = "$3" ] && ok "$1" || bad "$1" "$2" "$3"; }

[ -d "$CASE" ] || { echo "FAIL  no such CASE dir: $CASE"; exit 1; }

echo "== case: $CASE"

# ---------------------------------------------------------------- schemas
"$PRG/prg-join.sh" schema "$CASE" > "$SCH" 2>/dev/null
n_sch=$(wc -l < "$SCH" | tr -d ' ')
eq "schema count" 172 "$n_sch"

# hdr_row distribution BY AXIS.  Row-axis and null-axis are asserted
# separately and both must hold; see the header comment.
dist=$(jq -r 'if .hdr_row==null then "null/"+((.axis//"none")|tostring)
              else "row/"+(.hdr_row|tostring) end' "$SCH" \
       | sort | uniq -c | awk '{printf "%s:%s ", $2, $1}')
eq "hdr_row distribution by axis" \
   "null/col:25 null/none:46 row/1:21 row/10:3 row/11:2 row/12:3 row/2:21 row/3:32 row/4:9 row/5:8 row/7:1 row/9:1 " \
   "$dist"

# The refusal count on its own, so a lens that starts inventing headers for
# key-value forms fails HERE with a legible message, not inside the big string.
n_refuse=$(jq -r 'select(.hdr_row==null)' "$SCH" | jq -s 'length')
eq "tables that refuse a header row (25 col-axis + 46 none)" 71 "$n_refuse"

# ---------------------------------------------------------------- model
"$PRG/prg-join.sh" model "$CASE" --budget-tok 32000 > "$MODEL" 2>/dev/null
eq "model: node count"  172 "$(grep -c '"k":"node"'  "$MODEL" || true)"
eq "model: edge count"  17 "$(grep -c '"k":"edge"'  "$MODEL" || true)"

# ------------------------------------------------- the REJECTED joins
# `EmpID` <-> `EMP #` share zero values; the pair must not survive as an edge.
n_empnum=$(jq -r 'select(.k=="edge")|[.l.hdr,.r.hdr]|@tsv' "$MODEL" \
           | grep -ci 'emp #' || true)
eq "EmpID <-> EMP # is REJECTED (no surviving edge)" 0 "$n_empnum"

# The name join: no edge may pair two DIFFERENTLY-named columns here.  Every
# surviving edge in this fixture joins a header to its identical twin, so a
# cross-name edge means the name-similarity join came back.  Only endpoints
# WITH a header row count: a hdr_row:null node (col-axis / none) has no
# header, its `.hdr` is its first data value ("Nguyen, Bao"), so two weekly
# rosters joined on identical name values (contain=1) differ in `.hdr` by
# construction.  70/A1 measured 4 such edges, all hdr_row:null both sides.
n_cross=$(jq -n -r '[inputs] as $m
  | ($m|map(select(.k=="node"))|INDEX(.id|tostring)) as $N
  | $m[]|select(.k=="edge")
  | select($N[.l.n|tostring].hdr_row!=null and $N[.r.n|tostring].hdr_row!=null)
  | [.l.hdr,.r.hdr]|@tsv' "$MODEL" \
          | awk -F'\t' 'tolower($1)!=tolower($2)' | wc -l | tr -d ' ')
eq "name join is REJECTED (no cross-name edges)" 0 "$n_cross"

# The zero-overlap same-name pairs must still be REPORTED, not dropped
# silently -- that warning is how a caller learns the join was refused.
# Select on `.k`, NOT `grep -c`: row 1 is the self-documenting schema row and
# it NAMES this warning code in its `doc`/enum text, so a plain grep counts 2
# and conflates the documentation with the datum.
eq "same_name_zero_overlap warning is emitted" 1 \
   "$(jq -r 'select(.k=="warn" and .code=="same_name_zero_overlap")' "$MODEL" \
      | jq -s 'length')"

# ---------------------------------------------------------------- DAG
jq -r -n '[inputs] as $m
  | ($m|map(select(.k=="node"))|INDEX(.id|tostring)) as $N
  | $m[]|select(.k=="edge")
  | [($N[.l.n|tostring]|.file+"::"+.sheet),
     ($N[.r.n|tostring]|.file+"::"+.sheet), .l.hdr, .r.hdr]|@tsv' \
  "$MODEL" > "$EDGES"
eq "edge table resolves every ordinal to a node" 17 \
   "$(grep -cv '^::' "$EDGES" || true)"

rm -rf "$DAGDIR"
"$PRG/prg-join.sh" dag "$CASE" --edges "$EDGES" --out "$DAGDIR" --escalate \
  > /tmp/join-dag-verify.out 2>&1
V="$DAGDIR/verdict.json"
if [ -s "$V" ]; then
  eq "verified DAG is acyclic" true "$(jq -r '.acyclic' "$V")"
  # `acyclic` alone is NOT enough: a graph that rejected every edge is
  # trivially acyclic.  The escalation ladder ends at rule=pk here, keeping
  # 15 of 17 edges, and the plan's own bench (4.3) treats an empty stage as
  # the real historical bug.  Assert the graph still HAS edges.
  eq "acyclic verdict is not vacuous-by-emptiness" 15 "$(jq -r '.n_edges' "$V")"
  eq "escalated to rule=pk" pk "$(jq -r '.rule' "$V")"
else
  bad "verified DAG is acyclic" "verdict.json" "missing"
fi

# ------------------------------------------------- markdown keeps `.a`
# The render is a VIEW over the same stream, so the address must survive in
# the STREAM (cells-md.jq drops it in the render by design, documented at
# jq/cells-md.jq:10).  Assert both halves: the table renders, and `.a` is
# still there to cite or write back with.
SIDE="$CASE/shipping OT question.xlsx.prg.jsonl"
if [ -f "$SIDE" ]; then
  md=$(jq -s -r -f "$PRG/jq/cells-md.jq" "$SIDE" 2>/dev/null | head -1)
  case "$md" in
    "| EmpID | EMPLOYEE NAME |"*) ok "cell stream renders to markdown" ;;
    *) bad "cell stream renders to markdown" "header row starting | EmpID |" "$md" ;;
  esac
  eq 'the .a address is intact in the stream' "A1" \
     "$(jq -r 'select(.k=="cell" and .a!=null)|.a' "$SIDE" | head -1)"
else
  bad "markdown fixture present" "$SIDE" "missing"
fi

# ------------------------------------- 6.1 pruned edges at folder root
# Built in a /tmp COPY: the corpus is shared and the artifact is a WRITE.
# 863 = contain>=0.9 AND n_shared>=5 on this fixture (plan 261 6.1).
EJ=/tmp/join-dag-edges-case
rm -rf "$EJ"; cp -a "$CASE" "$EJ"; rm -f "$EJ/join.pruned.prg.jsonl"
"$PRG/prg-join.sh" edges "$EJ" > /tmp/join-dag-edges1.jsonl 2>/tmp/join-dag-edges1.err
eq "6.1 pruned edge set persisted at folder root" 863 \
   "$(jq -c 'select(.k==null)' "$EJ/join.pruned.prg.jsonl" 2>/dev/null | wc -l | tr -d ' ')"
eq "6.1 every persisted edge meets contain>=0.9 AND n_shared>=5" 0 \
   "$(jq -c 'select(.k==null and (.contain<0.9 or .n_shared<5))' "$EJ/join.pruned.prg.jsonl" | wc -l | tr -d ' ')"
eq "6.1 artifact is not its own input (6.13)" 0 \
   "$("$PRG/prg-join.sh" schema "$EJ" 2>/dev/null | jq -r .file | grep -c '^join' || true)"

# ------------------------------------- 6.3 staleness via prg-source.sh
"$PRG/prg-join.sh" edges "$EJ" > /dev/null 2>/tmp/join-dag-edges2.err
eq "6.3 fresh artifact is READ BACK, not recomputed" 1 \
   "$(grep -c 'cache HIT' /tmp/join-dag-edges2.err || true)"
# Touch ONE sidecar newer than the artifact by more than PRG_STALE_SLACK.
SC1="$(find "$EJ" -maxdepth 1 -name '*.prg.jsonl' ! -name 'join*' | sort | head -1)"
touch -d "@$(( $(stat -c %Y "$EJ/join.pruned.prg.jsonl") + 3 ))" "$SC1"
"$PRG/prg-join.sh" edges "$EJ" > /dev/null 2>/tmp/join-dag-edges3.err
eq "6.3 touched sidecar -> cache REJECTED and rebuilt" "STALE BUILT" \
   "$(grep -o -E 'STALE|BUILT|HIT' /tmp/join-dag-edges3.err | tr '\n' ' ' | sed 's/ $//')"
rm -f "$SC1"
"$PRG/prg-join.sh" edges "$EJ" > /dev/null 2>/tmp/join-dag-edges4.err
eq "6.3 deleted sidecar -> cache REJECTED (count pinned)" 1 \
   "$(grep -c 'STALE (sidecars' /tmp/join-dag-edges4.err || true)"
eq "6.3 edges reuse prg_is_stale, no forked -nt rule" 0 \
   "$(sed -n '/^edges_fresh()/,/^}/p' "$PRG/prg-join.sh" | grep -c -- ' -nt ' || true)"

echo "----"
echo "checks: $((pass+fail))  pass: $pass  fail: $fail"
[ "$fail" -eq 0 ] || exit 1

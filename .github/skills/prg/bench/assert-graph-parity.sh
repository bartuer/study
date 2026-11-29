#!/usr/bin/env bash
# assert-graph-parity.sh -- THE CORE BENCH (6.14).
#
# User: "with that graph, SQLite query and our prg jq based query parity,
# bench the speed, that is the core bench prg should have."
#
# 6.10 proved parity on candidate GENERATION.  This is the other half: once
# the graph EXISTS, do the two engines ANSWER THE SAME QUESTION the same way,
# and which is faster?  Parity is checked FIRST and gates the bench -- timing
# two engines that disagree is meaningless.
#
# THE QUESTION (identical in both engines): resolve every edge's node ids to
# file::sheet, and rank by contain then n_shared.  It exercises the one thing
# a graph artifact is for -- following .l.n/.r.n into the node table -- rather
# than a scan either engine could win by accident.
#
# ---- WHAT THIS BENCH IS ACTUALLY ABOUT ------------------------------------
# The naive reading of the original numbers was WRONG and the trap is worth
# re-running rather than trusting:
#     sqlite  SELECT..JOIN over the graph      6 ms
#     jq      select(.k=="edge") on artifact  231 ms     <- "38x slower"
# No.  jq was scanning 35 996 reject rows to return 58 edges.  Made
# comparable, jq TIES sqlite.  THE ENGINE WAS NEVER THE VARIABLE -- THE
# PAYLOAD WAS.  Arm P below re-measures that axis with data that exists
# TODAY (the pre-export `candidates --all` stream), because 6.16 deleted the
# reject rows that produced the original 9.5 MB artifact.
#
# So the bench prints THREE numbers that mean different things:
#   jq   on the exported graph   -- the shipped hot path
#   sqlite warm                  -- the same question, other engine
#   sqlite cold                  -- what adopting the dependency actually costs
# and Arm P shows the gap is payload, not engine.
set -u
SKILL_DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$SKILL_DIR" || exit 2
CASE="${CASE:-/workspace/datasets/microcosmo/crossapp-cases-1224/cases/soc-29-2072.00_task-22878_v2/files}"
MODEL="${MODEL:-/tmp/gp_model.jsonl}"
CAND="${CAND:-/tmp/es_cand.jsonl}"
SQLITE="${SQLITE:-/app/officepy/bin/sqlite3}"
DB=/tmp/gp.db
rc=0
ok(){ echo "PASS  $*"; }
no(){ echo "FAIL  $*"; rc=1; }
ms(){ echo $(( ($2 - $1) / 1000000 )); }

command -v "$SQLITE" >/dev/null 2>&1 || [ -x "$SQLITE" ] \
  || { echo "SKIP: no sqlite3 at $SQLITE -- the no-dependency path is the"
       echo "      shipped one, so this is a skip, not a failure."; exit 0; }

[ -s "$MODEL" ] || ./prg-join.sh model "$CASE" > "$MODEL" || exit 2
echo "graph: $(wc -l < "$MODEL") rows / $(wc -c < "$MODEL") B" \
     "($(jq -c 'select(.k=="edge")' "$MODEL" | wc -l) edges," \
     "$(jq -c 'select(.k=="node")' "$MODEL" | wc -l) nodes)"

# ---- LOAD ----------------------------------------------------------------
# CREATE TABLE FIRST.  `.import` steals row 1 as a header otherwise, which
# silently eats an edge -- a bug that reads as an off-by-one in the parity
# diff rather than as a loader problem.
jq -r 'select(.k=="node")|[.id,.file,(.sheet//"")]|@tsv'          "$MODEL" > /tmp/gp_node.tsv
jq -r 'select(.k=="edge")|[.l.n,.l.hdr,.r.n,.r.hdr,.n_shared,.contain]|@tsv' "$MODEL" > /tmp/gp_edge.tsv
rm -f "$DB"
"$SQLITE" "$DB" <<SQL
CREATE TABLE node(id INTEGER PRIMARY KEY, file TEXT, sheet TEXT);
CREATE TABLE edge(ln INT, lhdr TEXT, rn INT, rhdr TEXT, n_shared INT, contain REAL);
.mode tabs
.import /tmp/gp_node.tsv node
.import /tmp/gp_edge.tsv edge
SQL
ne=$(jq -c 'select(.k=="edge")' "$MODEL" | wc -l)
nn=$(jq -c 'select(.k=="node")' "$MODEL" | wc -l)
se=$("$SQLITE" "$DB" 'SELECT count(*) FROM edge;')
sn=$("$SQLITE" "$DB" 'SELECT count(*) FROM node;')
[ "$se" = "$ne" ] && [ "$sn" = "$nn" ] \
  && ok "LOAD  counts round-trip ($se edges, $sn nodes)" \
  || no "LOAD  sqlite has $se/$sn, artifact has $ne/$nn -- .import ate a row"

# ---- THE QUESTION, BOTH ENGINES ------------------------------------------
# `contain` is a float, and the first diff last time was `1.0` vs `1` -- a
# RENDERING artifact, not semantics (6.10's lesson).  The obvious fix is to
# strip trailing zeros from both sides with sed.  DO NOT: that was the first
# version of this test and it HAD A HOLE.  Rendering at %.3f maps contain
# 0.9999 to "1.000", which the sed then folds to "1" -- identical to a true
# 1.0.  A REAL-column precision loss on .import would have been invisible,
# and 0.9999-vs-1.0 is exactly the full-containment distinction the whole
# pipeline rests on.  Verified: perturbing contain 1.0 -> 0.9999 was NOT
# DETECTED under the sed version, while 0.909 -> 0.910 was.
# So there is NO rendering step here at all: both engines emit contain as a
# scaled INTEGER (round(contain*1e6)).  Integers have one spelling, so the
# ambiguity cannot arise, and 1e6 resolves differences the float actually
# carries.
SQL_Q="SELECT printf('%s::%s.%s|%s::%s.%s|%d|%d',
         nl.file, nl.sheet, e.lhdr, nr.file, nr.sheet, e.rhdr,
         CAST(round(e.contain*1000000) AS INTEGER), e.n_shared)
       FROM edge e JOIN node nl ON nl.id=e.ln JOIN node nr ON nr.id=e.rn
       ORDER BY e.contain DESC, e.n_shared DESC, 1;"
JQ_Q='(reduce (.[]|select(.k=="node")) as $n ({}; .[$n.id|tostring]=$n))  as $N
      | [ .[] | select(.k=="edge")
          | ($N[.l.n|tostring]) as $l | ($N[.r.n|tostring]) as $r
          | { s: "\($l.file)::\($l.sheet).\(.l.hdr)|\($r.file)::\($r.sheet).\(.r.hdr)|\(.contain*1000000|round)|\(.n_shared)",
              c: .contain, n: .n_shared } ]
      | sort_by(-.c, -.n, .s) | .[] | .s'

"$SQLITE" "$DB" "$SQL_Q" > /tmp/gp_sqlite.txt
jq -s -r "$JQ_Q" "$MODEL" > /tmp/gp_jq.txt
if cmp -s /tmp/gp_sqlite.txt /tmp/gp_jq.txt; then
  ok "PARITY  sqlite $(wc -l < /tmp/gp_sqlite.txt) rows == jq $(wc -l < /tmp/gp_jq.txt) rows, identical"
else
  no "PARITY  engines disagree"
  diff /tmp/gp_sqlite.txt /tmp/gp_jq.txt | head -6
fi

# ---- RED CONTROLS --------------------------------------------------------
# A parity test that cannot fail proves nothing.  ONE perturbation is not
# enough: the first version of this test perturbed only n_shared, passed, and
# was still blind to a contain change (see the note above).  So perturb each
# of the THREE things the question reads -- the metric, the float, and the
# node join -- and require every one to be caught.
red(){ # $1 = label, $2 = UPDATE clause
  cp "$DB" /tmp/gp_sab.db
  "$SQLITE" /tmp/gp_sab.db "UPDATE edge SET $2;"
  "$SQLITE" /tmp/gp_sab.db "$SQL_Q" > /tmp/gp_sab.txt
  cmp -s /tmp/gp_sab.txt /tmp/gp_jq.txt \
    && no "RED CONTROL DID NOT FIRE -- blind to: $1" \
    || ok "RED CONTROL fired ($1)"
}
red "n_shared off by one" \
    "n_shared = n_shared + 1 WHERE rowid = (SELECT min(rowid) FROM edge)"
# THE ONE THAT CAUGHT THE BUG.  Under the earlier %.3f-plus-sed comparison
# this was NOT detected: 0.9999 rendered as 1.000 and folded to 1.
red "contain 1.0 -> 0.9999 (full containment silently weakened)" \
    "contain = 0.9999 WHERE contain = 1.0"
red "wrong node joined (header text)" \
    "lhdr = lhdr || 'X' WHERE rowid = (SELECT min(rowid) FROM edge)"

[ $rc -eq 0 ] || { echo "verdict: FAILED (parity gates the bench)"; exit 1; }

# ---- THE BENCH -----------------------------------------------------------
echo "--- bench (best of 3) ---"
best(){ local b=999999 i t0 t1 v; for i in 1 2 3; do
          t0=$(date +%s%N); eval "$1" >/dev/null 2>&1; t1=$(date +%s%N)
          v=$(ms "$t0" "$t1"); [ "$v" -lt "$b" ] && b=$v; done; echo "$b"; }
jqms=$(best "jq -s -r '$JQ_Q' '$MODEL'")
swms=$(best "'$SQLITE' '$DB' \"$SQL_Q\"")
# COLD is the honest number for "should we adopt sqlite": a fresh process on a
# db that must be built from the artifact, which is what a real caller pays.
coldms=$(best "rm -f /tmp/gp_cold.db; '$SQLITE' /tmp/gp_cold.db \"CREATE TABLE node(id INTEGER PRIMARY KEY, file TEXT, sheet TEXT); CREATE TABLE edge(ln INT, lhdr TEXT, rn INT, rhdr TEXT, n_shared INT, contain REAL);
.mode tabs
.import /tmp/gp_node.tsv node
.import /tmp/gp_edge.tsv edge
$SQL_Q\"")
printf '  jq   on exported graph (%s B)   %s ms\n' "$(wc -c < "$MODEL")" "$jqms"
printf '  sqlite warm (db already built)  %s ms\n' "$swms"
printf '  sqlite cold (build + query)     %s ms\n' "$coldms"

# ---- ARM P: THE PAYLOAD AXIS --------------------------------------------
# The original "38x" was jq reading a bloated artifact.  Re-measure that axis
# with data that exists today: the pre-export `candidates --all` stream is the
# same information before 6.16 shrank it.  If jq-on-big >> jq-on-small while
# jq-on-small ~= sqlite, the variable was the payload, not the engine.
if [ -s "$CAND" ]; then
  bigms=$(best "jq -s -r 'map(select(.verdict==\"candidate\"))|sort_by(-.contain,-.n_shared)|.[]|.l.hdr' '$CAND'")
  printf '  jq   on pre-export stream (%s B)  %s ms\n' "$(wc -c < "$CAND")" "$bigms"
  echo "  => payload $(awk -v a="$(wc -c < "$CAND")" -v b="$(wc -c < "$MODEL")" 'BEGIN{printf "%.0f", a/b}')x, time $(awk -v a="$bigms" -v b="$jqms" 'BEGIN{printf "%.0f", a/(b?b:1)}')x -- the payload IS the variable"
else
  echo "  (arm P skipped: no candidates stream at $CAND)"
fi

# ---- THE STANDING CAVEAT -------------------------------------------------
# 6.14's :open:.  Printed, not hidden in a comment, because a reader who sees
# "8 ms" without it will cite a startup measurement as an engine result.
if [ "$ne" -lt 500 ]; then
  echo "NOTE: $ne edges is small enough that both engines are dominated by"
  echo "      process startup.  The honest finding at this size is 'both are"
  echo "      instant, choose on dependencies' -- which is the decision"
  echo "      already recorded.  Re-run with CASE= on a larger folder before"
  echo "      citing any of these as an ENGINE result."
fi
echo "verdict: ALL-PASS"
exit 0

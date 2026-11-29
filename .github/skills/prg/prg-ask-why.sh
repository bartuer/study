#!/usr/bin/env bash
# prg-ask-why.sh RUN_DIR... -- classify a non-PASS prg-ask run (plan 70 Phase T1).
# Model-free.  Reads ONLY what R kept (never re-runs the case):
#   RUN_DIR/answer.json      prg-ask's answer (sql[], cells[])
#   RUN_DIR/grade.l2.json    the grade (verdict, recall, hit[], miss[] with fid)
#   RUN_DIR/../../jgold.json the case's join gold (per fid: tables[], files[], sql)
# and prints one JSON line per RUN_DIR:
#   {case, q, run, verdict, recall, class, gold_tbl[], picked_tbl[], joined_tbl[], evidence}
#
# The 4 classes (first match wins, in this order):
#   grader-suspect  the grade, not prg, is doubtful: the gold cites an ID of the
#                   same shape as the one the question names but a DIFFERENT value
#                   (wrong-gold; evidence says whether prg is also short), or every gold value is in
#                   prg's cells and the verdict is still FAIL (wrong-verdict).
#   pick-miss       no gold table is in sql[].table (prg read the wrong tables).
#   join-miss       >= 1 gold table picked, but no single SQL JOINs every gold
#                   table: the join partner (a table in another file) is absent
#                   or read alone.  70/T measured this as the iter1 root cause.
#   filter-miss     every gold table picked (and joined), recall still < 1:
#                   right table, wrong WHERE / wrong columns.
# A PASS run prints class "pass" so a glob over every run dir stays one line each.
set -euo pipefail
[ $# -ge 1 ] || { echo "usage: prg-ask-why.sh RUN_DIR..." >&2; exit 2; }
for R in "$@"; do
  R="${R%/}"
  [ -f "$R/answer.json" ] && [ -f "$R/grade.l2.json" ] || { echo "prg-ask-why: $R: no answer.json/grade.l2.json" >&2; exit 3; }
  CASE_DIR="$(cd "$R/../.." && pwd)"
  JG="$CASE_DIR/jgold.json"; [ -f "$JG" ] || JG=/dev/null
  QF="$CASE_DIR/questions.jsonl"
  QID="$(jq -r '.qid' "$R/grade.l2.json")"
  QTEXT="$( { [ -f "$QF" ] && jq -r --arg q "$QID" 'select(.qid==$q)|.query' "$QF"; } | head -1)"
  [ -n "$QTEXT" ] || QTEXT="$(jq -r '.intent.text // ""' "$R/answer.json")"
  jq -nc --arg run "$R" --arg case "$(basename "$CASE_DIR")" --arg qtext "$QTEXT" \
     --slurpfile a <(python3 "$(dirname "$0")/answer-cells.py" "$R/answer.json") --slurpfile g "$R/grade.l2.json" --slurpfile j <(cat "$JG" 2>/dev/null || echo '[]') '
    def ids: [scan("\\b[0-9]{5,}\\b|\\b[A-Za-z0-9]*[0-9][A-Za-z0-9]*(?:[-/][A-Za-z0-9]+)+\\b")]|unique;
    def norm: tostring|gsub("^\\s+|\\s+$";"")|ascii_downcase;
    $a[0] as $a | $g[0] as $g | ($j[0] // []) as $j
    | ([($g.hit // [])[], ($g.miss // [])[]]|map(.fid)|unique) as $fids
    | ([$j[]?|select(.qid as $x|$fids|index($x))]) as $gold
    | ([$gold[].tables[]?]|unique) as $gt
    | ([$a.sql[]?|.table, (.join_tbl // [] | if type=="string" then [.] else . end)[]]|unique) as $pt
    | ([$a.sql[]?|select(.sql|test("\\bJOIN\\b";"i"))|.sql]) as $joins
    | ([$a.cells[]?|.v|norm]|unique) as $cv
    | ([($g.hit // [])[], ($g.miss // [])[]]|map(.addr.v|norm)|unique) as $gv
    | ($qtext|ids) as $qids
    | ([$qids[]|select(test("^[0-9]{5,}$"))|length]|unique) as $qlen
    | ([$gv[]|select(test("^[0-9]{5,}$"))|select(length as $l|$qlen|index($l))|select(. as $v|$qids|index($v)|not)]) as $gextra
    | ([$qids[]|ascii_downcase|select(. as $v|$cv|index($v))]) as $qin
    | ([$gt[]|select(. as $t|$pt|index($t))]) as $have
    | ($gt|length > 1 and any($joins[]; . as $s|all($gt[]; . as $t|$s|contains($t)))) as $joined
    | (if $g.verdict == "PASS" then {class:"pass", evidence:"verdict PASS"}
       elif ($gextra|length) > 0 then
         {class:"grader-suspect", sub:"wrong-gold",
          evidence:"question names \($qids|join(",")); gold cites \($gextra|join(",")) (same shape, not named)\(if ($qin|length) > 0 then "; prg cells hold the named ID" else "; prg cells lack the named ID too (also \(if ([$gt[]|select(. as $t|$pt|index($t))]|length) == 0 then "pick-miss" else "join-miss" end))" end)"}
       elif ($gv|length) > 0 and all($gv[]; . as $v|$cv|index($v)) then
         {class:"grader-suspect", sub:"wrong-verdict", evidence:"all \($gv|length) gold values are in prg cells, verdict \($g.verdict)"}
       elif ($gt|length) > 0 and ($have|length) == 0 then
         {class:"pick-miss", evidence:"gold \($gt|join(",")) not in sql[].table; picked \($pt|join(","))"}
       elif ($gt|length) > 1 and ($joined|not) then
         {class:"join-miss", evidence:"picked \($have|join(",")) of gold \($gt|join(",")); \($joins|length) JOIN sql, none joins every gold table"}
       elif ($gt|length) == 0 then
         {class:"pick-miss", evidence:"no gold tables for fids \($fids|join(",")) in \($run)/../../jgold.json"}
       else {class:"filter-miss", evidence:"all gold tables picked\(if $joined then " and joined" else "" end), recall \($g.recall); first miss \(($g.miss // [])[0].addr|tostring)"} end) as $c
    | {case:$case, q:$g.qid, run:$run, verdict:$g.verdict, recall:$g.recall} + $c
      + {gold_tbl:$gt, picked_tbl:$pt, joined:$joined, fids:$fids}'
done

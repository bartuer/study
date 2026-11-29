#!/usr/bin/env bash
# tax2.sh -- plan 75 Y1d: failure taxonomy v2 of one iter, collected across the fleet. Model-free.
# usage: tax2.sh ITER [--boxes "c00 c01 .."] [--out FILE.jsonl]
#   Each box: for every non-PASS row in <ITER>/shard.*/progress.jsonl found locally, run
#   prg/prg-ask-why.sh on the latest run dir (no re-run) -> one row:
#     {iter,shard,box,case,q,verdict,recall,why_grade,class,sub,rule,gap,gold_tbl,picked_tbl,joined_tbl,arm}
#   v2 refinement (on top of the 70/T1 classes, same as triage.sh l.50):
#     rule = first word of grade-l2 why (single-source|unrelated|miss|cancelled|prg-ask..)
#     grader-suspect/wrong-verdict + rule unrelated     -> pick-miss/over-pick
#     grader-suspect/wrong-verdict + rule single-source -> join-miss/single-source
#     verdict ERROR -> class error, sub = rule
#     gap (join/pick rows): family-absent = an unpicked gold table shares no 18-char file stem
#       with any picked table (prg never looked at that file); sibling-picked = it picked a
#       sibling sheet/version of the same file but not the gold one.
#   Prints the class table; rows go to --out (default /tmp/tax2.<ITER>.jsonl).
set -u
IT=${1:?usage: tax2.sh ITER}; shift
BOXES="c00 c01 c02 c03 c04 c05 c07 c08 c17 c09 c10 c11 c12 c13 c14 cj00 cj01 cj02 cj03 cj04 cj05 cj06 cj07 cj08 cj09 cj10 cj11"
OUT=/tmp/tax2.$IT.jsonl
while [ $# -gt 0 ]; do case $1 in --boxes) BOXES=$2; shift 2;; --out) OUT=$2; shift 2;; *) shift;; esac; done
AE=${ASKBENCH_EVAL:-/workspace/askbench-eval}
REMOTE=$(cat <<'EOF'
IT=$1; AE=$2; W=$(ls -d /workspace/wt-iter2 2>/dev/null || echo /workspace/cluster)
for P in $AE/$IT/shard.*/progress.jsonl; do [ -f "$P" ] || continue; S=${P%/progress.jsonl}; i=${S##*.}
 jq -r 'select(.event=="question" and .verdict!="PASS")|"\(.case)/\(.qid)"' "$P" | sort -u |
 while read -r r; do d=$(ls -d "$S/$r"/run.* 2>/dev/null | tail -1); [ -n "$d" ] || continue
  w=$(bash "$W/.github/skills/prg/prg-ask-why.sh" "$d" 2>/dev/null | head -1); [ -n "$w" ] || w='{"class":"why-failed"}'
  jq -c --argjson w "$w" --arg it "$IT" --arg s "$i" --arg box "$(hostname -s)" --slurpfile a <(cat "$d/arm.json" 2>/dev/null || echo '{}') \
   '{iter:$it,shard:($s|tonumber),box:$box,case:.id,q:.qid,verdict,recall,why_grade:(.why|tostring),
     class:$w.class,sub:($w.sub//null),gold_tbl:($w.gold_tbl//[]),picked_tbl:($w.picked_tbl//[]),
     joined_tbl:($w.joined_tbl//[]),arm:($a[0]|{rc,calls,wall_s})}' "$d/grade.l2.json" 2>/dev/null
 done; done
EOF
)
: > "$OUT.raw"
for b in $BOXES; do timeout 900 ssh -o BatchMode=yes -o ConnectTimeout=5 "${b}wsl" "bash -s $IT $AE" <<<"$REMOTE" 2>/dev/null >> "$OUT.raw.$b" & done; wait
cat "$OUT".raw.* > "$OUT.raw" 2>/dev/null; rm -f "$OUT".raw.*
jq -c '
 (.why_grade|capture("^(?<h>[a-z-]+)")?.h // "other") as $r | .rule=$r
 | if .class=="grader-suspect" and .sub=="wrong-verdict" and $r=="unrelated" then .class="pick-miss"|.sub="over-pick"
   elif .class=="grader-suspect" and .sub=="wrong-verdict" and $r=="single-source" then .class="join-miss"|.sub="single-source" else . end
 | if .verdict=="ERROR" then .class="error"|.sub=$r else . end
 | . as $o | .gap=( [ (.gold_tbl - .picked_tbl)[] | sub("_(xlsx|xls|csv|pdf|docx|pptx|txt)_.*$";"")|.[0:18] as $st
     | if any($o.picked_tbl[]; startswith($st)) then "sibling-picked" else "family-absent" end ]
     | if length==0 then "all-gold-picked" elif index("family-absent") then "family-absent" else "sibling-picked" end)
' "$OUT.raw" | sort -u > "$OUT"; rm -f "$OUT.raw"
echo "tax2 $IT rows=$(wc -l < "$OUT") boxes=$(jq -r .box "$OUT" | sort -u | wc -l) out=$OUT"
jq -r '[.class,(.sub//"-"),.gap]|@tsv' "$OUT" | sort | uniq -c | sort -rn

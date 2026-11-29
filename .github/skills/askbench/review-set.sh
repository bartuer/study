#!/usr/bin/env bash
# review-set.sh N -- plan 73 K.1: a human review set of N challenge cases.
#   Cases (default list below, override with REVIEW_CASES=file of case dirs): the
#   two forced cases (t15595cv-20e52b7f pdf<->xlsx, t22878v2 csv<->xlsx clinic
#   norm-join) + others from different SOCs, first N.  Runs into a scratch
#   ASKBENCH_OUT (git-tracked out/ is untouched):
#     H join-mine -> I join-gold (lserver, cached via out/jgold-cache) ->
#     J ask-pick --challenge -> emit
#   then per question: prg-ask -> grade-l2 -> show.sh.
# Output: $REVIEW_DIR (default /workspace/askbench-review/iter1)/<id>/
#   questions.jsonl  joins.jsonl  jgold.json  suite.json
#   jgold/<fid>.sql + <fid>.rows.json   (each jgold SQL re-executed via bin2md --query)
#   <qid>/{answer.json,grade.l2.json,show.txt}
# stdout: one line per question `id qid class score files l2`.  Exit 0 when N dirs exist.
#
# review-set.sh --from-ledger ITER N -- plan 74 G1: pick the N cases covering the most-failing
#   classes of an eval ledger ($ASKBENCH_EVAL/ITER/ledger.jsonl, or ITER = a ledger file).
#   Classes (.why of non-PASS rows) are ranked by row count; cases are taken round-robin over
#   that ranking, each the not-yet-taken case with the most rows of that class (ties: most
#   non-PASS rows, then id).  Classes come from $ASKBENCH_EVAL/sets/ITER.tax2.jsonl .class when it
#   exists (REVIEW_TAX overrides), else ledger .why.  Default REVIEW_DIR = /workspace/askbench-review/iter<k+1> (the
#   ring for the NEXT iteration); $REVIEW_DIR/review.tsv = case class n_class n_fail.
#   REVIEW_RSYNC=host:dir (e.g. c12:/workspace/askbench-review/) rsyncs the result there.
set -uo pipefail
export LC_ALL=C
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
C=${ASKBENCH_CASES:-/workspace/datasets/microcosmo/crossapp-cases-1224/cases}
S=$(mktemp -d /tmp/review-set.XXXXXX)
if [ "${1:-}" = --from-ledger ]; then
  IT=${2:?usage: review-set.sh --from-ledger ITER N}; N=${3:?usage: review-set.sh --from-ledger ITER N}
  L=$IT; [ -f "$L" ] || L=${ASKBENCH_EVAL:-/workspace/askbench-eval}/$IT/ledger.jsonl
  [ -s "$L" ] || { echo "review-set: no ledger $L" >&2; exit 2; }
  k=$(sed -nE 's/^.*iter([0-9]+).*$/\1/p' <<<"$IT"); R=${REVIEW_DIR:-/workspace/askbench-review/iter$(( ${k:-0} + 1 ))}
  # ledger .why is "untriaged" for every non-PASS row (iter2: 1002/1002), which ranks cases
  # alphabetically; the tax2 classes (sets/ITER.tax2.jsonl, tax2.sh) are the real ones -- prefer them.
  T=${REVIEW_TAX:-${ASKBENCH_EVAL:-/workspace/askbench-eval}/sets/$(basename "$IT").tax2.jsonl}
  if [ -s "$T" ]; then echo "[review] classes from $T" >&2
    jq -r 'select(.verdict!="PASS" and .class!=null) | [.case,.class] | @tsv' "$T"
  else jq -r 'select(.verdict!="PASS" and .why!=null and .why!="pass") | [.case,.why] | @tsv' "$L"; fi | awk -F'\t' -v N="$N" '
    { n[$2]++; m[$1 FS $2]++; f[$1]++ }
    END { nc=0; for (c in n) cl[++nc]=c
      for (i=1;i<=nc;i++) for (j=i+1;j<=nc;j++) if (n[cl[j]]>n[cl[i]] || (n[cl[j]]==n[cl[i]] && cl[j]<cl[i])) { t=cl[i]; cl[i]=cl[j]; cl[j]=t }
      got=0; while (got<N) { add=0
        for (i=1;i<=nc && got<N;i++) { c=cl[i]; best=""
          for (k in m) { split(k,a,FS); if (a[2]!=c || (a[1] in took)) continue
            if (best=="" || m[k]>m[best FS c] || (m[k]==m[best FS c] && (f[a[1]]>f[best] || (f[a[1]]==f[best] && a[1]<best)))) best=a[1] }
          if (best!="") { took[best]=1; got++; add++; print best "\t" c "\t" m[best FS c] "\t" f[best] } }
        if (!add) break } }' > "$S/review.tsv"
  AB_CASES=$C; . "$HERE/lib.sh"
  # ledger ids drop the cv hash (t1001cv); resolve exact first, else the unique id-prefix match
  cut -f1 "$S/review.tsv" | while read -r id; do x=$(ab_case "$id"); [ -n "$x" ] && { echo "$x"; continue; }
    t=$(sed -E 's/^t([0-9]+).*/\1/' <<<"$id"); for d in "$C"/*_task-"$t"_*; do
      case "$(ab_id "$(basename "$d")")" in "$id"*) echo "$d";; esac; done | awk '{l=$0} END{if(NR==1)print l}' ; done > "$S/review.cases"
  [ "$(grep -c . "$S/review.cases")" -eq "$N" ] || { echo "review-set: $(grep -c . "$S/review.cases")/$N cases resolved" >&2; cat "$S/review.tsv" >&2; exit 1; }
  REVIEW_CASES=$S/review.cases; rm -rf "$R"
else
  N=${1:?usage: review-set.sh N | --from-ledger ITER N}
  R=${REVIEW_DIR:-/workspace/askbench-review/iter1}
fi
for f in cases.tsv utter.tsv traps.txt gold cases.by-id qcache jgold-cache; do
  [ -e "$HERE/out/$f" ] && ln -s "$HERE/out/$f" "$S/$f"; done
export ASKBENCH_OUT=$S ASKBENCH_RUN=$S/run AB_RUN=$S/run PRG_ASK_NO_MODEL=${PRG_ASK_NO_MODEL:-1}
. "$HERE/lib.sh"
if [ -n "${REVIEW_CASES:-}" ]; then sed "s#^#$C/#;s#^$C//#/#" "$REVIEW_CASES"; else printf "$C/%s\n" \
  soc-11-9121.01_task-15595_cv-20e52b7f soc-29-2072.00_task-22878_v2 \
  soc-11-9121.02_task-15619_v1 soc-17-2112.01_task-16378_v1 soc-13-1023.00_task-1145_v2; fi \
  | head -n "$N" > "$S/cases.txt"
echo "[review] H join-mine" >&2;  xargs -a "$S/cases.txt" bash "$HERE/join-mine.sh" >&2
echo "[review] I join-gold" >&2;  xargs -a "$S/cases.txt" bash "$HERE/join-gold.sh" 2>&1 | grep -v ' j[0-9]' >&2
echo "[review] J ask-pick" >&2;   bash "$HERE/ask-pick.sh" --challenge --jgold "$S/jgold" --cases "$S/cases.txt" 2>&1 | tail -1 >&2
echo "[review] emit" >&2;        bash "$HERE/emit.sh" --questions "$S/questions.jsonl" --out "$S/suite.json" 2>&1 | tail -1 >&2
mkdir -p "$R" "$S/run"
while read -r cd; do
  hid=$(sed -E 's/.*_task-([0-9]+)_(.*)$/t\1\2/' <<<"$cd")   # H/I ids keep the ver dash
  jid=$(ab_id "$cd")                                           # J/emit ids strip it
  d="$R/$hid"; rm -rf "$d"; mkdir -p "$d/jgold"
  # provenance paths must name the delivered copies, not the scratch $S (deleted after the run)
  jq -c --arg i "$jid" --arg g "$d/jgold.json" 'select(.id==$i) | if .join then .join.jgold=$g else . end' "$S/questions.jsonl" > "$d/questions.jsonl"
  jq --arg i "$jid" --arg g "$d/jgold.json" --arg q "$d/questions.jsonl" '.tests|=map(select(.id|startswith($i+"."))
     | .properties.metadata.askbench |= ((if .gold_file then .gold_file=$g else . end)
       | (if .join then .join.jgold=$g else . end) | (if .questions_src then .questions_src=$q else . end)))' "$S/suite.json" > "$d/suite.json"
  cp "$S/joins/$hid.jsonl" "$d/joins.jsonl" 2>/dev/null
  cp "$S/jgold/$hid.json" "$d/jgold.json" 2>/dev/null || cp "$S/jgold/$jid.json" "$d/jgold.json" 2>/dev/null
  db=$(ls "$cd"/files/*.prg.db 2>/dev/null | head -1)
  [ -s "$d/jgold.json" ] && jq -c '.[]' "$d/jgold.json" | while IFS= read -r g; do
    q=$(jq -r .qid <<<"$g"); jq -r .sql <<<"$g" > "$d/jgold/$q.sql"
    [ -n "$db" ] && bin2md --query "$db" "$(cat "$d/jgold/$q.sql")" > "$d/jgold/$q.rows.json" 2>&1
  done
  while IFS= read -r row; do
    qid=$(jq -r .qid <<<"$row"); qd="$d/$qid"; mkdir -p "$qd"
    bash "$HERE/../prg/prg-ask.sh" "$cd/files" "$(jq -r .query <<<"$row")" > "$qd/answer.json" 2> "$qd/prg-ask.err"
    [ -s "$qd/answer.json" ] || echo '{"cells":[],"sql":[]}' > "$qd/answer.json"
    bash "$HERE/grade-l2.sh" "$qd/answer.json" "$jid" "$qid" > "$qd/grade.l2.json" 2> "$qd/l2.err"
    bash "$HERE/show.sh" "$jid.$qid" 12 2>&1 | sed "s#run=$S/run/[^ ]*#run=$qd#" > "$qd/show.txt"
    echo "$hid $qid $(jq -r '"\(.join.class) \(.join.score) \(.join.files|join("|"))"' <<<"$row") l2=$(jq -r '.verdict // "?"' "$qd/grade.l2.json" 2>/dev/null)"
  done < "$d/questions.jsonl"
done < "$S/cases.txt"
[ -s "$S/review.tsv" ] && cp "$S/review.tsv" "$R/review.tsv"
[ -n "${REVIEW_RSYNC:-}" ] && rsync -a "$R" "$REVIEW_RSYNC" >&2
[ "$(ls -d "$R"/*/ | wc -l)" -ge "$N" ]

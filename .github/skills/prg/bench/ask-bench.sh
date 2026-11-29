#!/usr/bin/env bash
# ask-bench.sh -- plan 70 Phase Z (arm: host, direct bash).  End-to-end bench of
# prg-ask.sh (folder + question -> ONE JSON with addressed cells) over microcosmo.
#
# CASES (deterministic, no hand curation):
#   * the 10 bench/sim-cases/*.json  (question = .query)
#   * N-10 more crossapp-cases-1224 cases with >= 1 .xlsx in files/, not a
#     sim-case, ordered by cksum(case id) (stable pseudo-random), first N-10
#     (question = first prose paragraph of requirement.md)
# PER CASE: PRG_ASK_NO_MODEL=1 prg-ask.sh files/ "$Q" (keyword intent: no model
# call, so the number is the bin2md path and is reproducible; set
# ASK_BENCH_MODEL=1 to include the model -- measured ~2.5 s per call).
# ORACLE (Z2, sim-cases only): .expected.sql runs through `bin2md --query` on
# the artifacts_dir prg-ask itself built; the (row,a,key,agg,n) rows, numbers
# normalised exactly as assert-native-vs-oracle.sh (round 1e-9, -0 -> 0),
# must equal .expected.gold.  gold_hit = gold key addresses that also occur in
# prg-ask's own cells (informative, not gated: keyword intent picks tables, the
# aggregate JOIN is the model's job).
#
# Y2 (plan 70): trunc = sql[] entries with .truncated (rows_total > rows_returned on
# an UNFILTERED select; an ID filter (sql[].filter) narrows on purpose) (a cut is a
# wrong answer); replay = assert-ask-replay.sh on the answer's ask_dir (its NN.sql
# re-run gives byte-identical cells); uncovered = ledger nulls listed in the
# answer; raw_dir = token_stream rows from arm DIR (files bin2md did not parse).
# TSV (stdout): case srcs corpus_ms sql_ms total_ms json_valid cells addressed oracle gold_hit trunc replay uncovered raw_dir
# exit 0 only on: all json_valid, addressed>0 on every xlsx case, every sim-case
# oracle PASS, every sim-case gold_hit full, trunc 0 and replay PASS on every
# case, p50 total_ms < 3000.
# PROMOTED (plan 74 F): + every line of bench/promoted.jsonl (askbench/promote.sh: one
# fixed eval failure per class, self-contained question + jgold).  Each runs prg-ask on
# the case's files/ and is graded by askbench/grade-l2.sh against its jgold in a scratch
# ASKBENCH_OUT; oracle = that verdict, gold_hit = recall.  Ring cap: N + promoted <= 40.
# WALL (74 F2): the bench prints wall_s; > 120 s FAILs.  Last line:
#   PASS|FAILED: n wall_s=.. bench=<n>/40 promoted=.. oracle=.. trunc=.. replay=..
# usage: ask-bench.sh [N=20] | ask-bench.sh --ring [N]  (print the case list, run nothing)
# env: XCASES, BIN2MD, ASK_BENCH_TSV (copy of TSV), PROMOTED (default bench/promoted.jsonl)
set -uo pipefail
export LC_ALL=C
RING_ONLY=0; [ "${1:-}" = --ring ] && { RING_ONLY=1; shift; }
N="${1:-20}"
RING_MAX=40; WALL_MAX=120; SECONDS=0
HERE="$(cd "$(dirname "$0")/.." && pwd)"
X="${XCASES:-/workspace/datasets/microcosmo/crossapp-cases-1224}"
B="${BIN2MD:-bin2md}"
ASK="$HERE/prg-ask.sh"; SCH="$HERE/schema/answer.schema.json"
PROM="${PROMOTED:-$HERE/bench/promoted.jsonl}"
[ $RING_ONLY = 1 ] || for d in jq python3 "$B"; do command -v "$d" >/dev/null || { echo "missing $d" >&2; exit 2; }; done
[ -x "$ASK" ] || [ -f "$ASK" ] || { echo "no $ASK" >&2; exit 2; }
[ "${ASK_BENCH_MODEL:-0}" = 1 ] || export PRG_ASK_NO_MODEL=1
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT

# --- case list: id <TAB> dir <TAB> simjson|-
for f in "$HERE"/bench/sim-cases/*.json; do
  printf '%s\t%s\t%s\n' "$(jq -r .id "$f")" "$(jq -r .corpus_dir "$f")" "$f"
done > "$T/cases.tsv"
nsim=$(wc -l < "$T/cases.tsv")
need=$(( N - nsim )); [ "$need" -lt 0 ] && need=0
if [ "$need" -gt 0 ]; then
  for c in "$X"/cases/*/; do
    id=$(basename "$c")
    grep -q "^$id	" "$T/cases.tsv" && continue
    compgen -G "$c/files/*.xlsx" >/dev/null || continue
    [ -f "$c/requirement.md" ] || continue
    printf '%s\t%s\n' "$(printf %s "$id" | cksum | cut -d' ' -f1)" "$id"
  done | sort -n | head -n "$need" | while IFS=$'\t' read -r _ id; do
    printf '%s\t%s\t-\n' "$id" "$X/cases/$id"
  done >> "$T/cases.tsv"
fi
# promoted questions: <id>.<q> <TAB> case dir <TAB> promo:<line>
# the grader is cluster askbench/; a prg mirror without it (bin2md fork) skips the promoted set
np=0; [ -s "$PROM" ] && np=$(grep -c . "$PROM")
GL2="$HERE/../askbench/grade-l2.sh"
[ "$np" -gt 0 ] && [ ! -f "$GL2" ] && [ $RING_ONLY = 0 ] && { echo "ask-bench: no $GL2 here: $np promoted skipped" >&2; np=0; }
for i in $(seq 1 "$np"); do
  jq -r --arg x "$X" '"\(.id).\(.q)\t\($x)/cases/\(.case)\t"' <(sed -n "${i}p" "$PROM") | tr -d '\n'
  echo "promo:$i"
done >> "$T/cases.tsv"
[ $RING_ONLY = 1 ] && { cat "$T/cases.tsv"; exit 0; }

NORM='(if type=="string" and test("^[0-9]{4}-[0-9]{2}-[0-9]{2}( [0-9]{2}:[0-9]{2}:[0-9]{2})?$") then (sub(" ";"T")|if test("T") then . else .+"T00:00:00" end|.+"Z"|fromdateiso8601) else (tonumber? // .) end)|if type=="number" then ((.*1e9|round)/1e9)+0 else . end'

printf 'case\tsrcs\tcorpus_ms\tsql_ms\ttotal_ms\tjson_valid\tcells\taddressed\toracle\tgold_hit\ttrunc\treplay\tuncovered\traw_dir\n' > "$T/out.tsv"
bad=0
while IFS=$'\t' read -r id cdir sim; do
  src="$cdir"; [ -d "$cdir/files" ] && src="$cdir/files"
  srcs=$(find "$src" -maxdepth 1 -type f ! -name '*.prg.*' | wc -l)
  case $sim in promo:*) P=$(sed -n "${sim#promo:}p" "$PROM"); Q=$(jq -r .query <<<"$P");;
  -) ;; *) Q=$(jq -r .query "$sim");; esac
  if [ "$sim" != - ]; then :
  else  # first prose paragraph: skip headings / blanks, join lines to the next blank
    Q=$(awk '/^#/||/^[[:space:]]*$/{ if (p) exit; next } { p=p (p?" ":"") $0 } END{print p}' "$cdir/requirement.md")
  fi
  J="$T/$id.json"
  PRG_ASK_CELLS=flat "$ASK" "$src" "$Q" > "$J" 2> "$T/$id.err"; rc=$?
  if [ $rc -eq 0 ] && python3 -m jsonschema -i "$J" "$SCH" >/dev/null 2>&1; then jv=1; else jv=0; fi
  read -r cms sms tms cells addr < <(jq -r '[.timing_ms.corpus,.timing_ms.sql,.timing_ms.total,(.cells|length),([.cells[]|select(.a)]|length)]|@tsv' "$J" 2>/dev/null || echo "- - - 0 0")
  orc=-; hit=-
  if [[ $sim == promo:* ]]; then  # 74 F: grade-l2 against the promoted jgold
    S="$T/$id.ab"; mkdir -p "$S/run"
    jq '.gold' <<<"$P" > "$S/jgold.json"
    jq -c --arg g "$S/jgold.json" '{id, qid:.q, query, fids, challenge:true, join:(.join + {jgold:$g})}' <<<"$P" > "$S/questions.jsonl"
    ASKBENCH_OUT=$S ASKBENCH_RUN=$S/run bash "$GL2" "$J" "$(jq -r .id <<<"$P")" "$(jq -r .q <<<"$P")" > "$S/grade.json" 2> "$S/grade.err"
    orc=$(jq -r '.verdict // "FAIL"' "$S/grade.json" 2>/dev/null); orc=${orc:-FAIL}
    hit=$(jq -r '"\(.hit|length)/\((.hit|length)+(.miss|length))"' "$S/grade.json" 2>/dev/null || echo "?")
  elif [ "$sim" != - ]; then
    A=$(jq -r .artifacts_dir "$J" 2>/dev/null)
    "$B" --query "$A/case.prg.db" "$(jq -r .expected.sql "$sim")" </dev/null > "$T/$id.q" 2>/dev/null
    jq -sc "map(select(.r>1))|group_by(.r)|map({row:(.[]|select(.c==1)|.v|$NORM), a:(.[]|select(.c==2)|.a), key:(.[]|select(.c==2)|.v|$NORM), agg:(.[]|select(.c==3)|.v|$NORM), n:(.[]|select(.c==4)|.v|$NORM)})|map(select(.a and .agg != null))|map([.row,.a,.key,.agg,.n]|tojson)|sort" "$T/$id.q" > "$T/$id.nat" 2>/dev/null
    jq -c "[.expected.gold[]|[(.row|$NORM),.a,(.key|$NORM),(.agg|$NORM),(.n|$NORM)]|tojson]|sort" "$sim" > "$T/$id.gold"
    if [ -s "$T/$id.nat" ] && [ "$(jq length "$T/$id.gold")" -gt 0 ] && cmp -s "$T/$id.nat" "$T/$id.gold"; then orc=PASS; else orc=FAIL; fi
    hit=$(jq -r --slurpfile c "$J" '[.expected.gold[].a] as $g | ([$c[0].cells[]|select(.file==$ARGS.named.f)|.a]|unique) as $h | "\([$g[]|select(. as $x|$h|index($x))]|length)/\($g|length)"' --arg f "$(jq -r .expected.file "$sim")" "$sim" 2>/dev/null || echo "?")
  fi
  read -r trunc unc rawd < <(jq -r '[([.sql[]|select(if has("truncated") then .truncated else .rows_total > .rows_returned end)]|length), (.uncovered|length), ([.token_stream[]|select(.arm=="DIR")]|length)]|@tsv' "$J" 2>/dev/null || echo "? ? ?")
  rp=FAIL; AD=$(jq -r '.ask_dir // empty' "$J" 2>/dev/null)
  [ -n "$AD" ] && bash "$HERE/bench/assert-ask-replay.sh" "$AD" > "$T/$id.replay" 2>&1 && rp=PASS
  printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' "$id" "$srcs" "$cms" "$sms" "$tms" "$jv" "$cells" "$addr" "$orc" "$hit" "$trunc" "$rp" "$unc" "$rawd" >> "$T/out.tsv"
  if [ "$trunc" != 0 ]; then echo "FAIL trunc=$trunc $id" >&2; bad=$((bad+1)); fi
  if [ "$rp" != PASS ]; then echo "FAIL replay $id: $(tail -2 "$T/$id.replay")" >&2; bad=$((bad+1)); fi
  if [ "$sim" != - ] && [[ $sim != promo:* ]] && ! awk -F/ '{exit !($1==$2 && $2>0)}' <<<"$hit"; then echo "FAIL gold_hit $hit $id" >&2; bad=$((bad+1)); fi
  if [ $jv -ne 1 ]; then echo "FAIL json $id rc=$rc: $(head -c 200 "$T/$id.err")" >&2; bad=$((bad+1)); fi
  if compgen -G "$src/*.xlsx" >/dev/null && [ "${addr:-0}" -le 0 ]; then echo "FAIL addressed=0 $id" >&2; bad=$((bad+1)); fi
  if [[ $sim == promo:* ]] && [ "$orc" != PASS ]; then echo "FAIL promoted $id: $(jq -r '.why // empty' "$T/$id.ab/grade.json" 2>/dev/null; head -c 200 "$T/$id.ab/grade.err")" >&2; bad=$((bad+1))
  elif [ "$orc" = FAIL ]; then echo "FAIL oracle $id: $(comm -3 <(jq -r '.[]' "$T/$id.nat" 2>/dev/null) <(jq -r '.[]' "$T/$id.gold") | head -3)" >&2; bad=$((bad+1)); fi
done < "$T/cases.tsv"

cat "$T/out.tsv"
[ -n "${ASK_BENCH_TSV:-}" ] && cp "$T/out.tsv" "$ASK_BENCH_TSV"
n=$(( $(wc -l < "$T/out.tsv") - 1 ))
jv=$(awk -F'\t' 'NR>1&&$6==1' "$T/out.tsv" | wc -l)
op=$(awk -F'\t' 'NR>1&&$9=="PASS"' "$T/out.tsv" | wc -l); os=$(awk -F'\t' 'NR>1&&$9!="-"' "$T/out.tsv" | wc -l)
med(){ awk -F'\t' -v k="$1" 'NR>1&&$k~/^[0-9]+$/{print $k}' "$T/out.tsv" | sort -n | awk '{a[NR]=$1}END{if(NR==0){print 0;exit} print (NR%2)?a[(NR+1)/2]:int((a[NR/2]+a[NR/2+1])/2)}'; }
p50=$(med 5)
gh=$(awk -F'\t' 'NR>1&&$10!="-"{split($10,a,"/"); if(a[1]==a[2]&&a[2]>0) n++} END{print n+0}' "$T/out.tsv")
rpp=$(awk -F'\t' 'NR>1&&$12=="PASS"' "$T/out.tsv" | wc -l); tr=$(awk -F'\t' 'NR>1{s+=$11}END{print s+0}' "$T/out.tsv")
echo "cases=$n json_valid=$jv/$n oracle=$op/$os gold_full=$gh/$os trunc=$tr replay=$rpp/$n uncovered=$(awk -F'\t' 'NR>1{s+=$13}END{print s+0}' "$T/out.tsv") raw_dir=$(awk -F'\t' 'NR>1{s+=$14}END{print s+0}' "$T/out.tsv") p50_ms corpus=$(med 3) sql=$(med 4) total=$p50 model=${ASK_BENCH_MODEL:-0}"
[ "$n" -eq $((N + np)) ] || { echo "FAIL: $n cases, wanted $N+$np promoted"; bad=$((bad+1)); }
[ "$n" -le $RING_MAX ] || { echo "FAIL: bench ring $n > $RING_MAX questions"; bad=$((bad+1)); }
[ "$p50" -lt 3000 ] || { echo "FAIL: p50 total_ms $p50 >= 3000"; bad=$((bad+1)); }
w=$SECONDS; [ "$w" -le $WALL_MAX ] || { echo "FAIL: wall ${w}s > ${WALL_MAX}s"; bad=$((bad+1)); }
pp=$(awk -F'\t' 'NR>1&&$1~/\.c[0-9]+$/&&$9=="PASS"' "$T/out.tsv" | wc -l)
tail="wall_s=$w bench=$n/$RING_MAX promoted=$pp/$np oracle=$op/$os trunc=$tr replay=$rpp/$n"
[ "$bad" -eq 0 ] && echo "PASS $tail" || { echo "FAILED: $bad $tail"; exit 1; }

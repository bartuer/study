#!/usr/bin/env bash
# e2e.sh [--challenge] N [SEED] -- plan 73 Z.1 / Y.1: the whole bench build + grade, one command.
#   index -> utter -> pick N (stratified, fixed seed) -> gold -> ask-pick (lserver,
#   cached) -> emit suite -> per question: prg-ask -> grade-l2 -> grade-l3 ->
#   cd_import -> G1..G6 table + per-question TSV.
# Cases run in parallel (-P $E2E_J, default nproc), a case's questions serially.  ask-pick runs E2E_SHARDS
# local shards at once (default 1 for N<=40, else ceil(N/40)); each shard is the
# same `ask-pick.sh --shard i/S` a room worker would run on another box.
# Run artifacts: $RUN (default mktemp) /<id>.<qid>/{answer.json,grade.l2.json,
#   w.js,mock.json,grade.l3.json}; summary: $RUN/e2e.tsv, $RUN/e2e.g.tsv.
# Git outputs: out/{cases.tsv,utter.tsv,gold/,questions.jsonl,suite/}.
# --challenge (73 Y.1, G7-G9): pick N -> join-mine -> join-gold -> ask-pick --challenge
#   -> emit -> ask/grade -> cd_import, all under ASKBENCH_OUT=$RUN/out (git out/ untouched;
#   jgold-cache = $E2E_JCACHE, default <askbench-eval>/e1224/jgold-cache, so a rerun is 0
#   model calls).  G1 then checks jgold addrs; adds G7 (every row joins >=2 files, each
#   file holds >=1 jgold addr of the row's fids), G8 (class histogram: >=2 xtype+xname,
#   >=1 pdf side), G9 (graders call no model; every jgold row was executed: sql + rows>=1).
# env: PRG_ASK_NO_MODEL (default 1 = keyword SQL path, model-free), E2E_J, E2E_SHARDS, RUN.
# Exit 0 when G1..G6 all hold (the bench is BUILT and GRADED; prg PASS/FAIL per
# question is the bench's measurement, not this script's verdict).
set -uo pipefail
export LC_ALL=C
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
. "$HERE/lib.sh"
CH=0; [ "${1:-}" = --challenge ] && { CH=1; shift; }
N=${1:?usage: e2e.sh [--challenge] N [SEED]}; SEED=${2:-73}
J=${E2E_J:-$(nproc)}
export PRG_ASK_NO_MODEL=${PRG_ASK_NO_MODEL:-1}
RUN=${RUN:-$(mktemp -d /tmp/askbench-e2e.XXXXXX)}; mkdir -p "$RUN"
export ASKBENCH_RUN=$RUN AB_RUN=$RUN
PRG="$HERE/../prg"
CDI=/workspace/ssg_agent/.github/skills/ssg-sim/cd_import.py
GIT_OUT=$AB_OUT
if [ $CH = 1 ]; then   # isolated out/: inputs linked from git out/, products under $RUN/out
  mkdir -p "$RUN/out"
  for f in cases.tsv utter.tsv traps.txt cases.by-id; do [ -e "$GIT_OUT/$f" ] && ln -sfn "$GIT_OUT/$f" "$RUN/out/$f"; done
  JC=${E2E_JCACHE:-${ASKBENCH_EVAL:-/workspace/askbench-eval}/e1224/jgold-cache}
  [ -d "$JC" ] && ln -sfn "$JC" "$RUN/out/jgold-cache"
  export ASKBENCH_OUT=$RUN/out AB_OUT=$RUN/out
fi
SUITE="$AB_OUT/suite/microcosmo-ask/microcosmo-ask.json"
t0=$(date +%s%N); ms() { echo $(( ($(date +%s%N) - t0) / 1000000 )); }
step() { echo "[e2e $(ms)ms] $*" >&2; }

step "index + utter"
bash "$HERE/index.sh" >&2 || exit 2
bash "$HERE/utter.sh" >&2 || exit 2

step "pick $N seed $SEED"
S=$RUN/pick; mkdir -p "$S"; cp "$GIT_OUT/cases.tsv" "$GIT_OUT/traps.txt" "$S/" 2>/dev/null
python3 "$HERE/askbench_pick.py" --n "$N" --seed "$SEED" --no-traps --out "$S" | tail -2 >&2
tail -n +2 "$S/sample.tsv" | cut -f2 > "$RUN/cases.txt"
NC=$(wc -l < "$RUN/cases.txt")

SH=${E2E_SHARDS:-$(( (NC + 39) / 40 ))}
if [ $CH = 1 ]; then
  step "join-mine $NC cases"
  xargs -a "$RUN/cases.txt" python3 "$HERE/join_mine.py" -j "$J" > "$RUN/join-mine.out" 2>&1
  awk '$3>0' "$RUN/join-mine.out" | grep -vc '^join-mine' | sed 's/^/cases with joins: /' >&2
  step "join-gold $NC cases"
  python3 "$HERE/join_gold.py" --cases "$RUN/cases.txt" -j "${E2E_JG:-4}" > "$RUN/join-gold.out" 2>&1
  tail -1 "$RUN/join-gold.out" >&2
  step "ask-pick --challenge"
  python3 "$HERE/ask_pick.py" --challenge --quota 3 --cases "$RUN/cases.txt" > "$RUN/pick.1.out" 2>&1
  tail -1 "$RUN/pick.1.out" >&2
  calls=$(sed -nE 's/.*model_calls=([0-9]+).*/\1/p' "$RUN/join-gold.out" | tail -1)
else
step "gold $NC cases"
xargs -a "$RUN/cases.txt" python3 "$HERE/gold.py" -j "$J" > "$RUN/gold.out" 2>&2
tail -1 "$RUN/gold.out" >&2

step "ask-pick $SH shard(s)"
for i in $(seq 1 "$SH"); do
  python3 "$HERE/ask_pick.py" --cases "$RUN/cases.txt" --shard "$i/$SH" -j 8 > "$RUN/pick.$i.out" 2>&1 &
done; wait
grep -h '^TOTAL' "$RUN"/pick.*.out >&2
calls=$(grep -h '^TOTAL' "$RUN"/pick.*.out | sed -E 's/.*model_calls=([0-9]+).*/\1/' | paste -sd+ | bc)
fi

step "emit"
ids=$(while read -r c; do ab_id "$c"; done < "$RUN/cases.txt" | sort -u)
jq -c --argjson ids "$(printf '%s\n' $ids | jq -R . | jq -sc .)" 'select(.id as $i|$ids|index($i))' \
  "$AB_OUT/questions.jsonl" > "$RUN/questions.jsonl"
python3 "$HERE/emit.py" --questions "$RUN/questions.jsonl" --gold "$AB_OUT/gold" --out "$SUITE" > "$RUN/emit.out" 2>&1; erc=$?
tail -2 "$RUN/emit.out" >&2
NQ=$(wc -l < "$RUN/questions.jsonl")

step "prg-ask + grade-l2 + grade-l3: $NQ questions, -P $J"
one() { # one questions.jsonl row
  local row=$1 id qid q wb c d
  id=$(jq -r .id <<<"$row"); qid=$(jq -r .qid <<<"$row"); q=$(jq -r .query <<<"$row"); wb=$(jq -r .workbook <<<"$row")
  c=$(ab_case "$id") || return 0
  d="$RUN/$id.$qid"; mkdir -p "$d"
  local s=$(date +%s%N)
  bash "$PRG/prg-ask.sh" "$c/files" "$q" > "$d/answer.json" 2> "$d/prg-ask.err"
  local ask_ms=$(( ($(date +%s%N) - s) / 1000000 ))
  [ -s "$d/answer.json" ] || echo '{"cells":[],"sql":[]}' > "$d/answer.json"
  bash "$HERE/grade-l2.sh" "$d/answer.json" "$id" "$qid" > /dev/null 2> "$d/l2.err"
  env -u ASKBENCH_RUN bash "$HERE/grade-l3.sh" "$d/answer.json" "$wb" "$id" "$qid" > /dev/null 2> "$d/l3.err"
  echo "$ask_ms" > "$d/ask_ms"
}
export -f one; export RUN PRG HERE AB_OUT AB_CASES AB_HOME; export -f ab_case ab_id
# one job per CASE (its questions serially): prg-silo shares one silo dir per case
# folder, so parallel prg-ask on the same case collides ("refused, not linked").
case_q() { jq -c --arg id "$1" 'select(.id==$id)' "$RUN/questions.jsonl" | while IFS= read -r r; do one "$r"; done; }
export -f case_q
jq -r .id "$RUN/questions.jsonl" | sort -u | xargs -P "$J" -I{} bash -c 'case_q "$1"' _ {}

step "per-question TSV"
{
  printf 'id\tqid\tform\taction\tper_source\tunrelated\trecall\treplay\tcited\tuncited\tl2\tl3\task_ms\n'
  jq -r '"\(.id)\t\(.qid)"' "$RUN/questions.jsonl" | while IFS=$'\t' read -r id qid; do
    d="$RUN/$id.$qid"
    fa=$(awk -F'\t' -v i="$id" '$1==i{print $3"\t"$4; exit}' "$GIT_OUT/cases.tsv")
    jq -nr --arg id "$id" --arg qid "$qid" --arg fa "$fa" --arg ms "$(cat "$d/ask_ms" 2>/dev/null)" \
      --slurpfile l2 <(cat "$d/grade.l2.json" 2>/dev/null) --slurpfile l3 <(cat "$d/grade.l3.json" 2>/dev/null) '
      ($l2[0] // {}) as $a | ($l3[0] // {}) as $b
      | [$id, $qid, ($fa|split("\t")[0]), ($fa|split("\t")[1]),
         (($a.by_role // {})|to_entries|map("\(.key|.[0:5])=\(.value)")|join(",")|if .=="" then "-" else . end),
         ($a.unrelated // "-"), ($a.recall // "-"), (($a.replay // "-")|.[0:4]),
         ($b.cited // "-"), (($b.uncited // null)|if .==null then "-" else length end),
         ($a.verdict // "ERR"), ($b.verdict // "ERR"), $ms] | map(tostring) | @tsv'
  done
} > "$RUN/e2e.tsv"
column -t -s $'\t' "$RUN/e2e.tsv"

step "cd_import"
python3 "$CDI" "$SUITE" --out "$RUN/cdi" > "$RUN/cdi.out" 2>&1; crc=$?
tail -2 "$RUN/cdi.out" >&2
imported=$(sed -nE 's/^imported ([0-9]+) case.*/\1/p' "$RUN/cdi.out" | tail -1)
NT=$(jq '.tests|length' "$SUITE")

# ---- G1..G6 (each row: measured value, then ok/FAIL) ----
gfiles() { # "id gold.json" per case: out/gold (default) or the rows' .join.jgold (--challenge)
  if [ $CH = 1 ]; then jq -r 'select(.join.jgold)|"\(.id) \(.join.jgold)"' "$RUN/questions.jsonl" | sort -u
  else for id in $ids; do echo "$id $AB_OUT/gold/$id.json"; done; fi; }
gl() { gfiles | python3 -c '
import json,os,subprocess,sys
h=b=0
for ln in sys.stdin.read().splitlines():
    id,g=ln.split(" ",1)
    if not os.path.isabs(g): g=os.path.join(os.environ["HERE"],g)
    if not os.path.isfile(g): continue
    c=subprocess.run(["bash","-c",". \"$0\"; ab_case \"$1\"",os.environ["HERE"]+"/lib.sh",id],capture_output=True,text=True).stdout.strip()
    idx={}
    for fct in json.load(open(g)):
        for ad in fct.get("addr",[]):
            if "a" not in ad: continue
            h+=1; f=ad["file"]
            if f not in idx:
                idx[f]=set()
                try:
                    for ln in open(os.path.join(c,"files",f+".prg.jsonl")):
                        if "\"k\":\"cell\"" in ln:
                            r=json.loads(ln); idx[f].add((r.get("s") or "",r.get("a")))
                except OSError: pass
            if (ad.get("sheet") or "",ad["a"]) not in idx[f]: b+=1
print(h,b)'; }
export AB_OUT HERE
read -r gh gb < <(gl)
if [ $CH = 1 ]; then   # G7/G8/G9 over the picked challenge rows (jgold = the executed gold)
  g7=$(jq -c '. as $q | (.join.jgold) as $p | {f:(.join.files|length), p:$p, fids:.fids, files:.join.files}' "$RUN/questions.jsonl" |
    python3 -c '
import json,os,sys
n=bad1=bad2=0; H=os.environ["HERE"]
for l in sys.stdin:
    r=json.loads(l); n+=1
    if r["f"]<2: bad1+=1; continue
    p=r["p"] if os.path.isabs(r["p"]) else os.path.join(H,r["p"])
    g=[e for e in json.load(open(p)) if str(e.get("qid")) in set(map(str,r["fids"]))]
    have={a.get("file") for e in g for a in e.get("addr",[])}
    if any(f not in have for f in r["files"]): bad2+=1
print(n,bad1,bad2)')
  read -r g7n g7a g7b <<<"$g7"
  g8=$(jq -sr '[.[]|.join as $j|{x:($j.class|test("xtype")),n:($j.class|test("xname")),m:($j.class|test("norm")),
      p:([$j.files[]|test("\\.pdf$";"i")]|any)}] as $r
    | "\($r|map(select(.x and .n))|length) \($r|map(select(.p))|length) xtype=\($r|map(select(.x))|length) xname=\($r|map(select(.n))|length) norm=\($r|map(select(.m))|length) pdf=\($r|map(select(.p))|length) plain=\($r|map(select((.x or .n or .m)|not))|length)"' "$RUN/questions.jsonl")
  read -r g8xn g8pdf g8h <<<"$g8"
  g8q=$(jq -r .qclass "$RUN/questions.jsonl" | sort | uniq -c | awk '{printf "%s%s=%s", (NR>1?",":""), $2, $1}')
  g9=$(gfiles | while read -r _ p; do case $p in /*) ;; *) p=$HERE/$p;; esac; cat "$p"; done |
    jq -sr '[.[][]] | "\(length) \(map(select((.sql//"")!="" and (.rows//0)>=1 and (.addr|length)>=1))|length)"')
  read -r g9n g9e <<<"$g9"
fi
llm=$(grep -l prg-llm "$HERE"/grade-*.sh "$HERE"/grade-*.py 2>/dev/null | wc -l)
n2=$(ls "$RUN"/*/grade.l2.json 2>/dev/null | wc -l); n3=$(ls "$RUN"/*/grade.l3.json 2>/dev/null | wc -l)
p2=$(awk -F'\t' 'NR>1&&$11=="PASS"' "$RUN/e2e.tsv" | wc -l); p3=$(awk -F'\t' 'NR>1&&$12=="PASS"' "$RUN/e2e.tsv" | wc -l)
rp=$(awk -F'\t' 'NR>1&&$8=="PASS"' "$RUN/e2e.tsv" | wc -l)
rn=$(awk -F'\t' 'NR>1&&$8!="n/a"' "$RUN/e2e.tsv" | wc -l)
un0=$(awk -F'\t' 'NR>1&&$6=="0"' "$RUN/e2e.tsv" | wc -l)
ojs=$(jq '[.tests[]|select(.properties.officejs_check|type=="string")]|length' "$SUITE")
k=$(jq -r '"\(.id).\(.qid)"' "$RUN/questions.jsonl" | head -1)
shw=$(ASKBENCH_RUN=$RUN bash "$HERE/show.sh" "$k" 2>/dev/null | grep -c '^== \(STREAM\|SQL\|CELLS\|GRADE\)')
ok() { [ "$1" = 1 ] && echo ok || echo FAIL; }
{
printf 'G\tmeasured\tstatus\n'
printf 'G1\tgold addrs in .prg.jsonl %s/%s; grader files calling prg-llm %s\t%s\n' $((gh-gb)) "$gh" "$llm" "$(ok $(( gb==0 && llm==0 )))"
printf 'G2\t%s cases (%s shard(s)) -> %s questions (model_calls %s) -> suite %s tests, emit rc %s\t%s\n' "$NC" "$SH" "$NQ" "$calls" "$NT" "$erc" "$(ok $(( (CH==1 ? NQ>0 : NQ>=NC) && NT>=NQ && erc==0 )))"
printf 'G3\tcd_import rc %s imported %s/%s\t%s\n' "$crc" "${imported:-0}" "$NT" "$(ok $(( crc==0 && ${imported:-0}==NT )))"
printf 'G4\tl2 graded %s/%s: PASS %s, unrelated=0 %s, replay PASS %s/%s (n/a = prg-ask gave no ask_dir: %s)\t%s\n' "$n2" "$NQ" "$p2" "$un0" "$rp" "$rn" $((NQ-rn)) "$(ok $(( n2==NQ && rp==rn )))"
printf 'G5\tl3 graded %s/%s: PASS %s; officejs_check strings %s/%s\t%s\n' "$n3" "$NQ" "$p3" "$ojs" "$NT" "$(ok $(( n3==NQ && ojs==NT )))"
printf 'G6\tshow.sh %s sections %s/4\t%s\n' "$k" "$shw" "$(ok $(( shw==4 )))"
if [ $CH = 1 ]; then
printf 'G7\t%s rows: join.files<2 %s; a file without a jgold addr of its fids %s\t%s\n' "$g7n" "$g7a" "$g7b" "$(ok $(( g7n>0 && g7a==0 && g7b==0 )))"
printf 'G8\txtype+xname %s, pdf side %s; %s; qclass %s\t%s\n' "$g8xn" "$g8pdf" "$g8h" "$g8q" "$(ok $(( g8xn>=2 && g8pdf>=1 )))"
printf 'G9\tgrader files calling prg-llm %s; jgold rows executed (sql, rows>=1, addr>=1) %s/%s; join-gold model_calls %s\t%s\n' "$llm" "$g9e" "$g9n" "${calls:-0}" "$(ok $(( llm==0 && g9n>0 && g9e==g9n )))"
fi
} > "$RUN/e2e.g.tsv"
column -t -s $'\t' "$RUN/e2e.g.tsv"
FAILS=$(awk -F'\t' 'NR>1&&$3!="ok"' "$RUN/e2e.g.tsv" | wc -l)
echo "run=$RUN total_ms=$(ms) fails=$FAILS"
[ "$FAILS" = 0 ]

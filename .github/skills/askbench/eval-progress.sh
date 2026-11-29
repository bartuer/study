#!/usr/bin/env bash
# eval-progress.sh -- plan-74 askbench EVAL view (cli eval), two perspectives:
#   1. SHARD success  -- per shard where it ran: QS PASS FAIL ERROR PASS% WALL START END, + TOTAL
#   2. QUESTION CLASS -- the bench taxonomy: per class pass rate and WHY it missed
#      (join-miss / pick-miss(+over-pick) / filter-miss / grader-suspect), + the fix targets
#      ranked in .github/REPL/fix.archive/askbench-iter1-class-taxonomy.json.
# (B3 mining progress was dropped 2026-10-04: the mine is finished, 1224 cases / 3148 qs.)
# Usage: eval-progress.sh [--boxes "cj01 cj02 .."]   (EVP_ITER=cihc.z79.on.r1 works too: env from meta, class = scen)
#        eval-progress.sh --history ITER   # plan 77 D2: replay ITER/history.jsonl (counters + 60-min curves)     env: EVP_ITER (newest iter*/shard.1)  EVP_TRIAGE (cj09)
# Exit 0; an unreachable box simply contributes no row.
set -uo pipefail
[ "${1:-}" = --history ] && exec python3 "$(cd "$(dirname "$0")/../../.." && pwd)/bin/fleet.py" eval-watch "${2:?--history ITER}" --once
BOXES=${EVP_BOXES:-"c10 c12 c13 cj00 cj01 cj02 cj03 cj04 cj05 cj06 cj07 cj08 cj09 cj10 cj11"}
[ "${1:-}" = --boxes ] && BOXES=$2
F="${TMPDIR:-/tmp}/evp.$$"; trap 'rm -f "$F" "$F".*' EXIT
# newest iter that has shard dirs (iter2 appears here the moment it is cut); EVP_ITER pins one
IT=${EVP_ITER:-$(ls -d /workspace/askbench-eval/iter[0-9]*/shard.1 2>/dev/null | sed 's:/shard.1$::;s:.*/::' | sort -V | tail -1)}; IT=${IT:-iter1}
rprobe='R=/workspace/askbench-eval/'$IT'; h=$(hostname -s)
for d in $R/shard.*; do [ -d "$d" ] || continue; i=${d##*.}
  t0=$(ls -d $d/*/*/run.* 2>/dev/null | sed "s/.*run\.//" | sort | head -1)
  t0=$([ -n "$t0" ] && date -ud "$(sed -E "s/(....)(..)(..)T(..)(..)(..)Z/\1-\2-\3 \4:\5:\6/" <<<"$t0")" +%s || echo 0)
  if [ -s $d/ledger.jsonl ]; then
    v=$(jq -rs "[length, (map(select(.verdict==\"PASS\"))|length), (map(select(.verdict==\"FAIL\"))|length), (map(select(.verdict==\"ERROR\"))|length), (.[0].box//\"-\")]|@tsv" $d/ledger.jsonl)
    t1=$(find $d -name grade.l2.json -printf "%T@\n" 2>/dev/null | sort -n | tail -1); t1=${t1%.*}
    echo "R $i done $v $t0 ${t1:-$(stat -c %Y $d/ledger.jsonl)}"   # END = last grade, not ledger mtime (a git checkout rewrites mtime)
  else n=$(find $d -name grade.l2.json 2>/dev/null | wc -l)
    pgrep -f "eval-run.sh $IT --shard $i/" >/dev/null && st=run || st=part
    echo "R $i $st $n 0 0 0 - $t0 $(date +%s)"; fi
done'
for b in $BOXES; do timeout 20 ssh -o BatchMode=yes -o ConnectTimeout=5 "${b}wsl" "$rprobe" 2>/dev/null | sed "s/^/$b /" & done > "$F.r"
wait
# 80 A: env-aware identity line -- impl = code under test (prg sha | OA sha for wserver/ctxcore),
# grade = grader, data = where the raw runs live (wserver: e.g. cj05:/workspace/.cihc79, not askbench-eval)
python3 "$(dirname "$0")/../../../bin/eval-ls.py" "$IT" 2>/dev/null | awk 'NR==2{printf "== 0. ITER %s  env=%s arm=%s set=%s  impl=%s grade=%s%s\n",$2,$3,$4,$5,$9,$10,($11?"  data="$11:"")}'
echo "== 1. SHARD success: eval run ($IT)   PASS%% = PASS/QS   WALL = first run dir -> ledger   START/END = UTC" | sed 's/%%/%/'
# fields: 1 box 2 R 3 shard 4 state 5 qs 6 pass 7 fail 8 err 9 origin 10 t0 11 t1
awk -v OFS='\t' '{o=($9==$1)?2:($4=="done"?1:0); k=$3; if(!(k in best) || o>bo[k] || (o==bo[k] && $5>bn[k])){best[k]=$0; bo[k]=o; bn[k]=$5}}
  END{for(k in best)print best[k]}' "$F.r" | sort -k3,3n |
awk 'function hm(s){return s>0?strftime("%H:%MZ",s,1):"-"} function dur(x){return sprintf("%dm%02ds",x/60,x%60)}
  BEGIN{print "SHARD BOX   STATE   QS PASS FAIL ERROR PASS%   WALL     START  END"}
  {w=($10>0)?$11-$10:0; pr=($5>0&&$4=="done")?sprintf("%.1f",100*$6/$5):"-"
   printf "%-5s %-5s %-5s %4d %4s %4s %5s %5s %9s %6s %6s\n",$3,$1,$4,$5,($4=="done"?$6:"-"),($4=="done"?$7:"-"),($4=="done"?$8:"-"),pr,dur(w),hm($10),($4=="done"?hm($11):"(run)")
   n++; if($4=="done"){d++;q+=$5;p+=$6;f+=$7;e+=$8;sw+=w; if($10>0 && (!s0||$10<s0))s0=$10; if($11>s1)s1=$11} else rq+=$5}
  END{printf "%-5s %-5s %-5s %4d %4d %4d %5d %5s %9s %6s %6s\n","TOTAL",d"/"n,"",q,p,f,e,(q?sprintf("%.1f",100*p/q):"-"),(s0?dur(s1-s0):"-"),hm(s0),hm(s1)
      printf "-- shards done=%d/%d  questions graded=%d (+%d in running shards)  pass rate=%s%%  fail=%d error=%d  wall span=%s  shard-time sum=%s\n",d,n,q,rq,(q?sprintf("%.1f",100*p/q):"-"),f,e,(s0?dur(s1-s0):"-"),dur(sw)}'

# ---- 2. question class (bench taxonomy) ---------------------------------------------------
# Source: the merged + TRIAGED ledger on the triage box (D phase: every shard rsynced there,
# each FAIL given a why).  Fallback: the union of the shard ledgers (why=untriaged).
# OVERPICK = pick-miss whose grade rule is "unrelated" (right table + decoy cells).
TB=${EVP_TRIAGE:-cj09}
cprobe='R=/workspace/askbench-eval/'$IT'; L=$R/ledger.jsonl; src="$(hostname -s):$L (triaged)"
[ -s $L ] || { L=$(ls $R/shard.*/ledger.jsonl 2>/dev/null); src="shard ledgers (untriaged)"; }
[ -n "$L" ] || exit 0; echo "S $src"
cat $L | jq -rs "map(.class //= .scen) | group_by(.class)[] as \$g | [\$g[0].class, (\$g|length), (\$g|map(select(.verdict==\"PASS\"))|length), (\$g|map(select(.verdict==\"FAIL\"))|length), (\$g|map(select(.verdict==\"ERROR\"))|length), (\$g|map(select(.why==\"join-miss\"))|length), (\$g|map(select(.why==\"pick-miss\"))|length), (\$g|map(select(.why==\"pick-miss\" and (.why_grade|startswith(\"unrelated\"))))|length), (\$g|map(select(.why==\"filter-miss\"))|length), (\$g|map(select(.why==\"grader-suspect\"))|length), (\$g|map(select(.why==\"untriaged\"))|length)] | \"C \"+(map(tostring)|join(\" \"))"'
timeout 30 ssh -o BatchMode=yes -o ConnectTimeout=5 "${TB}wsl" "$cprobe" 2>/dev/null > "$F.c"
[ -s "$F.c" ] || for b in $BOXES; do timeout 30 ssh -o BatchMode=yes -o ConnectTimeout=5 "${b}wsl" "$cprobe" 2>/dev/null > "$F.c" && [ -s "$F.c" ] && break; done
echo; echo "== 2. QUESTION CLASS: bench taxonomy ($IT)   source: $(sed -n 's/^S //p' "$F.c" | head -1)"
grep '^C ' "$F.c" | sort -k3,3nr | awk '
  BEGIN{print "CLASS       QS PASS PASS%  FAIL ERROR | JOIN-MISS PICK-MISS (OVERPICK) FILTER-MISS GRADER? UNTRIAGED"}
  function pc(a,b){return b?sprintf("%.1f",100*a/b):"-"}
  {printf "%-10s %4d %4d %5s %5d %5d | %9d %9d %10s %11d %7d %9d\n",$2,$3,$4,pc($4,$3),$5,$6,$7,$8,"("$9")",$10,$11,$12
   for(i=3;i<=12;i++)t[i]+=$i}
  END{printf "%-10s %4d %4d %5s %5d %5d | %9d %9d %10s %11d %7d %9d\n","TOTAL",t[3],t[4],pc(t[4],t[3]),t[5],t[6],t[7],t[8],"("t[9]")",t[10],t[11],t[12]
      printf "-- share of all qs: join-miss %s%%  pick-miss %s%% (over-pick %s%%)  filter-miss %s%%  grader-suspect %s%%  pass %s%%\n",pc(t[7],t[3]),pc(t[8],t[3]),pc(t[9],t[3]),pc(t[10],t[3]),pc(t[11],t[3]),pc(t[4],t[3])}'
TJ=$(dirname "$0")/../../REPL/fix.archive/askbench-$IT-class-taxonomy.json
[ -s "$TJ" ] && jq -r '"-- fix targets by payoff (" + (.measured // "?") + ", prg " + (.prg_sha // "?") + "):", (.analysis[] | "   \(.rank). \(.target)  n=\(.n)  -> \(.fix)")' "$TJ"

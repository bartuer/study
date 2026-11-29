#!/usr/bin/env bash
# plan-replay.sh ITER CODE_ROOT TAG [-P N] -- plan 75 Phase P (R8 step 1, 0 model calls).
# Replays the agent's OWN last PRG_ASK_PLAN of every ITER question whose run dir is on THIS box
# (pulled from ~/.copilot/session-state/<arm.json session>/events.jsonl) through CODE_ROOT's
# prg-ask.sh, grades it with this checkout's grade-l2.sh, and writes
#   <eval>/replay/<ITER>.<TAG>/shard.<i>.tsv   case qid base_verdict verdict why
# Same plan in, so every flip vs another TAG is caused by prg code (75.iter4-regression-rootcause.md
# section 5 gate 1).  Promoted from c03:/tmp/op3/replay.sh.
#   CODE_ROOT  a cluster checkout dir, or a git rev (detached worktree under $PLAN_REPLAY_TMP)
#   knobs      pass through the env, e.g. PRG_ASK_NO_GRAPH=1 plan-replay.sh iter3 master nograph
#   NOPLAN     the agent never sent a PRG_ASK_PLAN (or its events are gone): verdict NOPLAN
#   --export ITER  write <eval>/plans/<ITER>/shard.<i>.jsonl {case,qid,base_verdict,case_dir,plan|null}
#              for this box's shards (75/G1); ae-sync.sh push "MSG" plans/<ITER>.  When that file exists the
#              replay reads it, so ANY box with askbench-eval + the case datasets replays any shard.
#   PLAN_REPLAY_KEEP=1  keep each row scratch dir (answer.json, run/, ask.err) under $PLAN_REPLAY_TMP; default rm
#   --shard I  replay only shard I (G2 fan-out unit = one column x one shard)
#   PLAN_REPLAY_COMMITS=1  84 K.4: also grade the LAST commit (TSV col 6, ledger last_verdict) + largest artifact (col 7, max_bytes)
#                          + 84 L.10: commits in the ask (col 8, ledger commits; v1 = 1) and their total bytes (col 9, bytes)
#   PLAN_REPLAY_SET="a.jsonl b.jsonl"  replay only the {case,qid} rows of these sets (e.g. sets/gold250+hold250, 81 D)
#   each shard also gets shard.<i>/ledger.jsonl {case,q,verdict,base_verdict,why} so stab_rank.py/ledger tools read it
# Push: ae-sync.sh push "MSG" replay/<ITER>.<TAG>
export LC_ALL=C
set -u
H="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
EV="${ASKBENCH_EVAL:-/workspace/askbench-eval}"
T="${PLAN_REPLAY_TMP:-/workspace/.plan-replay}"   # not /tmp: tmpfs (16-32G) filled on c13/c09 at 5 cfgs
export QF="${PLAN_REPLAY_QS:-$EV/e1224/questions.jsonl}"   # questions (portable jgold paths)

# last PRG_ASK_PLAN heredoc of a run dir's agent session (box-local events) -> stdout ("" = none)
plan_of() { local SE E; SE=$(jq -r '.session // empty' "$1/arm.json" 2>/dev/null); E="$HOME/.copilot/session-state/$SE/events.jsonl"
  [ -n "$SE" ] && [ -f "$E" ] && jq -r 'select(.type=="tool.execution_start")|.data.arguments.command // empty|select(test("PRG_ASK_PLAN"))' "$E" 2>/dev/null \
    | awk '/<<.J.$/{f=1;b="";next} /^J$/{if(f)last=b; f=0; next} f{b=b $0 "\n"} END{printf "%s", last}'; }
# export rows of shard dir $1 that ran on this box: {case,qid,base_verdict,case_dir,plan|null}
export_shard() { jq -r '.run // empty' "$1/ledger.jsonl" 2>/dev/null | sed 's/@[^@]*$//' | while read -r RD; do
    [ -f "$RD/arm.json" ] || continue; CD=$(dirname "$(dirname "$RD")")
    plan_of "$RD" | jq -cRs --arg c "$(basename "$CD")" --arg q "$(basename "$(dirname "$RD")")" --arg cd "$(cat "$CD/case.dir")" \
      --arg b "$(jq -r '.verdict // "?"' "$RD/grade.l2.json" 2>/dev/null || echo "?")" \
      '{case:$c,qid:$q,base_verdict:$b,case_dir:$cd,plan:((try fromjson catch null)|if type=="object" and ((.tables//[])|length>0) then . else null end)}'
  done | sort; }

if [ "${1:-}" = __one ]; then   # internal: one export row (json) -> one TSV row
  R=$2; J=$3; S=$4
  ID=$(jq -r .case <<<"$J"); QID=$(jq -r .qid <<<"$J"); B=$(jq -r .base_verdict <<<"$J"); C=$(jq -r .case_dir <<<"$J")
  jq -e '.plan' <<<"$J" >/dev/null || { printf '%s\t%s\t%s\tNOPLAN\tno PRG_ASK_PLAN in session events\n' "$ID" "$QID" "$B"; exit 0; }
  [ -d "$C/files" ] || { printf '%s\t%s\t%s\tERROR\tno case dir %s on %s\n' "$ID" "$QID" "$B" "$C" "$(hostname)"; exit 0; }
  S="$S/$ID.$QID"; rm -rf "$S"; mkdir -p "$S/cases.by-id"
  for f in cases.tsv utter.tsv traps.txt gold qcache jgold-cache; do [ -e "$H/out/$f" ] && ln -s "$H/out/$f" "$S/$f"; done
  ln -s "$C" "$S/cases.by-id/$ID"; jq -c --arg i "$ID" 'select(.id==$i)' "$QF" > "$S/questions.jsonl"; jq '.plan' <<<"$J" > "$S/plan.json"
  Q=$(jq -r --arg q "$QID" 'select(.qid==$q)|.query' "$S/questions.jsonl")
  # 75 G5.gold_sibling: eval-run exports the row's open workbook; replay does the same (PLAN_REPLAY_NO_WORKBOOK=1 = off)
  export PRG_ASK_WORKBOOK=""; [ -n "${PLAN_REPLAY_NO_WORKBOOK:-}" ] || PRG_ASK_WORKBOOK=$(jq -r --arg q "$QID" 'select(.qid==$q)|.workbook // ""' "$S/questions.jsonl")
  PRG_ASK_PLAN=$S/plan.json PRG_ASK_OUT=$S/answer.json "$R/.github/skills/prg/prg-ask.sh" "$C/files" "$Q" >/dev/null 2>"$S/ask.err"
  ASKBENCH_OUT=$S ASKBENCH_RUN=$S/run "$H/grade-l2.sh" "$S/answer.json" "$ID" "$QID" >/dev/null 2>"$S/l2.err"
  v=$(jq -r '.verdict+"\t"+(.why|tostring|gsub("[\t\n]";" ")|.[0:110])' "$S/run/$ID.$QID/grade.l2.json" 2>/dev/null || printf 'ERROR\tnograde')
  if [ -n "${PLAN_REPLAY_COMMITS:-}" ]; then   # 84 K.4: 2 arms per ask -- UNION (= answer.json, col 4) and LAST commit
    # (col 6, what the agent answers from) + col 7 = largest emitted artifact (chars): each commit, else answer.json
    CJ=$(jq -r '.meta.commits // empty' "$S/answer.json" 2>/dev/null); LV=$(cut -f1 <<<"$v"); MX=$(($(wc -c < "$S/answer.json" 2>/dev/null || echo 1) - 1))
    NC=1; TB=$((MX+1))   # 84 L.10: col 8 commits in this ask (no commits.json = v1 = 1), col 9 bytes of all of them
    if [ -n "$CJ" ] && [ -f "$CJ" ]; then CD=$(dirname "$CJ"); MX=$(jq '[.[].bytes]|max' "$CJ"); NC=$(jq length "$CJ"); TB=$(jq '[.[].bytes]|add' "$CJ")
      ASKBENCH_OUT=$S ASKBENCH_RUN=$S/runlast "$H/grade-l2.sh" "$CD/$(jq -r '.[-1].answer' "$CJ")" "$ID" "$QID" >/dev/null 2>>"$S/l2.err"
      LV=$(jq -r '.verdict' "$S/runlast/$ID.$QID/grade.l2.json" 2>/dev/null || echo ERROR)
      [ -n "${PLAN_REPLAY_KEEP:-}" ] || { jq -r '.[]|.answer,.sql' "$CJ" | (cd "$CD" && xargs rm -f); rm -f "$CJ"; }
    fi
    v="$v"$'\t'"$LV"$'\t'"$MX"$'\t'"$NC"$'\t'"$TB"
  fi
  printf '%s\t%s\t%s\t%s\n' "$ID" "$QID" "$B" "$v"
  [ -n "${PLAN_REPLAY_KEEP:-}" ] || rm -rf "$S"   # answer.json+run reach ~100M/row (t3654v2): 12 GB/box/config on tmpfs /tmp
  exit 0
fi

if [ "${1:-}" = --export ]; then   # plans off the box: <eval>/plans/<ITER>/shard.<i>.jsonl (this box's shards)
  ITER=${2:?--export ITER}; N=0; mkdir -p "$EV/plans/$ITER"
  for SD in "$EV/$ITER"/shard.*; do i=${SD##*.}; X=$(export_shard "$SD"); [ -n "$X" ] || continue
    printf '%s\n' "$X" > "$EV/plans/$ITER/shard.$i.jsonl"; N=$((N+1))
    jq -s --arg i "$i" -r '"export shard=\($i) rows=\(length) noplan=\(map(select(.plan==null))|length)"' "$EV/plans/$ITER/shard.$i.jsonl"; done
  [ "$N" -gt 0 ] || { echo "plan-replay: no $ITER run dirs on $(hostname)" >&2; exit 3; }; exit 0
fi
P=4; A=(); SH=""
while [ $# -gt 0 ]; do case "$1" in -P) P=$2; shift 2;; --shard) SH=$2; shift 2;; *) A+=("$1"); shift;; esac; done
[ ${#A[@]} -eq 3 ] || { echo "usage: plan-replay.sh ITER CODE_ROOT TAG [-P N] [--shard I] | --export ITER" >&2; exit 2; }
ITER=${A[0]}; R=${A[1]}; TAG=${A[2]}
if [ ! -d "$R/.github/skills/prg" ]; then   # a git rev: detached worktree of this checkout
  REPO="$(git -C "$H" rev-parse --show-toplevel)"; git -C "$REPO" fetch -q origin 2>/dev/null
  SHA=$(git -C "$REPO" rev-parse --verify -q "origin/$R^{commit}" || git -C "$REPO" rev-parse --verify -q "$R^{commit}") \
    || { echo "plan-replay: CODE_ROOT '$R' is neither a checkout nor a rev" >&2; exit 2; }
  W="$T/wt-${SHA:0:7}"
  [ -f "$W/.github/skills/prg/prg-ask.sh" ] || { mkdir -p "$T"; git -C "$REPO" worktree remove --force "$W" >/dev/null 2>&1; rm -rf "$W"
    GIT_LFS_SKIP_SMUDGE=1 git -C "$REPO" worktree add -q --detach "$W" "$SHA" >/dev/null 2>&1 && [ -f "$W/.github/skills/prg/prg-ask.sh" ] \
    || { echo "plan-replay: worktree $W failed ($(df -h --output=avail "$T" | tail -1) free)" >&2; exit 2; }; }   # half-written wt (full disk) = redo
  R=$W
fi
R="$(cd "$R" && pwd)"; PSHA=$(git -C "$R" rev-parse --short HEAD 2>/dev/null || echo "?")
O="$EV/replay/$ITER.$TAG"; mkdir -p "$O" "$T"; N=0
for SD in "$EV/$ITER"/shard.*; do
  i=${SD##*.}; [ -z "$SH" ] || [ "$SH" = "$i" ] || continue
  # rows: the exported plans (any box), else export this box's run dirs on the fly
  X="$EV/plans/$ITER/shard.$i.jsonl"
  [ -s "$X" ] || { X="$T/$ITER.s$i.plans.jsonl"; export_shard "$SD" > "$X"; }
  [ -s "$X" ] || continue
  if [ -n "${PLAN_REPLAY_SET:-}" ]; then   # keep only the rows of the named sets
    F="$T/$ITER.$TAG.s$i.set.jsonl"
    jq -c --slurpfile k <(cat $PLAN_REPLAY_SET | jq -c '{case,qid}') 'select({case,qid} as $r|any($k[];.==$r))' "$X" > "$F"; X=$F
    [ -s "$X" ] || { : > "$O/shard.$i.tsv"; continue; }
  fi
  # one case's questions run serially (cases in parallel): pre-W.race prg-silo (e.g. 6afe94e) has no
  # flock, so c1/c2/c3 of one case at once rm -rf the shared silo under each other ("ln: Already exists")
  jq -r .case "$X" | uniq | xargs -P "$P" -I{} sh -c 'jq -c --arg c "$1" "select(.case==\$c)" "$2" | while IFS= read -r j; do "$0" __one "$3" "$j" "$4"; done' \
      "$H/plan-replay.sh" {} "$X" "$R" "$T/$ITER.$TAG.s$i" \
    | sort > "$O/shard.$i.tsv"
  mkdir -p "$O/shard.$i"; jq -cR --arg it "$ITER.$TAG" --arg p "$PSHA" 'split("\t")|{iter:$it,prg_sha:$p,case:.[0],q:.[1],base_verdict:.[2],verdict:.[3],why:.[4]}+(if length>5 then {last_verdict:.[5],max_bytes:(.[6]|tonumber? // null)}+(if length>7 then {commits:(.[7]|tonumber? // null),bytes:(.[8]|tonumber? // null)} else {} end) else {} end)' \
    "$O/shard.$i.tsv" > "$O/shard.$i/ledger.jsonl"
  N=$((N+1))
  awk -F'\t' -v s="$i" -v t="$TAG" -v p="$PSHA" '{n++; b+=$3=="PASS"; v+=$4=="PASS"; np+=$4=="NOPLAN"
      g+=($3!="PASS"&&$4=="PASS"); l+=($3=="PASS"&&$4!="PASS"&&$4!="NOPLAN")}
      END{printf "replay tag=%s prg=%s shard=%s qs=%d base_pass=%d pass=%d gained=%d lost=%d noplan=%d\n",t,p,s,n,b,v,g,l,np}' "$O/shard.$i.tsv"
done
[ "$N" -gt 0 ] || { echo "plan-replay: no $ITER run dirs on $(hostname)" >&2; exit 3; }

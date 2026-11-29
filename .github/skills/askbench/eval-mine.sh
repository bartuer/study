#!/usr/bin/env bash
# eval-mine.sh -- plan 74 B1/B2/B3: mine the 1224 microcosmo cases into the EVAL ring, sharded.
#   eval-mine.sh --shard i/N [-j J] [--top T]
#       cases k with k % N == i-1 of the sorted case dirs (same split as join-mine --all)
#       -> join-mine -> join-gold (+B2 class call) -> ask-pick --challenge --quota T
#       -> $EV/shard.<i>/{questions.jsonl,jgold/,joins/}; every row carries
#          case (= id) and qclass (D3: negative|agg|multi-file|xtype|norm-join|join).
#       jgold-cache is $EV/jgold-cache (shared by all shards): pulled from the hub
#       before and pushed back after, so a rerun on any box is 0 model calls.
#   eval-mine.sh --merge [--rsync]
#       pull every shard.<i>/ from its box (hub copy), cat shard.*/questions.jsonl ->
#       $EV/questions.jsonl, print the D3 class table; --rsync pushes $EV to DATA_BOXES.
# Env: ASKBENCH_EVAL (/workspace/askbench-eval), EVAL_HUB (box holding e1224, default c13;
#      the hub itself skips the sync), DATA_BOXES (rsync targets of --merge --rsync),
#      ASKBENCH_CASES, ASKBENCH_JMODEL, ASKBENCH_CLASSES=0 (no B2 class call).
# Exit: 0 ok; 1 a stage failed; 2 usage.
set -uo pipefail
. "$(dirname "${BASH_SOURCE[0]}")/lib.sh"
EV="${ASKBENCH_EVAL:-/workspace/askbench-eval}/e1224"
HUB="${EVAL_HUB:-c13}"
DATA_BOXES="${DATA_BOXES:-cj00 cj01 cj02 cj03 cj04 cj05 cj06 cj07 cj08 cj09 cj10 cj11 c12}"
J=$(( $(nproc) )); JG=6; TOP=3; SHARD=""; MERGE=0; RS=0
while [ $# -gt 0 ]; do
  case $1 in
    --shard) SHARD=$2; shift 2 ;;
    -j) J=$2; shift 2 ;;
    --jg) JG=$2; shift 2 ;;
    --top) TOP=$2; shift 2 ;;
    --merge) MERGE=1; shift ;;
    --rsync) RS=1; shift ;;
    -h|--help) sed -n '2,17p' "$0"; exit 0 ;;
    *) echo "usage: eval-mine.sh --shard i/N [-j J] [--top T] | --merge [--rsync]" >&2; exit 2 ;;
  esac
done
me=$(hostname | tr A-Z a-z); hubhn=$(ssh -G "$HUB" 2>/dev/null | awk '/^hostname /{print tolower($2)}')
# the hub alias resolves to an IP (c13 -> 10.30.5.157): this box IS the hub when it owns that address
on_hub() { [[ " $(hostname -I 2>/dev/null) " == *" $hubhn "* ]] || [[ "$hubhn" == "$me"* ]]; }
RSH=(rsync -a -e "ssh -o BatchMode=yes -o ConnectTimeout=20")
mkdir -p "$EV/jgold-cache"

if [ "$MERGE" = 1 ]; then
  ls -d "$EV"/shard.* >/dev/null 2>&1 || { echo "eval-mine: no $EV/shard.*" >&2; exit 1; }
  # re-tag with the current qclass rule (shards mined under an older precedence stay valid)
  cat "$EV"/shard.*/questions.jsonl | python3 -c '
import json, sys; sys.path.insert(0, sys.argv[1]); import ask_pick as ap
for l in sys.stdin:
    q = json.loads(l); j = q["join"]
    q["qclass"] = ap.qclass(dict(j, sql=j.get("sql")), j); print(json.dumps(q))' "$AB_HOME" \
    > "$EV/questions.jsonl.tmp" && mv "$EV/questions.jsonl.tmp" "$EV/questions.jsonl"
  jq -sr --arg s "$(ls -d "$EV"/shard.* | wc -l)" '"MERGE shards=\($s) questions=\(length) cases=\([.[].case]|unique|length)",
     (length as $n | group_by(.qclass)[] | "  \(.[0].qclass) \(length) \((length*1000/$n|round)/10)%")' "$EV/questions.jsonl"
  if [ "$RS" = 1 ]; then
    ok=0; n=0
    for b in $DATA_BOXES; do
      n=$((n+1))
      if ssh -o BatchMode=yes -o ConnectTimeout=20 "$b" "mkdir -p '$EV'" && "${RSH[@]}" "$EV/" "$b:$EV/"; then
        c=$(ssh -o BatchMode=yes "$b" "wc -l < '$EV/questions.jsonl'"); echo "rsync $b ok questions=$c"; ok=$((ok+1))
      else echo "rsync $b FAIL"; fi
    done
    echo "RSYNC boxes=$n ok=$ok"; [ "$ok" = "$n" ] || exit 1
  fi
  exit 0
fi

[[ "$SHARD" =~ ^([0-9]+)/([0-9]+)$ ]] || { echo "eval-mine: need --shard i/N" >&2; exit 2; }
I=${BASH_REMATCH[1]}; N=${BASH_REMATCH[2]}
OUT="$EV/shard.$I"; mkdir -p "$OUT"
ln -sfn ../jgold-cache "$OUT/jgold-cache"
export ASKBENCH_OUT="$OUT"
on_hub || "${RSH[@]}" "$HUB:$EV/jgold-cache/" "$EV/jgold-cache/" 2>/dev/null \
  || echo "eval-mine: cache pull from $HUB failed (continuing, cold cache)" >&2
find "$AB_CASES" -mindepth 1 -maxdepth 1 -type d -printf '%f\n' | LC_ALL=C sort \
  | awk -v i="$I" -v n="$N" '(NR-1) % n == i-1' > "$OUT/cases.txt"
nc=$(wc -l < "$OUT/cases.txt"); t0=$(date +%s); rc=0
echo "SHARD $I/$N cases=$nc box=$me out=$OUT"
# M6 heartbeat: one status line per shard on the HUB ($EV/progress/shard.I.json) every
# ASKBENCH_BEAT s, so the hub is the single progress ledger (was: local until the end).
beat() { local st=mine; [ -s "$OUT/join-mine.log" ] && st=gold; [ -s "$OUT/ask-pick.log" ] && st=pick
  [ -s "$OUT/questions.jsonl" ] && st=done
  local jg; jg=$(grep -c . "$OUT/join-gold.log" 2>/dev/null || echo 0)
  local q; q=$(cat "$OUT/questions.jsonl" 2>/dev/null | wc -l)
  local line; line=$(printf '{"shard":%s,"n":%s,"box":"%s","pid":%s,"stage":"%s","cases":%s,"jgold_lines":%s,"q":%s,"ts":"%s"}' \
    "$I" "$N" "$me" "$$" "$st" "$nc" "$jg" "$q" "$(date -u +%FT%TZ)")
  if on_hub; then mkdir -p "$EV/progress"; echo "$line" > "$EV/progress/shard.$I.json"
  else echo "$line" | ssh -o BatchMode=yes -o ConnectTimeout=10 "$HUB" "mkdir -p '$EV/progress' && cat > '$EV/progress/shard.$I.json'" 2>/dev/null; fi; }
( while sleep "${ASKBENCH_BEAT:-120}"; do beat; done ) & BEAT_PID=$!
trap 'kill $BEAT_PID 2>/dev/null; beat' EXIT
beat
xargs -a "$OUT/cases.txt" python3 "$AB_HOME/join_mine.py" -j "$J" > "$OUT/join-mine.log" 2>&1 || rc=1
t1=$(date +%s); echo "join-mine rc=$rc with_joins=$(awk '$3>0' "$OUT/join-mine.log" | grep -vc '^join-mine') s=$((t1-t0))"
python3 "$AB_HOME/join_gold.py" --cases "$OUT/cases.txt" -j "$JG" > "$OUT/join-gold.log" 2>&1 || rc=1
t2=$(date +%s); echo "$(tail -1 "$OUT/join-gold.log") s=$((t2-t1))"
rm -f "$OUT/questions.jsonl"
python3 "$AB_HOME/ask_pick.py" --challenge --quota "$TOP" --cases "$OUT/cases.txt" > "$OUT/ask-pick.log" 2>&1 || rc=1
echo "$(tail -1 "$OUT/ask-pick.log") s=$(( $(date +%s)-t2 ))"
jq -sr '"SHARD '"$I"' questions=\(length) cases=\([.[].case]|unique|length) " +
        (group_by(.qclass) | map("\(.[0].qclass)=\(length)") | join(" "))' "$OUT/questions.jsonl"
if ! on_hub; then
  ssh -o BatchMode=yes -o ConnectTimeout=20 "$HUB" "mkdir -p '$EV'" \
    && "${RSH[@]}" --exclude jgold-cache "$OUT/" "$HUB:$OUT/" \
    && "${RSH[@]}" "$EV/jgold-cache/" "$HUB:$EV/jgold-cache/" \
    && echo "PUSH $HUB:$OUT ok" || { echo "PUSH $HUB FAIL" >&2; rc=1; }
fi
exit $rc

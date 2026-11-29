#!/usr/bin/env bash
# triage.sh -- plan 74 D1/D2: classify every non-PASS ledger row, dedupe into issues.
# usage: triage.sh ITER [--no-post] [--min N]
#   ITER  name (or abs dir) under ${ASKBENCH_EVAL:-/workspace/askbench-eval}/; reads <ITER>/ledger.jsonl
#   D1: per non-PASS row whose why is empty/"untriaged": run prg/prg-ask-why.sh (70/T1, reused,
#       no second classifier) on the row's kept run dir (.run = <path>@<box>; a dir missing here
#       is rsynced from <box> first: its case dir, so ../../{jgold.json,questions.jsonl} come
#       along), write <run>/why.json and set .why = class (pick-miss|join-miss|filter-miss|
#       grader-suspect; "untriaged" stays only when the run dir is unreachable -> exit 1).
#       ledger.jsonl is rewritten in place (atomic mv); why.json makes a ledger.sh rerun agree.
#   D2: per prg class with >= N rows (default 10) post ONE issue to=prg, Context format
#         prg class=<c> n=<rows> iter=<it> sample=<case/q,case/q,case/q> ledger=<path>@<box>
#       grader-suspect rows: ONE issue to=grader per (iter, sub) (G lane reads rows from ledger):
#         grader class=<wrong-gold|wrong-verdict|wrong-score> n= iter= sample=.. ledger=<path>@<box>
#       ERROR rows (grade-l2 gave no grade) -> why=grader-suspect, sub=wrong-score, no classifier.
#       never a second issue for the same (iter,class) / (iter,case,q): the room is checked first.
#   --no-post prints the issue lines instead of posting.  Model-free.
# Exit 0 = no untriaged non-PASS row left; 1 = some left; 2 = usage.
set -uo pipefail
H="$(cd "$(dirname "$0")" && pwd)"; WHY="$H/../prg/prg-ask-why.sh"
EV="${ASKBENCH_EVAL:-/workspace/askbench-eval}"; BOX="${FLEET_BOX:-$(hostname -s)}"
[ $# -ge 1 ] || { sed -n '2,19p' "$0" >&2; exit 2; }
IT=$1; shift; case $IT in /*) D=$IT; IT=$(basename "$IT");; *) D="$EV/$IT";; esac
POST=1; MIN=10
while [ $# -gt 0 ]; do case $1 in --no-post) POST=0; shift;; --min) MIN=$2; shift 2;; *) exit 2;; esac; done
L="$D/ledger.jsonl"; [ -s "$L" ] || { echo "triage: no ledger $L" >&2; exit 2; }
me=$(hostname | tr A-Z a-z)
# ---- D1 ----------------------------------------------------------------------
T=$(mktemp "$L.XXXX"); left=0; n=0
while IFS= read -r row; do
  v=$(jq -r .verdict <<<"$row"); w=$(jq -r '.why // ""' <<<"$row")
  if [ "$v" = PASS ] || { [ -n "$w" ] && [ "$w" != untriaged ]; }; then echo "$row" >> "$T"; continue; fi
  run=$(jq -r .run <<<"$row"); R=${run%@*}; b=${run##*@}; [ "$b" = "$run" ] && b=$BOX
  if [ ! -f "$R/grade.l2.json" ] && [ "$b" != "$BOX" ] && [[ "$me" != "$b"* ]]; then
    CD=$(dirname "$(dirname "$R")"); mkdir -p "$CD"
    rsync -a -e "ssh -o BatchMode=yes -o ConnectTimeout=20" "$b:$CD/" "$CD/" 2>/dev/null \
      || rsync -a -e "ssh -o BatchMode=yes -o ConnectTimeout=20" "${b}wsl:$CD/" "$CD/" 2>/dev/null
  fi
  c=""
  if [ "$v" = ERROR ]; then  # grader produced no grade (timeout / arg-list overflow): grader lane
    jq -n --arg r "$R" '{class:"grader-suspect",sub:"wrong-score",why:"grade-l2 ERROR (no grade)",run:$r}' > "$R/why.json" 2>/dev/null
    n=$((n+1)); jq -c '.why="grader-suspect"' <<<"$row" >> "$T"; continue
  fi
  if [ -f "$R/grade.l2.json" ] && j=$(bash "$WHY" "$R" 2>/dev/null) && [ -n "$j" ]; then
    # wrong-verdict only means "every gold VALUE is somewhere in prg cells"; a FAIL from an
    # explicit grade-l2 rule is still a prg miss: unrelated:<n> cells -> prg read a file the
    # gold marks unrelated (pick-miss); single-source: per-file recall 0 -> partner file not
    # addressed (join-miss).  Measured iter1 shard 1: 88+17 of 105 "wrong-verdict" rows.
    gw=$(jq -r '.why // ""' "$R/grade.l2.json")
    if [ "$(jq -r '.sub // ""' <<<"$j")" = wrong-verdict ]; then
      case $gw in unrelated:*) j=$(jq -c --arg e "$gw" '.class="pick-miss"|.sub="over-pick"|.evidence="grade-l2 rule: "+$e' <<<"$j");;
        single-source:*) j=$(jq -c --arg e "$gw" '.class="join-miss"|.sub="single-source"|.evidence="grade-l2 rule: "+$e' <<<"$j");; esac
    fi
    echo "$j" > "$R/why.json"; c=$(jq -r '.class // empty' <<<"$j")
  fi
  if [ -n "$c" ] && [ "$c" != pass ]; then n=$((n+1)); jq -c --arg c "$c" '.why=$c' <<<"$row" >> "$T"
  else left=$((left+1)); echo "triage: untriaged $run${c:+ (class=$c)}" >&2; echo "$row" >> "$T"; fi
done < "$L"
mv "$T" "$L"
echo "triage iter=$IT classified=$n untriaged=$left ledger=$L"
jq -sr 'map(select(.verdict!="PASS"))|group_by(.why)|.[]|"  \(.[0].why)\t\(length)"' "$L"
# ---- D2 ----------------------------------------------------------------------
seen=$(room -c core read --peek --all 2>/dev/null | jq -r 'select(.kind=="issue")|.body' 2>/dev/null)
post() {  # post TO KEY BODY
  if grep -F -- "$2" <<<"$seen" | grep -qF -- "iter=$IT"; then echo "  (already open) $3"; return; fi
  if [ "$POST" = 1 ]; then room -c core post issue "$3" --to "$1" --wi 74/D >/dev/null && echo "  posted to=$1: $3"
  else echo "  to=$1: $3"; fi
}
jq -sc --argjson m "$MIN" 'map(select(.verdict!="PASS" and .why!="untriaged" and .why!="grader-suspect"))
  | group_by(.why)[] | select(length>=$m) | {c:.[0].why, n:length, s:([.[:3][]|"\(.case)/\(.q)"]|join(","))}' "$L" |
while IFS= read -r g; do
  c=$(jq -r .c <<<"$g")
  post prg "prg class=$c " "prg class=$c n=$(jq -r .n <<<"$g") iter=$IT sample=$(jq -r .s <<<"$g") ledger=$L@$BOX"
done
# grader-suspect: ONE issue per (iter, sub) -- per-row would be ~1 msg/row at fleet scale; the
# G lane reads every row from the ledger (select(.why=="grader-suspect")) + <run>/why.json .sub
jq -c 'select(.verdict!="PASS" and .why=="grader-suspect")|{case,q,run}' "$L" | while IFS= read -r r; do
  R=$(jq -r '.run|sub("@[^@]*$";"")' <<<"$r")
  jq -c --arg s "$(jq -r '.sub // "wrong-verdict"' "$R/why.json" 2>/dev/null || echo wrong-verdict)" '.sub=($s|if .=="" then "wrong-verdict" else . end)' <<<"$r"
done | jq -sc 'group_by(.sub)[] | {s:.[0].sub, n:length, x:([.[:3][]|"\(.case)/\(.q)"]|join(","))}' |
while IFS= read -r g; do
  s=$(jq -r .s <<<"$g")
  post grader "grader class=$s " "grader class=$s n=$(jq -r .n <<<"$g") iter=$IT sample=$(jq -r .x <<<"$g") ledger=$L@$BOX rows: select(.why==\"grader-suspect\"), sub in <run>/why.json"
done
[ "$left" -eq 0 ]

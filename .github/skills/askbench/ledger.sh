#!/usr/bin/env bash
# ledger.sh -- plan 74 A1: kept run dir(s) -> D4 ledger rows (one JSON line per question).
# usage: ledger.sh [--iter IT] [--box B] [--ledger FILE] RUN_DIR...
#   RUN_DIR = a kept run dir holding grade.l2.json + answer.json (ask.sh ASKBENCH_KEEP=1 layout
#   <review>/<id>/<cN>/run.<ts>/, or eval-run.sh shard.<i>/<id>/<cN>/run.<ts>/).
# row: {iter,case,q,class,verdict,recall,why,prg_sha,grade_sha,box,run}
#   class     = D3 question class: questions.jsonl .qclass, else derived from .join
#               (negative > agg > multi-file > norm-join > xtype > join.class)
#   why       = <RUN_DIR>/why.json .class (prg-ask-why.sh, 70/T1) when present, else
#               "pass" on PASS, else "untriaged" (triage.sh, 74/D, fills it)
#   prg_sha   = answer.json .prg_sha, else $PRG_SHA, else last commit of skills/prg at the
#               run.<ts> time (git log --before), else HEAD of skills/prg
#   grade_sha = same rule over skills/askbench (grade-l2.sh) with $GRADE_SHA
#   arm/model/calls/wall_s = <RUN_DIR>/arm.json when present (eval-run.sh ASKBENCH_ARM=agent, plan 76 B1)
#   box/run   = --box (default $FLEET_BOX or hostname -s); run = <abs RUN_DIR>@<box>
# Appends to --ledger FILE (mkdir -p its dir); stdout otherwise.  Model-free.
# Exit 0 = every RUN_DIR wrote a row; 1 = some RUN_DIR lacked grade.l2.json; 2 = usage.
set -uo pipefail
H="$(cd "$(dirname "$0")" && pwd)"; GIT="$H/../../.."
IT=""; BOX="${FLEET_BOX:-$(hostname -s)}"; OUT=""
while [ $# -gt 0 ]; do case $1 in
  --iter) IT=$2; shift 2;; --box) BOX=$2; shift 2;; --ledger) OUT=$2; shift 2;;
  -h|--help) sed -n '2,16p' "$0"; exit 0;; --) shift; break;; -*) echo "ledger: bad flag $1" >&2; exit 2;; *) break;; esac; done
[ $# -ge 1 ] || { sed -n '2,16p' "$0" >&2; exit 2; }
[ -n "$OUT" ] && mkdir -p "$(dirname "$OUT")"
sha_at() {  # sha_at DIR TS(YYYYmmddTHHMMSSZ|"") -> short sha of last commit touching DIR
  local b=""; [[ $2 =~ ^([0-9]{4})([0-9]{2})([0-9]{2})T([0-9]{2})([0-9]{2})([0-9]{2})Z$ ]] &&
    b="--before=${BASH_REMATCH[1]}-${BASH_REMATCH[2]}-${BASH_REMATCH[3]}T${BASH_REMATCH[4]}:${BASH_REMATCH[5]}:${BASH_REMATCH[6]}Z"
  git -C "$GIT" log -1 --format=%h ${b:+"$b"} -- "$1" 2>/dev/null; }
rc=0
for R in "$@"; do
  R=$(readlink -f "$R"); G="$R/grade.l2.json"; A="$R/answer.json"
  [ -f "$G" ] || { echo "ledger: no grade.l2.json in $R" >&2; rc=1; continue; }
  ts=$(basename "$R" | sed -n 's/^run\.//p')
  Q=""; for d in "$R/.." "$R/../.." "$R/../../.."; do [ -f "$d/questions.jsonl" ] && { Q=$(readlink -f "$d/questions.jsonl"); break; }; done
  ps=$(jq -r '.prg_sha // empty' "$A" 2>/dev/null); ps=${ps:-${PRG_SHA:-$(sha_at .github/skills/prg "$ts")}}
  gs=${GRADE_SHA:-$(sha_at .github/skills/askbench "$ts")}
  W="null"; [ -f "$R/why.json" ] && W=$(jq -c '.class // null' "$R/why.json")
  ARM='{}'; [ -s "$R/arm.json" ] && ARM=$(jq -c '{arm, model, calls, wall_s, e429:(.e429 // 0), s429:(.s429 // 0)}' "$R/arm.json" 2>/dev/null || echo '{}')
  jq -c --arg it "$IT" --arg box "$BOX" --arg run "$R@$BOX" --arg ps "${ps:-unknown}" --arg gs "${gs:-unknown}" \
     --argjson w "$W" --argjson arm "$ARM" --slurpfile qs "${Q:-/dev/null}" '
    . as $g | ([$qs[] | select(.id==$g.id and .qid==$g.qid)] | last) as $q
    | ($q.join // {}) as $j | ($j.class // "") as $jc
    | {iter: $it, case: .id, q: .qid,
       class: ($q.qclass // (if $q == null then "unknown"
                elif ($q.negative // false) then "negative"
                elif (($j.sql // "") | test("GROUP BY|SUM\\(|COUNT\\(|AVG\\("; "i")) then "agg"
                elif (($j.files // []) | length) >= 3 then "multi-file"
                elif ($jc | test("norm")) then "norm-join"
                elif ($jc | test("xtype")) then "xtype"
                elif $jc != "" then $jc else "single" end)),
       verdict, recall,
       why: ($w // (if .verdict == "PASS" then "pass" else "untriaged" end)),
       why_grade: (.why // null),
       prg_sha: $ps, grade_sha: $gs, box: $box, run: $run} + $arm' "$G" \
    >> "${OUT:-/dev/stdout}" || rc=1
done
exit $rc

#!/usr/bin/env bash
# ask.sh -- one askbench case, one command: the `/prg ask <case>` entry point.
# usage: ask.sh KEY [QID|"free question"]      |  ask.sh ls   (numbered bench cases)
#   KEY   01 | #1 (Nth case of `ask.sh ls`) | t13097v2 | 13097 | 13097v2
#         | soc-33-9021.00_task-13097_v2 | any unique substring of a case dir name
#         | <review>/<id>/ (askbench-review case folder: its questions+jgold) | <review>/ (all)
#   QID   q1|q2|q3 -> only that question; a quoted sentence -> ask it (no gold, no grade)
# Per question: prg-ask.sh (model intent unless PRG_ASK_NO_MODEL=1) -> grade-l2.sh -> show.sh,
# then one summary line per question.  Missing gold / questions are built on first use
# (gold.sh model-free; ask-pick.sh = the one cached model call).
# Each answer records intent.by = model|keyword (keyword when the proxy is unreachable).
# ASKBENCH_KEEP=1 (review folder only, plan 70 R1): copy each question's ask_dir (NN.sql,
#   answer.json, raw.*) + grade.l2.json into <review>/<id>/<qid>/run.<ts>/{ask/,grade.l2.json}
#   and print the R2 line `run case= q= verdict= recall= files=<prg>|<gold> run=<path>@<box>`.
# env: PRG_ASK_NO_MODEL, ASKBENCH_RUN (default ~/.cache/askbench/run), ASK_N (show lines, 8).
# Exit 0 when every graded question is L2 PASS, 1 otherwise, 2 usage/unknown case.
set -uo pipefail
# ---- review case folder (plan 73 K: review-set.sh output, see
#      fix.archive/askbench.review-case-folder.md): KEY = <iter>/<id>/ holding
#      questions.jsonl + jgold.json.  Grade against THAT folder's questions/gold
#      in a scratch ASKBENCH_OUT (git-tracked out/ untouched); a dir of case
#      folders (iter1/) runs every case.  Results land in $ASKBENCH_RUN as usual.
if [ -d "${1:-}" ] && [ ! -d "$1/files" ]; then
  if [ ! -f "$1/questions.jsonl" ]; then
    rc=0; for d in "$1"/*/; do [ -f "$d/questions.jsonl" ] && { "$0" "${d%/}" "${@:2}" || rc=1; }; done; exit $rc
  fi
  RV=$(readlink -f "$1"); H="$(cd "$(dirname "$0")" && pwd)"
  S=$(mktemp -d /tmp/ask-review.XXXXXX)
  for f in cases.tsv utter.tsv traps.txt gold cases.by-id qcache jgold-cache; do
    [ -e "$H/out/$f" ] && ln -s "$H/out/$f" "$S/$f"; done
  cp "$RV/questions.jsonl" "$S/questions.jsonl"
  export ASKBENCH_OUT=$S PRG_ASK_NO_MODEL=${PRG_ASK_NO_MODEL:-1} ASKBENCH_REVIEW=$RV
  echo "== review folder $RV (gold: jgold.json; old grade: <qid>/grade.l2.json)"
  "$0" "$(jq -r .id "$S/questions.jsonl" | head -1)" "${@:2}"; rc=$?
  for g in "$RV"/c*/grade.l2.json; do [ -f "$g" ] && printf 'was  %s\t%s\trecall=%s\n' \
    "$(basename "$(dirname "$g")")" "$(jq -r .verdict "$g")" "$(jq -r .recall "$g")"; done
  rm -rf "$S"; exit $rc
fi
. "$(dirname "$0")/lib.sh"
PRG="$AB_HOME/../prg"
[ $# -ge 1 ] || { sed -n '2,10p' "$0" >&2; exit 2; }
KEY=$1; ARG=${2:-}
# numbered list = the cases that have bench questions (out/questions.jsonl), id order
bench_ids() { jq -r .id "$AB_OUT/questions.jsonl" 2>/dev/null | sort -u; }
if [ "$KEY" = ls ]; then
  bench_ids | while read -r i; do n=$((${n:-0}+1)); printf '%02d  %s  %s\n' "$n" "$i" \
    "$(jq -r --arg i "$i" 'select(.id==$i)|.qid' "$AB_OUT/questions.jsonl" | paste -sd,)"; done
  exit 0
fi
if [[ $KEY =~ ^(0|#)0*([0-9]+)$ ]]; then
  KEY=$(bench_ids | sed -n "${BASH_REMATCH[2]}p")
  [ -n "$KEY" ] || { echo "ask: no bench case #${BASH_REMATCH[2]} -- see: ask.sh ls" >&2; exit 2; }
fi

# ---- resolve KEY -> case dir + id ------------------------------------------
C=$(ab_case "$KEY" 2>/dev/null) || C=""
if [ -z "$C" ]; then
  if [[ $KEY =~ ^t?([0-9]+)(v[0-9]+)?$ ]]; then pat="_task-${BASH_REMATCH[1]}_${BASH_REMATCH[2]}"; else pat="$KEY"; fi
  mapfile -t M < <(ls -d "$AB_CASES"/*/ | grep -F -- "$pat" | sed 's:/$::')
  [ ${#M[@]} -eq 1 ] && C=${M[0]}
  if [ ${#M[@]} -gt 1 ]; then
    # several versions of one task: list them with their short ids
    echo "ask: '$KEY' matches ${#M[@]} cases -- pick one:" >&2
    for d in "${M[@]}"; do printf '  %s  %s\n' "$(ab_id "$(basename "$d")")" "$(basename "$d")" >&2; done
    exit 2
  fi
fi
[ -n "$C" ] && [ -d "$C/files" ] || { echo "ask: no case for '$KEY' under $AB_CASES" >&2; exit 2; }
ID=$(ab_id "$(basename "$C")")
mkdir -p "$AB_RUN"
echo "== $ID  $(basename "$C")"

# ---- free-text question: answer only ----------------------------------------
if [ -n "$ARG" ] && ! [[ $ARG =~ ^[qc][0-9]+$ ]]; then
  D="$AB_RUN/$ID.adhoc"; mkdir -p "$D"
  "$PRG/prg-ask.sh" "$C/files" "$ARG" > "$D/answer.json" </dev/null || { echo "ask: prg-ask failed" >&2; exit 1; }
  jq -r '"intent=\(.intent.by) terms=\(.intent.slots.term|join(",")) task=\(.intent.slots.task|join(","))  sql=\(.sql|length) cells=\(.cells|length) tokens=\(.token_stream|length) uncovered=\(.uncovered|length) ms=\(.timing_ms.total)",
         (.sql[]|"  \(.sql_file) rows=\(.rows_total) trunc=\(.truncated)  \(.sql)"),
         (.cells[:'"${ASK_N:-8}"'][]|"  \(.file)!\(.sheet)!\(.a) = \(.v)"),
         (.token_stream[:'"${ASK_N:-8}"'][]|"  [\(.arm)] \(.file):\(.line)  \(.text // "" | .[0:120])"),
         (.uncovered[]|"  uncovered \(.file): \(.why)"),
         "answer=\(.ask_dir)/answer.json"' "$(ab_flat "$D/answer.json" "$D")"
  exit 0
fi

# ---- benchmark questions: build gold / questions on first use ----------------
[ -f "$AB_OUT/gold/$ID.json" ] || "$AB_HOME/gold.sh" "$C" >/dev/null || exit 2
grep -q "\"id\": *\"$ID\"" "$AB_OUT/questions.jsonl" 2>/dev/null || "$AB_HOME/ask-pick.sh" "$C" >/dev/null || exit 2
mapfile -t QS < <(jq -c --arg id "$ID" --arg q "$ARG" 'select(.id==$id and ($q=="" or .qid==$q))' "$AB_OUT/questions.jsonl")
[ ${#QS[@]} -gt 0 ] || { echo "ask: no question ${ARG:-} for $ID" >&2; exit 2; }

RC=0; SUM=""; RUNL=""
for row in "${QS[@]}"; do
  QID=$(jq -r .qid <<<"$row"); Q=$(jq -r .query <<<"$row")
  A=$(mktemp); "$PRG/prg-ask.sh" "$C/files" "$Q" > "$A" </dev/null || { echo "ask: prg-ask failed on $QID" >&2; RC=1; continue; }
  "$AB_HOME/grade-l2.sh" "$A" "$ID" "$QID" > /dev/null; g=$?; [ $g -eq 0 ] || RC=1; rm -f "$A"
  echo; echo "### $QID [intent=$(jq -r .intent.by "$AB_RUN/$ID.$QID/answer.json")]: $Q"
  "$AB_HOME/show.sh" "$ID.$QID" "${ASK_N:-8}"
  if [ "${ASKBENCH_KEEP:-0}" = 1 ] && [ -n "${ASKBENCH_REVIEW:-}" ]; then
    RD="$ASKBENCH_REVIEW/$QID/run.$(date -u +%Y%m%dT%H%M%SZ)"; mkdir -p "$RD/ask"
    G="$AB_RUN/$ID.$QID"; AD=$(jq -r '.ask_dir // empty' "$G/answer.json")
    [ -d "$AD" ] && cp -r "$AD"/. "$RD/ask/"
    cp "$G/grade.l2.json" "$G/answer.json" "$RD/" 2>/dev/null; cp "$G/answer.json" "$RD/ask/answer.json" 2>/dev/null
    RUNL+=$(jq -r --arg c "$(basename "$ASKBENCH_REVIEW")" --arg q "$QID" --arg r "$RD@${FLEET_BOX:-$(hostname -s)}" \
      --argjson gf "$(jq -c --arg q "$QID" 'select(.qid==$q)|.join.files // []' "$ASKBENCH_REVIEW/questions.jsonl")" \
      --argjson pf "$(jq -c '[.sql[]?.file // empty]|unique' "$G/answer.json")" \
      '"run case=\($c) q=\($q) verdict=\(.verdict) recall=\(.recall) files=\($pf|join(","))|\($gf|join(",")) run=\($r)"' "$G/grade.l2.json")$'\n'
  fi
  # one `verdict=` per question on stdout (74/E test_tool greps it): the R2 run line
  # carries it in KEEP mode, this summary line otherwise -- never both.
  VK=verdict=; [ -n "${RUNL:-}" ] && VK=
  SUM+=$(jq -r --arg q "$QID" --arg vk "$VK" '"\($q)\t\($vk)\(.verdict)\trecall=\(.recall)\treplay=\(.replay)\t\(.why // "" | tostring | .[0:100])"' "$AB_RUN/$ID.$QID/grade.l2.json")$'\n'
done
echo; echo "== summary $ID (run dir $AB_RUN)"; printf '%s' "$SUM" "${RUNL:-}"
exit $RC

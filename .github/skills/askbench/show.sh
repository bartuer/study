#!/usr/bin/env bash
# show.sh -- plan 73 F.2 (G6): one-screen debug of one graded case.
# usage: show.sh ID[.QID] [N]     N = max lines per section (default 8)
# Reads $AB_RUN/<id>[.<qid>]/{answer.json,grade.l2.json,grade.l3.json} (written by
# grade-l2.sh / grade-l3.sh) and the case's bin2md *.prg.jsonl.  Sections:
#   STREAM  file.prg.jsonl:line for each gold addr, then each answer addr (deciding first)
#   SQL     ask_dir/NN.sql (or .sql[]) with rows_total
#   CELLS   answer cells file!sheet!A1 = v, grouped by role
#   GRADE   l2 / l3 verdicts with the deciding check + address
# Model-free, read-only.
set -uo pipefail
export LC_ALL=C
. "$(dirname "$0")/lib.sh"
[ $# -ge 1 ] || { sed -n '2,10p' "$0" >&2; exit 2; }
KEY=$1 N=${2:-8}
ID=${KEY%%.*}
C=$(ab_case "$ID") || { echo "show: unknown id $ID" >&2; exit 2; }
D="$AB_RUN/$KEY"
[ -d "$D" ] || D=$(ls -d "$AB_RUN/$ID" "$AB_RUN/$ID".* 2>/dev/null | head -1)
[ -n "$D" ] && [ -f "$D/answer.json" ] || { echo "show: no run for $KEY under $AB_RUN (run grade-l2.sh first)" >&2; exit 1; }
A="$D/answer.json"; A0=$A; ST=$(mktemp -d); trap 'rm -rf "$ST"' EXIT; A=$(ab_flat "$A" "$ST")   # 53 M.2b (A0 = on-disk path)
G2="$D/grade.l2.json" G3="$D/grade.l3.json" GOLD="$AB_OUT/gold/$ID.json"
F="$C/files"
role() { jq -r --arg f "$1" '[.files[]|select(.filename==$f)|.role][0] // "undeclared"' "$C/meta.json"; }

echo "== $KEY  case=$(basename "$C")  run=$D"
echo "== STREAM (bin2md file:line per address)"
# addr list: gold first, then the l2 deciding addr's file, then answer cells (unrelated first)
{
  [ -s "$GOLD" ] && jq -r '.[]|.fid as $f|.addr[]|select(.a)|["gold \($f)",.file,.sheet,.a]|@tsv' "$GOLD"
  jq -r --slurpfile m "$C/meta.json" '
    ($m[0].files|map({key:.filename,value:.role})|from_entries) as $r
    | [.cells[]|select(.a)] | sort_by(if $r[.file]=="unrelated" then 0 else 1 end)
    | unique_by([.file,.sheet,.a]) | sort_by(if $r[.file]=="unrelated" then 0 else 1 end)
    | .[]|["ans \($r[.file] // "undeclared")",.file,.sheet,.a]|@tsv' "$A" | head -n "$N"
} | while IFS=$'\t' read -r tag file sheet a; do
  j="$F/$file.prg.jsonl"
  ln=$(grep -n -F "\"a\":\"$a\"" "$j" 2>/dev/null | grep -F "\"s\":\"$sheet\"" | head -1)
  if [ -n "$ln" ]; then
    printf '%-16s %s!%s!%s  %s:%s  %s\n' "$tag" "$file" "$sheet" "$a" "$(basename "$j")" "${ln%%:*}" \
      "$(jq -rc '"v=\(.v // "")" + (if .f then " f==\(.f)" else "" end)' <<<"${ln#*:}" | cut -c1-60)"
  else printf '%-16s %s!%s!%s  NOT IN STREAM\n' "$tag" "$file" "$sheet" "$a"; fi
done

echo "== SQL"
ask=$(jq -r '.ask_dir // empty' "$A")
jq -r '.sql|to_entries[]|.value as $s
  | if ($s|type)=="string" then "\(.key)  \($s)" else
    "-- \($s.sql_file // .key)  rows=\($s.rows_total // "?")\(if $s.truncated then " TRUNC" else "" end)  \($s.file // "")\n\($s.sql);" end' "$A"
[ -n "$ask" ] && echo "   ask_dir=$ask"

echo "== CELLS ($(jq '.cells|length' "$A") total)"
jq -r --slurpfile m "$C/meta.json" '
  ($m[0].files|map({key:.filename,value:.role})|from_entries) as $r
  | .cells|group_by(.file)[]
  | ($r[.[0].file] // "undeclared") as $ro
  | "  [\($ro)] \(.[0].file)  \(length) cells",
    ([.[]|select(.a or .at)][:4][] | "     \(.file)!" + (if .a then "\(.sheet)!\(.a)" else "tbl\(.at.tbl)!r\(.at.r)c\(.at.c)" end) + " = \(.v|tostring|.[0:50])")' "$A" | head -n $((N*3))

echo "== FINAL JSON  $A0"
# the answer contract ctxcore consumes; token_stream is the bulk (100+ KB), so it
# is cut to N lines here unless ASK_JSON=full -- the file above is always whole.
if [ "${ASK_JSON:-}" = full ]; then jq . "$A"
else jq --argjson n "$N" '{intent, ask_dir,
      sql: [.sql[]|{sql_file, file, sheet, filter, rows_total, rows_returned, truncated, sql}],
      cells: [.cells[]|select(.col != "rowid")|{file, sheet, a, at, col, v}|with_entries(select(.value != null))],
      token_stream: (.token_stream[:$n] + (if (.token_stream|length) > $n
                     then ["... \(.token_stream|length - $n) more (ASK_JSON=full)"] else [] end)),
      uncovered, timing_ms}' "$A" \
  | jq -r 'to_entries as $e | "{", ($e|to_entries[] | .key as $i | .value
      | "  \(.key|tojson): " + (if (.value|type)=="array" and (.value|length)>0
          then "[\n" + (.value|map("    " + tojson)|join(",\n")) + "\n  ]" else (.value|tojson) end)
        + (if $i < ($e|length)-1 then "," else "" end)), "}"'; fi

echo "== GRADE"
if [ -f "$G2" ]; then
  jq -r '"  l2 \(.verdict)  \(.why)",
         "     per_source \(.per_source|tostring)  starting=\(.starting) refs=\(.refs) unrelated=\(.unrelated) recall=\(.recall) replay=\(.replay)",
         (.miss // [] | .[:3][] | "     miss \(.fid) \(.addr.file)\(if .addr.tbl != null then " tbl\(.addr.tbl) r\(.addr.r)c\(.addr.c)" else "!\(.addr.sheet // "")!\(.addr.a // .addr.line)" end)\(if .addr.v != null then " = \(.addr.v|tojson)" else "" end)")' "$G2"
else echo "  l2 (not graded)"; fi
if [ -f "$G3" ]; then
  jq -r '"  l3 \(.verdict // "?")  written=\(.written) cited=\(.cited) links=\(.links) f_shown=\(.f_shown) uncited=\(.uncited|length)",
         (.uncited // [] | .[:3][] | "     uncited \(.cell) = \(.v)")' "$G3"
else echo "  l3 (not graded)"; fi

#!/usr/bin/env bash
# prg-cite.sh -- one SQL over case.prg.db -> answer cells, EVERY source addressed.
#
# usage: prg-cite.sh DIR "SQL" [--q N]
#   DIR   a folder already run through `bin2md --corpus` (case.prg.db + schema.prg.json)
#   SQL   any SELECT; give EACH table you read a rowid column
#         (`SELECT o.rowid AS _row_o, s.rowid AS _row_s, o.item, s.carrier FROM ...`)
# stdout: one cell per line {q,file,sheet,a?|at?,v,col,src,ord} -- paste them
#         into answer.json .cells (jq -s).  No model call.
#
# WHY (plan 76 D1, 31 Sol32 agent sessions): the agent never used prg-ask.sh;
# it wrote its own `bin2md --query` JOIN and hand-copied cells.  bin2md puts
# `a` on the FIRST rowid table's columns only -- the second table's values come
# back unaddressed, so the agent dropped them (t12874v3, t10842cv, t12877cv,
# t1391v2: source queried, 0 cells cited -> per-file recall 0 -> FAIL).  This
# re-reads each rowid'd table by its own rowids in a single-table SELECT (where
# bin2md DOES address every cell), so a JOIN's every side is cited, only the
# rows the SQL returned, only the columns the SQL selected from that table.
#   xlsx   -> a:"C5" (bin2md, never arithmetic -- prg-addr.sh rule)
#   pdf/docx/csv table -> at:{tbl, r: rowid+hdr_row, c} (same as jq/ask-cells.jq)
# A table read WITHOUT a rowid column is reported on stderr (`uncited: T`) --
# its values are not evidence until you add `T.rowid AS _row_x`.
set -uo pipefail
export LC_ALL=C
[ $# -ge 2 ] || { sed -n '2,9p' "$0" >&2; exit 2; }
DIR=$1 SQL=$2; shift 2; Q=0
while [ $# -gt 0 ]; do case "$1" in --q) Q=$2; shift 2;; *) echo "prg-cite: unknown arg $1" >&2; exit 2;; esac; done
DB="$DIR/case.prg.db" SCHEMA="$DIR/schema.prg.json"
[ -s "$DB" ] && [ -s "$SCHEMA" ] || { echo "prg-cite: run bin2md --corpus $DIR first" >&2; exit 2; }

W=$(mktemp -d); trap 'rm -rf "$W"' EXIT
bin2md --query "$DB" "$SQL" > "$W/q" 2>"$W/err" || { echo "prg-cite: query failed: $(head -c 300 "$W/err")" >&2; exit 3; }

# per src table: the rowids it returned and the columns the SQL selected from it
jq -sc '(map(select(.r==1))) as $h
  | ([$h[]|select(.col=="rowid")|{key:.src, value:.c}]|from_entries) as $rid
  | [$h[]|select(.src != null and .col != "rowid")|{src, col}] | group_by(.src)
  | map({src:.[0].src, cols:(map(.col)|unique), ridc:$rid[.[0].src]})' "$W/q" > "$W/srcs"
jq -sc '[.[]|select(.r>1)|{key:"\(.r):\(.c)", value:.v}]|from_entries' "$W/q" > "$W/v"
rows=$(jq -s '[.[]|select(.r>1)|.r]|unique|length' "$W/q")
echo "prg-cite: q=$Q rows=$rows" >&2

jq -c '.[]' "$W/srcs" | while IFS= read -r s; do
  T=$(jq -r .src <<<"$s"); RC=$(jq -r '.ridc // empty' <<<"$s")
  if [ -z "$RC" ]; then echo "prg-cite: uncited: $T (no $T.rowid in the SELECT)" >&2; continue; fi
  IDS=$(jq -r --argjson rc "$RC" --slurpfile v "$W/v" '[$v[0]|to_entries[]|select(.key|endswith(":\($rc)"))|.value|select(.!=null and .!="")]|unique|join(",")' <<<"null")
  [ -n "$IDS" ] || continue
  META=$(jq -c --arg t "$T" '[.tables[]|select(.sqlname==$t)|{file, sheet, tbl, hdr_row, cols:[.columns[].sqlname]}][0]' "$SCHEMA")
  [ "$META" != null ] || { echo "prg-cite: $T not in schema.prg.json" >&2; continue; }
  # hidden casts (x__num/__dt/__sec) restate a source column: cite the source column
  SEL=$(jq -r --argjson m "$META" '[.cols[]|select(. as $c|$m.cols|index($c))|"\"" + . + "\""]|join(", ")' <<<"$s")
  [ -n "$SEL" ] || continue
  bin2md --query "$DB" "SELECT rowid AS _row, $SEL FROM \"$T\" WHERE rowid IN ($IDS) ORDER BY rowid" 2>/dev/null \
  | jq -sc --argjson q "$Q" --argjson m "$META" --arg t "$T" '
      (map(select(.r==1))|map({key:(.c|tostring), value:.col})|from_entries) as $h
      | (map(select(.r>1 and .c==1))|map({key:(.r|tostring), value:(.v|tonumber)})|from_entries) as $ord
      | ($m.sheet // "") as $sh
      | .[] | select(.r>1 and .c>1) | . as $x | $h[.c|tostring] as $col
      | {q:$q, file:$m.file, sheet:$m.sheet, v:.v, col:$col, src:$t, ord:$ord[.r|tostring]}
      + (if $x.a then {a:$x.a}
         elif $sh == "" and $m.hdr_row != null and ($m.cols|index($col)) != null
         then {at:{tbl:$m.tbl, r:($ord[$x.r|tostring] + $m.hdr_row), c:(($m.cols|index($col))+1)}}
         else {} end)
      | select(.v != null and .v != "")'
done

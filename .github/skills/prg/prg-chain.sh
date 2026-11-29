#!/usr/bin/env bash
# prg-chain.sh — ONE link of a SOURCE -> TERM -> TASK chain, as JSON the NEXT
# task reads.  SOURCE = a folder (bin2md --corpus), TERM = SQL over its
# schema, TASK = the result as row records + addresses.  Links pipe:
#
#   prg-chain.sh sql DIR "SELECT t.rowid AS _row, ... FROM t WHERE ..." > l0.json
#   prg-chain.sh sql DIR2 "SELECT ... WHERE x IN @name" --from l0.json  > l1.json
#   prg-chain.sh ask "$PRG_ASK_OUT"/answer.json | prg-chain.sh sql DIR "..." --from -
#
# WHY NOT plain `bin2md --query` / answer.json: both emit CELLS (one value per
# line, header joined by c), so every next step re-derived rows by hand -- and
# the 76 agent arm lost 157 sources doing exactly that.  A link folds cells to
# rows ONCE (jq/chain-rows.jq), keeps every .a/.src/.file it was given, and
# records its own Utterance slots + flow.upstream, so a chain of N links is a
# walkable trajectory (same {source,term,task} shape as prg-trace.sh connect).
#
# Subverbs:
#   sql DIR SQL [--from LINK|-]   corpus DIR (prg-silo.sh, DIR never written),
#                                 run SQL; `@col` in SQL = SQL IN-list of the
#                                 upstream link's distinct row[col].v values.
#   ask ANSWER.json               wrap a prg-ask.sh answer as a link (no re-run):
#                                 its intent becomes the slots, .cells -> rows.
#   rows LINK|-                   rows only, one JSON object per line (jq -c).
#
# Link object (stdout, ONE object):
#   {text, slots:{source,term[],task[]}, flow:{upstream[],downstream[]},
#    id, sql:[...], rows:[{q,r,rowid{},row{col:{v,a?,src,file?,sheet?}}}],
#    n_rows, upstream_keys?}
#   id = cksum of source+term; flow.upstream = [upstream id] when --from.
#
# Exit: 0 ok · 2 usage/deps · 4 DIR/LINK absent · 5 corpus or query failed
#       · 6 `@col` named a column the upstream link has no value for.
# Counter-measurement: none yet; bench = bench/assert-chain.sh (fixture +
# replay against raw bin2md --query, byte-equal values).
set -euo pipefail
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LENS="$HERE/jq/chain-rows.jq"
die() { echo "prg-chain: $2" >&2; exit "$1"; }
for c in jq bin2md; do command -v $c >/dev/null || die 2 "$c required"; done

readlink_in() { [ "$1" = - ] && cat || { [ -f "$1" ] || die 4 "no link '$1'"; cat "$1"; }; }

case "${1:-}" in
  -h|--help|"") sed -n '2,32p' "$0" | sed 's/^# \{0,1\}//'; [ -n "${1:-}" ]; exit $?;;
  rows) [ $# -eq 2 ] || die 2 "rows LINK|-"; readlink_in "$2" | jq -c '.rows[]'; exit 0;;
  ask)
    [ $# -eq 2 ] || die 2 "ask ANSWER.json"
    A="$(readlink_in "$2" | python3 "$HERE/answer-cells.py" /dev/stdin)"   # 53 M.2b: groups -> cells
    jq -c '.cells' <<<"$A" | jq -c -f "$LENS" > "$TMP/rows" || die 5 "bad answer.json"
    ID="$(jq -r '.intent.slots.source + " " + (.intent.slots.term|join(" "))' <<<"$A" | cksum | cut -d' ' -f1)"
    jq -c --slurpfile r "$TMP/rows" --arg id "$ID" '$r[0] as $rows |
      {text: .intent.text, slots: .intent.slots,
       flow: {upstream: [], downstream: []},
       id: $id,
       sql: [.sql[] | del(.srcs)], rows: $rows, n_rows: ($rows|length)}' <<<"$A"
    exit 0;;
  sql) shift;;
  *) die 2 "unknown verb '$1' (sql|ask|rows)";;
esac

[ $# -ge 2 ] || die 2 "sql DIR SQL [--from LINK|-]"
[ -d "$1" ] || die 4 "'$1' is not a directory"
DIR="$(cd "$1" && pwd)"; SQL="$2"; shift 2
FROM=""
while [ $# -gt 0 ]; do case "$1" in
  --from) FROM="$(readlink_in "${2:?--from needs LINK|-}")"; shift 2;;
  *) die 2 "unknown arg '$1'";;
esac; done

UPID='[]'; KEYS='{}'
if [ -n "$FROM" ]; then
  UPID="$(jq -c '[.id]' <<<"$FROM")" || die 4 "--from is not a link"
  # @col -> ('v1','v2',...) from the upstream rows; '' doubled = SQL quoting.
  for col in $(grep -oE '@[A-Za-z_][A-Za-z0-9_.]*' <<<"$SQL" | sort -u | sed 's/^@//'); do
    lst="$(jq -r --arg c "$col" '[.rows[].row[$c].v // empty | tostring] | unique
           | if length==0 then empty else "(" + (map("'"'"'" + gsub("'"'"'";"'"''"'") + "'"'"'")|join(",")) + ")" end' <<<"$FROM")"
    [ -n "$lst" ] || die 6 "@$col: upstream link has no row[\"$col\"] value (cols: $(jq -c '[.rows[0].row|keys[]]' <<<"$FROM"))"
    SQL="${SQL//@$col/$lst}"
    KEYS="$(jq -c --arg c "$col" --arg l "$lst" '. + {($c): $l}' <<<"$KEYS")"
  done
fi

OUT="$("$HERE/prg-silo.sh" corpus "$DIR")" || die 5 "corpus failed for $DIR"
DB="$OUT/case.prg.db"; [ -f "$DB" ] || die 5 "no $DB"
ERR="$TMP/err"
bin2md --query "$DB" "$SQL" > "$TMP/cells" 2>"$ERR" || die 5 "query failed: $(cat "$ERR")"
jq -s -c -f "$LENS" "$TMP/cells" > "$TMP/rows"

ID="$(printf '%s %s' "$DIR" "$SQL" | cksum | cut -d' ' -f1)"
jq -n -c --arg id "$ID" --arg dir "$DIR" --arg sql "$SQL" --arg db "$DB" --argjson up "$UPID" \
      --slurpfile r "$TMP/rows" --argjson keys "$KEYS" '
  $r[0] as $rows |
  {text: $sql,
   slots: {source: $dir, term: [$sql], task: ["rows"]},
   flow: {upstream: $up, downstream: []},
   id: $id,
   sql: [{q: 0, sql: $sql, db: $db}],
   rows: $rows, n_rows: ($rows | length)}
  + (if $keys == {} then {} else {upstream_keys: $keys} end)'

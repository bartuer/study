#!/usr/bin/env bash
# sim-cases-mine.sh -- 267 Phase L: mine prg bench/sim-cases that NEED the
# cross-doc chain (JOIN across files + CAST aggregate), with gold cells.
#
# SELECTION IS jq OVER schema.prg.json, NO HAND CURATION:
#   1. case_matrix.tsv: target_ext == xlsx, n_input_files >= 5
#   2. schema.prg.json: >= 2 tables that carry an fk, and at least one
#      CROSS-FILE pair: a TEXT key column of an xlsx table L whose .fk[]
#      points at a key in table R of ANOTHER file, R having a numeric col
#      whose L key is an ENTITY key (unique over L, >= 3 values; measured
#      by bin2md --query, so Y/N flags and unit codes are rejected)
#   3. best pair per case = max(shared, jaccard), then names (stable)
#   4. one case per soc_major, soc_major ascending, case id ascending,
#      first N (default 10) whose reference SQL yields >= 2 addressed rows
#      >= 3 addressed rows with a non-null aggregate.
# GOLD (L.2): the reference SQL runs through `bin2md --query` (rowid form) on
# a FRESH `bin2md --corpus` of a scratch copy (the dataset's sidecars are not
# trusted to match the current binary); gold = each row's key cell .a (from
# the cell stream, never computed) + key value + aggregate value.
#
# usage: sim-cases-mine.sh [N] [OUT_DIR]
#   env: XCASES (crossapp-cases-1224 root), BIN2MD
set -uo pipefail
export LC_ALL=C
N="${1:-10}"
HERE="$(cd "$(dirname "$0")" && pwd)"
OUT="${2:-$HERE/sim-cases}"
X="${XCASES:-/workspace/datasets/microcosmo/crossapp-cases-1224}"
B="${BIN2MD:-bin2md}"
[ -f "$X/case_matrix.tsv" ] || { echo "no $X/case_matrix.tsv" >&2; exit 2; }
mkdir -p "$OUT"

# the cross-file pair finder: one JSON per (L key -> R numeric) candidate
PAIRS='.tables as $T
 | [ $T[] | select(.sqlname and (.file|test("\\.xlsx$";"i"))) as $l
   | $l.columns[] | select(.type=="s") as $c | $c.fk[]?
   | (.column|capture("^\\.tables\\[(?<i>[0-9]+)\\]").i|tonumber) as $ri
   | $T[$ri] as $r | select($r.sqlname and $r.file != $l.file)
   | (.join|capture("\\.\"(?<k>[^\"]+)\"$").k) as $rk
   | ($r.columns[] | select(.type=="n" and .sqlname != $rk)) as $n
   | {L:$l.sqlname, file:$l.file, sheet:$l.sheet, key:$c.sqlname,
      R:$r.sqlname, rfile:$r.file, rsheet:$r.sheet, rkey:$rk, num:$n.sqlname,
      jaccard:.jaccard, shared:.shared} ]
 | select(([$T[]|select(any(.columns[]?; (.fk//[])|length>0))]|length) >= 2)
 | sort_by(-.shared, -.jaccard, .L, .key, .R, .num) | .[]'

done_majors=" "; n=0
while IFS=$'\t' read -r cid major; do
  [ "$n" -ge "$N" ] && break
  case "$done_majors" in *" $major "*) continue;; esac
  C="$X/cases/$cid"; S="$C/files/schema.prg.json"
  [ -f "$S" ] || continue
  mapfile -t P < <(jq -c "$PAIRS" "$S" 2>/dev/null | head -20)
  [ "${#P[@]}" -gt 0 ] || continue
  W=$(mktemp -d); cp -r "$C/files"/. "$W"/; rm -f "$W"/*.prg.* "$W"/*/*.prg.* 2>/dev/null
  "$B" --corpus "$W" >/dev/null 2>&1 || { rm -rf "$W"; continue; }
  hit=""
  for p in "${P[@]}"; do
    L=$(jq -r .L <<<"$p"); K=$(jq -r .key <<<"$p"); R=$(jq -r .R <<<"$p")
    RK=$(jq -r .rkey <<<"$p"); NU=$(jq -r .num <<<"$p")
    # entity key, not a flag: K unique over L's non-null rows, >= 3 values
    u=$("$B" --query "$W/case.prg.db" "SELECT COUNT(DISTINCT TRIM(\"$K\"))=COUNT(\"$K\") AND COUNT(DISTINCT TRIM(\"$K\"))>=3 FROM \"$L\"" </dev/null 2>/dev/null | jq -r 'select(.r==2 and .c==1)|.v')
    [ "$u" = 1 ] || continue
    SQL="SELECT l.rowid AS _row, l.\"$K\" AS \"$K\", SUM(CAST(r.\"$NU\" AS REAL)) AS agg, COUNT(r.rowid) AS n FROM \"$L\" l JOIN \"$R\" r ON TRIM(l.\"$K\") = TRIM(r.\"$RK\") WHERE r.\"$NU\" IS NOT NULL GROUP BY l.rowid ORDER BY l.rowid"
    q=$(timeout 60 "$B" --query "$W/case.prg.db" "$SQL" </dev/null 2>/dev/null) || continue
    gold=$(jq -sc 'map(select(.r>1))|group_by(.r)|map({row:(.[]|select(.c==1)|.v|tonumber), a:(.[]|select(.c==2)|.a), key:(.[]|select(.c==2)|.v), agg:(.[]|select(.c==3)|.v|tonumber?), n:(.[]|select(.c==4)|.v|tonumber)})|map(select(.a and .agg != null))' <<<"$q" 2>/dev/null)
    [ "$(jq length <<<"${gold:-[]}")" -ge 3 ] || continue
    hit=1; break
  done
  rm -rf "$W"
  [ -n "$hit" ] || continue
  # scenario text: utterance.json when present, else the dataset's cases.jsonl row
  if [ -f "$C/utterance.json" ]; then scen=$(jq -r '.scenario // ""' "$C/utterance.json")
  else scen=$(jq -r --arg id "$cid" 'select(.case_id==$id)|.scenario // ""' "$X/cases.jsonl" | head -c 20000); fi
  jq -n --arg id "$cid" --arg dir "$C" --argjson p "$p" --arg sql "$SQL" --argjson gold "$gold" \
        --arg scen "$scen" '
    ($p.num) as $num |
    { id: $id, corpus_dir: $dir,
      query: ($scen + "\n\nFor each \($p.key) in \"\($p.file)\" [\($p.sheet)], total the \($num) values from \"\($p.rfile)\" [\($p.rsheet)] for that \($p.key), and put the total next to it."),
      expected: { chain: "bin2md --corpus -> schema.prg.json .fk[].join -> bin2md --query (rowid, JOIN + CAST aggregate) -> addressed cells",
                  join: $p, sql: $sql,
                  sheet: $p.sheet, file: $p.file,
                  gold: $gold } }' > "$OUT/$cid.json" || { rm -f "$OUT/$cid.json"; continue; }
  echo "$cid  $(jq -r '"\(.L) x \(.R) on \(.key) sum \(.num)"' <<<"$p")  gold=$(jq length <<<"$gold")"
  done_majors="$done_majors$major "; n=$((n+1))
done < <(awk -F'\t' 'NR>1 && $8=="xlsx" && $9>=5 {print $1"\t"$2}' "$X/case_matrix.tsv" | sort -t$'\t' -k2,2n -k1,1)
echo "mined $n/$N -> $OUT"
[ "$n" -eq "$N" ]

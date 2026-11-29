#!/usr/bin/env bash
# fit.sh [CIH_DIR] -- plan 79 Phase A.1: per CIH case, run prg-silo corpus + prg-links +
# PRG_ASK_NO_MODEL=1 prg-ask.sh on the case's OWN nativeContext inputs (0 model calls).
# One JSON line per case on stdout.  Inputs are COPIED to a work dir (prg-silo's corpus walk is
# `find -type f`, so a symlinked input is silently skipped -> "bin2md --corpus failed").
set -uo pipefail
export LC_ALL=C.UTF-8
HERE="$(cd "$(dirname "$0")" && pwd)"; PRG="$HERE/../../prg"
D="${1:-/workspace/datasets/Context_Intelligence_Harness_Eval_Set_-_10_Cases}"
W="${CIHC_WORK:-/tmp/cihc-fit}"; rm -rf "$W"; mkdir -p "$W"
[ -d "$D/cases" ] || { echo "fit.sh: no CIH set at $D" >&2; exit 4; }
for cj in "$D"/cases/CIH-*.json; do
  id=$(jq -r .id "$cj"); C="$W/in/$id"; mkdir -p "$C"
  miss=$(jq -r '.inputs.nativeContext[]' "$cj" | while read -r p; do
    if [ -f "$D/$p" ]; then cp "$D/$p" "$C/"; else echo "$p"; fi; done | jq -Rsc 'split("\n")|map(select(.!=""))')
  t0=$(date +%s.%N); O=$("$PRG/prg-silo.sh" corpus "$C" 2>/dev/null); rc=$?; t1=$(date +%s.%N)
  links=$("$PRG/prg-links.sh" "$C" 2>/dev/null | grep -c ' ~ ' || true)
  q=$(jq -r '.turns[0].query' "$cj")
  A="$W/ask/$id"; mkdir -p "$A"
  t2=$(date +%s.%N)
  PRG_ASK_OUT="$A" PRG_ASK_NO_MODEL=1 "$PRG/prg-ask.sh" "$C" "$q" > "$A/stdout.json" 2>"$A/stderr"; arc=$?
  t3=$(date +%s.%N)
  ans="$A/stdout.json"; [ -s "$ans" ] || ans=/dev/null
  [ "$ans" = /dev/null ] || ans=$(python3 "$PRG/answer-cells.py" "$ans" > "$A/stdout.flat.json" && echo "$A/stdout.flat.json" || echo "$ans")   # 53 M.2b
  G="$D/ground_truth/$id-ground-truth.json"
  jq -nc --arg id "$id" --argjson rc "$rc" --argjson arc "$arc" --argjson links "$links" \
     --argjson miss "$miss" --arg cs "$(echo "$t1-$t0"|bc)" --arg as "$(echo "$t3-$t2"|bc)" \
     --slurpfile S "${O:-/dev/null}/schema.prg.json" \
     --slurpfile J <( [ -s "$O/join.prg.jsonl" ] && jq -c 'select(.k==null)' "$O/join.prg.jsonl" ) \
     --slurpfile A <(cat "$ans") --slurpfile G "$G" \
     --arg sql "$(cat "$O/schema.prg.sql" 2>/dev/null)" \
     --arg files "$(ls "$C")" '
    ($S[0].tables // []) as $T | ($A[0] // {}) as $a | $G[0] as $g |
    ($files|split("\n")|map(select(.!=""))) as $f |
    {id:$id, corpus_rc:$rc, ask_rc:$arc, missing:$miss,
     files:($f|length), kinds:($f|map(split(".")|last)|unique),
     tables:($T|length), rows:([$T[].shape.rows]|add // 0), max_rows:([$T[].shape.rows]|max // 0),
     tables_nonxlsx:([$T[]|select(.file|test("\\.xlsx$")|not)]|length),
     cols:([$T[].columns[]]|length),
     cols_num:([$T[].columns[]|select(.type=="n")]|length),
     cols_derived:([$sql|scan("\"[a-z0-9_]+__(dt|num|sec)\"")]|length),
     cols_dt:([$sql|scan("\"[a-z0-9_]+__dt\"")]|length),
     fk:([$T[].columns[].fk // []|length]|add // 0),
     xjoin:([$J[]|select(.l.file!=.r.file)]|length),
     xjoin_strong:([$J[]|select(.l.file!=.r.file and .n_shared>=3)]|length),
     links:$links,
     cells:($a.cells // []|length), cells_addr:([$a.cells[]?|select(.a)]|length),
     sql_n:($a.sql // []|length),
     corpus_s:($cs|tonumber), ask_s:($as|tonumber),
     gold_types:([$g|..|objects|select(has("type"))|.type]|unique),
     gold_srcref:([$g|..|strings|select(test("![A-Z]+[0-9]|[Ss]ource( [A-Z])? row|row [0-9]"))]|length)}'
done

#!/usr/bin/env bash
# learn.sh -- plan 75 R0 / R4: learn from failure, L1..L3 per ledger row -> lessons.jsonl.
# usage: learn.sh SET [--shard i/N] [-P J] [--out FILE] [--no-l2]
#   SET   jsonl of iter ledger rows ({iter,case,q,class,verdict,why,why_grade,run:"path@box"}),
#         e.g. a sets/<topic>.jsonl or `jq -c 'select(.verdict!="PASS")' iter1/ledger.jsonl`.
#   --shard i/N  rows (NR-1)%N==i-1 only (same script on one box or as N room tasks, D9).
#   -P J  rows in parallel (default 2: L2 is model-bound, one workspace quota, plan 74 M2).
#   --out FILE   default <eval>/<iter>/lessons.jsonl (appended under flock; a qid already in
#         it is skipped, so a rerun resumes).  --no-l2: L1+L3 only (L3 then diffs vs jgold).
# per row:
#   L1 RCA     run dir (rsynced from its box when absent) -> why.json (prg-ask-why.sh) +
#              grade.l2.json -> error {why_grade, why, sub, first, sqls, picked[], cells}.
#   L2 SEARCH  prg-silo corpus of the case -> `copilot -p "/prg ..."` (LEARN_MODEL, default
#              gpt-6.1-sol) writes plan.json {terms, tables[{table,where}], on[], answer};
#              each table -> SELECT t.rowid AS _row, t.* ... WHERE -> cells (jq/ask-cells.jq)
#              -> answer.json -> grade-l2.sh (unchanged grader).  FAIL -> one refine round with
#              the grade's why (no gold address) up to LEARN_ROUNDS (default 2) rounds.
#   L3 DELTA   ask sql[] vs the reference (L2 plan when it PASSed, else the jgold SQL):
#              {src, drop_tables, keep_tables, add_tables, key_term, stop_terms, where, on, columns}.
#   L2 record kept in <case>/<q>/learn/{prompt,plan,answer,grade.l2}.<round>.
#   line: {qid, case, q, class, why, iter1_verdict, error, l2, delta, pass_sql, box, sha}
# Exit 0 = every selected row wrote a lesson; 1 = some failed; 2 = usage.
set -uo pipefail
H="$(cd "$(dirname "$0")" && pwd)"; . "$H/lib.sh"; PRG="$H/../prg"
EV="${ASKBENCH_EVAL:-/workspace/askbench-eval}"; BOX="${FLEET_BOX:-$(hostname -s | tr A-Z a-z)}"
MODEL="${LEARN_MODEL:-gpt-6.1-sol}"; ROUNDS="${LEARN_ROUNDS:-2}"; TO="${LEARN_TIMEOUT:-900}"
usage() { sed -n '2,25p' "$0" >&2; exit 2; }
SSH="ssh -o BatchMode=yes -o ConnectTimeout=20"
# 75 L7 (D8): spread prg-llm calls over every live L-server (rotation on 429); probed once here
[ -n "${PRG_LLM_URLS:-}" ] || export PRG_LLM_URLS="$("$H/../../../bin/lserver-urls.sh" 2>/dev/null | tr '\n' ' ')"

# ---- internal: one row -----------------------------------------------------------
if [ "${1:-}" = --row ]; then
  ROW=$2; OUTF=$3; NOL2=$4
  CASE=$(jq -r .case <<<"$ROW"); Q=$(jq -r .q <<<"$ROW"); QID="$CASE/$Q"
  grep -qF "\"qid\":\"$QID\"" "$OUTF" 2>/dev/null && exit 0
  RUN=$(jq -r '.run|split("@")[0]' <<<"$ROW"); RB=$(jq -r '.run|split("@")[1] // ""' <<<"$ROW")
  CD=$(dirname "$(dirname "$RUN")")
  # run dir + case stage live on the box that ran it: mirror to the same path
  if [ ! -s "$RUN/grade.l2.json" ] || [ ! -s "$CD/questions.jsonl" ]; then
    mkdir -p "$RUN"
    for b in "$RB" "${RB}wsl"; do
      rsync -a -e "$SSH" "$b:$RUN/" "$RUN/" 2>/dev/null && \
      rsync -a -e "$SSH" "$b:$CD/jgold.json" "$b:$CD/questions.jsonl" "$b:$CD/case.dir" "$CD/" 2>/dev/null && break
    done
  fi
  [ -s "$RUN/grade.l2.json" ] || { echo "learn: $QID: run dir unreachable ($RUN@$RB)" >&2; exit 1; }
  W=$(mktemp -d /tmp/learn.XXXXXX); trap 'rm -rf "$W"' EXIT
  # ---- L1 RCA --------------------------------------------------------------------
  [ -s "$RUN/why.json" ] || "$PRG/prg-ask-why.sh" "$RUN" > "$RUN/why.json" 2>/dev/null
  ERR=$(jq -c --slurpfile w "$RUN/why.json" '
     ($w[0] // {}) as $y | . as $g
     | {why_grade:.why, verdict, recall, why:($y.class // null), sub:($y.sub // null),
        first:((($g.why // "") | capture("first (?<f>.*)$").f) // (($g.miss // [])[0].addr // null)),
        cells, sqls:.sql, per_source, picked:($y.picked_tbl // null), gold_tbl:($y.gold_tbl // null)}' "$RUN/grade.l2.json")
  ASKSQL=$(jq -c '[.sql[]? | {table, join_tbl, filter, rows_total, rows_returned}]' "$RUN/answer.json" 2>/dev/null || echo '[]')
  ASKTERMS=$(jq -c '.intent.slots.term // []' "$RUN/answer.json" 2>/dev/null || echo '[]')
  QL=$(jq -c --arg q "$Q" 'select(.qid==$q)' "$CD/questions.jsonl" | head -1)
  QTEXT=$(jq -r .query <<<"$QL"); C=$(cat "$CD/case.dir" 2>/dev/null)
  JG=$(jq -c --argjson f "$(jq -c '.fids // []' <<<"$QL")" '[.[]|select(.qid as $x|$f|index($x))][0] // null' "$CD/jgold.json" 2>/dev/null || echo null)
  # ---- L2 SEARCH (prg ceiling) ---------------------------------------------------
  L2=null; PLAN=null
  LD="$CD/$Q/learn"; mkdir -p "$LD"   # L2 record (prompt, plan, answer, grade): a rerun reuses a PASS
  if [ "$NOL2" = 0 ] && [ -d "$C/files" ]; then
    OUT=$("$PRG/prg-silo.sh" corpus "$C/files" 2>/dev/null)
    S="$W/stage"; mkdir -p "$S/cases.by-id"; ln -s "$C" "$S/cases.by-id/$CASE"
    for f in cases.tsv utter.tsv traps.txt gold qcache jgold-cache; do [ -e "$H/out/$f" ] && ln -s "$H/out/$f" "$S/$f"; done
    cp "$CD/questions.jsonl" "$S/questions.jsonl"
    SRCS=$(jq -c '[.tables[]|select(.sqlname)|{key:.sqlname, value:{file, sheet,
             at:(if .tbl != null and ((.sheet // "")=="") then {tbl, hdr_row, cols:[.columns[].sqlname]} else null end)}}]|from_entries' "$OUT/schema.prg.json")
    FB=""; t0=$(date +%s); r=0; V=""
    while [ $r -lt "$ROUNDS" ]; do r=$((r+1)); rm -f "$W/plan.json"
      cat > "$W/prompt" <<EOF
/prg Answer this question from the document corpus at $OUT (built by bin2md --corpus: schema.prg.sql = DDL with a banner per table, *.prg.md = token stream per file, join.prg.jsonl = join candidates, case.prg.db = SQLite; query it ONLY with: bin2md --query $OUT/case.prg.db "SQL").  Do not read anything outside $OUT.
QUESTION: $QTEXT
Method (prg SQL leg): read schema.prg.sql; rg the key terms of the question in *.prg.md; pick ONLY the tables that hold the evidence (near-copies of one file exist -- keep the one the question means, drop the rest); write SQL with WHERE (and JOIN ON keys when the question links files); run it; refine the terms from the rows you get (at most 3 rounds).
Then WRITE the file $W/plan.json as JSON: {"terms":[key terms you used],"tables":[{"table":"<sqlname>","where":"<SQL boolean over alias t, or empty for all rows>","why":"<one line>"}],"on":[{"a":"<table>.<col>","b":"<table>.<col>"}],"answer":"<one paragraph>"}.
Each tables[] entry is run as: SELECT t.rowid AS _row, t.* FROM "<table>" t WHERE <where> -- list EVERY table whose rows are evidence (each linked file), each with a WHERE that keeps only the evidence rows.  If the asked key does not exist, list the rows it should line up with.$FB
EOF
      timeout -k 30 "$TO" copilot -p "$(cat "$W/prompt")" $(bash /workspace/cluster/bin/copilot-allow-args.sh) --model "$MODEL" -s > "$W/cop.out" 2> "$W/cop.err" </dev/null
      cp "$W/prompt" "$LD/prompt.$r.txt"; [ -s "$W/plan.json" ] && cp "$W/plan.json" "$LD/plan.$r.json"
      jq -e '.tables|length>0' "$W/plan.json" >/dev/null 2>&1 || { V="ERROR"; GW="no plan.json ($(tail -c 120 "$W/cop.err" | tr '\n' ' '))"; FB=""; continue; }
      PLAN=$(jq -c . "$W/plan.json"); : > "$W/cells"; : > "$W/sqls"; i=0
      while IFS=$'\t' read -r tb wh; do
        SQL="SELECT t.rowid AS _row, t.* FROM \"$tb\" t${wh:+ WHERE $wh}"
        bin2md --query "$OUT/case.prg.db" "$SQL" > "$W/q" 2>/dev/null || continue
        jq -sc --argjson q $i --arg file x --argjson sheet null --argjson at null --argjson srcs "$SRCS" -f "$PRG/jq/ask-cells.jq" "$W/q" >> "$W/cells" 2>/dev/null
        jq -nc --argjson q $i --arg s "$SQL" --arg t "$tb" --arg w "$wh" --argjson n "$(jq -s '[.[]|select(.r>1)|.r]|unique|length' "$W/q")" \
          '{q:$q, sql:$s, table:$t, filter:(if $w=="" then null else $w end), rows_returned:$n}' >> "$W/sqls"; i=$((i+1))
      done < <(jq -r '.tables[]|[.table, (.where // "")]|@tsv' <<<"$PLAN")
      jq -n --argjson p "$PLAN" --slurpfile s "$W/sqls" --slurpfile c "$W/cells" \
        '{intent:{by:"prg-l2"}, plan:$p, sql:$s, token_stream:[], uncovered:[], cells:$c}' > "$W/answer.json"
      ASKBENCH_OUT=$S ASKBENCH_RUN=$S/run timeout -k 30 600 "$H/grade-l2.sh" "$W/answer.json" "$CASE" "$Q" > "$W/g.json" 2>"$W/g.err"
      GRC=$?; jq -e 'type=="object"' "$W/g.json" >/dev/null 2>&1 \
        || jq -nc --arg w "grade-l2 wrote no grade (rc=$GRC): $(tail -c 300 "$W/g.err" | tr '\n' ' ')" '{verdict:"ERROR", why:$w}' > "$W/g.json"
      cp "$W/answer.json" "$LD/answer.$r.json"; cp "$W/g.json" "$LD/grade.l2.$r.json" 2>/dev/null
      V=$(jq -r '.verdict // "ERROR"' "$W/g.json" 2>/dev/null || echo ERROR); GW=$(jq -r '.why // "no grade"' "$W/g.json" 2>/dev/null)
      [ "$V" = PASS ] && break
      # refine feedback: the grader's rule, never a gold address
      FB=$'\n'"REFINE: your previous plan was graded FAIL: $(sed -E 's/^miss .*/some evidence rows are missing (recall<1)/; s/, first .*$//' <<<"$GW").  Previous plan: $PLAN"
    done
    L2=$(jq -nc --arg v "${V:-ERROR}" --arg w "${GW:-}" --argjson r $r --arg m "$MODEL" --argjson s $(( $(date +%s) - t0 )) \
           --argjson g "$(jq -c '{recall, cells, unrelated, per_file_recall} // {}' "$W/g.json" 2>/dev/null || echo '{}')" \
           '{verdict:$v, why:$w, rounds:$r, model:$m, sec:$s} + $g')
  fi
  # ---- L3 DELTA ------------------------------------------------------------------
  # big values (a row's why_grade, a 35-SQL ask) overflow ARG_MAX as --argjson: hand them to jq as files
  AJ=$(mktemp -d); trap 'rm -rf "$AJ"' EXIT
  aj() { printf '%s\n' "${2:-null}" > "$AJ/$1.json"; }
  aj ask "$ASKSQL"; aj at "$ASKTERMS"; aj plan "$PLAN"; aj l2 "$L2"; aj jg "$JG"; aj row "$ROW"; aj e "$ERR"
  sf() { for v; do printf -- '--slurpfile\0%s\0%s\0' "$v" "$AJ/$v.json"; done; }
  DELTA=$(sf ask at plan l2 jg | xargs -0 sh -c 'exec jq -nc "$@" "$0"' '
    $ask[0] as $ask | $at[0] as $at | $plan[0] as $plan | $l2[0] as $l2 | $jg[0] as $jg |
    def words: ascii_downcase | [scan("[a-z0-9][a-z0-9-]*")];
    ($l2 != null and $l2.verdict == "PASS" and $plan != null) as $usel2
    | (if $usel2 then {src:"l2", tables:[$plan.tables[].table], where:[$plan.tables[]|select((.where // "")!="")|{(.table):.where}]|add,
                       on:$plan.on, terms:($plan.terms // [])}
       elif $jg != null then {src:"jgold", tables:$jg.tables, where:(($jg.sql // "")|capture("(?i)\\bWHERE\\b(?<w>.*?)(\\bORDER BY\\b|\\bGROUP BY\\b|$)").w // null),
                       on:[($jg.sql // "")|scan("(?i)\\bON\\b\\s+(.*?)(?=\\s+(?:WHERE|JOIN|LEFT|ORDER|GROUP)\\b|$)")[0]],
                       columns:(($jg.sql // "")|capture("(?i)^\\s*SELECT\\s+(?<c>.*?)\\s+FROM\\b").c // null), terms:[]}
       else null end) as $ref
    | if $ref == null then null else
      ([$ask[].table] + [$ask[]|.join_tbl // empty] | unique) as $a | ($ref.tables|unique) as $r
      | ([$ref.terms[]? | words[]] | unique) as $rt | ($at | map(ascii_downcase)) as $al
      | {src:$ref.src, drop_tables:($a - $r), keep_tables:([$a[]|select(. as $x|$r|index($x))]), add_tables:($r - $a),
         key_term:([$ref.terms[]?|select(ascii_downcase as $x|$al|index($x)|not)]),
         stop_terms:(if $ref.src=="l2" then [$al[]|select(. as $x|$rt|index($x)|not)] else [] end),
         where:$ref.where, on:$ref.on, columns:($ref.columns // null),
         ask_filtered:([$ask[]|select(.filter!=null)]|length), ask_sqls:($ask|length)} end'); aj d "$DELTA"
  PASS_SQL=$(if [ "$(jq -r '.verdict // ""' <<<"$L2")" = PASS ]; then jq -c '[.tables[]|"SELECT t.rowid AS _row, t.* FROM \"" + .table + "\" t" + (if (.where // "")!="" then " WHERE " + .where else "" end)]' <<<"$PLAN"
             else jq -c '.sql // null' <<<"$JG"; fi)
  aj ps "$PASS_SQL"; SHA=$(git -C "$H" log -1 --format=%h -- . ../prg 2>/dev/null)
  LINE=$(sf row e l2 d ps plan | xargs -0 sh -c 'exec jq -nc "$@" "$0"' \
     '$row[0] as $row | $e[0] as $e | $l2[0] as $l2 | $d[0] as $d | $ps[0] as $ps | $plan[0] as $plan |
      {qid:$qid, case:$row.case, q:$row.q, class:$row.class, why:$row.why, iter1_verdict:$row.verdict, iter1_recall:$row.recall,
       error:$e, l2:$l2, l2_answer:($plan.answer // null), delta:$d, pass_sql:$ps, run:$row.run, box:$box, sha:$sha, ts:(now|todate)}' --arg qid "$QID" --arg box "$BOX" --arg sha "$SHA")
  [ -n "$LINE" ] || { echo "learn: $QID: lesson assembly failed" >&2; exit 1; }
  ( flock 9; printf '%s\n' "$LINE" >> "$OUTF" ) 9>>"$OUTF.lock"
  echo "learn: $QID class=$(jq -r .class <<<"$ROW") l2=$(jq -r '.verdict // "-"' <<<"$L2") delta=$(jq -r '.src // "null"' <<<"$DELTA")" >&2
  exit 0
fi
# ---- args --------------------------------------------------------------------------
[ $# -ge 1 ] || usage
SET=$1; shift; SH=""; J=2; OUTF=""; NOL2=0
while [ $# -gt 0 ]; do case $1 in
  --shard) SH=$2; shift 2;; -P) J=$2; shift 2;; --out) OUTF=$2; shift 2;; --no-l2) NOL2=1; shift;; *) usage;; esac; done
[ -s "$SET" ] || { echo "learn: no set $SET" >&2; exit 2; }
I=1; N=1
if [ -n "$SH" ]; then [[ $SH =~ ^([0-9]+)/([0-9]+)$ ]] || usage; I=${BASH_REMATCH[1]}; N=${BASH_REMATCH[2]}; fi
IT=$(jq -r .iter "$SET" | head -1); OUTF=${OUTF:-$EV/$IT/lessons.jsonl}; mkdir -p "$(dirname "$OUTF")"; touch "$OUTF"
command -v copilot >/dev/null || [ $NOL2 = 1 ] || { echo "learn: copilot CLI required for L2 (or --no-l2)" >&2; exit 2; }
n0=$(wc -l < "$OUTF")
jq -c . "$SET" | awk -v i="$I" -v n="$N" '(NR-1)%n==i-1' | tr '\n' '\0' \
  | xargs -0 -P "$J" -I{} bash "$0" --row {} "$OUTF" "$NOL2"; rc=$?
echo "learn: $(( $(wc -l < "$OUTF") - n0 )) lessons -> $OUTF@$BOX (shard $I/$N)"
exit $(( rc != 0 ))

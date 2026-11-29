#!/usr/bin/env bash
# plan 90 B.3 -- the 5 prg-ask step schemas (schema/validate.py) hold on real outputs and catch broken ones.
#   F  every step-output fixture validates: commits84/{answer.json (answer+query), commits.json, answer.<uuid>.*.json},
#      *.plan.json + commits84/plan.json against ask-plan.schema.json (the model-plan step).
#      Not step outputs, so not here: f84.answer.json (cells-only OA seam, f84-carry.sh) and ops84/ops.json (writer ops).
#   H  20 sampled h4.debug ask dirs (/workspace/askbench-eval/h4.debug/<iter>/<Scen>__<case>/.../ask/<qid>.*): every
#      step file present validates (intent, check -> ingest, answer.sql[] -> query, answer, commits).  Skipped if absent.
#   B  one broken sample per step MUST fail (term [], picks [], rows_returned -1, sql missing, step "bogus"), and an
#      unparsable file is a violation, not a crash.
#   E  prg-ask.sh end to end (PRG_ASK_NO_MODEL=1, tiny csv): warn -> no meta.schema_err, rc 0; strict rc 0;
#      PRG_ASK_SCHEMA=off skips; a strict run on a forced violation keeps the answer + rc 6 + meta.schema_err.
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
V="$HERE/schema/validate.py"; FX="$HERE/test/fixtures"
H4="${ASK_SCHEMA_H4:-/workspace/askbench-eval/h4.debug}"
pass=0; fail=0
ok()  { local n="$1"; shift; if "$@" >/dev/null 2>&1; then pass=$((pass+1)); echo "ok   $n"; else fail=$((fail+1)); echo "FAIL $n"; "$@" 2>&1 | head -c 600; echo; fi; }
val() { [ "$(python3 "$V" "$@")" = "[]" ]; }          # valid = no violations
bad() { python3 "$V" "$@" | jq -e 'length > 0' >/dev/null; }
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
python3 -c 'import jsonschema' 2>/dev/null || { echo "FAIL python3 jsonschema missing"; exit 1; }

# ---- F: fixtures ----
C="$FX/commits84"
# commits84/answer.json is box-agnostic (no artifacts_dir/ask_dir paths): add them before the answer check
jq '. + {artifacts_dir:"x", ask_dir:"x"}' "$C/answer.json" > "$T/f84a.json"
ok F.answer   val answer "$T/f84a.json"
ok F.query    val query "$C/answer.json"
ok F.commits  val commits "$C/commits.json"
for f in "$C"/answer.*_*.json; do ok "F.$(basename "$f" .json | sed 's/.*\.//')" val answer "$f" query "$f"; done
for f in "$FX"/*.plan.json "$C/plan.json"; do
  ok "F.plan $(basename "$f")" python3 -c 'import json,sys,jsonschema; jsonschema.validate(json.load(open(sys.argv[2])), json.load(open(sys.argv[1])))' \
    "$HERE/schema/ask-plan.schema.json" "$f"
done

# ---- H: 20 sampled h4.debug ask dirs (deterministic: every Nth of the sorted list) ----
if [ -d "$H4" ]; then
  find "$H4" -path '*/ask/*' -name intent.json -printf '%h\n' 2>/dev/null | sort > "$T/dirs"
  N="$(wc -l < "$T/dirs")"
  if [ "$N" -gt 0 ]; then
    STEP=$(( N / 20 )); [ "$STEP" -lt 1 ] && STEP=1
    awk -v s="$STEP" 'NR % s == 1 || s == 1' "$T/dirs" | head -20 > "$T/sample"
    while IFS= read -r d; do
      set -- intent "$d/intent.json"
      [ -f "$d/check.json" ] && set -- "$@" ingest "$d/check.json"
      [ -f "$d/answer.json" ] && set -- "$@" query "$d/answer.json" answer "$d/answer.json"
      [ -f "$d/commits.json" ] && set -- "$@" commits "$d/commits.json"
      ok "H.$(echo "${d#"$H4"/}" | cut -d/ -f1,2 | sed 's|^\.|<root>|') [$(( $# / 2 )) steps]" val "$@"
    done < "$T/sample"
    ok "H.sampled 20 of $N" test "$(wc -l < "$T/sample")" -eq 20
  else echo "skip H: no ask dirs under $H4"; fi
else echo "skip H: $H4 absent (askbench-eval not on this box)"; fi

# ---- B: one broken sample per step must fail ----
jq '.intent'                      "$C/answer.json" > "$T/intent.json"
ok B.intent.base   val intent "$T/intent.json"
jq '.slots.term = []'             "$T/intent.json" > "$T/i1.json"; ok B.intent.term_empty bad intent "$T/i1.json"
jq '.by = "guess"'                "$T/intent.json" > "$T/i2.json"; ok B.intent.by_enum    bad intent "$T/i2.json"
jq '.slots.shape = {layout:"table"}' "$T/intent.json" > "$T/i3.json"; ok B.intent.table_no_columns bad intent "$T/i3.json"
echo '{"cells":12,"bytes":900,"budget":80000,"picks":[{"q":0,"table":"sales","cells":12,"bytes":900}]}' > "$T/check.json"
ok B.ingest.base   val ingest "$T/check.json"
ok B.ingest.over_budget_is_ok val ingest <(jq '.bytes = 900000' "$T/check.json")
jq '.picks = []'                  "$T/check.json" > "$T/c1.json"; ok B.ingest.no_picks  bad ingest "$T/c1.json"
jq '.extra = 1'                   "$T/check.json" > "$T/c2.json"; ok B.ingest.closed    bad ingest "$T/c2.json"
jq '.sql[0].rows_returned = -1'   "$C/answer.json" > "$T/q1.json"; ok B.query.rows_neg   bad query "$T/q1.json"
jq '.sql[0].sql = "DROP TABLE t"' "$C/answer.json" > "$T/q2.json"; ok B.query.not_select bad query "$T/q2.json"
jq 'del(.sql)'                    "$C/answer.json" > "$T/a1.json"; ok B.answer.no_sql    bad answer "$T/a1.json"
jq '.[0].step = "bogus"'          "$C/commits.json" > "$T/m1.json"; ok B.commits.step    bad commits "$T/m1.json"
jq '.[0].layout = "grid"'         "$C/commits.json" > "$T/m2.json"; ok B.commits.layout  bad commits "$T/m2.json"
printf '{not json' > "$T/x.json";                                  ok B.unparsable_is_violation bad answer "$T/x.json"
ok B.missing_is_violation bad ingest "$T/nope.json"

# ---- E: prg-ask.sh end to end (no model) ----
if command -v bin2md >/dev/null 2>&1; then
  mkdir -p "$T/case"; printf 'region,amount\nNorth,600\nSouth,200\nNorth,700\n' > "$T/case/sales.csv"
  export COPILOT_AGENT_SESSION_ID="ask-schema-test-$$" PRG_ASK_NO_MODEL=1 PRG_ASK_RAW_S=5
  Q='total amount for region North in sales.csv'
  PRG_ASK_SCHEMA=warn "$HERE/prg-ask.sh" "$T/case" "$Q" > "$T/e1.json" 2> "$T/e1.err"; R1=$?
  ok E.warn.rc0            test "$R1" -eq 0
  ok E.warn.no_schema_err  jq -e '.meta.schema_err == null' "$T/e1.json"
  ok E.warn.intent_valid   val intent "$(jq -r .ask_dir "$T/e1.json")/intent.json"
  PRG_ASK_SCHEMA=strict "$HERE/prg-ask.sh" "$T/case" "$Q" > "$T/e2.json" 2>/dev/null; R2=$?
  ok E.strict.rc0          test "$R2" -eq 0
  PRG_ASK_SCHEMA=off "$HERE/prg-ask.sh" "$T/case" "$Q" > "$T/e3.json" 2> "$T/e3.err"
  ok E.off.no_line         bash -c "! grep -q 'prg-ask schema' '$T/e3.err'"
  # forced violation: a schema copy that demands a field no answer has (HERE override = a shadow skill dir)
  S="$T/skill"; cp -r "$HERE" "$S"; jq '.required += ["no_such_key"]' "$HERE/schema/answer.schema.json" > "$S/schema/answer.schema.json"
  PRG_ASK_SCHEMA=strict "$S/prg-ask.sh" "$T/case" "$Q" > "$T/e4.json" 2> "$T/e4.err"; R4=$?
  ok E.strict.violation_rc6        test "$R4" -eq 6
  ok E.strict.answer_kept          jq -e '.ask_dir and .meta' "$T/e4.json"
  ok E.strict.meta_schema_err      jq -e '.meta.schema_err | any(.step=="answer" and (.msg|test("no_such_key")))' "$T/e4.json"
  ok E.strict.stderr_line          grep -q 'prg-ask schema (strict): ' "$T/e4.err"
  PRG_ASK_SCHEMA=warn "$S/prg-ask.sh" "$T/case" "$Q" > /dev/null 2>&1; R5=$?
  ok E.warn.violation_rc0          test "$R5" -eq 0
else echo "skip E: bin2md not on PATH"; fi

# ---- D (plan 107 D.2): the prompt schema is never cut mid-table (schema-cut.awk; was head -c 150000) ----
#   a > cap fixture (bin2md --emit-lean shape: header notes, banners, FORM/SKIPPED notes, CREATE TABLE blocks):
#   under cap = byte-identical; notes then banners go first; past that only whole CREATE TABLE blocks, in order.
CUT="$HERE/schema-cut.awk"
mksch() {  # N tables x C cols, with banner + notes like bin2md --emit-lean
  printf -- '-- bin2md --emit-lean: column names and declared types only.\n\n'
  for i in $(seq 1 "$1"); do
    printf -- '-- SKIPPED (no columns detected): Book.xlsx [s%d_empty]\n\n' "$i"
    printf -- '-- Book.xlsx [s%d]  hdr_row=1 rows=10\nCREATE TABLE "book_xlsx_s%d" (\n' "$i" "$i"
    for j in $(seq 1 "$2"); do printf '  "col_%d_%d" %s%s\n' "$i" "$j" "$([ $((j%2)) = 0 ] && echo NUM || echo TEXT)" "$([ "$j" -lt "$2" ] && echo ,)"; done
    printf ');\n\n'
  done
}
whole() {  # every CREATE TABLE opened in $1 is closed, and the count of ");" lines matches
  awk '/^CREATE TABLE/{if(o)bad=1; o=1; n++} /^\);/{if(!o)bad=1; o=0; c++} END{exit (bad||o||n!=c||n==0)}' "$1"
}
mksch 40 30 > "$T/big.sql"; BIG=$(wc -c < "$T/big.sql")
awk -v cap=$((BIG+10)) -v stats="$T/st0" -f "$CUT" "$T/big.sql" > "$T/c0.sql"
ok D.under_cap_identical  cmp "$T/big.sql" "$T/c0.sql"
ok D.under_cap_stats      test "$(cat "$T/st0")" = "40 40 $BIG 0"
NOTES=$(grep -c 'SKIPPED' "$T/big.sql")
awk -v cap=$((BIG-200)) -v stats="$T/st1" -f "$CUT" "$T/big.sql" > "$T/c1.sql"
ok D.rung1_notes_first    bash -c "! grep -q SKIPPED '$T/c1.sql' && grep -q '^-- Book.xlsx \[s1\]' '$T/c1.sql' && [ \$(grep -c '^CREATE TABLE' '$T/c1.sql') = 40 ] && read k t b r < '$T/st1' && [ \$r = 1 ] && [ \$b -le $((BIG-200)) ]"
ok D.rung1_whole          whole "$T/c1.sql"
NB=$(grep -v '^--' "$T/big.sql" | grep -v '^$' | wc -c)
awk -v cap=$((NB+5)) -v stats="$T/st2" -f "$CUT" "$T/big.sql" > "$T/c2.sql"
ok D.rung2_no_comments    bash -c "! grep -q '^--' '$T/c2.sql' && [ \$(grep -c '^CREATE TABLE' '$T/c2.sql') = 40 ] && [ \$(cut -d' ' -f4 '$T/st2') = 2 ]"
# the > cap fixture proper: a cap that lands mid-table under head -c
CAP=$((NB/3+37))
ok D.headc_was_partial    bash -c "head -c $CAP '$T/big.sql' > '$T/h.sql'; ! awk '/^CREATE TABLE/{o=1} /^\);/{o=0} END{exit o}' '$T/h.sql'"
awk -v cap=$CAP -v stats="$T/st3" -f "$CUT" "$T/big.sql" > "$T/c3.sql"
read -r K3 T3 B3 R3 < "$T/st3"
ok D.rung3_no_partial     whole "$T/c3.sql"
ok D.rung3_stats          bash -c "[ $R3 = 3 ] && [ $T3 = 40 ] && [ $K3 -gt 0 ] && [ $K3 -lt 40 ] && [ $B3 -le $CAP ] && [ $B3 = \$(wc -c < '$T/c3.sql') ] && [ \$(grep -c '^CREATE TABLE' '$T/c3.sql') = $K3 ]"
ok D.rung3_in_order       bash -c "[ \"\$(grep -o '^CREATE TABLE \"book_xlsx_s[0-9]*\"' '$T/c3.sql' | head -n $K3)\" = \"\$(grep -o '^CREATE TABLE \"book_xlsx_s[0-9]*\"' '$T/big.sql' | head -n $K3)\" ]"
ok D.rung3_kept_bodies    bash -c "diff <(grep -v '^--' '$T/big.sql' | grep -v '^$' | head -n $(( K3 * 32 ))) '$T/c3.sql'"
# a real > 150000 B corpus schema (crossapp soc-43-5061.00_task-11371_v2, 212 KB, 423 tables) when present
RS=/workspace/datasets/microcosmo/crossapp-cases-1224/cases/soc-43-5061.00_task-11371_v2/files/schema.prg.sql
if [ -s "$RS" ]; then
  awk -v cap=150000 -v stats="$T/str" -f "$CUT" "$RS" > "$T/cr.sql"
  ok D.real_212k_whole    whole "$T/cr.sql"
  ok D.real_212k_fits     bash -c "read k t b r < '$T/str'; [ \$b -le 150000 ] && [ \$t = \$(grep -c '^CREATE TABLE' '$RS') ]"
else echo "skip D.real: $RS absent"; fi
# end to end: PRG_ASK_PLAN (no model) + a tiny PRG_ASK_SCHEMA_CAP -> stderr line + meta.schema_cut; default cap -> neither
if command -v bin2md >/dev/null 2>&1; then
  mkdir -p "$T/dcase"; for i in 1 2 3; do printf 'region,amount\nNorth,%d\nSouth,2\n' "$i" > "$T/dcase/s$i.csv"; done
  export COPILOT_AGENT_SESSION_ID="ask-schema-d-$$" PRG_ASK_NO_MODEL=1 PRG_ASK_RAW_S=5
  DO="$("$HERE/prg-ask.sh" "$T/dcase" 'amount in s1.csv' 2>/dev/null | jq -r '.artifacts_dir // empty')"   # corpus build
  DT="$(grep -o '^CREATE TABLE "[^"]*s1[^"]*"' "$DO/schema.prg.sql" 2>/dev/null | head -1 | cut -d'"' -f2)"
  if [ -n "$DT" ]; then
    printf '{"terms":["North"],"tables":[{"table":"%s","where":""}]}' "$DT" > "$T/d.plan.json"
    PRG_ASK_PLAN="$T/d.plan.json" PRG_ASK_SCHEMA_CAP=120 "$HERE/prg-ask.sh" "$T/dcase" 'amount in s1.csv' > "$T/d1.json" 2> "$T/d1.err"
    NT=$(grep -c '^CREATE TABLE' "$DO/schema.prg.sql")   # 3 csv + bin2md's _names
    ok D.e2e.stderr_line   grep -q "^prg-ask schema cut: [0-9]* of $NT tables" "$T/d1.err"
    ok D.e2e.meta          jq -e --argjson n "$NT" '.meta.schema_cut | (.total==$n and .kept>0 and .kept<$n and .bytes<=120)' "$T/d1.json"
    PRG_ASK_PLAN="$T/d.plan.json" "$HERE/prg-ask.sh" "$T/dcase" 'amount in s1.csv' > "$T/d2.json" 2> "$T/d2.err"
    ok D.e2e.no_cut_silent bash -c "! grep -q 'schema cut' '$T/d2.err' && jq -e '.meta.schema_cut == null' '$T/d2.json'"
  else fail=$((fail+1)); echo "FAIL D.e2e: no s1 table in $DO/schema.prg.sql"; fi
else echo "skip D.e2e: bin2md not on PATH"; fi

echo "ask-schema: $pass pass, $fail fail"
[ "$fail" -eq 0 ]

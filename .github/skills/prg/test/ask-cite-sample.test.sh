#!/usr/bin/env bash
# 115/S.1 gate: a capped cite is a SAMPLE, not data -- prg-ask keeps the aggregate beside it.
# V.2 (onx mrr_variance): "precise fallback" -> self-check "re-plan: capped cite" staged 4 of 3620 MRR rows and NO
# agg; the model SUMIFS'd the sample (34.6M vs gold 2,464.6M).  Fixture: one 3620-row MRR sheet (Customer, End Market,
# month cols), two shapes so both capped-cite paths fire:
#   narrow (4 cols)          -> precise fallback -> self-check FAIL -> capped cite  (+ 115/S.1 agg)
#   wide   (42 cols, >100k)  -> precise fallback -> bigtable column map cite        (+ 115/S.1 agg)
# Plan (PRG_ASK_PLAN, model-free) = the V.2 shape: cols only, NO agg/wagg -- the agg must come from the question.
# Asserts per shape: sql[] holds kind=agg (rows_total 3620, truncated false, no LIMIT) AND kind=cite (cap/cite <= 10,
# truncated true); the agg's per-End-Market SUM(Dec-2025) == the full-table python sums; agg before cite.
# Plus: PRG_ASK_CITE_AGG=0 restores the old shape (no agg) -- the switch works and the fixture does reach the bug.
set -u
export LC_ALL=C
HERE="$(cd "$(dirname "$0")/.." && pwd)"
T="$(mktemp -d "${TMPDIR:-/tmp}/.cs.XXXXXX")"; trap 'rm -rf "$T"' EXIT
python3 -c 'import openpyxl' 2>/dev/null || { echo "SKIP: python3 openpyxl missing"; exit 2; }
python3 - "$T" <<'EOF' > "$T/gold.json"
import sys, json, os, openpyxl
t = sys.argv[1]; mk = ["Enterprise", "Individual", "SMB", "Public Sector"]; N = 3620
gold = {}
for shape, months in (("narrow", ["Nov-2025"]), ("wide", ["M%02d" % i for i in range(39)])):
    os.makedirs(f"{t}/{shape}"); wb = openpyxl.Workbook(); ws = wb.active; ws.title = "MRR"
    ws.append(["Customer", "End Market"] + months + ["Dec-2025"]); g = {}
    for i in range(N):
        m = mk[i % 4]; dec = 1000 + (i * 7919) % 900000
        ws.append([f"C{i:05d}", m] + [100 + (i * 31 + j * 17) % 5000 for j in range(len(months))] + [dec])
        g[m] = g.get(m, 0) + dec
    wb.save(f"{t}/{shape}/mrr.xlsx"); gold[shape] = g
print(json.dumps(gold))
EOF
echo '{"terms":[],"tables":[{"table":"mrr_xlsx_mrr","where":"","cols":["end_market","dec_2025"]}]}' > "$T/plan.json"
Q="total ARR by End Market for Dec-2025"
pass=0; fail=0
ok() { if eval "$2"; then pass=$((pass+1)); printf 'ok   %s\n' "$1"; else fail=$((fail+1)); printf 'FAIL %s\n' "$1"; fi; }
for s in narrow wide; do
  PRG_ASK_NO_MODEL=1 PRG_ASK_ANSWER_CACHE=0 PRG_ASK_PLAN="$T/plan.json" PRG_ASK_OUT="$T/$s.json" \
    "$HERE/prg-ask.sh" "$T/$s" "$Q" >/dev/null 2>"$T/$s.err"
  ok "$s: prg-ask rc 0 + answer" "[ -s '$T/$s.json' ]"
  case $s in narrow) ok "$s: reached the self-check capped cite" "grep -q 're-plan: capped cite' '$T/$s.err'" ;;
             wide)   ok "$s: reached the bigtable column-map cite" "jq -e 'any(.sql[]; .kind==\"cite\" and .op.kind==\"rows\")' '$T/$s.json' >/dev/null && grep -q 'bigtable cite' '$T/$s.err'" ;; esac
  A='[.sql[]|select(.kind=="agg")][0]'; C='[.sql[]|select(.kind=="cite")][0]'
  ok "$s: agg rows_total 3620, truncated false" "jq -e '$A | .rows_total==3620 and .truncated==false' '$T/$s.json' >/dev/null"
  ok "$s: agg SQL has no LIMIT, has GROUP BY end_market" "jq -e '$A | (.sql|test(\"LIMIT\";\"i\")|not) and (.sql|test(\"GROUP BY t.\\\"end_market\\\"\"))' '$T/$s.json' >/dev/null"
  ok "$s: cite capped (<= 10) and truncated" "jq -e '$C | ((.cap // .op.limit // 99) <= 10) and .rows_returned <= 10 and .truncated==true and .rows_total==3620' '$T/$s.json' >/dev/null"
  ok "$s: agg listed before the cite" "jq -e '([.sql[].kind]|index(\"agg\")) < ([.sql[].kind]|index(\"cite\"))' '$T/$s.json' >/dev/null"
  # agg values == the full-table sums: the agg q's group rows -> {end_market: sum_dec_2025}
  jq -c "($A).q as \$q | [.groups[]|select(.q==\$q)][0] | (.cols|index(\"end_market\")) as \$m | (.cols|index(\"sum_dec_2025\")) as \$v
         | [.rows[] | {key:(.[\$m+2]|tostring), value:(.[\$v+2]|tonumber)}] | from_entries" "$T/$s.json" > "$T/$s.agg" 2>/dev/null
  ok "$s: agg SUM(Dec-2025) by End Market == full-table sums $(jq -c . "$T/$s.agg" 2>/dev/null)" \
     "jq -e --slurpfile g '$T/gold.json' '. == \$g[0].$s' '$T/$s.agg' >/dev/null"
done
# the switch: off = the pre-S.1 shape (the narrow fixture really is the V.2 bug: a capped cols pick, no agg)
PRG_ASK_CITE_AGG=0 PRG_ASK_NO_MODEL=1 PRG_ASK_ANSWER_CACHE=0 PRG_ASK_PLAN="$T/plan.json" PRG_ASK_OUT="$T/off.json" \
  "$HERE/prg-ask.sh" "$T/narrow" "$Q" >/dev/null 2>"$T/off.err"
ok "PRG_ASK_CITE_AGG=0: no agg (the V.2 bug shape, capped sample only)" "jq -e '([.sql[]|select(.kind==\"agg\")]|length)==0 and any(.sql[]; .cap != null)' '$T/off.json' >/dev/null"
# a non-aggregate ask over the same capped table gets no synthesized agg
PRG_ASK_NO_MODEL=1 PRG_ASK_ANSWER_CACHE=0 PRG_ASK_PLAN="$T/plan.json" PRG_ASK_OUT="$T/list.json" \
  "$HERE/prg-ask.sh" "$T/narrow" "list the customers in the End Market column" >/dev/null 2>"$T/list.err"
ok "non-aggregate ask: no agg synthesized" "jq -e '([.sql[]|select(.kind==\"agg\")]|length)==0' '$T/list.json' >/dev/null"
echo "ask-cite-sample: pass=$pass fail=$fail"
[ "$fail" = 0 ]

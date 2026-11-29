#!/usr/bin/env bash
# 115 U.1 (F1+F4): the 115/S.1 cite-agg (jq/intent-agg.jq) picks the ASKED measure.  Fixture = the 115.T mrr_variance
# replay (question + the b2 bigtable schema, bin2md 59ab8ea): "total MRR for December 2025 and for December 2024 for
# each Account Type" must give SUM(dec_2024__num), SUM(_1767139200__num) .. GROUP BY account_type -- not
# SUM(account_type), not a bare count.  Months match by date label (Dec-2024 / epoch / 2025-12-31), __num preferred.
cd "$(dirname "$0")/.." || exit 1
p=0; f=0
ok() { p=$((p+1)); echo "PASS $1"; }; ko() { f=$((f+1)); echo "FAIL $1"; }
has() { if grep -qF -- "$2" <<<"$S"; then ok "$1"; else ko "$1 (no $2 in: $S)"; fi; }
not() { if grep -qF -- "$2" <<<"$S"; then ko "$1 ($2 in: $S)"; else ok "$1"; fi; }
F=test/fixtures/mrr-variance-115u
ia() { jq -r -L jq --arg q "$1" --slurpfile S "${2:-$F/schema.prg.json}" 'include "intent-agg"; intent_agg($q; $S; null) | .sql' $F/pick.json; }
S=$(ia "$(cat $F/q.txt)")
has "Dec 2024 measure (__num)"   'SUM(t."dec_2024__num")'
has "Dec 2025 measure (epoch hdr, __num)" 'SUM(t."_1767139200__num")'
has "group by account type"      'GROUP BY t."account_type"'
not "group key never SUMmed"     'SUM(t."account_type")'
# the U.2 header name (2025-12-31 instead of the epoch) matches the same way
T=$(mktemp); trap 'rm -f "$T"' EXIT
jq '.tables[].columns[] |= (if .name == "1767139200" then .name = "2025-12-31" else . end)' $F/schema.prg.json > "$T"
S=$(ia "$(cat $F/q.txt)" "$T"); has "U.2 date-named header matched" 'SUM(t."_1767139200__num")'
# old behaviour kept: a numeric column the question names is summed, a text group key after "by"
S=$(ia "total first active month arr by end market"); has "named numeric still summed" 'SUM(t."first_active_month_arr")'
not "no month cols without a month asked" '_1767139200'
S=$(ia "show me the customers"); [ -z "$S" ] && ok "no agg asked -> none" || ko "no agg asked -> $S"
echo "ask-agg-measure-115u: $p pass, $f fail"; [ $f -eq 0 ]

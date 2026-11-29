# intent-agg.jq -- prg-ask 115/S.1: the agg a capped cite must keep beside it.
# A capped cite (self-check "re-plan: capped cite", bigtable column map) is a SAMPLE of the rows; the answer
# to "total ARR by End Market" is an aggregate over ALL the rows the WHERE keeps.  Module: include "intent-agg";
# <pick> | intent_agg($q; $S; $mp)  ($q question, $S slurped schema.prg.json, $mp model plan or null).
# Output: one kind=agg pick (by "cite-agg") run over the full WHERE (no LIMIT), or nothing when neither the plan
# (.agg / .wagg) nor the question (sum/count/total/average/by/per + a numeric column it names) asks for one.
def _ia_named($c; $l; $lu): ($c.sqlname | ascii_downcase) as $s | ($c.name // "" | ascii_downcase) as $n
  | (($s | length) >= 3 and ($lu | test("(^|_)" + $s + "(_|$)"))) or (($n | length) >= 3 and ($l | contains($n)))
    or (($s | length) >= 4 and ($l | contains($s | gsub("_"; " "))));
# 115 U.1 (F1+F4): year-months a text names ("December 2025", "Dec-2024", "2025-12", "2025-12-31") as "YYYY-MM";
# a column header names one when it is such a label or an epoch-seconds date header (bin2md hdr .v, U.2 renames it).
def _ia_mi: {jan:1,feb:2,mar:3,apr:4,may:5,jun:6,jul:7,aug:8,sep:9,oct:10,nov:11,dec:12};
def _ia_ym($y; $m): ($y | if length == 2 then "20" + . else . end) + "-" + (($m | tostring) | if length == 1 then "0" + . else . end);
def _ia_months: ascii_downcase as $s
  | ([$s | scan("\\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\\.?[ ,/'_-]*([0-9]{4}|[0-9]{2})\\b")
      | _ia_ym(.[1]; _ia_mi[.[0]])]
     + [$s | scan("\\b(20[0-9]{2}|19[0-9]{2})[-/](0?[1-9]|1[0-2])\\b") | _ia_ym(.[0]; (.[1] | tonumber))]) | unique;
def _ia_colmonth: (.name // "" | tostring) as $n
  | if ($n | test("^[0-9]{9,10}(\\.0+)?$")) and (($n | tonumber) >= 315532800) and (($n | tonumber) <= 4102444800)
    then [$n | tonumber | floor | todate | .[0:7]] else ($n | _ia_months) end;
# X__num when bin2md wrote the twin (11 C.2: a NUM column holding any text -> ntxt > 0), else X
def _ia_num: if (.ntxt // 0) > 0 then .sqlname + "__num" else .sqlname end;
def intent_agg($q; $S; $mp):
. as $p
| ($S[0].tables[] | select(.sqlname == $p.sqlname)) as $t
| ([($mp // {}).tables[]? | select(.table == $p.sqlname)][0] // {}) as $m
| ($q | ascii_downcase) as $l
| ($l | gsub("[^a-z0-9]+"; "_")) as $lu
| (if ($p.filter | type) == "string" and $p.filter != "" then " WHERE " + $p.filter else "" end) as $wh
| ("FROM \"" + $p.sqlname + "\" t" + $wh) as $from
| ((($m.agg // "") | tostring) as $a | if $a != "" then $a else (($m.wagg // "") | tostring) end) as $pa
| if $pa != "" then
    $p + {by:"cite-agg", kind:"agg", sql:("SELECT MIN(t.rowid) AS _row, " + $pa + " " + $from)}
    | del(.cite, .cap, .tot, .labcols)
  elif ($l | test("\\b(total|sum|count|how many|number of|average|avg|mean|by|per)\\b")) | not then empty
  else
    # the group key: a column the question names after "by" / "per" / "for each" (End Market <- "by end market");
    # text or numeric (U.1: b2 "Account Type" is typed n) -- never a month / date column
    ([$l | scan("\\b(?:by|per|for each)\\s+([a-z0-9 _-]+)") | .[0]] | join(" ")) as $after
    | ([$t.columns[] | select(.type == "s" or .type == "n") | select((_ia_colmonth | length) == 0) | . as $c
        | ($c.name // "" | ascii_downcase) as $n
        | select((($n | length) >= 3 and ($after | contains($n)))
                 or ($after | gsub("[^a-z0-9]+"; "_") | test("(^|_)" + ($c.sqlname | ascii_downcase) + "(_|$)")))
        | .sqlname][:1]) as $g
    # the measure: month columns the question's dates name (U.1 F4), then numeric cols it names -- never a group key
    | ($q | _ia_months) as $qm
    | ([$t.columns[] | select(.type == "n") | select(($qm | length) > 0 and (_ia_colmonth | any(IN($qm[]))))] ) as $mc
    | ([$t.columns[] | select(.type == "n") | select((.sqlname | IN($g[])) | not) | select((_ia_colmonth | length) == 0)
        | select(_ia_named(.; $l; $lu))]) as $n0
    | (if ($mc + $n0 | length) > 0 then [($mc + $n0)[] | _ia_num] | unique_by(.)
       else [($m.cols // [])[] | select(type == "string") as $c | $t.columns[] | select(.sqlname == $c and .type == "n")
             | select((.sqlname | IN($g[])) | not) | _ia_num] end) as $nc
    | (if ($l | test("\\b(average|avg|mean)\\b")) then "avg" else "sum" end) as $fn
    | if ($nc | length) == 0 and ($g | length) == 0 then empty else
        ([$g[] | "t.\"" + . + "\" AS " + .] + ["COUNT(*) AS n"]
         + [$nc[] | "\($fn | ascii_upcase)(t.\"" + . + "\") AS \($fn)_" + .]) as $sel
        | $p + {by:"cite-agg", kind:"agg",
                sql:("SELECT MIN(t.rowid) AS _row, " + ($sel | join(", ")) + " " + $from
                     + (if ($g | length) > 0 then " GROUP BY " + ($g | map("t.\"" + . + "\"") | join(", ")) else "" end)),
                op:{kind:"group", table:$p.sqlname, where:$p.filter, keys:$g,
                    aggs:([{fn:"count", col:"*"}] + [$nc[] | {fn:$fn, col:.}])}}
        | del(.cite, .cap, .tot, .labcols)
      end
  end;

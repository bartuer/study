# agg-sql.jq -- 141D: the plan's `agg` is a select-list, but the model (prompt Shape 126 E3: "rank = GROUP BY the
# entity ORDER BY the measure DESC LIMIT N") often writes its tail there too:
#   t."class", SUM(t."amount") AS total GROUP BY t."class" ORDER BY total DESC LIMIT 3
# Spliced before FROM that was `near "FROM": syntax error` -> HARD -> one more 4m plan LLM call (19/458 w6final asks,
# 6/6 replayed).  agg_split cuts the top-level GROUP BY / HAVING / ORDER BY / LIMIT tail (outside quotes and
# parens); agg_sql puts it after FROM/WHERE.  Module: include "agg-sql";
def agg_split:
  . as $s | explode as $c
  | reduce range(0; $c | length) as $i ({d: 0, q: null, cut: null};
      if .cut then .
      elif .q then (if $c[$i] == .q then .q = null else . end)
      elif $c[$i] == 39 or $c[$i] == 34 then .q = $c[$i]
      elif $c[$i] == 40 then .d += 1
      elif $c[$i] == 41 then .d -= 1
      elif .d == 0 and ($c[$i] == 32 or $c[$i] == 9 or $c[$i] == 10)
           and ($s[$i:] | test("^\\s+(GROUP\\s+BY|HAVING|ORDER\\s+BY|LIMIT)\\b"; "i")) then .cut = $i
      else . end)
  | if .cut then {sel: $s[:.cut], tail: $s[.cut:]} else {sel: $s, tail: ""} end;
# $wh = "" or " WHERE <cond>"
def agg_sql($ag; $tb; $wh):
  ($ag | agg_split) as $x
  | "SELECT MIN(t.rowid) AS _row, " + $x.sel + " FROM \"" + $tb + "\" t" + $wh + $x.tail;

# num-probe.jq -- plan 107 E.3 (G4, sql/GUIDE.md §6): an agg cell is verified three ways, never a silent pick.
#   ran   = the cell the agg SQL returned (what the answer carries)
#   num   = the same FN over t."X__num" / the GUIDE §1 recipe (jq/num-rewrite.jq), same WHERE
#   cells = jq over the cited cells of X (GUIDE §1 recipe in jq; null when the cite is capped below rows_total)
# Disagreement (ran vs num, or ran vs cells) -> meta.num_disagree; the answer is not changed.
# Modes (--arg mode):
#   items  input {sql, table, hdr:[alias...], row:[v...]} -> one {alias, fn, col, ran, item} per select-list item
#          FN(<expr>) AS alias, FN in SUM|AVG|TOTAL|MIN|MAX, <expr> naming exactly one column t."X" (X__num -> X)
#   cells  input {fn, vals:[cell...]}                    -> the FN over the numbers among vals (null when none;
#          TOTAL -> 0.0), 'n/a' / '' / 'abc' / '1.2.3' are not numbers (same guard as num-rewrite.jq G)
#   same   input {a, b}                                  -> true when both null or both numbers within 1e-9 rel

def split_top:
  reduce (explode[] | [.] | implode) as $c ({d: 0, q: null, cur: "", out: []};
    if .q != null then .cur += $c | (if $c == .q then .q = null else . end)
    elif $c == "'" or $c == "\"" then .cur += $c | .q = $c
    elif $c == "(" then .cur += $c | .d += 1
    elif $c == ")" then .cur += $c | .d -= 1
    elif $c == "," and .d == 0 then .out += [.cur] | .cur = ""
    else .cur += $c end)
  | .out + [.cur] | map(gsub("^\\s+|\\s+$"; ""));

def unq: if startswith("\"") then .[1:-1] | gsub("\"\""; "\"") else . end;

def cellnum:
  if type == "number" then .
  elif type != "string" then null
  else (gsub("^\\s+|\\s+$"; "") | gsub("[,$%]"; "")) as $u
    | ($u | gsub("[()]"; "") | sub("-+$"; "") | sub("^[-+]+"; "")) as $g
    | if $g == "" or ($g | test("[^0-9.]")) or ($g | test("\\..*\\.")) then null
      elif ($u | test("^\\(.*\\)$")) then ($u | gsub("[()]"; "") | tonumber? // null) | if . == null then null else -. end
      elif ($u | test("^.+-$")) then ($u | sub("-+$"; "") | tonumber? // null) | if . == null then null else -. end
      else ($u | tonumber? // null) end
  end;

def near($a; $b): ($a - $b | fabs) <= 1e-9 * (1 + ($b | fabs));

if $ARGS.named.mode == "items" then
  .table as $tbl | .hdr as $h | .row as $r
  | (.sql | capture("^SELECT\\s+(?<sel>.*?)\\s+FROM\\s+\"(?:[^\"]|\"\")+\"\\s+t(?:\\s|$)"; "s").sel // "") | split_top[]
  | capture("^(?<fn>(?i:SUM|AVG|TOTAL|MIN|MAX))\\s*\\((?<body>.*)\\)\\s+(?i:AS)\\s+(?<alias>\"(?:[^\"]|\"\")+\"|[A-Za-z_][A-Za-z0-9_]*)$"; "s")?
  | (.alias | unq) as $a
  | ([.body | match("t\\.(\"(?:[^\"]|\"\")+\"|[A-Za-z_][A-Za-z0-9_]*)"; "g") | .captures[0].string | unq | sub("__num$"; "")]
     | unique) as $cols
  | select(($cols | length) == 1)
  | ($h | index($a)) as $i
  | {alias: $a, fn: (.fn | ascii_upcase), col: $cols[0], ran: (if $i == null then null else $r[$i] end),
     item: ((.fn | ascii_upcase) + "(t.\"" + ($cols[0] | gsub("\""; "\"\"")) + "\") AS \"" + ($a | gsub("\""; "\"\"")) + "\"")}
elif $ARGS.named.mode == "cells" then
  .fn as $fn | [.vals[] | cellnum | select(. != null)] as $n
  | if ($n | length) == 0 then (if $fn == "TOTAL" then 0 else null end)
    elif $fn == "SUM" or $fn == "TOTAL" then ($n | add)
    elif $fn == "AVG" then ($n | add) / ($n | length)
    elif $fn == "MIN" then ($n | min)
    else ($n | max) end
else
  (.a | if type == "string" then (tonumber? // .) else . end) as $a
  | (.b | if type == "string" then (tonumber? // .) else . end) as $b
  | if $a == null and $b == null then true
    elif ($a | type) == "number" and ($b | type) == "number" then near($a; $b)
    else false end
end

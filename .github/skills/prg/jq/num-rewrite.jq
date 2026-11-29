# num-rewrite.jq -- plan 107 B.2: every numeric site a model writes in a plan `where` / `agg` / `wagg` runs on a
# correct number (sql/GUIDE.md §1).  Deterministic, no model.
# Input:  {schema: "<schema.prg.sql text>", plan: {tables:[{table, where, agg, ...}]}, num: {tbl: {col: true|false}}}
#   num = the probe (prg-ask.sh numrw): does column hold mostly numbers?  Only asked for MIN/MAX on a column with
#   no __num twin (MIN(t."ts") on a date text must stay lexical).
# --arg mode refs  -> TSV "tbl \t col \t probe SQL" of the MIN/MAX columns the probe must measure (no rewrite);
#                     the probe SELECTs 1 when more than half the non-empty cells are numbers
# default          -> {plan: <rewritten>, rw: [{table, col, to: "X__num"|"recipe", site}]}
# Sites (alias t only; built join/IN keys are never model-written, never seen here):
#   CAST(t."X" AS REAL|INTEGER|INT|NUMERIC|FLOAT|DOUBLE)         -> N(X)
#   SUM|AVG|TOTAL(t."X")                                          -> FN(N(X))
#   MIN|MAX(t."X")  when X has __num or the probe says numeric    -> FN(N(X))
#   t."X" <,>,<=,>=,BETWEEN <number>  /  <number> <op> t."X"      -> N(X) <op> <number>  ('500' literal -> 500)
# N(X) is NULL for a non-number ('n/a', '', 'abc'), never 0.0:
#   X__num exists -> t."X__num" bare (bin2md 11 C: __num is the whole cell or NULL; pinned in core.PIN, 107 Z.3)
#   X TEXT/refused, no twin -> CASE WHEN typeof(X) num THEN X WHEN <G> THEN <R> END
#   X NUM, no twin -> unchanged (bin2md 11 C.2: a NUM column holding any text gets a __num twin, so NUM with no
#     twin is all numbers; 107 Z.3 dropped the interim B.2 guards)
#   R = GUIDE §1 recipe (strip , $ % ; (x) and trailing x- negative); G = a number is all that is left after
#   stripping , $ % ( ) and an outer sign (so '2024-08-03', '1.2.3', 'n/a' are not numbers).
# Skipped: X__num/__dt/__sec themselves, a column with a __dt/__sec twin (a date/clock), anything not in the schema.

def schema_map:
  reduce (split("\n")[]) as $l ({cur:null, t:{}};
    if ($l | test("^\\s*CREATE TABLE")) then
      ($l | capture("CREATE TABLE\\s+(\"(?<q>(?:[^\"]|\"\")+)\"|(?<b>[A-Za-z_][A-Za-z0-9_]*))")) as $m
      | (($m.q // $m.b) | gsub("\"\""; "\"")) as $n | .cur = $n | .t[$n] = {}
    elif .cur != null and ($l | test("^\\s*\\);?\\s*$")) then .cur = null
    elif .cur != null and ($l | test("^\\s*\"(?:[^\"]|\"\")+\"\\s+[A-Za-z]+")) then
      ($l | capture("^\\s*\"(?<c>(?:[^\"]|\"\")+)\"\\s+(?<ty>[A-Za-z]+)")) as $c
      | .t[.cur][$c.c | gsub("\"\""; "\"")] = {type: ($c.ty | ascii_upcase), refused: ($l | test("--\\s*refused"))}
    else . end) | .t;

def unq: if startswith("\"") then .[1:-1] | gsub("\"\""; "\"") else . end;
def qi: "\"" + gsub("\""; "\"\"") + "\"";
def REF: "t\\.(?<col>\"(?:[^\"]|\"\")+\"|[A-Za-z_][A-Za-z0-9_]*)";
def NUMLIT: "(?<num>[-+]?(?:[0-9]+(?:\\.[0-9]*)?|\\.[0-9]+))";
# string literals are hidden as \u0001<i>\u0001 so no site inside a literal is rewritten; numeric ones may be compared
def LITREF: "\u0001(?<lit>[0-9]+)\u0001";
def isnumlit: test("^\\s*[-+]?(?:[0-9]+(?:\\.[0-9]*)?|\\.[0-9]+)\\s*$");

# SQL pieces over a column expression $x
def strip($x; $chars): reduce ($chars | split(""))[] as $c ($x; "replace(" + . + ",'" + $c + "','')");
def U($x): strip("trim(" + $x + ")"; ",$%");
def G($x): ("ltrim(rtrim(" + strip("trim(" + $x + ")"; ",$%()") + ",'-'),'-+')") as $s
  | "(" + $s + " <> '' AND " + $s + " NOT GLOB '*[^0-9.]*' AND " + $s + " NOT GLOB '*.*.*')";
def R($x): U($x) as $u
  | "(CASE WHEN " + $u + " GLOB '(*)' THEN -1.0*CAST(replace(replace(" + $u + ",'(',''),')','') AS REAL)"
  + " WHEN " + $u + " GLOB '?*-' THEN -1.0*CAST(rtrim(" + $u + ",'-') AS REAL)"
  + " ELSE CAST(" + $u + " AS REAL) END)";
def N($c; $twin):
  ("t." + ($c | qi)) as $x
  | if $twin then "t." + (($c + "__num") | qi)
    else "(CASE WHEN typeof(" + $x + ") IN ('integer','real') THEN " + $x + " WHEN " + G($x) + " THEN " + R($x) + " END)" end;

def caps: [.captures[] | select(.name != null) | {(.name): .string}] | add;

# per column: null = leave it, else {twin}
def target($S; $tbl; $c):
  ($S[$tbl] // {}) as $T
  | if ($c | test("__(num|dt|sec)$")) or $T[$c] == null or $T[$c + "__dt"] != null or $T[$c + "__sec"] != null then null
    elif $T[$c + "__num"] != null then {twin: true}
    elif $T[$c].type == "NUM" and ($T[$c].refused | not) then null
    else {twin: false} end;

# mark: \u0003<col>\u0004 placeholder (later passes do not see t."X" inside it), expanded at the end
def mark($c): "\u0003" + $c + "\u0004";

def hide_lits:
  . as $s | [match("'(?:[^']|'')*'"; "g") | .string] as $L
  | {s: (reduce range(0; $L | length) as $i ($s; sub("'(?:[^']|'')*'"; "\u0001\($i)\u0001"))), L: $L};

def rw_expr($S; $tbl; $num):
  if . == null or (type != "string") or . == "" then {s: ., cols: []} else
  hide_lits as $h
  | def ok($c): target($S; $tbl; $c) != null;
    def okmm($c): target($S; $tbl; $c) as $t | $t != null and ($t.twin or ($num[$tbl][$c] // false));
    def litnum($i): $h.L[$i | tonumber][1:-1] | gsub("''"; "'") | select(isnumlit) | gsub("\\s"; "");
  ($h.s
   | gsub("(?<all>(?i:CAST)\\s*\\(\\s*" + REF + "\\s+(?i:AS)\\s+(?i:REAL|INTEGER|INT|NUMERIC|FLOAT|DOUBLE)\\s*\\))";
       (.col | unq) as $c | if ok($c) then mark($c) else .all end)
   | gsub("(?<fn>\\b(?i:SUM|AVG|TOTAL))\\s*\\(\\s*(?<d>(?i:DISTINCT)\\s+)?" + REF + "\\s*\\)";
       (.col | unq) as $c | if ok($c) then .fn + "(" + (.d // "") + mark($c) + ")" else .fn + "(" + (.d // "") + "t." + .col + ")" end)
   | gsub("(?<fn>\\b(?i:MIN|MAX))\\s*\\(\\s*(?<d>(?i:DISTINCT)\\s+)?" + REF + "\\s*\\)";
       (.col | unq) as $c | if okmm($c) then .fn + "(" + (.d // "") + mark($c) + ")" else .fn + "(" + (.d // "") + "t." + .col + ")" end)
   # t."X" op number | t."X" op 'number' | t."X" BETWEEN n AND m
   | gsub(REF + "(?<op>\\s*(?:<=|>=|<(?![>=])|(?<![<-])>(?!=)|(?i:\\s+(?:NOT\\s+)?BETWEEN))\\s*)(?:" + NUMLIT + "|" + LITREF + ")(?![0-9.])";
       (.col | unq) as $c
       | (if .num != null then .num else (litnum(.lit) // null) end) as $n
       | if $n != null and ok($c) then mark($c) + .op + $n else "t." + .col + .op + (.num // ("\u0001" + .lit + "\u0001")) end)
   | gsub("(?<![A-Za-z0-9_.\"\u0001])(?:" + NUMLIT + "|" + LITREF + ")(?<op>\\s*(?:<=|>=|<(?![>=])|(?<!<)>(?!=))\\s*)" + REF;
       (.col | unq) as $c
       | (if .num != null then .num else (litnum(.lit) // null) end) as $n
       | if $n != null and ok($c) then $n + .op + mark($c) else (.num // ("\u0001" + .lit + "\u0001")) + .op + "t." + .col end)
   # BETWEEN's second bound: "<mark> BETWEEN n AND 'm'" -> m bare
   | gsub("(?<pre>\u0004(?i:\\s+(?:NOT\\s+)?BETWEEN)\\s*[-+0-9.]+\\s+(?i:AND)\\s*)" + LITREF;
       .pre + ((litnum(.lit)) // ("\u0001" + .lit + "\u0001")))
  ) as $s
  | ([$s | match("\u0003([^\u0004]*)\u0004"; "g") | .captures[0].string] | unique) as $cols
  | {s: ($s | gsub("\u0003(?<c>[^\u0004]*)\u0004"; N(.c; target($S; $tbl; .c).twin))
            | reduce range(0; $h.L | length) as $i (.; split("\u0001\($i)\u0001") | join($h.L[$i]))),
     cols: $cols}
  end;

(.schema // "" | schema_map) as $S
| (.num // {}) as $num
| if $ARGS.named.mode == "refs" then
    .plan.tables[]? | .table as $tbl
    | [.where, .agg, .wagg][] | select(type == "string") | hide_lits | .s
    | match("\\b(?i:MIN|MAX)\\s*\\(\\s*(?:(?i:DISTINCT)\\s+)?" + REF + "\\s*\\)"; "g") | caps | (.col | unq) as $c
    | target($S; $tbl; $c) | select(. != null and (.twin | not))
    | ("t." + ($c | qi)) as $x
    | [$tbl, $c, "SELECT (2*sum(CASE WHEN typeof(" + $x + ") IN ('integer','real') OR " + G($x) + " THEN 1 ELSE 0 END) > count(nullif(trim(" + $x + "),''))) FROM " + ($tbl | qi) + " t"] | @tsv
  else
    reduce (.plan.tables // [] | to_entries[]) as $e ({plan: .plan, rw: []};
      $e.value.table as $tbl
      | reduce ("where", "agg", "wagg") as $k (.;
          ($e.value[$k] | rw_expr($S; $tbl; $num)) as $r
          | if ($r.cols | length) == 0 then . else
              .plan.tables[$e.key][$k] = $r.s
              | .rw += [$r.cols[] | {table: $tbl, col: ., to: (if target($S; $tbl; .).twin then . + "__num" else "recipe" end), site: $k}]
            end))
    | .rw |= unique_by([.table, .col, .site])
  end

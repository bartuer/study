# sql-lint.jq -- plan 107 A.1: flag the silent-wrong-answer SQL shapes (sql/GUIDE.md §1, §1b, §3) per statement.
# Input (one JSON object):  {schema: "<schema.prg.sql text>", stmts: [{id:"01", sql:"..."}, ...]}
# Output: TSV lines  rule \t tbl \t col \t stmt   (deduped, statement order)
#   NUMTEXT  CAST(x AS REAL|INTEGER|NUMERIC), SUM/AVG/TOTAL/MIN/MAX(x) or x <,>,<=,>=,BETWEEN on a TEXT or refused
#            column with no __num twin -> the cast/aggregate reads '1,234' as 1, 'n/a' as 0 (GUIDE §1)
#   NUMTWIN  same, but the column HAS a "<x>__num" twin the SQL did not use
#   DATETXT  a compare/MIN/MAX on a text column that has a "<x>__dt" twin ('9/9/24' > '10/1/24', GUIDE §1b)
#   GLOB09   GLOB '[0-9]*' -- the guard that admits '1,234' and '45%' (sql/SKILL.md); '*[0-9]*' is not flagged
#   KEYCAST  a join / IN key converted to a number ('007' = '7', GUIDE §3); reported instead of NUMTEXT
#   NOROW    a SELECT with no _row / _row_<x> column (the answer cannot cite its cells)
# A NUM/REAL column, a __num/__dt/__sec column, rowid and anything not in the schema are never flagged.

# ---- schema: table -> {col: {type, refused}}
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

# ---- SQL helpers
def unq: if startswith("\"") then .[1:-1] | gsub("\"\""; "\"") else . end;
def strip_comments: gsub("--[^\n]*"; "");
# string literals blanked (keeps GLOB pattern test on the raw text): a numeric-looking literal -> '#',
# any other -> '' ; a compare against '' (e.g. an ISO date '2025-01-01', GUIDE §1b) is a text compare, not NUMTEXT
def blank_strings: gsub("'(?<s>(?:[^']|'')*)'"; if (.s | test("^\\s*[-+$]?[0-9][0-9.,]*%?\\s*$")) then "'#'" else "''" end);
def ID: "(?:\"(?:[^\"]|\"\")+\"|[A-Za-z_][A-Za-z0-9_]*)";
def REF: "(?:(?<al>[A-Za-z_][A-Za-z0-9_]*)\\.)?(?<col>" + ID + ")";

def caps: .captures | map(select(.name != null) | {(.name): .string}) | add;

# alias -> table for FROM/JOIN/comma-join "tbl" [AS] a
def aliases($S):
  [ match("(?i)(?<k>\\bFROM|\\bJOIN|,)\\s*(?<t>" + ID + ")(?:\\s+(?:AS\\s+)?(?<a>[A-Za-z_][A-Za-z0-9_]*))?"; "g")
    | caps as $c
    | ($c.t | unq) as $t | select($c.k != "," or $S[$t] != null)
    | {t: $t, a: (if $c.a == null or ($c.a | test("(?i)^(ON|WHERE|JOIN|LEFT|INNER|CROSS|OUTER|GROUP|ORDER|LIMIT|UNION|USING|NATURAL|HAVING)$")) then $t else $c.a end)} ];

def classify($kind):   # $kind: num | cmp | agg | str (compare against a non-numeric literal: lexical by intent, only DATETXT)
  .col as $c | .info as $i | .twins as $tw
  | if ($c | test("__(num|dt|sec)$")) or ($i.type | test("^(NUM|REAL|INT|INTEGER|NUMERIC)$")) and ($i.refused | not) then empty
    elif ($kind != "num") and ($tw | index($c + "__dt")) != null then "DATETXT"
    elif $kind == "str" then empty
    elif ($tw | index($c + "__num")) != null then "NUMTWIN"
    elif $i.type == "TEXT" or $i.refused then "NUMTEXT"
    else empty end;

def lint_stmt($S):
  .id as $id
  | (.sql | strip_comments) as $raw
  | ($raw | blank_strings) as $q
  | ($q | aliases($S)) as $al
  | def resolve_r: (.col | unq) as $col | .al as $ref_al
      | (if $ref_al != null then [$al[] | select(.a == $ref_al or .t == $ref_al) | .t] else [$al[].t] end) as $ts
      | first($ts[] | select($S[.] != null and $S[.][$col] != null)) as $t
      | {tbl: $t, col: $col, info: $S[$t][$col], twins: ($S[$t] | keys)};
    def refof: caps | {al, col} | resolve_r;
    def CASTX: "(?i)CAST\\s*\\(\\s*" + REF + "\\s+AS\\s+(?:REAL|INTEGER|INT|NUMERIC|FLOAT|DOUBLE)\\s*\\)";
    ( # KEYCAST: cast compared = to another ref/cast, or inside / in front of IN (
      [ ($q | match(CASTX + "\\s*(?:=(?!\\s*(?:-?[0-9.]|''|'#'))|(?i:IN)\\s*\\()"; "g")),
        ($q | match("(?<![<>!])(?:=|(?i:IN\\s*\\(\\s*SELECT(?:\\s+DISTINCT)?))\\s*" + CASTX[4:]; "g")) ]
      | map(refof | select(.tbl != null) | {rule: "KEYCAST", tbl, col}) ) as $kc
  | ($kc | map(.tbl + "." + .col)) as $kk
  | [ $kc[],
      ( $q | match(CASTX; "g") | refof | select(.tbl != null) | select((.tbl + "." + .col) as $k | ($kk | index($k)) == null)
        | {rule: classify("num"), tbl, col} ),
      ( $q | match("(?i)\\b(SUM|AVG|TOTAL|MIN|MAX)\\s*\\(\\s*(?:DISTINCT\\s+)?" + REF + "\\s*\\)"; "g")
        | refof | select(.tbl != null) | {rule: classify("agg"), tbl, col} ),
      ( $q | match(REF + "\\s*(?:<=|>=|<(?![>=])|(?<![<-])>(?!=)|(?i:BETWEEN\\b))(?<lit>\\s*'')?"; "g")
        | (caps.lit != null) as $s | refof | select(.tbl != null) | {rule: classify(if $s then "str" else "cmp" end), tbl, col} ),
      ( $q | match("(?<lit>''\\s*)?(?:<=|>=|(?<!<)>(?!=)|<(?![>=]))\\s*" + REF; "g")
        | (caps.lit != null) as $s | refof | select(.tbl != null) | {rule: classify(if $s then "str" else "cmp" end), tbl, col} ),
      ( $raw | match("(?i)(?:" + REF + "\\s+)?GLOB\\s+'\\[0-9\\]\\*'"; "g")
        | caps | {al, col} as $r
        | (if $r.col != null then ($r | resolve_r) else {} end) as $x
        | {rule: "GLOB09", tbl: ($x.tbl // "-"), col: ($x.col // "-")} ),
      ( if ($q | test("(?i)^\\s*(WITH|SELECT)\\b")) and ($q | test("\\b_row(_[A-Za-z0-9]+)?\\b") | not)
        then {rule: "NOROW", tbl: (first($al[] | select($S[.t] != null) | .t) // $al[0].t // "-"), col: "-"} else empty end )
    ]
  | map(select(.rule != null) | .stmt = $id) | unique_by([.rule, .tbl, .col]) | .[];

(.schema // "" | schema_map) as $S
| [ .stmts[] | lint_stmt($S) ] | .[] | [.rule, .tbl, .col, .stmt] | @tsv

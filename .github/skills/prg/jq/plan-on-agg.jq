# plan-on-agg.jq -- prg-ask 113/A.1: the plan's `on` keys + a totals/counts/averages question -> ONE
# GROUP BY JOIN SQL per joined table instead of whole-table `SELECT t.*` reads of every side.
# input: the PLAN json ({pick, model_plan:{tables, on}}).  args:
#   --slurpfile S schema.prg.json    --argjson fn ["count","sum","avg",...] (the question's agg words)
#   --argjson gd {tbl:{col:{n:distinct, v:[values when n <= 12]}}} (measured by the caller)   --argjson rmax 200
# Per connected component of picked tables linked by `on`: root = the table on most `on` pairs (ties: fewest rows, then plan
# order); every other table X is LEFT JOINed along the BFS path root -> ... -> X and grouped by the root key(s)
# plus X's low-cardinality text cols (plan cols, else any; distinct <= 12, root rows x product <= rmax); aggs = COUNT +
# the asked SUM/AVG/MIN/MAX over X's numeric cols (plan cols, else every numeric col).  A side's plan WHERE
# rides in its ON (x.rowid IN (...)), the root's in WHERE.  output: PLAN with the agg picks added and the
# unfiltered plain picks (and plan-on rowid pairs) of covered tables removed; .agg_cover = covered tables.
# 126/E2.1: a composite key `t.c1+c2` (prg-fanout 116/B.2, by:"composite") parses too -- c keeps "c1+c2" and every
# join / key list splits it (ks); the composite edge was silently dropped (agg_cover [], the FX join lost from the agg)
def tc: capture("^\"?(?<t>[A-Za-z0-9_]+)\"?\\.\"?(?<c>[A-Za-z0-9_]+(?:\\+[A-Za-z0-9_]+){0,2})\"?$");
def ks: split("+");
def q($c): "\"" + $c + "\"";
# 113 cd27: a join key "_row"/"rowid" is the SQLite rowid, not a column
def qa($a;$c): if ($c|ascii_downcase) == "_row" or ($c|ascii_downcase) == "rowid" then $a + ".rowid" else $a + "." + q($c) end;
# 115/B.1: a join is EQUALITY only (the former m() TRIM= OR LIKE "<key> %" fuzzy ON is gone); c__key (bin2md 12 B canon
# twin) on both sides when both tables carry it, else the raw columns
def kc($c): if ($c|ascii_downcase) == "_row" or ($c|ascii_downcase) == "rowid" then $c else $c + "__key" end;
# bin2md 12 B: a column with "kid" has the hidden GENERATED twin <sqlname>__key (absent from .columns)
def hk($t;$c): ($c|ascii_downcase) != "_row" and ($c|ascii_downcase) != "rowid"
  and any(($S[0].tables[]|select(.sqlname == $t)|.columns[]?); .sqlname == $c and ((.kid // 0) > 0));
def m($ta;$a;$ca;$tb;$b;$cb): if hk($ta; $ca) and hk($tb; $cb) then qa($a; kc($ca)) + " = " + qa($b; kc($cb))
  else qa($a; $ca) + " = " + qa($b; $cb) end;
($S[0].tables|map(select(.sqlname))|map({key:.sqlname, value:.})|from_entries) as $T
| ([.pick[]|select(.join_tbl == null)|.sqlname]|unique) as $pk
| ([(.model_plan.tables // [])[]|.table]) as $order
# 117/G.1 (h117y2o cd18): spec on (--argjson spec 1, --argjson dbc {tables:{t:[cols]}, views:{v:[members]}}) -> a
# fragment family (every member of a `<stem>__all` view picked, no member WHERE) is ONE side: its first member's name,
# read as the UNION ALL of the members (common cols); the BFS took one fragment per hop (claims whose shipment sat in
# part_2 were lost, recovered split per fragment, gold = the total).  Aggs read the c__num twin (SUM over "$80,922"
# text was 0).  Spec off / no dbc = byte-identical.
| (($ARGS.named.spec // 0) == 1 and ($ARGS.named.dbc // null) != null) as $spon
| . as $P0
| (if $spon then [($ARGS.named.dbc.views // {})|to_entries[]|.value as $ms
      |select(($ms|length) >= 2 and all($ms[]; IN($pk[]) and $T[.] != null)
        and all($ms[] as $t|$P0.pick[]|select(.sqlname == $t and .join_tbl == null); ((.filter // .plan_where)|type) != "string" or (.filter // .plan_where) == ""))
      |{key:$ms[0], value:{m:$ms, c:(reduce $ms[1:][] as $t ($ARGS.named.dbc.tables[$ms[0]] // []; . as $a|[$a[]|select(IN(($ARGS.named.dbc.tables[$t] // [])[]))]))}}]|from_entries
   else {} end) as $fam
| (reduce ($fam|to_entries[]) as $f ({}; reduce $f.value.m[] as $t (.; .[$t] = $f.key))) as $fmap
# 117/G.1 (h117y2o cd06): a date key is text in mixed shapes per fragment ("Mar 31, 2027" / 46477 / 2027-03-31) ->
# spec on, a join whose both sides carry the hidden c__dt twin (ISO) is ON c__dt; a family whose members only partly
# carry it gets a synthetic c__dt (the twin, else the raw text when it is already ISO).
| (if $spon then $fam|map_values(. as $f|. + {d:[$f.c[] as $c|select(($f.c|index([$c + "__dt"])) == null
      and any($f.m[]; (($ARGS.named.dbc.tables[.] // [])|index([$c + "__dt"])) != null))|$c]}) else $fam end) as $fam
| def src($t): if $fam[$t] then "(" + ([$fam[$t].m[] as $mt|"SELECT rowid AS rowid, " + ($fam[$t].c|map(q(.))|join(", "))
      + ([$fam[$t].d[]? as $c|", " + (if (($ARGS.named.dbc.tables[$mt] // [])|index([$c + "__dt"])) != null then q($c + "__dt")
          else "CASE WHEN " + q($c) + " GLOB '[12][0-9][0-9][0-9]-[01][0-9]-[0-3][0-9]*' THEN substr(" + q($c) + ", 1, 10) END" end)
          + " AS " + q($c + "__dt")]|join("")) + " FROM " + q($mt)]|join(" UNION ALL ")) + ")"
    else q($t) end;
  def hdt($t;$c): $spon and ($c|ascii_downcase) != "_row" and ($c|ascii_downcase) != "rowid"
    and ((($fam[$t].c // $ARGS.named.dbc.tables[$t] // [])|index([$c + "__dt"])) != null or (($fam[$t].d // [])|index([$c])) != null);
  def m1($ta;$a;$ca;$tb;$b;$cb): if hk($ta; $ca) and hk($tb; $cb) then qa($a; kc($ca)) + " = " + qa($b; kc($cb))
    elif hdt($ta; $ca) and hdt($tb; $cb) then qa($a; $ca + "__dt") + " = " + qa($b; $cb + "__dt")
    else qa($a; $ca) + " = " + qa($b; $cb) end;
  # 126/E2.1: composite -> one equality per part, AND-ed (the plan-on rowid builder's 116/B.1 shape)
  def m($ta;$a;$ca;$tb;$b;$cb): ($ca|ks) as $x | ($cb|ks) as $y
    | if ($x|length) == ($y|length) then [range(0; $x|length) as $i|m1($ta;$a;$x[$i];$tb;$b;$y[$i])]|join(" AND ")
      else m1($ta;$a;$ca;$tb;$b;$cb) end;
  def nc($t;$c): if $spon and (($fam[$t].c // $ARGS.named.dbc.tables[$t] // [])|index([$c + "__num"])) then $c + "__num" else $c end;
  ([(.model_plan.on // [])[]|select(type=="object")|((.a // "")|tc) as $a|((.b // "")|tc) as $b
    |select($a and $b and $a.t != $b.t and ($a.t|IN($pk[])) and ($b.t|IN($pk[])))|{a:$a, b:$b}]
  | if ($fmap|length) > 0 then map(.a.t |= ($fmap[.] // .) | .b.t |= ($fmap[.] // .)|select(.a.t != .b.t))|unique else . end) as $E
| def nb($x): [$E[]|if .a.t == $x then {t:.b.t, mine:.a.c, theirs:.b.c} elif .b.t == $x then {t:.a.t, mine:.b.c, theirs:.a.c} else empty end];
  def deg($x): [$E[]|select(.a.t == $x or .b.t == $x)]|length;
  def oi($x): ($order|index($x)) // 999;
  # BFS from root: [{t, via:{p, pc, c}}] in visit order
  def bfs($r): {seen:[$r], q:[$r], out:[]}
    | until(.q|length == 0; .q[0] as $x | .q |= .[1:]
        | reduce (nb($x)|group_by(.t)[]|.[0]) as $n (.; if (.seen|index($n.t)) then . else
            .seen += [$n.t] | .q += [$n.t] | .out += [{t:$n.t, via:{p:$x, pc:$n.mine, c:$n.theirs}}] end))
    | .out;
  def wh($n): [.pick[]|select(.sqlname == $n and .join_tbl == null)|(.filter // .plan_where)|select(type=="string" and . != "")]|unique;
  def cols($n): ([(.model_plan.tables // [])[]|select(.table == $n)|(.cols // [])[]|select(type=="string")]) as $c
    | if ($c|length) > 0 then $c else [] end;
# 113/A.4 (b): the asked dimension -- "by department", "for each department", "one row per Store_ID", "per store" --
# names a text col of the component (dept ~ department: a >= 3-char token that prefixes / is prefixed by / is an
# in-order subsequence of the word with the same first letter).  The table holding it (a join-key col first, then
# fewest rows) is the root and the GROUP BY key is that col, not the root's join key (h113g cd10: grouped by
# r.app_id, never by dept -> recall 0).  No match -> the old root (most `on` pairs) and join-key grouping.
($ARGS.named.q // "") as $Q
| ([$Q|ascii_downcase|scan("\\b(?:by|per|for each|for every|each|every)\\s+(?:the\\s+|a\\s+)?(?:(?:included|selected|qualifying|listed|matching|eligible|remaining|individual|such|active|relevant|unique|distinct)\\s+)?([a-z][a-z0-9_]*)")[0]
    |split("_")[0]|sub("(ies)$";"y")|sub("(?<!s)s$";"")|select(length >= 3)]
  # 113/A.12 (h113e1 cd04): "site-level expense rankings" names the dimension too; without it the root was the
  # fact table (2400 rows / 20 sites) and every joined SUM fanned out x rows-per-site (ATL1 contacts 94.5M)
  + [$Q|ascii_downcase|scan("\\b([a-z][a-z0-9_]*)[- ]level\\b")[0]|select(length >= 3 and IN("top","high","low","same","entry")|not)]) as $dims
# 113/A.9: a 2-D ask -- "by ABC_Class (rows) and Location_ID (columns)", "by region and month" -> the second word is a
# second GROUP BY key on the measure side's path (h113g3 cd24 got a 1-D answer that cannot fill the matrix)
| ([$Q|ascii_downcase|scan("\\bby\\s+(?:the\\s+)?[a-z][a-z0-9_]*(?:\\s+[a-z][a-z0-9_]*){0,2}?(?:\\s*\\([^)]*\\))?\\s+(?:and|x|×)\\s+(?:by\\s+)?(?:the\\s+)?([a-z][a-z0-9_]*)")[0]
    |split("_")[0]|sub("(ies)$";"y")|sub("(?<!s)s$";"")|select(length >= 3)]) as $dims2
| def subseq($t;$w): ($t|explode) as $a | ($w|explode) as $b
    | reduce $b[] as $ch ({i:0}; if .i < ($a|length) and $a[.i] == $ch then .i += 1 else . end) | .i == ($a|length);
  def dimhit($c;$w): [$c|ascii_downcase|split("_")[]|select(length >= 3)]
    # 113/A.9: bind the token -- `$w|startswith(.)` rebinds . to $w (always true: every text col hit every dim word;
    # h113g3 cd24 grouped by locref, never abc_class)
    | any(.[]; . as $t | $t == $w or ($w|startswith($t)) or ($t|startswith($w)) or ($t[0:1] == $w[0:1] and subseq($t;$w)));
. as $P
| ($E|map(.a.t, .b.t)|unique) as $nodes
| if ($E|length) == 0 then . + {agg_cover:[]} else
  # components (by repeated BFS), root = max degree, then fewest rows (the "one" side: per-store counts), then plan order
  (reduce ($nodes|sort_by(oi(.)))[] as $n ({done:[], comps:[]};
     if (.done|index($n)) then . else ([$n] + [bfs($n)[].t]) as $c | .done += $c | .comps += [$c] end)
   | .comps) as $comps
  | reduce $comps[] as $c (. + {agg_cover:[]};
      # the first asked dimension a text col of this component matches -> {t, c}
      ([$dims[] as $w | [$c[] as $t | ($T[$t].columns // [])[]|select(.type == "s" and dimhit(.sqlname;$w))|.sqlname as $n
          # 113/A.12 (h113e1 cd12): a col the WHERE pins to one value is a filter, never a GROUP BY key ("for each
          # included KPI" hit incl_in_prop_coo_dash = 'YES' -> 1 aggregate row, gold 18 KPI rows, recall 0.04)
          |select(any($P|wh($t)[]; test("\\b" + $n + "\\b\\s*(=|(?i:is|like))\\s*[^,]*$"; "i") and (test("\\bor\\b|\\bin\\s*\\(";"i")|not))|not)
          |{t:$t, c:$n, key:any($E[]; (.a.t == $t and .a.c == $n) or (.b.t == $t and .b.c == $n))}]
        |select(length > 0)|sort_by([(if .key then 0 else 1 end), ($T[.t].shape.rows // 1e9), oi(.t)])[0]][0]) as $dim
      | (if $dim then ([$dims2[] as $w | [$c[] as $t | ($T[$t].columns // [])[]|select(.type == "s" and dimhit(.sqlname;$w))
          |select(.sqlname != $dim.c or $t != $dim.t)|{t:$t, c:.sqlname, key:any($E[]; (.a.t == $t and .a.c == .sqlname) or (.b.t == $t and .b.c == .sqlname))}]
          |select(length > 0)|sort_by([(if .key then 0 else 1 end), ($T[.t].shape.rows // 1e9), oi(.t)])[0]][0]) else null end) as $dim2
      | (if $dim then $dim.t else ($c|sort_by([-deg(.), ($T[.].shape.rows // 1e9), oi(.)])|.[0]) end) as $r
      | (bfs($r)) as $tree
      | (if $dim then [$dim.c] else [$tree[]|select(.via.p == $r)|.via.pc|ks[]]|unique end) as $rk
      | (if $dim then (($gd[$r] // {})[$dim.c].n // $T[$r].shape.rows // 0) else ($T[$r].shape.rows // 0) end) as $rrows
      | ([$rk[]|qa("r"; .)]) as $rkeys
      | ($P|wh($r)) as $rw
      | reduce $tree[] as $x (.;
          # path root -> ... -> x: alias per node (r root, j1.. intermediates, x last)
          ([$x] | until(.[0].via.p == $r; . as $acc | [$tree[]|select(.t == $acc[0].via.p)][0] as $up | [$up] + $acc)) as $path
          | ($path|to_entries|map({t:.value.t, via:.value.via, al:(if .key == (($path|length) - 1) then "x" else "j\(.key + 1)" end)})) as $hops
          | ({($r):"r"} + ($hops|map({key:.t, value:.al})|from_entries)) as $al
          | ($P|cols($x.t)) as $pc
          | ($T[$x.t].columns // []) as $xc
          | ([$E[]|select(.a.t == $x.t)|.a.c|ks[]] + [$E[]|select(.b.t == $x.t)|.b.c|ks[]]|unique) as $xk
          # 117/G.1 (h117y2o cd06): spec on -> only the tree's join cols are keys; a value-matched `on` edge the BFS
          # never walked (units_outstanding ~ quarterly_cash_interest_handle) hid the RSU units from every agg
          | (if $spon then [$tree[]|select(.t == $x.t)|.via.c|ks[]] + [$tree[]|select(.via.p == $x.t)|.via.pc|ks[]]|unique else $xk end) as $xk
          | ([$xc[]|select(.type == "n")|.sqlname|select(IN($xk[])|not)
              |select(($pc|length) == 0 or IN($pc[]))]) as $num
          # 113/A.12 (h113e1 cd04): under a dimension root only this hop's key is a key; the side's other `on` cols
          # (spend_class, also paired with the budget table) are its categories -> pivot candidates
          | (if $dim then [$x.via.c|ks[]] else $xk end) as $xk2
          | ([$xc[]|select(.type == "s")|.sqlname|select(IN($xk2[])|not)|select(($pc|length) == 0 or IN($pc[]))
              |select(((($gd[$x.t] // {})[.] // {}).n // 1000) <= 12)
              # 113/A.12: a period col (values 2025-01 / 2025-Q1 / 2025-01-31 / Jan 2025) is not a pivot/group key
              # unless the ask says "by month|quarter|year|period" (h113g5 cd10: 12 month columns -> the agent used
              # December only, gold sums all months -> 0.86; it passed in g4 only because GD was empty)
              |select(. as $g | ($Q|test("\\b(by|per|each|every)\\s+(month|quarter|year|period|week|day)";"i"))
                  or ((($gd[$x.t][$g].v) // [])|length) == 0
                  or (all(($gd[$x.t][$g].v)[]; test("^(\\d{4}[-/]?(\\d{1,2}|q[1-4])([-/]\\d{1,2})?|[a-z]{3,9}[ -]\\d{2,4}|q[1-4][ -]?\\d{2,4}|fy\\d{2,4})$";"i"))|not))]) as $gc
          # one text col of <= 12 values -> pivoted into columns (one row per root key: the asked layout
          # "one row per store, Avg_<criterion>"); more -> GROUP BY them while root rows x product <= rmax
          # 117/G.1 (cd18): spec on -> a count-only side pivots too (n_damage_flag_yes per carrier; GROUP BY damage_flag
          # doubled every carrier row in the merged dim pick)
          | (if ($gc|length) >= 1 and ((($gd[$x.t][$gc[0]].v) // [])|length) > 0 and (($num|length) > 0 or $spon)
             then {pv:$gc[0], vals:$gd[$x.t][$gc[0]].v, g:[]} else
               {pv:null, vals:[], g:(reduce $gc[] as $g ({k:[], n:([$rrows,1]|max)};
                  ($gd[$x.t][$g].n) as $d | if .n * $d <= $rmax then .k += [$g] | .n *= $d else . end)|.k)} end) as $G
          # 113/A.12 (h113e1 cd04): a fiscal-year col (2-6 measured values) splits every agg per year (FY24 vs FY25 per
          # site; summed over both years no asked value matched)
          | ([$xc[]|select(.sqlname|test("(^|_)(fy|fiscal_?y(ea)?r|year|yr)$";"i"))|.sqlname as $n
              |select(((($gd[$x.t] // {})[$n].v) // [])|length|. >= 2 and . <= 6)|{c:$n, v:[$gd[$x.t][$n].v[]|select(test("^\\d{2,4}$"))]}|select(.v|length >= 2)][0]) as $Y
          | ([$fn[]|select(. != "count")]|unique) as $f2
          | def slug: ascii_downcase|gsub("[^a-z0-9]+";"_")|ltrimstr("_")|rtrimstr("_")|.[:24];
            def lit: "'" + gsub("'";"''") + "'";
          # 113/A.4: a dimension root also carries COUNT(DISTINCT) of the joined side's key ("number of unique
          # applications") and its own plan numeric cols once per group (headcount: MIN, the root row's value)
          # 113/A.12: + the root's plan TEXT cols (carrier_label: "carrier records for the carrier name"; h113g4 cd19
          # had only carrierref -> "no usable carrier names")
          ([$P|cols($r)[]|select(. as $n|any($T[$r].columns[]?; .sqlname == $n and (.type == "n" or .type == "s")))
            |select(IN($rk[])|not)]) as $rnum
          | (["COUNT(x.rowid) AS n"]
           + (if $dim then ["COUNT(DISTINCT TRIM(x.\(q($x.via.c|ks[0])))) AS nd_\($x.via.c|ks[0])"] + [$rnum[]|"MIN(r.\(q(.))) AS \(q(.))"] else [] end)
           + [$num[]|select(. != $Y.c) as $c | $f2[] as $f | "\($f|ascii_upcase)(x.\(q(nc($x.t;$c)))) AS \($f)_\($c)"]
           + (if $Y == null then [] else [$num[]|select(. != $Y.c) as $c | $f2[] as $f | $Y.v[] as $y
                | "\($f|ascii_upcase)(CASE WHEN x.\(q($Y.c)) = \($y) THEN x.\(q(nc($x.t;$c))) END) AS \($f)_\($c)_\($y)"] end)
           # 113/A.12: pivot mode also COUNTs every low-card text col per value (on_time_flag=Yes per carrier ->
           # On_Time_Rate; h113g4 cd19 got only SUM(billed) split by flag), <= 24 count cols
           + (if $G.pv == null then [] else
                [[$gc[] as $g | ($gd[$x.t][$g].v // [])[] as $v
                  | "SUM(CASE WHEN TRIM(x.\(q($g))) = \($v|lit) THEN 1 ELSE 0 END) AS n_\($g)_\($v|slug)"][:24][]] end)
           + (if $G.pv == null then [] else
                [$num[]|select(. != $Y.c) as $c | $f2[] as $f | $G.vals[] as $v | ((if $Y then $Y.v else [] end) + [null])[] as $y
                 | "\($f|ascii_upcase)(CASE WHEN TRIM(x.\(q($G.pv))) = \($v|lit)"
                   + (if $y == null then "" else " AND x.\(q($Y.c)) = \($y)" end)
                   + " THEN x.\(q(nc($x.t;$c))) END) AS \($f)_\($c)_\($v|slug)" + (if $y == null then "" else "_\($y)" end)] end)) as $aggs
          # 113/A.13: the Excel twin of every agg alias (ask-commits.js writes it as the cell's .f over the staged
          # source rows): fn, measure col m (null = COUNT), extra criteria [[col, value]..]; k = the GROUP BY cols
          | ({n:{fn:"count", m:null, crit:[]}}
             + ([$num[]|select(. != $Y.c) as $c | $f2[] as $f | {key:"\($f)_\($c)", value:{fn:$f, m:$c, crit:[]}}]|from_entries)
             + (if $Y == null then {} else ([$num[]|select(. != $Y.c) as $c | $f2[] as $f | $Y.v[] as $y
                  | {key:"\($f)_\($c)_\($y)", value:{fn:$f, m:$c, crit:[[$Y.c, ($y|tonumber? // .)]]}}]|from_entries) end)
             + (if $G.pv == null then {} else ([[$gc[] as $g | ($gd[$x.t][$g].v // [])[] as $v
                  | {key:"n_\($g)_\($v|slug)", value:{fn:"count", m:null, crit:[[$g, $v]]}}][:24][]]|from_entries) end)
             + (if $G.pv == null then {} else ([$num[]|select(. != $Y.c) as $c | $f2[] as $f | $G.vals[] as $v | ((if $Y then $Y.v else [] end) + [null])[] as $y
                  | {key:("\($f)_\($c)_\($v|slug)" + (if $y == null then "" else "_\($y)" end)),
                     value:{fn:$f, m:$c, crit:([[$G.pv, $v]] + (if $y == null then [] else [[$Y.c, ($y|tonumber? // .)]] end))}}]|from_entries) end)) as $fxc
          | ($hops|map(. as $h | ($P|wh($h.t)) as $w
              | " LEFT JOIN " + src($h.t) + " " + $h.al + " ON " + m($h.t; $h.al; $h.via.c; $h.via.p; $al[$h.via.p]; $h.via.pc)
                + (if ($w|length) > 0 then " AND " + $h.al + ".rowid IN (SELECT t.rowid FROM " + q($h.t) + " t WHERE "
                     + ($w|map("(" + . + ")")|join(" OR ")) + ")" else "" end))|join("")) as $joins
          | (if $dim2 and ($al[$dim2.t] != null) then [$al[$dim2.t] + "." + q($dim2.c)] else [] end) as $k2
          | ($rkeys + $k2 + [$G.g[]|"x." + q(.)]) as $keys
          | ([$keys[]|capture("\\.\"?(?<a>[A-Za-z0-9_]+)\"?$").a]) as $kal
          # 113/A.13: the side's SOURCE rows, one per joined x row (ALL rows: the JOIN resolves the fuzzy key match in
          # SQL), keyed by the GROUP BY cols -> staged on ctxcore_work; the block's cells become AVERAGEIFS/COUNTIFS/..
          | (([$num[]] + (if $G.pv then [$gc[]] else [] end) + (if $Y then [$Y.c] else [] end))|unique|map(select(IN($kal[])|not))) as $scs
          # PRG_ASK_AGG_STAGE_MAX (--argjson smax, default 5000; 0 = off): sides with more rows keep plain values
          | (($ARGS.named.smax // 5000) as $sm | $sm > 0 and ($T[$x.t].shape.rows // 1e9) <= $sm and $fam[$x.t] == null) as $stg
          | ([$scs[]|"x." + q(.) + " AS " + q(.)]) as $ssel  # plain column refs: provenance (groups[].cols) cannot resolve TRIM(..) -> col null
          # 117/G.1 (h117y2s cd12): spec on (--argjson spec 1) -> the intermediate hops' plan TEXT cols ride in the staged
          # rows too (j2."mo": the month sits on the listing core, the act_val on its details -> "act_val by mo" had no mo).
          # Spec off = byte-identical (no hop col).
          | (if ($ARGS.named.spec // 0) == 1 then
              (reduce ($hops[:-1][] as $h | ($P|cols($h.t))[] as $c
                  | select(any(($T[$h.t].columns // [])[]; .sqlname == $c and .type == "s")) | {al:$h.al, c:$c}) as $o
                ({seen:($kal + $scs), out:[]}; if (.seen|index($o.c)) then . else .seen += [$o.c] | .out += [$o.al + "." + q($o.c) + " AS " + q($o.c)] end)
              | .out) else [] end) as $hsel
          # an intermediate hop (another table joins through it) with nothing but COUNT to give is not its own pick
          # 113/A.9: a 2-D ask keeps only measure sides whose path carries the second key (one pick, no 1-D merge)
          | if ($num|length) == 0 and any($tree[]; .via.p == $x.t) then .
            elif $dim2 and (($num|length) == 0 or $k2 == []) then . else
            .pick += [{sqlname:$r, join_tbl:$x.t, file:$T[$r].file, sheet:$T[$r].sheet, hdr_row:$T[$r].hdr_row,
              by:"plan-on-agg", kind:"agg", filter:null,
              on:{a:($rk|join(",")), b:($hops[0].via.c|ks|join(","))},
              srcs:({($r):{file:$T[$r].file, sheet:$T[$r].sheet, at:null}}
                    + ($hops|map({key:.t, value:{file:$T[.t].file, sheet:$T[.t].sheet, at:null}})|from_entries)),
              # op (answer.schema sql[].op): group over the aggregated table, keyed by its own join col (+ group cols);
              # a chained side names its first hop as join (the Excel twin needs that lookup)
              op:({kind:"group", table:$x.t, where:(if ($P|wh($x.t)|length) > 0 then ($P|wh($x.t)|join(" OR ")) else null end),
                   keys:([(if ($hops|length) == 1 then $x.via.c else $hops[0].via.c end)|ks[]] + $G.g + (if $G.pv then [$G.pv] else [] end)),
                   aggs:([{fn:"count", col:"*"}] + [$num[] as $c | $f2[] as $f | {fn:$f, col:$c}])}
                  + (if ($hops|length) > 1 then {join:$hops[0].t} else {} end)),
              sql:("SELECT MIN(r.rowid) AS _row, " + ($keys + $aggs|join(", ")) + " FROM " + src($r) + " r" + $joins
                   + (if ($rw|length) > 0 then " WHERE r.rowid IN (SELECT t.rowid FROM " + q($r) + " t WHERE " + ($rw|map("(" + . + ")")|join(" OR ")) + ")" else "" end)
                   + " GROUP BY " + ($keys|join(", ")) + " ORDER BY " + ($keys|join(", "))),
              # 126/E2.1 (L7): the join's control total -- root rows, joined pairs, root rows with NO match (a missing
              # join), and whether the root's key is unique (1:n legit); prg-ask runs it -> meta.control_total
              ctl:[{t:$r, x:$x.t, on:($hops[0].via.pc + "=" + $hops[0].via.c),
                sql:("SELECT COUNT(DISTINCT r.rowid) AS rows, COUNT(x.rowid) AS pairs, COUNT(DISTINCT r.rowid) - COUNT(DISTINCT CASE WHEN x.rowid IS NOT NULL THEN r.rowid END) AS miss, "
                  + "(SELECT COUNT(*) FROM (SELECT DISTINCT " + ($hops[0].via.pc|ks|map(q(.))|join(", ")) + " FROM " + src($r) + ")) = (SELECT COUNT(*) FROM " + src($r) + ") AS ru"
                  + " FROM " + src($r) + " r" + $joins
                  + (if ($rw|length) > 0 then " WHERE r.rowid IN (SELECT t.rowid FROM " + q($r) + " t WHERE " + ($rw|map("(" + . + ")")|join(" OR ")) + ")" else "" end))}],
              _cols:[($keys + $aggs)[]|capture("(?:AS |\\.)\"?(?<a>[A-Za-z0-9_]+)\"?$").a],
              fx:(if $stg then $fxc|map_values(. + {t:$x.t, k:$kal}) else {} end),
              stage:[select($stg)|{sqlname:$x.t, join_tbl:$r, file:$T[$x.t].file, sheet:$T[$x.t].sheet, hdr_row:$T[$x.t].hdr_row,
                by:"plan-on-agg-src", kind:"cols", filter:null, stage_of:$x.t, on:{a:($rk|join(",")), b:($hops[0].via.c|ks|join(","))},
                srcs:({($r):{file:$T[$r].file, sheet:$T[$r].sheet, at:null}}
                      + ($hops|map({key:.t, value:{file:$T[.t].file, sheet:$T[.t].sheet, at:null}})|from_entries)),
                op:{kind:"rows", table:$x.t},
                sql:("SELECT x.rowid AS _row, " + ($keys + $hsel + $ssel|join(", ")) + " FROM " + src($r) + " r" + $joins
                     + " WHERE x.rowid IS NOT NULL"
                     + (if ($rw|length) > 0 then " AND r.rowid IN (SELECT t.rowid FROM " + q($r) + " t WHERE " + ($rw|map("(" + . + ")")|join(" OR ")) + ")" else "" end)
                     + " ORDER BY x.rowid")}]}] end)
      # 113/A.4 (c): a dimension -> ONE pick, one row per dimension value with every side's aggregates as columns
      # (several per-side picks merge into an op:batch commit, which OA never makes the visible answer -> it wrote
      # the Assumptions sheet instead).  Sides join on the dimension; a column another side already gave is dropped.
      | if $dim and ([.pick[]|select(.by == "plan-on-agg" and .sqlname == $r and has("_cols"))]|length) > 1 then
          ([.pick[]|select(.by == "plan-on-agg" and .sqlname == $r and has("_cols"))]) as $ps
          | (reduce range(0; $ps|length) as $i ({seen:["_row", $dim.c], out:[]};
              ([$ps[$i]._cols[] as $a|select(.seen|index($a)|not)|$a]|unique) as $cs
              | .seen += $cs | .out += [$cs[]|{a:., i:$i}])) as $acc
          | .pick |= map(select((.by == "plan-on-agg" and .sqlname == $r and has("_cols"))|not))
          | .pick += [$ps[0] + {join_tbl:$ps[0].join_tbl, srcs:([$ps[]|.srcs]|add),
              # 113/A.13: each merged column keeps its own side's twin; every side's staged rows ride along
              fx:([$acc.out[]|. as $o|($ps[$o.i].fx[$o.a] // empty)|{key:$o.a, value:.}]|from_entries),
              stage:[$ps[]|.stage[]], ctl:[$ps[]|.ctl[]?],
              # op rows over its own landed rows: no Excel twin (the per-side GROUPBYs need the chained lookups)
              op:{kind:"rows", table:$r},
              sql:("SELECT d._row, d.\(q($dim.c)), " + ($acc.out|map("s\(.i).\(q(.a))")|join(", "))
                   # 117/G.1 (h117y2o cd06): spec on, the root carries a fiscal-year col -> each root numeric col also
                   # as its per-year total ("2027 EBITDA" = the 4 quarters' sum; no row carried it)
                   + (if $spon then ([$acc.out[]|select(.a|test("(^|_)(fy|fiscal_?y(ea)?r|year|yr)$";"i"))
                          |select(. as $o|any($T[$r].columns[]?; .sqlname == $o.a))][0]) as $yc
                        | if $yc == null then "" else ([$acc.out[]|. as $o|select($o.a != $yc.a
                            and any($T[$r].columns[]?; .sqlname == $o.a and .type == "n"))
                            |", SUM(s\($o.i).\(q($o.a))) OVER (PARTITION BY s\($yc.i).\(q($yc.a))) AS \(q("sum_" + $o.a + "_by_" + $yc.a))"]|join("")) end
                      else "" end)
                   # 113/A.12 (h113g5 cd06): alias t -- the plan WHERE names t."col"; unaliased = "no such column", the
                   # merged pick dropped and agg_cover had already removed every covered plain pick (1 SQL left)
                   + " FROM (SELECT MIN(t.rowid) AS _row, t." + q($dim.c) + " AS " + q($dim.c) + " FROM " + src($r) + " t"
                   + (if ($rw|length) > 0 then " WHERE " + ($rw|map("(" + . + ")")|join(" OR ")) else "" end)
                   + " GROUP BY t." + q($dim.c) + ") d"
                   + ([range(0; $ps|length) as $i|" LEFT JOIN (" + $ps[$i].sql + ") s\($i) ON s\($i).\(q($dim.c)) = d.\(q($dim.c))"]|join(""))
                   + " ORDER BY d." + q($dim.c))}]
        else . end
      | .pick |= map(del(._cols))
      # 117 S.4 it2b: cover only a component that GOT an agg pick (cd24: 27 fragment `on` pairs, no GROUP BY built ->
      # the component was still covered and every plain pick went: 0 picks, recall 0)
      | .agg_cover += (if any(.pick[]; .by == "plan-on-agg" and (.sqlname|IN($c[]))) then $c else [] end)
      # 113/A.12 (h113e1 cd04): a dimension root carries every side's plan WHERE in its ON -> the side's FILTERED
      # plain listing is covered too (cd04 kept 2 x ~600 KB listings -> 1.28 MB -> fallback; the agent read the listing)
      | .agg_dim += (if $dim and any(.pick[]; .by == "plan-on-agg" and .sqlname == $dim.t) then $c else [] end))
  # covered tables: their unfiltered plain picks and the plan-on rowid pairs go (the GROUP BY JOIN carries them)
  # 117/G.1: a covered fragment family covers every member (spec on; $fmap = {} otherwise)
  | .agg_cover |= (. as $c0|. + [$fmap|to_entries[]|select(.value|IN($c0[]))|.key]|unique|if ($fmap|length) > 0 then . else $c0 end)
  | .agg_dim |= (if . == null or ($fmap|length) == 0 then . else (. as $c0|. + [$fmap|to_entries[]|select(.value|IN($c0[]))|.key]|unique) end)
  # 126/E2.1 (L7): a plan `on` edge the GROUP BY JOINs never carried (agg ran, its tables not covered) is a lost join
  | .agg_cover as $cv
  | (if ($cv|length) > 0 then .join_lost = [$E[]|select(((.a.t|IN($cv[])) and (.b.t|IN($cv[])))|not)|{a:(.a.t + "." + .a.c), b:(.b.t + "." + .b.c)}]
     | if .join_lost == [] then del(.join_lost) else . end else . end)
  | .agg_cover as $cv | (.agg_dim // []) as $dv
  | del(.agg_dim)
  | .pick |= map(select(
      if .by == "plan-on" then (.sqlname|IN($cv[]))|not
      elif .by == "plan-on-agg" then true
      elif (.sqlname|IN($cv[])) and .join_tbl == null and (.kind // "cols") == "cols" and .filter == null then false
      elif (.sqlname|IN($dv[])) and .join_tbl == null and (.kind // "cols") == "cols" then false
      else true end))
  # 113/A.13: each agg pick's staged source picks follow it (after the cover filter: their table is covered)
  | .pick |= [.[]|(del(.stage)), (.stage // [])[]]
  # 126/E2.1: the control-total SQLs ride beside the picks (consumers of .pick see the pre-126 shape)
  | .control = [.pick[]|.ctl[]?] | .pick |= map(del(.ctl)) | if .control == [] then del(.control) else . end
  end

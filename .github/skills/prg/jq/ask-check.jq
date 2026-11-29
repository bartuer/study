# ask-check.jq -- prg-ask 81/C.0 check(): size the cell stream BEFORE it is built.
# Two modes (--arg mode sql|est), both slurp-free: --slurpfile P picks, H headers, S schema.
#   P: one object per pick, exactly as the cells loop runs it ({sql, sqlname, file, sheet, kind, at, srcs}).
#   H: [{b:<pick index>, c, v, src?, col?}] -- the r=1 header of `SELECT * FROM (<sql>) LIMIT 0`.
#   sql -> UNION ALL statement(s), one line each (<= 200 picks), one row per pick: q, s = "n,b,e,rl,al;..." per output column
#          n count(x) (NULL is omitted by bin2md), b sum of UTF-8 bytes, e JSON escapes ("\ LF CR TAB),
#          rl digits of the cell's r (row_number+1), al digits of the A1 / at row (src rowid + hdr_row [+1]).
#   est (input: the bin2md stream of that statement) -> {bytes, cells, picks:[{q, table, cells, bytes}]}:
#          bytes = what `jq -c .cells` prints for these cells -- the ask-cells.jq envelope (q,r,c,v,a?,src,
#          col,file,sheet,at?) summed per column from the counts above, not a per-cell constant.
($S[0].tables | map(select(.sqlname)) | map({key: .sqlname, value: .}) | from_entries) as $T
| def qid: "\"" + gsub("\""; "\"\"") + "\"";
  def jl: tojson | utf8bytelength;
  def letters($n): if $n <= 26 then 1 elif $n <= 702 then 2 else 3 end;
  # per pick, per output column: name, src, col, file, sheet, addressing (a | at | none) and its rowid column
  def spec:
    [$P | to_entries[] | .key as $q | .value as $p
     | [$H[0][] | select(.b == $q)] as $hs
     | ([$hs[] | select(.col == "rowid") | {key: (.src // ""), value: .v}] | from_entries) as $rid
     | {q: $q, p: $p, cols: [$hs[] | . as $h
         | (if $p.kind == "agg" then (.src // $p.sqlname) else .src end) as $src
         | (if $p.kind == "agg" then (.col // (if .v == "_row" then "rowid" else .v end)) else .col end) as $col
         | (if $p.srcs then $p.srcs[$src // ""] else null end) as $ss
         | (if $p.srcs then ($ss.file // null) else $p.file end) as $file
         | (if $p.srcs then ($ss.sheet // null) else $p.sheet end) as $sheet
         | (if $p.srcs then ($ss.at // null) else $p.at end) as $at
         | ($T[$h.src // ""] // null) as $tb
         | (if $at != null and $col != "rowid" then ($at.cols | index($col)) else null end) as $ai
         | (if $h.src != null and $h.col != null and $h.col != "rowid" and $tb != null and (($tb.sheet // "") != "")
            then ([$tb.columns[] | select(.sqlname == $h.col) | .col][0]) else null end) as $acol
         | {c: .c, v: .v, src: $src, col: $col, file: $file, sheet: $sheet,
            mode: (if $acol != null then "a" elif $ai != null then "at" else "" end),
            letters: (if $acol != null then letters($acol) else 0 end),
            tbl: $at.tbl, ci: (if $ai != null then $ai + 1 else null end),
            rid: (if $p.srcs then $rid[$h.src // ""] else $hs[0].v end),
            off: (if $acol != null then ($tb.hdr_row // 0) + 1 elif $ai != null then $at.hdr_row else 0 end)}]}];
if $mode == "sql" then
  [spec[] | .q as $q
   | [.cols[] | (.v | qid) as $x
      | "coalesce(count(\($x)),0)||','||coalesce(sum(length(CAST(\($x) AS BLOB))),0)||','||"
        + "coalesce(sum(length(CAST(\($x) AS TEXT))-length(replace(replace(replace(replace(replace(CAST(\($x) AS TEXT),'\"',''),'\\',''),char(10),''),char(13),''),char(9),''))),0)||','||"
        + "coalesce(sum(CASE WHEN \($x) IS NOT NULL THEN length(_rn+1) END),0)||','||"
        + (if .mode == "" then "0"
           else "coalesce(sum(CASE WHEN \($x) IS NOT NULL THEN length("
                + (if .rid then (.rid | qid) else "_rn" end) + "+\(.off)) END),0)" end)]
   | if length == 0 then empty else
     "SELECT \($q) AS q, " + join("||';'||") + " AS s FROM (SELECT *, row_number() OVER () AS _rn FROM ("
       + ($P[$q].sql | gsub("\n"; " ")) + "))" end]
  | [range(0; length; 200) as $i | .[$i:$i+200] | join(" UNION ALL ")] | .[]   # one line per statement: sqlite caps a compound SELECT at 500
else
  ([inputs | select(.r > 1) | .v] | [range(0; length; 2) as $i | {(.[$i]): .[$i+1]}] | add // {}) as $R   # (q, s) pairs, never NULL
  | [spec[] | . as $s
     | ($R[$s.q | tostring] // "" | split(";") | map(split(",") | map(tonumber))) as $m
     | [range(0; $s.cols | length) as $j | $s.cols[$j] as $c | ($m[$j] // [0,0,0,0,0]) as [$n, $b, $e, $rl, $al]
        | (5 + ($s.q | tostring | length) + 5 + 5 + ($c.c | tostring | length) + 6 + 1
           + 7 + ($c.src | jl) + 7 + ($c.col | jl) + 8 + ($c.file | jl) + 9 + ($c.sheet | jl) + 1
           + (if $c.mode == "a" then 6 + $c.letters + 1
              elif $c.mode == "at" then 13 + ($c.tbl | tostring | length) + 5 + 5 + ($c.ci | tostring | length) + 1
              else 0 end)) as $fix
        | {n: $n, bytes: ($n * $fix + $b + $e + $rl + $al)}]
     | {q: $s.q, table: $s.p.sqlname, cells: (map(.n) | add // 0), bytes: (map(.bytes) | add // 0)}]
  | {cells: (map(.cells) | add // 0), picks: .}
  | .bytes = ((.picks | map(.bytes) | add // 0) + ([.cells - 1, 0] | max) + 2)
end

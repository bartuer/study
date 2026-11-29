# ask-cells.jq -- prg-ask step 5: one `bin2md --query` result (slurped) -> answer cells.
# Shared by prg-ask.sh and bench/assert-ask-replay.sh so a replay rebuilds the
# cells with the SAME program.  args: --argjson q <index into .sql>
#   --arg file <source file> --argjson sheet <sheet json>  (from answer.json .sql[q])
# Header row r=1 names src/col per c; data rows r>1 become cells.
# Optional --argjson at {tbl,hdr_row,cols}: a non-sheet (pdf/docx) table gets the
# bin2md table address at:{tbl, r: rowid+hdr_row, c: 1-based column} -- the same
# {tbl,r,c} its .prg.jsonl carries, so a pdf cell is addressable like an xlsx A1.
# Optional --argjson srcs {sqlname:{file,sheet,at}} (70/T3 JOIN SQL): each cell
# takes file/sheet/at from its header src, and its row id from that src's rowid
# column (_row_a / _row_b), so a joined pdf cell keeps its own {tbl,r,c}.
($ARGS.named.at // null) as $at0
| ($ARGS.named.srcs // null) as $srcs
| (map(select(.r==1)|{key:(.c|tostring), value:{src,col}})|from_entries) as $h
| ([$h|to_entries[]|select(.value.col=="rowid")|{key:.value.src, value:(.key|tonumber)}]|from_entries) as $ridc
| (map(select(.r>1))|map({key:"\(.r):\(.c)", value:.v})|from_entries) as $v
| .[]|select(.r>1)|{q:$q} + . + $h[.c|tostring]
  # 113/A.1: a GROUP BY JOIN's aggregate column has no header src -> the pick's own file/sheet, no address
  | . + (if $srcs == null or .src == null then {file:$file, sheet:$sheet}
     else {file:$srcs[.src].file, sheet:$srcs[.src].sheet} end)
  | (if $srcs == null then $at0 elif .src == null then null else $srcs[.src].at end) as $at
  | (if $srcs == null then 1 elif .src == null then null else $ridc[.src] end) as $rc
  | if $at == null or .col == "rowid" then . else
      (.col as $c | $at.cols|index($c)) as $i
      | if $i == null then . else
          . + {at:{tbl:$at.tbl, r:(($v["\(.r):\($rc)"]|tonumber) + $at.hdr_row), c:($i+1)}} end end

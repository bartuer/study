# ask-refs.jq -- plan 84 C.1+C.2: answer.json (flat cells[]) -> + top-level refs, + per-cell fo:1.
# A post-pass over the WHOLE answer (not per pick like ask-cells.jq): fo needs the coverage of every carried cell.
# args: --slurpfile meta <sidecar k=table / k=name rows of the files that carry f, each + {file}>
#  refs  {names:[{name,ref,file}], tables:[{name,ref,cols,file,sheet}]} -- ONLY those a carried f uses (one token
#        pass); absent when no cell has f.  Names come from bin2md k=name rows (84 B.1) when the sidecar has them.
#  fo:1  "formula reaches outside the answer": some ref in f (A1 / range, sheet!A1, Table[..], [@col], a name's ref)
#        is not fully covered by carried (file, sheet, a) cells, or cannot be resolved (external [n], whole
#        column/row, unknown name, Table[#Totals]).  One boolean, not a dependency graph; absent = all refs carried.
def lc: ascii_downcase;
def coln: ltrimstr("$") | lc | explode | reduce .[] as $x (0; . * 26 + $x - 96);
def unq: if startswith("'") then .[1:-1] | gsub("''"; "'") else . end;
# "$B$2" | "B2:C4" -> {c0,r0,c1,r1}; whole column / row -> null (never covered)
def rect: [scan("\\$?([A-Za-z]{1,3})\\$?(\\d+)")] as $p
  | if ($p|length) == 0 or (test("^\\$?[A-Za-z]{1,3}\\$?\\d+(:\\$?[A-Za-z]{1,3}\\$?\\d+)?$")|not) then null
    else ($p[0][0]|coln) as $a | ($p[-1][0]|coln) as $b | ($p[0][1]|tonumber) as $x | ($p[-1][1]|tonumber) as $y
    | {c0:([$a,$b]|min), c1:([$a,$b]|max), r0:([$x,$y]|min), r1:([$x,$y]|max)} end;
def tok: "(?<s>\"(?:[^\"]|\"\")*\")|(?<x>\\[\\d+\\])"
  + "|(?<tn>[A-Za-z_\\\\][\\w.]*)?(?<tb>\\[(?:[^\\[\\]]|\\[[^\\[\\]]*\\])*\\])"
  + "|(?:(?<sh>'(?:[^']|'')+'|[A-Za-z_][\\w.]*)!)?(?<rf>\\$?[A-Za-z]{1,3}\\$?\\d+(?::\\$?[A-Za-z]{1,3}\\$?\\d+)?|\\$?[A-Za-z]{1,3}:\\$?[A-Za-z]{1,3}|\\$?\\d+:\\$?\\d+)(?![\\w(.!\\[])"
  + "|(?<id>[A-Za-z_\\\\][\\w.]*)(?<fn>[(!])?";
# one formula -> its tokens [{k:ref|tbl|name|ext, ...}]
def toks: [match(tok; "g") | [.captures[] | {key:.name, value:.string}] | from_entries
  | if .s then empty elif .x then {k:"ext"}
    elif .tb then {k:"tbl", t:.tn, spec:.tb[1:-1]}
    elif .rf then {k:"ref", sh:(.sh // null | if . then unq else . end), rf}
    elif .id and .fn == null and ((.id|lc) as $i | ["true","false"] | index($i) | not) then {k:"name", n:.id}
    else empty end];
# structured ref -> rect on the table's sheet (null = unresolvable).  $row = the formula cell's row.
def trect($t; $row): .spec as $s
  | ($t.ref|rect) as $R | ($t.hdr // 1) as $h
  | [($s | if test("\\[") then [scan("\\[([^\\]]*)\\]")[0]] else [.] end)[] | ltrimstr("@")
     | if startswith("[") then .[1:] else . end] as $it
  | ($it | map(select(startswith("#")|not) | select(. != "")) | map(. as $c | $t.cols | index($c))) as $ci
  | ($it | map(select(startswith("#")) | lc)) as $sp
  | if $R == null or any($ci[]; . == null) or ($sp|index("#totals")) then null
    else (if ($ci|length) == 0 then {c0:$R.c0, c1:$R.c1} else {c0:($R.c0 + ($ci|min)), c1:($R.c0 + ($ci|max))} end)
      + (if ($s|startswith("@")) or ($sp|index("#this row")) then {r0:$row, r1:$row}
         elif $sp|index("#headers") then {r0:$R.r0, r1:($R.r0 + $h - 1)}
         elif $sp|index("#all") then {r0:$R.r0, r1:$R.r1}
         else {r0:($R.r0 + $h), r1:$R.r1} end) end;
(($ARGS.named.meta // []) | map(select(.k == "table" or .k == "name"))) as $M
| if any(.cells[]?; .f != null) | not then . else
  # carried coverage: "file|sheet|c|r" set + per-sheet count (an area larger than the count can't be covered)
  ([.cells[] | select(.a != null) | (.a|rect) as $p | select($p)
    | {key:"\(.file)|\(.sheet|lc)|\($p.c0)|\($p.r0)", value:true}] | from_entries) as $have
  | ([$have|keys[] | split("|")[0:2] | join("|")] | group_by(.) | map({key:.[0], value:length}) | from_entries) as $nps
  | def cov($file; $sheet; $R): $R != null and (("\($file)|\($sheet|lc)") as $fs
      | (($R.c1 - $R.c0 + 1) * ($R.r1 - $R.r0 + 1)) as $area
      | $area <= ($nps[$fs] // 0) and all(range($R.c0; $R.c1 + 1) as $c | range($R.r0; $R.r1 + 1) as $r | $have["\($fs)|\($c)|\($r)"]; .));
    def tbl($file; $n): first($M[] | select(.k == "table" and .file == $file and (.name|lc) == ($n|lc))) // null;
    def nam($file; $n; $sheet): ([$M[] | select(.k == "name" and .file == $file and (.name|lc) == ($n|lc))]
      | (map(select((.scope // null) != null and (.scope|lc) == ($sheet|lc))) + map(select((.scope // null) == null)))[0]) // null;
    # the table whose ref contains (sheet, cell) -- for an unnamed [@col]
    def home($file; $sheet; $p): first($M[] | select(.k == "table" and .file == $file and ((.s // "")|lc) == ($sheet|lc))
      | (.ref|rect) as $R | select($R and $p.c0 >= $R.c0 and $p.c0 <= $R.c1 and $p.r0 >= $R.r0 and $p.r0 <= $R.r1)) // null;
    # one token of a cell's f -> {ok, t?:table, n?:name}
    def res($cell): ($cell.a|rect) as $p
      | if .k == "ext" then {ok:false}
        elif .k == "ref" then {ok:cov($cell.file; (.sh // $cell.sheet); (.rf|rect))}
        elif .k == "tbl" then (if .t then tbl($cell.file; .t) else home($cell.file; $cell.sheet; $p) end) as $t
          | if $t == null then {ok:false} else {t:$t, ok:cov($cell.file; $t.s; trect($t; $p.r0))} end
        else tbl($cell.file; .n) as $t
          | if $t then {t:$t, ok:cov($cell.file; $t.s; ({spec:""}|trect($t; $p.r0)))}
            else nam($cell.file; .n; $cell.sheet) as $m
            | if $m == null then {ok:false}
              elif ($m.ref|test("^\\s*-?[\\d.]+(E[+-]?\\d+)?\\s*$"; "i")) then {n:$m, ok:true}
              else ($m.ref | [match("^(?:('(?:[^']|'')+'|[^!]+)!)?(.+)$").captures[].string]) as [$sh, $rf]
                | {n:$m, ok:cov($cell.file; ($sh // $cell.sheet | unq); ($rf|rect))} end end end;
  [.cells[] | if .f == null then {c:.} else . as $cell | {c:$cell, r:[$cell.f | toks[] | res($cell)]} end] as $x
  | .cells = [$x[] | if .r and any(.r[]; .ok|not) then .c + {fo:1} else .c end]
  | .refs = {names:([$x[].r[]?.n // empty | {name, ref, file} + (if .scope then {scope} else {} end)] | unique_by([.file, (.name|lc), .scope])),
             tables:([$x[].r[]?.t // empty | {name, ref, cols, file, sheet:.s}] | unique_by([.file, (.name|lc)]))}
  end

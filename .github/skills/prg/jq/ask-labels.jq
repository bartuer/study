# ask-labels.jq -- plan 118 A.2: spec block pick by first-column ROW LABEL (transposed / model / FORM blocks).
# A model sheet ("Model 2 | DCF Analysis", "Calc 1 | Intrinsic Value") keeps its asked line as a row label in
# column A..C with the values to its right; the keyword pick scores sheet + column names only, so a FORM sheet
# (no SQL table) or a capped table loses that row.  Here every row's label = its leftmost text cell in A..C;
# rows whose label hits >= $min distinct intent terms are kept (top $k by hits, then sheet order), with the
# row's cells (a, v, f) right of the label; a label with no cells (section header) carries below = the next 12 rows.  input: -n, inputs = one file's .prg.jsonl lines.
# args: --argjson terms [..] --arg file F --argjson min N --argjson k K
def col: (.a | capture("^(?<c>[A-Z]+)").c) as $c | reduce ($c|explode[]) as $x (0; . * 26 + $x - 64);
def rown: .a | capture("(?<n>[0-9]+)$").n | tonumber;
($terms | map(ascii_downcase) | map(select(length >= 3)) | unique) as $T
| [inputs | select(.k == "cell" and .a != null and .s != null) | . + {_c: col, _r: rown}]
| group_by(.s) | map(group_by(._r)
    | map( (map(select(._c <= 3 and (.v|type) == "string" and (.v|test("[A-Za-z]")))) | min_by(._c)) as $l
           | {l: $l, row: ., cells: (if $l == null then [.[]] else [.[] | select(._c > $l._c)] end
                                     | sort_by(._c) | .[:24] | map({a, v} + (if .f then {f} else {} end)))})
    | . as $rows
    | to_entries[] | .key as $i | .value | select(.l != null) | .l as $l
    | ($l.v | ascii_downcase) as $lv
    | [$T[] | select(. as $t | $lv | contains($t))] as $hit
    | select(($hit|length) >= $min)
    | {file: $file, sheet: $l.s, a: $l.a, label: $l.v, hits: $hit, cells: .cells}
      # a section header (no value right of it): the block is the rows below it, up to 12, until a blank-label gap
      + (if .cells == [] then {below: [$rows[$i+1:$i+13][] | {a: (.l.a // .row[0].a), label: (.l.v // null), cells}]} else {} end))
| sort_by(-(.hits|length)) | .[:$k]

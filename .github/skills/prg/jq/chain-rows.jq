# chain-rows.jq -- fold an addressed CELL stream into ROW records, the hand-off
# shape the NEXT task reads.  Used by prg-chain.sh; one lens, two inputs.
#
# Input (slurped, jq -s), EITHER:
#   (a) a raw `bin2md --query` stream: r=1 header cells carry {src,col}, data
#       cells carry only {r,c,v,a?}  -> the header is joined in here by c.
#   (b) answer.json `.cells` (prg-ask.sh): every cell already carries
#       {q,src,col,file,sheet}; r=1 is absent.
# Both are told apart per cell: a cell with .col keeps it; one without takes
# the r=1 header of its q.  A missing .q is q=0 (one --query = one q).
#
# Output: ONE array, one object per (q, r>=2):
#   {q, r, rowid:{<src>: "<rowid>"}, row:{<col>: {v, a?, src, file?, sheet?}}}
# - rowid columns (col=="rowid") move to .rowid, keyed by their table, so a
#   JOIN keeps BOTH sides' write-back keys apart.
# - a col name seen from two tables in one row is keyed "<src>.<col>" (never
#   silently overwritten -- a JOIN's same-named key would otherwise vanish).
# - .a rides only where bin2md emitted it (xlsx + rowid); it is never computed.
#
# Never re-reads a sidecar, never re-queries: a VIEW over cells already emitted.

  map(.q //= 0)
| (map(select(.r == 1)) | group_by(.q)
   | map({key: (.[0].q | tostring), value: (map({key: (.c | tostring), value: {src, col}}) | from_entries)})
   | from_entries) as $hdr
| map(select(.r >= 2)
      | . as $x
      | ($hdr[$x.q | tostring][$x.c | tostring] // {}) as $h
      | .src //= $h.src | .col //= ($h.col // "c\($x.c)"))
| group_by([.q, .r])
| map(. as $cells
    | ($cells | map(.col) | group_by(.) | map(select(length > 1) | .[0])) as $dup
    | {q: $cells[0].q, r: $cells[0].r,
       rowid: ($cells | map(select(.col == "rowid") | {key: (.src // "?"), value: .v}) | from_entries),
       row: ($cells | map(select(.col != "rowid")
               | {key: (if (.col as $c | $dup | index($c)) then "\(.src).\(.col)" else .col end),
                  value: ({v, src} + (if .a then {a} else {} end)
                                   + (if .file then {file} else {} end)
                                   + (if has("sheet") then {sheet} else {} end))})
             | from_entries)})

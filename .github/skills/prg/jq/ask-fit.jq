# ask-fit.jq -- 81/C.4: fit a keyword-path answer (no model, no plan) under PRG_ASK_BUDGET.
# input: the assembled answer object.  args: --argjson budget <bytes of compact JSON>
#   --argjson full <bytes of the answer as first written>
# An answer whose compact form fits and that no per-pick cap touched (.sql[].cap) is
# returned UNCHANGED.  Otherwise: schema + counts + top rows per table instead of whole
# tables -- schema tables trimmed to {sqlname,file,sheet,rows}, sql[] keeps the counts
# (rows_total, rows_returned, truncated:true; the SQL text stays in ask_dir/<sql_file>),
# cells keep the top N result rows of each SQL (N = 50, 20, 10, 5, 3, 1: the largest that fits), token_stream is emptied;
# tables are halved from the end until the compact answer fits.  Never a silent cut:
# every cut SQL carries truncated:true + rows_total, and the answer carries hint + meta.
def sz: tojson | utf8bytelength;
. as $a
| ($a.sql | length) as $L
| def build($n; $m; $s):
    $a + {schema: {tables: ($a.schema.tables[:$s] | map({sqlname, file, sheet, rows}))},
          token_stream: [],
          sql: ($a.sql[:$m] | map(del(.sql, .at, .srcs)
                  + {rows_returned: ([.rows_returned, $n] | min),
                     truncated: (.truncated or .rows_returned > $n or .cap != null)})),
          cells: [$a.cells[] | select(.q < $m and .r <= $n + 1)],
          uncovered: ($a.uncovered[:20]),
          hint: ("over budget (\($budget) B): whole tables were cut to the top \($n) rows of \($m)/\($L) SQLs and \($s)/\($a.schema.tables|length) schema tables; "
                 + "send PRG_ASK_PLAN={tables:[{table,where,cols}]} (schema/ask-plan.schema.json; columns in \($a.artifacts_dir)/schema.prg.json) for the exact rows"),
          meta: {budget: $budget, bytes_full: $full, truncated: true, fixes: ["c4"],
                 token_stream_total: ($a.token_stream | length), sql_total: $L, cells_total: ($a.cells | length)}};
  def halves($x): $x | recurse(if . > 1 then (. / 2 | floor) else empty end), 0;
if ($a | sz) <= $budget and all($a.sql[]; .cap == null) then $a
else first(
    ( halves($L) as $m | (50, 20, 10, 5, 3, 1) as $n | build($n; $m; ($a.schema.tables | length)) ),
    ( halves($a.schema.tables | length) as $s | build(1; 0; $s) )
    | select(sz <= $budget)) // build(0; 0; 0)
end

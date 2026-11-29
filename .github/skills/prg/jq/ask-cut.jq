# ask-cut.jq -- prg-ask 81/C.5 rung 7, the last resort of the plan path (model-plan / PRG_ASK_PLAN).
# input: the assembled answer (flat cells[]) after rungs 1-6.  args: --argjson budget <bytes>.
# Measure = the .meta.bytes stream: compact [.cells, .sql].  Fits -> returned UNCHANGED.
# Else the SQL with the most result rows keeps only its first N rows (N = min(500, rows/2)),
# biggest first, until the stream fits.  Never silent: each cut SQL says truncated:true and
# rows_returned = N (rows_total unchanged); .meta gets truncated:true, bytes, and fix 7.
# Cells keep their r (r = 1 header, r >= 2 rows): the first N rows of q are r <= N + 1.
def sz: [.cells, .sql] | tojson | utf8bytelength;
def cut($q; $n): .cells |= map(select(.q != $q or .r <= $n + 1))
  | .sql |= map(if .q == $q then .rows_returned = ([(.rows_returned // $n), $n] | min) | .truncated = true else . end);
def shrink:
  if sz <= $budget then .
  else
    ([.cells[] | select(.r > 1) | {q, r}] | unique | group_by(.q) | map({q: .[0].q, n: length}) | max_by(.n)) as $big
    | if $big == null then .          # no data rows left: nothing more to cut (headers/sql only)
      else cut($big.q; ([500, (($big.n / 2) | floor)] | min)) | shrink end
  end;
if sz <= $budget then .
else shrink
  | .meta = ((.meta // {}) + {truncated: true, bytes: sz, fixes: (((.meta.fixes // []) + [7]) | unique)})
end

# ask-summary.jq -- plan 11 U.1: $ASK/summary.md, one markdown page of the prg-ask stages (D2: built ONCE, here;
# the grader, the CLI user and the pane read the same file).  Five `### stage` sections: intent, ingest, query,
# answer, commits -- led by a sixth, `### source` (plan 170 A, stage 0: dir | how | origin | files), when --slurpfile
# source ($ASK/source.json from ask-source.py) is non-empty.  Each = 1 reasoning line + one 2-column stats table
# (source: a 4-column dir table) (+ at most one fenced block).
# input: answer.json.  args (--slurpfile, [] when absent): source, check, schema, terms, commits, stats;
#   --arg w0 (first formula of each w-NNN.js, may be ""), --arg sql0 (the most telling SQL text, may be "").
#   --arg only <name> (plan 11 V.1, optional): print ONE section (source|intent|ingest|query|answer|commits) = the stage file
#   $PRG_STAGE_DIR/stage.<n>.<name>.md.  Every section ends in "\n\n" (one blank line), so the full page is exactly
#   "## prg-ask summary\n\n" + the (source +) 5 sections concatenated.
# output: raw markdown -- run with jq -j (the text carries its own newlines).
def cell: tostring | gsub("[\r\n]+"; " ") | gsub("\\|"; "\\|") | if length > 120 then .[:117] + "..." else . end;
def row($k; $v): "| \($k|cell) | \($v|cell) |";
def tbl(rows): (["| stat | value |", "|---|---|"] + [rows]) | join("\n");
def nz: if . == null or . == "" then "-" else . end;
def fence($lang; $s): "```" + $lang + "\n" + ($s|tostring) + "\n```";
def first0($x): if ($x|length) > 0 then $x[0] else null end;

. as $a
| first0($source) as $src
| first0($check) as $ck | (first0($schema) // {tables: []}) as $sc
| (first0($terms) // []) as $tm | first0($commits) as $cm | first0($stats) as $st
| ($a.intent // {}) as $in | ($in.slots // {}) as $sl
| [$sc.tables[]? | select(.sqlname)] as $tabs
| [$tabs[] | .sqlname as $t | .columns[]? | . + {t: $t}] as $cols
| [$cols[] | select((.fk // []) | length > 0) | . as $c | .fk[] | {from: "\($c.t).\($c.sqlname)", t: $c.t, c: $c.sqlname, join, jaccard}]
  | sort_by(-(.jaccard // 0)) as $fks
| ($a.sql // []) as $sq
| [$sq[] | select(.join_tbl)] as $joins
| (if $a.groups then ($a.groups | length) else null end) as $ng
| (if $a.groups then ([$a.groups[].rows[]?] | length) else ($a.cells // [] | map(.r) | unique | length) end) as $nrows
| ([$sq[].rows_total // 0] | add // 0) as $rtot
| ($a.meta // {}) as $m
| ($a.timing_ms // {}) as $tms
| def semantic($j):  # the fk that backs a join: schema fk (bin2md type inference / jaccard), never a workbook relation
    ("\"\($j.join_tbl)\".\"\($j.on.b)\"") as $jb
    | first(($fks[] | select(.t == $j.table and .c == $j.on.a and .join == $jb)), null);
{source: (if $src == null then [] else [
  # 170 A.1: stage 0 -- where each corpus dir of SOURCE came from (prg-ask ask-source.py, disk only, no fetch)
  "### source",
  "\($src.rows | length) dir(s), \([$src.rows[].files] | add // 0) files: \([$src.rows[].how] | group_by(.) | map("\(.[0])=\(length)") | join(" ") | nz)\(if $src.alias then "; reuse alias -> cache \($src.alias.case)" else "" end)\(if ($src.runs | length) > 0 then "; \($src.runs | length) purl call(s) this run" else "" end).",
  "",
  ((["| dir | how | origin | files |", "|---|---|---|---|"]
    + [$src.rows[] | "| \(.dir | cell) | \(.how | cell) | \(.origin | cell) | \(.files) |"]
    + [$src.runs[] | "| (this run) | \(.how | cell) | \(.origin | cell) | - |"]) | join("\n"))
  ] end),
intent: [
  "### intent",
  "\($in.by // "keyword") intent: task \(($sl.task // []) | join(",") | nz) over \(($sl.term // []) | length) terms\(if ($sl.shape // {}) != {} then ", shape stated" else "" end).",
  "",
  tbl(row("by"; $in.by // "-"), row("source"; $sl.source // "-"), row("terms"; ($sl.term // []) | join(", ") | nz),
      row("task"; ($sl.task // []) | join(", ") | nz), row("shape"; if ($sl.shape // {}) == {} then "-" else ($sl.shape | tojson) end))
  ], ingest: [
  "### ingest",
  "\($tabs | map(.file) | unique | length) files -> \($tabs | length) tables; \($fks | length) fk candidate(s) by type + jaccard.",
  "",
  tbl(row("files"; $tabs | map(.file) | unique | length), row("tables"; $tabs | length),
      row("cells"; ([$tabs[].shape.cells // 0] | add // 0)),
      row("typed columns"; "\([$cols[] | select(.type != null and .type != "s")] | length)/\($cols | length) (\([$cols[].type // "?"] | group_by(.) | map("\(.[0])=\(length)") | join(" ")))"),
      row("check est"; if $ck then "\($ck.bytes) B, \($ck.cells) cells, \($ck.picks | length) picks" else "-" end),
      ($fks[:5][] | row("fk " + .from; "\(.join) jaccard \(.jaccard)")),
      # 115 C.2 (c03 desire 64b7e9): the index the clean spec bought (bin2md --clean-spec -> clean.prg.json)
      (($m.clean // null) | select(.) | row("INDEX"; ([.index[] | "\(.table)(\(.cols|join(","))) \(if .built == 1 then "built \(.ms) ms" else "rejected \(.why)" end)"] | join("; ") | nz)
          + " · index_ms \(.index_ms) · spec h=\(.h) applied \(.applied) rejected \(.rejected) · SQL using index \(.sql_using_index)/\(.sql_n)")))
  ], query: [
  "### query",
  "\($sq | length) SQL · \($joins | length) semantic join\(if ($joins|length) == 1 then "" else "s" end) · \($tms.total // "-") ms; terms fed to rg/jq: \($tm | length).",
  "",
  tbl(($tm[] | row("term " + .term; "\(.d) lines, \(.n) hits")),
      row("token_stream"; "\($a.token_stream // [] | length) kept / \($m.token_stream_total // ($a.token_stream // [] | length)) total"),
      ($sq[] | row("sql \(.q) \(.op.kind // .kind // "rows")"; "\(.table) rows \(.rows_returned // "-")/\(.rows_total // "-")")),
      ($joins[] | . as $j | semantic($j) as $f
        | row("semantic join q\(.q)"; "\(.table).\(.on.a // "?") = \(.join_tbl).\(.on.b // "?")\(if $f then " jaccard \($f.jaccard)" else " (value match)" end)"))),
  ( if $sql0 != "" then "", fence("sql"; $sql0) else empty end )
  ], answer: [
  "### answer",
  "\($nrows) result rows in \($ng // ($sq | length)) \(if $ng then "groups" else "SQLs" end) of \($rtot) total\(if $m.truncated then ", truncated" else "" end).",
  "",
  tbl(row("cells"; if $a.cells then ($a.cells | length) else ($m.cells_total // "-") end), row("groups"; $ng // "-"),
      row("rows_total"; $rtot), row("truncated"; $m.truncated // false),
      row("budget used"; "\($m.bytes // ($a | tojson | length)) / \($m.budget // ($ck.budget // "-")) B\(if $m.bytes_full then " (full \($m.bytes_full) B)" else "" end)"),
      # 113 L.1 (119 G.3 G-02): over budget -> the re-ask hint prg-ask wrote, verbatim (was bytes only)
      (if ($m.over_budget // false) then row("over_budget"; true), "| hint | \($m.hint // "-" | tostring | gsub("[\r\n]+"; " ") | gsub("\\|"; "\\|")) |" else empty end),
      (if $a.read.stage_only then row("staging only"; $a.read.kind),
        "| task requirements | \(($a.read.requires // []) | join(" ") | gsub("[\r\n]+"; " ") | gsub("\\|"; "\\|")) |" else empty end),
      ( [$a.groups[]? | select(.cols != ["rowid"]) | . as $g | .rows[:1][] | . as $r
       | "\(if ($g.sheet // "") != "" then $g.sheet else $g.file end): "
         + ([range(2; $r | length) as $i | select($g.cols[$i - 2] != "rowid") | $r[$i] | if type == "object" then .v else . end
             | select(. != null and . != "") | tostring] | join(", "))]
        | .[:3] | to_entries[] | row("finding \(.key + 1)"; .value) ))
  ], commits: [
  "### commits",
  "\(if $cm then "\($cm | length) commit step(s)" else "answer fits: no commit split" end); ctxcore \(if $st then "\($st.chunks // 0) chunk(s)" else "not run yet" end).",
  "",
  tbl(row("commits"; if $cm then ($cm | map(.step) | join(", ")) else "-" end),
      row("commit rows"; if $cm then ([$cm[].rows // 0] | add) else "-" end),
      row("ctxcore chunks"; $st.chunks // "-"), row("sheet"; $st.sheet // "-"),
      row("rows"; $st.rows // (if $st.commits then ([$st.commits[].rows // 0] | add) else "-" end)),
      ($st.commits // [] | .[:5][] | row("step \(.seq // "-") \(.step // "")"; "\(.sheet // "-") rows \(.rows // "-")"))),
  ( if $w0 != "" then "", fence("js"; $w0) else empty end )
]}
| map_values(if length == 0 then "" else . + ["", ""] | join("\n") end)   # each section ends in "\n\n": the page = header + plain concat
| ($ARGS.named.only // "") as $only
| if $only != "" then (.[$only] // error("ask-summary: unknown section \($only)"))
  else "## prg-ask summary\n\n" + .source + .intent + .ingest + .query + .answer + .commits end

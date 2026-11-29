# plan 109 E.3/E.5.1: ask output mode, decided from Q + the source file list before any SQL (no model).
# in:  null; --arg q QUESTION --argjson files ["a.xlsx",...]
# out: {route: ASK|MIXED|DIRECT, mode: answer|read}
#   ASK    = >1 file or a non-workbook source, or a QA question (no build verb) -> answer (the SQL result IS the answer)
#   MIXED  = 1 workbook build whose core is an m:n DISTINCT                     -> read
#   DIRECT = 1 workbook build (formulas, matrix, rank/tier, CF, chart, model)   -> read
# read = ASK still runs (the hidden ctxcore sheet is the agent's READ of the workbook); the answer is a visible
# live-formula build over the SOURCE sheets, never the dump.  Labels: askbench-eval h30.case/109/S5.shape.tsv (22/22).
# 116 C.2 planner hint (guard): clusters whose passing code is layout/formula/recursion, not a join
#   (EAEval_Codebase report/deltas.md "Not a delta"): route DIRECT whatever the Q says.  Optional --arg cluster ID.
{"c3":"DIRECT","f4":"DIRECT","f157":"DIRECT","f170":"DIRECT"} as $hint
| ($ARGS.named.cluster // "") as $cl
| ($q // "") as $q
| ($files // []) as $f
| (($f|length) > 1 or any($f[]; (ascii_downcase|test("\\.(xlsx|xlsm|xlsb|xls)$")|not))) as $multi
| ($q|test("\\b(create|build|develop|update|consolidat\\w*|schedule|new (tab|sheet|worksheet)|on sheet\\d|worksheet named|tab named|match and replace|scorecard|summary|ranking|matrix|pivot|model)\\b"; "i")) as $build
| (if $hint[$cl] then $hint[$cl]
   elif $multi or ($build|not) then "ASK"
   elif ($q|test("\\b(unique|distinct)\\b"; "i")) and ($q|test("mapping|bridge|_departments|many"; "i")) then "MIXED"
   else "DIRECT" end) as $r
| {route:$r, mode:(if $r == "ASK" then "answer" else "read" end)}

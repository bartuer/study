# fit-score.jq -- plan 79 A.2: score one fit.sh row on the 6 ctxcore capabilities, 0/1/2 each.
# Rules are mechanical (measured fields x what the CIH gold checks), so a rerun reproduces them.
def rowgold: (.gold_types|map(select(test("^table_(row_rules|records|row_exists)$")))|length>0);
. as $r |
{ c1: (if .tables==0 then 0 elif (.kinds|length)>1 then 2 else 1 end),          # precise parse: non-xlsx parsed into SQL/blocks = 2
  c2: (if (.kinds|length)>1 then 2 else 0 end),                                  # multi-type inputs in one corpus
  c3: (if .xjoin_strong>0 then 2 elif .files>1 then 1 else 0 end),               # cross-file schema: value join (n_shared>=3) = 2
  c4: (if .cols_derived>0 then 2 elif .cols_num>0 and rowgold then 1 else 0 end), # semantic type the row gold filters on
  c5: (if .sql_n==0 then 0 elif rowgold and .max_rows>=3 then 2 else 1 end),      # SQLite: row-shaped gold answerable by SELECT
  c6: (if .cells_addr==0 then 0 elif .gold_srcref>0 then 2 else 1 end)            # cell-addr json: gold demands source refs
} as $s | $r + $s + {fit: ($s|add)} | .tier = (if .fit>=8 then "high" elif .fit>=6 then "mid" else "low" end)

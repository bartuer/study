84 L.9 / V3.5 twin fixtures (seam to OA 54 I.3 / V3.4).  One entry per op kind in ops.json:
  {name, op (answer.sql[].op shape, L.7), sql (sqlite over tables sales/regions), excel (the twin formula on
   sheets sales!A1:E41 / regions!A1:B5 loaded from the CSVs, header row 1), cols, expected (rows, no header)}
kinds: filter->FILTER, lookup->XLOOKUP, group->GROUPBY / COUNTIFS+SUMIFS+MAXIFS, pivot->PIVOTBY, distinct->UNIQUE,
       sort->SORTBY+TAKE, rows->FILTER on the id range.
expected is computed in Python straight from op{} (mk.py), independent of sqlite.
check (producer side):  ./check.sh   -> sqlite(sql) == expected for every op
check (Excel arm):   ./excel-check.sh -> real Excel COM (excel.ps1 via WSL powershell.exe) evaluates every `excel`
                     formula on the two sheets == expected (8/8 PASS, group/pivot use DROP/LET wrappers)
check (OA side):        jest mock evaluates `excel` on the two sheets and compares to `expected`
regenerate: python3 mk.py  (seeded; output is stable)

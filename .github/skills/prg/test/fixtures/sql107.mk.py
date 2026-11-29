#!/usr/bin/env python3
"""107 E.1 adversarial fixture: sql107.mk.py OUT.xlsx (openpyxl; the xlsx is built in the test, never committed).
  [m]   id | amt | note   amt = 1,234 500 (1,200) 1,234.56 n/a 2500   -> bin2md gives amt__num
        truth: SUM 4268.56, MAX 2500, AVG 853.712, count-of-valid 5, amt > 1000 -> rows 1 4 6
        old TEXT path: SUM 3002, MAX 'n/a'
  [amt] id | val | note   val = the 14 sql/GUIDE.md §1 inputs + one numeric cell (42); mixed -> refused, no twin
        truth (§1 recipe, % stripped not /100): SUM 436.56 over 11 numbers, AVG 436.56/11, MAX 1234.56
  [k]   key | day | qty   key = 007 7 A12 (TEXT: '007' is not '7'); day = 2024-08-13 / 8/13/2024 (two date shapes)
"""
import sys, openpyxl

wb = openpyxl.Workbook()
m = wb.active; m.title = "m"
m.append(["id", "amt", "note"])
for i, (a, n) in enumerate([("1,234", "a"), ("500", "b"), ("(1,200)", "c"), ("1,234.56", "d"), ("n/a", "e"), ("2500", "f")], 1):
    m.append([str(i), a, n])
v = wb.create_sheet("amt"); v.append(["id", "val", "note"])
vals = ["1,234", "$1,234", "(500)", "(1,200)", "45%", "1,234.56", "  88 ", "n/a", "N/A", "", "abc", "-7", "$(500)", "1,234-", 42]
for i, x in enumerate(vals, 1):
    v.append([str(i), x, "n%02d" % i])
k = wb.create_sheet("k"); k.append(["key", "day", "qty"])
for row in [("007", "2024-08-13", 1), ("7", "8/13/2024", 2), ("A12", "2024-08-14", 3), ("007", "8/15/2024", 4)]:
    k.append(list(row))
wb.save(sys.argv[1])

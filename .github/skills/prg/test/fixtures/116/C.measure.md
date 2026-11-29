# 116 C.1 measure (room 20261024T065925Z-5cf6ad, cj07)
before = PRG_ASK_NO_FANOUT=1 (1-col join); after = Phase B c81a1057 composite.  All runs B2M_NOSPLIT=1 (see note).
Frontier = EAEval_Codebase data/rows/benchmark=finbench passing rows (PROSE graders; numbers read from the answers).

| case | left | rows before | rows after | composite | answer match |
|---|---|---|---|---|---|
| finbench:204 (f0) | 499 | 1497 (x3.0) | 499 | period+currency | YES: FSI-US revenue USD 3,535,147 = frontier (1-col 8,142,041 wrong) |
| finbench:218 (f146) | 492 | 1224 (x2.5) | 432 | bu+cost_center_code | YES: FY2025 Net Revenue 38,568,436 = frontier (1-col 77,136,873 = x2) |
| finbench:170 (f132) | 14079 | 180317 (x12.8) | 14079 (D) | row twin rowid (D.1; was 2335 val_in_rep_cur+aux_acct_assignment_1) | MATCH (D.2): 14079 rows, sum 122,011,599.69 = 122,011,600.  C was PARTIAL: fan-out gone, key_incomplete; true key is the row twin (rowid, 14079 rows, sum 122,011,600); composite sum -19,295,855 != it.  Frontier answer = pivot/forecast build (prose) |
| finbench:173 (f132) | 14079 | 180317 (x12.8) | 14079 (D) | row twin rowid (D.1) | MATCH (D.2): 14079 rows, sum 122,011,599.69 (C was PARTIAL 2335) |
| finbench:56 (f132) | 8 | 36 (x4.5) | 5 | roy_26+millions | n/a: segment blocks (roy_26 all 0); frontier answer is prose from the P&L sheet (May actuals absent) |

- 0 fan-out warnings on the gate set: B2M_NOSPLIT=1 assert-no-fanout PASS 5/5 (control PRG_ASK_NO_FANOUT=1: FAIL 5/5).
- 115 set unchanged: assert-equality-join PASS 4/4 replayed (7 skip, no h114p case dirs), identical join_rows
  (654/1440/891/4344) with and without PRG_ASK_NO_FANOUT.
- C.2: jq/ask-mode.jq cluster hint c3/f4/f157/f170 -> DIRECT (--arg cluster); ask-mode.test 14/14 PASS (M6 new).

Note: bin2md a5a4d7b+ block split renames tables to *_b1 / *_b1_r0; without B2M_NOSPLIT=1 the 116 fixtures for
170/173/56 fail "no such table" (assert-no-fanout FAIL 3/5).  Fixture regen is follow-up work, not Phase C.

## D.2 re-measure (room 20261024T095210Z-399f81; latest bin2md, NO B2M_NOSPLIT)
prg-fanout.py 116/D.1: no value composite returns exactly the left rows (best was 2335 / 12467 of 14079), and
source_data_b1 ~ source_data2 are row twins (14079 = 14079 rows, val_in_rep_cur equal at all 14079 aligned rowids)
-> ON a.rowid = b.rowid, .meta.composite by:"row-twin".
- assert-no-fanout PASS 5/5: 170 join_rows=14079 row_twin, 173 join_rows=14079 row_twin, 204 499, 218 432, 56 5
  (204/218/56 unchanged; the twin test fails for them: row counts differ).
- 170/173 joined SUM(val_in_rep_cur) = 122,011,599.69 on both sides (= 122,011,600) -> MATCH.
- assert-equality-join PASS (4 replayed / 7 skip, join_rows 654/1440/891/4344 unchanged); ask-mode.test 14 PASS 0 FAIL.

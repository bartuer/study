# cihc S1 -- cross-file inference + workbook update (plan 79 Phase S1)

One dir per case: `case.json` (question(s), input paths into /workspace/datasets, never copied)
and `gold.json` (CIH ground-truth shape, `table_row_rules` + `Source row` cell addresses).

| case | source | join (docx x xlsx) | gold rows |
|---|---|---|---|
| CIH-04 | CIH native | Review-Guidelines.docx x Claims-Raw.xlsx -> template | pointer to CIH GT + golden (sha256) |
| CIH-07 | CIH native | Packing-List/BoL docx x Invoice/HS xlsx -> Inbound_Containers | pointer, turn1 + final |
| soc-43-6014.00_task-20280_v1 | microcosmo | COI merge letter date+fields x Vendors | 4 expired vendors |
| soc-17-2081.00_task-1366_v1 | microcosmo | GWMR rev1 report tables x 2024-2H | 5 MW-3 > NC 2L |
| soc-17-2112.01_task-16378_v1 | microcosmo | report Appendix A x Session Notes | 10 sev-3 obs |
| soc-19-1032.00_task-203_v1 | microcosmo | plot-location notes x CFI 2014 summary | 4 KC-5 plots |

Gold = SQL over `files/case.prg.db` (SQL kept in gold.json `derivation`), never a model.
Source row = `<sheet>!A{hdr_row+rowid}:<last>{...}` (cross-checked with prg-chain.sh `.a`).

    python3 build.py        # regenerate case.json/gold.json
    python3 gold-check.py   # unchanged CIH grade_case.py on every gold; exit 0 = all 100%

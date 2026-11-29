#!/usr/bin/env python3
"""Plan 79 S1 -- build per-case question + gold from SQL (never a model).

CIH natives (CIH-04, CIH-07): gold.json POINTS at the CIH ground truth +
golden xlsx (sha256 pinned); inputs stay in /workspace/datasets.
microcosmo-derived: gold rows = SQL over files/case.prg.db; Source row =
the sheet!A{hdr+rowid}:{lastcol}{hdr+rowid} address of the source row.
Output: S1/<case>/{case.json,gold.json}.  Check with gold-check.py.
"""
import hashlib, json, os, sqlite3, sys
from openpyxl.utils import get_column_letter as L

HERE = os.path.dirname(os.path.abspath(__file__))
CIH = "/workspace/datasets/Context_Intelligence_Harness_Eval_Set_-_10_Cases"
MC = "/workspace/datasets/microcosmo/crossapp-cases-1224/cases"


def sha(p):
    return hashlib.sha256(open(p, "rb").read()).hexdigest()


def write(case, cj, gj):
    d = os.path.join(HERE, case); os.makedirs(d, exist_ok=True)
    for n, o in (("case.json", cj), ("gold.json", gj)):
        with open(os.path.join(d, n), "w") as f:
            json.dump(o, f, indent=1, ensure_ascii=False); f.write("\n")


def native(cid, slug, golden, phases):
    cfile = f"{CIH}/cases/{cid}-{slug}.json"; c = json.load(open(cfile))
    gt = f"{CIH}/ground_truth/{cid}-ground-truth.json"
    turns = c.get("turns", [])
    cj = {"id": f"S1-{cid}", "scenario": "S1", "source": "cih-native", "case_file": cfile,
          "inputs": {k: [f"{CIH}/{p}" for p in v] for k, v in c.get("inputs", {}).items()},
          "questions": [{"id": f"S1-{cid}-t{i+1}", "qid": f"t{i+1}", "query": t.get("query"),
                         "session": t.get("session"), "phase": phases[i]} for i, t in enumerate(turns)]}
    gj = {"caseId": cid, "kind": "pointer", "ground_truth": gt, "sha256": sha(gt),
          "golden": {ph: {"artifact": f"{CIH}/{p}", "sha256": sha(f"{CIH}/{p}")} for ph, p in golden.items()}}
    write(f"CIH-{cid[4:]}", cj, gj)


def canon(v):
    """number -> shortest text (5.0 -> '5'); grader equals compares normalized text."""
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return "" if v is None else str(v)


def addr(sheet, hdr, rowid, ncol):
    r = hdr + rowid
    return f"{sheet}!A{r}:{L(ncol)}{r}"


def derived(case, spec):
    db = f"{MC}/{case}/files/case.prg.db"
    con = sqlite3.connect(db); con.row_factory = sqlite3.Row
    rows = [dict(r) for r in con.execute(spec["sql"])]
    gold_rows, table = {}, []
    for r in rows:
        key = str(r[spec["key"]])
        a = addr(spec["src_sheet"], spec["src_hdr"], r["_row"], spec["src_ncol"])
        rule = {f: {"equals": canon(r[c])} for f, c in spec["fields"].items()}
        rule["Source row"] = {"containsAny": [a, f"{spec['src_sheet']} row {spec['src_hdr'] + r['_row']}"]}
        gold_rows[key] = rule
        table.append({**{f: canon(r[c]) for f, c in spec["fields"].items()}, spec["keyField"]: key, "Source row": a})
    fields = [spec["keyField"]] + list(spec["fields"]) + ["Source row"]
    fields = list(dict.fromkeys(fields))
    check = {"type": "table_row_rules", "sheet": spec["out_sheet"],
             "headerAliases": {f: [f] + spec.get("aliases", {}).get(f, []) for f in fields},
             "keyField": spec["keyField"], "allowExtraRows": False, "rows": gold_rows}
    gj = {"caseId": f"S1-{case}", "kind": "derived", "derivation": {"db": db, "sql": spec["sql"]},
          "expected_table": {"sheet": spec["out_sheet"], "fields": fields, "rows": table},
          "phases": {"final": {"artifacts": {"primary": {"checks": [check]}}}}}
    cj = {"id": f"S1-{case}", "scenario": "S1", "source": "microcosmo", "case_dir": f"{MC}/{case}",
          "requirement": f"{MC}/{case}/requirement.md",
          "inputs": [f"{MC}/{case}/files/{p}" for p in spec["inputs"]],
          "join": spec["join"],
          "questions": [{"id": f"S1-{case}-q1", "qid": "q1", "workbook": spec["workbook"],
                         "fids": spec["inputs"], "phase": "final", "query": spec["query"],
                         "why": spec["why"]}]}
    write(case, cj, gj)
    return len(rows)


native("CIH-04", "cross-reference-guidelines-and-data-into-a-third-excel-artifact",
       {"final": "golden/CIH-04-Claims-Review-Expected.xlsx", "comparable": "golden/CIH-04-Portable-Expected.xlsx"}, ["final"])
native("CIH-07", "resume-shipment-intake-after-a-source-becomes-accessible",
       {"final": "golden/CIH-07-Final-Expected.xlsx", "turn1": "golden/CIH-07-Turn1-Expected.xlsx"}, ["turn1", "final"])

SPECS = {
 # docx merge template (as-of date + merge fields) x Vendors tab -> merge list tab
 "soc-43-6014.00_task-20280_v1": dict(
   inputs=["COI reminder letter - MERGE MASTER.docx", "Vendor COI Tracking 2023-2024 (working).xlsx"],
   workbook="Vendor COI Tracking 2023-2024 (working).xlsx",
   join="letter date 'November 28, 2023' + merge fields First_Name/Last_Name/Vendor/Email/COI_Exp (docx) x Vendors.coi_exp (xlsx)",
   query="Using the as-of date and merge fields in 'COI reminder letter - MERGE MASTER.docx', put every vendor on the Vendors tab whose COI expired before the letter date onto a 'Merge_Output' sheet: Vendor, First Name, Last Name (split from Contact), Email, COI Exp, and the Source row (Vendors!A<r>:J<r>) each row came from.",
   why="cross-file: the cutoff date and the output columns live only in the docx; the rows live only in the xlsx",
   sql="SELECT rowid AS _row, vendor, substr(contact,1,instr(contact||' ',' ')-1) AS fn, "
       "CASE WHEN instr(contact,' ')>0 THEN substr(contact,instr(contact,' ')+1) ELSE last_name END AS ln, "
       "email, coi_exp FROM vendor_coi_tracking_2023_2024_working_xlsx_vendors "
       "WHERE coi_exp__dt < '2023-11-28' ORDER BY rowid",
   key="vendor", keyField="Vendor", out_sheet="Merge_Output",
   fields={"Vendor": "vendor", "First Name": "fn", "Last Name": "ln", "Email": "email", "COI Exp": "coi_exp"},
   src_sheet="Vendors", src_hdr=1, src_ncol=10),
 # report docx metals table x master xlsx 2024-2H: exceedances of NC 2L at MW-3
 "soc-17-2081.00_task-1366_v1": dict(
   inputs=["1147-03_PMF_GWMR_2H2024_FINAL_rev1.docx", "Table_3_GW_Analytical_OldConcordRd_MASTER.xlsx"],
   workbook="Table_3_GW_Analytical_OldConcordRd_MASTER.xlsx",
   join="report table analyte (docx) = 2024-2H analyte (xlsx); nc_2l_std",
   query="For every analyte reported in the 2H2024 report (rev1) tables, list on an 'MW3_Exceedances' sheet the analytes whose MW-3 result in the master workbook's 2024-2H tab exceeds the NC 2L standard: Analyte, NC 2L Std, MW-3, and the Source row (2024-2H!A<r>:L<r>).",
   why="cross-file: analyte set is the report's; values and standards come from the workbook",
   sql="SELECT x.rowid AS _row, x.analyte, CAST(x.nc_2l_std AS REAL) AS std, x.mw_3 FROM table_3_gw_analytical_oldconcordrd_master_xlsx_2024_2h x "
       "WHERE x.analyte IN (SELECT analyte FROM _1147_03_pmf_gwmr_2h2024_final_rev1_docx UNION SELECT analyte FROM _1147_03_pmf_gwmr_2h2024_final_rev1_docx_r1) "
       "AND x.mw_3 NOT LIKE '<%' AND CAST(x.mw_3 AS REAL) > CAST(x.nc_2l_std AS REAL) ORDER BY x.rowid",
   key="analyte", keyField="Analyte", out_sheet="MW3_Exceedances",
   fields={"Analyte": "analyte", "NC 2L Std": "std", "MW-3": "mw_3"},
   src_sheet="2024-2H", src_hdr=6, src_ncol=12),
 # report docx Appendix A participants x notes master: use errors per participant
 "soc-17-2112.01_task-16378_v1": dict(
   inputs=["HF-2431_Formative2_Report_signed.docx", "HF-2431_HomePump_Formative2_Notes_MASTER.xlsx"],
   workbook="HF-2431_HomePump_Formative2_Notes_MASTER.xlsx",
   join="Appendix A participants.id (docx) = Session Notes.pid (xlsx)",
   query="For each Appendix A participant in the signed Formative 2 report who has at least one severity-3 observation in the notes master, list on a 'Sev3_Findings' sheet one row per such observation: Key (PID/Task), PID, Group (from the report), Task, and the Source row (Session Notes!A<r>:J<r>).",
   why="cross-file: participant group lives only in the docx appendix; observations only in the xlsx",
   sql="SELECT n.rowid AS _row, n.pid||'/'||n.task AS k, n.pid, p.\"group\" AS grp, n.task "
       "FROM hf_2431_homepump_formative2_notes_master_xlsx_session_notes n "
       "JOIN hf_2431_formative2_report_signed_docx_appendix_a_participants p ON p.id=n.pid "
       "WHERE CAST(n.sev_1_3 AS INTEGER)=3 ORDER BY n.rowid",
   key="k", keyField="Key", out_sheet="Sev3_Findings",
   fields={"PID": "pid", "Group": "grp", "Task": "task"},
   src_sheet="Session Notes", src_hdr=1, src_ncol=10),
 # notebook docx plot locations x CFI 2014 summary: plots with stand + BA
 "soc-19-1032.00_task-203_v1": dict(
   inputs=["KC plot locations - typed from Rays notebook.docx", "KC_stand data_master.xlsx"],
   workbook="KC_stand data_master.xlsx",
   join="plot locations.plot (docx) = CFI 2014 summary.plot (xlsx)",
   query="For every plot in Ray's typed plot-location notes that sits in stand KC-5 per the CFI 2014 summary, list on a 'KC5_Plots' sheet: Plot, Stand, BA/ac, Dominant spp, the location description from the notes, and the Source row (CFI 2014 summary!A<r>:F<r>).",
   why="cross-file: stand/BA live only in the xlsx; how to find the plot lives only in the docx",
   sql="SELECT s.rowid AS _row, s.plot, s.stand, CAST(s.ba_ac AS INTEGER) AS ba, s.dominant_spp, d.description_as_written AS loc "
       "FROM kc_stand_data_master_xlsx_cfi_2014_summary s JOIN kc_plot_locations_typed_from_rays_notebook_docx_kettle_creek_cfi_plot_locations d "
       "ON CAST(d.plot AS TEXT)=CAST(s.plot AS TEXT) WHERE s.stand='KC-5' ORDER BY s.rowid",
   key="plot", keyField="Plot", out_sheet="KC5_Plots",
   fields={"Stand": "stand", "BA/ac": "ba", "Dominant spp": "dominant_spp", "Location": "loc"},
   src_sheet="CFI 2014 summary", src_hdr=3, src_ncol=6),
}

if __name__ == "__main__":
    for case, spec in SPECS.items():
        print(case, derived(case, spec), "rows", file=sys.stderr)

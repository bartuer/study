#!/usr/bin/env python3
"""plan 79 S4: time-keyed cross-file join cases (person / place / project).
xlsx date cells are stored as epoch numbers (bin2md --query shows ISO), so
the xlsx side's date column filters the window but is not selected (Addresser
pins a cell only when the selected value equals it).
Each spec = one microcosmo case + one SQL that joins an entity across >=2 files of
different types and keeps rows inside a time window [t1,t2].  Gold = that SQL's
rows mapped to source cells by join_gold (bin2md --query + Addresser); no model.
usage: build.py [CASES_ROOT]   -> writes S4/<case>/{case.json,gold.json}"""
import json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))  # askbench/
import join_gold as jg  # noqa: E402

ROOT = sys.argv[1] if len(sys.argv) > 1 else "/workspace/datasets/microcosmo/crossapp-cases-1224/cases"

SPECS = [
  {"case": "soc-17-2111.00_task-21880_v2", "class": "person", "entity": "K. Ramsey",
   "t1": "2024-12-01", "t2": "2025-07-31",
   "query": "Which incidents involved K. Ramsey between 2024-12-01 and 2025-07-31, per the FY25 incident log and the Origami export?",
   "sql": "SELECT i.rowid AS _row_i, o.rowid AS _row_o, i.employee, i.injury_type, i.body_part, "
          "o.injuredpartyname, o.eventdate, o.eventid, o.natureofinjury "
          "FROM incident_log_fy25_working_copy_xlsx_incidents_fy25 i "
          "JOIN origami_export_incidents_20250908_csv o ON trim(i.employee)=trim(o.injuredpartyname) "
          "WHERE trim(i.employee)='K. Ramsey' AND i.date_of_incident BETWEEN '2024-12-01' AND '2025-07-31' "
          "AND o.eventdate BETWEEN '2024-12-01' AND '2025-07-31'"},
  {"case": "soc-19-4061.00_task-12969_v1", "class": "person", "entity": "participants consented Oct-Nov 2023",
   "t1": "2023-10-01", "t2": "2023-11-30",
   "query": "Which CARE2 participants consented between 2023-10-01 and 2023-11-30, and does the enrollment recon agree on their consent date?",
   "sql": "SELECT a.rowid AS _row_a, b.rowid AS _row_b, a.study_id_local, a.consent_date, "
          "b.study_id_local_rc, b.consent_date_rc "
          "FROM care2_data_2025_01_28_0914_csv a "
          "JOIN enrollment_recon_jan25_xlsx_recon b ON trim(a.study_id_local)=trim(b.study_id_local_rc) "
          "WHERE a.consent_date BETWEEN '2023-10-01' AND '2023-11-30'"},
  {"case": "soc-19-2043.00_task-18618_v3", "class": "place", "entity": "LC-BV-001",
   "t1": "2021-01-01", "t2": "2022-12-31",
   "query": "What manual water levels were recorded at site LC-BV-001 from 2021 through 2022, across the 2021 master sheet and the 2022 clean export?",
   "sql": "SELECT a.rowid AS _row_a, b.rowid AS _row_b, a.site_name, a.dtw_btoc_ft, a.wl_elev_ft, b.std_site, b.date, b.wl_elev_ft "
          "FROM lowercedar_manualwl_master_copy_20250206_xlsx_2021 a "
          "JOIN wl_clean_2022_csv b ON trim(a.site_name)=trim(b.std_site) "
          "WHERE trim(a.site_name)='LC-BV-001' AND a.date BETWEEN '2021-01-01' AND '2022-12-31' "
          "AND b.date BETWEEN '2021-01-01' AND '2022-12-31'"},
  {"case": "soc-19-2041.00_task-1520_v1", "class": "place", "entity": "BC-3",
   "t1": "2024-08-01", "t2": "2024-09-30",
   "query": "Which samples were taken at station BC-3 between 2024-08-01 and 2024-09-30, matched by sample day between the AWQMS upload and the nutrients working EDD?",
   "sql": "SELECT a.rowid AS _row_a, b.rowid AS _row_b, a.monitoringlocationidentifier, a.activitystartdate, "
          "b.locid, b.sampledate "
          "FROM bearcr_q3_2024_awqms_upload_v3_csv a "
          "JOIN bearcr_nutrients_q3_2024_working_v4_jt_xlsx_edd_paste b "
          "ON trim(a.monitoringlocationidentifier)=trim(b.locid) AND a.activitystartdate=substr(b.sampledate,1,10) "
          "WHERE trim(a.monitoringlocationidentifier)='BC-3' AND a.activitystartdate BETWEEN '2024-08-01' AND '2024-09-30'"},
  {"case": "soc-15-2051.02_task-16274_v2", "class": "place", "entity": "site 103",
   "t1": "2024-08-01", "t2": "2024-11-30",
   "query": "For site 103, which paper CRFs were received and which Rave queries were opened between 2024-08-01 and 2024-11-30?",
   "sql": "SELECT a.rowid AS _row_a, b.rowid AS _row_b, a.site, a.date_rec_d, b.site, b.queryid, b.openeddate "
          "FROM crf_tracking_onc2019_014_v3_jt_updated_11nov_xlsx_paper_rec_d_log a "
          "JOIN rave_openquery_export_4_csv b ON trim(a.site)=trim(b.site) "
          "WHERE trim(a.site)='103' AND a.date_rec_d BETWEEN '2024-08-01' AND '2024-11-30' "
          "AND b.openeddate BETWEEN '2024-08-01' AND '2024-11-30'"},
  {"case": "soc-15-1241.00_task-18983_v2", "class": "project", "entity": "CIP-2025-114",
   "t1": "2025-06-01", "t2": "2025-08-31",
   "query": "Which GL lines hit project CIP-2025-114 between 2025-06-01 and 2025-08-31, and are they in the budget tracker's 09/12 GL paste?",
   "sql": "SELECT a.rowid AS _row_a, b.rowid AS _row_b, a.project, a.supplier, a.accounting_date, a.amount, "
          "b.project, b.supplier, b.accounting_date, b.amount "
          "FROM glproj_detail_09122025_0741_csv a "
          "JOIN mc_refresh_budget_tracker_v7_jtorres_xlsx_gl_paste_0912 b "
          "ON a.project=b.project AND a.supplier=b.supplier AND a.accounting_date=b.accounting_date AND a.amount=b.amount "
          "WHERE a.project='CIP-2025-114' AND a.accounting_date BETWEEN '2025-06-01' AND '2025-08-31'"},
  {"case": "soc-11-3121.00_task-1001_v2", "class": "place", "entity": "Ashland",
   "t1": "2025-01-01", "t2": "2025-12-31",
   "query": "Who was hired at the Ashland site between 2025-01-01 and 2025-12-31, per the ADP active roster, and are they carried in the FY26 budget headcount detail?",
   "sql": "SELECT a.rowid AS _row_a, b.rowid AS _row_b, a.associate_id, a.last_name, a.location_description, a.hire_date, "
          "b.assoc_id, b.last, b.site "
          "FROM adp_wfn_export_active_roster_09222025_csv a "
          "JOIN fy26_personnel_budget_working_v7_kh_xlsx_headcount_detail b ON trim(a.associate_id)=trim(b.assoc_id) "
          "WHERE trim(a.location_description)='Ashland' AND a.hire_date BETWEEN '2025-01-01' AND '2025-12-31'"},
  {"case": "soc-13-2054.00_task-21634_v1", "class": "project", "entity": "book REPO-01",
   "t1": "2025-06-10", "t2": "2025-06-10",
   "query": "Which REPO-01 book positions as of 2025-06-10 appear in both the risk pack's engine paste and the VaR engine position-risk export, and what market value does each side carry?",
   "sql": "SELECT a.rowid AS _row_a, b.rowid AS _row_b, a.book_id, a.position_id, a.mv_usd, "
          "b.book_id, b.position_id, b.asof_dt, b.mv_usd "
          "FROM daily_market_risk_pack_2025_06_11_xlsx_engine_paste_do_not_edit a "
          "JOIN vareng_posrisk_20250610_0215_csv b "
          "ON a.position_id=b.position_id AND a.book_id=b.book_id AND a.as_of=b.asof_dt "
          "WHERE a.book_id='REPO-01' AND b.asof_dt BETWEEN '2025-06-10' AND '2025-06-10'"},
  {"case": "soc-43-6011.00_task-2787_v2", "class": "person", "entity": "Kessler, Maureen",
   "t1": "2025-11-01", "t2": "2025-12-31",
   "query": "On which days between 2025-11-01 and 2025-12-31 did Maureen Kessler both file a Concur expense and organize a room booking, and what were they?",
   "sql": "SELECT a.rowid AS _row_a, b.rowid AS _row_b, a.employee, a.expense_type, a.vendor_description, a.approved_amount, "
          "b.organizer, b.subject, b.start "
          "FROM admin_ops_review_fy25_v4_mk_xlsx_concur_export_jul_dec a "
          "JOIN room_bookings_nov_dec_pull_csv b ON trim(a.employee)=trim(b.organizer) AND a.transaction_date=substr(b.start,1,10) "
          "WHERE trim(a.employee)='Kessler, Maureen' AND a.transaction_date BETWEEN '2025-11-01' AND '2025-12-31'"},
  {"case": "soc-13-1081.00_task-8940_cv-7d288ae4", "class": "place", "entity": "DVL",
   "t1": "2025-09-01", "t2": "2025-09-30",
   "query": "Which on-hand lots were received at Doraville (DVL) between 2025-09-01 and 2025-09-30, the month its consolidation tracker marks a milestone done?",
   "sql": "SELECT a.rowid AS _row_a, b.rowid AS _row_b, a.site, a.milestone, a.status, "
          "b.facility, b.item, b.lot, b.qty_onhand, b.rcvd_dt "
          "FROM sedc_consolidation_tracker_v4_xlsx_milestones a "
          "JOIN onhand_by_loc_v2_20251013_csv b ON trim(a.site)=trim(b.facility) "
          "WHERE trim(a.site)='DVL' AND a.fcst_actual BETWEEN '2025-09-01' AND '2025-09-30' "
          "AND b.rcvd_dt BETWEEN '2025-09-01' AND '2025-09-30'"},
  {"case": "soc-15-2021.00_task-7371_v2", "class": "place", "entity": "WTG-12",
   "t1": "2024-08-13 02:15", "t2": "2024-08-13 06:00",
   "query": "What did the August 10-minute SCADA record for turbine WTG-12 between 2024-08-13 02:15 and 06:00, during the pitch-system outage in the outage log?",
   "sql": "SELECT a.rowid AS _row_a, b.rowid AS _row_b, a.turbine, a.type, a.reason_notes, "
          "b.asset_id, b.ts_local, b.p_avg_mw, b.ws_avg_ms "
          "FROM copy_of_outage_log_2024_1_xlsx_outage_log a "
          "JOIN hrw_10min_202408_csv b ON trim(a.turbine)=trim(b.asset_id) AND a.date=substr(b.ts_local,1,10) "
          "WHERE trim(a.turbine)='WTG-12' AND a.date='2024-08-13' AND a.reason_notes LIKE 'pitch system%' "
          "AND b.ts_local BETWEEN '2024-08-13 02:15' AND '2024-08-13 06:00'"},
  {"case": "soc-19-3032.00_task-7566_v2", "class": "person", "entity": "employees answering 2024-10-01..11",
   "t1": "2024-10-01", "t2": "2024-10-11",
   "query": "Which employees (external data reference) have a verbatim recorded between 2024-10-01 and 2024-10-11 and a response-level record on the same day, and do the leader and location agree?",
   "sql": "SELECT a.rowid AS _row_a, b.rowid AS _row_b, a.externaldatareference, a.leader_vlookup, a.location, "
          "b.externaldatareference, b.recordeddate, b.emp_leader, b.emp_location "
          "FROM ex24_verbatims_master_workingcopy_xlsx_raw_verbatims_10_14 a "
          "JOIN ex2024_responselevel_restricted_10_14_24_csv b "
          "ON a.externaldatareference=b.externaldatareference AND a.recordeddate=substr(b.recordeddate,1,10) "
          "WHERE b.recordeddate BETWEEN '2024-10-01' AND '2024-10-11 23:59:59'"},
]


def main():
    ok = 0
    for s in SPECS:
        fdir = os.path.join(ROOT, s["case"], "files")
        db = os.path.join(fdir, "case.prg.db")
        addr = jg.Addresser(fdir, jg.load_schema(fdir))
        q = {"sql": s["sql"], "query": s["query"]}
        g, why, err = jg._judge(q, db, addr, [])
        if g is None:
            print("DROP %s %s %s" % (s["case"], why, err))
            continue
        out = os.path.join(HERE, s["case"])
        os.makedirs(out, exist_ok=True)
        qid = "s4-" + s["class"]
        gold = [{"qid": qid, "query": s["query"], "why": "S4 time-keyed %s join, window %s..%s"
                 % (s["class"], s["t1"], s["t2"]), "sql": g["sql"], "files": g["files"],
                 "tables": g["tables"], "rows": g["rows"], "addr": g["addr"]}]
        case = {"phase": "79/S4", "case": s["case"], "case_dir": os.path.join(ROOT, s["case"]),
                "class": s["class"], "entity": s["entity"], "window": {"t1": s["t1"], "t2": s["t2"]},
                "qid": qid, "query": s["query"], "sql": g["sql"], "files": g["files"],
                "tables": g["tables"], "gold": "gold.json", "rows": g["rows"], "cells": len(g["addr"])}
        json.dump(gold, open(os.path.join(out, "gold.json"), "w"), indent=1)
        json.dump(case, open(os.path.join(out, "case.json"), "w"), indent=1)
        print("OK   %s %s rows=%d cells=%d files=%s" % (s["case"], s["class"], g["rows"],
                                                         len(g["addr"]), "|".join(g["files"])))
        ok += 1
    print("built %d/%d" % (ok, len(SPECS)))
    return 0 if ok == len(SPECS) and ok >= 12 else 1


if __name__ == "__main__":
    sys.exit(main())

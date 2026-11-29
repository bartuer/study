#!/usr/bin/env python3
"""79 S3 -- huge-file grounding: derive CIH-contract cases from >=10k-row tables.

Gold = SQL over <case>/files/case.prg.db (never a model). Source rows are resolved by
ORDINAL lookup in the bin2md sidecar (<file>.prg.jsonl, k=cell r/c), never by arithmetic,
and cross-checked against the raw file line. Emits S3/<id>/{case.json,gold.json}.
With --grade: builds the gold xlsx from SQL and runs CIH grade_case.py on it (must pass 100%).
usage: s3-build.py [--grade] [--parse /tmp/cihc-s3/parse.tsv]
"""
import json, re, sqlite3, subprocess, sys, os, csv
from pathlib import Path

CASES = Path("/workspace/datasets/microcosmo/crossapp-cases-1224/cases")
CIH = Path("/workspace/datasets/Context_Intelligence_Harness_Eval_Set_-_10_Cases")
OUT = Path(__file__).resolve().parent / "S3"

# id, case folder, file, table, hdr_row, key col (sidecar c=1 check), question, metrics[(key, sql)], source sql (rowid, label)
SPECS = [
 dict(id="S3-21830-seller-de-growing", case="soc-15-2051.00_task-21830_v2", file="seller_pulse_frame_2024Q4.csv",
      table="seller_pulse_frame_2024q4_csv", hdr=1,
      where="country='DE' AND segment='Growing'",
      q="In seller_pulse_frame_2024Q4.csv, for sellers with country DE and segment Growing: how many sellers are there, what is their total gmv_90d, and which seller has the highest gmv_90d? Put the answer in sheet Answer (columns Metric, Value, Source cells) and cite the source file rows.",
      metrics=[("seller_count", "count(*)"), ("gmv_90d_total", "sum(gmv_90d)")],
      top=("max_gmv_seller", "seller_id", "CAST(gmv_90d AS REAL) DESC, rowid", "CAST(gmv_90d AS REAL)")),
 dict(id="S3-7380-fac1050-w44", case="soc-15-2031.00_task-7380_v2", file="backtest_detail.csv",
      table="backtest_detail_csv", hdr=1,
      where="CAST(facility_id AS TEXT)='1050' AND week='W44'",
      q="In backtest_detail.csv, for facility_id 1050 in week W44: how many store-day rows are there, what are total act_cases and total delta, and which store_id/day row has the largest act_cases? Put the answer in sheet Answer (columns Metric, Value, Source cells) and cite the source file rows.",
      metrics=[("row_count", "count(*)"), ("act_cases_total", "sum(act_cases)"), ("delta_total", "sum(delta)")],
      top=("max_act_cases_store", "store_id", "CAST(act_cases AS REAL) DESC, rowid", "CAST(act_cases AS REAL)")),
 dict(id="S3-3508-tx-hail-ay2023", case="soc-15-2011.00_task-3508_v3", file="CLM_PROP_ALLPERIL_20150101_20240630.csv",
      table="clm_prop_allperil_20150101_20240630_csv", hdr=1,
      where="st='TX' AND peril_desc='HAIL' AND CAST(ay AS INTEGER)=2023",
      q="In CLM_PROP_ALLPERIL_20150101_20240630.csv, for Texas HAIL claims with accident year 2023: how many claims are there, what is total INCD_LOSS, and which claim (CLM_NBR) has the largest INCD_LOSS? Put the answer in sheet Answer (columns Metric, Value, Source cells) and cite the source file rows.",
      metrics=[("claim_count", "count(*)"), ("incd_loss_total", "sum(incd_loss)")],
      top=("max_incd_loss_claim", "clm_nbr", "CAST(incd_loss AS REAL) DESC, rowid", "CAST(incd_loss AS REAL)")),
 dict(id="S3-18618-lccr012-2023", case="soc-19-2043.00_task-18618_v3",
      file="AQ_export_LowerCedar_GWlevel_dailymean_20150101-20241231.csv",
      table="aq_export_lowercedar_gwlevel_dailymean_20150101_20241231_csv", hdr=7,
      where="location='LC-CR-012' AND date LIKE '2023-%'",
      q="In AQ_export_LowerCedar_GWlevel_dailymean_20150101-20241231.csv, for location LC-CR-012 during calendar 2023: how many daily values are there, what are the minimum and maximum value, and on which date was the maximum? Put the answer in sheet Answer (columns Metric, Value, Source cells) and cite the source file rows.",
      metrics=[("day_count", "count(*)"), ("value_min", "min(CAST(value AS REAL))"), ("value_max", "max(CAST(value AS REAL))")],
      top=("max_value_date", "date", "CAST(value AS REAL) DESC, rowid", "CAST(value AS REAL)")),
 dict(id="S3-19573-fl-hotel", case="soc-13-2099.01_task-19573_cv-b211f656",
      file="MA_427_facility_scores_US_2024Q3_delivery.csv",
      table="ma_427_facility_scores_us_2024q3_delivery_csv", hdr=1,
      where="state='FL' AND facility_type='Hotel'",
      q="In MA_427_facility_scores_US_2024Q3_delivery.csv, for Hotel facilities in state FL: how many facilities are there, what is the sum of score_composite, and which facility_id has the highest score_composite? Put the answer in sheet Answer (columns Metric, Value, Source cells) and cite the source file rows.",
      metrics=[("facility_count", "count(*)"), ("score_composite_total", "sum(score_composite)")],
      top=("max_composite_facility", "facility_id", "CAST(score_composite AS REAL) DESC, rowid", "CAST(score_composite AS REAL)")),
 dict(id="S3-7371-wtg12-outage", case="soc-15-2021.00_task-7371_v2", file="HRW_10min_202408.csv",
      table="hrw_10min_202408_csv", hdr=1,
      where="asset_id='WTG-12' AND CAST(p_avg_mw AS REAL)<=0",
      q="In HRW_10min_202408.csv, for asset WTG-12: how many 10-minute intervals have p_avg_mw <= 0 in August 2024, and at what ts_local did the long outage start (first p_avg_mw <= 0)? Put the answer in sheet Answer (columns Metric, Value, Source cells) and cite the source file rows.",
      metrics=[("zero_output_intervals", "count(*)")],
      top=("outage_start_ts", "ts_local", "ts_local, rowid", "ts_local")),
]

def sidecar_row(folder, fname, hdr, tbl):
    """ordinal lookup: the rowid-th data row in the sidecar (k=cell, tbl from schema.prg.json), returns its r."""
    rs = []
    with open(folder / (fname + ".prg.jsonl"), encoding="utf-8") as f:
        for line in f:
            if '"k":"cell"' not in line or '"c":1,' not in line: continue
            o = json.loads(line)
            if o.get("k") == "cell" and o.get("tbl") == tbl and o.get("c") == 1 and o["r"] > hdr:
                rs.append((o["r"], o.get("v")))
    return rs

def main():
    grade = "--grade" in sys.argv
    parse = {}
    if "--parse" in sys.argv:
        for row in csv.reader(open(sys.argv[sys.argv.index("--parse") + 1]), delimiter="\t"):
            if row: parse[row[0]] = row
    ok_all = True
    for s in SPECS:
        folder = CASES / s["case"] / "files"
        db = sqlite3.connect(folder / "case.prg.db")
        T, W = s["table"], s["where"]
        total = db.execute(f"SELECT count(*) FROM {T}").fetchone()[0]
        vals = {k: db.execute(f"SELECT {e} FROM {T} WHERE {W}").fetchone()[0] for k, e in s["metrics"]}
        tk, tcol, order, sk = s["top"]
        top2 = db.execute(f"SELECT rowid, {tcol}, {sk} FROM {T} WHERE {W} ORDER BY {order} LIMIT 2").fetchall()
        assert top2[0][2] != top2[1][2], (s["id"], "tie on top row", top2)  # gold must be unambiguous
        rid, tval = top2[0][:2]
        first_col = db.execute(f"SELECT * FROM {T} WHERE rowid=?", (rid,)).fetchone()[0]
        sch = json.load(open(folder / "schema.prg.json"))
        st = next(t for t in sch["tables"] if t["file"] == s["file"])
        assert st["hdr_row"] == s["hdr"], (s["id"], st["hdr_row"])
        side = sidecar_row(folder, s["file"], s["hdr"], st["tbl"])
        assert len(side) == total, (s["id"], len(side), total)
        r, v = side[rid - 1]
        assert str(v) == str(first_col), (s["id"], r, v, first_col)
        raw = open(folder / s["file"], encoding="utf-8-sig", errors="replace").read().splitlines()[r - 1]
        assert str(tval) in raw, (s["id"], r, raw)
        src = f"{s['file']} row {r}"
        rows = {k: {"Value": vals[k], "Source cells": {"containsAll": [s["file"]]}} for k in vals}
        rows[tk] = {"Value": {"equals": str(tval)}, "Source cells": {"regex": re.escape(s["file"]) + r".*\brow\s*" + str(r) + r"(?!\d)"}}
        sql = {k: f"SELECT {e} FROM {T} WHERE {W}" for k, e in s["metrics"]}
        sql[tk] = f"SELECT rowid,{tcol} FROM {T} WHERE {W} ORDER BY {order} LIMIT 1"
        gold = {"caseId": s["id"], "derivedFrom": s["case"], "goldMethod": "sql:case.prg.db", "sql": sql,
                "phases": {"final": {"artifacts": {"primary": {"checks": [{
                    "type": "table_row_rules", "sheet": "Answer",
                    "headerAliases": {"Metric": ["Metric"], "Value": ["Value"], "Source cells": ["Source cells", "Source", "Source row"]},
                    "keyField": "Metric", "allowExtraRows": True, "rows": rows}]}}}}}
        p = parse.get(s["case"])
        case = {"id": s["id"], "phase": "S3", "kind": "huge-file grounding", "derivedFrom": s["case"],
                "inputs": [str(folder / s["file"])],
                "turns": [{"phase": "final", "query": s["q"], "artifact": "primary=answer.xlsx"}],
                "requiredGroundedTruth": {"table": T, "tableRows": total, "filter": W,
                                          "sourceRows": [src], "headerRow": s["hdr"]},
                "source_mb": round(os.path.getsize(folder / s["file"]) / 1e6, 2),
                "parse": ({"tool": "bin2md --corpus", "case_source_mb": float(p[1]), "secs": float(p[2]), "db_mb": float(p[3]), "rc": int(p[4])} if p else None),
                "grade": f"grade_case.py --ground-truth gold.json --phase final --artifact primary=answer.xlsx"}
        d = OUT / s["id"]; d.mkdir(parents=True, exist_ok=True)
        (d / "case.json").write_text(json.dumps(case, indent=1) + "\n")
        (d / "gold.json").write_text(json.dumps(gold, indent=1) + "\n")
        print(f"{s['id']}\trows={total}\t{json.dumps(vals)}\t{tk}={tval}\t{src}")
        if grade:
            from openpyxl import Workbook
            wb = Workbook(); ws = wb.active; ws.title = "Answer"
            ws.append(["Metric", "Value", "Source cells"])
            for k in vals: ws.append([k, vals[k], f"{s['file']} filter {W}"])
            ws.append([tk, tval, src])
            x = Path(f"/tmp/cihc-s3/{s['id']}.gold.xlsx"); wb.save(x)
            res = subprocess.run([sys.executable, str(CIH / "graders/grade_case.py"), "--ground-truth", str(d / "gold.json"),
                                  "--phase", "final", "--artifact", f"primary={x}"], capture_output=True, text=True)
            sm = json.loads(res.stdout) if res.stdout.strip().startswith("{") else {}
            print(f"  grade rc={res.returncode} passed={sm.get('passed')} {sm.get('passedChecks')}/{sm.get('totalChecks')} {'' if sm else res.stdout[-300:] + res.stderr[-300:]}")
            ok_all &= res.returncode == 0
    return 0 if ok_all else 1

if __name__ == "__main__":
    sys.exit(main())

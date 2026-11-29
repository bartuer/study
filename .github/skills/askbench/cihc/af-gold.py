#!/usr/bin/env python3
"""plan 109 B.2: answer-first gold (gold.af.json) for the S5 pilot cases.

Tier 1 = the ASKED answer values, computed by pandas from the case INPUT workbook (never the lane-J join
rows, never CD's answer_workbook layout).  Tier 2 = format items the query/rubric names: sheet, headers
(token sets), live formulas.  Each answer value carries an audit line: query phrase + source formula.

  af-gold.py build [cid ...]      write <S5>/<cid>/gold.af.json (default: the 5 pilot cases)
  af-gold.py audit                print S5.gold-audit.tsv rows
"""
import glob, json, os, sys
import pandas as pd

H30C = "/workspace/datasets/CopilotDatasets/evaluation/excel-copilot/suites/shared-tests/test/h30c"
S5 = f"{H30C}/cases/S5"
S6 = f"{H30C}/cases/S6"  # 109 W: third-wave suite (semantic join | bigtable); S5 seeds copied in
PILOT = ["cd16", "cd10", "cd03", "cd23", "mc23"]


def case_dir(cid):
    return (glob.glob(f"{S6}/{cid}_*") or glob.glob(f"{S5}/{cid}_*"))[0]


def inputs(d):
    c = json.load(open(f"{d}/case.json"))
    root = os.path.normpath(os.path.join(d, "../../..", c["case_dir"]))
    def rd(p):
        if p.endswith(".csv"):
            return pd.read_csv(p, dtype=str).dropna(how="all")
        if p.endswith(".tsv"):
            return pd.read_csv(p, sep="\t", na_values=["NA"])
        if p.endswith(".pdf"):
            return None
        return pd.read_excel(p, sheet_name=None)
    return {f: rd(os.path.join(root, "files", f)) for f in c["files"]}


def V(label, v, phrase, src):
    return {"label": label, "v": round(float(v), 6) if not isinstance(v, str) else v, "phrase": phrase, "src": src}


def cd16(x):
    x = x["Query4Input.xlsx"]; i = x["Inspections"]; d = x["Deliveries"][["Delivery_ID", "Material_ID"]]
    s = i.groupby("Supplier_ID").agg(ins=("Qty_Inspected", "sum"), dfc=("Qty_Defective", "sum"),
                                     fail=("Inspection_Result", lambda r: int((r == "Fail").sum())))
    s["rate"] = s.dfc / s.ins
    m = i.merge(d, on="Delivery_ID").groupby("Material_ID").Defect_Rate_Pct.mean()
    a = []
    for k, r in s.iterrows():
        a += [V(f"{k} inspected", r.ins, "Total Units Inspected (SUMIF)", "SUMIF(Inspections.Supplier_ID,k,Qty_Inspected)"),
              V(f"{k} defective", r.dfc, "Total Defective Units (SUMIF)", "SUMIF(..,Qty_Defective)"),
              V(f"{k} rate", r.rate, "Overall Defect Rate % = defective/inspected", "defective/inspected"),
              V(f"{k} fails", r.fail, "Count of Failed Inspections (COUNTIFS ..'Fail')", "COUNTIFS(Supplier_ID,k,Result,'Fail')")]
    for k, v in m.items():
        a.append(V(f"{k} avg defect", v, "for each Material_ID ... AVERAGEIF on Inspections[Defect_Rate_Pct]",
                   "AVERAGEIF over Inspections joined to Deliveries.Material_ID"))
    a += [V(f"top supplier {n+1}", k, "top-3 suppliers by defect rate", "rank of rate") for n, k in
          enumerate(s.rate.sort_values(ascending=False).index[:3])]
    a += [V(f"top material {n+1}", k, "top-3 highest-defect materials", "rank of avg") for n, k in
          enumerate(m.sort_values(ascending=False).index[:3])]
    return a, {"sheet": "Quality Analysis", "headers": [["inspected"], ["defective"], ["defect", "rate"], ["fail"]],
               "formulas": True}


def cd10(x):
    x = x["Query5Input.xlsx"]; ap = x["Applications"]; ad = x["Application_Departments"]; d = x["Departments"]
    mau = x["Monthly_usage"].groupby("App_ID").Monthly_Active_Users.mean()
    act = ap[ap.Status == "Active"].set_index("App_ID")
    a = []
    for _, r in d.iterrows():
        dep, hc = r.Department, r.Headcount
        ids = sorted(set(ad[ad.Department == dep].App_ID) & set(act.index))
        sp = act.loc[ids, "Annual_Subscription_Cost"].sum()
        a += [V(f"{dep} apps", len(ids), "number of unique applications used", "distinct active App_ID in Application_Departments"),
              V(f"{dep} spend", sp, "total annual SaaS spend", "SUM Annual_Subscription_Cost of mapped active apps"),
              V(f"{dep} util", mau[ids].sum() / act.loc[ids, "Licensed_Seats"].sum(),
                "weighted average utilization ... SUM(MAU)/SUM(Licensed_Seats)", "SUM(avg monthly MAU)/SUM(seats)"),
              V(f"{dep} apps/emp", len(ids) / hc, "applications per employee", "apps/Headcount"),
              V(f"{dep} spend/emp", sp / hc, "spend per employee", "spend/Headcount")]
    return a, {"sheet": "Dept Sprawl", "headers": [["appl"], ["spend"], ["utiliz"], ["employee"]], "formulas": None}


def cd03(x):
    x = x["Query3_Input.xlsx"]
    e = x["Expense Actuals"]; e = e[e["Fiscal Year"] == 2025].groupby("Site ID")["Amount (USD)"].sum()
    c = x["Contact Volume"]; c = c[c["Fiscal Year"] == 2025]; v = c.groupby("Site ID")["Contacts Handled"].sum()
    o = x["Operational Metrics"]; o = o[o["Fiscal Year"] == 2025].merge(c, on=["Site ID", "Month", "Fiscal Year"])
    aht = (o["AHT (seconds)"] * o["Contacts Handled"]).groupby(o["Site ID"]).sum() / v
    t = pd.DataFrame({"exp": e, "con": v, "cpc": e / v, "aht": aht}).sort_values("cpc", ascending=False)
    a = []
    for n, (k, r) in enumerate(t.iterrows(), 1):
        a += [V(f"{k} FY25 expense", r.exp, "aggregates all five expense categories into a single FY2025 total per site",
                "SUMIFS(Amount, Site, k, Year, 2025)"),
              V(f"{k} CPC", r.cpc, "consolidated cost-per-contact", "expense / SUMIFS(Contacts, Site, k, Year, 2025)"),
              V(f"{k} wAHT", r.aht, "volume-weighted average handle time", "SUMPRODUCT(AHT*contacts)/contacts"),
              V(f"{k} tier", "Watch List" if n <= 5 else "Stable" if n <= 15 else "Outperforming",
                "performance tier based on CPC rank", "rank 1-5 Watch List, 6-15 Stable, 16-20 Outperforming")]
    return a, {"sheet": None, "headers": [["cost"], ["handle"], ["tier"]], "formulas": True}


def cd23(x):
    x = x["Query4Input.xlsx"]; pm = x["ProjectMaster"]
    ok = set(pm[pm.Status.isin(["Active", "Approved"])].Project_ID)
    rd = x["ResourceDemand"]
    dm = rd[rd.Project_ID.isin(ok)].pivot_table(index="Role", columns="Month", values="Required_Hours", aggfunc="sum")
    cp = x["ResourceCapacity"].pivot_table(index="Role", columns="Month", values="Available_Hours", aggfunc="sum")
    a = []
    for role in dm.index:
        for m in dm.columns:
            d_, c_ = dm.loc[role, m], cp.loc[role, m]
            a += [V(f"{role} M{m} demand", d_, "SUMIFS Required_Hours ... Active and Approved only", "SUMIFS filtered on status"),
                  V(f"{role} M{m} gap", d_ - c_, "Gap_Hours table (=Demand - Capacity)", "demand - Available_Hours"),
                  V(f"{role} M{m} util", d_ / c_, "Utilization_Pct table (=Demand / Capacity)", "demand / Available_Hours")]
    return a, {"sheet": "Q4_Resource_Heatmap", "headers": [["demand"], ["capacity"], ["gap"], ["utiliz"]],
               "formulas": True}


def mc23(x):
    f = glob.glob(f"{H30C}/files/mc/*3368*/files/")[0]
    e = pd.read_excel(f + "Comp_Review_Extract_-_Detail.xlsx", header=4)
    s = pd.read_excel(f + "US Salary Structures 2024 eff 1-1-24.xlsx", sheet_name="US Exempt", header=3).iloc[:, :4]
    s.columns = ["grade", "min", "mid", "max"]
    s = s[pd.to_numeric(s["min"], errors="coerce").notna()].set_index("grade")
    a = []
    col = {k: [c for c in e.columns if str(c).strip().lower().startswith(k)][0] for k in
           ("employee id", "worker", "compensation grade", "total base pay", "worker status")}
    for _, r in e.iterrows():
        g = r[col["compensation grade"]]
        if str(r[col["worker status"]]).strip() != "Active" or g not in s.index:
            continue
        pay = float(r[col["total base pay"]]); lo, hi_ = float(s.loc[g, "min"]), float(s.loc[g, "max"])
        if pay < lo or pay > hi_:
            a += [V(f"{r[col['employee id']]} id", str(int(r[col["employee id"]])), "which active employees are paid outside",
                    "Worker Status=Active and pay outside [Min,Max] of US Exempt grade"),
                  V(f"{r[col['employee id']]} delta", lo - pay if pay < lo else pay - hi_, "how far is each salary from the range",
                    "Min-pay (below) | pay-Max (above)")]
    return a, {"sheet": None, "headers": [], "formulas": None}


def cd39(x):
    x = x["NW_trader_data_multiple_worksheets.xlsx"]
    m = x["orders"].merge(x["customers"], on="customerID")
    g = m[m.country == "Germany"].groupby("companyName").size().sort_values(ascending=False).head(3)
    a = []
    for k, n in g.items():
        a += [V(f"{k} name", k, "top 3 customers from Germany", "customers.country='Germany' joined to orders"),
              V(f"{k} orders", n, "placed the most orders", "COUNT(orders) by customerID")]
    return a, {"sheet": None, "headers": [], "formulas": None}


def mc06(x):
    w = x["Sysco FY25 spend WORKING kd.xlsx"]["all 4 qtrs"]
    gl = w[(w["MY GL"].astype(str).str.strip().str.upper() == "PAPER") & (w.qtr.astype(str).str.strip() == "Q1")]
    d = glob.glob(f"{H30C}/files/mc/*task-2165*/files/")[0]
    p = pd.read_excel(d + "PurchaseHistory_Export (3).xlsx", header=6)
    p["SUPC"] = pd.to_numeric(p.SUPC, errors="coerce")
    q = p[p.SUPC.isin(set(pd.to_numeric(gl.SUPC)))]
    a = [V(f"{s} desc", t, "item description", "Sysco export Description for the PAPER/Q1 SUPC")
         for s, t in q.groupby("SUPC").Description.first().items()]
    a += [V(f"line {i} ext", r["Ext Price"], "extended price for each line",
            "export rows whose SUPC is coded MY GL=PAPER, qtr=Q1") for i, r in q.iterrows()]
    return a, {"sheet": None, "headers": [], "formulas": None}


def mc33(x):
    # invoice is a PDF (pdftotext); October order = sheet 'Order 10-14' rows of vendor Europa.
    o = x["Frame orders 2025.xlsx"]["Order 10-14"]; o = o[o.Vendor == "Europa"]
    inv = {"CIN-5112": (1, 1, 42.5), "CIN-5098": (1, 0, 42.5), "MR-321": (2, 2, 58.0)}  # Europa INV 2210447 lines
    a = []
    for _, r in o.iterrows():
        q, s, u = inv[r.Model]
        if s < r.Qty or u != r.Cost:
            a += [V(f"{r.Model} model", r.Model, "which frames", "order Model where invoice SHIP<Qty or UNIT<>Cost"),
                  V(f"{r.Model} color", r.Color, "which frames", "order Color")]
    # 109 D.1 neg: fully-shipped same-cost lines; an unfiltered invoice dump lists them too = no answer isolated
    neg = [V(f"{m} model", m, "which frames", "invoice line shipped in full at order cost")
           for m in inv if m not in {v["v"] for v in a}]
    return a, {"sheet": None, "headers": [], "formulas": None}, neg


def mc36(x):
    x = x["MMR_riskassessment_workingcopy_v3_JR.xlsx"]
    k, z = x["kg 24-25"], x["zip tract xwalk"]
    m = k.merge(z, on="ZIP"); m = m[m["Peds practices in ZIP"] == 0]
    a = []
    for _, r in m.iterrows():
        a += [V(f"{r.School} name", r.School, "which 2024-25 kindergartens", "kg 24-25 x zip xwalk, peds practices=0"),
              V(f"{r.School} mmr", r["% MMR complete"], "MMR completion rate", "kg 24-25 % MMR complete"),
              V(f"{r.School} fpl", r["ACS % below 150% FPL"], "share below 150% of poverty", "xwalk ACS % below 150% FPL")]
    return a, {"sheet": None, "headers": [], "formulas": None}


def mc37(x):
    h = x["250612_HCP_rows_for_KM.xlsx"]["250612_HCP"]
    h.columns = h.iloc[2]; h = h.iloc[3:]; h = h[h["Sample ID"].notna()]
    l = x["LIMS_manifest_export_20250610.csv"]; m = x["hsmetrics_summary_250612.tsv"]
    j = h.merge(l, left_on="Sample ID", right_on="LIB_ID").merge(m, left_on="Sample ID", right_on="SAMPLE")
    a = []
    for _, r in j.iterrows():
        s = r["Sample ID"]
        a += [V(f"{s} accession", str(r.SPECIMEN_ACCESSION), "specimen accession", "LIMS 0610 LIB_ID=Sample ID"),
              V(f"{s} type", r.SPECIMEN_TYPE, "specimen type", "LIMS SPECIMEN_TYPE")]
        if s.startswith("HCP"):  # NTC has 0.2 cov / NA dup: trivially matched numbers, skip
            a += [V(f"{s} cov", r.MEAN_TARGET_COVERAGE, "mean target coverage", "hsmetrics MEAN_TARGET_COVERAGE"),
                  V(f"{s} dup", r.PERCENT_DUPLICATION, "duplication", "hsmetrics PERCENT_DUPLICATION")]
    return a, {"sheet": None, "headers": [], "formulas": None}


# ---- plan 109 H.1 (USER 2026-10-19k "22 case hill climb"): AF gold for the 12 DIRECT cases ----
def _one(x):
    return next(iter(x.values()))


def _hdr(df, n=0):
    df = df.copy(); df.columns = df.iloc[n]; return df.iloc[n + 1:].reset_index(drop=True)


def cd04(x):
    x = _one(x); ac, bu, cv = x["Expense Actuals"], x["Expense Budget"], x["Contact Volume"]
    a = []
    c24 = cv[cv["Fiscal Year"] == 2024].groupby("Site ID")["Contacts Handled"].sum()
    c25 = cv[cv["Fiscal Year"] == 2025].groupby("Site ID")["Contacts Handled"].sum()
    for cat in ["Training & QA", "Management & Overhead"]:
        e = ac[ac["Expense Category"] == cat]
        f24 = e[e["Fiscal Year"] == 2024].groupby("Site ID")["Amount (USD)"].sum()
        f25 = e[e["Fiscal Year"] == 2025].groupby("Site ID")["Amount (USD)"].sum()
        b = bu[bu["Expense Category"] == cat].groupby("Site ID")["FY2025 Budget (USD)"].sum()
        for k in f25.index:
            a += [V(f"{cat} {k} FY24", f24[k], "site-level expense (Query 1 structure: FY2024 Expense)", "SUMIFS Actuals cat,2024"),
                  V(f"{cat} {k} FY25", f25[k], "FY2025 Actual", "SUMIFS Actuals cat,2025"),
                  V(f"{cat} {k} budget", b[k], "FY2025 Budget", "SUMIFS Budget cat"),
                  V(f"{cat} {k} bvar", f25[k] - b[k], "Budget Var $", "actual-budget"),
                  V(f"{cat} {k} cpc", f25[k] / c25[k], "FY2025 CPC", "FY25 actual / FY25 contacts")]
    return a, {"sheet": None, "headers": [["budget"]], "formulas": None}


def cd05(x):
    x = _one(x); sm = x["Store_Master"].set_index("Store_ID"); A = x["Assumptions"].set_index("Assumption").Value
    ms = x["Mystery_Shop"].groupby("Store_ID").Criterion_Score.mean()
    sat = x["Customer_Survey"].groupby("Store_ID").Rating.mean() / 5 * 100
    cc = x["Complaint_Log"].groupby("Store_ID").size().reindex(sm.index, fill_value=0)
    rate = cc / (sm.Avg_Monthly_Transactions * 6) * 1000
    cs = (1 - rate / rate.max()) * 100
    comp = A.Scorecard_Weight_MysteryShop * ms + A.Scorecard_Weight_Satisfaction * sat + A.Scorecard_Weight_ComplaintRate * cs
    a = []
    for k in sm.index:
        a += [V(f"{k} mystery", ms[k], "Mystery_Score (AVERAGEIFS)", "mean Criterion_Score"),
              V(f"{k} sat", sat[k], "Satisfaction_Score = avg Rating/5*100", "mean Rating/5*100"),
              V(f"{k} crate", rate[k], "Complaint_Rate per 1,000 tx over 6 months", "count/(Avg_Monthly_Transactions*6)*1000"),
              V(f"{k} composite", comp[k], "Composite_Index weighted", "0.4*M+0.4*S+0.2*C")]
        if cs[k] > 0.5:
            a.append(V(f"{k} cscore", cs[k], "Complaint_Score = (1-rate/max)*100", "(1-rate/max)*100"))
    return a, {"sheet": "Service Scorecard", "headers": [["mystery"], ["satisfaction"], ["complaint", "rate"],
               ["composite"], ["status"]], "formulas": True}


def cd06(x):
    """Values = CD Query5Output formulas recalculated by LibreOffice (formula chain audited against the query);
    CD bug fixed: Base Buyback Ending Net Debt '=+MAX(D22-C22,0)' clips to 0 -> 192M-436M = -244M (lev -0.598).
    109 H.1: Debt Reduction values dropped -- query is ambiguous (CD: interest saved on full 315M though debt is 192M;
    both arms: cap at 192M, unused cash kept); gold must not pick a reading (F.1)."""
    a, src = [], "CD Query5Output recalc (LibreOffice), audited"
    helper = [(101250000, 1361021.67182663, 1280000, 103891021.671827), (101430000, 1382748.09160305, 1260000, 104072748.091603),
              (101670000, 1401716.86746988, 1240000, 104311716.86747), (101890000, 1418038.63298663, 1220000, 104528038.632987)]
    for q, (b, o, r, d) in enumerate(helper, 1):
        a += [V(f"Q{q} basic", b, "Basic Wtd. Avg. Shares", src), V(f"Q{q} options", o, "Incremental Option Shares (TSM)", src),
              V(f"Q{q} rsu", r, "Incremental RSU Shares", src), V(f"Q{q} diluted", d, "Diluted Shares", src)]
    for k, v in [("Beginning Share Price", 61.9), ("Weighted Average Buyback Price", 64.2462),
                 ("Weighted Average Debt Interest Rate", 0.064296875), ("Ending Cash 2027", 751000000),
                 ("Ending Debt 2027", 192000000), ("2027 EBITDA", 408000000), ("2027 Net Income", 245784000),
                 ("Cumulative Base Dividends", 0.84), ("No-Action Diluted Shares", 104200881.315972),
                 ("No-Action EPS", 2.3587516429415)]:
        a.append(V(k, v, k, src))
    for k, v in [("cash deployed", 315000000), ("ending cash", 436000000), ("BB net debt", -244000000),
                 ("BB diluted", 99297867.5968722), ("BB EPS", 2.47521931687224), ("BB EPS impact", 0.0493768278993112),
                 ("BB TSR", -0.246663047461447), ("SD special dps", 3.02300706118613), ("SD leverage", -0.598039215686275),
                 ("SD TSR", -0.232634693770535)]:
        a.append(V(k, v, "scenario comparison table", src))
    return a, {"sheet": "CapitalAllocationAlternatives", "headers": [["strategy"], ["diluted"], ["tsr"]], "formulas": None}


def cd12(x):
    x = _one(x); km = _hdr(x["KPI Master"]); ma = _hdr(x["Monthly KPI Actuals"])
    ma = ma[(ma.Region == "Total") & (ma.Channel == "Total")]
    ma["Month"] = pd.to_datetime(ma.Month); ma["Actual Value"] = ma["Actual Value"].astype(float)
    cur = ma.Month.max(); py = cur - pd.DateOffset(years=1)
    a = []
    for _, r in km[km["Included in Proposed COO Dashboard?"] == "Yes"].iterrows():
        s = ma[ma["KPI ID"] == r["KPI ID"]].set_index("Month")["Actual Value"].sort_index()
        c, p = s[cur], s[py]
        a += [V(f"{r['KPI Name']} cur", c, "current actual", "Actual at max Month"),
              V(f"{r['KPI Name']} py", p, "prior-year actual", "Actual at Month-12"),
              V(f"{r['KPI Name']} yoy", c / p - 1, "YoY change", "cur/py-1"),
              V(f"{r['KPI Name']} 3m", s[s.index > cur - pd.DateOffset(months=3)].mean(), "3-month average", "mean last 3 months")]
    return a, {"sheet": "Q4_Performance_Summary", "headers": [["status"], ["target"]], "formulas": None}


def cd13(x):
    """partial gold: the open-ended board-pack text is not graded; the roadmap view (every Action Roadmap action)
    and the 70/85/100% sensitivity sheet presence are."""
    x = _one(x); ar = _hdr(x["Action Roadmap"])
    a = [V(f"{r['Action ID']} action", str(r["Recommended Action"]).strip(), "quarterly roadmap view listing actions",
           "Action Roadmap.Recommended Action") for _, r in ar.iterrows() if pd.notna(r["Recommended Action"])]
    return a, {"sheet": "Q8_Board_Pack", "headers": [["priority"], ["confidence"]], "formulas": None}


def cd17(x):
    """gold = the input's own 'result sheet1/2' (spreadsheet-bench answer), only rows the task changes."""
    x = _one(x); a = []
    for src, res, n in [("SHEET1", "result sheet1", "Sheet1"), ("SHEET2", "result sheet2", "Sheet2")]:
        for i, (o, r) in enumerate(zip(x[src].ITEM, x[res].ITEM)):
            if o != r:
                a.append(V(f"{n} B{i+2}", r, "replace with the corresponding item from ITEMS", f"'{res}'!B{i+2}"))
    return a, {"sheet": None, "headers": [], "formulas": None}


def _sc(x):
    x = _one(x); s, c, ca = x["Shipments"], x["Claims"], x["Carriers"].set_index("Carrier_ID")
    A = x["Assumptions"].set_index("Assumption").Value
    g = c.groupby("Carrier_ID"); ids = ca.index
    return s, ca, A, ids, g.size().reindex(ids, fill_value=0), g.Claim_Amount.sum().reindex(ids, fill_value=0), \
        g.Amount_Recovered.sum().reindex(ids, fill_value=0)


def cd18(x):
    s, ca, A, ids, n, amt, rec = _sc(x)
    dmg = s[s.Damage_Flag == "Yes"].groupby("Carrier_ID").size().reindex(ids, fill_value=0)
    a = []
    for k in ids:
        a += [V(f"{k} claim amt", amt[k], "Claim_Amount_Total", "SUMIFS Claims"),
              V(f"{k} recovered", rec[k], "Amount_Recovered_Total", "SUMIFS Claims")]
        if amt[k]:
            a += [V(f"{k} unrecovered", amt[k] - rec[k], "Unrecovered_Dollars", "amt-rec"),
                  V(f"{k} rate", rec[k] / amt[k], "Recovery_Rate", "rec/amt")]
        if dmg[k] - n[k] > 1:
            a.append(V(f"{k} unfiled", dmg[k] - n[k], "Unfiled_Eligible_Claims", "MAX(0,dmg-claims)"))
    return a, {"sheet": "Claims Analysis", "headers": [["unrecovered"], ["recovery", "rate"], ["flag"]], "formulas": True}


def cd19(x):
    s, ca, A, ids, n, amt, rec = _sc(x)
    g = s.groupby("Carrier_ID")
    ot = g.On_Time_Flag.apply(lambda v: (v == "Yes").mean()); dm = 1 - g.Damage_Flag.apply(lambda v: (v == "Yes").mean())
    rs = pd.Series({k: (rec[k] / amt[k] if n[k] else 1.0) for k in ids})
    cs = 1 - g.Accessorial_Charges.sum() / g.Billed_Amount.sum()
    comp = ot * A.Weight_On_Time + dm * A.Weight_Damage + rs * A.Weight_Recovery + cs * A.Weight_Cost
    q = comp.quantile(A.Bottom_Quartile_Pct)
    a = []
    for k in ids:
        a += [V(f"{k} ontime", ot[k], "On_Time_Score", "mean On_Time_Flag=Yes"),
              V(f"{k} damage", dm[k], "Damage_Score = 1-Damage_Rate", "1-mean Damage_Flag=Yes"),
              V(f"{k} cost", cs[k], "Cost_Score = 1-accessorial/billed", "1-sum acc/sum billed"),
              V(f"{k} composite", comp[k], "Composite_Score weighted", "weights from Assumptions")]
        if rs[k] < 1:
            a.append(V(f"{k} recovery", rs[k], "Recovery_Score", "rec/amt; 0 claims -> 1"))
    a.append(V("bottom quartile cut", q, "PERCENTILE at Bottom_Quartile_Pct", "PERCENTILE.INC(comp,0.25)"))
    return a, {"sheet": "Carrier Scorecard", "headers": [["composite"], ["rank"], ["tier"]], "formulas": True}


def cd21(x):
    x = _one(x); m = x["Mystery_Shop"]
    t = m.pivot_table(index="Store_ID", columns="Criterion", values="Criterion_Score", aggfunc="mean")
    t["sat"] = x["Customer_Survey"].groupby("Store_ID").Rating.mean()
    t["cc"] = x["Complaint_Log"].groupby("Store_ID").size().reindex(t.index, fill_value=0)
    a = []
    for k, r in t.iterrows():
        a += [V(f"{k} {c}", r[c], f"Avg_{c} (AVERAGEIFS)", "mean Criterion_Score") for c in m.Criterion.unique()]
        a.append(V(f"{k} sat", r.sat, "Avg_Satisfaction", "mean Rating"))
    for c in m.Criterion.unique():
        a.append(V(f"correl {c}", t[c].corr(t.sat), "CORREL criterion vs Avg_Satisfaction", "pearson over 25 stores"))
    a.append(V("correl complaints", t.sat.corr(t.cc), "CORREL Avg_Satisfaction vs Complaint_Count", "pearson"))
    return a, {"sheet": "Satisfaction Drivers", "headers": [["greeting"], ["checkout"], ["complaint"]], "formulas": True}


def cd24(x):
    x = _one(x); c = x["Count_Records"].merge(x["SKU_Master"][["SKU_ID", "ABC_Class"]], on="SKU_ID")
    c["vv"] = c.Counted_Value_USD - c.Book_Value_USD
    p = c.pivot_table(index="ABC_Class", columns="Location_ID", values="vv", aggfunc="sum")
    a = [V(f"{i} {j}", p.loc[i, j], "SUM of Value_Variance_USD by ABC_Class x Location_ID", "SUMIFS")
         for i in p.index for j in p.columns if pd.notna(p.loc[i, j]) and abs(p.loc[i, j]) > 1]
    a += [V(f"{i} total", v, "row totals", "SUMIFS class") for i, v in p.sum(axis=1).items()]
    a += [V(f"{j} total", v, "column totals", "SUMIFS loc") for j, v in p.sum(axis=0).items() if abs(v) > 1]
    a.append(V("grand total", p.values[~pd.isna(p.values)].sum(), "grand total", "SUM all"))
    return a, {"sheet": "Q2_Variance_Pivot", "headers": [], "formulas": True}


def cd25(x):
    """partial gold: the deterministic inputs (XLOOKUP/SUMIFS/SUMPRODUCT) only; NPV/goal-seek depend on modelling
    choices the query leaves open, so they are not graded."""
    x = _one(x); A = x["Assumptions"].set_index("Assumption").Value; f = x["Unit_Month_FTE"]; u = x["Units"].set_index("Unit_Code")
    rn = f[f.Month_End == f.Month_End.max()].Filled_FTE.sum()
    sl = x["Staffing_Log"]; prem = (sl.RN_Agency_Hours * sl.Unit_Code.map(u.RN_Agency_Rate - u.RN_Regular_Rate)).sum()
    a = [V("replacement cost", A["RN Replacement Cost"], "input block", "XLOOKUP Assumptions"),
         V("baseline turnover", A["Baseline Annualized Turnover Rate"], "input block", "XLOOKUP"),
         V("target turnover", A["Target Turnover with bonus program"], "input block", "XLOOKUP"),
         V("bonus", A["Retention Bonus per RN"], "input block", "XLOOKUP"),
         V("filled RNs", rn, "currently filled RNs (SUMIFS at 2026-03-31)", "sum Filled_FTE at max Month_End"),
         V("Q1 agency premium", prem, "Q1 agency premium baseline", "SUMPRODUCT hours*(agency-regular)")]
    return a, {"sheet": "Q8_Model", "headers": [["turnovers_avoided"], ["net_benefit"]], "formulas": True}


def cd27(x):
    x = _one(x)
    def m(n):
        d = _hdr(x[n], 1); d["mo"] = pd.to_datetime(d["Exp Dt"]).dt.to_period("M")
        return d.groupby("mo")["Mid Value"].sum().astype(float)
    pe = m("Peoples Baseload Sale").add(m("Transport"), fill_value=0); pc = m("PERC")
    a = [V(f"Peoples {k}", v, "Peoples Deal Value same-month total", "sum Mid Value Baseload+Transport")
         for k, v in pe.items() if abs(v) > 1]
    a += [V(f"PERC {k}", v, "PERC Deal Value by month", "sum Mid Value PERC") for k, v in pc.items() if abs(v) > 1]
    a.append(V("Peoples grand total", pe.sum(), "grand total at the end", "sum"))
    return a, {"sheet": "Sheet4", "headers": [], "formulas": None}


# ---- 109 W.B.2: the h30r2 p54 bigtable pair, AF gold from the INPUT (every value needs the whole big sheet) ----
def bt01(x):
    """p54-consulting-65: Sales Flat File 45,826 rows x Revenue Type(Consolidated) x Period (100% of rows)."""
    s = _one(x)["Sales Flat File"]; s = _hdr(s, s.index[s.eq("Amount").any(axis=1)][0]); t = "Revenue Type(Consolidated)"
    s["Amount"] = pd.to_numeric(s["Amount"], errors="coerce"); s["Period"] = pd.to_datetime(s["Period"])
    p = s.pivot_table(index=t, columns="Period", values="Amount", aggfunc="sum")
    a = [V(f"{k} {m:%b-%y}", v, "Consolidated Sales by Revenue type schedule", "SUMIFS Amount by consolidated type x Period")
         for k, r in p.iterrows() for m, v in r.items() if pd.notna(v) and abs(v) > 1]
    a += [V(f"{k} total", v, "schedule row total", "SUMIF Amount by consolidated type") for k, v in p.sum(axis=1).items()]
    a += [V(f"total {m:%b-%y}", v, "schedule column total", "SUMIF Amount by Period") for m, v in p.sum().items()]
    a += [V(f"FY{y}", v, "schedule FY total", "SUM Amount by year") for y, v in s.groupby(s["Period"].dt.year)["Amount"].sum().items()]
    return a, {"sheet": None, "headers": [], "formulas": None}


def bt02(x):
    """p54-finbench-170: GL Lines (A-T, 14,079 rows); Nov (Period 11) lines pivoted to the forecast key
    (Cost Element x Cost Center); the forecast Nov-F column is replaced by these actuals."""
    s = _one(x)["SOURCE_DATA"]; s = _hdr(s, s.index[s.eq("Cost Center").any(axis=1)][0]).iloc[:, :20]
    s = s[pd.to_numeric(s["Period"], errors="coerce") == 11].copy()
    s["v"] = pd.to_numeric(s["Val.In Rep.Cur."], errors="coerce")
    g = s.groupby(["Cost Element", "Cost Center"])["v"].sum()
    a = [V(f"Nov {ce}/{cc}", v, "Pivot the GL lines to mirror the forecast layout", "SUMIFS Val by GL x CC, Period=11")
         for (ce, cc), v in g.items() if abs(v) > 1]
    a.append(V("Nov actual total", g.sum(), "transfer the actual data over to the forecast sheet", "SUM Val Period=11"))
    return a, {"sheet": None, "headers": [], "formulas": None}


def bt03(x):
    """p54-supply-123: Shipments 40,045 rows -> Lane x Carrier x Mode feasibility -> per-lane assignment (100% of rows)."""
    x = _one(x); s, lm = x["Shipments"], x["Lane_Master"].set_index("Lane_ID")
    f = s.groupby(["Lane_ID", "Carrier", "Mode"]).agg(cost=("Cost", "sum"), n=("Cost", "size"), td=("Transit_Days", "mean")).reset_index()
    f["cpm"] = f.cost / (f.n * f.Lane_ID.map(lm.Distance_miles))
    ok = (f.cpm > 0) & (f.td <= f.Lane_ID.map(lm.Service_Req_Days))
    mn = f[ok].groupby("Lane_ID").cpm.min(); cur = s.groupby("Lane_ID").Cost.sum()
    base = mn * s.groupby("Lane_ID").size() * lm.Distance_miles
    a = [V(f"{l} Current_Cost", cur[l], "Current_Cost (SUMIF)", "SUMIF Shipments Cost by lane") for l in lm.index]
    a += [V(f"{l} Min_Compliant_CPM", mn[l], "MIN over the lane's Compliant_CPM", "min CPM where Avg_Transit<=Req") for l in lm.index]
    a += [V(f"{l} Base_Optimal_Cost", base[l], "Base_Optimal_Cost", "Min_CPM x lane miles") for l in lm.index]
    a += [V("Total_Current_Cost", cur.sum(), "Report Total_Current_Cost", "sum"),
          V("Total_Optimal_Cost", base.sum(), "Total_Optimal_Cost", "sum"),
          V("Total_Savings", cur.sum() - base.sum(), "Total_Savings", "current - optimal (0% discount)")]
    return a, {"sheet": "Lane Assignment", "headers": [], "formulas": True}


# ---- 109 W.B.1: new bigtable cases (meta.bigtable=1; every asked value needs >=50% of the big sheet's rows) ----
def _ship(x):
    x = _one(x); return x["Shipments"], x["Lane_Master"].set_index("Lane_ID")


def bt04(x):
    """supply unit-11 Q4 Carrier Mix: Shipments 40,045 rows, per lane x carrier CPM (100% of rows)."""
    s, lm = _ship(x); n = s.groupby("Lane_ID").size(); cur = s.groupby("Lane_ID").Cost.sum()
    g = s.groupby(["Lane_ID", "Carrier"]).Cost.agg(["sum", "size"])
    cpm = (g["sum"] / (g["size"] * g.index.get_level_values(0).map(lm.Distance_miles).values)).unstack()
    lo = cpm.min(axis=1); opt = lo * n * lm.Distance_miles
    a = [V(f"{l} Current_Cost", cur[l], "Current_Cost = SUMIF", "SUMIF Cost by lane") for l in lm.index]
    a += [V(f"{l} {c}_CPM", cpm.loc[l, c], f"{c}_CPM", "SUMIF cost / (Distance x COUNTIF)") for l in lm.index for c in cpm.columns]
    a += [V(f"{l} Optimal_Cost", opt[l], "Optimal_Cost = Lowest_CPM x total lane miles", "min CPM x n x Distance") for l in lm.index]
    a += [V(f"{l} Savings", cur[l] - opt[l], "Savings", "Current - Optimal") for l in lm.index]
    a.append(V("Total_Savings", (cur - opt).sum(), "sum Total_Savings", "sum"))
    return a, {"sheet": "Carrier Mix Analysis", "headers": [], "formulas": True}


def _ltl(s):
    m = s[(s.Mode == "LTL") & (s.Weight_lbs < 10000)].groupby("Lane_ID").Cost.agg(["size", "sum"])
    return m[m["size"] >= 40]


def bt05(x):
    """supply unit-11 Q5 LTL Consolidation: COUNTIFS/SUMIFS over all 40,045 Shipments rows (100%)."""
    s, _ = _ship(x); m = _ltl(s)
    a = [V(f"{l} LTL_Shipment_Count", r["size"], "LTL_Shipment_Count = COUNTIFS", "count LTL & <10000 lbs") for l, r in m.iterrows()]
    a += [V(f"{l} LTL_Small_Spend", r["sum"], "LTL_Small_Spend = SUMIFS", "sum Cost LTL & <10000 lbs") for l, r in m.iterrows()]
    a += [V(f"{l} Consolidation_Savings", r["sum"] * .28, "Consolidation_Savings x 28%", "spend x 0.28") for l, r in m.iterrows()]
    a += [V("Total_LTL_Small_Spend", m["sum"].sum(), "Total_LTL_Small_Spend", "sum"),
          V("Total_Consolidation_Savings", m["sum"].sum() * .28, "Total_Consolidation_Savings", "sum x .28")]
    return a, {"sheet": "LTL Consolidation", "headers": [], "formulas": True}


def bt06(x):
    """supply unit-11 Q8 Strategy Scenarios: base case + scenario savings over all Shipments rows (100%)."""
    s, _ = _ship(x); tot = s.Cost.sum(); ltl = s[s.Mode == "LTL"].Cost.sum(); sm = _ltl(s)["sum"].sum()
    a = [V("Total_Freight_Cost", tot, "Total_Freight_Cost (SUMIF)", "sum Cost"),
         V("Total_LTL_Cost", ltl, "Total_LTL_Cost (SUMIF mode=LTL)", "sum Cost LTL"),
         V("LTL_Small_Spend", sm, "LTL_Small_Spend ~ $11,021,499", "LTL <10000 lbs on lanes with >=40"),
         V("Avg_Transit_Days", s.Transit_Days.mean(), "Avg_Transit_Days (AVERAGEIF)", "mean Transit_Days"),
         V("Carrier Consolidation savings", tot * .07, "Scenario 'Carrier Consolidation' 7%", "tot x .07"),
         V("Mode Shift savings", ltl * .35, "Scenario 'Mode Shift' 35%", "LTL x .35"),
         V("LTL Consolidation savings", sm * .28, "Scenario 'LTL Consolidation' 28%", "small x .28")]
    return a, {"sheet": "Strategy Scenarios", "headers": [], "formulas": True}


def bt07(x):
    """finbench af01 #193: ERP 43,200 rows -> monthly USD allocation by Country x BU x Product x Profit Center (100%)."""
    d = _one(x)["Database - ERP (SAP)"]; k = ["Country", "Business Unit", "Product", "Profit Center"]
    p = d.pivot_table(index=k, columns="Period", values="Value Area Currency", aggfunc="sum")
    a = [V(f"{'/'.join(i)} P{m}", v, "monthly cost allocation by country, BU, Product, Profit Center", "SUMIFS Value Area Currency")
         for i, r in p.iterrows() for m, v in r.items() if pd.notna(v) and v]
    a += [V(f"{c} P{m}", v, "monthly cost allocation by country", "SUMIFS by Country x Period")
          for (c, m), v in d.groupby(["Country", "Period"])["Value Area Currency"].sum().items()]
    a += [V(f"total P{m}", v, "monthly total", "SUMIF by Period") for m, v in d.groupby("Period")["Value Area Currency"].sum().items()]
    pr = d.pivot_table(index="Product", columns="Period", values="Value Area Currency", aggfunc="sum")
    a += [V(f"{q} Jan", pr.loc[q, 1], "Product highest increase (Jan)", "sum P1") for q in pr.index]
    a += [V(f"{q} Dec", pr.loc[q, 12], "Product highest increase (Dec)", "sum P12") for q in pr.index]
    top = (pr[12] / pr[1] - 1).idxmax()
    a.append(V("top product", top, "identify the Product with the highest increase", "argmax Dec/Jan-1"))
    return a, {"sheet": None, "headers": [], "formulas": None}


def bt08(x):
    """finbench-ext 2654005 #451: hospital 55,500 rows -> insurance x condition and gender x condition counts (100%)."""
    h = _one(x)["finished_hospital_dataset"]; c = "Medical Condition"
    a = [V(f"{i}/{j}", v, "insurance companies against disease treatments", "COUNTIFS")
         for i, r in pd.crosstab(h["Insurance Provider"], h[c]).iterrows() for j, v in r.items()]
    a += [V(f"{i}/{j}", v, "gender in rows against diseases in columns", "COUNTIFS")
          for i, r in pd.crosstab(h["Gender"], h[c]).iterrows() for j, v in r.items()]
    a += [V(f"{i} total", v, "pivot row total", "COUNTIF") for i, v in h["Insurance Provider"].value_counts().items()]
    a += [V(f"{j} total", v, "pivot column total", "COUNTIF") for j, v in h[c].value_counts().items()]
    return a, {"sheet": None, "headers": [], "formulas": None}


def bt09(x):
    """consulting 2666003 Q1: total operating cost = usage sums over all 285,613 Tool Usage Log rows x unit cost (100%)."""
    t = _one(x)["Tool Usage Log"]
    rate = {"PRODUCT_COMPUTE": 6.5e-6, "UPLOADS": 2.3e-6, "SEARCHES": 1.03e-6, "ACTIVATIONS": 0.66e-6, "REPORTS_DOWNLOADED": 0.0078}
    cost = {k: t[k].sum() * r for k, r in rate.items()}
    a = [V(f"sum {k}", t[k].sum(), "usage totals", "SUM column") for k in rate]
    a += [V(f"cost {k}", v, "cost per metric", "sum x $/unit") for k, v in cost.items()]
    a.append(V("total cost", sum(cost.values()), "total costs of operating the product", "sum of metric costs"))
    return a, {"sheet": None, "headers": [], "formulas": None}


# ---- 109 W.1: semantic-join cases j01..j10 (soc microcosmo).  Each gold joins on a NORMALIZED key; _jn records
# exact-key matches (raw strip equality) vs semantic matches so S6.join.tsv can show the exact join returns ~0.
import re
JN = {}


def _norm(v):
    s = str(v).strip().lower()
    if "," in s:
        p = [t.strip() for t in s.split(",", 1)]
        if p[0].replace(" ", "").isalpha() and p[1].replace(" ", "").replace(".", "").isalpha():
            s = p[1] + " " + p[0]
    s = re.sub(r"[^a-z0-9]", "", s)
    return re.sub(r"^0+(?=.)", "", s)


def _mc(t, f):
    return glob.glob(f"{H30C}/files/mc/*task-{t}_*/files/{f}")[0]


def _jn(cid, left, right, alias=None):
    """left keys (answer side) vs right keys: exact = raw strip equality, sem = _norm (+alias) equality."""
    R = {str(k).strip() for k in right if pd.notna(k)}; RN = {_norm(k) for k in R}
    L = [k for k in dict.fromkeys(left) if pd.notna(k)]
    al = alias or {}
    JN[cid] = {"exact_n": sum(str(k).strip() in R for k in L),
               "sem_n": sum((_norm(al.get(k, k)) in RN) for k in L), "left_n": len(L)}


F0 = {"sheet": None, "headers": [], "formulas": None}


def j01(x):
    """aged inventory ITEM_NBR '0000KE-8803' ~ pricing MASTER Item# 'KE-8803'."""
    a = pd.read_csv(_mc(20713, "AGEDINV_240_245_0310.csv"), skiprows=2, dtype=str)
    a["oh"] = pd.to_numeric(a.OH_UNTS, errors="coerce")
    m = pd.read_excel(_mc(20713, "SPRING26_pricing_worksheet_v4_JS.xlsx"), sheet_name="MASTER", header=4)
    m = m[m["Item#"].notna()]; m["k"] = m["Item#"].map(_norm); m = m.drop_duplicates("k").set_index("k")
    a["wks"] = pd.to_numeric(a.WKS_SPLY, errors="coerce"); hi = a[a.wks > 200]
    _jn("j01", hi.ITEM_NBR, m["Item#"])
    out = []
    for _, r in hi.iterrows():
        k = _norm(r.ITEM_NBR)
        if k in m.index and pd.notna(m.loc[k, "Prop Retail"]):
            out += [V(f"{r.ITEM_NBR} prop retail", m.loc[k, "Prop Retail"], "proposed spring retail", "MASTER.Prop Retail by Item# ~ ITEM_NBR sans leading zeros"),
                    V(f"{r.ITEM_NBR} landed", m.loc[k, "Landed"], "landed cost", "MASTER.Landed")]
    return out, F0


def j02(x):
    """ARR tie-out 'Ken file 9-30 paste' ACCT (UPPER) ~ watchlist Account Name; sum ARR_USD by Tier (new)."""
    k = pd.read_excel(_mc(16136, "ARR_tie_out_Q3_2025.xlsx"), sheet_name="Ken file 9-30 paste")
    k = k[k.ACCT.notna() & pd.to_numeric(k.ARR_USD, errors="coerce").notna()]
    w = pd.read_excel(_mc(16136, "Account Watchlist WK39 v2.xlsx"), sheet_name="Watchlist WK39")
    _jn("j02", k.ACCT, w["Account Name"])
    t = dict(zip(w["Account Name"].map(_norm), w["Tier (new)"].fillna("(no tier)")))
    k["tier"] = k.ACCT.map(lambda s: t.get(_norm(s), "(not on watchlist)"))
    g = k.groupby("tier").ARR_USD.agg(["sum", "size"])
    out = []
    for tier, r in g.iterrows():
        out += [V(f"{tier} ARR", r["sum"], "total Ken ARR by watchlist tier", "SUM ARR_USD grouped by Tier (new) via account name"),
                V(f"{tier} accts", r["size"], "how many accounts", "COUNT")]
    return out, F0


J03 = {"Heritage Oaks HOA": "HERITAGE OAKS HOMEOWNERS ASSOC", "Redwood Court Apts": "REDWOOD COURT APARTMENTS",
       "Lakeshore Condos": "LAKESHORE CONDOMINIUM ASSN", "Sunnyside Learning Ctr": "SUNNYSIDE LEARNING CENTER",
       "Baymont Inn": "BAYMONT INN - RT 9", "Two Rivers Bank": "TWO RIVERS BANK & TRUST",
       "Westfield Medical": "WESTFIELD MEDICAL OFFICE PARK", "Trinity Lutheran": "TRINITY LUTHERAN CHURCH",
       "Dr Patel": "PATEL DENTAL", "Hillcrest Dental": "HILLCREST DENTAL PC", "Vantage Self Storage": "VANTAGE SELF STORAGE - RT 9",
       "Ridgeview Elementary": "RIDGEVIEW ELEMENTARY SCHOOL", "Gateway Church": "GATEWAY CHURCH OF FAIRVIEW"}


def j03(x):
    """renewal tracker Account 'Heritage Oaks HOA' ~ job costing Property 'HERITAGE OAKS HOMEOWNERS ASSOC'."""
    r = pd.read_excel(_mc(11211, "2025 Renewal Tracker_v3_DW.xlsx"), header=3).iloc[:37]
    j = pd.read_csv(_mc(11211, "JobCostingDetail_03012025_04062025.csv"), skiprows=5).dropna(subset=["Property"])
    s = r[r.Signed.notna()]
    _jn("j03", s.Account, j.Property, J03)
    j["k"] = j.Property.map(_norm); g = j.groupby("k")[["Act Hours", "Act Cost"]].sum()
    out = []
    for acc in s.Account:
        k = _norm(J03.get(acc, acc))
        if k in g.index:
            out += [V(f"{acc} act hours", g.loc[k, "Act Hours"], "actual hours booked", "SUM Act Hours by Property ~ Account"),
                    V(f"{acc} act cost", g.loc[k, "Act Cost"], "actual cost booked", "SUM Act Cost by Property ~ Account")]
    return out, F0


def j04(x):
    """Q2 2024 FINAL Client 'Ardmore Asset Mgmt' (HR-1055) ~ FUT-CHI AUG Account Title 'ARDMORE ASSET MGMT' (44-1055)."""
    q = pd.read_excel(_mc(23211, "Client Profitability Q3 2024 v4 JT (Kevin edits) - Copy.xlsx"), sheet_name="Q2 2024 FINAL", header=2)
    q = q[q.Acct.astype(str).str.startswith("HR-")]
    p = pd.read_excel(_mc(23211, "FUT-CHI Production AUG24.xlsx"), sheet_name="AUG", header=4)
    p = p[p["Account Title"].notna()]
    _jn("j04", q.Client, p["Account Title"])
    JN["j04"]["exact_acct_n"] = int(q.Acct.isin(p.Account).sum())
    p["k"] = p["Account Title"].map(_norm); g = p.groupby("k")[["Trades", "Gross Comm"]].sum()
    out = []
    for c in q.Client:
        k = _norm(c)
        if k in g.index:
            out += [V(f"{c} Aug trades", g.loc[k, "Trades"], "August trades", "AUG.Trades by Account Title ~ Client"),
                    V(f"{c} Aug gross comm", g.loc[k, "Gross Comm"], "August gross commission", "AUG.Gross Comm")]
    return out, F0


def j05(x):
    """OT report EMPLOYEE 'MERCADO, ROSA' ~ housekeeping ROSTER NAME 'Rosa Mercado'."""
    o = pd.read_excel(_mc(9514, "OT REPORT PPE 3-2-25 HSKP RESPONSE.xlsx"), header=4)
    o = o[pd.to_numeric(o["EMP ID"], errors="coerce").notna()]
    r = pd.read_excel(_mc(9514, "Housekeeping Schedule - Copy.xlsx"), sheet_name="ROSTER")
    al = {"S., FATIMA": "Fatima S."}
    _jn("j05", o.EMPLOYEE, r.NAME, al)
    pos = dict(zip(r.NAME.map(_norm), r.POSN.astype(str).str.split("/").str[0].str.strip()))
    o["posn"] = o.EMPLOYEE.map(lambda e: pos.get(_norm(al.get(e, e)), "?"))
    out = []
    for e, g in o.groupby("EMPLOYEE", sort=False):
        out += [V(f"{e} OT hrs", g["OT HRS"].sum(), "total overtime hours", "SUM OT HRS both PPEs"),
                V(f"{e} posn", g.posn.iloc[0], "roster position", "ROSTER.POSN via name")]
    for p, g in o.groupby("posn"):
        out += [V(f"{p} OT hrs", g["OT HRS"].sum(), "OT hours by position", "SUM OT HRS by ROSTER.POSN"),
                V(f"{p} OT $", g["OT $"].sum(), "OT dollars by position", "SUM OT $ by ROSTER.POSN")]
    return out, F0


def j06(x):
    """VLA_6GHz source 'Mrk421' / 'Mrk 421' ~ HEASARC swiftmastr name 'MRK 421'."""
    v = pd.read_excel(_mc(7527, "blazar_master_v3_FINAL_kn (1).xlsx"), sheet_name="VLA_6GHz")
    s = pd.read_csv(_mc(7527, "browse_swiftmastr_2024jun03.txt"), sep="|", comment="#")
    _jn("j06", v.source, s.name)
    s["k"] = s.name.map(_norm); g = s.groupby("k").xrt_exposure.agg(["size", "sum"])
    out = []
    for k in dict.fromkeys(v.source.map(_norm)):
        if k in g.index:
            nm = v.source[v.source.map(_norm) == k].iloc[0]
            out += [V(f"{nm} swift obs", g.loc[k, "size"], "how many Swift observations", "COUNT browse rows by name ~ source"),
                    V(f"{nm} xrt exp", g.loc[k, "sum"], "total XRT exposure", "SUM xrt_exposure")]
    return out, F0


def j07(x):
    """Hitting Season Player 'Maddie Vasquez' ~ maxpreps Player 'Vasquez, Maddie'."""
    h = pd.read_excel(_mc(20114, "Varsity Stats 2425 - Deb copy.xlsx"), sheet_name="Hitting Season")
    h = h[h.Player.notna()]
    m = pd.read_csv(_mc(20114, "maxpreps_export_2025-10-08.csv"))
    _jn("j07", h.Player, m.Player)
    mm = m.assign(k=m.Player.map(_norm)).set_index("k")
    out = []
    for _, r in h.iterrows():
        k = _norm(r.Player)
        if k in mm.index:
            out += [V(f"{r.Player} MP kills", mm.loc[k, "Kills"], "kills on MaxPreps", "maxpreps.Kills via name"),
                    V(f"{r.Player} kill diff", float(r.K) - float(mm.loc[k, "Kills"]), "difference vs our kill total", "Hitting Season.K - maxpreps.Kills"),
                    V(f"{r.Player} MP digs", mm.loc[k, "Digs"], "digs on MaxPreps", "maxpreps.Digs")]
    return out, F0


def j08(x):
    """store list Store '0403' ~ cash over/short Store 403 (int); weekly totals by Region and DM."""
    sl = pd.read_excel(_mc(15781, "Weekly Exception Review 2025.xlsx"), sheet_name="store list", dtype=str)
    c = pd.read_excel(_mc(15781, "cash ovr short wk 10-12-25 (1).xlsx"), header=3)
    c = c[pd.to_numeric(c.Store, errors="coerce").notna()]
    days = [k for k in c.columns if str(k)[:3] in ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")]
    c["wk"] = c[days].apply(pd.to_numeric, errors="coerce").sum(axis=1)
    _jn("j08", c.Store.astype(int).astype(str), sl.Store)
    sl["k"] = sl.Store.map(_norm); c["k"] = c.Store.astype(int).astype(str)
    m = c.merge(sl, on="k")
    out = [V(f"store {r.Store_y} wk", r.wk, "weekly over/short per store", "SUM Mon..Sun") for _, r in m.iterrows()]
    for col in ("Region", "DM"):
        for k, v in m.groupby(col).wk.sum().items():
            out.append(V(f"{col} {k} wk", v, f"total weekly over/short by {col}", f"SUM Mon..Sun grouped by store list.{col}"))
    return out, F0


def j09(x):
    """AUR Export 'Dept Description' 'WOMENS APPAREL' ~ scorecard 'Q1FY25 backtest' dept 'Womens Apparel'."""
    u = pd.read_excel(_mc(21829, "AUR by dept FY24 (1).xlsx"), header=3)
    u = u[u["Dept ID"].astype(str).str.match(r"D\d+")]
    b = pd.read_excel(_mc(21829, "fcst_scorecard_FY25_v3_DK - Copy.xlsx"), sheet_name="Q1FY25 backtest")
    b = b[b.dept.notna() & pd.to_numeric(b.wmape_model_v3, errors="coerce").notna()]
    _jn("j09", b.dept, u["Dept Description"])
    uu = u.assign(k=u["Dept Description"].map(_norm)).set_index("k")
    out = []
    for _, r in b.iterrows():
        k = _norm(r.dept)
        if k in uu.index:
            out += [V(f"{r.dept} AUR", uu.loc[k, "AUR $"], "FY24 AUR", "Export.AUR $ via dept name"),
                    V(f"{r.dept} net sales", uu.loc[k, "Net Sales $"], "FY24 net sales", "Export.Net Sales $"),
                    V(f"{r.dept} wmape v3", r.wmape_model_v3, "Q1 FY25 model wmape", "backtest.wmape_model_v3")]
    return out, F0


def j10(x):
    """self-pay aging PHONE '6625550106' ~ no-show call log MARCH Phone '(662) 555-0106'."""
    ag = pd.read_excel(_mc(20435, "aging 3-10 rj.xlsx"), dtype={"PHONE": str})
    ag = ag[ag.PHONE.notna() & pd.to_numeric(ag.TOTAL_BAL, errors="coerce").notna()]
    n = pd.read_excel(_mc(20435, "no show call log 2025.xlsx"), sheet_name="MARCH")
    n = n[n.Phone.notna()]
    _jn("j10", ag.PHONE, n.Phone)
    n["k"] = n.Phone.map(_norm); cnt = n.groupby("k").size()
    out = []
    for _, r in ag.iterrows():
        k = _norm(r.PHONE)
        if k in cnt.index:
            out += [V(f"{int(float(r.ACCT_NO))} name", str(r.PATIENT_NAME), "which self-pay patients are on the no-show log", "aging PHONE ~ log Phone"),
                    V(f"{int(float(r.ACCT_NO))} balance", r.TOTAL_BAL, "their total balance", "aging.TOTAL_BAL"),
                    V(f"{int(float(r.ACCT_NO))} calls", cnt[k], "how many March no-show log entries", "COUNT MARCH rows by phone")]
    return out, F0



def build(cid):
    d = case_dir(cid)
    a, fmt, *neg = globals()[cid](None if cid in JN or re.match(r"j\d\d$", cid) else inputs(d))
    g = {"version": "af1", "plan": "109 B.2", "case": os.path.basename(d),
         "rule": "PASS = tier1 recall >= 0.9 over VISIBLE new/changed cells (numbers within 0.1% rel, x100/÷100 "
                 "percent variants) AND every non-null format item = 1",
         "answer": a, "format": fmt} | ({"neg": neg[0]} if neg else {}) | ({"strict": 1} if cid.startswith("bt") else {}) | ({"join": JN[cid]} if cid in JN else {})
    json.dump(g, open(f"{d}/gold.af.json", "w"), indent=1)
    return g


if __name__ == "__main__":
    cmd, ids = (sys.argv[1] if len(sys.argv) > 1 else "build"), (sys.argv[2:] or PILOT)
    for cid in ids:
        g = build(cid) if cmd == "build" else json.load(open(f"{case_dir(cid)}/gold.af.json"))
        if cmd == "build":
            print(cid, len(g["answer"]), "answer values; format", g["format"])
        else:
            phr = sorted({x["phrase"] for x in g["answer"]})
            print(f"{cid}\t{len(g['answer'])}\tjoin_rows=0\tlayout_only=0\t" + " | ".join(phr))

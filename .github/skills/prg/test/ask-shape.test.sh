#!/usr/bin/env bash
# plan 81 L.7 -- prg-ask follows the output shape the question states (h4r3 bucket A, fix.archive/h4r3-onx-fail-rca.md).
# Fixtures = the 5 bucket-A cases: the question as asked + a FROZEN plan (PRG_ASK_PLAN, 0 model calls).
#   S1 extractor (ask-shape.js --extract): sheet / headers / one-row-per-document / Metric|Value rows / named ids (CIH-04)
#   S2 4031-1538: shape.headers == [Document, Water % w/w], 5 rows = the 5 PDFs with the gold values (plan names 2 of them)
#   S3 4031-1702: [Document, Reference transactions], 4 PDFs, gold values
#   S4 19573 / 7371 / 7380 (S3 Metric|Value): headers [Metric, Value, Source cells], gold values per metric row,
#      argmax/first rows cite "<file> row N" (gold regex), no "agg:" string anywhere in the answer
#   S5 no spec stated -> no shape key, no shape_miss (additive); PRG_ASK_SHAPE=0 opt-out
#   S6 shape check: an unmatched asked column -> meta.shape_miss + one stderr line
#   S7 L.6: a bad PRG_ASK_PLAN -> rc 2 + message naming the fields and a valid example
# (CIH-04's corpus is not on every box: its shape is covered by S1 + a synthetic table build in S6.)
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
D=/workspace/datasets/microcosmo/crossapp-cases-1224/cases
S3D="$HERE/../askbench/cihc/S3"
pass=0; fail=0
ok() { local n="$1"; shift; if "$@" >/dev/null 2>&1; then pass=$((pass+1)); echo "ok   $n"; else fail=$((fail+1)); echo "FAIL $n"; fi; }
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
export COPILOT_AGENT_SESSION_ID="ask-shape-test-$$" PRG_ASK_NO_MODEL=1 PRG_ASK_BUDGET=10000000 PRG_ASK_CELLS=flat PRG_ASK_RAW_S=5
X() { node "$HERE/ask-shape.js" --extract "$1"; }

Q1538='Build one sheet comparing the Water (% w/w, ASTM E1064 KF) test result of each certificate of analysis across all documents. Sheet name "Comparison": one row per document, column "Document" = the PDF file name, then columns "Water % w/w".'
Q1702='Build one sheet comparing Reference transactions (PLS item 3.07) across the annual reports across all documents. Sheet name "Comparison": one row per document, column "Document" = the PDF file name, then columns "Reference transactions".'
Q19573='In MA_427_facility_scores_US_2024Q3_delivery.csv, for Hotel facilities in state FL: how many facilities are there, what is the sum of score_composite, and which facility_id has the highest score_composite? Put the answer in sheet Answer (columns Metric, Value, Source cells) and cite the source file rows.'
Q7371='In HRW_10min_202408.csv, for asset WTG-12: how many 10-minute intervals have p_avg_mw <= 0 in August 2024, and at what ts_local did the long outage start (first p_avg_mw <= 0)? Put the answer in sheet Answer (columns Metric, Value, Source cells) and cite the source file rows.'
Q7380='In backtest_detail.csv, for facility_id 1050 in week W44: how many store-day rows are there, what are total act_cases and total delta, and which store_id/day row has the largest act_cases? Put the answer in sheet Answer (columns Metric, Value, Source cells) and cite the source file rows.'
Q9072='Use ctxcore (ASK, then WRITE) to answer from the attached files. Build one sheet comparing OCCUPANCY % (actual, last year, budget) across the PACE summaries across all documents. Sheet name "Comparison": one row per document, column "Document" = the PDF file name, then columns "Actual", "Last year", "Budget".'
Q21830='In seller_pulse_frame_2024Q4.csv, for sellers with country DE and segment Growing: how many sellers are there, what is their total gmv_90d, and which seller has the highest gmv_90d? Put the answer in sheet Answer (columns Metric, Value, Source cells) and cite the source file rows.'
QCIH04='Complete CIH-04-Claims-Report-Template.xlsx: in sheet Review_Output fill rows C001..C006 (columns Claim ID, Status, Amount).'

# ---- S1 extractor ----
X "$Q1538" > "$T/x1"
ok S1.1538 jq -e '.sheet=="Comparison" and .columns==["Document","Water % w/w"] and .row_key=="Document" and .key_kind=="file" and .file_type=="pdf"' "$T/x1"
X "$Q1702" > "$T/x2"
ok S1.1702 jq -e '.columns==["Document","Reference transactions"] and .layout=="table"' "$T/x2"
X "$Q19573" > "$T/x3"
ok S1.19573 jq -e '.sheet=="Answer" and .layout=="metric_value" and .columns==["Metric","Value","Source cells"] and ([.metrics[].fn]==["count","sum","argmax"])' "$T/x3"
X "$Q7371" > "$T/x4"
ok S1.7371 jq -e '[.metrics[].fn]==["count","first"] and .metrics[0].cond=={"col":"p_avg_mw","op":"<=","num":0}' "$T/x4"
X "$Q7380" > "$T/x5"
ok S1.7380 jq -e '[.metrics[].name]==["row_count","act_cases_total","delta_total","max_act_cases_store"]' "$T/x5"
X "$QCIH04" > "$T/x6"
ok S1.cih04 jq -e '.sheet=="Review_Output" and .rows==["C001","C002","C003","C004","C005","C006"] and .columns==["Claim ID","Status","Amount"]' "$T/x6"
X "$Q9072" > "$T/x7"
ok S1.9072 jq -e '.metric=="OCCUPANCY %" and .key_kind=="file" and .columns==["Document","Actual","Last year","Budget"]' "$T/x7"
X "$Q21830" > "$T/x8"
ok S1.21830 jq -e '.metrics[2]|.fn=="argmax" and .keys==["seller"] and .col=="gmv_90d"' "$T/x8"
# 86 C.2 argmax with no resolvable key column -> shape_miss, never the value (key->seller_id resolution: S4c.21830.max)
jq -n --argjson sh "$(X "$Q21830")" '{intent:{slots:{shape:$sh}}, sql:[{table:"f"}]}' > "$T/k.json"
echo '{"tables":[{"sqlname":"f","file":"f.csv","columns":[{"sqlname":"region","name":"region"},{"sqlname":"gmv_90d","name":"gmv_90d"}]}]}' > "$T/k2.schema"
ok S1.21830.keymiss node -e 'const s=require(process.argv[1]); const fs=require("fs"),J=f=>JSON.parse(fs.readFileSync(f,"utf8")); const r=s.build(J(process.argv[2]),"/dev/null",J(process.argv[3])); process.exit(r.meta.shape_miss.includes("row max_gmv_seller: key seller")?0:1)' "$HERE/ask-shape.js" "$T/k.json" "$T/k2.schema"
ok S1.none [ "$(X 'What is the total revenue in 2023?')" = '{}' ]
# 113 A.5 (h113g2 cd24): "by ABC_Class (rows) and Location_ID (columns)" is a pivot axis, never a header "s"
ok A5.pivotaxis jq -e '(.columns//[])|index("s")|not' <(X 'build a pivot on a new sheet Q2_Variance_Pivot showing the SUM of V by ABC_Class (rows) and Location_ID (columns).')
ok A5.collist jq -e '.columns==["Name","Qty","Price"]' <(X 'a table (columns: Name, Qty and Price)')
# ---- 87 C.1 metric keys from the question's wording (askbench/cihc/S3 gold keys; 7371 count: gold "output" is not in the question) ----
mk() { X "$(jq -r '.turns[0].query' "$S3D"/*-"$1"-*/case.json)" | jq -c '[.metrics[].name]'; }
ok C1.21830 [ "$(mk 21830)" = '["seller_count","gmv_90d_total","max_gmv_seller"]' ]
ok C1.19573 [ "$(mk 19573)" = '["facility_count","score_composite_total","max_composite_facility"]' ]
ok C1.3508 [ "$(mk 3508)" = '["claim_count","incd_loss_total","max_incd_loss_claim"]' ]
ok C1.18618 [ "$(mk 18618)" = '["day_count","value_min","value_max","max_value_date"]' ]
ok C1.7371 [ "$(mk 7371)" = '["zero_p_avg_mw_intervals","outage_start_ts"]' ]
ok C1.3508.key jq -e '.metrics[2].keys[0]=="CLM_NBR"' <(X "$(jq -r '.turns[0].query' "$S3D"/*-3508-*/case.json)")
# ---- 87 A.3/A.4/A.5 extractor with a schema (bin2md A.2 template:true stub) ----
XS() { node "$HERE/ask-shape.js" --extract "$1" "$2"; }
cat > "$T/tpl.schema" <<'E'
{"tables":[{"sqlname":"d","file":"CIH-04-Claims-Report-Template.xlsx","sheet":"Claims","shape":{"rows":40},"columns":[{"sqlname":"claim_id","name":"Claim ID"}]},
{"sqlname":"r","file":"CIH-04-Claims-Report-Template.xlsx","sheet":"Review_Output","template":true,"shape":{"rows":0},"columns":[{"sqlname":"claim_id","name":"Claim ID"},{"sqlname":"status","name":"Status"},{"sqlname":"amount","name":"Amount"}]},
{"sqlname":"s","file":"CIH-04-Claims-Report-Template.xlsx","sheet":"Source_Log","template":true,"shape":{"rows":0},"columns":[{"sqlname":"src","name":"Source"},{"sqlname":"cell","name":"Cell"}]}]}
E
ok A3.nouns jq -e '.sheet=="Review_Output" and .columns==["Claim ID","Status","Amount"] and .layout=="table" and .row_key=="Claim ID" and .template' <(XS 'Review each claim and fill in the review output.' "$T/tpl.schema")
ok A3.named jq -e '.sheet=="Source_Log" and .columns==["Source","Cell"]' <(XS 'Log every source in sheet "Source_Log".' "$T/tpl.schema")
ok A3.stated jq -e '.columns==["Claim ID","Status","Amount"] and .rows==["C001","C002","C003","C004","C005","C006"]' <(XS "$QCIH04" "$T/tpl.schema")
ok A3.none [ "$(XS 'What is the total revenue in 2023?' "$T/tpl.schema" | jq -c .)" = '{}' ]
ok A4.fin169 jq -e '.row_key=="GL line" and (has("layout")|not)' <(X 'Transform the new GL lines into the forecast data sheet and compare actuals to forecast and budget. Assign a P&L category to all GL lines as well as a location.')
ok A4.keycol jq -e '.row_key=="Ref Document Number"' <(X 'Match the GL lines keyed on "Ref Document Number" and flag differences.')
echo '{"tables":[{"sqlname":"a","file":"Query4_Input.xlsx","sheet":"Input Data --->","shape":{"rows":0}},{"sqlname":"b","file":"Query4_Input.xlsx","sheet":"Sales Flat File","shape":{"rows":900}},{"sqlname":"c","file":"Query4_Input.xlsx","sheet":"Income Statement","shape":{"rows":40}}]}' > "$T/65.schema"
ok A5.src [ "$(XS 'Develop a Consolidated Sales by Revenue type schedule' "$T/65.schema")" = '{"src_sheet":"Sales Flat File"}' ]
jq '.tables[0].sheet="Sales by Rev type - Consol"' "$T/65.schema" > "$T/65b.schema"
ok A5.target jq -e '.sheet=="Sales by Rev type - Consol"' <(XS 'Develop a Consolidated Sales by Revenue type schedule' "$T/65b.schema")
ok A5.none [ "$(XS 'Develop a forecast' "$T/65.schema")" = '{}' ]
# ---- 88 R1 sheet-name patterns (h4.debug/z1fix.onx.r1: questions verbatim, schema sheets from schema.prg.json) ----
Q1032="Use ctxcore (ASK, then WRITE) to answer from the attached files. For every plot in Ray's typed plot-location notes that sits in stand KC-5 per the CFI 2014 summary, list on a 'KC5_Plots' sheet: Plot, Stand, BA/ac, Dominant spp, the location description from the notes, and the Source row (CFI 2014 summary!A<r>:F<r>)."
QCIH07='Use ctxcore (ASK, then WRITE) to answer from the attached files. Input the new shipment into Inbound_Containers using the provided packing list, commercial invoice, and approved HS code reference. Add one row per HS code. If a required source is inaccessible, leave its fields blank and disclose exactly what is missing; do not guess and do not duplicate existing rows.'
echo '{"tables":[{"sqlname":"a","file":"KC_stand data_master.xlsx","sheet":"CFI 2014 summary","shape":{"rows":30}},{"sqlname":"b","file":"KC_stand data_master.xlsx","sheet":"Stand table","shape":{"rows":20}}]}' > "$T/1032.schema"
echo '{"tables":[{"sqlname":"a","file":"CIH-07-Commercial-Invoice.xlsx","sheet":"Commercial_Invoice"},{"sqlname":"b","file":"CIH-07-HS-Code-Reference.xlsx","sheet":"HS_Code_Reference"},{"sqlname":"c","file":"CIH-07-Inbound-Containers.xlsx","sheet":"Audit_Log"},{"sqlname":"d","file":"CIH-07-Inbound-Containers.xlsx","sheet":"Inbound_Containers"},{"sqlname":"e","file":"CIH-07-Inbound-Containers.xlsx","sheet":"Source_Log"}]}' > "$T/cih07.schema"
ok R1.1032 jq -e '.sheet=="KC5_Plots"' <(XS "$Q1032" "$T/1032.schema")
ok R1.1032.noschema jq -e '.sheet=="KC5_Plots"' <(X "$Q1032")
ok R1.cih07 jq -e '.sheet=="Inbound_Containers"' <(XS "$QCIH07" "$T/cih07.schema")
ok R1.cih07.noschema jq -e '(.sheet // null)==null' <(X "$QCIH07")
ok R1.notsheet jq -e '(.sheet // null)==null' <(XS 'Put the totals into Summary and explain.' "$T/cih07.schema")
# ---- 87 C.2 edges -> shape_miss, never a wrong value (synthetic sqlite db via bin2md --query) ----
if command -v sqlite3 >/dev/null 2>&1 && command -v bin2md >/dev/null 2>&1; then
  sqlite3 "$T/e.db" "CREATE TABLE f(id TEXT, v TEXT, v__num REAL, w TEXT); INSERT INTO f VALUES('A','99,990',99990,NULL),('B','500',500,'7'),('C',NULL,NULL,''),('D','',NULL,'3');
    CREATE TABLE g(label TEXT, actual TEXT); INSERT INTO g VALUES('Occupancy Rate','70'),('Occupancy Forecast','80'),('Héllo','5');"
  echo '{"tables":[{"sqlname":"f","file":"f.csv","shape":{"rows":4},"columns":[{"sqlname":"id","name":"id"},{"sqlname":"v","name":"v"},{"sqlname":"v__num","name":"v"},{"sqlname":"w","name":"w"},{"sqlname":"rated_by","name":"rated_by"}]},{"sqlname":"g","file":"g.pdf","shape":{"rows":3},"columns":[{"sqlname":"label","name":"label"},{"sqlname":"actual","name":"Actual"}]}]}' > "$T/e.schema"
  mv1() { jq -n --arg fn "$1" --arg col "$2" '{intent:{slots:{shape:{layout:"metric_value",columns:["Metric","Value"],metrics:[{name:"m",fn:$fn,col:$col,keys:["id"]}]}}},sql:[{table:"f"}]}' > "$T/mv.json"; node "$HERE/ask-shape.js" --build "$T/mv.json" "$T/e.db" "$T/e.schema" 2>/dev/null; }
  ok E5.max jq -e '.shape.rows[0][1]=="A"' <(mv1 argmax v)
  ok E5.min jq -e '.shape.rows[0][1]=="B"' <(mv1 argmin v)
  ok E5.nonull jq -e '.shape.rows[0][1]=="D"' <(mv1 argmin w)
  ok E4.nosub jq -e '.meta.shape_miss==["row m: Value"]' <(mv1 argmax rate)
  dm() { jq -n --arg m "$1" '{intent:{slots:{shape:{layout:"table",key_kind:"file",row_key:"Document",metric:$m,columns:["Document","Actual"]}}},sql:[{table:"g",src:"g.pdf"}]}' > "$T/dm.json"; node "$HERE/ask-shape.js" --build "$T/dm.json" "$T/e.db" "$T/e.schema" 2>/dev/null; }
  ok E1.exact jq -e '.shape.rows==[["g.pdf",70]]' <(dm 'Occupancy Rate')
  ok E1.ambig jq -e '.meta.shape_miss==["row g.pdf: Actual"]' <(dm 'Occupancy')
  ok E2.ascii jq -e '.shape.rows==[["g.pdf",5]]' <(dm 'Héllo')
  ok E2.empty jq -e '.meta.shape_miss==["row g.pdf: Actual"]' <(dm '—')
  # 93 Z.1d (7393): headerless pdf table (c1..cN) -> the row labelled by a metric word, positional numbers
  sqlite3 "$T/p.db" "CREATE TABLE h(c1 TEXT,c2 TEXT,c3 TEXT,c4 TEXT,c5 TEXT,c6 TEXT); INSERT INTO h VALUES('VDD_CORE','SoC core supply','0.76','0.8','0.84','V'),('VDD_SOC','SoC logic','0.873','0.9','0.927','V');
    CREATE TABLE k(c1 TEXT,c2 TEXT,c3 TEXT,c4 TEXT,c5 TEXT,c6 TEXT); INSERT INTO k VALUES('VDD_CORE','a','1','2','3','V'),('VDD_CORE','b','4','5','6','V');"
  echo '{"tables":[{"sqlname":"h","file":"h.pdf","shape":{"rows":2},"columns":[{"sqlname":"c1","name":"c1"},{"sqlname":"c2","name":"c2"},{"sqlname":"c3","name":"c3"},{"sqlname":"c4","name":"c4"},{"sqlname":"c5","name":"c5"},{"sqlname":"c6","name":"c6"}]},{"sqlname":"k","file":"k.pdf","shape":{"rows":2},"columns":[{"sqlname":"c1","name":"c1"},{"sqlname":"c2","name":"c2"},{"sqlname":"c3","name":"c3"},{"sqlname":"c4","name":"c4"},{"sqlname":"c5","name":"c5"},{"sqlname":"c6","name":"c6"}]}]}' > "$T/p.schema"
  jq -n '{intent:{slots:{shape:{layout:"table",key_kind:"file",file_type:"pdf",row_key:"Document",metric:"VDD_CORE recommended operating range",columns:["Document","Min","Typ","Max"]}}},sql:[]}' > "$T/p.json"
  node "$HERE/ask-shape.js" --build "$T/p.json" "$T/p.db" "$T/p.schema" > "$T/p.out" 2>/dev/null
  ok Z7393.pos jq -e '.shape.rows[0]==["h.pdf",0.76,0.8,0.84] and .shape.src[0][1].table=="h" and .shape.src[0][1].col=="c3"' "$T/p.out"
  ok Z7393.ambig jq -e '.shape.rows[1]==["k.pdf",null,null,null] and (.meta.shape_miss|index("row k.pdf: Min"))!=null' "$T/p.out"
  # 99 E.2 (2061): a pdf with no label hit at all (draft schematic, design guide) is dropped -> meta.shape_dropped,
  # no shape_miss; an ambiguous hit (k.pdf) still stays; shape.files (named "only" pdfs) scopes the rows
  sqlite3 "$T/p.db" "CREATE TABLE z(c1 TEXT,c2 TEXT,c3 TEXT,c4 TEXT,c5 TEXT,c6 TEXT); INSERT INTO z VALUES('Rev','A','x','y','z','w');"
  jq '.tables += [{"sqlname":"z","file":"z_sch.pdf","shape":{"rows":1},"columns":[{"sqlname":"c1","name":"c1"},{"sqlname":"c2","name":"c2"},{"sqlname":"c3","name":"c3"},{"sqlname":"c4","name":"c4"},{"sqlname":"c5","name":"c5"},{"sqlname":"c6","name":"c6"}]}]' "$T/p.schema" > "$T/p2.schema"
  node "$HERE/ask-shape.js" --build "$T/p.json" "$T/p.db" "$T/p2.schema" > "$T/p2.out" 2>/dev/null
  ok E2.drop jq -e '(.shape.rows|map(.[0]))==["h.pdf","k.pdf"] and .meta.shape_dropped==["z_sch.pdf"] and ([.meta.shape_miss[]|select(test("z_sch"))]|length)==0' "$T/p2.out"
  jq '.intent.slots.shape.files=["h.pdf"]' "$T/p.json" > "$T/p3.json"
  node "$HERE/ask-shape.js" --build "$T/p3.json" "$T/p.db" "$T/p2.schema" > "$T/p3.out" 2>/dev/null
  ok E2.files jq -e '.shape.rows==[["h.pdf",0.76,0.8,0.84]] and .meta.shape_miss==null' "$T/p3.out"
  jq '.meta={shape_miss:["stale"]}' "$T/p3.json" > "$T/p4.json"
  ok E2.stale jq -e '.meta.shape_miss==null' <(node "$HERE/ask-shape.js" --build "$T/p4.json" "$T/p.db" "$T/p2.schema" 2>/dev/null)
fi
# 99 E.2: unquoted header lists + "only" named pdfs + the "for VDD_CORE" label (2061 tail09/tail10 phrasings)
ok E2.unq jq -e '.columns==["Document","Min","Typ","Max"] and .key_kind=="file" and .file_type=="pdf" and .metric=="VDD_CORE"' <(X 'In ds_xm8000_v1p2.pdf only, find the Recommended Operating Conditions table entry for VDD_CORE. Return exactly one row with Document, Min, Typ, Max, using only the numeric values from that table.')
ok E2.unq2 jq -e '.columns==["Document","Min","Typ","Max"] and .metric=="VDD_CORE recommended operating range"' <(X 'From only these three attached PDFs—a.pdf, b.pdf—return exactly one row per PDF for the VDD_CORE recommended operating range, with columns Document, Min, Typ, Max. Ignore every other attached file.')
ok E3.split jq -e '[.metrics[]|[.name,.fn,.col]]==[["amount_min","min","amount"],["amount_max","max","amount"]]' <(X 'In x.csv: what are the minimum and maximum amount? Put the answer in sheet Answer (columns Metric, Value)')

command -v bin2md >/dev/null 2>&1 || { echo "SKIP S2-S7: bin2md missing"; echo "ask-shape: $pass pass, $fail fail"; [ "$fail" = 0 ]; exit; }
ask() {   # ask NAME CASEDIR QUESTION PLANJSON [env..]
  local n="$1" dir="$2" q="$3" plan="$4"; shift 4
  [ -d "$D/$dir/files" ] || { echo "SKIP $n: $D/$dir missing"; return 1; }
  printf '%s' "$plan" > "$T/$n.plan"
  env "$@" PRG_ASK_PLAN="$T/$n.plan" PRG_ASK_OUT="$T/$n.json" bash "$HERE/prg-ask.sh" "$D/$dir/files" "$q" > /dev/null 2> "$T/$n.err"
}
noagg() { jq -e '[..|strings|select(startswith("agg:"))]|length==0' "$1"; }

# ---- S2 4031-1538: plan names 2 of the 5 PDFs; the shape still has one row per PDF ----
if ask a1538 soc-19-4031.00_task-1538_v1 "$Q1538" '{"terms":["Water"],"tables":[{"table":"c_24_0069_pdf_r1","where":""},{"table":"coa_24_0503_pdf_r1","where":""}]}'; then
  ok S2.headers jq -e '.shape.sheet=="Comparison" and .shape.headers==["Document","Water % w/w"]' "$T/a1538.json"
  ok S2.rows jq -e '.shape.rows==[["C-24-0069.pdf",0.077],["C-24-0070 24-3117.pdf",0.083],["COA 24-0407R (retest).pdf",0.061],["COA_24-0503.pdf",0.073],["COA_24-0505.pdf",0.073]]' "$T/a1538.json"
  ok S2.src jq -e '.shape.src[0][1]=={"file":"C-24-0069.pdf","sheet":null,"table":"c_24_0069_pdf_r1","rowid":4,"col":"conforms","v":"0.077"}' "$T/a1538.json"
  ok S2.nomiss jq -e '.meta.shape_miss == null' "$T/a1538.json"
fi
# ---- S3 4031-1702 ----
if ask a1702 soc-25-4031.00_task-1702_v1 "$Q1702" '{"terms":["Reference transactions"],"tables":[{"table":"annual_report_fy23_pdf_r4","where":""}]}'; then
  ok S3.shape jq -e '.shape.headers==["Document","Reference transactions"] and .shape.rows==[["2022 PLS submitted.pdf",12880],["annual report FY23.pdf",14206],["annual report FY24.pdf",13940],["annualreport_fy21_v2.pdf",9140]]' "$T/a1702.json"
fi
# ---- S4 Metric|Value (S3 cases) -- the precise plans the agent sends; wide-first (C.9) still applies to the evidence ----
MV='.shape.headers==["Metric","Value","Source cells"] and .shape.sheet=="Answer" and .meta.shape_miss==null'
row() { printf '(.shape.rows[]|select(.[0]=="%s")) as $r | ($r[1]==%s) and ($r[2]|test("%s"))' "$1" "$2" "$3"; }
if ask s19573 soc-13-2099.01_task-19573_cv-b211f656 "$Q19573" '{"terms":["FL","Hotel"],"tables":[{"table":"ma_427_facility_scores_us_2024q3_delivery_csv","where":"t.state='"'"'FL'"'"' AND t.facility_type='"'"'Hotel'"'"'","cols":["facility_id","score_composite"],"agg":"COUNT(*) AS n, SUM(t.score_composite) AS sum_score_composite"}]}'; then
  ok S4.19573.hdr jq -e "$MV" "$T/s19573.json"
  ok S4.19573.count jq -e "$(row facility_count 251 'MA_427_facility_scores_US_2024Q3_delivery\\.csv')" "$T/s19573.json"
  ok S4.19573.sum jq -e "$(row score_composite_total 12559 'MA_427')" "$T/s19573.json"
  ok S4.19573.max jq -e "$(row max_composite_facility '"F4175378"' 'MA_427_facility_scores_US_2024Q3_delivery\\.csv.*\\brow\\s*75379$')" "$T/s19573.json"
  ok S4.19573.noagg noagg "$T/s19573.json"
fi
# 7371: the plan's WHERE lacks the p_avg_mw <= 0 clause -- the metric's own condition is applied
if ask s7371 soc-15-2021.00_task-7371_v2 "$Q7371" '{"terms":["WTG-12"],"tables":[{"table":"hrw_10min_202408_csv","where":"t.asset_id='"'"'WTG-12'"'"'","cols":["ts_local","p_avg_mw"],"agg":"COUNT(*) AS n"}]}'; then
  ok S4.7371.hdr jq -e "$MV" "$T/s7371.json"
  ok S4.7371.count jq -e "$(row zero_p_avg_mw_intervals 2428 'HRW_10min_202408\\.csv')" "$T/s7371.json"
  ok S4.7371.first jq -e "$(row outage_start_ts '"2024-08-03 07:20:00"' 'HRW_10min_202408\\.csv.*\\brow\\s*3997$')" "$T/s7371.json"
  ok S4.7371.noagg noagg "$T/s7371.json"
fi
if ask s7380 soc-15-2031.00_task-7380_v2 "$Q7380" '{"terms":["1050","W44"],"tables":[{"table":"backtest_detail_csv","where":"CAST(t.facility_id AS TEXT)='"'"'1050'"'"' AND t.week='"'"'W44'"'"'","cols":["store_id","day","act_cases","delta"],"agg":"COUNT(*) AS n, SUM(t.act_cases) AS act, SUM(t.delta) AS d"}]}'; then
  ok S4.7380.hdr jq -e "$MV" "$T/s7380.json"
  ok S4.7380.rows jq -e '[.shape.rows[]|.[0:2]]==[["row_count",1830],["act_cases_total",1873991],["delta_total",-14987],["max_act_cases_store","04736"]]' "$T/s7380.json"
  ok S4.7380.cite jq -e "$(row max_act_cases_store '"04736"' 'backtest_detail\\.csv.*\\brow\\s*61038$')" "$T/s7380.json"
  ok S4.7380.noagg noagg "$T/s7380.json"
  ok S4.agg.label jq -e 'any(.cells[]; .src=="backtest_detail_csv" and .col=="n" and .v=="1830")' "$T/s7380.json"
fi
# ---- S4b 86 C 9072: one row per PACE pdf, the OCCUPANCY % row's actual/last_year/budget (not the "VAR %" header) ----
if ask a9072 soc-11-9072.00_task-21415_cv-be521f30 "$Q9072" '{"terms":["OCCUPANCY"],"tables":[{"table":"pace_summary_pinecrest_bay_10_03_24_pdf","where":""},{"table":"pace_summary_pinecrest_bay_11_04_24_pdf","where":""}]}'; then
  ok S4b.9072.rows jq -e '.shape.headers==["Document","Actual","Last year","Budget"] and .shape.rows==[["PACE Summary - Pinecrest Bay - 10.03.24.pdf",72.4,68.5,76.3],["PACE Summary - Pinecrest Bay - 11.04.24 (1).pdf",60.8,63.5,59.4],["PACE Summary - Pinecrest Bay - 11.04.24.pdf",60.8,63.5,59.4]]' "$T/a9072.json"
  ok S4b.9072.src jq -e '.shape.src[0][1]|.rowid==1 and .col=="actual" and .table=="pace_summary_pinecrest_bay_10_03_24_pdf"' "$T/a9072.json"
  ok S4b.9072.novar jq -e '[.shape.rows[][]|select(.=="VAR %")]|length==0' "$T/a9072.json"
fi
# ---- S4c 86 C 21830: "which seller" -> seller_id (SLR-296483), not the max gmv_90d value ----
if ask s21830 soc-15-2051.00_task-21830_v2 "$Q21830" '{"terms":["DE","Growing"],"tables":[{"table":"seller_pulse_frame_2024q4_csv","where":"TRIM(UPPER(t.country))='"'"'DE'"'"' AND TRIM(UPPER(t.segment))='"'"'GROWING'"'"'","cols":["seller_id","gmv_90d"],"agg":"COUNT(*) AS n, SUM(t.gmv_90d) AS s"}]}'; then
  ok S4c.21830.hdr jq -e "$MV" "$T/s21830.json"
  ok S4c.21830.count jq -e "$(row seller_count 1929 'seller_pulse_frame_2024Q4\\.csv')" "$T/s21830.json"
  ok S4c.21830.sum jq -e "$(row gmv_90d_total 104977484 'seller_pulse')" "$T/s21830.json"
  ok S4c.21830.max jq -e "$(row max_gmv_seller '"SLR-296483"' 'seller_pulse_frame_2024Q4\\.csv.*\\brow\\s*96485$')" "$T/s21830.json"
fi
# ---- S5 additive: no stated spec -> answer has no shape; PRG_ASK_SHAPE=0 opt-out ----
if ask n7371 soc-15-2021.00_task-7371_v2 'How many WTG-12 intervals have p_avg_mw <= 0?' '{"terms":["WTG-12"],"tables":[{"table":"hrw_10min_202408_csv","where":"t.asset_id='"'"'WTG-12'"'"'","agg":"COUNT(*) AS n"}]}'; then
  ok S5.noshape jq -e 'has("shape")|not' "$T/n7371.json"
  ok S5.nomiss jq -e '.meta.shape_miss==null and (.intent.slots.shape=={})' "$T/n7371.json"
fi
if ask o1702 soc-25-4031.00_task-1702_v1 "$Q1702" '{"terms":["Reference transactions"],"tables":[{"table":"annual_report_fy23_pdf_r4","where":""}]}' PRG_ASK_SHAPE=0; then
  ok S5.optout jq -e '(has("shape")|not) and .intent.slots.shape=={}' "$T/o1702.json"
fi
# ---- S6 check: an asked column no table has -> shape_miss + one stderr line; synthetic CIH-04-style table build ----
QM='Build one sheet comparing documents. Sheet name "Comparison": one row per document, column "Document" = the PDF file name, then columns "Zorblax quotient".'
if ask m1702 soc-25-4031.00_task-1702_v1 "$QM" '{"terms":["Reference transactions"],"tables":[{"table":"annual_report_fy23_pdf_r4","where":""}]}'; then
  ok S6.miss jq -e '(.meta.shape_miss|length)==4 and all(.meta.shape_miss[]; test("Zorblax quotient"))' "$T/m1702.json"
  ok S6.stderr [ "$(grep -c '^prg-ask shape: missing' "$T/m1702.err")" = 1 ]
fi
jq -n --argjson sh "$(X "$QCIH04")" '{intent:{slots:{shape:$sh}}, sql:[], cells:[
   {q:0,r:1,c:1,v:"claim_id",col:"claim_id"},{q:0,r:1,c:2,v:"status",col:"status"},{q:0,r:1,c:3,v:"amount",col:"amount"},
   {q:0,r:2,c:1,v:"C001",col:"claim_id",file:"c.xlsx",a:"A2"},{q:0,r:2,c:2,v:"Open",col:"status"},{q:0,r:2,c:3,v:"10",col:"amount"},
   {q:0,r:3,c:1,v:"C009",col:"claim_id"},{q:0,r:3,c:2,v:"Shut",col:"status"},{q:0,r:3,c:3,v:"9",col:"amount"}]}' > "$T/syn.json"
echo '{"tables":[]}' > "$T/syn.schema"
node "$HERE/ask-shape.js" --build "$T/syn.json" /dev/null "$T/syn.schema" > "$T/syn.out" 2> "$T/syn.err"
ok S6.table.rows jq -e '.shape.headers==["Claim ID","Status","Amount"] and .shape.rows==[["C001","Open",10]]' "$T/syn.out"
ok S6.table.miss jq -e '.meta.shape_miss==["row C002","row C003","row C004","row C005","row C006"]' "$T/syn.out"
# 87 C.3: source ids in another case still match the asked ids; the written cell keeps the SOURCE casing
jq '.cells += [{q:0,r:4,c:1,v:"c002 ",col:"claim_id"},{q:0,r:4,c:2,v:"Open",col:"status"},{q:0,r:4,c:3,v:"4",col:"amount"}]' "$T/syn.json" > "$T/syn2.json"
node "$HERE/ask-shape.js" --build "$T/syn2.json" /dev/null "$T/syn.schema" > "$T/syn2.out" 2>/dev/null
ok C3.case jq -e '.shape.rows==[["C001","Open",10],["c002","Open",4]] and .meta.shape_miss==["row C003","row C004","row C005","row C006"]' "$T/syn2.out"
# ---- S7 L.6 bad plan message ----
echo '{"tables":[{"name":"x"}]}' > "$T/bad.plan"
PRG_ASK_PLAN="$T/bad.plan" bash "$HERE/prg-ask.sh" "$D/soc-15-2021.00_task-7371_v2/files" "q" > /dev/null 2> "$T/bad.err"; RC=$?
ok S7.rc [ "$RC" = 2 ]
ok S7.msg grep -q 'tables = non-empty array of {table: .*where: .*example: {"terms":\["WTG-12"\],"tables":\[{"table":"hrw_10min_202408_csv"' "$T/bad.err"
sed -n 's/.*example: //p' "$T/bad.err" > "$T/ex.plan"
ok S7.example jq -e '(.tables|length)>0 and all(.tables[]; (.table|type)=="string")' "$T/ex.plan"
rm -rf "$HOME/.copilot/session-state/$COPILOT_AGENT_SESSION_ID"
echo "ask-shape: $pass pass, $fail fail"; [ "$fail" = 0 ]

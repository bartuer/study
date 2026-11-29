# plan 84 A.1: builds fixtures/f84.xlsx (committed; rerun only to change it).
#   python f84.mk.py  (needs openpyxl) -> soffice recalc (cached v) -> T!D2:D4 rewritten as ONE shared
#   formula (host D2 + 2 bodiless children; soffice never writes t="shared").
# Contents: same-sheet B*C (shared fill-down), SUM total row, cross-sheet S!D5, structured
# Sales[[#This Row],..], table Sales, defined name Rate -> S!$G$1, and T!A4 = text "=fig" (NOT a formula).
import openpyxl, subprocess, tempfile, zipfile, os, sys
from openpyxl.worksheet.table import Table
from openpyxl.workbook.defined_name import DefinedName
out = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(__file__), "f84.xlsx"))
wb = openpyxl.Workbook(); t = wb.active; t.title = "T"
t.append(["item", "qty", "px", "amt"])
for i, (n, q, p) in enumerate([("apple", 2, 3), ("pear", 4, 5), ("XX", 6, 7)], start=2):
    t.append([n, q, p, f"=B{i}*C{i}"])
t["A4"] = "=fig"; t["A4"].data_type = "s"
t["A5"] = "Total"; t["D5"] = "=SUM(D2:D4)"
t["F1"] = "ref"; t["F2"] = "=S!D5"; t["F3"] = "=SUM(Sales[amt])*Rate"
s = wb.create_sheet("S"); s.append(["item", "qty", "px", "amt"])
for i, (n, q, p) in enumerate([("kiwi", 1, 10), ("plum", 2, 20)], start=2):
    s.append([n, q, p, "=Sales[[#This Row],[qty]]*Sales[[#This Row],[px]]"])
s.add_table(Table(displayName="Sales", ref="A1:D3"))
s["C5"] = "sum"; s["D5"] = "=SUM(D2:D3)"; s["F1"] = "rate"; s["G1"] = 0.5
wb.defined_names["Rate"] = DefinedName("Rate", attr_text="S!$G$1")
d = tempfile.mkdtemp(); wb.save(f"{d}/src.xlsx")
subprocess.run(["soffice", "--headless", "--calc", "--convert-to", "xlsx:Calc MS Excel 2007 XML", "--outdir", f"{d}/o", f"{d}/src.xlsx"], check=True, capture_output=True)
z = zipfile.ZipFile(f"{d}/o/src.xlsx"); w = zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED)
for i in z.infolist():
    b = z.read(i.filename)
    if i.filename == "xl/worksheets/sheet1.xml":
        x = b.decode()
        x = x.replace('<f aca="false">B2*C2</f>', '<f t="shared" ref="D2:D4" si="0">B2*C2</f>')
        x = x.replace('<f aca="false">B3*C3</f>', '<f t="shared" si="0"/>').replace('<f aca="false">B4*C4</f>', '<f t="shared" si="0"/>')
        assert x.count('si="0"') == 3, "soffice output changed; shared-formula rewrite missed"
        b = x.encode()
    w.writestr(i, b)
w.close(); print(out)

#!/usr/bin/env python3
"""109 E.6: per final.xlsx, is there a visible build (not "dump, then stop")?
visible build = a visible sheet that is new vs the input workbook(s), or a visible input sheet with
new/changed cells.  hidden sheets and ctxcore_work/ctxcore_log (staging) never count; a visible build only on the
visible "ctxcore" sheet is labelled build-on-ctxcore-sheet.
usage: e6-visible.py INPUT_DIR FINAL.xlsx  -> one TSV line: new_vis_sheets changed_cells new_formulas build"""
import sys, glob, os, openpyxl
def cells(ws):
    return {(c.coordinate): c.value for row in ws.iter_rows() for c in row if c.value is not None}
inp = {}
for f in glob.glob(os.path.join(sys.argv[1], '*.xlsx')):
    wb = openpyxl.load_workbook(f, data_only=False)
    for ws in wb.worksheets: inp[ws.title] = cells(ws)
wb = openpyxl.load_workbook(sys.argv[2], data_only=False)
new_sh, chg, fml = [], 0, 0
for ws in wb.worksheets:
    if ws.sheet_state != 'visible' or ws.title.lower() in ('ctxcore_work', 'ctxcore_log'): continue
    cur = cells(ws); old = inp.get(ws.title)
    if old is None: new_sh.append(ws.title)
    d = {k: v for k, v in cur.items() if old is None or old.get(k) != v}
    chg += len(d); fml += sum(1 for v in d.values() if isinstance(v, str) and v.startswith('='))
vis = 'DUMP-STOP' if chg == 0 else ('build-on-ctxcore-sheet' if new_sh and all(n.lower().startswith('ctxcore') for n in new_sh) else 'build')
print('\t'.join([','.join(new_sh) or '-', str(chg), str(fml), vis]))

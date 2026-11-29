#!/usr/bin/env python3
"""officejs-check.py GOLD.json [--workbook NAME.xlsx] [--sheet ctxcore] -- plan 73 G.2.

Prints ONE CopilotDatasets `officejs_check` string (an Office.js program body,
run as `new Function('Excel', body)` like ctxcore-excel-mock.js) that reads sheet
ctxcore's used range and returns {passed, correct[], incorrect[]}.  One check per
gold addr {file,sheet,a[,f]} (file:line addrs are not cell facts and are skipped):
  correct  iff some cell is a live link ='sheet'!a (only when file == --workbook)
           OR a source cell contains "file!sheet!a" or (with f) "a =f".
Model-free; used by Phase E emit.sh, graded headless by ssg plan 268.
"""
import argparse, json, sys

BODY = r"""return await Excel.run(async (context) => {
  const GOLD = %s, WB = %s, SHEET = %s;
  const ws = context.workbook.worksheets.getItemOrNullObject(SHEET);
  await context.sync();
  if (ws.isNullObject) return { passed: false, correct: [], incorrect: GOLD.map((g) => g.id + ': no sheet ' + SHEET) };
  const rg = ws.getUsedRange(); rg.load('formulas'); await context.sync();
  const cells = [].concat(...(rg.formulas || [])).map((v) => String(v == null ? '' : v).replace(/^'/, ''));
  const norm = (s) => s.replace(/\$/g, '').replace(/^='?(.*?)'?!/, (m, n) => "='" + n.replace(/''/g, "'") + "'!");
  const links = new Set(cells.filter((v) => v.startsWith('=')).map(norm));
  const text = cells.join('\n');
  const correct = [], incorrect = [];
  for (const g of GOLD) {
    const link = WB && g.file === WB && links.has("='" + g.sheet + "'!" + g.a);
    const src = text.includes(g.file + '!' + g.sheet + '!' + g.a) || (g.f && text.includes(g.a + ' =' + g.f));
    (link || src ? correct : incorrect).push(g.id + ' ' + g.file + '!' + g.sheet + '!' + g.a + (g.f ? ' =' + g.f : ''));
  }
  return { passed: GOLD.length > 0 && incorrect.length === 0, correct, incorrect };
});"""


def gold_addrs(gold):
    out, seen = [], set()
    for fact in gold:
        for x in fact.get("addr") or []:
            if not (x.get("file") and x.get("sheet") and x.get("a")):
                continue
            k = (x["file"], x["sheet"], x["a"])
            if k in seen:
                continue
            seen.add(k)
            g = {"id": fact.get("fid", "?"), "file": x["file"], "sheet": x["sheet"], "a": x["a"]}
            if x.get("f"):
                g["f"] = x["f"]
            out.append(g)
    return out


def build(gold, workbook=None, sheet="ctxcore"):
    return BODY % (json.dumps(gold_addrs(gold), ensure_ascii=False), json.dumps(workbook), json.dumps(sheet))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("gold")
    p.add_argument("--workbook")
    p.add_argument("--sheet", default="ctxcore")
    a = p.parse_args()
    sys.stdout.write(build(json.load(open(a.gold, encoding="utf-8")), a.workbook, a.sheet))
    return 0


if __name__ == "__main__":
    sys.exit(main())

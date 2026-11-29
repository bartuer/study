#!/usr/bin/env python3
"""score.py DIR -- plan 82 D.1 scoreboard over askbench-eval/stream82.debug (model-free).

DIR/<arm>.r<N>/<case>/ is one leg, collected by cihc/debug-collect.py --iter-prefix stream82. --all:
  row.json   the ledger row (z-bench.py --set writes .s82 = the rows measure taken on the FULL final.xlsx)
  traces/*/aserver/*/events.jsonl, prg/ (officejs/w-NNN.js, ask/*/answer*.json), final.xlsx (<= 2M), SKIPPED
Per leg:
  limit_hits    tool results (bash/office, never the skill text) that hit an OA hard limit:
                100k script cap, 20MB body (PAYLOAD_TOO_LARGE), 60s runOfficeJs timeout; + any script > 100k chars
  scripts       Office.js scripts run (pane tools + prg/**/w-*.js); max_chars = the largest of them
  big90         scripts over 90k chars (the stream page budget)
  stream        ctxcore-stream.sh calls; answer_max = largest answer*.json under prg/ (G2: <= 2MB)
  rows_written  gold SQL rows (cases.jsonl .sql over the case db) found as rows of a NEW or CHANGED sheet row
                in final.xlsx: >= 80% of the row's non-empty values, normalized (update mode: + the last
                column, the new value).  rows_total = cases.jsonl .rows_total.
Exit 1 when any onx leg has limit_hits > 0 or rows_written != rows_total (the 82 D :test_tool:).

Library use (z-bench.py --set): rows_measure(case, final_xlsx, input_xlsx) -> {rows_written, rows_total, ...}.
"""
import json, math, os, re, subprocess, sys
from collections import defaultdict
from datetime import date, datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
CASES = HERE / "cases.jsonl"
W = Path(os.environ.get("STREAM82_DIR", "/tmp/stream82"))
LIMIT_RE = re.compile(r"exceeds 100k character limit|PAYLOAD_TOO_LARGE|request entity too large|"
                      r"PayloadTooLargeError|entity\.too\.large|Request timed out \(60s\)")
CAP, PAGE = 100_000, 90_000


def load_cases():
    return {c["id"]: c for c in map(json.loads, open(CASES)) if c.get("id")}


def case_db(c):
    """check.sh layout: $STREAM82_DIR/<id>/case.prg.db (built on demand, like check.sh)."""
    d = W / c["id"]; db = d / "case.prg.db"
    if not db.is_file():
        d.mkdir(parents=True, exist_ok=True)
        src = Path(c.get("xlsx") or c["csv"])
        subprocess.run(["cp", str(src), str(d)], check=True)
        subprocess.run(["bin2md", "--corpus", str(d)], capture_output=True, check=False)
    return db


def gold_rows(c):
    out = subprocess.run(["bin2md", "--query", str(case_db(c)), c["sql"]],
                         capture_output=True, text=True, check=True).stdout
    head, rows = {}, defaultdict(dict)
    for line in out.splitlines():
        try:
            j = json.loads(line)
        except ValueError:
            continue
        if j.get("r") == 1:
            head[j["c"]] = j.get("v")
        elif "r" in j:
            rows[j["r"]][j["c"]] = j.get("v")
    cols = [k for k in sorted(head) if head[k] != "_k"]
    return [[rows[r].get(k) for k in cols] for r in sorted(rows)], [head[k] for k in cols]


DT_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})[ T](\d{2}:\d{2}(:\d{2})?)")


def norm(v):
    """Comparable token (None = empty).  Numbers rounded to 2 dp; midnight datetimes -> date."""
    if v is None:
        return None
    if isinstance(v, datetime):
        return v.date().isoformat() if v.time() == datetime.min.time() else v.strftime("%Y-%m-%d %H:%M")
    if isinstance(v, date):
        return v.isoformat()
    if isinstance(v, bool):
        return str(v).lower()
    if isinstance(v, (int, float)):
        f = float(v)
    else:
        s = str(v).strip()
        if not s:
            return None
        m = DT_RE.match(s)
        if m:
            t = m.group(2)[:5]
            return m.group(1) if t == "00:00" else f"{m.group(1)} {t}"
        try:
            f = float(s.replace(",", "").replace("$", ""))
        except ValueError:
            return s.lower()
    if math.isnan(f) or math.isinf(f):
        return None
    f = round(f, 2)
    return str(int(f)) if f == int(f) else f"{f:.2f}"


def grid(xlsx):
    import openpyxl
    wb = openpyxl.load_workbook(xlsx, read_only=True, data_only=True)
    out = {ws.title: [tuple(norm(v) for v in r) for r in ws.iter_rows(values_only=True)] for ws in wb.worksheets}
    wb.close()
    return out


def new_rows(final, before):
    """Rows of the final workbook that the agent wrote: every row of a new sheet, else rows that differ."""
    out = []
    for name, rows in final.items():
        old = before.get(name)
        for i, r in enumerate(rows):
            vals = {v for v in r if v is not None}
            if not vals:
                continue
            if old is None or i >= len(old) or tuple(x for x in r if x is not None) != tuple(x for x in old[i] if x is not None):
                out.append((name, vals))
    return out


def _num(v):
    try:
        float(v); return True
    except (TypeError, ValueError):
        return False


def pivot_cells(final, before):
    """82/D: a schedule written as a pivot (labels down, periods across) holds a gold
    (k1, k2, value) row as one cell -> {value: [(row labels left of it | col headers above it)]}
    over the sheets the agent wrote or changed."""
    idx = defaultdict(list)
    for name, rows in final.items():
        if before.get(name) == rows:
            continue
        heads = defaultdict(set)
        for r in rows:
            left = set()
            for ci, v in enumerate(r):
                if v is None:
                    continue
                if _num(v):
                    idx[v].append(left | heads[ci])
                    d = _serial_date(v)
                    if d:  # a date header stored as an Excel serial (43496 = 2019-01-31) is also a label
                        heads[ci].add(d)
                else:
                    left.add(v); heads[ci].add(v)
    return idx


def _serial_date(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    if f != int(f) or not 20000 <= f <= 80000:
        return None
    import datetime
    return (datetime.date(1899, 12, 30) + datetime.timedelta(days=int(f))).isoformat()


def rows_measure(c, final_xlsx, input_xlsx=None):
    gold, cols = gold_rows(c)
    m = {"rows_total": c["rows_total"], "gold_rows": len(gold), "rows_written": 0, "sheets": {}}
    if not final_xlsx or not Path(final_xlsx).is_file():
        m["why"] = "no final.xlsx"
        return m
    fg, bg = grid(final_xlsx), (grid(input_xlsx) if input_xlsx else {})
    rows = new_rows(fg, bg)
    piv = None
    post = defaultdict(list)
    for i, (_, vals) in enumerate(rows):
        for v in vals:
            post[v].append(i)
    used, hit, per = set(), 0, defaultdict(int)
    upd = c.get("mode") == "update"
    for g in gold:
        gv = [norm(v) for v in g]
        want = {v for v in gv if v is not None}
        if not want:
            continue
        need = math.ceil(0.8 * len(want))
        cand = set()
        for v in sorted((v for v in want if v in post), key=lambda v: len(post[v]))[:2]:
            cand.update(post[v])
        for i in sorted(cand):
            if i in used:
                continue
            vals = rows[i][1]
            if len(want & vals) >= need and (not upd or gv[-1] is None or gv[-1] in vals):
                used.add(i); hit += 1; per[rows[i][0]] += 1
                break
        else:
            # pivot form: the value cell's row labels + col headers cover every gold key
            keys = {v for v in gv[:-1] if v is not None}
            if c.get("mode") != "update" and gv[-1] is not None and _num(gv[-1]) and keys:
                if piv is None:
                    piv = pivot_cells(fg, bg)
                f = float(gv[-1])  # +-0.01: a half-cent sum rounds either way (3.825)
                near = {gv[-1]} | {norm(f + d) for d in (-0.01, 0.01)}
                if any(keys <= lab for v in near for lab in piv.get(v, ())):
                    hit += 1; per["pivot"] += 1
    m["rows_written"] = hit
    m["sheets"] = dict(per)
    m["new_rows"] = len(rows)
    return m


def tool_results(leg):
    """(toolName, command/args text, result text) for every tool call in the leg's aserver events."""
    for ev in sorted(leg.glob("traces/*/aserver/*/events.jsonl")):
        start = {}
        for line in open(ev, errors="replace"):
            try:
                j = json.loads(line)
            except ValueError:
                continue
            d = j.get("data") or {}
            if j.get("type") == "tool.execution_start":
                start[d.get("toolCallId")] = (d.get("toolName"), json.dumps(d.get("arguments") or {}))
            elif j.get("type") == "tool.execution_complete":
                name, args = start.get(d.get("toolCallId"), (None, ""))
                yield name, args, json.dumps(d.get("result") or {})


def leg_stats(leg):
    s = {"limit_hits": 0, "limits": [], "scripts": 0, "max_chars": 0, "big90": 0, "stream": 0,
         "stream_rows": None, "answer_max": 0}
    sizes = []
    for name, args, res in tool_results(leg):
        if name == "skill":
            continue
        for m in LIMIT_RE.findall(res):
            s["limit_hits"] += 1; s["limits"].append(m)
        if "ctxcore-stream.sh" in args:
            s["stream"] += 1
            for m in re.finditer(r'\\?"rows_written\\?":(\d+)', res):
                s["stream_rows"] = (s["stream_rows"] or 0) + int(m.group(1))
            sizes += [int(x) for x in re.findall(r'\\?"max_chars\\?":(\d+)', res)]
        sizes += [int(x) for x in re.findall(r"script exceeds 100k character limit \((\d+)", res)]
    for resp in leg.glob("*.response.json"):
        tools = (json.loads(resp.read_text(errors="replace")).get("oagentChat") or {}).get("tools") or []
        sizes += [len(t.get("script") or "") for t in tools if t.get("script")]
        s["scripts"] += len(tools)
    js = [f.stat().st_size for f in leg.glob("prg/**/*.js")]
    s["scripts"] += len(js); sizes += js
    s["max_chars"] = max(sizes, default=0)
    s["big90"] = sum(x > PAGE for x in sizes)
    over = sum(x > CAP for x in sizes)
    if over:
        s["limit_hits"] += over; s["limits"].append(f"{over} script(s) > 100k")
    ans = [f.stat().st_size for f in leg.glob("prg/**/answer*.json")]
    sk = leg / "SKIPPED"
    if sk.exists():
        ans += [int(m.group(2)) for m in re.finditer(r"(answer[^ ]*\.json) (\d+)B", sk.read_text())]
    s["answer_max"] = max(ans, default=0)
    return s


def main():
    if len(sys.argv) != 2 or sys.argv[1] in ("-h", "--help"):
        sys.exit(__doc__)
    root, cases = Path(sys.argv[1]), load_cases()
    legs = sorted(p.parent for p in root.glob("*/*/row.json"))
    if not legs:
        sys.exit(f"score.py: no <iter>/<case>/row.json under {root}")
    hdr = ("iter", "case", "verdict", "limit_hits", "scripts", "max_chars", "big90", "stream",
           "answer_max", "rows_written", "rows_total", "ok")
    print("\t".join(hdr))
    bad, tot = [], defaultdict(lambda: [0, 0, 0])
    for leg in legs:
        row = json.loads((leg / "row.json").read_text())
        cid = row["case"].split("/")[-1]; c = cases.get(cid)
        if not c:
            continue
        s = leg_stats(leg)
        m = row.get("s82") or {}
        fx = leg / "final.xlsx"
        if not fx.exists():  # debug-collect SKIPs > 128MB; regrade from the run's own copy when it is on this box
            run = Path(str(row.get("run") or "").rsplit("@", 1)[0])
            fx = run if run.suffix == ".xlsx" and run.is_file() else None
        if fx:
            m = rows_measure(c, fx, c.get("xlsx"))
        rw = m.get("rows_written", 0)
        arm = row["iter"].split(".")[-2]
        if c.get("stream"):
            ok = s["limit_hits"] == 0 and rw == c["rows_total"]
        else:  # control: no stream call, aggregate rows written
            ok = s["limit_hits"] == 0 and s["stream"] == 0 and rw == c["rows_total"]
        print("\t".join(str(x) for x in (row["iter"], cid, row.get("verdict"), s["limit_hits"], s["scripts"],
                                          s["max_chars"], s["big90"], s["stream"], s["answer_max"], rw,
                                          c["rows_total"], "ok" if ok else "FAIL")))
        t = tot[arm]; t[0] += 1; t[1] += ok; t[2] += s["limit_hits"]
        if arm == "onx" and (s["limit_hits"] > 0 or rw != c["rows_total"]):
            bad.append(f"{row['iter']}/{cid}: limit_hits={s['limit_hits']} rows_written={rw}/{c['rows_total']}")
    print()
    for arm, (n, ok, lh) in sorted(tot.items()):
        print(f"arm {arm}: legs={n} ok={ok} limit_hits={lh}")
    if bad:
        print("onx FAIL:\n  " + "\n  ".join(bad))
        sys.exit(1)
    print("onx: limit_hits=0 and rows_written==rows_total on every leg")


if __name__ == "__main__":
    main()

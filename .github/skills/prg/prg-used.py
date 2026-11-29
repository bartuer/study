#!/usr/bin/env python3
"""prg-used.py -- did the model call prg-ask?  One TSV row per case of a pair dir.  NO LLM.

Plan 95 A.2 (promoted from /tmp/prgcount.py): p54-finbench-169 on h4.93z8 was bigtable=1 yet the
model never ran prg-ask (skill ctxcore -> find -> excel_interact_document reads/writes, FAIL).
This counts, per case trace, the tool calls (`tool.execution_start` events) and the ones whose
bash command contains `prg-ask`.

Input: one or more pair dirs (pair_<tag>_<ts>/ ; a tag is sharded over several boxes, so pass
every shard's dir) -- or any dir with **/aserver/<uuid>/events.jsonl under it.
Output (stdout, TSV, header first):  case  n_prg  n_calls
  case = the trace key  S4__p54-finbench-169-9b88fdc7  ->  S4/p54-finbench-169 (the ledger's case id)
  two traces of one case (retries) are summed.

  --ledger   also print, after the TSV, the matching askbench-eval ledger rows of the pair tag
             (/workspace/askbench-eval/h4.<tag>.onx.r*/shard.*/ledger.jsonl, last row per case) as
             JSONL with prg_used (n_prg>0) and calls (n_calls of the trace) set.  Read-only: the
             ledger writer is ssg_agent pair_bench.py (plan 273); this is the join, not a rewrite.

Exit: 0 ok, 2 no events.jsonl found.
Usage: prg-used.py PAIR_DIR [PAIR_DIR...] [--ledger]
"""
from __future__ import annotations

import glob
import json
import re
import sys
from pathlib import Path

LEDGERS = "/workspace/askbench-eval/h4.{tag}.onx.r*/shard.*/ledger.jsonl"


def case_of(ev: str) -> str:
    key = ev.split("/aserver/")[0].rstrip("/").split("/")[-1]
    if key == "traces":  # h4.debug layout: <case>/traces/aserver/<uuid>/events.jsonl
        key = ev.split("/traces/")[0].rstrip("/").split("/")[-1]
    key = re.sub(r"-[0-9a-f]{8}$", "", key)
    return key.replace("__", "/")


def count(ev: str) -> tuple[int, int]:
    n = t = 0
    with open(ev, errors="replace") as fh:
        for line in fh:
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if e.get("type") != "tool.execution_start":
                continue
            t += 1
            a = (e.get("data") or {}).get("arguments") or {}
            cmd = a.get("command") if isinstance(a, dict) else None
            if isinstance(cmd, str) and "prg-ask" in cmd:
                n += 1
    return n, t


def used(dirs: list[str]) -> dict[str, list[int]]:
    out: dict[str, list[int]] = {}
    for root in dirs:
        for ev in sorted(glob.glob(f"{root}/**/aserver/*/events.jsonl", recursive=True)):
            n, t = count(ev)
            row = out.setdefault(case_of(ev), [0, 0])
            row[0] += n
            row[1] += t
    return out


def tag_of(d: str) -> str | None:
    m = re.search(r"pair_([^_/]+)_", str(Path(d).resolve()))
    return m.group(1) if m else None


def ledger_rows(tag: str) -> dict[str, dict]:
    rows: dict[str, dict] = {}
    for f in sorted(glob.glob(LEDGERS.format(tag=tag))):
        for line in open(f, errors="replace"):
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if isinstance(r, dict) and r.get("case"):
                rows[r["case"]] = r  # last row per case wins
    return rows


def main(argv: list[str]) -> int:
    want_ledger = "--ledger" in argv
    dirs = [a for a in argv if a != "--ledger"]
    if not dirs or any(a in ("-h", "--help") for a in dirs):
        print(__doc__.strip().splitlines()[-1], file=sys.stderr)
        return 2
    res = used(dirs)
    if not res:
        print(f"prg-used: no **/aserver/*/events.jsonl under {' '.join(dirs)}", file=sys.stderr)
        return 2
    print("case\tn_prg\tn_calls")
    for case in sorted(res):
        print(f"{case}\t{res[case][0]}\t{res[case][1]}")
    if want_ledger:
        tags = sorted({t for t in map(tag_of, dirs) if t})
        for tag in tags:
            for case, r in sorted(ledger_rows(tag).items()):
                if case in res:
                    print(json.dumps({**r, "prg_used": res[case][0] > 0, "calls": res[case][1], "calls_ledger": r.get("calls")}))
    n0 = sum(1 for v in res.values() if v[0] == 0)
    print(f"prg-used: {len(res)} cases, {n0} with n_prg=0", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

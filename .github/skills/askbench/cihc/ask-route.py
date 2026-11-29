#!/usr/bin/env python3
"""plan 109 E.3: ask route (ASK|MIXED|DIRECT -> mode answer|read), decided from Q + file list before any SQL.
The rule lives in ONE place: prg/jq/ask-mode.jq (used by prg-ask.sh under CTXCORE_ASK_MODE=auto).
usage: ask-route.py --check S5.shape.tsv CASES_DIR   |  ask-route.py "Q" file1 [file2 ...]"""
import json, sys, pathlib, subprocess
JQ = pathlib.Path(__file__).resolve().parents[2] / "prg" / "jq" / "ask-mode.jq"
def route(q, files):
    out = subprocess.run(["jq", "-nc", "--arg", "q", q or "", "--argjson", "files", json.dumps(files), "-f", str(JQ)],
                         capture_output=True, text=True, check=True).stdout
    return json.loads(out)["route"]
if __name__ == "__main__":
    if sys.argv[1] == "--check":
        lab = {l.split("\t")[0]: l.split("\t")[5] for l in open(sys.argv[2]).read().splitlines()[1:]}
        ok = 0
        for d in sorted(pathlib.Path(sys.argv[3]).iterdir()):
            c = json.load(open(d / "case.json")); cid = d.name[:4]
            r = route(c.get("query") or c.get("prompt"), c["files"]); ok += r == lab[cid]
            print(cid, lab[cid], r, "" if r == lab[cid] else "MISS")
        print(f"agree {ok}/{len(lab)}")
    else:
        print(route(sys.argv[1], sys.argv[2:]))

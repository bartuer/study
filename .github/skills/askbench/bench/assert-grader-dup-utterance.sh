#!/usr/bin/env bash
# plan 70 G-seed-2 (t22878v2): c1 and c2 were the SAME utterance ("werner 4471902 - pull
# every tab ...") graded against two different golds (j1 = 100824 csv / dnfb_10_08,
# j2 = 100324 csv / dnfb_10_03) -> each answer was "wrong" for the other's snapshot.
# NEW: ask_pick.pick_challenge folds same-utterance golds into ONE question whose
# fids/files are the union, so either snapshot's rows count as recall.
set -euo pipefail
H="$(cd "$(dirname "$0")/.." && pwd)"
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
C=${ASKBENCH_CASES:-/workspace/datasets/microcosmo/crossapp-cases-1224/cases}
python3 - "$H" "$T" "$C" <<'PY'
import json, os, sys
H, T, C = sys.argv[1:4]
sys.path.insert(0, H)
import ask_pick as ap
case = "soc-29-2072.00_task-22878_v2"
old = json.load(open(H + "/bench/fixtures/grader-t22878v2.jgold.old.json"))
for g in old:
    g["addr"] = g["addr"] or [{"file": g["files"][0], "a": "A1", "v": "x"}]
# make j3 a distinct utterance so the case has 2 distinct questions
old[2]["query"] = "Which accounts are on both the 9-24 report and the 10-08 tracker?"
os.makedirs(T + "/jgold")
json.dump(old, open(T + "/jgold/t22878v2.json", "w"))
ap.CORPUS = C
# OLD behaviour (what iter1 shipped): two questions, same text
qs_old = ["werner 4471902 - pull every tab that has this account."] * 2
assert len(set(qs_old)) == 1
cid, rows, st = ap.pick_challenge(case, T + "/jgold")
q = [r["query"] for r in rows]
assert len(q) == len({ap.qkey(x) for x in q}), ("duplicate utterances survive", q)
w = [r for r in rows if r["query"].startswith("werner 4471902")]
assert len(w) == 1, w
assert w[0]["fids"] == ["j1", "j2"], w[0]["fids"]
assert {"UNBILLED_DISCH_RPT_100824.csv", "UNBILLED_DISCH_RPT_100324.csv"} <= set(w[0]["join"]["files"]), w[0]["join"]["files"]
assert st.get("dup_utterance") == 1, st
print("PASS assert-grader-dup-utterance: 2 same-text questions -> 1 (fids j1,j2)")
PY

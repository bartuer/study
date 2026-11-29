#!/usr/bin/env bash
# plan 70 G-seed-3 (t16378v1): questions.jsonl .join.edge was {} (jgold edge null) though
# .join.sql is a real 2-table JOIN -- the mined top-20 edges did not cover the
# task_analysis_step <-> step pair.  NEW: ask_pick.sql_edge reads the ON clause
# (prefers the matching joins.jsonl line), used by join_gold.judge and, for old jgold
# rows, by ask_pick.join_info.  Edge is never {} / null for a >=2-table gold.
set -euo pipefail
H="$(cd "$(dirname "$0")/.." && pwd)"
python3 - "$H" <<'PY'
import json, sys
sys.path.insert(0, sys.argv[1])
import ask_pick as ap
for fx in ("t16378v1", "t22878v2"):
    old = json.load(open(sys.argv[1] + "/bench/fixtures/grader-%s.jgold.old.json" % fx))
    for g in old:
        j_old = {"edge": g.get("edge") or {}}
        fo = dict(zip(g["tables"], g["files"]))
        e = ap.sql_edge(g["sql"], g["tables"], fo.get)
        assert e and e.get("a", {}).get("tbl") and e.get("b", {}).get("tbl"), (fx, g["qid"], e)
        assert {e["a"]["tbl"], e["b"]["tbl"]} == set(g["tables"][:2]), (fx, g["qid"], e)
        assert e["a"].get("col") and e["b"].get("col"), (fx, g["qid"], e)
        assert e["a"]["file"] != e["b"]["file"]
        ji = ap.join_info(g, [])
        assert ji["edge"].get("a"), (fx, g["qid"], "join_info edge still empty")
        if fx == "t16378v1":
            assert j_old["edge"] == {}, "fixture no longer shows the bug"
            assert {e["a"]["col"], e["b"]["col"]} == {"task_analysis_step", "step"}, e
# a joins.jsonl line for the same pair wins (carries exact_n/norm_n)
g = json.load(open(sys.argv[1] + "/bench/fixtures/grader-t22878v2.jgold.old.json"))[0]
jl = [{"a": {"tbl": g["tables"][1], "col": "acct"}, "b": {"tbl": g["tables"][0], "col": "acct"},
       "exact_n": 7, "norm_n": 7, "src": "name"}]
e = ap.sql_edge(g["sql"], g["tables"], lambda t: None, jl)
assert e["exact_n"] == 7 and e["src"] == "name", e
print("PASS assert-grader-empty-edge: t16378v1 j1-j3 + t22878v2 j3 edge {}/null -> ON-clause edge")
PY

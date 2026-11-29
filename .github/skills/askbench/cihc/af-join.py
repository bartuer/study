#!/usr/bin/env python3
"""plan 109 W.1 :test_tool: for the 10 semantic-join cases h30c/S6/j01..j10, rebuild the AF gold (af-gold.py) and show
that the exact-key join returns a different answer: exact_n = left keys matched by raw string equality, sem_n = keys
matched after the semantic normalisation the gold uses (case, punctuation, 'Last, First', leading zeros, alias).
The route column comes from prg/jq/ask-mode.jq (ask-route.py).  PASS = every case exact_n < sem_n and >= 9/10 ASK.
usage: af-join.py [OUT.tsv]"""
import importlib.util, json, os, subprocess, sys
D = os.path.dirname(os.path.abspath(__file__))
sp = importlib.util.spec_from_file_location("afg", f"{D}/af-gold.py"); g = importlib.util.module_from_spec(sp); sp.loader.exec_module(g)
rows, ask, ok = [], 0, 0
for i in range(1, 11):
    cid = f"j{i:02d}"; gd = g.build(cid); d = g.case_dir(cid); c = json.load(open(f"{d}/case.json"))
    r = subprocess.run([sys.executable, f"{D}/ask-route.py", c["query"], *c["files"]], capture_output=True, text=True).stdout.strip()
    j = gd["join"]; ask += r == "ASK"; ok += j["exact_n"] < j["sem_n"]
    rows.append([cid, os.path.basename(d), c["key"], j["left_n"], j["exact_n"], j["sem_n"], len(gd["answer"]), r,
                 "DIFF" if j["exact_n"] < j["sem_n"] else "SAME"])
hdr = ["cid", "case", "key_pair", "left_n", "exact_n", "sem_n", "n_answer", "route", "exact_vs_sem"]
out = "\n".join("\t".join(map(str, x)) for x in [hdr] + rows) + "\n"
print(out + f"semantic-join needed {ok}/10; route ASK {ask}/10; {'PASS' if ok == 10 and ask >= 9 else 'FAIL'}")
if len(sys.argv) > 1:
    open(sys.argv[1], "w").write(out)
sys.exit(0 if ok == 10 and ask >= 9 else 1)

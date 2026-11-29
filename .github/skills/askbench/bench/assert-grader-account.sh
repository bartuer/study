#!/usr/bin/env bash
# plan 70 G-seed-1 (t22878v2 c1): "werner 4471902 - pull every tab that has this account."
# OLD gold SQL `WHERE a.acct=4471902 OR upper(a.name) LIKE 'WERNER%' ...` kept a 2nd
# account (4469887, same patient name) -> gold rows the question never asked for.
# NEW: join_gold.judge anchors gold rows on the id the question names (ask_pick.id_tokens
# + join_gold.id_anchor); rows carrying none of the ids are cut, provenance kept.
set -euo pipefail
H="$(cd "$(dirname "$0")/.." && pwd)"
DB=${ASKBENCH_CASES:-/workspace/datasets/microcosmo/crossapp-cases-1224/cases}/soc-29-2072.00_task-22878_v2/files/case.prg.db
[ -s "$DB" ] || { echo "assert-grader-account: no case db $DB" >&2; exit 1; }
python3 - "$H" "$DB" <<'PY'
import json, sys
sys.path.insert(0, sys.argv[1])
import ask_pick as ap, join_gold as jg
db = sys.argv[2]
old = json.load(open(sys.argv[1] + "/bench/fixtures/grader-t22878v2.jgold.old.json"))
assert ap.id_tokens(old[0]["query"]) == ["4471902"], ap.id_tokens(old[0]["query"])
assert ap.id_tokens("show rows 2024-10-08 with 1.5 ratio") == []
for g in old[:2]:
    rc, hdr, rows, err = jg.bquery(db, g["sql"])
    assert rc == 0, err
    accts = lambda rs: {ap.norm_v(v) for r in rs for c, v in r.items()
                        if hdr[c - 1]["v"].startswith("acct")}
    # OLD gold is wrong: carries an account the question did not name
    assert "4469887" in accts(rows), ("fixture no longer shows the bug", g["qid"], accts(rows))
    # NEW judge: same model proposal -> anchored gold, only 4471902
    new, why, e = jg.judge({"query": g["query"], "sql": g["sql"]}, db,
                           jg.Addresser(db.rsplit("/", 1)[0], jg.load_schema(db.rsplit("/", 1)[0])), [])
    assert new is not None, (why, e)
    rc, hdr, rows2, err = jg.bquery(db, new["sql"])
    assert accts(rows2) == {"4471902"}, (g["qid"], accts(rows2))
    assert new["rows"] == 1 and len(new["files"]) == 2, new["rows"]
    assert not any(a.get("v") in ("4469887",) for a in new["addr"]), "addr still pins 4469887"
# a question naming an id that no row carries is dropped, not silently graded
bad, why, _ = jg.judge({"query": "acct 9999999 every tab", "sql": old[0]["sql"]}, db,
                       jg.Addresser(db.rsplit("/", 1)[0], jg.load_schema(db.rsplit("/", 1)[0])), [])
assert bad is None and why == "id_unanchored", why
print("PASS assert-grader-account: old gold accts {4469887,4471902} -> new {4471902}")
PY

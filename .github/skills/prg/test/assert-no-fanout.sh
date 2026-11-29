#!/usr/bin/env bash
# assert-no-fanout.sh -- plan 116 A.2/G3 gate: an n:1 (or 1:1) join prg ask emits never returns MORE rows than its
# left (n) side.  A 1-column equality key that is only half of a composite key (FX rate = (period, currency); GL map =
# (bu, cost_center_code)) passes 115's equality-only gate yet fans out -- every SUM over the join is silently x<k>.
#
# The 5 gate cases (EAEval_Codebase report/deltas.md D2; pairs seeded from src/deltas.py fanout()) live in
# fixtures/116/<case>.case.json: workbook, the n:1 edge (1-column, as a planner names it), its composite twin, and an
# ask_plan whose `on` is the 1-column key.  Per case:
#   1. copy the workbook into a scratch dir, replay prg ask's own build: PRG_ASK_PLAN=<plan> PRG_ASK_NO_MODEL=1
#      (0 model calls) -> answer.json .sql[] + case.prg.db;
#   2. every emitted JOIN SQL between the edge's two tables is executed (python sqlite3, read-only); rows(join)
#      vs rows(left side, its plan WHERE) -> FAIL "fan-out x<k>" when rows(join) > rows(left); a trailing budget
#      LIMIT n is stripped first (it caps the cited rows; finbench:170 hid 180317 join rows behind LIMIT 10);
#   3. a case whose edge was not joined at all is FAIL too (no join = the key was lost, not fixed); a case the
#      replay dropped with a .no_key / "key incomplete" note is ok (the planner was told).
# Also prints rows(composite truth) = the same pair on the composite key (positive control: <= left).
#
#   assert-no-fanout.sh [CASE ...]     default: all fixtures; CASE = finbench:204 / finbench_204 filters
# Env: H116_DS (default the CopilotDatasets shared-tests data dir); a missing workbook -> SKIP (not a pass).
# rc 0 = no fan-out in any replayed case; 1 = any fan-out / failed replay; 2 = nothing replayed.
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PRG="$(cd "$HERE/.." && pwd)"
FX="$HERE/fixtures/116"
DS="${H116_DS:-/workspace/datasets/CopilotDatasets/evaluation/excel-copilot/suites/shared-tests/data}"
W="$(mktemp -d /tmp/anf116.XXXXXX)"; trap 'rm -rf "$W"' EXIT
fail=0; ran=0; skip=0
for cj in "$FX"/*.case.json; do
  b="$(basename "$cj" .case.json)"; cid="$(jq -r .case "$cj")"
  if [ $# -gt 0 ]; then m=0; for a in "$@"; do [ "$a" = "$cid" ] || [ "$a" = "$b" ] && m=1; done; [ $m = 1 ] || continue; fi
  wb="$DS/$(jq -r .workbook "$cj")"
  [ -f "$wb" ] || { echo "SKIP $cid: no workbook $wb"; skip=$((skip+1)); continue; }
  mkdir -p "$W/$b/d"; cp "$wb" "$W/$b/d/"; jq -c .plan "$cj" > "$W/$b/plan.json"
  PRG_ASK_PLAN="$W/$b/plan.json" PRG_ASK_NO_MODEL=1 PRG_ASK_PLAN_CACHE=0 PRG_ASK_ANSWER_CACHE=0 PRG_STAGE_DIR= \
    bash "$PRG/prg-ask.sh" "$W/$b/d" "plan 116 A.2 replay $cid" > "$W/$b/answer.json" 2> "$W/$b/err"
  rc=$?
  db="$(grep -o '/[^ ]*/ask/[^ /]*/summary.md' "$W/$b/err" | tail -1 | sed 's#/ask/[^/]*/summary.md$##')/case.prg.db"
  if [ $rc != 0 ] || ! jq -e '.sql|type=="array"' "$W/$b/answer.json" >/dev/null 2>&1 || [ ! -s "$db" ]; then
    echo "FAIL $cid: replay rc=$rc (db=$db)"; tail -3 "$W/$b/err" | sed 's/^/    /'; fail=1; continue
  fi
  ran=$((ran+1))
  python3 - "$cj" "$W/$b/answer.json" "$db" "$W/$b/err" <<'PY' || fail=1
import json, re, sqlite3, sys
cj, ans, db, errf = sys.argv[1:5]
c = json.load(open(cj)); a = json.load(open(ans)); err = open(errf).read()
con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
(lt, lk), (rt, rk) = [x.split(".", 1) for x in c["edge"][:2]]
card = c["edge"][2]
cl, cr = [x.split(".", 1)[1].split("+") for x in c["composite"][:2]]
def n(sql):
    try:
        return con.execute(f"SELECT COUNT(*) FROM ({sql})").fetchone()[0]
    except Exception as e:
        return f"ERR:{type(e).__name__}"
lw = next((t.get("where") or "" for t in c["plan"]["tables"] if t["table"] == lt), "")
left = n(f'SELECT 1 FROM "{lt}" t' + (f" WHERE {lw}" if lw else ""))
one = n(f'SELECT 1 FROM "{lt}" a JOIN "{rt}" b ON a."{lk}" = b."{rk}"')
comp = n(f'SELECT 1 FROM "{lt}" a JOIN "{rt}" b ON ' + " AND ".join(f'a."{x}" = b."{y}"' for x, y in zip(cl, cr)))
FJ = re.compile(r'FROM\s+"([^"]+)"\s+(\w+)\s+(?:LEFT\s+)?JOIN\s+"([^"]+)"\s+(\w+)', re.I)
js = []
for x in a.get("sql", []):
    s = x.get("sql") or ""
    m = FJ.search(s)
    if m and {m.group(1), m.group(3)} == {lt, rt}:
        on = re.search(r"\bON\b(.*?)(?=\b(?:WHERE|ORDER\s+BY|GROUP\s+BY|LIMIT)\b|$)", s, re.S | re.I)
        # a trailing budget LIMIT (81 C.4 fixes) caps the rows CITED, not the join: count the join itself
        lim = re.search(r"\s+LIMIT\s+\d+(\s+OFFSET\s+\d+)?\s*$", s, re.I)
        js.append((x.get("q"), n(s[:lim.start()] if lim else s), (on.group(1).strip() if on else "")[:160]))
keyinc = bool(re.search(r"key incomplete|fan-?out x", err, re.I)) or any(
    (k.get("a"), k.get("b")) == (c["edge"][0], c["edge"][1]) for k in a.get("meta", {}).get("no_key", []) or [])
bad = []
if card in ("n:1", "1:1"):
    for q, r, on in js:
        if not isinstance(r, int):
            bad.append(f"q{q} {r}")
        elif isinstance(left, int) and r > left:
            bad.append(f"q{q} fan-out x{r / max(left, 1):.1f} ({r} > {left}) ON {on}")
    if not js and not keyinc:
        bad.append("edge not joined and no 'key incomplete' note")
st = "FAIL" if bad else "ok  "
print(f"{st} {c['case']} ({c['cluster']}): {lt}.{lk} ~ {rt}.{rk} {card} left={left} one_col={one} composite={comp}"
      f" [{'+'.join(cl)}] joins={len(js)}" + (f" join_rows={','.join(str(r) for _, r, _ in js)}" if js else "")
      + (" row_twin" if any("rowid = b.rowid" in on for _, _, on in js) else "") + (" key_incomplete" if keyinc else "")
      + (f" -- {'; '.join(bad)}" if bad else ""))
sys.exit(1 if bad else 0)
PY
done
echo "assert-no-fanout: replayed=$ran skipped=$skip -> $([ $ran = 0 ] && echo 'NOTHING RUN' || { [ $fail = 0 ] && echo PASS || echo FAIL; })"
[ $ran = 0 ] && exit 2
exit $fail

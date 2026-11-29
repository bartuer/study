#!/usr/bin/env bash
# assert-join-key-126.sh -- plan 126 E2.1 gate (0 model calls): a planned n:1 join must reach the ASK aggregate on its
# FULL key, and a missing join must fail the ASK control total (L7).
#
# Cases (fixtures/126/<case>.case.json, the 116 shape + q/expect): f205/f208 FX (rate = (period, currency); the plan names
# period only), f216 GL map (account_code), and a negative control (f208 with the FX side cut to periods 1-6).  Per case:
#   1. replay prg ask with the fixture plan + its agg question: PRG_ASK_PLAN, PRG_ASK_NO_MODEL=1 -> answer.json + db;
#   2. ok cases: some emitted GROUP BY JOIN between the edge's tables carries EVERY composite part's equality in its ON,
#      its COUNT(x.rowid) total == rows(left) (no fan-out, no loss), meta.control_total.ok == true;
#   3. fail cases: meta.control_total.ok == false and stderr names "control total FAIL".
# 116 assert-no-fanout.sh stays the fan-out gate (read-only); this extends it to the agg path.
#
#   assert-join-key-126.sh [CASE ...]   default: all fixtures; CASE = finbench_205 / finbench:205 filters
# Env: H116_DS (default the CopilotDatasets shared-tests data dir); a missing workbook -> SKIP.
# rc 0 = every replayed case as expected; 1 = any miss; 2 = nothing replayed.
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PRG="$(cd "$HERE/.." && pwd)"
FX="$HERE/fixtures/126"
DS="${H116_DS:-/workspace/datasets/CopilotDatasets/evaluation/excel-copilot/suites/shared-tests/data}"
W="$(mktemp -d /tmp/ajk126.XXXXXX)"; trap 'rm -rf "$W"' EXIT
fail=0; ran=0; skip=0
for cj in "$FX"/*.case.json; do
  b="$(basename "$cj" .case.json)"; cid="$(jq -r .case "$cj")"
  if [ $# -gt 0 ]; then m=0; for a in "$@"; do [ "$a" = "$cid" ] || [ "$a" = "$b" ] && m=1; done; [ $m = 1 ] || continue; fi
  wb="$DS/$(jq -r .workbook "$cj")"
  [ -f "$wb" ] || { echo "SKIP $b: no workbook $wb"; skip=$((skip+1)); continue; }
  mkdir -p "$W/$b/d"; cp "$wb" "$W/$b/d/"; jq -c .plan "$cj" > "$W/$b/plan.json"
  PRG_ASK_PLAN="$W/$b/plan.json" PRG_ASK_NO_MODEL=1 PRG_ASK_PLAN_CACHE=0 PRG_ASK_ANSWER_CACHE=0 PRG_STAGE_DIR= \
    bash "$PRG/prg-ask.sh" "$W/$b/d" "$(jq -r .q "$cj")" > "$W/$b/answer.json" 2> "$W/$b/err"
  rc=$?
  db="$(grep -o '/[^ ]*/ask/[^ /]*/summary.md' "$W/$b/err" | tail -1 | sed 's#/ask/[^/]*/summary.md$##')/case.prg.db"
  if [ $rc != 0 ] || ! jq -e '.sql|type=="array"' "$W/$b/answer.json" >/dev/null 2>&1 || [ ! -s "$db" ]; then
    echo "FAIL $b: replay rc=$rc (db=$db)"; tail -3 "$W/$b/err" | sed 's/^/    /'; fail=1; continue
  fi
  ran=$((ran+1))
  python3 - "$cj" "$W/$b/answer.json" "$db" "$W/$b/err" "$b" <<'PY' || fail=1
import json, re, sqlite3, sys
cj, ans, db, errf, name = sys.argv[1:6]
c = json.load(open(cj)); a = json.load(open(ans)); err = open(errf).read()
con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
lt, rt = [x.split(".", 1)[0] for x in c["edge"][:2]]
cl, cr = [x.split(".", 1)[1].split("+") for x in c["composite"][:2]]
left = con.execute(f'SELECT COUNT(*) FROM "{lt}"').fetchone()[0]
FJ = re.compile(r'FROM\s+"([^"]+)"\s+(\w+)\s+LEFT\s+JOIN\s+"([^"]+)"\s+(\w+)\s+ON\s+(.*?)(?=\s+(?:LEFT\s+JOIN|WHERE|GROUP\s+BY)\b)', re.I | re.S)
js = []
for x in a.get("sql", []):
    s = x.get("sql") or ""
    if "GROUP BY" not in s: continue
    for m in FJ.finditer(s):
        if {m.group(1), m.group(3)} != {lt, rt}: continue
        on = m.group(5)
        full = all(re.search(rf'"{p}(__key)?"\s*=\s*\w+\."{q}(__key)?"', on) or re.search(rf'"{q}(__key)?"\s*=\s*\w+\."{p}(__key)?"', on)
                   for p, q in zip(cl, cr))
        try:
            body = re.sub(r"\s+LIMIT\s+\d+\s*$", "", s)
            n = sum(r[0] or 0 for r in con.execute(f"SELECT n FROM ({body})"))
        except Exception as e:
            n = f"ERR:{type(e).__name__}"
        js.append((full, n, on.strip()[:120]))
ct = (a.get("meta") or {}).get("control_total")
bad = []
if c["expect"] == "ok":
    if not js: bad.append("no GROUP BY JOIN between the edge's tables")
    if js and not any(f for f, _, _ in js): bad.append(f"no join ON the full key {'+'.join(cl)}: {js[0][2]}")
    for f, n, on in js:
        if f and n != left: bad.append(f"join n={n} != left {left} ON {on}")
    if not ct or ct.get("ok") is not True: bad.append(f"control_total not ok: {json.dumps(ct)[:200]}")
else:
    if not ct or ct.get("ok") is not False: bad.append(f"missing join passed the control total: {json.dumps(ct)[:200]}")
    if "control total FAIL" not in err: bad.append("no 'control total FAIL' stderr line")
j = (ct or {}).get("joins") or [{}]
print(f"{'FAIL' if bad else 'ok  '} {name} ({c['case']}, expect {c['expect']}): {lt} ~ {rt} key [{'+'.join(cl)}] left={left}"
      f" joins={len(js)} full_key={sum(1 for f, _, _ in js if f)} n={','.join(str(n) for _, n, _ in js)}"
      f" control rows={j[0].get('rows')} pairs={j[0].get('pairs')} unmatched={j[0].get('miss')} ok={(ct or {}).get('ok')}"
      + (f" -- {'; '.join(bad)}" if bad else ""))
sys.exit(1 if bad else 0)
PY
done
echo "assert-join-key-126: replayed=$ran skipped=$skip -> $([ $ran = 0 ] && echo 'NOTHING RUN' || { [ $fail = 0 ] && echo PASS || echo FAIL; })"
[ $ran = 0 ] && exit 2
exit $fail

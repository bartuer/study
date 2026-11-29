#!/usr/bin/env bash
# agent-source-test.sh -- plan 76 D3: source selection + addressed evidence on the
# AGENT path (bin2md --query SQL -> prg/prg-cite.sh cells), graded by the REAL
# grade-l2.sh.  Model-free, offline: fixtures are tiny xlsx written here.
#
# EXPECTED BEHAVIOURAL CHANGE (76 D1 -> D2).  Sol32 agents queried the right
# tables, then hand-copied only the `a`-carrying cells of a bin2md JOIN, which
# are the FIRST rowid table's.  The second source was dropped, so per-file recall
# was 0 and the grade was single-source FAIL (t12874v3 t10842cv t12877cv
# t1391v2).  With SKILL.md `/prg ask <FOLDER>` an agent puts one rowid per table
# in its SQL and runs prg-cite.sh, and every table it read is cited with exact
# addresses.  A "not in B" question cites B's checked keys.  One version of a
# peer pair is cited, never both.
#
# Asserts, per fixture (fixtures/agent-source/{dev,holdout}.json):
#   question SQLs -> cells == gold addresses EXACTLY, unrelated 0, verdict PASS
#   absent ID     -> 0 cells (no invented evidence)
#   controls      -> FAIL with the expected why (wrong version / over-pick /
#                    pre-fix first-table-only JOIN / 2nd source omitted / bulk)
#   peer flag     -> prg-case.sh ls marks the conflicting versions peer:2
# dev.json was used while fixing; holdout.json was not (other names/shape).
set -uo pipefail
export LC_ALL=C
H="$(cd "$(dirname "$0")/.." && pwd)"; PRG="$H/../prg"; FX="$H/bench/fixtures/agent-source"
W=$(mktemp -d /tmp/agent-source.XXXXXX); trap 'rm -rf "$W"' EXIT
export ASKBENCH_CASES="$W/cases" ASKBENCH_OUT="$W/out" ASKBENCH_RUN="$W/run"
mkdir -p "$ASKBENCH_CASES" "$ASKBENCH_OUT/cases.by-id" "$ASKBENCH_OUT/jgold"
pass=0 fail=0
ok()  { pass=$((pass+1)); echo "ok   $*"; }
bad() { fail=$((fail+1)); echo "FAIL $*"; }

# --- minimal xlsx writer (inline strings, no deps) ---------------------------
cat > "$W/mkxlsx.py" <<'PY'
import sys, json, zipfile
from xml.sax.saxutils import escape
def col(i):
    s = ""
    while i: i, r = divmod(i - 1, 26); s = chr(65 + r) + s
    return s
def write(path, sheets):
    z = zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED)
    w = lambda n, s: z.writestr(zipfile.ZipInfo(n, (2020, 1, 1, 0, 0, 0)), s)
    X = '<?xml version="1.0" encoding="UTF-8"?>'
    NS = 'http://schemas.openxmlformats.org/'
    w("[Content_Types].xml", X + f'<Types xmlns="{NS}package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
      + "".join(f'<Override PartName="/xl/worksheets/sheet{i+1}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>' for i in range(len(sheets))) + '</Types>')
    w("_rels/.rels", X + f'<Relationships xmlns="{NS}package/2006/relationships"><Relationship Id="rId1" Type="{NS}officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>')
    w("xl/workbook.xml", X + f'<workbook xmlns="{NS}spreadsheetml/2006/main" xmlns:r="{NS}officeDocument/2006/relationships"><sheets>'
      + "".join(f'<sheet name="{escape(n)}" sheetId="{i+1}" r:id="rId{i+1}"/>' for i, (n, _) in enumerate(sheets)) + '</sheets></workbook>')
    w("xl/_rels/workbook.xml.rels", X + f'<Relationships xmlns="{NS}package/2006/relationships">'
      + "".join(f'<Relationship Id="rId{i+1}" Type="{NS}officeDocument/2006/relationships/worksheet" Target="worksheets/sheet{i+1}.xml"/>' for i in range(len(sheets))) + '</Relationships>')
    for i, (_, rows) in enumerate(sheets):
        body = ""
        for r, row in enumerate(rows, 1):
            cs = ""
            for c, v in enumerate(row, 1):
                a = f"{col(c)}{r}"
                cs += (f'<c r="{a}"><v>{v}</v></c>' if isinstance(v, (int, float))
                       else f'<c r="{a}" t="inlineStr"><is><t>{escape(str(v))}</t></is></c>')
            body += f'<row r="{r}">{cs}</row>'
        w(f"xl/worksheets/sheet{i+1}.xml", X + f'<worksheet xmlns="{NS}spreadsheetml/2006/main"><sheetData>{body}</sheetData></worksheet>')
    z.close()
spec = json.load(open(sys.argv[1]))
for f, d in spec["files"].items(): write(f"{sys.argv[2]}/{f}", list(d["sheets"].items()))
PY

# cells for a list of SQLs (one prg-cite.sh call each) -> answer.json
answer() { # SPEC_JSON_SQLS(array) DIR OUT
  local i=0 s
  : > "$3.cells"
  while IFS= read -r s; do
    bash "$PRG/prg-cite.sh" "$2" "$s" --q $i >> "$3.cells" 2>>"$W/cite.err" || return 1; i=$((i+1))
  done < <(jq -r '.[]' <<<"$1")
  jq -sc --argjson sql "$1" '{sql:($sql|to_entries|map({q:.key, sql:.value})), cells:.}' "$3.cells" > "$3"
}
grade() { bash "$H/grade-l2.sh" "$1" "$2" "$3" 2>/dev/null; }

for set in dev holdout; do
  S="$FX/$set.json"; CASE=$(jq -r .case "$S"); C="$ASKBENCH_CASES/$CASE"; D="$C/files"; mkdir -p "$D"
  python3 "$W/mkxlsx.py" "$S" "$D" || { bad "$set: xlsx build"; continue; }
  bin2md --corpus "$D" >/dev/null 2>&1 || { bad "$set: bin2md --corpus"; continue; }
  ID=$(sed -E 's/.*_task-([0-9]+)_(.*)$/t\1\2/; s/[^A-Za-z0-9]//g' <<<"$CASE")
  ln -sfn "$C" "$ASKBENCH_OUT/cases.by-id/$ID"
  jq '{files:[.files|to_entries[]|{filename:.key, role:.value.role}]}' "$S" > "$C/meta.json"
  jq -c '[.questions[]|{qid, addr:[.gold[]|split("!")|{file:.[0], sheet:.[1], a:.[2]}]}]' "$S" > "$ASKBENCH_OUT/jgold/$ID.json"
  jq -c --arg id "$ID" --arg g "$ASKBENCH_OUT/jgold/$ID.json" '.questions[]
     |{id:$id, qid, fids:[.qid], challenge:true, q, join:{files, jgold:$g}}' "$S" >> "$ASKBENCH_OUT/questions.jsonl"

  # peer flag on the conflicting versions
  np=$(bash "$PRG/prg-case.sh" ls "$D" | jq -s '[.[]|select(.peer==2)]|length')
  [ "$np" = 2 ] && ok "$set: prg-case ls flags the version pair peer:2" || bad "$set: peer flags=$np (want 2)"

  # questions: exact evidence, PASS
  for k in $(jq -r '.questions|keys[]' "$S"); do
    QD=$(jq -c ".questions[$k]" "$S"); QID=$(jq -r .qid <<<"$QD"); KIND=$(jq -r .kind <<<"$QD")
    A="$W/$set.$QID.answer.json"
    answer "$(jq -c .sql <<<"$QD")" "$D" "$A" || { bad "$set $QID: prg-cite failed"; continue; }
    G=$(grade "$A" "$ID" "$QID")
    got=$(jq -c '[.cells[]|"\(.file)!\(.sheet)!\(.a)"]|sort' "$A"); want=$(jq -c '.gold|sort' <<<"$QD")
    if [ "$(jq -r .verdict <<<"$G")" = PASS ] && [ "$got" = "$want" ] && [ "$(jq .unrelated <<<"$G")" = 0 ]; then
      ok "$set $QID ($KIND): PASS recall=$(jq .recall <<<"$G") cells=$(jq .cells <<<"$G") == gold, unrelated 0"
    else bad "$set $QID ($KIND): $(jq -c '{verdict,why,recall,unrelated}' <<<"$G") got=$got want=$want"; fi
  done

  # absent ID: no rows -> no cells
  n=$(bash "$PRG/prg-cite.sh" "$D" "$(jq -r .absent.sql "$S")" 2>/dev/null | wc -l)
  [ "$n" = 0 ] && ok "$set absent-ID: 0 cells" || bad "$set absent-ID: $n cells (want 0)"

  # failure controls must FAIL for the stated reason
  for k in $(jq -r '.controls|keys[]' "$S"); do
    CT=$(jq -c ".controls[$k]" "$S"); NM=$(jq -r .name <<<"$CT"); QID=$(jq -r .qid <<<"$CT")
    A="$W/$set.ctl$k.answer.json"
    answer "$(jq -c .sql <<<"$CT")" "$D" "$A" || { bad "$set control $NM: prg-cite failed"; continue; }
    G=$(grade "$A" "$ID" "$QID"); V=$(jq -r .verdict <<<"$G"); WHY=$(jq -r .why <<<"$G")
    if [ "$V" = FAIL ] && [[ "$WHY" == "$(jq -r .why <<<"$CT")"* ]]; then ok "$set control '$NM': FAIL ($WHY)"
    else bad "$set control '$NM': $V ($WHY), want FAIL $(jq -r .why <<<"$CT")"; fi
  done
done
echo "agent-source-test: pass=$pass fail=$fail"
[ "$fail" = 0 ] && echo "PASS agent-source-test" || { echo "FAIL agent-source-test"; exit 1; }

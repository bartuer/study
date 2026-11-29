#!/usr/bin/env bash
# 107 gate: the SQL prg ask runs obeys skills/sql (GUIDE §1 numbers, §1b dates, §3 keys).  No model, no network.
#   ask-sql-rules.test.sh [SECTION...]   SECTION = keys | dates | num (num = Phase B/E; absent here = skipped)
#   no SECTION = every section this file carries.
# num fixture (107 E.1): fixtures/sql107.mk.py -> sql107.xlsx [m] [amt] [k] (see its docstring for the truths).
#   Explicit typed-column plans and the G4 three-way numeric disagreement probe.
# Fixture: 4 xlsx built by openpyxl into a tmp dir (never committed as binaries).
#   ka.xlsx [a] id  = 007 A12 B3  C4      E5        (TEXT key, leading zero)
#   kb.xlsx [b] code= 7   A12 B3_ "C4 rev" E5       ('7' is NOT '007'; 'B3 ' trims; 'C4 rev' is a "<key> ..." prefix)
#   da.xlsx [d] day = 2024-08-13 .. -16, due = 9/9/2024 10/1/2024 12/5/2024 1/2/2025 (due has due__dt)
#   db.xlsx [e] stamp = "2024-08-13 09:43" 2024-08-20 2024-08-15 "2024-08-16 10:00"
#
# keys (107 C.1) -- today's behaviour, pinned: join keys stay TEXT, matched equal after TRIM or as a
#   "<key> ..." prefix; never converted to a number (GUIDE §3: '007' = '7' joins the wrong rows).
#   K1 plan-on JOIN (87/B.1 builder)    : ka~kb pairs = (2,2)(3,3)(5,5) equality only (115/B.1); 007/7 (1,1), C4~'C4 rev' absent
#   K2 plan-on JOIN dates               : da~db pairs = (3,3) only: '2024-08-13' ~ '2024-08-13 09:43' no longer matches (115/B.1)
#   K3 wclose IN (75 W2 builder)        : kb WHERE qty=5 + code IN (ka WHERE amt=10 = '007') keeps E5 only, not '7'
#   K4 probe JOIN (70/T3 join-probe.jq) : keyword-plan partner JOIN ka~kb, same pairs as K1
#   K5 every SQL the runs wrote lints clean of KEYCAST (jq/sql-lint.jq); the builders' key IN-lists cast to TEXT
#      only (static: the 3 `CAST(.. AS TEXT) IN (SELECT CAST(.. AS TEXT)` sites, 0 key CAST AS INTEGER/REAL/NUMERIC)
# dates (107 C.2) -- DECISION: flag, do not rewrite.  A model `where` on a date TEXT column that has a __dt twin
#   is reported DATETXT by --lint-sql (107 A.1), not rewritten by jq: (1) a rewrite must also convert the
#   literal ('10/1/2024' -> ISO), and M/D vs D/M is not decidable from the literal alone -- a jq guess would turn a
#   visible lexical bug into a silent wrong date; (2) the planner prompt already says "compare dates on __dt"
#   (99 F, prg-ask.sh planner prompt) and the plan cache replays are byte-identical without a rewrite;
#   (3) Phase C owns tests only (plan 107 Distribution).  The lexical trap is pinned so a fix can see it.
#   D1 plan `t."due" < '10/1/2024'` runs as written: 1 row, 1/2/2025 (lexical; '9/9/2024' is the truth)
#   D2 --lint-sql on that ask dir flags DATETXT da_xlsx_d due
#   D3 the __dt form `t."due__dt" < '2024-10-01'` returns 9/9/2024 only, and lints clean
# num: the caller supplies __num expressions; automatic plan rewriting was retired in 146 B.
#  N1-N3 explicit __num sum/max/avg/comparison; N5 keys remain TEXT.
#  E3 raw numeric expressions still report disagreements; typed expressions agree.
#  N7 jq unit   CAST/compare-to-'500'/BETWEEN/idempotent/__dt column skipped
#  Z3 (107 Z.3) X__num bare, NUM no-twin unchanged (bin2md 11 C in core.PIN: __num = whole cell or NULL)
set -u
HERE="$(cd "$(dirname "$0")/.." && pwd)"
ASK="$HERE/prg-ask.sh"
SECS="${*:-keys dates num}"
T="$(mktemp -d)"; trap "${KEEP:+:} rm -rf $T" EXIT
pass=0; fail=0
ok() { local n="$1"; shift; if "$@" >/dev/null 2>&1; then echo "PASS $n"; pass=$((pass+1)); else echo "FAIL $n"; fail=$((fail+1)); fi; }
on() { case " $SECS " in *" $1 "*) return 0;; esac; return 1; }
for c in jq bin2md python3; do command -v $c >/dev/null || { echo "SKIP: $c missing"; exit 2; }; done
python3 -c 'import openpyxl' 2>/dev/null || { echo "SKIP: python3 openpyxl missing"; exit 2; }

F="$T/f"; mkdir -p "$F"
python3 - "$F" <<'EOF'
import openpyxl, os, sys
d = sys.argv[1]
def wb(name, sheet, hdr, rows):
    w = openpyxl.Workbook(); s = w.active; s.title = sheet; s.append(hdr)
    for r in rows: s.append(list(r))
    w.save(os.path.join(d, name))
wb("ka.xlsx", "a", ["id", "amt", "note"], [("007", 10, "p"), ("A12", 20, "q"), ("B3", 30, "r"), ("C4", 40, "s"), ("E5", 50, "t")])
wb("kb.xlsx", "b", ["code", "qty", "memo"], [("7", 1, "x"), ("A12", 2, "y"), ("B3 ", 3, "z"), ("C4 rev", 4, "w"), ("E5", 5, "v")])
wb("da.xlsx", "d", ["day", "due", "v"], [("2024-08-13", "9/9/2024", 1), ("2024-08-14", "10/1/2024", 2), ("2024-08-15", "12/5/2024", 3), ("2024-08-16", "1/2/2025", 4)])
wb("db.xlsx", "e", ["stamp", "w", "tag"], [("2024-08-13 09:43", 1, "m"), ("2024-08-20", 2, "n"), ("2024-08-15", 3, "o"), ("2024-08-16 10:00", 4, "p")])
EOF
# run NAME PLANJSON [ENV=..] -> $T/NAME.json (answer), $T/NAME.err; agent-plan arm, no widen/graph/cover/terms
run() {
  local n="$1" p="$2"; shift 2; printf '%s\n' "$p" > "$T/$n.plan.json"
  env PRG_ASK_NO_MODEL=1 PRG_ASK_NO_GRAPH=1 PRG_ASK_NO_WIDEN=1 PRG_ASK_TERMS=0 PRG_ASK_NO_COVER=1 PRG_ASK_PLAN_MINROWS=0 \
      PRG_ASK_PLAN_CACHE=0 PRG_ASK_ANSWER_CACHE=0 PRG_ASK_SCHEMA=off PRG_ASK_PLAN="$T/$n.plan.json" PRG_ASK_OUT="$T/$n.json" "$@" \
      bash "$ASK" "$F" "match the ids and dates across the files" > /dev/null 2> "$T/$n.err"
}
# answer group rows are [r, addr, <cols...>] -> column i of .cols is row[i+2]
# pairs NAME JOIN_TBL -> "a,b a,b ..." rowid pairs of the JOIN pick into JOIN_TBL
pairs() {
  jq -r --arg j "$2" '(.sql|to_entries|map(select(.value.join_tbl == $j))[0].key) as $q
    | [.groups[]|select(.q == $q)] | [.[0].rows, .[1].rows] | transpose | map("\(.[0][2]),\(.[1][2])") | join(" ")' "$T/$1.json"
}
rows() { jq -r --arg t "$2" '[.sql[]|select(.table == $t and .join_tbl == null)][0].rows_returned' "$T/$1.json"; }
askdir() { jq -r '.ask_dir' "$T/$1.json"; }

if on keys; then
  run on '{"terms":["id"],"tables":[{"table":"ka_xlsx_a","where":"t.\"amt\" > 0"},{"table":"kb_xlsx_b","where":"t.\"qty\" > 0"},
           {"table":"da_xlsx_d","where":"t.\"v\" > 0"},{"table":"db_xlsx_e","where":"t.\"w\" > 0"}],
           "on":[{"a":"ka_xlsx_a.id","b":"kb_xlsx_b.code"},{"a":"da_xlsx_d.day","b":"db_xlsx_e.stamp"}]}'
  echo "  K1 ka~kb pairs: $(pairs on kb_xlsx_b)   K2 da~db pairs: $(pairs on db_xlsx_e)"
  # 115/B.1 equality only: "C4" ~ "C4 rev" (4,4) and the date-prefix '2024-08-13' ~ '2024-08-13 09:43' (1,1)(4,4) no longer join
  ok K1.plan-on.keys   test "$(pairs on kb_xlsx_b)" = "2,2 3,3 5,5"
  ok K1.log            grep -q 'plan-on JOIN: ka_xlsx_a ~ kb_xlsx_b' "$T/on.err"
  ok K2.plan-on.dates  test "$(pairs on db_xlsx_e)" = "3,3"

  run wc '{"terms":["id"],"tables":[{"table":"ka_xlsx_a","where":"t.\"amt\" = 10"},{"table":"kb_xlsx_b","where":"t.\"qty\" = 5"}]}'
  echo "  K3 wclose rows: ka $(rows wc ka_xlsx_a) kb $(rows wc kb_xlsx_b)"
  ok K3.wclose.fired   grep -q 'wclose: kb_xlsx_b WHERE .*CAST(t."code" AS TEXT) IN (SELECT CAST(t."id" AS TEXT)' "$T/wc.err"
  ok K3.wclose.007     test "$(rows wc kb_xlsx_b)" = 1
  ok K3.wclose.back    test "$(rows wc ka_xlsx_a)" = 2

  run pr '{"terms":["A12"],"tables":[{"table":"ka_xlsx_a","where":"t.\"amt\" > 0"}]}'
  echo "  K4 probe ka~kb pairs: $(pairs pr kb_xlsx_b)"
  ok K4.probe.keys     test "$(pairs pr kb_xlsx_b)" = "2,2 3,3 5,5"
  ok K4.probe.trim     jq -e '[.sql[]|select(.join_tbl == "kb_xlsx_b")][0].sql | test("ON b\\.\"code\" = a\\.\"id\" ")' "$T/pr.json"

  NS=0; for n in on wc pr; do d="$(askdir $n)"; NS=$((NS + $(ls "$d"/*.sql 2>/dev/null | wc -l))); bash "$ASK" --lint-sql "$d"; done > "$T/keys.lint" 2>/dev/null
  echo "  K5 linted $NS statements, findings: $(cut -f1 "$T/keys.lint" | sort | uniq -c | tr -s ' \n' ' ')"
  ok K5.lint.nokeycast bash -c "[ $NS -ge 10 ] && ! grep -q '^KEYCAST' '$T/keys.lint'"
  ok K5.static.text    test "$(grep -cF 'AS TEXT) IN (SELECT CAST(t.\"' "$ASK")" -ge 2
  ok K5.static.nonum   bash -c "! grep -nE 'CAST\((t|a|b)\.\\\\\"[^)]*AS (INTEGER|INT|REAL|NUMERIC)\) (IN|=)' '$ASK'"
fi

if on dates; then
  run dt '{"terms":["due"],"tables":[{"table":"da_xlsx_d","where":"t.\"due\" < '"'"'10/1/2024'"'"'"}]}'
  D1="$(jq -r '[.groups[]|select(.src == "da_xlsx_d" and (.cols|index("due")))][0] as $g | ($g.cols|index("due")) as $i | [$g.rows[]|.[$i+2]]|join(",")' "$T/dt.json")"
  echo "  D1 due < '10/1/2024' (text) -> $D1"
  ok D1.lexical.pinned test "$D1" = "1/2/2025"
  bash "$ASK" --lint-sql "$(askdir dt)" > "$T/dt.lint" 2>/dev/null; echo "  D2 lint: $(tr '\t\n' ' ;' < "$T/dt.lint")"
  ok D2.lint.datetxt   grep -qP '^DATETXT\tda_xlsx_d\tdue\t' "$T/dt.lint"
  run dd '{"terms":["due"],"tables":[{"table":"da_xlsx_d","where":"t.\"due__dt\" < '"'"'2024-10-01'"'"'"}]}'
  D3="$(jq -r '[.groups[]|select(.src == "da_xlsx_d" and (.cols|index("due")))][0] as $g | ($g.cols|index("due")) as $i | [$g.rows[]|.[$i+2]]|join(",")' "$T/dd.json")"
  echo "  D3 due__dt < '2024-10-01' -> $D3"
  ok D3.dt.truth       test "$D3" = "9/9/2024"
  ok D3.dt.lintclean   bash -c "! bash '$ASK' --lint-sql '$(askdir dd)' | grep -q DATETXT"
fi

RW="$HERE/jq/num-rewrite.jq"
# num (107 B): own fixture dir $T/nf; redefines run/rows, so it runs last
num_section() {
  command -v bin2md >/dev/null || { echo "FAIL N0.bin2md (not on PATH)"; fail=$((fail+1)); return; }
  mkdir -p "$T/nf"
  python3 "$HERE/test/fixtures/sql107.mk.py" "$T/nf/sql107.xlsx" || { echo "FAIL N0.fixture (python3 + openpyxl)"; fail=$((fail+1)); return; }
  bin2md --corpus "$T/nf" >/dev/null 2>&1 || { echo "FAIL N0.corpus"; fail=$((fail+1)); return; }
  ok N0.schema grep -q '"amt__num"' "$T/nf/schema.prg.sql"
  # run NAME PLANJSON -> $T/NAME.{json,err}
  run() {
    printf '%s\n' "$2" > "$T/$1.plan.json"
    env PRG_ASK_WIDE_BUDGET=0 PRG_ASK_PLAN_MINROWS=0 PRG_ASK_NO_MODEL=1 PRG_ASK_PLAN="$T/$1.plan.json" PRG_ASK_OUT="$T/$1.json" \
      bash "$ASK" "$T/nf" "what is the total amt" >/dev/null 2>"$T/$1.err"
  }
  # cell NAME ALIAS -> the agg value of select-list alias ALIAS
  # (a group row is [q, r, <cols>...]: the alias is counted from the end)
  cell() { jq -r --arg a "$2" '[.groups[]?|select(.cols|index($a))|.rows[0][(.cols|index($a)) - (.cols|length)]][0] // "null"' "$T/$1.json"; }
  near() { awk -v a="$1" -v b="$2" 'BEGIN{d=a-b; if(d<0)d=-d; exit !(a!="" && d<1e-9*(1+(b<0?-b:b)))}'; }
  is() { [ "$(cell "$1" "$2")" = "$3" ]; }
  isn() { near "$(cell "$1" "$2")" "$3"; }

  M='"table":"sql107_xlsx_m"'
  P1='{"tables":[{'"$M"',"where":"","cols":["amt"],"agg":"SUM(t.amt__num) AS s, MAX(t.amt__num) AS mx"}]}'
  run n1 "$P1"
  ok N1.sum      isn n1 s 4268.56
  ok N1.max      isn n1 mx 2500
  P2='{"tables":[{'"$M"',"where":"","agg":"AVG(t.amt__num) AS a, COUNT(*) AS n"}]}'
  run n2 "$P2"
  ok N2.avg      isn n2 a 853.712
  ok N2.count    is n2 n 6
  P3='{"tables":[{'"$M"',"where":"t.amt__num > 1000","agg":"COUNT(*) AS n, MIN(t.rowid) AS f"}]}'
  run n3 "$P3"
  ok N3.cmp      is n3 n 3
  ok N3.rows     is n3 f 1
  V='"table":"sql107_xlsx_amt"'
  P4='{"tables":[{'"$V"',"where":"","agg":"SUM(t.\"val\") AS s, AVG(t.val) AS a, MAX(t.val) AS mx, MIN(t.note) AS mn"}]}'
  run n4 "$P4"
  ok N4.lexical.min is n4 mn n01
  P5='{"tables":[{'"$M"',"where":"t.id = '"'"'3'"'"' OR CAST(t.\"id\" AS TEXT) = '"'"'4'"'"'","agg":"COUNT(*) AS n"}]}'
  run n5 "$P5"
  ok N5.keys      is n5 n 2

  # E.3 meta.num_disagree (G4 three-way probe) is independent of automatic plan rewriting.
  P8='{"tables":[{'"$M"',"where":"","agg":"COUNT(CAST(t.amt AS REAL)) AS nv, SUM(t.amt) AS s"}]}'
  run n8 "$P8"
  ok E3.amt       jq -e '[.meta.num_disagree[]|select(.table=="sql107_xlsx_amt")|.alias]|sort == ["a","mx","s"]' "$T/n4.json"
  ok E3.three     jq -e '.meta.num_disagree[]|select(.alias=="s")|(.num|tonumber) - 436.56 | fabs < 1e-9' "$T/n4.json"
  ok E3.cells     jq -e '.meta.num_disagree[]|select(.alias=="s")|.cells - 436.56 | fabs < 1e-9' "$T/n4.json"
  ok E3.log       grep -q '^prg-ask num-disagree: sql107_xlsx_amt.val s SUM ran=171.0 ' "$T/n4.err"
  ok E3.valid     bash -c "jq -e '.meta.num_disagree|length > 0' '$T/n8.json' >/dev/null"
  ok E3.typed.none bash -c "for n in n1 n2; do jq -e '.meta.num_disagree == null' '$T/'\$n.json >/dev/null || exit 1; ! grep -q num-disagree '$T/'\$n.err || exit 1; done"
  ok E3.lexical   bash -c "! jq -e '.meta.num_disagree[]|select(.alias==\"mn\")' '$T/n4.json' >/dev/null"
  printf '%s\n' "$P1" > "$T/n1x.plan.json"
  PRG_ASK_NUM_PROBE=0 PRG_ASK_WIDE_BUDGET=0 PRG_ASK_PLAN_MINROWS=0 PRG_ASK_NO_MODEL=1 PRG_ASK_PLAN="$T/n1x.plan.json" \
    PRG_ASK_OUT="$T/n1x.json" bash "$ASK" "$T/nf" "what is the total amt" >/dev/null 2>"$T/n1x.err"
  ok E3.off        jq -e '.meta.num_disagree == null' "$T/n1x.json"
  # [k]: '007' is not '7' (TEXT key), a NUM qty agg agrees three ways (no false disagree)
  ok E1.k.text     grep -q '"key" TEXT' "$T/nf/schema.prg.sql"
  P9='{"tables":[{"table":"sql107_xlsx_k","where":"t.key = '"'"'007'"'"'","agg":"COUNT(*) AS n, SUM(t.qty) AS q"}]}'
  run n9 "$P9"
  ok E1.k.007      is n9 n 2
  ok E1.k.sum      isn n9 q 5
  ok E1.k.agree    jq -e '.meta.num_disagree == null' "$T/n9.json"

  # N7: jq unit over the fixture schema
  u() { jq -n --rawfile s "$T/nf/schema.prg.sql" --argjson p "$2" '{schema:$s, plan:{tables:[$p]}}' | jq -c -f "$RW" > "$T/u.$1.json"; }
  u cast '{"table":"sql107_xlsx_m","where":"CAST(t.amt AS INTEGER) >= 500","agg":"TOTAL(CAST(t.\"amt\" AS NUMERIC)) AS s"}'
  ok N7.cast     jq -e '(.plan.tables[0] | (.where + .agg) | test("CAST\\(t\\.\"?amt\"? AS (INTEGER|NUMERIC)\\)")|not) and (.rw|length)==2' "$T/u.cast.json"
  u lit '{"table":"sql107_xlsx_m","where":"t.\"amt\" BETWEEN '"'"'500'"'"' AND '"'"'2000'"'"' AND t.note > '"'"'b'"'"'"}'
  ok N7.strlit   jq -e '.plan.tables[0].where | test("^t\\.\"amt__num\" BETWEEN 500 AND 2000 AND t\\.note > '"'"'b'"'"'$")' "$T/u.lit.json"
  # Z.3 (bin2md 11 C pinned): X__num is used bare (whole cell or NULL), a clean NUM column with no twin is left as is
  u bare '{"table":"sql107_xlsx_m","agg":"SUM(t.amt) AS s"}'
  ok Z3.twin.bare jq -e '.plan.tables[0].agg == "SUM(t.\"amt__num\") AS s"' "$T/u.bare.json"
  u numclean '{"table":"sql107_xlsx_k","where":"t.qty > 1","agg":"SUM(t.qty) AS q"}'
  ok Z3.num.asis  jq -e '.rw == [] and .plan.tables[0].where == "t.qty > 1" and .plan.tables[0].agg == "SUM(t.qty) AS q"' "$T/u.numclean.json"
  jq --rawfile s "$T/nf/schema.prg.sql" '{schema:$s, plan:.plan}' "$T/u.cast.json" | jq -c -f "$RW" > "$T/u.again.json"
  ok N7.idem     jq -e --slurpfile a "$T/u.cast.json" '.rw == [] and .plan == $a[0].plan' "$T/u.again.json"
  ok N7.skip     bash -c "printf '%s' 'CREATE TABLE \"x\" (
  \"d\" TEXT,
  \"d__dt\" TEXT,
  \"q__num\" REAL
);' > '$T/x.sql' && jq -n --rawfile s '$T/x.sql' '{schema:\$s, plan:{tables:[{table:\"x\",where:\"t.d > 5 AND t.q__num > 1\",agg:\"MAX(t.d) AS m\"}]}}' | jq -e -f '$RW' | jq -e '.rw == []'"
}

on num && num_section

echo "ask-sql-rules [$SECS]: $pass pass, $fail fail"
[ "$fail" = 0 ] && [ "$pass" -gt 0 ]

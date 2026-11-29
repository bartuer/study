#!/usr/bin/env bash
# plan 84 K.1 gate -- Contract v2 commits (84 "Contract v2", cluster 457a5e3).  Model-free: a fixture corpus (2 CSVs,
# sales 4,800 rows x 6 cols, regions 4 rows) + a frozen PRG_ASK_PLAN -> prg-ask.sh, in both cell shapes (groups default, flat).
#   F1 fits      : WHERE id<=5            -> v1 only: no commits.json, no meta.commits
#   F1v (84 V3.8): the same fitting ask with PRG_ASK_COMMITS_V3=1 -> v3 log anyway (t_filter data -> n_filter expression, js ok)
#   F2 over      : WHERE region IN (North,South) -> >= 2 commits (~2,400 rows; > 100k in both shapes)
#   F4 big question: North AND id<=1200 + a long question (token_stream ~300k) -> the last commit trims
#                  token_stream to fit (meta.token_stream_total), pages sized without it
#   F3 transfer  : the whole 4,800 rows   -> keyset page commits (82 stream page == one commit)
#  each over-budget run: every answer.*.json <= 100000 chars; names sql|answer.<uuid>.<seq2>_<step>.(txt|json);
#  commits.json fields {seq,step,sql,answer,parent[],rows,bytes,sha,sheet}; sha = sha256(answer file); last sheet null;
#  each answer has {id,sql_id,step,seq,parent}; union of all commit cells == the v1 single-sql cells (an agg commit ships its own q);
#  commits.json valid vs schema/commits.schema.json, every answer vs answer.schema.json (84 K.3);
#  every sql.*.txt replays with bin2md --query to the commit's rows; v1 meta.over_budget/rows_total kept + meta.commits.
#   F8 v3 (84 V3, PRG_ASK_COMMITS_V3=1, precise plan PRG_ASK_WIDE_BUDGET=1 keeps the agg pick, open workbook test/fixtures/f84.xlsx + sales.csv): xlsx picks -> data=ref (n_<step>,
#                  no answer file), csv pick -> data=value (t_<step>, pages share it), agg -> op.table = parent name;
#                  check{rows,sha} == sqlite replay; sha == sha256(canonical op + src_sha); answer_sha == file; schema; v2 off.
#                  84 J.2: js_status per commit, template twins ok (cite none), js_bytes, jstwin rerun == check shape.
#   F9 J.3 fix loop: stub agent wrong -> right in round 2 (ok, minimized); 1 round -> fail, js dropped.
#                  84 J.4: data=value pairs (data commit t_<step> -> expression commit n_<step> parent=[data seqs], js judged on base rows).
set -u
HERE="$(cd "$(dirname "$0")/.." && pwd)"
T="${AC_KEEP:-$(mktemp -d)}"; [ -n "${AC_KEEP:-}" ] || trap 'rm -rf "$T"' EXIT; mkdir -p "$T"
pass=0; fail=0
ok() { local n="$1"; shift; if "$@" >/dev/null 2>&1; then echo "PASS $n"; pass=$((pass+1)); else echo "FAIL $n"; fail=$((fail+1)); fi; }
mkdir -p "$T/d"
python3 - "$T/d" <<'E'
import csv, random, sys
random.seed(84)
with open(f'{sys.argv[1]}/sales.csv', 'w', newline='') as f:
    w = csv.writer(f); w.writerow(['id', 'region', 'product', 'qty', 'amount'])
    for i in range(4800):
        w.writerow([i + 1, random.choice(['North', 'South', 'East', 'West']), f'P{i % 37:03d}', i % 11 + 1, round(random.random() * 1000, 2)])
with open(f'{sys.argv[1]}/regions.csv', 'w', newline='') as f:
    w = csv.writer(f); w.writerow(['region', 'manager'])
    for r in ['North', 'South', 'East', 'West']: w.writerow([r, 'M_' + r])
import os
os.makedirs(f'{sys.argv[1]}/../d5', exist_ok=True)
for k in range(160):   # 84 L.1: 160 small tables (~600 B of cells each) -> one pick each
    with open(f'{sys.argv[1]}/../d5/t{k:03d}.csv', 'w', newline='') as f:
        w = csv.writer(f); w.writerow(['k', 'name', 'val'])
        for i in range(6): w.writerow([k * 10 + i, f'item_{k:03d}_{i}', round(random.random() * 100, 2)])
E
plan() { jq -nc --arg w "$1" '{terms:[],tables:[{table:"sales_csv",where:$w}]}'; }
run() { # name where cells [question] [dir]
  [ -s "$T/$1.plan" ] || plan "$2" > "$T/$1.plan"
  PRG_ASK_NO_MODEL=1 PRG_ASK_PLAN="$T/$1.plan" PRG_ASK_CELLS="$3" PRG_ASK_OUT="$T/$1.json" COPILOT_AGENT_SESSION_ID= \
    "$HERE/prg-ask.sh" "${5:-$T/d}" "${4:-sales by region}" >/dev/null 2>"$T/$1.err"
}
flat() { python3 "$HERE/answer-cells.py" "$1" | jq -c '[.cells[]|del(.fo)]|sort_by(.q, .r, .c)'; }
check() { # name: every over-budget assertion on one run
  local n="$1" A="$T/$2.json" C D
  C="$(jq -r '.meta.commits // empty' "$A" 2>/dev/null)"; C="${C:-/nonexistent/commits.json}"; D="$(dirname "$C")"
  ok "$n.exists"   test -s "$C"
  ok "$n.meta"     jq -e '.meta.over_budget == true and (.meta.rows_total|type)=="number" and (.meta.commits|type)=="string"' "$A"
  ok "$n.ge2"      jq -e 'length >= 2' "$C"
  ok "$n.fields"   jq -e 'all(.[]; (keys - ["answer","bytes","parent","rows","seq","sha","sheet","sql","step"]) == []
                     and (keys|length) == 9 and (.parent|type)=="array" and (.step|test("^[a-z]+[0-9]*$"))) and .[-1].sheet == null
                     and ([.[].seq] == [range(1; length+1)])' "$C"
  ok "$n.names"    bash -c 'cd "$1" && jq -r ".[]|.sql, .answer" commits.json | grep -Evq "^(sql|answer)\.[0-9a-f-]{36}\.[0-9]{2}_[a-z]+[0-9]*\.(txt|json)$" && exit 1
                     jq -r ".[]|[.seq, .sql, .answer]|@tsv" commits.json | while IFS=$(printf "\t") read -r s q a; do
                       [ -s "$q" ] && [ -s "$a" ] && q0="${q#sql.}"; a0="${a#answer.}"; [ "${q0%.txt}" = "${a0%.json}" ] || exit 1; [ "${q%.txt}" != "$q" ] || exit 1
                       [ "$(printf %02d "$s")" = "$(echo "$q" | sed -E "s/.*\.([0-9]{2})_.*/\1/")" ] || exit 1; done' _ "$D"
  ok "$n.le100k"   bash -c 'cd "$1" && for f in answer.*.json; do [ "$(tr -d "\n" < "$f" | wc -c)" -le 100000 ] || exit 1; done' _ "$D"
  ok "$n.sha"      bash -c 'cd "$1" && jq -r ".[]|.sha+\"  \"+.answer" commits.json | sha256sum -c --quiet' _ "$D"
  ok "$n.bytes"    bash -c 'cd "$1" && jq -r ".[]|\"\(.bytes) \(.answer)\"" commits.json | while read -r b a; do [ "$(tr -d "\n" < "$a" | wc -c)" = "$b" ] || exit 1; done' _ "$D"
  ok "$n.ids"      bash -c 'cd "$1" && jq -r ".[]|[.seq, .step, (.parent|tojson), .answer, .sql]|@tsv" commits.json | while IFS=$(printf "\t") read -r s st p a q; do
                       jq -e --argjson s "$s" --arg st "$st" --argjson p "$p" --arg q "${q%.txt}" \
                         ".seq==\$s and .step==\$st and .parent==\$p and .sql_id==\$q and (.id|endswith(\".\"+(\$s|tostring|if length<2 then \"0\"+. else . end)))" "$a" >/dev/null || exit 1; done' _ "$D"
  for a in $(jq -r '.[].answer' "$C" 2>/dev/null); do flat "$D/$a"; done | jq -sc 'add|sort_by(.q, .r, .c)' > "$T/$n.union"
  flat "$A" > "$T/$n.v1" 2>/dev/null; [ -s "$C" ] || echo "[]" > "$T/$n.union"
  ok "$n.schema"   python3 -c 'import json,sys,glob,os,jsonschema
d,h,a=sys.argv[1:4]; C=json.load(open(h+"/schema/commits.schema.json")); S=json.load(open(h+"/schema/answer.schema.json"))
jsonschema.validate(json.load(open(d+"/commits.json")),C); jsonschema.validate(json.load(open(a)),S)
for f in glob.glob(d+"/answer.*.json"): jsonschema.validate(json.load(open(f)),S)' "$D" "$HERE" "$A"
  ok "$n.union"    cmp "$T/$n.union" "$T/$n.v1"
  # a merged commit (84 L.1) holds one statement per line: bin2md --query-loop, results split by blank lines, rows summed
  ok "$n.replay"   bash -c 'db="$(jq -r .artifacts_dir "$2")/case.prg.db"; cd "$1" && jq -r ".[]|\"\(.rows) \(.sql)\"" commits.json | while read -r r q; do
                       [ "$(bin2md --query-loop "$db" < "$q" | awk "/^\$/{n++; next} {print n\"\t\"\$0}" \
                            | jq -R "split(\"\t\")|(.[1]|fromjson) as \$c|select(\$c.r>1)|\"\(.[0]):\(\$c.r)\"" | sort -u | wc -l)" = "$r" ] || exit 1; done' _ "$D" "$A"
}
for m in groups flat; do
  run f1.$m 't."id" <= 5' $m
  ok F1.$m.v1only jq -e '.meta.commits == null' "$T/f1.$m.json"
  ok F1.$m.nofile bash -c '! ls "$(jq -r .ask_dir "$1")"/commits.json' _ "$T/f1.$m.json"
  # 84 V3.8: the same fitting ask under PRG_ASK_COMMITS_V3=1 goes through the v3 path too (not only over-budget):
  # one data commit t_filter (op rows) -> one expression commit n_filter with an ok js twin; never paged/halved; v1 cells kept
  PRG_ASK_COMMITS_V3=1 run f1v.$m 't."id" <= 5' $m
  ok F1v.$m.v3   jq -e '[.[]|{data,name,op:.op.kind,js_status}] == [{data:"value",name:"t_filter",op:"rows",js_status:"ok"},
                    {data:"ref",name:"n_filter",op:"filter",js_status:"ok"}] and .[1].parent == [1] and .[0].rows == 5 and .[1].check.rows == 5' \
                    "$(jq -r '.meta.commits // "/nonexistent"' "$T/f1v.$m.json")"
  ok F1v.$m.cells cmp <(flat "$T/f1.$m.json") <(flat "$T/f1v.$m.json")
  ok F1v.$m.schema python3 -c 'import json,sys,jsonschema; jsonschema.validate(json.load(open(sys.argv[1])), json.load(open(sys.argv[2]+"/schema/commits.schema.json")))' "$(jq -r '.meta.commits // "/nonexistent"' "$T/f1v.$m.json")" "$HERE"
  run f2.$m "t.\"region\" IN ('North','South')" $m; check F2.$m f2.$m
  run f3.$m '' $m; check F3.$m f3.$m
  PRG_ASK_EVIDENCE_K=0 run f4.$m "t.\"region\" = 'North' AND t.\"id\" <= 1200" $m "North sales, first 1200 ids"; check F4.$m f4.$m
  # 84 L.2: same ask, default PRG_ASK_EVIDENCE_K=50 -> token_stream capped to the top 50 lines (meta keeps the total)
  run f4k.$m "t.\"region\" = 'North' AND t.\"id\" <= 1200" $m "North sales, first 1200 ids"
  ok F4k.$m.cap   jq -e '(.token_stream|length) == 50 and .meta.token_stream_total > 50' "$T/f4k.$m.json"
  ok F4k.$m.cells cmp <(flat "$T/f4.$m.json") <(flat "$T/f4k.$m.json")
  # 84 L.1: 160 picks x ~600 B (one small table each) -> adjacent steps merge up to the limit: <= 2 commits, union == v1
  jq -nc '{terms:[],tables:[range(160)|{table:("t\(.|tostring|("00"+.)[-3:])_csv")}]}' > "$T/f5.$m.plan"
  PRG_ASK_MAX_PICKS=0 run f5.$m '' $m "all items" "$T/d5"; check F5.$m f5.$m
  # groups (default shape, ~115k): <= 2 commits; flat cells are ~5x bigger -> packed: commits <= ceil(v1 chars / 90k) + 1
  if [ $m = groups ]; then ok F5.$m.le2 jq -e 'length <= 2' "$(jq -r .meta.commits "$T/f5.$m.json")"
  else ok F5.$m.packed jq -e --argjson b "$(wc -c < "$T/f5.$m.json")" 'length <= (($b / 90000)|ceil) + 1' "$(jq -r .meta.commits "$T/f5.$m.json")"; fi
  ok F5.$m.picks  jq -e '(.sql|length) == 160' "$T/f5.$m.json"
  ok F4.$m.ts     jq -e '.[-1].bytes <= 100000 and ([.[].rows]|add) == 284' "$(jq -r .meta.commits "$T/f4.$m.json")"
  # 84 L.6: the same 160-table plan under the default cap -> 12 tables, the other 148 named in meta.dropped
  cp "$T/f5.$m.plan" "$T/f5c.$m.plan"; PRG_ASK_CAP_MINROWS=0 run f5c.$m '' $m "all items" "$T/d5"
  ok F5c.$m.cap   jq -e '(.sql|length) == 12 and (.meta.dropped|length) == 148 and .meta.picks_total == 160' "$T/f5c.$m.json"
  # 84 L.5 (PRG_ASK_PIN_MINROWS=0: d5 tables are 6 rows): a question naming t020.csv pins the plan (t000/t020/t040) to it; the other two -> meta.dropped
  jq -nc '{terms:[],tables:[{table:"t000_csv",where:""},{table:"t020_csv",where:""},{table:"t040_csv",where:""}]}' > "$T/f6.$m.plan"
  cp "$T/f6.$m.plan" "$T/f6o.$m.plan"
  PRG_ASK_PIN_MINROWS=0 run f6.$m '' $m "In t020.csv, what is the val of item_020_3?" "$T/d5"
  ok F6.$m.pin    jq -e '[.sql[].table] == ["t020_csv"] and (.meta.dropped|index("t000_csv")) != null' "$T/f6.$m.json"
  PRG_ASK_PIN=0 run f6o.$m '' $m "In t020.csv, what is the val of item_020_3?" "$T/d5"
  ok F6.$m.off    jq -e '[.sql[].table] | index("t000_csv") != null and index("t040_csv") != null' "$T/f6o.$m.json"
  # 84 L.7/L.8 (opt-in PRG_ASK_PUSH=1): count/total/highest over 1,200 North rows -> push-down: agg (COUNT/SUM/MAX amount) + 20-row cite
  # sorted by amount DESC; agg values == sqlite; every sql[] carries op; no commits (fits); schema-valid
  PRG_ASK_PUSH=1 run f7.$m "t.\"region\" = 'North'" $m "How many North sales are there, what is the total amount and the highest amount?"
  ok F7.$m.kinds  jq -e '[.sql[].kind] == ["agg","cite"] and .meta.commits == null and all(.sql[]; .op.kind != null)
                     and .sql[0].op == {kind:"group", table:"sales_csv", where:"t.\"region\" = '"'"'North'"'"'", keys:[],
                       aggs:[{fn:"count",col:"*"},{fn:"sum",col:"amount"},{fn:"max",col:"amount"}]}
                     and .sql[1].op.kind == "sort" and .sql[1].op.order == [{col:"amount",dir:"desc"}] and .sql[1].rows_returned == 20' "$T/f7.$m.json"
  ok F7.$m.vals   bash -c 'db="$(jq -r .artifacts_dir "$1")/case.prg.db"
                     want="$(bin2md --query "$db" "SELECT COUNT(*), SUM(t.\"amount\"), MAX(t.\"amount\") FROM \"sales_csv\" t WHERE t.\"region\" = '"'"'North'"'"'" | jq -sc "[.[]|select(.r==2)|.v]")"
                     got="$(python3 "$2/answer-cells.py" "$1" | jq -c "[.cells[]|select(.q==0 and .c>=2)|.v]")"; [ "$want" = "$got" ]' _ "$T/f7.$m.json" "$HERE"
  ok F7.$m.top    bash -c 'python3 "$2/answer-cells.py" "$1" | jq -e "[.cells[]|select(.q==1 and .col==\"amount\")|.v|tonumber] as \$a | (\$a|length)==20 and \$a == (\$a|sort|reverse)"' _ "$T/f7.$m.json" "$HERE"
  ok F7.$m.schema python3 -c 'import json,sys,jsonschema; jsonschema.validate(json.load(open(sys.argv[1])), json.load(open(sys.argv[2]+"/schema/answer.schema.json")))' "$T/f7.$m.json" "$HERE"
  ok F3.$m.pages  jq -e 'all(.[]; .step|test("^page[0-9]+$")) and ([.[].rows]|add) == 4800' "$(jq -r .meta.commits "$T/f3.$m.json")"
done
# 84 V3: commits protocol v3 (expression first, fall back to data) -- one mixed ask per cell shape
mkdir -p "$T/d8" && cp "$HERE/test/fixtures/f84.xlsx" "$T/d/sales.csv" "$T/d8/"
jq -nc '{terms:[],tables:[{table:"f84_xlsx_t",where:""},{table:"f84_xlsx_s",where:""},{table:"sales_csv",where:"t.\"region\" IN ('"'"'North'"'"','"'"'South'"'"')"},
  {table:"sales_csv",where:"t.\"region\" IN ('"'"'North'"'"','"'"'South'"'"')",agg:"COUNT(*) AS n, SUM(t.\"amount\") AS amt"}]}' > "$T/f8.plan"
for m in groups flat; do
  cp "$T/f8.plan" "$T/f8.$m.plan"; cp "$T/f8.plan" "$T/f8o.$m.plan"
  PRG_ASK_WIDE_BUDGET=1 PRG_ASK_WORKBOOK="$T/d8/f84.xlsx" PRG_ASK_COMMITS_V3=1 run f8.$m '' $m "sales North South with T and S" "$T/d8"
  C="$(jq -r '.meta.commits // "/nonexistent"' "$T/f8.$m.json")"; D="$(dirname "$C")"
  # 84 V3.7: the two xlsx-sheet picks (data=ref, no answer file) pack into ONE ref commit, op {kind:batch, ops:[2 x rows]}
  ok F8.$m.kinds  jq -e '[.[]|select(.data=="ref" and .parent==[])|.name] == ["n_rows"]
                     and ([.[]|select(.data=="ref" and .parent==[])][0] | .op.kind == "batch" and (.op.ops|length) == 2 and .check.rows == 5) and all(.[]; .op.kind != null and (.check|type)=="object")
                     and all(.[]|select(.data=="ref"); .answer == null and .bytes == null and (.name|startswith("n_")))
                     and all(.[]|select(.data=="value"); (.name|startswith("t_")) and .answer != null)
                     and ([.[]|select(.page)|.name]|unique) == ["t_filter_2"] and ([.[]|select(.step=="group")]|length) == 1' "$C"
  ok F8.$m.parent jq -e '(map({(.seq|tostring):.name})|add) as $n | [.[]|select(.step=="group")][0] as $g
                     | ($g.parent|length) > 0 and $g.op.table == $n[($g.parent[0]|tostring)] and $g.op.kind == "group"' "$C"
  ok F8.$m.check  bash -c 'db="$(jq -r .artifacts_dir "$2")/case.prg.db"; cd "$1" && jq -r ".[]|\"\(.check.rows) \(.check.sha) \(.sql)\"" commits.json | while read -r n h q; do
                       got="$(bin2md --query-loop "$db" < "$q" | awk "/^\$/{b++; next} {print b\"\t\"\$0}" | jq -R "split(\"\t\")|{b:.[0]} + (.[1]|fromjson)" \
                         | jq -sc "(map(select(.r==1))|group_by(.b)|map({key:.[0].b,value:(map({(.c|tostring):.v})|add)})|from_entries) as \$h|(\$h|[.[]|[.[]|select(.!=\"rowid\" and .!=\"_row\")]|length]|min) as \$o|map(select(.r>1 and (\$o==0 or (\$h[.b][.c|tostring]|IN(\"rowid\",\"_row\")|not))))|group_by([.b,.r])|map(sort_by(.c)|map(.v)|tojson)|sort|\"[\"+join(\",\")+\"]\"" | jq -r .)"
                       [ "$(printf %s "$got" | sha256sum | cut -c1-64)" = "$h" ] && [ "$(jq "length" <<<"$got")" = "$n" ] || exit 1; done' _ "$D" "$T/f8.$m.json"
  ok F8.$m.sha    node -e 'const c=require(process.argv[1]),H=(x)=>require("crypto").createHash("sha256").update(x).digest("hex"),fs=require("fs"),p=require("path");
                     const k=(v)=>Array.isArray(v)?`[${v.map(k).join(",")}]`:v&&typeof v==="object"?`{${Object.keys(v).sort().map((x)=>`${JSON.stringify(x)}:${k(v[x])}`).join(",")}}`:JSON.stringify(v??null);
                     for(const e of c){if(e.sha!==H(k(e.op)+e.src_sha))process.exit(1);if(e.data==="value"&&(e.src_sha!==e.check.sha||e.answer_sha!==H(fs.readFileSync(p.join(p.dirname(process.argv[1]),e.answer)))))process.exit(1)}' "$C"
  ok F8.$m.schema python3 -c 'import json,sys,jsonschema; jsonschema.validate(json.load(open(sys.argv[1])), json.load(open(sys.argv[2]+"/schema/commits.schema.json")))' "$C" "$HERE"
  ok F8.$m.union  bash -c 'for a in $(jq -r ".[]|select(.data==\"value\")|.answer" "$1"); do python3 "$3/answer-cells.py" "$2/$a" | jq -c ".cells[]|del(.fo)"; done | jq -sc "sort_by(.q,.r,.c)" > "$4.u8"
                     python3 "$3/answer-cells.py" "$5" | jq -c "[.cells[]|del(.fo)|select(.src==\"sales_csv\")]|sort_by(.q,.r,.c)" | cmp - "$4.u8"' _ "$C" "$D" "$HERE" "$T/f8.$m" "$T/f8.$m.json"
  # 84 J.2/J.3 (v3.1): every commit has js_status; no model -> op{} template twins: all ok but the cite (none);
  # js_bytes == bytes(js); jstwin re-run on the commit's input (db table | shipped rows) gives check.rows rows x check.cols
  # (84 V3.8: a batch commit's input = every member op's table; its twin is the member templates under the union header)
  ok F8.$m.js     jq -e 'all(.[]; .js_status|IN("ok","fail","none")) and ([.[]|select(.js_status!="ok" and .op.kind!="batch")|.step]|unique == ["filter"])
                     and all(.[]|select(.js_status=="ok"); (.js|type)=="string" and .js_bytes == (.js|utf8bytelength))' "$C"
  # 84 V3.8: the V3.7 ref batch (2 sheet picks) is twinned too -- member templates under the union header, js ok
  ok F8.$m.jsbatch jq -e '[.[]|select(.op.kind=="batch")] | length >= 1 and all(.js_status == "ok" and (.js|type) == "string")' "$C"
  ok F8.$m.jsrun  node -e 'const [c,d,db]=process.argv.slice(1),L=require(c),{execFileSync:x}=require("child_process"),p=require("path"),fs=require("fs"),{cellRows}=require(d+"/ask-js.js");
                     const q=(t)=>{const h=[],m=new Map;for(const l of x("bin2md",["--query",db,`SELECT * FROM "${t}"`],{maxBuffer:1<<30}).toString().split("\n").filter(Boolean)){const o=JSON.parse(l);if(o.r==1)h[o.c-1]=o.v;else{if(!m.has(o.r))m.set(o.r,[]);m.get(o.r)[o.c-1]=isNaN(o.v)?o.v:+o.v}}return[h,...m.values()]};
                     const own=(es)=>cellRows(es.flatMap((e)=>JSON.parse(x("python3",[d+"/answer-cells.py",p.join(p.dirname(c),e.answer)],{maxBuffer:1<<30}).toString()).cells));
                     for(const e of L.filter((e)=>e.js_status=="ok")){const inp={};for(const n of [...new Set(e.op.kind=="batch"?e.op.ops.flatMap((o)=>[].concat(o.table)):[].concat(e.op.table))]){const r=L.find((l)=>l.name==n);inp[n]=r?(r.data=="ref"?q(r.input[0].table):own(r.name==e.name?[e]:L.filter((l)=>l.name==n))):q(n)}
                       const o=JSON.parse(x("node",[d+"/jstwin.js"],{input:JSON.stringify({js:e.js,input:inp}),maxBuffer:1<<30}));if(o.length-1!==e.check.rows||o[0].length!==e.check.cols.length)process.exit(1)}' "$C" "$HERE" "$(jq -r .artifacts_dir "$T/f8.$m.json")/case.prg.db"
  # 84 J.4 (J4 data=value): every base value family (pages share t_<step>) = data commit(s) op {rows, t_<step>} THEN ONE
  # expression commit {data:ref, n_<step>, parent:[the family's seqs], op over t_<step>, js_status}; the filter family's js is
  # ok and, re-run here by jstwin.js on the rows the data answer files ship (header = check.cols), == check{rows,sha}
  ok F8.$m.j4pair jq -e '. as $c | [.[]|select(.data=="value" and .step!="group")] as $d | ($d|map(.name)|unique) as $fam | ($fam|length) == 2
                     and all($d[]; .op == {kind:"rows", table:.name})
                     and all($fam[] as $t | [$c[]|select(.data=="ref" and .op.table==$t and .parent!=[])] | length == 1; .)
                     and all($c[]|select(.data=="ref" and .parent!=[]); . as $e | ("t_"+(.name|ltrimstr("n_"))) as $t
                       | .parent == [$d[]|select(.name==$t)|.seq] and .seq == ((.parent|max)+1) and (.js_status|IN("ok","fail","none"))
                       and ((.js_status=="ok") == (.js != null)) and (.js == null or .js_bytes == (.js|utf8bytelength)))
                     and ([$c[]|select(.data=="ref" and .parent!=[])|select(.op.kind=="filter")|.js_status] == ["ok"])
                     and ([$c[]|select(.step=="group")][0].parent|all(.[]; . as $p | $d|any(.[]; .seq==$p)))' "$C"
  ok F8.$m.j4js   node -e 'const fs=require("fs"),p=require("path"),cp=require("child_process"),H=(x)=>require("crypto").createHash("sha256").update(x).digest("hex");
                     const C=process.argv[1],D=p.dirname(C),c=JSON.parse(fs.readFileSync(C)),here=process.argv[2];
                     const k=(v)=>Array.isArray(v)?`[${v.map(k).join(",")}]`:v&&typeof v==="object"?`{${Object.keys(v).sort().map((x)=>`${JSON.stringify(x)}:${k(v[x])}`).join(",")}}`:JSON.stringify(v??null);
                     const ty=(v)=>typeof v==="string"&&/^-?\d+(\.\d+)?([eE][+-]?\d+)?$/.test(v)?Number(v):v??null;
                     let n=0;for(const e of c.filter((e)=>e.js&&e.parent.length&&e.data=="ref")){const t=e.op.table,cols=e.check.cols,rows=[];
                       for(const d of c.filter((d)=>e.parent.includes(d.seq))){const cells=JSON.parse(cp.execFileSync("python3",[here+"/answer-cells.py",p.join(D,d.answer)],{maxBuffer:1<<30})).cells;
                         const m=new Map();for(const x of cells){const col=x.col==="_row"?"rowid":x.col;if(!m.has(x.r))m.set(x.r,{});m.get(x.r)[col]=x.v}
                         for(const r of [...m.keys()].sort((a,b)=>a-b))rows.push(cols.map((cn)=>m.get(r)[cn]??null))}
                       const out=JSON.parse(cp.execFileSync("node",[here+"/jstwin.js"],{input:JSON.stringify({js:e.js,input:{[t]:[cols,...rows.map((r)=>r.map(ty))]}}),maxBuffer:1<<30}));
                       if(JSON.stringify(out[0])!==JSON.stringify(cols)||out.length-1!==e.check.rows)process.exit(1);
                       const rs=out.slice(1).map((r)=>k(r.map((v)=>v==null?null:String(v)))).sort();if(H(`[${rs.join(",")}]`)!==e.check.sha)process.exit(1);n++}
                     process.exit(n>0?0:1)' "$C" "$HERE"
  # J.4 opt-out: PRG_ASK_COMMITS_J4=0 is the plain V3.1 log (no expression commits)
  cp "$T/f8.plan" "$T/f8n.$m.plan"
  PRG_ASK_COMMITS_J4=0 PRG_ASK_WIDE_BUDGET=1 PRG_ASK_WORKBOOK="$T/d8/f84.xlsx" PRG_ASK_COMMITS_V3=1 run f8n.$m '' $m "sales North South with T and S" "$T/d8"
  ok F8n.$m.off   jq -e '[.[]|select(.data=="ref")|.name] == ["n_rows"]' "$(jq -r '.meta.commits // "/nonexistent"' "$T/f8n.$m.json")"
  # D5: the same ask without the flag is a plain v2 log (every commit a values commit with its answer file)
  PRG_ASK_WIDE_BUDGET=1 PRG_ASK_WORKBOOK="$T/d8/f84.xlsx" run f8o.$m '' $m "sales North South with T and S" "$T/d8"; check F8o.$m f8o.$m
done
# 84 J.3 fix loop (model-free stub agent): round 1 returns a wrong twin, round 2 a right one with a comment and spaces
# -> js_status ok after 2 rounds, js minimized (no comment/newline); PRG_ASK_JS_ROUNDS=1 -> fail, js dropped
cat > "$T/agent.sh" <<'S'
#!/usr/bin/env bash
p="$(cat)"; n=$(cat "$AGENT_N" 2>/dev/null || echo 0); echo $((n+1)) > "$AGENT_N"
js='i=>[["bad"]]'; [ "$n" = 0 ] || js='i => { // twin
  const k = Object.keys(i)[0];
  return [i[k][0], ...i[k].slice(1)]
}'
jq -nc --arg js "$js" '{items:[$ARGS.positional[]|{id:., js:$js}]}' --args $(grep '^ITEMS ' <<<"$p" | cut -c7- | jq -r '.[].id')
S
chmod +x "$T/agent.sh"
for r in 3 1; do
  jq '.meta.commits = null' "$T/f8.flat.json" > "$T/f9.$r.json"; mkdir -p "$T/f9.$r"; rm -f "$T/f9.$r.n"
  AGENT_N="$T/f9.$r.n" PRG_ASK_JS_LLM="$T/agent.sh" PRG_ASK_JS_ROUNDS=$r PRG_ASK_COMMITS_V3=1 PRG_ASK_WORKBOOK="$T/d8/f84.xlsx" \
    node "$HERE/ask-commits.js" "$T/f9.$r.json" "$T/f9.$r" >/dev/null 2>"$T/f9.$r.err"
done
ok F9.fixloop   jq -e '[.[]|select((.step|test("^page|rows")) and .op.kind!="batch")] | length > 2 and all(.js_status == "ok" and (.js|test("//|\n")|not) and .js_bytes < 70)' "$T/f9.3/commits.json"
# group twin stays red under the generic stub -> it uses all 3 rounds; 1 batched agent call per round
ok F9.rounds    bash -c 'grep -q "by agent (3 rounds)" "$1.err" && [ "$(cat "$1.n")" = 3 ] && [ "$(cat "$2.n")" = 1 ]' _ "$T/f9.3" "$T/f9.1"
ok F9.fail      jq -e '[.[]|select(.js_status=="fail")] | length > 2 and all(.js == null and .js_bytes == null)' "$T/f9.1/commits.json"
echo "assert-commits: $pass pass, $fail fail"
[ "$fail" = 0 ]

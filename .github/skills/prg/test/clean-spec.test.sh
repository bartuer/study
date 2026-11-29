#!/usr/bin/env bash
# 115 C.1/C.2 clean spec: model-free checks (a hand spec stands in for the model call) +, with --live, ONE real call.
#  1. prg-silo corpus: no spec -> .built spec=none; a spec in DIR -> rebuild with --clean-spec, .built spec=<sha>,
#     clean.prg.json applied, the spec NOT linked into OUT; spec removed -> rebuild back to spec=none.
#  2. clean-spec.sh: matching h -> CACHED, 0 model calls (PRG_LLM_CALLS_LOG stays empty); small folder -> SKIP.
#  3. prg-ask plan prompt carries the CLEAN SPEC line (<= 2000 B, 119 E.4) and answer.json meta.clean (INDEX record).
#  --live: clean-spec.sh --force on the 100k fixture -> WROTE, validate.py OK, <= 1 KB, then CACHED with 0 calls.
set -uo pipefail
H="$(cd "$(dirname "$0")/.." && pwd)"; GEN="$H/../../../bench/gen/rare-tail-xlsx.py"
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT; export PURL_HOME="$T/purl"; unset COPILOT_AGENT_SESSION_ID
F=0; ok() { echo "PASS $1"; }; bad() { echo "FAIL $1"; F=$((F+1)); }
(cd "$T" && python3 "$GEN" 100000 f >/dev/null) || { echo "FAIL generator"; exit 1; }
O=$("$H/prg-silo.sh" corpus "$T/f" 2>/dev/null); grep -qx spec=none "$O/.built" && ok "build no spec: spec=none" || bad "spec=none"
HS=$(sha256sum "$O/schema.prg.json" | cut -c1-16); HK=$("$H/clean-spec.sh" "$T/f" --key)   # 119 E.5: key = schema+join+prompt+model
[ "$HK" != "$HS" ] && [ "$(PRG_LLM_MODEL=other-model "$H/clean-spec.sh" "$T/f" --key)" != "$HK" ] && ok "spec key covers join/prompt/model (119 E.5)" || bad "spec key = schema only"
printf '{"h":"%s","k":[["customers_xlsx_customers.customer__key","orders_xlsx_orders.customer__key","1:n"]],"i":[["orders_xlsx_orders",["customer__key"]]],"g":[["orders_xlsx_orders",["order_id__key"]]],"n":"join on __key; sum amount__num"}' "$HK" > "$T/f/clean.spec.json"
python3 "$H/schema/validate.py" --clean-spec "$T/f/clean.spec.json" >/dev/null && ok "hand spec validates" || bad "hand spec invalid"
O=$("$H/prg-silo.sh" corpus "$T/f" 2>/dev/null)
grep -q "^spec=$(sha256sum "$T/f/clean.spec.json" | cut -c1-16)$" "$O/.built" && ok "spec in build key" || bad "spec not in .built: $(cat "$O/.built")"
[ "$(jq -r '.indexes' "$O/clean.prg.json" 2>/dev/null)" = 1 ] && ok "bin2md applied spec (1 index)" || bad "clean.prg.json: $(head -c 200 "$O/clean.prg.json" 2>/dev/null)"
[ ! -e "$O/clean.spec.json" ] && ok "spec not linked into OUT" || bad "spec linked into OUT"
[ "$(sha256sum "$O/schema.prg.json" | cut -c1-16)" = "$HS" ] && ok "schema hash stable under spec" || bad "schema hash moved"
[ "$("$H/clean-spec.sh" "$T/f" --key)" = "$HK" ] && ok "spec key stable under spec" || bad "spec key moved under spec"
export PRG_LLM_CALLS_LOG="$T/calls"; : > "$PRG_LLM_CALLS_LOG"
L=$("$H/clean-spec.sh" "$T/f"); case "$L" in "clean-spec: CACHED"*calls=0*) ok "cached";; *) bad "cache: $L";; esac
[ ! -s "$PRG_LLM_CALLS_LOG" ] && ok "cached = 0 model calls" || bad "cached run made calls"
# 119 E.5 reject fixture: a fake model returning n > 300 chars (schema maxLength) -> REJECT, exit 6, spec untouched,
# meta {rejected:true} (honest arm label: was only a stderr line).
printf '#!/bin/sh\ncat >/dev/null; echo %s\n' "'{\"n\":\"$(printf 'x%.0s' $(seq 400))\"}'" > "$T/fake-llm"; chmod +x "$T/fake-llm"
cp "$T/f/clean.spec.json" "$T/spec0"; rm -f "$T/f/.clean-spec.meta.jsonl"
L=$(CLEAN_SPEC_LLM="$T/fake-llm" "$H/clean-spec.sh" "$T/f" --force 2>/dev/null); rc=$?
tail -1 "$T/f/.clean-spec.meta.jsonl" 2>/dev/null > "$T/meta.json"
[ "$rc" = 6 ] && case "$L" in "clean-spec: REJECT"*) true;; *) false;; esac && jq -e .rejected "$T/meta.json" >/dev/null && cmp -s "$T/spec0" "$T/f/clean.spec.json" \
  && ok "reject: exit 6, REJECT label, meta rejected:true, spec kept" || bad "reject rc=$rc L=$L meta=$(cat "$T/meta.json")"
mkdir -p "$T/s"; cp "$T/f/customers.xlsx" "$T/s/"
L=$("$H/clean-spec.sh" "$T/s"); case "$L" in "clean-spec: SKIP"*) ok "small folder SKIP (G4)";; *) bad "small: $L";; esac
P=$("$H/clean-spec.sh" "$T/f" --dry --force 2>/dev/null | wc -c); rc=${PIPESTATUS[0]}; [ "$rc" = 0 ] && [ "$P" -gt 0 ] && [ "$P" -lt 4000 ] && ok "spec prompt $P B rc=$rc (no cells; 117 S.3 cap = p90 x1.5 ~6.7 KB on the tune set)" || bad "prompt $P B rc=$rc (115/D 0abe01: optional grep under pipefail)"
P=$("$H/clean-spec.sh" "$T/s" --dry --force 2>/dev/null | wc -c); rc=${PIPESTATUS[0]}; [ "$rc" = 0 ] && [ "$P" -gt 0 ] && ok "dry, 0 refused cols: rc=0 $P B" || bad "dry with 0 refused cols rc=$rc $P B (115/D 0abe01)"
# 117 B.1: a sqlname > ALIAS_MIN shows as T<n> and maps back (bare, "T<n>.col", u lists); 95 chars validates
# (schema cap 127); the model's over-1KB spec is trimmed n,g,u,... to <= 1024 B.  117 B.2: prompt <= 6 KB.
LN=$(printf 'strategickpidrilldownrecordsdetails_a_docx_strategic_kpi_drilldown_records_details_part_1x%.0s' 1 | cut -c1-95)
printf '{"T1":"%s","T2":"short_t"}' "$LN" > "$T/map"
printf '{"h":"0123456789abcdef","t":[["T1","mo","date"]],"k":[["T1.id__key","T2.id__key","1:n"]],"u":[["v__all",["T1","T2"]]],"n":"T12 stays"}' > "$T/sp"
python3 "$H/clean-spec-prompt.py" back "$T/map" "$T/sp" 2>/dev/null
jq -e --arg l "$LN" '.t[0][0]==$l and .k[0][0]==($l+".id__key") and .k[0][1]=="short_t.id__key" and .u[0][1]==[$l,"short_t"] and .n=="T12 stays"' "$T/sp" >/dev/null \
  && ok "alias map-back (95-char name)" || bad "map-back: $(cat "$T/sp")"
python3 "$H/schema/validate.py" --clean-spec "$T/sp" >/dev/null && ok "95-char id validates (cap 127)" || bad "95-char id rejected by schema"
python3 - "$T/sp" <<'PY'
import json,sys; s=json.load(open(sys.argv[1])); s["n"]="x"*190; s["g"]=[[s["t"][0][0],["a"]]]*6; json.dump(s,open(sys.argv[1],"w"))
PY
TR=$(python3 "$H/clean-spec-prompt.py" back "$T/map" "$T/sp" 2>&1); [ "$(wc -c <"$T/sp")" -le 1024 ] && [ -n "$TR" ] && jq -e .t "$T/sp" >/dev/null \
  && ok "trim to <= 1 KB ($TR)" || bad "trim: $(wc -c <"$T/sp") B '$TR'"
# 2c. 117 S.3 post-validator (model-free): bad k (n_shared=0, no column) and a num retype of a kept k endpoint are
#     dropped + logged; the good k, its index and an unrelated date retype stay byte-identical in t/u/k/i otherwise.
O=$("$H/prg-silo.sh" corpus "$T/f" 2>/dev/null)
printf '{"h":"x","k":[["customers_xlsx_customers.customer__key","orders_xlsx_orders.customer__key","1:n"],["customers_xlsx_customers.region","orders_xlsx_orders.amount__num","1:n"],["customers_xlsx_customers.nope","orders_xlsx_orders.customer__key","1:n"]],"t":[["orders_xlsx_orders","customer__key","num"],["orders_xlsx_orders","order_day","date"]],"i":[["orders_xlsx_orders",["customer__key"]]]}' > "$T/pv"; : > "$T/pvd"
D=$(python3 "$H/clean-spec-prompt.py" post "$O" "$T/pv" "$T/pvd" 2>&1)
[ "$D" = dropped=3 ] && [ "$(wc -l <"$T/pvd")" = 3 ] && jq -e '(.k|length)==1 and .t==[["orders_xlsx_orders","order_day","date"]] and (.i|length)==1' "$T/pv" >/dev/null \
  && ok "post-validator drops 3 (n_shared=0, no column, endpoint retype)" || bad "post: $D $(cat "$T/pv")"
printf '{"h":"x","k":[["customers_xlsx_customers.customer__key","orders_xlsx_orders.customer__key","1:n"]],"i":[["orders_xlsx_orders",["customer__key"]]],"u":[["orders_xlsx_orders","amount__num","usd"]]}' > "$T/pv"; cp "$T/pv" "$T/pv0"; : > "$T/pvd"
python3 "$H/clean-spec-prompt.py" post "$O" "$T/pv" "$T/pvd" 2>/dev/null; cmp -s "$T/pv" "$T/pv0" && [ ! -s "$T/pvd" ] && ok "post-validator: good spec unchanged" || bad "good spec changed: $(cat "$T/pv")"
# 2d. bin2md 15 C.4 (117 Z.1 RC3, model-free): on wide-messy the prompt's mixed-date list is exactly the column with
#     no __dt/__start twin (order_date), and post drops a t date on a column whose twin exists (ship_date has __dt,
#     the targets period column has __start/__end) -- a bin2md t replace would null the twin's d/m/y parse.
python3 "$H/../../../bench/gen/wide-messy-xlsx.py" 3000 "$T/w" 7 >/dev/null 2>&1
OW=$("$H/prg-silo.sh" corpus "$T/w" 2>/dev/null)
python3 "$H/clean-spec-prompt.py" prompt "$OW" "$T/wmap" 2>/dev/null | grep -qx '== mixed/untyped date columns (no __dt twin: these, and only these, take t date) == orders_xlsx_orders.order_date' \
  && ok "mixed date list = order_date only" || bad "mixed date list"
printf '{"h":"x","t":[["orders_xlsx_orders","ship_date","date"],["orders_xlsx_orders","order_date","date"],["targets_xlsx_targets","customer","date"]],"i":[["orders_xlsx_orders",["customer__key","order_date__dt"]]]}' > "$T/tw"; : > "$T/twd"
D=$(python3 "$H/clean-spec-prompt.py" post "$OW" "$T/tw" "$T/twd" 2>&1)
[ "$D" = dropped=2 ] && jq -e '.t==[["orders_xlsx_orders","order_date","date"]] and .i==[["orders_xlsx_orders",["customer__key","order_date__dt"]]]' "$T/tw" >/dev/null \
  && ok "post drops t on an existing twin (2), keeps the mixed t + composite i" || bad "twin drop: $D $(cat "$T/tw")"
# 15 C.2-C.4: seed-7 mixed dates, composite key/date index and ask-local twin visibility.
WG="$H/../../../bench/gen/wide-messy-xlsx.py"
python3 "$WG" 100000 "$T/wide" 7 >/dev/null || { bad "wide fixture generator"; exit 1; }
WO=$("$H/prg-silo.sh" corpus "$T/wide" 2>/dev/null)
WH=$(sha256sum "$WO/schema.prg.json" | cut -c1-16)
python3 "$H/clean-spec-prompt.py" prompt "$WO" "$T/wmap" > "$T/wprompt"
# bin2md 12 J.2 (8cf4f9e): bin2md itself parses the mixed Order Date (iso/serial/`Jan 5, 2025`/`5 Jan 2025`/T-clock)
# into order_date__dt on 100k (0 non-ISO twins, measured cj03 plan 15), so the prompt now shows DT, no mixed target.
grep -q 'order_date date DT' "$T/wprompt" && grep -q 'ship_date .*DT' "$T/wprompt" && ! grep -q 'mixed/untyped: order_date ' "$T/wprompt" \
  && ok "wide prompt: order_date + Ship Date twins exist (bin2md J.2), no retype target" || bad "wide prompt targets"
printf '{"h":"%s","t":[["orders_xlsx_orders","order_date","date"],["orders_xlsx_orders","ship_date","date"],["orders_xlsx_orders","due_date","date"]],"i":[["orders_xlsx_orders",["customer__key","ship_date__dt"]]]}' "$WH" > "$T/wpv"
python3 "$H/clean-spec-prompt.py" post "$WO" "$T/wpv" "$T/wdrops" 2>/dev/null
jq -e '(.t // [])==[] and .i==[["orders_xlsx_orders",["customer__key","ship_date__dt"]]]' "$T/wpv" >/dev/null \
  && ok "wide spec: every t on an existing __dt twin dropped, composite index kept" || bad "wide spec: $(cat "$T/wpv")"
[ "$(wc -c < "$T/wpv")" -le 1024 ] && ok "wide spec <= 1 KB" || bad "wide spec over 1 KB"
cp "$T/wpv" "$T/wide/clean.spec.json"; WO=$("$H/prg-silo.sh" corpus "$T/wide" 2>/dev/null)
python3 "$H/ask-twins.py" schema "$WO" > "$T/wsql"
grep -q '"order_date__dt" TEXT' "$T/wsql" && [ "$(sha256sum "$WO/schema.prg.json" | cut -c1-16)" = "$WH" ] \
  && ok "wide SQLT sees spec twin, schema hash unchanged" || bad "wide twin visibility/hash"
# 3. prg-ask: prompt line + meta.clean (needs the model for the plan; skipped when the proxy is down)
if "$H/prg-llm.sh" --probe >/dev/null 2>&1; then
  A=$(PRG_ASK_KEEP_MP=1 "$H/prg-ask.sh" "$T/f" "total Amount per Region (orders joined to customers)" 2>"$T/err")
  grep -q 'prg-ask INDEX: orders_xlsx_orders(customer__key) built' "$T/err" && ok "INDEX line" || bad "no INDEX line"
  jq -e '.meta.clean.indexes==1' <<<"$A" >/dev/null && ok "meta.clean" || bad "meta.clean missing"
  grep -q '| INDEX |' "$(jq -r .ask_dir <<<"$A")/summary.md" 2>/dev/null && ok "summary INDEX row" || echo "SKIP summary row (ask dir gone)"
else echo "SKIP prg-ask (no model proxy)"; fi
rm "$T/f/clean.spec.json"; O=$("$H/prg-silo.sh" corpus "$T/f" 2>/dev/null)
grep -qx spec=none "$O/.built" && [ ! -e "$O/clean.prg.json" ] && ok "spec removed -> rebuilt without" || bad "removal not rebuilt"
if [ "${1:-}" = --live ]; then
  : > "$PRG_LLM_CALLS_LOG"; L=$("$H/clean-spec.sh" "$T/f" --force); echo "  $L"
  case "$L" in "clean-spec: WROTE"*) ok "live WROTE";; *) bad "live: $L";; esac
  python3 "$H/schema/validate.py" --clean-spec "$T/f/clean.spec.json" >/dev/null && ok "live spec validates" || bad "live spec invalid"
  [ "$(wc -c < "$T/f/clean.spec.json")" -le 1024 ] && ok "live spec <= 1 KB" || bad "live spec > 1 KB"
  N1=$(wc -l < "$PRG_LLM_CALLS_LOG"); "$H/clean-spec.sh" "$T/f" >/dev/null; N2=$(wc -l < "$PRG_LLM_CALLS_LOG")
  [ "$N1" = "$N2" ] && ok "live 2nd run 0 calls ($N1 total)" || bad "2nd run calls $N1 -> $N2"
fi
[ $F = 0 ] && echo "ALL PASS" || { echo "$F FAIL"; exit 1; }

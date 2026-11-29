#!/usr/bin/env bash
# 115 U.3 (F3): validate.py --clean-spec --db CASE.prg.db rejects a k edge whose two key columns share 0 sampled values
# (reason "k:no_overlap"); a k edge with shared values and a composite edge with shared tuples stay OK; and
# clean-spec.sh passes --db to validate (so a model spec with such an edge is not written).  Model-free.
#   fixture: customers.csv (customer, region, acv_range) + orders.csv (order_id, customer, amount) via bin2md --corpus.
set -uo pipefail
export LC_ALL=C
H="$(cd "$(dirname "$0")/.." && pwd)"; V="$H/schema/validate.py"
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
F=0; ok() { echo "PASS $1"; }; bad() { echo "FAIL $1"; F=$((F+1)); }
command -v bin2md >/dev/null || { echo "SKIP no bin2md"; exit 2; }
mkdir -p "$T/c"
{ echo "customer,region,acv_range"; for i in $(seq 1 40); do echo "Customer $i,R$((i%4)),\$$((i*1000))-\$$((i*1000+999))"; done; } > "$T/c/customers.csv"
{ echo "order_id,customer,amount"; for i in $(seq 1 120); do echo "O$i,Customer $(( (i%40)+1 )),$((i*7))"; done; } > "$T/c/orders.csv"
(cd "$T/c" && bin2md --corpus . >/dev/null 2>"$T/err") || { echo "FAIL corpus: $(head -c 200 "$T/err")"; exit 1; }
DB="$T/c/case.prg.db"; S="$T/c/schema.prg.json"
CT=$(jq -r '.tables[]|select(.file|test("customers"))|.sqlname' "$S"); OT=$(jq -r '.tables[]|select(.file|test("orders"))|.sqlname' "$S")
[ -n "$CT" ] && [ -n "$OT" ] || { echo "FAIL tables: $CT / $OT"; exit 1; }
spec() { printf '{"h":"00000000","k":[%s]}' "$1" > "$T/s.json"; }
# 1. the bad edge (the 115.T shape: customer key <-> acv_range key, 0 shared) -> REJECT k:no_overlap
spec "[\"$CT.customer\",\"$OT.order_id\",\"1:n\"]"
R=$(python3 "$V" --clean-spec --db "$DB" "$T/s.json"); rc=$?
[ $rc = 1 ] && grep -q 'k:no_overlap' <<<"$R" && ok "0-overlap k edge -> REJECT k:no_overlap" || bad "bad edge: rc=$rc $R"
# 2. the good edge -> OK
spec "[\"$CT.customer\",\"$OT.customer\",\"1:n\"]"
R=$(python3 "$V" --clean-spec --db "$DB" "$T/s.json"); rc=$?
[ $rc = 0 ] && ok "shared-value k edge -> OK" || bad "good edge: rc=$rc $R"
# 3. mixed: good + bad -> REJECT names only the bad one (/k/1)
spec "[\"$CT.customer\",\"$OT.customer\",\"1:n\"],[\"$CT.acv_range\",\"$OT.customer\",\"1:n\"]"
R=$(python3 "$V" --clean-spec --db "$DB" "$T/s.json")
grep -q '/k/1: k:no_overlap' <<<"$R" && ! grep -q '/k/0' <<<"$R" && ok "mixed spec: only /k/1 rejected" || bad "mixed: $R"
# 4. composite edge with shared tuples -> OK; the same columns swapped (0 shared tuples) -> REJECT
spec "[\"$CT.customer+region\",\"$CT.customer+region\",\"1:1\"]"
python3 "$V" --clean-spec --db "$DB" "$T/s.json" >/dev/null && ok "composite shared tuple -> OK" || bad "composite good rejected"
spec "[\"$CT.customer+region\",\"$CT.region+customer\",\"1:1\"]"
R=$(python3 "$V" --clean-spec --db "$DB" "$T/s.json"); grep -q k:no_overlap <<<"$R" && ok "composite 0 tuples -> k:no_overlap" || bad "composite bad accepted"
# 5. without --db the old contract holds (no value check): the bad edge validates
spec "[\"$CT.customer\",\"$OT.order_id\",\"1:n\"]"
python3 "$V" --clean-spec "$T/s.json" >/dev/null && ok "no --db: unchanged contract" || bad "no --db rejected"
# 6. a side the db lacks (unknown table) is not a k:no_overlap (k_semantic owns it with --schema)
spec "[\"nope_t.customer\",\"$OT.customer\",\"1:n\"]"
R=$(python3 "$V" --clean-spec --schema "$S" --db "$DB" "$T/s.json"); grep -q 'unknown table' <<<"$R" && ! grep -q no_overlap <<<"$R" \
  && ok "unknown table -> k_semantic reason, not no_overlap" || bad "unknown: $R"
# 7. clean-spec.sh wires --db into its validate call
grep -q -- '--db "\$OUT/case.prg.db"' "$H/clean-spec.sh" && ok "clean-spec.sh validates with --db" || bad "clean-spec.sh not wired"
echo "clean-spec-overlap-115u: $((7-F))/7"; [ $F = 0 ]

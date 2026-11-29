#!/usr/bin/env bash
# 113/A.10: plan-on-gd.jq builds {table:{col:{n,v?}}} from the GD probe rows; a <=12-value text col carries v
# (plan-on-agg pivots it).  Pre-A.10 the inline jq errored on every table -> GD {} -> cd21 no per-criterion avg.
set -u; HERE="$(cd "$(dirname "$0")/.." && pwd)"; F="$HERE/test/fixtures/plan-on-gd-a10"; pass=0; fail=0
ok(){ if eval "$2"; then echo "PASS $1"; pass=$((pass+1)); else echo "FAIL $1"; fail=$((fail+1)); fi; }
G="$(jq -sc --arg t m --argjson g '{"o":{"x":{"n":3}}}' -f "$HERE/jq/plan-on-gd.jq" "$F/mystery.raw")"
ok "gd.rc"        '[ -n "$G" ]'
ok "gd.crit.v6"   '[ "$(jq -c ".m.crit.v|length" <<<"$G")" = 6 ]'
ok "gd.crit.n"    '[ "$(jq -c ".m.crit.n" <<<"$G")" = 6 ]'
ok "gd.shop.nov"  '[ "$(jq -c ".m.shop_ref|[.n, has(\"v\")]" <<<"$G")" = "[50,false]" ]'
ok "gd.keeps.g"   '[ "$(jq -c ".o.x.n" <<<"$G")" = 3 ]'
echo "plan-on-gd: $pass pass, $fail fail"; [ "$fail" = 0 ]

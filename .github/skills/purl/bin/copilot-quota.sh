#!/usr/bin/env bash
# copilot-quota.sh -- my Copilot quota + AI spend as ONE JSON object (plan 106 W).
#
# User 2026-10-19: "create the recipe or script to query https://aka.ms/MyAISpend and
# https://copilot.github.microsoft.com get quota and my spend in simple JSON response".
#
# Two sources, both measured 2026-10-19 on cj08 WSL:
#   github     GET api.github.com/copilot_internal/user with the Copilot CLI's gho_ token
#              (~/.copilot/config.json authTokens[lastLoggedInUser]) -> premium_interactions
#              used / entitlement / reset (the fleet-shared GitHub login, real time).
#   myaispend  aka.ms/MyAISpend = Power BI app 8be2db21 "AI Usage and Impact", report
#              "Personal Usage V2" 4a461dc0 (dataset 01071e5a).  The REST executeQueries API
#              answers PowerBIEntityNotFound (viewers lack Build), so this replays what the web
#              UI sends: {cluster}/explore/reports/{id}/modelsAndExploration -> modelId, then
#              POST {cluster}/explore/querydata with the report's own measures (MeasuresTable
#              Spend 7d / 28d / MTD, ModelMetadata.ModelDisplayName).  Token: fleet-token.sh powerbi.
#   NOT used   copilot.github.microsoft.com: /api/* answers 403 "Entra-authenticated API is not
#              available in this deployment" even to a bearer for its own app id, /api/client/*
#              wants a browser session cookie -- no headless path.
#
# The $ limit is not served by either API: COPILOT_LIMIT_USD (default 2000 = the Oct 2026 MS
# employee limit, "AI-Accelerated Engineering Issue #29", 1 AI Credit = $0.01).
#
# Usage: bin/copilot-quota.sh [--github-only|--spend-only]
# Exit:  0 both parts ok · 1 a part failed (its key carries {"error": ...}) · 2 bad args
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"   # purl/bin: self-contained, no repo-root bin/
REPORT=4a461dc0-7034-498e-97b9-000907fea5c5
DATASET=01071e5a-406b-4ff2-a4ea-495176c01791
APP=8be2db21-d297-485b-a01b-6a03fbf6fbd1
LIMIT="${COPILOT_LIMIT_USD:-2000}"
want_gh=1 want_pb=1
case "${1:-}" in
  "") ;; --github-only) want_pb=0 ;; --spend-only) want_gh=0 ;;
  *) echo "usage: $0 [--github-only|--spend-only]" >&2; exit 2 ;;
esac
rc=0
err() { jq -cn --arg e "$1" '{error:$e}'; rc=1; }

github() {
  local cfg="${COPILOT_CONFIG:-$HOME/.copilot/config.json}" tok="${GH_COPILOT_TOKEN:-}" body
  [ -n "$tok" ] || tok="$(grep -v '^//' "$cfg" 2>/dev/null | jq -r '.lastLoggedInUser as $u
      | .authTokens[$u.host+":"+$u.login+":github"].token // empty' 2>/dev/null)"
  [ -n "$tok" ] || { err "no gho_ token in $cfg (copilot login)"; return; }
  body="$(curl -sf -m 30 -H "Authorization: token $tok" https://api.github.com/copilot_internal/user)" \
    || { err "copilot_internal/user failed"; return; }
  jq -c '.quota_snapshots.premium_interactions as $p | {login, plan: .copilot_plan,
    used: ($p.credits_used // ($p.entitlement - $p.remaining)), entitlement: $p.entitlement,
    remaining: $p.remaining, percent_remaining: $p.percent_remaining, has_quota: $p.has_quota,
    overage_permitted: $p.overage_permitted, reset: .quota_reset_date_utc, at: $p.timestamp_utc}' <<<"$body"
}

# Power BI DSR (dense row set) -> rows: R bit i = column i repeats the previous row, Ø bit i = null.
DSR='def dsr: (.results[0].result.data.dsr.DS[0].PH[0].DM0 // []) as $rows
  | ($rows[0].S // [] | length) as $n
  | reduce $rows[] as $r ({p: [], o: []};
      .p as $p0
      | (reduce range(0; $n) as $i ({v: [], k: 0};
           if ((($r.R // 0) / pow(2; $i)) | floor) % 2 == 1 then .v += [$p0[$i]]
           elif ((($r["Ø"] // 0) / pow(2; $i)) | floor) % 2 == 1 then .v += [null]
           else .v += [$r.C[.k]] | .k += 1 end)) as $x
      | .p = $x.v | .o += [$x.v]) | .o;'

spend() {
  local tok cl mid q1 q2 r1 r2 H
  tok="$("$HERE/fleet-token.sh" powerbi 2>/dev/null)" || true
  [ -n "$tok" ] || { err "no powerbi token (bin/fleet-token.sh powerbi)"; return; }
  H=(-H "Authorization: Bearer $tok" -H 'X-PowerBI-HostEnv: Power BI Web App')
  cl="$(curl -sf -m 30 "${H[@]}" https://api.powerbi.com/powerbi/globalservice/v201606/clusterdetails \
        | jq -r '.clusterUrl // empty')"
  [ -n "$cl" ] || { err "powerbi clusterdetails failed"; return; }
  mid="$(curl -sf -m 60 "${H[@]}" "$cl/explore/reports/$REPORT/modelsAndExploration?preferReadOnlySession=true&appId=$APP" \
        | sed 's/^\xEF\xBB\xBF//' | jq -r '.models[0].id // empty')"
  [ -n "$mid" ] || { err "MyAISpend report $REPORT not readable (modelsAndExploration)"; return; }
  # one SemanticQuery: From aliases, Select list, ApplicationContext = the report's dataset
  sq() { jq -cn --argjson mid "$mid" --arg ds "$DATASET" --arg rep "$REPORT" --argjson from "$1" --argjson sel "$2" '
    {version:"1.0.0", cancelQueries:[], modelId:$mid, queries:[{QueryId:"",
      ApplicationContext:{DatasetId:$ds, Sources:[{ReportId:$rep}]},
      Query:{Commands:[{SemanticQueryDataShapeCommand:{
        Query:{Version:2, From:$from, Select:$sel},
        Binding:{Primary:{Groupings:[{Projections:[range(0; $sel|length)]}]},
                 DataReduction:{DataVolume:3, Primary:{Top:{Count:500}}}, Version:1}}}]}}]}'; }
  meas() { jq -cn --arg p "$1" --arg n "$2" '{Measure:{Expression:{SourceRef:{Source:"m"}},Property:$p},Name:$n}'; }
  q1="$(sq '[{"Name":"m","Entity":"MeasuresTable","Type":0}]' \
        "[$(meas 'Spend 7d' s7),$(meas 'Spend 28d' s28),$(meas 'Spend MTD' mtd)]")"
  q2="$(sq '[{"Name":"m","Entity":"MeasuresTable","Type":0},{"Name":"mm","Entity":"ModelMetadata","Type":0}]' \
        "[{\"Column\":{\"Expression\":{\"SourceRef\":{\"Source\":\"mm\"}},\"Property\":\"ModelDisplayName\"},\"Name\":\"model\"},$(meas 'Spend MTD' mtd),$(meas 'Spend 28d' s28)]")"
  post() { curl -sf -m 120 -X POST "${H[@]}" -H 'Content-Type: application/json' \
             "$cl/explore/querydata?synchronous=true" --data "$1" | sed 's/^\xEF\xBB\xBF//'; }
  r1="$(post "$q1")" && r2="$(post "$q2")" || { err "powerbi querydata failed"; return; }
  jq -cn --argjson a "$r1" --argjson b "$r2" --argjson lim "$LIMIT" "$DSR"'
    ($a | dsr | .[0] // []) as $t
    | {spend_7d: $t[0], spend_28d: $t[1], spend_mtd: $t[2], limit_usd: $lim,
       percent_of_limit: (if $t[2] then ($t[2] * 100 / $lim | . * 10 | round / 10) else null end),
       by_model_mtd: ([$b | dsr[] | select(.[1] != null and .[1] >= 0.01)
                       | {model: .[0], mtd: (.[1] * 100 | round / 100), d28: ((.[2] // 0) * 100 | round / 100)}]
                      | sort_by(-.mtd)),
       source: "aka.ms/MyAISpend (Power BI, refreshes slower than the GitHub counter)"}' \
    || err "decode MyAISpend result failed"
}

g='null'; s='null'
[ "$want_gh" = 1 ] && g="$(github)"
[ "$want_pb" = 1 ] && s="$(spend)"
# 106 X.6: $/call per model (purl/model-cost.json) so a caller estimates a run: calls x usd_per_call[model]
C="$HERE/../model-cost.json"; c='{}'; [ -r "$C" ] && c="$(jq -c '{default_model, usd_per_call: (.models | map_values(.usd_per_call))}' "$C")"
jq -n --argjson g "$g" --argjson s "$s" --argjson c "$c" '{github: $g, myaispend: $s, cost: $c}'
# rc from the subshells is lost; fail when either part carries an error
jq -e -n --argjson g "$g" --argjson s "$s" '($g|type=="object" and has("error")) or ($s|type=="object" and has("error"))' >/dev/null && exit 1
exit "$rc"

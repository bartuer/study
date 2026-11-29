#!/usr/bin/env bash
# 88 R8 (CIH-07 invoice-only, h4.z87 x2): a FORM label/value sheet has no SQL table, so the ask is
# tokens-only and the terms never hit "MSC"/"Seattle".  raw.form (small .prg.md of untabled files) was
# merged only under PRG_ASK_PRECISE -> token_stream lost Container/Carrier/Origin/Destination.  Now: every mode.
set -u; H="$(cd "$(dirname "$0")/.." && pwd)"; pass=0; fail=0
ok(){ if [ "$2" = "$3" ]; then pass=$((pass+1)); echo "PASS $1 ($2)"; else fail=$((fail+1)); echo "FAIL $1 got=$2 want=$3"; fi; }
SRC=/workspace/askbench-eval/cihc.z79.raw/corpus/CIH-07/CIH-07-Commercial-Invoice.xlsx
command -v bin2md >/dev/null || { echo "SKIP no bin2md"; exit 0; }
[ -f "$SRC" ] || { echo "SKIP no fixture $SRC"; exit 0; }
W=$(mktemp -d); trap 'rm -rf "$W" "$HOME/.copilot/session-state/$COPILOT_AGENT_SESSION_ID"' EXIT
export COPILOT_AGENT_SESSION_ID=askform-$$; mkdir -p "$HOME/.copilot/session-state/$COPILOT_AGENT_SESSION_ID/files"
mkdir "$W/inv"; cp "$SRC" "$W/inv/"
export PRG_ASK_NO_MODEL=1 PRG_ASK_BUDGET=10000000
Q="Input the new shipment into Inbound_Containers using the provided packing list, commercial invoice, and approved HS code reference. Add one row per HS code."
A=$(env -u PRG_ASK_PRECISE "$H/prg-ask.sh" "$W/inv" "$Q" 2>"$W/err"); ok inv.rc $? 0
ok inv.mode "$(jq -r .meta.mode <<<"$A")" tokens-only
for v in MSC Seattle Shanghai CNTR-742091; do ok "inv.form.$v" "$(jq --arg v "$v" '[.token_stream[]|tostring|select(contains($v))]|length>0' <<<"$A")" true; done
echo "ask-form: $pass pass, $fail fail"; [ "$fail" = 0 ]

#!/usr/bin/env bash
# 84 L.9 twin check, Excel arm (model-free): every ops.json `excel` twin evaluated in REAL Excel (COM, excel.ps1) on
# sheets sales/regions loaded from the CSVs == expected (== sqlite(sql) == node(js), check.sh).  Needs a WSL box with
# Windows Excel (powershell.exe on PATH or /mnt/c); exits 2 (SKIP) elsewhere.  Compare: numbers as numbers, no header.
set -u; H="$(cd "$(dirname "$0")" && pwd)"
PS=$(command -v powershell.exe || echo /mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe)
[ -x "$PS" ] || { echo "ops84 excel: SKIP (no powershell.exe / Excel on this box)"; exit 2; }
out=$("$PS" -NoProfile -ExecutionPolicy Bypass -File "$(wslpath -w "$H/excel.ps1")" -Dir "$(wslpath -w "$H")" | tr -d '\r')
[ -n "$out" ] || { echo "ops84 excel: FAIL (no output from Excel)"; exit 1; }
pass=0; fail=0
for i in $(seq 0 $(( $(jq '.ops|length' "$H/ops.json") - 1 ))); do
  n=$(jq -r ".ops[$i].name" "$H/ops.json"); want=$(jq -c ".ops[$i].expected" "$H/ops.json")
  got=$(jq -c --arg n "$n" '.[$n] | if .err then "ERR " + .err else [.rows[]|[.[]|if type=="number" and .==floor then floor else . end]] end' <<<"$out")
  if [ "$got" = "$want" ]; then echo "PASS xl  $n"; pass=$((pass+1)); else echo "FAIL xl  $n got=$got want=$want"; fail=$((fail+1)); fi
done
echo "ops84 excel: $pass pass, $fail fail"; [ $fail -eq 0 ]

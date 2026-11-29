# 84 L.9 Excel arm: evaluate every ops.json `excel` twin in real Excel (COM) on sheets sales/regions loaded from the
# CSVs; print one JSON {name: {err, rows}} -- the spill (Formula2) read back as values.  Called by excel-check.sh.
param([string]$Dir)
$ErrorActionPreference = 'Stop'
$ops = (Get-Content -Raw (Join-Path $Dir 'ops.json') | ConvertFrom-Json).ops
$x = New-Object -ComObject Excel.Application; $x.DisplayAlerts = $false; $x.ScreenUpdating = $false
try {
  $wb = $x.Workbooks.Add()
  while ($wb.Worksheets.Count -lt 3) { [void]$wb.Worksheets.Add() }
  $names = 'sales', 'regions', 'out'
  for ($k = 0; $k -lt 3; $k++) { $wb.Worksheets.Item($k + 1).Name = $names[$k] }
  foreach ($n in 'sales', 'regions') {
    $lines = @(Get-Content (Join-Path $Dir "$n.csv") | Where-Object { $_ -ne '' })
    $c = $lines[0].Split(',').Count; $a = New-Object 'object[,]' $lines.Count, $c
    for ($i = 0; $i -lt $lines.Count; $i++) { $f = $lines[$i].Split(',')
      for ($j = 0; $j -lt $c; $j++) { $d = 0.0; if ($i -gt 0 -and [double]::TryParse($f[$j], [ref]$d)) { $a[$i, $j] = $d } else { $a[$i, $j] = $f[$j] } } }
    $ws = $wb.Worksheets.Item($n); $ws.Range($ws.Cells(1, 1), $ws.Cells($lines.Count, $c)).Value2 = $a
  }
  $o = $wb.Worksheets.Item('out'); $res = [ordered]@{}
  foreach ($op in $ops) {
    [void]$o.Cells.Clear(); $o.Range('A1').Formula2 = $op.excel; $x.Calculate()
    $err = $null; $rows = @()
    $sp = $null; if ($o.Range('A1').HasSpill) { $sp = $o.Range('A1').SpillingToRange } else { $sp = $o.Range('A1') }
    $v = $sp.Value2
    if ($v -is [array]) {
      for ($i = 1; $i -le $sp.Rows.Count; $i++) { $r = @(); for ($j = 1; $j -le $sp.Columns.Count; $j++) { $r += , $v[$i, $j] }; $rows += , $r }
    } else { $rows = @(, @($v)) }
    if ($o.Range('A1').Text -like '#*') { $err = $o.Range('A1').Text }
    $res[$op.name] = [ordered]@{ err = $err; rows = $rows }
  }
  $wb.Close($false)
} finally { $x.Quit(); [void][Runtime.InteropServices.Marshal]::ReleaseComObject($x) }
$res | ConvertTo-Json -Depth 6 -Compress

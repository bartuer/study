# 117 S.2: graph-partner candidates WITH a clean spec = the no-spec candidates (graph-partner.jq, input, slurped)
# UNION the spec k tables that join a plan table and are not a candidate yet.  Never removes a candidate
# (115 C.2 replaced gcand by the k tables: cd12/cd13 8->2, cd23 5->0 -> on=[]).  $S schema, $M plan, $C spec.
($S[0].tables|map(select(.sqlname))|map({key:.sqlname, value:.})|from_entries) as $BY
| [$M[0].tables[].table] as $pt
| ([$pt[]|$BY[.].file|select(.)]|unique) as $pf
| . as $g | ($g|map(.table)) as $have
| [ ($C[0].k // [])[] | (.[0]|split(".")) as $a | (.[1]|split(".")) as $b
    | if ($pt|index([$a[0]])) then {p:$a, o:$b} elif ($pt|index([$b[0]])) then {p:$b, o:$a} else empty end
    | .o[0] as $ot | select($BY[$ot] and ($have|index([$ot])|not) and ($pf|index([$BY[$ot].file])|not)) ]
| group_by(.o[0])
| map($BY[.[0].o[0]] as $o
      | {table:$o.sqlname, file:$o.file, sheet:($o.sheet//""), rows:$o.shape.rows, cols:[$o.columns[].name][:12],
         e:length, shared:(map("\(.p[0]).\(.p[1]) ~ \(.o[1]) (spec k)")|.[:3]), spec:true})
| $g + . | .[]

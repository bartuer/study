# 75/D.partner_file: join-graph partner candidates for a model plan.  Input: join.prg.jsonl
# (slurped); $S = schema.prg.json, $M = the plan ({tables:[{table}]}).  A column pair
# (verdict != reject, >= 3 shared values, >= 0.8 containment) from a PLAN table's
# (file, sheet) to a table of a file the plan does not read names a candidate partner.
# Numeric~numeric pairs (counts, points) and near-copies of a plan table (same sheet +
# headers) are dropped, and so is a headerless row extract of a plan table: >= 3 pairs at the same
# column position whose headers differ (the extract's header row is a data row;
# 75 W.filter_grader: guard t22890v2 Book1.xlsx = 3 rows of the plan's Aug 2025 tab).
# Out: candidates ranked by edge count, top $k, one JSON per line.
($S[0].tables|map(select(.sqlname))) as $TT
| ($TT|map({key:"\(.file)\u0000\(.sheet//"")", value:.})|group_by(.key)|map(.[0])|from_entries) as $T
| ($TT|map({key:.sqlname, value:.})|from_entries) as $BY
| ($TT|map(.sqlname as $t|.columns[]|select(.type=="n")|{key:"\($t)\u0000\(.name)", value:true})|from_entries) as $N
| [$M[0].tables[].table|$BY[.]|select(.)] as $P
| ($P|map("\(.file)\u0000\(.sheet//"")")) as $PK
| ($P|map(.file)|unique) as $PF
| ($P|map({s:(.sheet//""), c:[.columns[].name]})) as $PSIG
| def bn: sub(".*/";"");
  [.[]|select(.k==null and .verdict != "reject" and .n_shared >= 3 and (.contain // 0) >= 0.8)
   | {a:"\(.l.file|bn)\u0000\(.l.sheet//"")", b:"\(.r.file|bn)\u0000\(.r.sheet//"")", ah:.l.hdr, bh:.r.hdr, n:.n_shared, al:(.l.col == .r.col and .l.hdr != .r.hdr)}
   | . as $e
   | if ($PK|index([$e.a])) then {p:$T[$e.a], o:$T[$e.b], ph:$e.ah, oh:$e.bh, n:$e.n, al:$e.al}
     elif ($PK|index([$e.b])) then {p:$T[$e.b], o:$T[$e.a], ph:$e.bh, oh:$e.ah, n:$e.n, al:$e.al}
     else empty end
   | . as $x
   | select($x.p and $x.o and ($PF|index([$x.o.file])|not))
   | select((($N["\($x.p.sqlname)\u0000\($x.ph)"] and $N["\($x.o.sqlname)\u0000\($x.oh)"]))|not)
   | select(($PSIG|index([{s:($x.o.sheet//""), c:[$x.o.columns[].name]}]))|not)]
| group_by(.o.sqlname)
| map(select((map(select(.al))|group_by(.p.sqlname)|map(length)|max // 0) < 3))
| map({table:.[0].o.sqlname, file:.[0].o.file, sheet:(.[0].o.sheet//""), rows:.[0].o.shape.rows,
       cols:[.[0].o.columns[].name][:12], e:length,
       shared:(sort_by(-.n)|unique_by([.ph,.oh])|sort_by(-.n)|.[:3]|map("\(.p.sqlname).\(.ph) ~ \(.oh) (\(.n))"))})
| sort_by(-.e) | .[:($k|tonumber)][]

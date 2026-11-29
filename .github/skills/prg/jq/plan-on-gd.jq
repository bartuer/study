# 113/A.10: bin2md --query rows of "COUNT(DISTINCT c) AS c, group_concat(DISTINCT c) AS c\u0001v" (one SQL per `on` table)
# -> $g + {<table>: {<col>: {n, v?}}} (v = the values when n <= 12: plan-on-agg.jq pivots them into Avg_<value> columns).
# jq -s --arg t <table> --argjson g <gd so far>.  Pre-A.10 inline form read .value.n after .value was a string
# ("Cannot index string with n") -> GD {} for every table -> no pivot -> cd21 lost per-criterion averages.
(map(select(.r==1)|{key:(.c|tostring), value:.v})|from_entries) as $h
| (map(select(.r==2)|{key:$h[.c|tostring], value:.v})|from_entries) as $v
| $g + {($t):($v|with_entries(select(.key|test("\u0001")|not)
    | (.value|tonumber? // 1000) as $n | ($v[.key + "\u0001v"] // "") as $s
    | .value = {n:$n} + (if $n <= 12 and $s != "" then {v:($s|split("\u001f"))} else {} end)))}

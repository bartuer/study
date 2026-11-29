# 119 E.4 (was 117 S.2): the one-line clean-spec planner hint (prg-ask SPECHINT, head -c 2000).  Input: clean.spec.json.
# GRAIN/NOTE first, then EVERY k edge whole with short table aliases (A.col=B.col 1:n), then the alias legend --
# full names put only 4/8 cd06 k edges inside the old 600 B cut (h20 spec 13: hint loss); now all edges sit in
# the first 600 B (gate: fix.archive/119.audit.md D.2 row 4) and the legend follows.
# The spec ADDS: its k edges are preferred joins, never a whitelist -- 117 S.1: "only these" + k naming 0 of the
# needed value-overlap edges gave on=[] on cd12/cd13 (spec 5/14 vs no-spec 9/14).
def tb: split(".")[0];
def al($i): if $i < 26 then [65+$i]|implode else "T\($i)" end;
(.k//[]) as $k
| ([$k[] | .[0], .[1] | tb] | reduce .[] as $t ([]; if index([$t]) then . else . + [$t] end)) as $T
| ([range($T|length) as $i | {key:$T[$i], value:al($i)}] | from_entries) as $A
| def ref: tb as $t | "\($A[$t]).\(.[($t|length)+1:])";
[ (if (.g//[])!=[] then "GRAIN: "+([.g[]|"\(.[0])(\(.[1]|join(",")))"]|join("; ")) else empty end),
  (if (.n//"")!="" then "NOTE: "+(.n|sub("[. ]+$";"")) else empty end),
  (if $k!=[] then "JOIN ON (equality, prefer these; other value-overlap joins stay allowed): "
      + ([$k[]|"\(.[0]|ref)=\(.[1]|ref) \(.[2])"]|join("; "))
      + ". TABLES (aliases above; plans name the full table): " + ([$T[] | "\($A[.]) \(.)"] | join(", ")) else empty end) ] | join(". ")

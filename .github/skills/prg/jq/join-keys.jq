# join-keys.jq -- prg-ask step 4b (70/T3): schema -> one SQL profiling every
# string column of picked table $p: k, distinct, non-empty, digit-bearing counts.
# A key column (ID-like) is one that is mostly distinct and mostly carries a digit.
(.tables[]|select(.sqlname==$p)) as $P
| [$P.columns[]|select(.type=="s")|.sqlname as $c
   | "SELECT '" + $c + "' AS k, COUNT(DISTINCT TRIM(\"" + $c + "\")) AS d, COUNT(NULLIF(TRIM(\"" + $c + "\"),'')) AS n, SUM(TRIM(\"" + $c + "\") GLOB '*[0-9]*') AS g FROM \"" + $p + "\""]
| join(" UNION ALL ")

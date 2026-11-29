# join-probe.jq -- prg-ask step 4b (70/T3): schema -> ONE SQL that counts, per
# (key column of $p, table in ANOTHER file, string column), the distinct key
# values that also occur there -- EQUAL only, as the emitted JOIN compares (115/B.2: the former "<key> ..." prefix forms
# either way, "1.5" ~ "1.5 / TSK-005", are gone: zero exact overlap = no partner, no widening).
# args: --arg p --argjson keys [col...]
# The match is one equality join so SQLite auto-indexes it (an `ON = OR LIKE OR LIKE` was a |k| x |o| nested
# loop -- 250 s per pick on t16357v1, 75/D.error_trackdown).
# Schema fk edges miss pdf tables whose header row is data (t15595: the IMV5
# letter's r1.subject has no fk), so the join partner is measured, not looked up.
(.tables|map(select(.sqlname))) as $T | ($T[]|select(.sqlname==$p)) as $P
| "WITH k0 AS (" + ([$keys[]|"SELECT DISTINCT '" + . + "' AS kc, \"" + . + "\" AS v FROM \"" + $p + "\" WHERE TRIM(\"" + . + "\") GLOB '*[0-9]*'"]|join(" UNION ALL ")) + "), o0 AS ("
  + ([$T[]|select(.file != $P.file)|. as $o|.columns[]|select(.type=="s")
      |"SELECT DISTINCT '" + $o.sqlname + "' AS t, '" + .sqlname + "' AS c, \"" + .sqlname + "\" AS v FROM \"" + $o.sqlname + "\" WHERE TRIM(\"" + .sqlname + "\") GLOB '*[0-9]*'"]|join(" UNION ALL "))
  + "), k AS MATERIALIZED (SELECT kc, v FROM k0), o AS MATERIALIZED (SELECT t, c, v FROM o0)"
  + " SELECT k.kc, o.t, o.c, COUNT(DISTINCT k.v) AS n FROM k JOIN o ON o.v = k.v"
  + " GROUP BY 1,2,3 ORDER BY n DESC LIMIT 50"

#!/bin/bash
d="$1"

# 07/T-M.6 -- ABSENT IS NOT EMPTY, and sqlite3 will not tell you.
#
# This script used to append the db name to $1 and swallow stderr, so a
# MISSING database and an EMPTY one both printed 0 with rc=0.  MEASURED
# on a real case: 129 columns became 0 the moment the file was renamed
# away, exit code unchanged.  Any caller -- a sweep, a model, a human --
# reads 0 as "this case has no data" and moves on.  That is 07/G1's
# silent-empty class on a PUBLISHED skill surface.
#
# AND THE PROBE WAS ALSO A WRITER: sqlite3 CREATES the file it is
# pointed at, so merely asking the question left a zero-byte
# case.prg.db behind -- the "loaded gun" 07/T-M.7 found on disk
# (sqlite3 opens a zero-byte file happily and reports integrity "ok").
# Guarding the read fixes both: no answer, and no artifact.
#
# rc 4 = corpus/target absent, the shared prg exit code.
[ -f "$d/case.prg.db" ] || { printf '%s\tNODB\n' "$d" >&2; exit 4; }
S=/app/officepy/bin/sqlite3
for t in $($S "$d/case.prg.db" "select name from sqlite_master where type='table'" 2>/dev/null|head -10); do
for c in $($S "$d/case.prg.db" "select name from pragma_table_info('$t')" 2>/dev/null|head -10); do
 $S "$d/case.prg.db" "select
   sum(case when \"$c\" glob '*[0-9]*' then 1 else 0 end),
   sum(case when \"$c\" glob '[0-9]*,[0-9][0-9][0-9]*' then 1 else 0 end),
   sum(case when \"$c\" glob '(*[0-9]*)' then 1 else 0 end),
   sum(case when \"$c\" glob '*[0-9]%' then 1 else 0 end),
   sum(case when \"$c\" glob '[\$£€]*[0-9]*' then 1 else 0 end)
   from \"$t\"" 2>/dev/null
done; done | awk -F'|' -v d="$d" '{n+=$1;cm+=$2;pr+=$3;pc+=$4;cu+=$5} END{printf "%s\t%d\t%d\t%d\t%d\t%d\n",d,n,cm,pr,pc,cu}'

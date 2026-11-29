#!/bin/bash
# one case -> scan + join + emit-ddl -> load into case.prg.db
# prints: case<TAB>rc_scan<TAB>rc_load<TAB>ntables<TAB>dbbytes
d="$1"
B=/workspace/research/bin2md/bin2md
S=/app/officepy/bin/sqlite3
find "$d" -type f ! -name '*.prg.*' ! -name 'case.prg.db' > "/tmp/sweep1224/lists/$d.list" 2>/dev/null
# --with-rows since 06/3.23: insert.prg.sql is DDL-ONLY by default, and
# this script LOADS it into case.prg.db.  Without the flag every db builds
# clean and EMPTY -- exit 0, zero rows, and every count below silently
# becomes 0 rather than failing.
"$B" --batch "/tmp/sweep1224/lists/$d.list" - --cells --join --emit-ddl --with-rows \
     >/dev/null 2>"/tmp/sweep1224/logs/$d.err"
rs=$?
nt=0; db=0; rl=0
if [ -s "$d/insert.prg.sql" ]; then
  "$S" "$d/case.prg.db" < "$d/insert.prg.sql" >/dev/null 2>"/tmp/sweep1224/logs/$d.load"
  rl=$?
  [ -f "$d/case.prg.db" ] && db=$(stat -c%s "$d/case.prg.db")
  nt=$("$S" "$d/case.prg.db" "select count(*) from sqlite_master where type='table'" 2>/dev/null || echo 0)
else
  rl=99
fi
printf '%s\t%s\t%s\t%s\t%s\n' "$d" "$rs" "$rl" "$nt" "$db"

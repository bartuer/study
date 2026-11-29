#!/usr/bin/env bash
# 120 A.3: prg-silo.sh corpus -> ONE store per DIR in $PRG_CACHE_HOME (~/.copilot/prg-cache), shared by every session;
# each session keeps a view files/prg/<name>/{.built,case.prg.db} (links into the store).  Offline, fixture f84.xlsx.
#   1. SID a then SID b on one DIR -> same OUT (in the store), b does not rebuild (.built mtime equal, 1 bin2md run),
#      both views have .built/case.prg.db links; store holds no session path; k=file src names the store
#   2. touch a source -> rebuild (build-aside: OUT swapped, no .tmp/.old left, k=file src = final OUT)
#   2b. a spec appears (spec none->sha, nothing else changed) -> applied in place, 1 run, sidecars untouched (bin2md 15 F.2)
#   3. 2 corpus calls at once on a fresh DIR -> one bin2md run, both rc 0, same OUT
#   4. PRG_CACHE=0 -> OUT under session-state as before (real dir, real .built)
#   5. no SID -> $PURL_HOME (/workspace/.purl/$USER) path as before
#   `ask` mode (120 B.2, no model: PRG_ASK_NO_MODEL=1 as ask-intent.test.sh, no network): one question in SID a then
#      SID b on one DIR -> b answer.json meta.cache.answer=1; each ask_dir under its own session's files/prg/<name>/ask/,
#      none in the store; PRG_ASK_PLAN never uses the memo
#   `gc` mode (120 C.1/C.2, no bin2md): purge-sessions on a fake copilot root -- a live sid (process env), a recent sid
#      (mtime < 2 h) and an inuse-locked sid are untouched; a dead sid loses *.prg*/.built/ask bundles but keeps
#      events.jsonl/session.db/answer.json/user files; --dry-run deletes nothing; du line + rc 1 over PRG_DU_MAX_GB
set -u; H="$(cd "$(dirname "$0")/.." && pwd)"; pass=0; fail=0
ok(){ if [ "$2" = "$3" ]; then pass=$((pass+1)); echo "PASS $1 ($2)"; else fail=$((fail+1)); echo "FAIL $1 got=$2 want=$3"; fi; }
if [ "${1:-}" = gc ]; then
  W=$(mktemp -d /workspace/.silo-gc.XXXXXX 2>/dev/null || mktemp -d); trap 'kill $LP $IP 2>/dev/null; rm -rf "$W"' EXIT
  R="$W/r/.copilot"; export PRG_COPILOT_ROOTS="$R" PRG_CACHE_HOME="$R/prg-cache" FLEET_BOX=tbox
  mk(){ local d="$R/session-state/$1" n="$1-$$-c"; mkdir -p "$d/files/prg/$n/ask/20261024-q1" "$d/files/up_0123abcd" "$R/prg-cache/$n"
    echo '{"type":"x"}' > "$d/events.jsonl"; echo db > "$d/session.db"; echo user > "$d/files/report.xlsx"
    head -c 3000000 /dev/zero > "$d/files/prg/$n/orders.xlsx.prg.jsonl"; echo db > "$d/files/prg/$n/case.prg.db"
    echo built > "$d/files/prg/$n/.built"; ln -s "$d/files/report.xlsx" "$d/files/prg/$n/report.xlsx"
    echo '{"a":1}' > "$d/files/prg/$n/ask/20261024-q1/answer.json"; echo sql > "$d/files/prg/$n/ask/20261024-q1/q.sql"
    echo md > "$d/files/up_0123abcd/page.prg.md"; head -c 2000000 /dev/zero > "$R/prg-cache/$n/x.prg.jsonl"
    [ "${2:-}" = old ] && find "$d" -exec touch -h -d '3 hours ago' {} +; true; }
  S="gc-$$"; mk "$S-dead" old; mk "$S-live" old; mk "$S-new"; mk "$S-lock" old
  env COPILOT_AGENT_SESSION_ID="$S-live" sleep 300 & LP=$!
  sleep 300 & IP=$!; : > "$R/session-state/$S-lock/inuse.$IP.lock"; touch -d '3 hours ago' "$R/session-state/$S-lock/inuse.$IP.lock"
  cnt(){ find "$R/session-state/$1" \( -name '*.prg*' -o -name .built -o -name q.sql -o -path '*/files/prg/*' -type l \) | wc -l; }
  ok gc.before.dead "$(cnt $S-dead)" 6
  L=$(bash "$H/prg-silo.sh" du); ok du.rc $? 0
  ok du.line "$(echo "$L" | grep -cE '^tbox prg_gb=[0-9.]+ store_gb=[0-9.]+ sessions_gb=[0-9.]+$')" 1
  PRG_DU_MAX_GB=0 bash "$H/prg-silo.sh" du >/dev/null; ok du.over.rc $? 1
  PRG_DU_MAX_GB=0.001 bash "$H/prg-silo.sh" du >/dev/null; ok du.frac.rc $? 1
  L=$(bash "$H/prg-silo.sh" purge-sessions --dry-run 2>&1); ok dry.rc $? 0
  ok dry.line "$(echo "$L" | grep -c 'box=tbox dry_run=1 sessions=4 live=3 busy=0 purged=1 files=6 freed_mb=2')" 1
  ok dry.kept "$(cnt $S-dead)" 6
  L=$(bash "$H/prg-silo.sh" purge-sessions 2>&1); ok gc.rc $? 0
  ok gc.line "$(echo "$L" | grep -c 'dry_run=0 sessions=4 live=3 busy=0 purged=1 files=6 freed_mb=2')" 1
  ok gc.dead.corpus_gone "$(cnt $S-dead)" 0
  D="$R/session-state/$S-dead"
  ok gc.dead.data_kept "$(ls "$D/events.jsonl" "$D/session.db" "$D/files/report.xlsx" "$D"/files/prg/*/ask/*/answer.json 2>/dev/null | wc -l)" 4
  for s in live new lock; do ok "gc.$s.untouched" "$(cnt $S-$s)" 6; done
  ok gc.store_untouched "$(ls "$R"/prg-cache/*/x.prg.jsonl | wc -l)" 4
  L=$(bash "$H/prg-silo.sh" purge-sessions 2>&1); ok gc.again "$(echo "$L" | grep -c 'purged=0 files=0 freed_mb=0')" 1
  # a held corpus lock (build in flight) protects a dead-looking session
  mk "$S-busy" old; exec 6>"$R/session-state/$S-busy/files/prg/x.lock"; flock 6
  touch -d '3 hours ago' "$R/session-state/$S-busy/files/prg/x.lock" "$R/session-state/$S-busy/files/prg"
  L=$(bash "$H/prg-silo.sh" purge-sessions 2>&1); ok gc.busy "$(echo "$L" | grep -c 'busy=1 purged=0')" 1; exec 6>&-
  ok gc.busy.kept "$(cnt $S-busy)" 6
  # a tmux-manifest sid (cli -r: tmux-managed, resumable) is never purged, however old
  mk "$S-tmux" old; echo "w_x|/workspace/cluster|$S-tmux|m|topic|h" > "$R/tmux-manifest"
  L=$(bash "$H/prg-silo.sh" purge-sessions 2>&1); ok gc.tmux.rc $? 0
  ok gc.tmux.kept "$(cnt $S-tmux)" 6; rm -f "$R/tmux-manifest"
  # an unreadable /proc/<pid>/environ must not abort the run under pipefail (c07: silent rc 9, nothing purged)
  L=$(PATH="$W/rcbin:$PATH"; mkdir -p "$W/rcbin"; printf '#!/bin/sh\n/bin/cat "$@"; exit 9\n' > "$W/rcbin/cat"; chmod +x "$W/rcbin/cat"
    bash "$H/prg-silo.sh" purge-sessions --dry-run 2>&1); ok gc.environ_rc "$(echo "$L" | grep -c 'purge-sessions box=tbox')" 1
  # one purge at a time
  exec 5>"$R/prg-cache/.purge-sessions.lock"; flock 5
  L=$(bash "$H/prg-silo.sh" purge-sessions 2>&1); ok gc.flock "$(echo "$L" | grep -c 'another purge')" 1; exec 5>&-
  # store gc DAYS (120 C.2 upgrade): old entry removed, fresh-lock entry and fresh-file entry kept, held lock -> busy,
  # old .tmp.* leftover removed, --dry-run deletes nothing, bad DAYS rc 2, one gc at a time
  C="$R/prg-cache"; rm -rf "$C"/*; mkdir -p "$C/old-1" "$C/lck-2" "$C/fil-3" "$C/bsy-4" "$C/old-1.tmp.99"
  for e in old-1 lck-2 fil-3 bsy-4 old-1.tmp.99; do head -c 1100000 /dev/zero > "$C/$e/x.prg.jsonl"; : > "$C/$e.lock"; done
  rm -f "$C/old-1.tmp.99.lock"; find "$C" -mindepth 1 -exec touch -h -d '10 days ago' {} +
  touch "$C/lck-2.lock"; mkdir -p "$C/fil-3/plan-cache"; echo p > "$C/fil-3/plan-cache/p.json"
  bash "$H/prg-silo.sh" gc >/dev/null 2>&1; ok gc.store.noarg.rc $? 2
  bash "$H/prg-silo.sh" gc 0 >/dev/null 2>&1; ok gc.store.zero.rc $? 2
  exec 4>>"$C/bsy-4.lock"; flock 4
  L=$(bash "$H/prg-silo.sh" gc 7 --dry-run 2>&1); ok gc.store.dry.rc $? 0
  ok gc.store.dry.line "$(echo "$L" | grep -c 'gc box=tbox days=7 dry_run=1 entries=5 kept=2 busy=1 removed=2 freed_mb=2')" 1
  ok gc.store.dry.kept "$(ls -d "$C"/*/ | wc -l)" 5
  L=$(bash "$H/prg-silo.sh" gc 7 2>&1); ok gc.store.rc $? 0
  ok gc.store.line "$(echo "$L" | grep -c 'dry_run=0 entries=5 kept=2 busy=1 removed=2 freed_mb=2')" 1
  ok gc.store.left "$(cd "$C" && ls -d */ | tr -d / | sort | tr '\n' ' ')" "bsy-4 fil-3 lck-2 "
  exec 4>&-; L=$(bash "$H/prg-silo.sh" gc 7 2>&1); ok gc.store.unbusy "$(echo "$L" | grep -c 'removed=1')" 1
  ok gc.store.lockmtime "$(find "$C/lck-2.lock" -mmin -5 | wc -l)" 1
  exec 3>"$C/.gc.lock"; flock 3
  L=$(bash "$H/prg-silo.sh" gc 7 2>&1); ok gc.store.flock "$(echo "$L" | grep -c 'another gc')" 1; exec 3>&-
  echo "silo-cache gc: $pass pass, $fail fail"; [ "$fail" = 0 ]; exit
fi
command -v bin2md >/dev/null || { echo "SKIP no bin2md"; exit 0; }
FX="$H/test/fixtures/f84.xlsx"; [ -f "$FX" ] || { echo "SKIP no fixture $FX"; exit 0; }
W=$(mktemp -d /workspace/.silo-cache.XXXXXX 2>/dev/null || mktemp -d); SA=sc-a-$$; SB=sc-b-$$; SC=sc-c-$$
trap 'rm -rf "$W" "$HOME/.copilot/session-state/"{$SA,$SB,$SC}' EXIT
for s in $SA $SB $SC; do mkdir -p "$HOME/.copilot/session-state/$s/files"; done
export PRG_CACHE_HOME="$W/store"; unset PRG_CACHE
# bin2md shim: counts --corpus runs, so "no rebuild" / "one build" is a count, not a guess
mkdir -p "$W/bin"; B=$(command -v bin2md); printf '#!/usr/bin/env bash\n[ "${1:-}" = --corpus ] && echo x >> "%s/n"\nexec "%s" "$@"\n' "$W" "$B" > "$W/bin/bin2md"
chmod +x "$W/bin/bin2md"; export PATH="$W/bin:$PATH"; runs(){ cat "$W/n" 2>/dev/null | wc -l; }
mkdir -p "$W/d/sub"; cp "$FX" "$W/d/"; echo "note alpha" > "$W/d/sub/n.txt"
NAME="d-$(printf %s "$W/d" | cksum | cut -d' ' -f1)"; V(){ echo "$HOME/.copilot/session-state/$1/files/prg/$NAME"; }
if [ "${1:-}" = ask ]; then
  export PRG_ASK_NO_MODEL=1 PRG_ASK_SCHEMA=off; Q="what is the total amount?"
  COPILOT_AGENT_SESSION_ID=$SA "$H/prg-ask.sh" "$W/d" "$Q" > "$W/aa.json" 2>/dev/null; ok ask.a.rc $? 0
  COPILOT_AGENT_SESSION_ID=$SB "$H/prg-ask.sh" "$W/d" "$Q" > "$W/ab.json" 2>/dev/null; ok ask.b.rc $? 0
  ok ask.a.no_hit "$(jq -r '.meta.cache.answer // 0' "$W/aa.json")" 0
  ok ask.b.answer_cache "$(jq -r '.meta.cache.answer // 0' "$W/ab.json")" 1
  for s in a b; do sid=$([ $s = a ] && echo $SA || echo $SB); d=$(jq -r .ask_dir "$W/a$s.json")
    ok "ask.$s.in_view" "${d%/*}" "$(V $sid)/ask"; ok "ask.$s.bundle" "$( [ -s "$d/answer.json" ] && echo y)" y; done
  ok ask.store_no_ask "$(ls -d "$W/store/$NAME/ask" 2>/dev/null | wc -l)" 0
  # --lint-sql on a view ask dir finds the store schema (artifacts_dir), not /dev/null 2 levels up
  ok ask.lint_schema "$(bash -x "$H/prg-ask.sh" --lint-sql "$(jq -r .ask_dir "$W/aa.json")" 2>&1 >/dev/null | grep -c -- "--rawfile s $W/store/$NAME/schema.prg.sql")" 1
  ok ask.memo_in_store "$(ls -d "$W/store/$NAME"/plan-cache/*/answer.* 2>/dev/null | wc -l)" 1
  # PRG_ASK_PLAN: an agent plan never reads the memo (agent arm, 76)
  T=$(sqlite3 "$W/store/$NAME/case.prg.db" "select name from sqlite_master where type='table' and name not like 'sqlite%' limit 1")
  printf '{"tables":[{"table":"%s"}]}' "$T" > "$W/plan.json"
  PRG_ASK_PLAN="$W/plan.json" COPILOT_AGENT_SESSION_ID=$SB "$H/prg-ask.sh" "$W/d" "$Q" > "$W/ap.json" 2>/dev/null; ok ask.plan.rc $? 0
  ok ask.plan.no_memo "$(jq -r '.meta.cache.answer // 0' "$W/ap.json")" 0
  echo "silo-cache ask: $pass pass, $fail fail"; [ "$fail" = 0 ]; exit
fi
# 1. two sessions, one DIR
OA=$(COPILOT_AGENT_SESSION_ID=$SA "$H/prg-silo.sh" corpus "$W/d" 2>/dev/null); ok a.rc $? 0
ok a.out "$OA" "$W/store/$NAME"; ok a.runs "$(runs)" 1; m1=$(stat -c %Y.%y "$OA/.built")
sleep 1.1
OB=$(COPILOT_AGENT_SESSION_ID=$SB "$H/prg-silo.sh" corpus "$W/d" 2>/dev/null); ok b.rc $? 0
ok b.same_out "$OB" "$OA"; ok b.no_rebuild.runs "$(runs)" 1; ok b.built_mtime "$(stat -c %Y.%y "$OB/.built")" "$m1"
for s in $SA $SB; do
  ok "view.$s.built" "$(readlink -f "$(V $s)/.built")" "$(readlink -f "$OA/.built")"
  ok "view.$s.db" "$(readlink -f "$(V $s)/case.prg.db")" "$(readlink -f "$OA/case.prg.db")"
  # 120 Z.2: relative links -- the host sees the container's /root/.copilot under another prefix (bind mount)
  ok "view.$s.relative" "$(readlink "$(V $s)/.built" "$(V $s)/case.prg.db" | grep -c '^/')" 0
  ok "view.$s.db_reads" "$( [ -s "$(V $s)/case.prg.db" ] && echo y)" y
  ok "view.$s.real_dir" "$( [ -d "$(V $s)" ] && [ ! -L "$(V $s)" ] && echo y)" y
done
ok store.no_session_path "$(grep -rlI --exclude='*.lock' session-state "$OA" 2>/dev/null | wc -l)" 0
ok store.src "$(jq -r 'select(.k=="file")|.src' "$OA/f84.xlsx.prg.jsonl")" "$OA/f84.xlsx"
# 2. a changed source rebuilds, aside: no .tmp/.old left, src points at the final OUT
sleep 1.1; touch "$W/d/sub/n.txt"
OB2=$(COPILOT_AGENT_SESSION_ID=$SB "$H/prg-silo.sh" corpus "$W/d" 2>/dev/null); ok touch.rc $? 0
ok touch.same_out "$OB2" "$OA"; ok touch.runs "$(runs)" 2
ok touch.built_newer "$( [ "$(stat -c %Y.%y "$OA/.built")" != "$m1" ] && echo y)" y
ok touch.no_aside_left "$(ls -d "$OA".tmp.* "$OA".old.* 2>/dev/null | wc -l)" 0
ok touch.src "$(jq -r 'select(.k=="file")|.src' "$OA/f84.xlsx.prg.jsonl")" "$OA/f84.xlsx"
ok touch.view_follows "$(stat -L -c %Y.%y "$(V $SA)/.built")" "$(stat -c %Y.%y "$OA/.built")"
# 2b. bin2md 15 F.2: a spec appears (spec=none -> sha), nothing else changed -> applied IN PLACE: one `--corpus
#     --clean-spec` run, no build-aside, .prg.rows/.jsonl untouched (the .rows header pins the jsonl size), .built spec=<sha>.
#     Own DIR, first build in place (as a real first ask); xlsx + txt (a txt has no .prg.rows: bin2md must still stamp).
mkdir -p "$W/sp/sub"; cp "$FX" "$W/sp/"; echo "note beta" > "$W/sp/sub/n.txt"
OP=$(COPILOT_AGENT_SESSION_ID=$SB "$H/prg-silo.sh" corpus "$W/sp" 2>/dev/null); ok spec.base.rc $? 0
ok spec.base.stamp "$( [ -s "$OP/case.prg.base" ] && echo y)" y
sleep 1.1; sha256sum "$OP"/*.prg.rows "$OP"/*.prg.jsonl "$OP"/*.prg.md > "$W/sums"; n0=$(runs)
printf '{"h":"0000000000000000","k":[],"i":[["f84_xlsx_s",["item"]]],"g":[],"n":"t"}' > "$W/sp/clean.spec.json"
OS=$(COPILOT_AGENT_SESSION_ID=$SB "$H/prg-silo.sh" corpus "$W/sp" 2>"$W/spec.err"); ok spec.rc $? 0
ok spec.same_out "$OS" "$OP"; ok spec.one_run "$(( $(runs) - n0 ))" 1
ok spec.in_place "$(grep -c 'spec-only change' "$W/spec.err")" 1
ok spec.built "$(sed -n 's/^spec=//p' "$OP/.built")" "$(sha256sum "$W/sp/clean.spec.json" | cut -c1-16)"
ok spec.no_aside_left "$(ls -d "$OP".tmp.* "$OP".old.* 2>/dev/null | wc -l)" 0
ok spec.sidecars_kept "$(sha256sum -c --quiet "$W/sums" 2>&1 | wc -l)" 0
ok spec.clean_json "$(jq -r .valid "$OP/clean.prg.json")" true
ok spec.src "$(jq -r 'select(.k=="file")|.src' "$OP/f84.xlsx.prg.jsonl")" "$OP/f84.xlsx"
#     again: cached, no run; a spec change after that is not spec-only-from-none -> build-aside as before
OS=$(COPILOT_AGENT_SESSION_ID=$SB "$H/prg-silo.sh" corpus "$W/sp" 2>/dev/null); ok spec.cached.runs "$(( $(runs) - n0 ))" 1
sleep 1.1; printf '{"h":"0000000000000000","k":[],"i":[],"g":[],"n":"u"}' > "$W/sp/clean.spec.json"
OS=$(COPILOT_AGENT_SESSION_ID=$SB "$H/prg-silo.sh" corpus "$W/sp" 2>"$W/spec.err"); ok spec2.rc $? 0
ok spec2.rebuild "$(( $(runs) - n0 ))" 2; ok spec2.not_in_place "$(grep -c 'spec-only change' "$W/spec.err")" 0
ok spec2.src "$(jq -r 'select(.k=="file")|.src' "$OP/f84.xlsx.prg.jsonl")" "$OP/f84.xlsx"
#     an added source with the spec -> not spec-only (full build-aside)
OQ=$(COPILOT_AGENT_SESSION_ID=$SB "$H/prg-silo.sh" corpus "$W/sp" 2>/dev/null); rm "$W/sp/clean.spec.json"
OQ=$(COPILOT_AGENT_SESSION_ID=$SB "$H/prg-silo.sh" corpus "$W/sp" 2>/dev/null); n1=$(runs); sleep 1.1
echo "note gamma" > "$W/sp/m.txt"; touch -d '1 hour ago' "$W/sp/m.txt"
printf '{"h":"0000000000000000","k":[],"i":[],"g":[],"n":"v"}' > "$W/sp/clean.spec.json"
OQ=$(COPILOT_AGENT_SESSION_ID=$SB "$H/prg-silo.sh" corpus "$W/sp" 2>"$W/spec.err"); ok spec3.rc $? 0
ok spec3.not_in_place "$(grep -c 'spec-only change' "$W/spec.err")" 0; ok spec3.linked "$( [ -L "$OP/m.txt" ] && echo y)" y
# 3. two corpus calls at once on a fresh DIR -> one build
mkdir "$W/r"; cp "$FX" "$W/r/"; : > "$W/n"
(COPILOT_AGENT_SESSION_ID=$SA "$H/prg-silo.sh" corpus "$W/r" > "$W/r1" 2>/dev/null; echo $? > "$W/r1.rc") &
(COPILOT_AGENT_SESSION_ID=$SB "$H/prg-silo.sh" corpus "$W/r" > "$W/r2" 2>/dev/null; echo $? > "$W/r2.rc") &
wait
ok race.rc "$(cat "$W/r1.rc")$(cat "$W/r2.rc")" 00; ok race.one_build "$(runs)" 1; ok race.same_out "$(cat "$W/r1")" "$(cat "$W/r2")"
ok race.db "$( [ -s "$(cat "$W/r1")/case.prg.db" ] && echo y)" y
# 4. PRG_CACHE=0: today's per-session OUT, real files
OC=$(PRG_CACHE=0 COPILOT_AGENT_SESSION_ID=$SC "$H/prg-silo.sh" corpus "$W/d" 2>/dev/null); ok off.rc $? 0
ok off.out "$OC" "$(V $SC)"; ok off.real_built "$( [ -f "$OC/.built" ] && [ ! -L "$OC/.built" ] && echo y)" y
ok off.real_db "$( [ -f "$OC/case.prg.db" ] && [ ! -L "$OC/case.prg.db" ] && echo y)" y
ok off.src "$(jq -r 'select(.k=="file")|.src' "$OC/f84.xlsx.prg.jsonl")" "$OC/f84.xlsx"
#    PRG_CACHE=0 in a session whose view came from the store -> builds real artifacts there (no link reuse)
OA0=$(PRG_CACHE=0 COPILOT_AGENT_SESSION_ID=$SA "$H/prg-silo.sh" corpus "$W/d" 2>/dev/null); ok off.view.rc $? 0
ok off.view.real "$( [ -f "$OA0/.built" ] && [ ! -L "$OA0/.built" ] && [ -f "$OA0/f84.xlsx.prg.jsonl" ] && echo y)" y
ok off.store_kept "$( [ -f "$OA/.built" ] && echo y)" y
# 5. no session: PURL_HOME/prg/<name>, no store
ON=$(env -u COPILOT_AGENT_SESSION_ID PURL_HOME="$W/purl" "$H/prg-silo.sh" corpus "$W/d" 2>/dev/null); ok nosid.rc $? 0
ok nosid.out "$ON" "$W/purl/prg/$NAME"; ok nosid.built "$( [ -f "$ON/.built" ] && [ ! -L "$ON/.built" ] && echo y)" y
# 120 Z.2: default store ($HOME/.copilot/prg-cache) seen under another prefix -- the host reads the aserver's
# /root/.copilot as /root/.officeagent-on/copilot.  cp -a keeps the links; they must resolve inside the copy.
mkdir -p "$W/h/.copilot/session-state/$SA/files"
HOME="$W/h" PRG_CACHE_HOME= COPILOT_AGENT_SESSION_ID=$SA "$H/prg-silo.sh" corpus "$W/d" >/dev/null 2>&1; ok mount.rc $? 0
cp -a "$W/h" "$W/h2"; MV="$W/h2/.copilot/session-state/$SA/files/prg/$NAME"
ok mount.view_resolves "$( [ -f "$MV/.built" ] && [ -s "$MV/case.prg.db" ] && echo y)" y
ok mount.in_copy "$(readlink -f "$MV/.built" | grep -c "^$W/h2/.copilot/prg-cache/")" 1
echo "silo-cache: $pass pass, $fail fail"; [ "$fail" = 0 ]

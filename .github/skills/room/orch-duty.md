ORCH DUTY (94 G; you authored ROOT, so these are yours until it is final):
  1 BACKUP  a second session on ANOTHER box joins this room as *_orchbak; set tmux env
            ORCH_PLAN=NN ORCH_BACKUP=<box>_<name> on your pane (orch-watchdog wakes it).
            The BACKUP never edits the plan doc (user 2026-11-12): it ticks, answers HITL, reposts;
            the plan author (primary orch) alone flips [X]/:measured: -- a backup's finding goes in a room post.
            Room repair: the per-island roster + routine R1-R8 is .github/skills/room/repair-routine.md
            (<island>_repair_orch / <island>_repair_bak; a NOORCH/ROSTER tick row = fix the roster).
  2 TICK    every 10 min while a task is open:  room -c CHAN tick --repair --post
            CTX128K row = a live CLI capped at a 128k window (useless: compaction loop); --repair
            reenvs it when idle; check by hand: cli -r --ctx  (166/165 G5)
            answer every HITL row first (a worker blocks on it); DARK -> repair task posted.
  3 STALE   close what will not run: `room -c CHAN post failed "closed by orch: WHY" --reply-to TID`
            for STALE rows (failed, superseded, no worker, plan says done); then `room clean --report`.
            Only the AUTHOR's failed closes: a room-dispatch re-post needs ROOM_FROM=room-dispatch.
  4 ALLBOX  (R-ALLBOX) a repo change lands on ALL 31 boxes or it is not done.  After any push
            to a pinned repo (or a new archive/ bundle): bin/bench-manifest.sh (re-pin), push,
            fleet-ssh.sh -b all pull='bash /workspace/cluster/bin/box-pull.sh', then
            bin/bench-ready.sh -b all.  A DRIFT row in this tick = repo on >1 sha: converge it
            (pull/bench-deploy the minority boxes) before posting any new task.

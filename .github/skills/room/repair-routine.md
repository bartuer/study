# The repair routine (plan 108, R1-R8) -- every island runs it, with a named orch + backup

Room: **repair**, the one fleet-health room (no new group).  Source of truth for the
design: `.github/REPL/108.reboot.predict.org.txt` and
`.github/REPL/fix.archive/wu-reboot-dark-prevention.md`.  `room -c repair tick` prints
`.github/skills/room/orch-duty.md`, whose rule 1 points here.

## Island roster (108 C.1)

| island | orch (box)               | bak (box)               |
|--------|--------------------------|-------------------------|
| main   | main_repair_orch (cj00)  | main_repair_bak (c10)   |
| odsp   | odsp_repair_orch (c00)   | odsp_repair_bak (c03)   |
| sydney | sydney_repair_orch (c16) | sydney_repair_bak (c14) |

- Boxes default to the tables already in code: orch = island lead/hub (`room.py`
  `GATEWAYS`), bak = sentinel a (`bin/island-watch.sh` `SENTINELS` column a =
  `room.py` `BACKUPS`).  `room.roster()` returns this table.
- **R6:** when a forecast (Phase B) names the orch box, the orch moves to its bak box
  BEFORE the window.  The orch and the bak never sit on the same box.
- Launch all six (idempotent; a live session is left alone, every role re-joins), from any box:
  `bin/repair-roster.sh` (or `bin/repair-roster.sh main` for one island, `--list` to print).
  It starts the tmux+copilot session on the roster box, sets the tmux env, posts the join and
  saves the cli-restore manifest, so the role survives a WSL restart.
- Launch one by hand (session name = the roster name, on its box):
  ```bash
  room -c repair post join "odsp repair orch (108 C.1)"     # from the pane named odsp_repair_orch
  room -c repair tick --repair --post                       # sets ORCH_PLAN=repair ORCH_BACKUP=odsp_repair_bak
  ```
  `orch-watchdog.sh` also sets `ORCH_PLAN=repair ORCH_CHAN=repair
  ORCH_BACKUP=<island>_repair_bak` on any `*_repair_orch` pane missing them (108 C.3), so a
  STALL orch (30 min, with an open/claimed repair task) wakes its island bak on
  `BACKUPS[island]` (override per pane: tmux env `ORCH_BACKUP_BOX`).
- `room -c repair tick` flags the roster (108 C.2):
  - `NOORCH island - orch|bak,..` -- no LIVE (in `cli -r`) joined `<island>_repair_orch`/`_bak`.
  - `ROSTER island - a,b SAMEBOX X` -- orch and bak on one box: one reboot takes both.
  - `ROSTER island - name@X FORECAST` -- a role sits on a box with a pending forced restart
    (`~/.fleet/wu-forecast.tsv`, written by Phase B `wu-forecast.sh`; `ROOM_WU_FORECAST` overrides).

## The routine

| #  | routine                 | trigger                                   | exact command (who)                                                                 |
|----|-------------------------|-------------------------------------------|-------------------------------------------------------------------------------------|
| R1 | room clean              | every tick: STALE rows, superseded tasks  | orch: `room -c repair post failed "closed by orch: WHY" --reply-to TID`; then `room -c repair clean --report` |
| R2 | restart failed sessions | session ERR / EXITED / STALL orch         | auto: `orch-watchdog.sh` (timer).  orch: `ssh BOXwsl python3 /workspace/cluster/bin/session-rescue.py rescue NAME` or `cli s:NAME --rescue` |
| R3 | recover dark WSL        | tick `CLAIM .. DARK` / svc `ssh:down`     | repair task (`room -c repair tick --repair`): under maint (`room -c repair post maint "box=BOX until=+60m R3"`), from a same-island peer `bin/wsl-wake.sh BOX_IP PEERwsl` (Phase D: `--dcom`), then `ssh BOXwsl sudo bash /workspace/cluster/bin/box-bootstrap.sh` -> RESULT READY |
| R4 | notify unavoidable login| R3 exit 2 (NO LOGON) after --dcom fails   | orch: `room -c repair post issue "BOX (HOST) dark: Windows up, no logon. RDP sign in from a real laptop, then Disconnect (not Sign out)" --to human` |
| R5 | forecast the wave       | RebootRequired / USO NextRunTime          | svc-reconcile (Phase B): `bin/wu-forecast.sh -b all --rdp-list`; forecast issue + `maint` + RDP-login list |
| R6 | lead handover           | forecast / `ROSTER .. FORECAST` names an island lead or orch box | orch: hand the open wave to `<island>_repair_bak` (`room -c repair post ack "handover to ISL_repair_bak until BOX back" --to ISL_repair_bak`); for a hub (cj00): `ssh c10wsl systemctl start room-dispatch` only while the hub is DOWN, stop it after |
| R7 | answer HITL first       | tick `HITL` row                           | orch: `room -c repair post ack "ANSWER" --reply-to HID` (a stale svc HITL: re-read `recipes.sh svc -b BOX --tsv` first) |
| R8 | converge DRIFT          | tick `DRIFT` row (repo on >1 sha)         | orch: `.github/skills/fleet_ssh/fleet-ssh.sh -b all pull='bash /workspace/cluster/bin/box-pull.sh'`, then `bin/bench-ready.sh -b all` |
| R9 | managed early restart   | `wu-forecast.sh -b all --candidates` row `idle yes` days before the forced wave | orch: `bin/wu-restart.sh --dry-run BOX` -> post hitl with the planned time --to human; on the ack `bin/wu-restart.sh --ack HID BOX` (one box per island; workers first, lead last after R6) |

R9 (managed early restart, `wu-restart.sh`) lands with Phase G.5.

Every tick (orch-duty rule 2): `room -c repair tick --repair --post`, then work the rows
top-down: HITL (R7) -> NOORCH/ROSTER (roster, R6) -> CLAIM DARK (R3/R4) -> STALE (R1)
-> DRIFT (R8).

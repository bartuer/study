---
name: session_resume
description: Restart the CURRENT Copilot CLI session so it picks up the latest env (~/.bashrc, ~/.bashrc.d, new exports like COPILOT_EDITOR) and comes back to the SAME session id. Writes /tmp/resume.sh; the user types /exit and runs it in the same pane. Use when the user says "resume script", "pick up the new env", "restart this session", "/session_resume", or asks whether `copilot --resume` / `source ~/.bashrc` reaches the running session. For a live change WITHOUT restart prefer cluster bin/cli-env-inject.sh (plan 156 B).
---

# session_resume

## Why this exists

| way                                      | reaches the running CLI?                    |
|------------------------------------------|---------------------------------------------|
| `source ~/.bashrc` in the pane / a tool  | no -- only that shell; the CLI keeps its env |
| `tmux set-environment -g`                | no -- new panes only                        |
| `copilot --resume` (no id)               | opens a session PICKER (not auto-latest); env = the launching shell's |
| `copilot --continue`                     | most recent session -- may be ANOTHER pane's |
| `copilot --resume=<id>` from a fresh env | YES, this skill                              |
| `bin/cli-env-inject.sh NAME VAL PID`     | YES, live, no restart (lazily-read vars only, plan 156) |

The env a CLI sees is fixed at exec.  So a restart must (1) load the new
env and (2) resume the exact id.  `/tmp/resume.sh` does both.

## Do

1. From a shell tool INSIDE the session to restart:

       /workspace/cluster/.github/skills/session_resume/make-resume.sh   # -> /tmp/resume.sh

   It reads the id from `$COPILOT_AGENT_SESSION_ID`, copies the launcher's
   argv (drops old `--resume/-r/--continue`) and cwd, and prints the script.
2. Tell the user: `/exit`, then `/tmp/resume.sh` in the same tmux pane.
   The script sources ~/.bashrc (with PS1 set, so the non-interactive
   `[ -z "$PS1" ] && return` guard does not skip it), cds, and
   `exec copilot <argv> --resume=<id>`.
3. After resume, verify: `echo $COPILOT_EDITOR` in a tool shell (children
   inherit the CLI's env).

## Notes

- Several sessions in one box: each needs its own script -- pass a path:
  `make-resume.sh /tmp/resume.$COPILOT_AGENT_SESSION_ID.sh`.
- Do not run it while a turn writes files; /exit first.

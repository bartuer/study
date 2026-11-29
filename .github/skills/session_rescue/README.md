# session_rescue — quick reference

Three tools in this skill, in increasing scope:

| tool | purpose | one-liner |
|---|---|---|
| `repair.py` | fix orphan `tool_use` blocks in `events.jsonl` so a corrupt session resumes | `python3 repair.py <name\|uuid\|path>` |
| `pack.py`   | bundle a whole session (events + per-session sqlite rows + skills + plan docs) into a portable `.session.tar.gz` | `python3 pack.py <name\|uuid\|path>` |
| `unpack.py` | install a `.session.tar.gz` into a fresh GHCP container's `~/.copilot/` | `cd <extracted>; python3 unpack.py` |

`SKILL.md` is the long-form description that the skill router reads.
This file is a copy-paste cheat sheet.

---

## 1. repair — fix a corrupt session in place

```bash
# By session name (resolved via ~/.copilot/session-store.db)
python3 .github/skills/session_rescue/repair.py dc.research

# By UUID
python3 .github/skills/session_rescue/repair.py a948a8cc-ff19-43a2-ae6f-46a9bdf446c4

# By explicit path
python3 .github/skills/session_rescue/repair.py /root/.copilot/session-state/<uuid>/events.jsonl
```

What it does — fixes **two** corruption classes in one pass:
- Resolves name → UUID via `session-store.db` (fallback: scan `workspace.yaml`s).
- **Orphan tool_use:** scans for `tool.execution_start` with no matching
  `tool.execution_complete`, and injects a minimal synthetic completion for each.
  → API 400 `tool_call_ids did not have response messages`.
- **Empty assistant message:** scans for `assistant.message` with neither
  `content` nor `toolRequests` (usually from skipping an `ask_user`), removes it,
  and re-parents its children onto the removed event's parent.
  → API 400 `Assistant message must have either content, tool_calls, or function_call`.
  Opt out with `--no-empty-assistant`.
- Backs up the original to `events.jsonl.bak`, preserves mode 0600.
- Exits 0 when there's nothing to fix, so it's safe to run as a no-op probe.

```bash
# orphan-only mode (skip empty-assistant removal)
python3 .github/skills/session_rescue/repair.py dc.research --no-empty-assistant
```

> **If an orphan-only repair "succeeds" but the session still 400s on resume**,
> the cause is the empty-assistant class. Check the request payload / L-server
> prompt log for the exact error string to disambiguate. The default run fixes
> both, so a single `repair.py <session>` normally clears it.

Rollback:
```bash
mv events.jsonl.bak events.jsonl && chmod 600 events.jsonl
```

---

## 2. pack — bundle a session for transport

```bash
# Bundle the named session into <cwd>/<name>.session.tar.gz
python3 .github/skills/session_rescue/pack.py dc.gt

# Pick output path
python3 .github/skills/session_rescue/pack.py dc.gt -o /tmp/out/dc.gt.session.tar.gz

# Skip the REPL plan-doc bundle (smaller archive)
python3 .github/skills/session_rescue/pack.py dc.gt --no-repl

# Auto-heal events.jsonl before packing (recommended)
python3 .github/skills/session_rescue/pack.py dc.gt --with-events-rescue
```

### Archive layout

```
<name>.session.tar.gz
├── MANIFEST.json                            # tool_version, sha256s, row counts
├── unpack.py                                # the installer (mode 0755)
├── session-store.schema.sql                 # CREATE TABLE IF NOT EXISTS …
├── session-store.sql                        # INSERT OR REPLACE for this session
├── session-state/<uuid>/                    # events.jsonl, session.db, checkpoints/ …
├── skills/
│   ├── org_plan/        # the three plan-execution skills
│   ├── exec_plan/
│   └── session_rescue/  # ← this skill (pack/unpack/repair self-contained)
└── repl/                                    # plan docs, if --with-repl (default)
    ├── *.org.txt                            # top-level plan docs
    ├── *.md                                 # top-level summaries
    └── pdf/…                                # rendered references
```

### What pack.py bundles vs skips

| under `<session.cwd>/.github/REPL/` | bundled? |
|---|---|
| `*.org.txt`, `*.md` (top-level) | ✅ |
| `pdf/` | ✅ |
| `dceval/` | ❌ (eval sweep outputs, hundreds of MB) |
| `fix.archive/` | ❌ (archived run logs, hundreds of MB) |
| `velixo-docs/` | ❌ |

| under `~/.copilot/session-state/<uuid>/` | bundled? |
|---|---|
| `events.jsonl`, `session.db`, `workspace.yaml`, `vscode.metadata.json` | ✅ |
| `checkpoints/`, `files/`, `research/` | ✅ |
| `inuse.<pid>.lock` | ❌ (live-process pid lock) |
| `*.bak`, `*.tmp`, `*.repaired` | ❌ |

| in `~/.copilot/session-store.db` | bundled? |
|---|---|
| rows in `sessions`, `turns`, `checkpoints`, `session_files`, `session_refs` matching the UUID | ✅ |
| `dynamic_context_items`, `forge_trajectory_events`, `search_index*` (FTS5) | ❌ |

### Full pack.py CLI

```text
python3 pack.py <session>
    <session>                  name (lookup in store.db) | uuid | dir | events.jsonl path
    -o, --output PATH          output tar.gz path (default: ./<name>.session.tar.gz)
    --sandbox-home DIR         override $HOME (for testing against /tmp sandboxes)
    --include-skills DIR …     extra skill dirs to bundle (additive)
    --with-events-rescue       run repair.py on the source events.jsonl first
    --no-repl                  skip <session.cwd>/.github/REPL/ bundling
    --repl-root DIR            override the REPL source dir
```

---

## 3. unpack — install a bundle into a fresh container

```bash
# On the destination machine:
mkdir -p /tmp/unpacked && cd /tmp/unpacked
tar xzf /path/to/<name>.session.tar.gz
python3 unpack.py
```

That's it. The installer:

1. Reads `MANIFEST.json`, verifies `session_state_sha256` over the extracted tree.
2. Verifies `repl` sha256 too (if the bundle has one).
3. Refuses to clobber an existing `~/.copilot/session-state/<uuid>/` without
   `--force` — exits 1 with no mutation.
4. Stages session-state into a `.staging` sibling.
5. Creates `~/.copilot/session-store.db` from `session-store.schema.sql` if
   it doesn't exist yet, then applies `session-store.sql`
   (wrapped in `BEGIN; COMMIT;` — atomic per session).
6. Stages skills + repl into `.staging` siblings.
7. Runs the bundled `skills/session_rescue/repair.py` as an integrity gate
   against the staged events.jsonl — rolls everything back on non-zero exit.
8. `mv`s staging dirs into final place. Sets `~/.copilot/` mode 700,
   `events.jsonl` mode 600, `repair.py` mode 755.

### Full unpack.py CLI

```text
python3 unpack.py
    --home DIR              target HOME (default: $HOME)
    --bundle-root DIR       extracted bundle root (default: cwd)
    --force                 overwrite existing session-state/<uuid>/
    --skill-dest home|repo|none
                            home → ~/.copilot/skills/   (default)
                            repo → <session.cwd>/.github/skills/
                            none → skip skill install
    --repl-dest cwd|none|PATH
                            cwd  → <session.cwd>/.github/REPL/   (default)
                            none → skip repl install
                            PATH → explicit destination directory
    --no-sql                skip session-store.db mutation
    --no-rescue             skip the repair.py integrity gate
    --dry-run               print planned actions, don't modify anything
```

---

## End-to-end recipes

### Pack on machine A, ship to machine B

```bash
# On A — bundle the session you want to resume on B
python3 .github/skills/session_rescue/pack.py dc.research --with-events-rescue
ls -la dc.research.session.tar.gz                            # ~few MB

# Transfer
scp dc.research.session.tar.gz user@machine-b:/tmp/

# On B — install into a fresh ~/.copilot/
mkdir -p /tmp/unpacked && cd /tmp/unpacked
tar xzf /tmp/dc.research.session.tar.gz
python3 unpack.py                                            # installs into $HOME

# Resume
copilot session resume dc.research
```

### Rescue a corrupt session you can't reopen

```bash
# Diagnose & heal in place
python3 .github/skills/session_rescue/repair.py dc.research

# Or: rescue → bundle → ship (so the rescued session lives on elsewhere)
python3 .github/skills/session_rescue/pack.py dc.research --with-events-rescue
```

### Move skills + plan docs between containers (no session)

The repl + skills payload is the *cognitive context* of the project. If you
just want the plan docs and skills on a new container without restoring a
specific session, pick the smallest dummy session you have and unpack with
`--no-sql`:

```bash
python3 .github/skills/session_rescue/pack.py hi          # tiny session
scp hi.session.tar.gz dest:/tmp/
ssh dest
cd /tmp && mkdir unpacked && tar xzf hi.session.tar.gz -C unpacked
cd unpacked && python3 unpack.py --no-sql --no-rescue     # skills + repl only
```

### Dry-run before committing

```bash
cd /tmp/unpacked && python3 unpack.py --dry-run
```

Prints every planned target path without touching disk.

---

## Sandboxed development / testing

`sim_bootstrap.sh` materialises a fake `~/.copilot/` tree under
`/tmp/session-tool-sim/src_home` so you can iterate on pack/unpack without
risking the live runtime:

```bash
# Snapshot the named session into the sandbox
bash .github/skills/session_rescue/sim_bootstrap.sh dc.gt

# Run pack against the sandbox HOME
HOME=/tmp/session-tool-sim/src_home python3 \
  .github/skills/session_rescue/pack.py dc.gt \
  -o /tmp/session-tool-sim/out/dc.gt.session.tar.gz \
  --sandbox-home /tmp/session-tool-sim/src_home

# Unpack into the sandbox dest HOME
mkdir -p /tmp/session-tool-sim/extracted
tar xzf /tmp/session-tool-sim/out/dc.gt.session.tar.gz -C /tmp/session-tool-sim/extracted
cd /tmp/session-tool-sim/extracted
HOME=/tmp/session-tool-sim/dest_home python3 unpack.py --home /tmp/session-tool-sim/dest_home
```

The sandbox snapshot uses `sqlite3 .backup` so even a running CLI's
session-store.db can be safely copied.

---

## Exit codes

| code | meaning |
|---|---|
| 0    | success (or "no orphans" for repair.py) |
| 1    | destination exists, no `--force` (unpack only — no mutation) |
| 2    | bad args / missing source / missing bundle file |
| 3    | bundle `tool_version` major mismatch (unpack only) |
| 4    | sha256 verification failed (unpack only) |
| 5    | SQL apply failed — staging rolled back (unpack only) |
| 6    | integrity gate failed — staging rolled back (unpack only) |

---

## See also

- `SKILL.md` — long-form skill description (read by the skill router)
- `repair.py` — orphan tool_use repair logic, also reusable as a library
  (`from repair import resolve_events_path, scan_orphans, repair_file`)
- `.github/REPL/25.session.tool.org.txt` — the plan doc that drove pack/unpack
- `.github/REPL/fix.archive/25.session.tool.smoke-results.md` — round-trip evidence

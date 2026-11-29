---
name: ssg
description: Grade a skill without Excel, an API key, or a separate model endpoint — copy the skill plus its corpus into a throwaway jail and let the Copilot CLI actually LOAD it, then score the answers. Use when the user says "ssg", "/ssg", "ssg-sim", "/ssg-sim", "bench <skill>", "run the simulator", "grade this skill", "sim-cases", "evalset", or asks how a skill scores, whether it is grounded in its corpus, or why a bench run reported the wrong number.
---

# SSG simulator

Test another skill without Excel, an API key, or a separate model endpoint.

## What to ASK before you run — the slot table

The verbs cost wildly different amounts, so they get different front
doors. **Ask only for the slots the verb actually needs**, in ONE `ask_user`
call, then run. Never ask slot-by-slot, and never ask for a slot the user
already named in their utterance.

| verb                 | ASK for                      | never ask                    |
|----------------------|------------------------------|------------------------------|
| `run` / `answer`     | **skill, model**             | jobs, cases (meaningless — one turn) |
| `bench`              | **skill, model, cases, jobs**| —                            |
| `create <yaml>`      | — (nothing)                  | everything — the yaml IS every slot |
| `debug <run_dir>`    | — (nothing)                  | everything — the run dir IS every slot |
| `models`             | — (nothing)                  | everything — it only LISTS   |

Why the split: `run` is ONE turn against ONE skill — `cases`/`jobs` have
nothing to act on, so asking for them is noise. `bench` grades N cases
concurrently and **bills per case** (R-CREDIT), so `cases` and `jobs` are the
two knobs that decide what the run COSTS and how long it takes. Those must be
the user's choice, not a silent default.

`create` and `debug` ask for **nothing**. Both spend zero model credits and
read their entire input from the single path the user already named — the
creation yaml, or the run dir. A prompt there would be pure friction. If that
one path is missing, don't interrogate the user slot-by-slot: say which path
you need and stop.

Defaults to offer (so the user can just accept them):

- **skill** — the latest generated/updated skill (`skill=latest`).
- **model** — **`gpt-5.6-luna`** (the ssg default: the FASTEST metered
  model at 46s/case, graded to width 12). ⚠️ It is also the LEAST accurate
  at 30%, but see `models.md`: 23 of its 35 failures are one rule SKILL.md
  never teaches, so that is a prose defect, not a model verdict. Name
  another to pin it, or `host-default` to use the host's own.
- **cases** — `10` is the cheap smoke size; the full `bench/sim-cases` is the
  real baseline.
- **jobs** — omit it. The width is resolved PER MODEL from the measured
  `MODEL_WIDTH` table (**every ghcp model → 12**, graded 2026-08-19;
  lserv → 10); an unprofiled model falls back to `DEFAULT_JOBS=10`. An
  explicit `--jobs N` always wins.

**Skip the ask entirely when the utterance already carries the slots** —
`ssg bench velixo-dc 10 --model gpt-5.6-luna` is fully specified, so just run
it. Whatever you infer instead of asking is disclosed by the SOURCE/TERM/TASK
echo on stderr, so an inferred slot is never silent.

## Start here — the verbs

```bash
S=.venv/bin/python\ .github/skills/ssg-sim/server.py

# grade N cases from the skill's own bench/sim-cases
$S bench velixo-dc 10 --corpus /workspace/crawler/velixo

# one ad-hoc utterance, answer printed to stdout (`answer` == `run`)
$S run velixo-dc "Show the ending balance for account 1000." \
     --corpus /workspace/crawler/velixo

# the skill is OPTIONAL on both verbs -- omit it for the latest skill.
# A lone token that does not name a skill is treated as the QUERY.
$S run "Show the ending balance for account 1000."
$S answer velixo-dc "What does SI.QUERY do?"

# SEE the parallel progress bar with ZERO credits (no model/corpus).
# Run it in YOUR OWN terminal -- the live \r bar needs a real TTY.
$S demo            # 8 cases, 4-wide, simulated stages
$S demo 6 3        # 6 cases, 3-wide

# --- the two ends of the loop; both cost ZERO credits ----------------
# FIRST step: a creation yaml -> the plan you are about to author.
$S create creation_config/wisesheets.yaml

# LAST step: root-cause a finished run (`rca`/`analyse`/`report` alias it)
$S debug /workspace/ssg-sim/run_<time>_<skill>_<hex>
$S debug            # omit the dir -> newest run WITH VERDICTS (prints which)

# WHICH models can this box actually grade on?  Zero credits.
$S models
```

`models` answers the one slot a user cannot guess. It lists the GHCP models
alongside the **L-server** models (the Ollama-shaped endpoint on the WSL host),
marking each row `provider / metered / width`. That is the real decision: an
L-server model costs **zero premium requests**, but only 2 of the 11 have a
GRADED width; the rest sit at an inherited 10 against a single shared WSL
process — profile before you bench wide on one. The ghcp result (12 clean on
all 8) does NOT carry over: those are separate processes.

⚠️ **The host endpoint is resolved by a LADDER, not one method — and this is
not portable-by-accident.** Measured probing `:11434` from two containers:

| candidate              | officeagent-dev | ssgagent    |
|------------------------|-----------------|-------------|
| default gw 172.17.0.1  | unreachable     | unreachable |
| `host.docker.internal` | OPEN            | **unreachable** |
| the WSL host IP        | OPEN            | OPEN        |

So the bridge **gateway is not the host** (don't infer it from
`/proc/net/route`), and `host.docker.internal` works on the dev box but resolves
to nothing on a fleet node. The ladder is: `$SSG_LSERVER_URL` /
`$COPILOT_PROVIDER_BASE_URL` → `Host host` in `~/.ssh/config` (present in both
containers) → `host.docker.internal`. The winning rung is always printed.
`models` **exits 0 even when the L-server is down** — a lister that fails
because one provider is absent is worse than no lister.

### L-server models load AUTOMATICALLY — just name one

There is **no flag and no env plumbing**. Name an L-server model and `bench` /
`run` route to it:

```bash
$S bench velixo-dc 10 --model claude-sonnet-4-5 --corpus /workspace/crawler/velixo
```

On a box **without** an L-server, nothing changes — same argv, same child env,
same output. On a box **with** one, the anthropic family simply appears as a
bench candidate, at `premiumRequests: 0`.

Routing is by **exact** model id against the live list. The two families are
disjoint, but ⚠️ **two pairs sit one character apart** —
`mai-code-1.1-flash` (ghcp) vs `mai-code-1-flash` (lserver), and
`gpt-5.6-luna`/`sol` (ghcp) vs `gpt-54-mini` (lserver). A typo therefore flips
provider, meter *and* width at once, so nothing is prefix- or fuzzy-matched.

The provider vars are set on the **child env only**, never process-wide. That is
deliberate: a process-wide binding is the actual defect behind the L-server
scrub — an inherited, invisible provider makes graded runs incomparable.
Derived per child from the model you named, it is visible and reproducible, and
`report.json` now records `provider` alongside `model`.

⚠️ **A bad `--model` does not fail the run** — it warns and retries on the host
default, so a broken route looks like a successful run. **Read the verdict's own
`model` field** (the model that actually answered); it is the only proof.

These close a loop — `create` turns a vendor yaml into the plan to author, the
plan produces a skill, `bench` grades it into a run dir, and `debug` reads that
run dir to say what to change, which lands back in the yaml or the plan:

```
   creation_config/<v>.yaml
         │  create
         ▼
   .github/REPL/NN.<v>.org.txt ──(author, /crawl_plan)──► skills/<v>-dc/
         ▲                                                     │ bench
         └──────── debug ◄──── run_<time>_<skill>_<hex>/ ◄─────┘
```

Neither end authors anything: `create` prints the plan path and derived layout,
then stops (authoring is Layer 1 — `/org_plan`); `debug` only reads.

### Live bench progress in the GHCP CLI status line

A running `bench` can never animate its `\r` bar in the GHCP CLI TUI (the
agent's stderr is a pipe, not your PTY). So instead each `bench` publishes a
snapshot to `$SSG_SIM_PROGRESS` (default `/tmp/ssg-bench-progress.json`) on
every event, and `statusline.sh` — wired into `~/.copilot/settings.json` as
`statusLine.command` — reads it and renders one line in the footer.

`scripts/env_check.sh --fix` writes that wiring for you:

```json
{
  "statusLine": { "command": "<repo>/.github/skills/ssg-sim/statusline.sh" },
  "footer":     { "showCustom": true }
}
```

`footer.showCustom` gates whether the custom line renders at all. It
**defaults to true** (`custom: t.footer?.showCustom ?? !0`, app.js v1.0.81-0),
so its absence is not a bug — but the in-app status-line settings dialog
*writes* the key, so a user who has toggled it there can have `false`
persisted, and then the command is wired, `statusline.sh` is perfect, and
nothing appears. We set it explicitly so that state can't happen silently.

That line carries ONLY the ssg run identity + live progress:

```
<skill> | <jail> | <model> | <N> cases · <done>/<total> · #<case>.<stage> "query…"
```

`<skill>`/`<jail>` are shown as **basenames** (last path segment only — the
common parent dirs are footer noise); `<N> cases` is the total case count;
`<done>/<total>` is finished/total cases; the event tag is `#<case>.<stage>`
plus a ≤24-char form of that case's query.

It deliberately does NOT repeat the folder / branch / AIC that the CLI's OWN
native footer already shows — our `statusLine.command` output is a SEPARATE
line rendered *below* the native footer (measured in app.js v1.0.81-0); we
cannot merge into that native line, so instead of duplicating it we drop it and
show only what the native footer lacks. **When no bench is running this line is
BLANK** — it exists only during a bench. It clears itself when the bench
finishes (`close()` writes `active:false`) or goes stale (>15s without a tick).
Publishing is best-effort and exception-swallowing — it never gates or breaks a
run — and is INDEPENDENT of `--quiet`/TTY (that is the point: the footer is the
only place progress shows when stderr can't). `demo` does NOT publish
(zero-cost eyeball only). Restart the CLI session after editing `settings.json`
to pick up the `statusLine` hook.

#### Whether the CLI polls is VERSION-DEPENDENT — check before you assume

Measured by `grep -c refreshIntervalSeconds` on each `app.js`:

| build             | native timer | footer during a bench          |
|-------------------|--------------|--------------------------------|
| 1.0.79 … 1.0.81-0 | **yes** (`$xi` → `setInterval`, driven by `statusLine.refreshInterval`) | updates live |
| **1.0.81-1**      | **no** — removed | **freezes** (see below) |

On a build with no timer the CLI re-runs `statusLine.command` only when its
**own UI re-renders** (a turn, a tool call, a keypress). During a long `bench`
the agent sits inside ONE tool call, nothing re-renders, and the footer freezes
at whatever `k/N` it showed when the bench started — usually **blank**, because
the first progress tick has not landed yet. A frozen line and a broken line look
identical from outside, which is how this repeatedly gets misdiagnosed as "the
status line is broken" or "a bad CLI version".

Two ways to get a moving line on such a build:

1. **Restore the timer** — `scripts/patch_statusline_refresh.sh` re-adds a
   `setInterval` around the CLI's own debounced refresh fn. It is a **no-op on
   builds that still have the native timer**, idempotent, backed up, and
   `--restore`-able. `env_check.sh --fix` runs it automatically. Note a
   `copilot update` replaces `app.js` and silently reverts it — env_check
   re-detects and re-patches on the next run.
2. **An external watcher** (below) — works on any build, no bundle edit.

**Do NOT put `watch` inside `statusline.sh`.** The CLI captures that command's
output only when it **exits**, and kills it after **10 s** — a `watch` never
exits, so it is killed and the line renders empty. `statusline.sh` must stay a
single-shot, fast, read-only print.

Run the refresher as a separate process instead — start it in the background
when a bench starts:

```bash
watch -n 1 .github/skills/ssg-sim/statusline.sh        # a spare terminal
.github/skills/ssg-sim/bench-watch.sh &                # or the wrapper
```

`bench-watch.sh` is that loop with the ends tied off: at a **TTY** it `exec`s
real `watch`; with **no TTY** it degrades to a plain timestamped append loop,
because a headless `watch` emits alternate-screen escapes and a banner
(measured: 190 bytes of soup for a 3-byte payload) — the same TTY / not-a-TTY
ladder `ProgressLine` already follows. It prints only when the line **changes**,
and **self-reaps** (exit 0) once the bench goes inactive, so a backgrounded copy
never outlives its run.

Both REALLY LOAD the skill: the server copies `skills/<name>/` plus the
corpus into a throwaway jail and runs `copilot -p "/<name> ..."` with
`cwd=<jail>`. The child then uses the skill's OWN `scripts/search.sh`. This
is the arm to trust, and it is the default for `bench`/`run`.

⚠️ **A run whose skill did not load is a VOID measurement, not a low score.**
`sample_via_skill` raises unless the skill appears in `skillsLoaded`. Verified
able to go RED: an empty jail raises rather than grading a confident,
ungrounded answer.

⚠️ **The jail excludes the answer key by SHAPE, not by name** (`*.golden.json`,
`queries.jsonl`, `bench/`). An exact-name list already leaked
`recipes/period-to-date-balances.golden.json` once. If you add a fixture,
check a BUILT jail, not the ignore list.

⚠️ **`--corpus` is mandatory in practice.** A loaded skill with no corpus still
answers — from model memory or `web_fetch` — so the run looks fine and the
number is worthless. `bench`/`run` exit 2 rather than let that happen.

⚠️ **Builtin skills load in every jail.** `customize-cloud-agent` and
`github-pr-media` ship inside the CLI bundle and appear even in an empty
directory; `copilot skill` has no disable verb. Neither has any Excel or
vendor surface. The jail guarantees one PROJECT skill, not one skill.

⚠️ **`summary.by_tool` is meaningless on the load arm** (everything reports
`NONE`). That arm is a single leg with real scripts, so no mock tool is ever
selected. `by_tool` only means something on the legacy prompt-paste arm below,
and the two are NOT comparable.

## Invoking this as a skill vs. as an MCP server

These are TWO mechanisms and they fail for different reasons. `/ssg-sim` is
SKILL discovery; `simulate_excel_agent` is an MCP TOOL. Registering one does
nothing for the other.

**Skill route** — `/ssg-sim` in the TUI. Requires YAML frontmatter with
`name` and `description`. ⚠️ This file shipped WITHOUT frontmatter and was
silently absent from `/`-completion for its whole life; the CLI does report
it, but only at the very END of `copilot skill list`:

```
✖ The following skills failed to load:
  • .github/skills/ssg-sim/SKILL.md: missing or malformed YAML frontmatter
```

**Run `copilot skill list` and read the LAST lines before concluding a skill
"does not load".** It names the file and the reason.

**MCP route** — the server is NOT auto-started by living in `.github/skills/`.
It must be registered:

```bash
copilot --additional-mcp-config @.github/skills/ssg-sim/mcp-config.json
```

then call `simulate_excel_agent` / `run_simulation_cases`. `@` means "read
this path"; without it the argument is parsed as a literal JSON string.
⚠️ `simulate_excel_agent` samples through the host and is **TUI-only** (see
below) — under `-p` it auto-declines. `bench`/`run` above have no such limit,
which is why they are the preferred route.

## The legacy prompt-paste arm (ablation control)

`--run-cases` WITHOUT `--load-skill` splices `SKILL.md` into the system prompt
instead of loading it. Retained deliberately as the control: it measures what
the model does when the text is handed to it rather than discovered.

## Two model routes — and why the headless one is preferred

| binding | how | when it works |
|---------|-----|---------------|
| `mcp-sampling` | `ctx.session.create_message` | ONLY with an interactive TUI |
| `copilot-cli-headless` | shells out to `copilot -p` | anywhere, incl. scripts |

Neither uses an API key, endpoint, or proxy: both spend the host CLI's own
credentials.

⚠️ **MCP sampling is TUI-ONLY, and it fails SILENTLY.** This cost a lot of
time, so it is written down. In the shipped CLI bundle:

```js
buildMcpSamplingHandler(){ return async (e,n,r) => {
    if (this.hasEventListeners("sampling.requested"))
        return this.pendingRequests.requestSampling(e,n,r) } }
```

The only `sampling.requested` listener is a React `useEffect` in the TUI. With
no TUI there is no listener, the handler returns `undefined`, and the caller
substitutes a canned envelope: `{role:"user", stopReason:"cancelled",
content:{text:"The user cancelled the request."}}`.

That envelope is doubly deceptive. It trips pydantic-ai's assistant-role
assertion, so the failure first surfaces as a LIBRARY error and reads like a
protocol bug; fix that and the text says a USER CANCELLED, when in fact
**nobody was ever asked**. A silent auto-decline is indistinguishable from a
human refusal. The traffic log is the arbiter: a 58 KB request answered in
9 ms with `model: "unknown"` means nothing was ever inferred.

This is a property of the SAMPLING CHANNEL, not of headless model access.
`copilot -p` reaches a model perfectly well from a script — do not generalise
one channel's limit into "graded runs need a human".

**Always check the `model` field in every verdict.** Under `--run-cases` the
CLI reports the model that ACTUALLY answered (`assistant.message.data.model`),
which is strictly better evidence than MCP sampling, where the server cannot
select the host model and the requested name is not proof of the answering
one.

The headless child runs in a jail directory with `--disable-builtin-mcps`.
Without a jail it inherits the calling repo's `copilot-instructions.md`,
skills and MCP servers, and **the grade measures the repository instead of
the skill under test.**

⚠️ `--available-tools=none` is REJECTED at runtime ("Unknown tool name in the
tool allowlist") and never disabled anything — the isolation was always the
jail's doing. It also suppresses the `<available_skills>` block, so it must
never be added to the skill-load route. An earlier bare `--available-tools=`
was a different bug: flag present, value absent, all 20 tools kept.

## Debugging a run — start with `debug`

```bash
$S debug /workspace/ssg-sim/run_<time>_<skill>_<hex>     # rca / analyse / report all work
$S debug                                                 # newest run with verdicts
```

**The run dir is optional.** Bare `debug` picks the newest run dir that
contains a `report.json`, and prints which one it chose. The `report.json`
filter is the whole point: `run` (one ad-hoc utterance) ALSO creates a
`run_*` dir, but it holds only `.copilot` — no legs, no report. Defaulting to
"newest `run_*`" would therefore fail with *"no report.json"* while a
perfectly debuggable bench sat one entry down, which is exactly what happened
before this existed. Name-sort is time-sort (the stamp leads the name, by
contract), so the pick needs no `stat()`.

It is `digest` plus the assembly you would otherwise do by hand. It locates
the four corpora a root-cause needs — (a) the per-leg traffic, (b) the **jail**
(the skill copy the model actually read; jails are reaped, so it falls back to
the LIVE skill and says so), (c) the plan that produced the skill, (d) the
child's own `.copilot` (absent before commit `0d79430`) — and adds two
findings you cannot get any other way:

- **FAIL SPLIT — `N infra (error:true)` vs `N content`.** `_grade_one_case`
  catches *every* exception into `verdict:FAIL`, so a harness crash and a wrong
  answer look identical by verdict. This split decides whether the measurement
  is even valid before you read the score.
- **EXPECTED-FUNCTION CHECK — retrieval vs coverage.** For each "expected
  vendor function did not appear" failure it greps the corpus. Documented but
  not produced ⇒ a **retrieval** defect; absent from the corpus ⇒ a
  **coverage** defect. Opposite fixes, and the verdict alone cannot tell them
  apart.

It also reports which legs used `scripts/search.sh` vs brute-force
`grep`/`view`. Beware that probe: a naive `grep -l search.py` over the streams
matches SKILL.md *text* inside the jail and reports 7/7 when the truth is 1/7 —
it must be scoped to the `command` of a `bash` `tool.execution_start`. (Same
family as the `.load()` grader bug: a check aimed at the wrong thing can only
come back green.)

`debug` returns `digest`'s exit code, so **rc=1 means the run had failures**,
not that `debug` failed.

### The traffic log itself

Every sampled leg is written to disk as a request/response PAIR, in the same
shape as a real capture. Default `/workspace/ssg-sim`; override with
`--traffic <dir>` or `SSG_SIM_TRAFFIC=<dir>`.

A graded run (`--run-cases`) does NOT write into that directory flat. It
creates its own run directory under it and puts every leg plus `report.json`
inside, so a 40-case run's ~240 files stay together instead of burying the
ad-hoc traffic. The name carries the **skill** so a run is recognisable in
`ls` without opening `report.json`:

```
run_<ISO-time>Z_<skill>_<6hex>
run_2026-08-16T10-45-06-764Z_velixo-test_c1d6d2
```

Field order is a contract, not a style choice. **Time stays first** because
`prg-log.sh latest` sorts by NAME to sort by TIME (it never calls `stat`);
leading with the skill would group by skill and make `latest` return
whichever skill sorts last. The **hex suffix stays** because three runs once
collided inside a single millisecond — the stamp alone is not unique under a
parallel launch. The `-dc` suffix is trimmed (every generated skill has it,
so it distinguishes nothing).

`prg-log.sh` scans with `find -maxdepth 1`, so run directories are invisible
to a scan of the parent — point `--corpus` at the run directory to query one
run:

```bash
prg-log.sh --corpus /workspace/ssg-sim/run_2026-08-16T10-45-06-764Z_velixo-test_c1d6d2 count-by-model
```

Prefer the default. Passing `--traffic /tmp/...` hides an entire run from
the directory everyone else watches; if you must override it, say so when
you report the result.

### Isolated child sessions — the run keeps its own `~/.copilot`

Every graded case is a real `copilot -p` child, and the CLI writes each
child's session-state under `COPILOT_HOME ?? ~/.copilot`. A 40-case bench
would therefore drop ~40 session dirs into your `~/.copilot` and bury the
dev session you actually want to `--resume`. So each run points its
children's `COPILOT_HOME` at the run directory's `.copilot` (auth is preserved by
symlinking `~/.copilot/config.json` into it). Result: **`~/.copilot` stays
clean** — all bench/run session pollution lands in the run folder, next to
the traffic log and `report.json`, and is invisible to `copilot --resume`.

Opt out with `SSG_SIM_SHARE_HOME=1` (children then use `~/.copilot` as
before — e.g. if you *want* to `--resume` a graded child). The already-
accumulated backlog in `~/.copilot/session-state` is yours to prune by age
when you choose; isolation only stops *new* pollution.

Because the shape matches, the `prg` log tools work on it unmodified — this
is your debugger:

```bash
export PRG_LOG_CORPUS=/workspace/ssg-sim
prg-log.sh latest 5                 # newest runs, newest first
prg-log.sh --pretty pair <id>       # open one: system, tools, model, timing
prg-log.sh count-by-model           # which model actually answered
prg-log.sh tool-calls               # which tools were offered
prg-log.sh grep 'select(.durationMs > 5000)|{model,durationMs}'
```

`<id>` is the 8-hex suffix of a filename from `latest`.

Two legs are logged per turn: `selection` (the `{tool, arguments}` envelope)
and `answer` (the final reply). Filter with
`prg-log.sh grep 'select(.ssg_sim.leg=="selection")'` to see only tool
choices — that is where a skill-prose bug usually shows up first.

Filenames are `<ISO-with-dashes>Z_<8hex>`, so a NAME sort is a TIME sort;
`latest` needs no `stat()`. Keep that shape if you write into the corpus.

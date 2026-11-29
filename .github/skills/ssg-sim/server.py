#!/usr/bin/env python3
from __future__ import annotations

import argparse
import asyncio
import fnmatch
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from collections.abc import Callable
from typing import Any, NamedTuple

from mcp.server.fastmcp import Context, FastMCP
from mcp.types import SamplingMessage, TextContent
from pydantic_ai import Agent

SKILL_MARKER = "{{SKILL_UNDER_TEST}}"
DEFAULT_SKILL = Path(__file__).with_name("SKILL.md")
DEFAULT_REQUEST = Path(__file__).with_name("template.request.json")
DEFAULT_CASES = Path(__file__).with_name("cases")
DEFAULT_REPORT = Path("/tmp/sim/report.json")
DEFAULT_MAX_TOKENS = 16_384
# One case = 2 legs; a slow model can take ~1 min per leg.
CLI_SAMPLE_TIMEOUT_S = int(os.environ.get("SSG_SIM_CLI_TIMEOUT", "300"))
# Harness telemetry lives OUTSIDE the checkout, next to the corpora, for the
# same reason R-CORPUS puts crawled docs there: captured request/response
# JSON must never become committable. /tmp was also wrong in a second way --
# it is wiped, and this is the artifact a human INSPECTS after a run.
SSG_SIM_TELEMETRY = Path("/workspace/ssg-sim")
DEFAULT_TRAFFIC = Path(os.environ.get("SSG_SIM_TRAFFIC", str(SSG_SIM_TELEMETRY)))
# Live bench progress, published for the GHCP CLI status line to poll.  A
# running bench writes k/N + in-flight tags here on every event; statusline.sh
# reads it and shows `bench 6/40 …` in the footer.  This is the ONLY way to see
# progress when stderr is not a TTY (the agent, a pipe, --quiet) -- which is
# exactly when the status line matters.  /tmp on purpose: ephemeral, per-box,
# and the status line reader must never block on a network/checkout path.
SSG_PROGRESS_FILE = Path(
    os.environ.get("SSG_SIM_PROGRESS", "/tmp/ssg-bench-progress.json")
)
BASE_SYSTEM_PROMPT = f"""You are an Excel add-in assistant. You answer by writing
Office.js code that places vendor custom functions into a workbook.

You supply the Office.js mechanics; the skill inserted below supplies the
vendor's custom functions. A correct answer fuses them.

When a task asks for an executable program (not just a formula string), the
Office.js mechanics are the add-in host contract: wrap workbook operations in
`Excel.run(async (context) => {{ ... await context.sync(); }})`, and call
`await context.sync()` after queuing reads or writes so the batched proxy
operations take effect. Do NOT use the Office **Scripts** `async function
main(workbook) {{ ... }}` shape — that is a different host (Office Scripts /
Power Automate) that an add-in will not run. This wrapper is vendor-agnostic
mechanics, so it is stated here, not in the vendor skill.

Never guess a vendor function signature. Search for the name when you do not
know it, look the name up to confirm its parameter order, and only then write
the formula.

Use only capabilities described by the skill and never claim that a real
workbook was opened or changed; this environment simulates submission and does
not execute Office.js.

## Skill under test

{SKILL_MARKER}
"""


# The copy MUST exclude the answer key.  A naive `cp -r` carries the golds
# into the jail and hands the child the answer sheet: bench/queries.jsonl has
# a per-case `gold` field, and SKILL.golden.json / parity.json are the
# expected outputs themselves.  Verified by the leak grep in plan 06 F9.6g.
JAIL_EXCLUDE = {
    "bench",
    "parity.json",
    "quality-gates.json",
    "eval.json",
    "__pycache__",
    ".git",
}
# GLOBS, not just exact names.  An exact-name rule for "SKILL.golden.json"
# let `recipes/period-to-date-balances.golden.json` through -- a per-recipe
# expectations file that no exact list would have anticipated, found only by
# running the leak grep against a built jail.  Match the SHAPE of an answer
# key instead of enumerating instances.
JAIL_EXCLUDE_GLOBS = ("*.golden.json", "*.gold.json", "queries.jsonl")

# 257 G2 2.1 -- the MICROCOSMO answer-key shapes.  `.github/skills/solve/cases/`
# ships 11 case folders INSIDE the skill tree, so a jail built from `solve` (or
# any skill vendoring a case) carried 10 reference `answer/*.xlsx` and 27 solver
# sources straight to the child.  Measured on a BUILT jail, not read off the
# list -- same method FACT-4 records as the only one that has ever found a leak
# here.
#
# Keyed on the case-root SHAPE, not on the names: a directory is a case root
# iff it contains `utterance.json`.  That is what makes this safe to state
# globally.  A bare-name rule for `summary.md`/`answer` would strip an
# ordinary skill's docs dir or an `answer/` helper the day someone adds one --
# a silent, content-destroying false positive, which is exactly the failure
# mode the SKILL.golden.json comment above was written about.  Scoping to
# "sits next to utterance.json" cannot fire outside a case folder.
#
# `utterance.json` itself STAYS: it is the query, and the query is the bench
# input.  `files/` stays for the same reason.
#
# ⚠️ NARROWED 2026-08-26 (257 G5 5.1, user ruling in
# `.github/REPL/fix.archive/microcosmo.case.create.md`: "the only thing we
# need jail when bench wpx is answer").  This set USED to hold seven names --
# `solver`, `summary.md`, `transcript.json`, `requirement.md`, `meta.json`,
# `sampling.json` as well.  It now holds ONE.
#
# Why the six came back.  A case does not start from a folder of files; it
# starts from a CONVERSATION.  `summary.md` is the brief a colleague hands
# over and `transcript.json` is the history behind it, so withholding them
# was not "hiding the answer", it was benching a task nobody is ever asked
# to do.  The ruling makes them the FIRST thing a candidate reads.
#
# What it costs, recorded because it changes what a score means: `summary.md`
# carries the same file-role labels `requirement.md` does (measured on
# soc-15-2099.01_task-17709_v3: 18 labelled files) AND a section titled "What
# she already believes the answer is", naming the target workbook and the
# exact filter.  So a wpx bench score is NO LONGER a measure of file triage,
# and scores taken before this change are NOT comparable to scores after it.
#
# `solver/` becoming visible is the real loosening -- it is the worked
# solution.  Justified only because `answer/` is still withheld and the
# grader compares against `answer/`: a candidate that copies `solver/` still
# has to RUN it correctly.  If bench scores jump implausibly, SUSPECT THIS
# FIRST.
#
# The MECHANISM is unchanged and must stay: keyed on the case-root SHAPE
# (sits next to `utterance.json`), never on the bare name.  A bare-name
# `answer` rule would strip an ordinary skill's `answer/` helper dir the day
# someone adds one -- a silent, content-destroying false positive.
# Skills whose CONTRACT requires another skill to be present in the jail.
# Keyed by skill dir name -> the deps to graft alongside it.
#
# This is deliberately a tiny explicit table rather than a parsed
# "dependencies:" header: exactly one skill needs it today, and a parser would
# be speculative machinery around a single fact.  Add the second entry when a
# second skill earns it.
SKILL_DEPS: dict[str, tuple[str, ...]] = {"wpx": ("prg",)}

CASE_ROOT_MARKER = "utterance.json"
CASE_ANSWER_CHANNELS = frozenset({"answer", "solver"})


def _jail_ignore(_dir: str, names: list[str]) -> set[str]:
    drop = {
        name
        for name in names
        if name in JAIL_EXCLUDE
        or any(fnmatch.fnmatch(name, pat) for pat in JAIL_EXCLUDE_GLOBS)
    }
    if CASE_ROOT_MARKER in names:
        drop |= CASE_ANSWER_CHANNELS & set(names)
    return drop


JAIL_KEEP = int(os.environ.get("SSG_SIM_JAIL_KEEP", "3"))

# M3.4 — MODEL-CONFIGURABLE bench width.  Different graded models tolerate
# different fan-out (auth/rate contention differs by tier), so a single global
# `--jobs` default mislabels an over-fanned model as "flaky".  This table maps
# a model alias to its MEASURED concurrency-safe width; an unlisted model falls
# back to DEFAULT_JOBS and is FLAGGED "unprofiled" in the plan echo.
#
# HALT rule: entries are populated ONLY from measured runs, never guessed.
# The three below come from the 2026-08-15 ceiling run (10 cases, all clean at
# width 6 — no rate-limit / cancelled legs); see
# .github/REPL/fix.archive/model-ceiling-2026-08-15.md.
# kiss: in-code dict; promote to a config file only when a non-dev must edit it.

# The leading positional is a VERB only when it is one of these; anything else
# is a skill name or a query (M3.3(0) shape-dispatch).  `answer` is an alias of
# `run` -- one canonical verb reaches dispatch, so no branch knows the alias.
# M3.9: `debug` gets the four names people actually say for it.  Same pattern
# as `answer`->`run`: aliases collapse HERE so exactly one canonical verb
# reaches dispatch and no downstream branch knows an alias exists.
VERB_ALIASES: dict[str, str] = {
    "answer": "run",
    "rca": "debug",
    "analyse": "debug",
    "analyze": "debug",
    "report": "debug",
}
VERBS: frozenset[str] = frozenset(
    {"run", "bench", "digest", "demo", "create", "debug", "regrade", "models"}
    | set(VERB_ALIASES)
)
# User default (2026-08-16): luna is the everyday graded model -- cheap, fast,
# and the only tier PROFILED to a width of 10 (see MODEL_WIDTH).  Naming it the
# default here means a bare `ssg bench <skill>` grades on luna at width 10
# WITHOUT the user having to pass `--model`/`--jobs`, while an explicit
# `--model`/`--jobs` still overrides.  `--model host-default` opts back out.
DEFAULT_MODEL = "gpt-5.6-luna"
# DEFAULT_JOBS is the fallback width for an UNPROFILED model (one absent from
# MODEL_WIDTH).  Raised 4 -> 10 on user request 2026-08-16 so the effective
# default width is 10 regardless of which model answers; a profiled model still
# uses its own measured width, and an explicit `--jobs N` always wins.
DEFAULT_JOBS = 10
MODEL_WIDTH: dict[str, int] = {
    # ── ALL 20 MODELS, BOTH PROVIDERS ───────────────────────────────────
    # Value = the widest width with GRADED evidence.  ghcp = 12 (measured
    # 2026-08-19, below); lserv = 10.  Neither is the 16 the capacity probe
    # reported, and that gap is the whole lesson:
    #
    #   scripts/probe_model_width.py (trivial prompt) : 14 models x 4/10/16
    #                                                   = 420 legs, 0 bad.
    #   real graded bench, claude-opus-5, width 16    : 2 of 10 legs were
    #                                                   silently answered by
    #                                                   gpt-5.6-sol.
    #   same cases, same model, width 10              : 10/10 on-model.
    #
    # ⚠️ SO A CAPACITY PROBE CANNOT PROFILE A GRADED WIDTH.  A toy prompt is
    # latency-floor dominated and holds 16 children fine; graded legs carry a
    # real corpus and a long turn, and THOSE reroute.  The probe stays useful
    # as a cheap upper bound ("16 is where it starts to bend"), but the width
    # written here must come from a graded run.  fanout-ceiling-2026-08-15.md
    # warned about exactly this generalisation; this is it happening again.
    #
    # ⚠️ HOW THE REROUTE HIDES.  It is NOT an error: the CLI warns on stderr,
    # drops to the host default, and returns a clean 0.  Only `report.json`
    # tells you -- summary.model reads "mixed" and per-case .model names the
    # real answerer.  A width that is too wide therefore shows up as a
    # QUIETLY INVALID measurement, never as a failure.
    #
    # ── GHCP IS 12, AND THAT NUMBER IS MEASURED (M3.12(c), 2026-08-19) ──
    # A width ladder ran all 8 ghcp ids at 4/6/8/10/12 x 10 graded cases =
    # 400 legs across two containers.  EVERY report was single-model and
    # on-model: zero reroutes at any width, 12 included.  So 12 is graded
    # evidence, not a probe result, and it replaces the 10 these ids had
    # INHERITED (only luna was ever graded, and only at 10).
    #
    # 12 is where the evidence stops, not where the models break -- the
    # ladder simply never went higher.  Anything above 12 needs its own
    # graded run; do not extrapolate, since claude-opus-5 looked clean on
    # the probe at 16 and then rerouted 2/10 graded legs there.
    #
    # ⚠️ 10 REMAINS A FLOOR, NOT A CEILING, FOR THE LSERV IDS.  Only
    # claude-sonnet-4-5 and claude-opus-5 have graded evidence at 10; the
    # rest inherit it as the conservative value none has been shown to
    # exceed.  They also share ONE WSL process, so the ghcp result does
    # NOT carry over -- their ceiling is a different question.
    #
    # ── GHCP (metered) ──
    "gpt-5.6-luna": 12,        # graded 4-12: 0 reroutes; acc 30%, 46s
    "gpt-5.6-sol": 12,         # graded 4-12: 0 reroutes; acc 78%, 63s
    "mai-code-1.1-flash": 12,  # graded 4-12: 0 reroutes; acc 56%, 106s
    # ── L-SERVER (free, BYOK to the WSL host; premiumRequests=0) ──
    # ⚠️ These share ONE WSL process.  Nothing here measures TWO models
    # benched concurrently against it -- that is still unprofiled.
    "claude-opus-4-5": 10,
    "claude-opus-4-6": 10,
    "claude-opus-4-7": 10,
    "claude-opus-4-8": 10,
    "claude-opus-5": 10,       # graded: 10/10 on-model at 10; REROUTED at 16
    "claude-sonnet-4-5": 10,   # graded: M3.11(c) sweep, 0 infra at 10
    "claude-sonnet-4-6": 10,
    "claude-sonnet-5": 10,
    "dev-gpt-55-reasoning": 10,
    "dev-gpt56-sol": 10,
    "gpt-54-mini": 10,
    # M3.12(c) DONE: these 5 entered at the inherited DEFAULT_JOBS=10 and
    # now carry graded ladder results.  Never seed a width from
    # probe_model_width.py: it reported 420/420 legs clean at width 16 for
    # models that then rerouted 2/10 graded legs.
    "gpt-5.4": 12,           # graded 4-12: 0 reroutes; acc 70%, 87s
    "gpt-5.4-mini": 12,      # graded 4-12: 0 reroutes; acc 66%, 91s, 0.33 AIU
    "gpt-5.6-terra": 12,     # graded 4-12: 0 reroutes; acc 22%, 50s
    "grok-4.5": 12,          # graded 4-12: 0 reroutes; acc 88%, 106s
    "grok-4.6": 12,          # graded 4-12: 0 reroutes; acc 86%, 161s
    # mai-code-1-flash is deliberately ABSENT -- see FORBIDDEN_MODELS.
}


# M3.11: which ids are GHCP.  MODEL_WIDTH cannot answer this -- it is a WIDTH
# registry, and the moment a PROFILED lserver model was added to it (as
# claude-sonnet-4-5 was), deriving "ghcp" from its keys listed that model under
# BOTH providers and made every lserver id with a measured width unroutable.
# Provider membership and width are different facts; keep them in different
# tables.
# M3.12(a) 2026-08-19: WIDENED FROM 3 -> 8, BY MEASUREMENT.  The old set was
# an inherited guess and was missing 5 real ids.  Every id below was proven by
# a live `copilot -p --model <id>` leg that returned rc=0 AND whose
# assistant.message.data.model equalled the id asked for (rc=0 alone is not
# proof -- an unavailable model warns and reroutes to the host default).
#
# ⚠️ DO NOT populate this from the CLI bundle's model list.  app.js names ~30
# ids; that is what the CLI KNOWS OF, not what this GHE tenant GRANTS.  These
# were all probed and are NOT available here (rc=1, "is not available"):
# every claude-*, every kimi-*, every glm-*.  Adding a blocked id would make
# `ssg models` advertise it as bench-able and would let it fall through the
# lserver routing checks.
GHCP_MODELS: frozenset[str] = frozenset(
    {
        "gpt-5.4",
        "gpt-5.4-mini",
        "gpt-5.6-luna",
        "gpt-5.6-sol",
        "gpt-5.6-terra",
        "grok-4.5",
        "grok-4.6",
        "mai-code-1.1-flash",
    }
)
# Deploy note (M3.12(e)): ssgagent is reachable as a plain git-over-ssh remote
#   git remote add ssgagent ssgagent:/workspace/SymbolicSkillGenerator
#   git push ssgagent master
# It needs `git config receive.denyCurrentBranch updateInstead` ON THE REMOTE
# (master is checked out there, so git refuses a push into it by default).
# That is strictly simpler than the bundle+scp+md5 dance and is now preferred;
# the bundle path remains valid but is no longer necessary.
#
# ⚠️ updateInstead REFUSES WHILE ANY TRACKED FILE IS DIRTY -- and on ssgagent
# the four archive/*.tar.gz are permanently dirty (LFS smudges 132-byte
# pointers into real blobs), so a plain `git push ssgagent master` is rejected
# with "Working directory has unstaged changes" even though nothing we ship
# touches archive/.  Two ways round it, both verified:
#   (1) park the remote off master, then push normally:
#         ssh ssgagent 'git -C <repo> checkout -B parking HEAD'
#         git push ssgagent master
#         ssh ssgagent 'git -C <repo> checkout master'
#       Parking AT HEAD means the worktree never changes -- only the ref moves.
#   (2) push to a side ref and fast-forward:
#         git push ssgagent master:incoming
#         ssh ssgagent 'git -C <repo> merge --ff-only incoming'

# ⛔ MODELS THIS HARNESS REFUSES TO GRADE ON, id -> why.
#
# This is NOT a capability judgement -- the model may be perfectly good.
# It is a CONFUSABILITY guard.  `mai-code-1-flash` (lserver) is ONE
# CHARACTER from `mai-code-1.1-flash` (ghcp), so a typo does not fail:
# it silently swaps PROVIDER, METER and WIDTH at once and still returns a
# clean-looking report.  Two runs whose `model` fields differ by a dot are
# then not comparable, and nothing in the output says so.
#
# ⚠️ MUST FAIL LOUDLY, NEVER FALL BACK.  Quietly demoting a forbidden id to
# the host default would reproduce the very bug this exists to prevent --
# a run that LOOKS fine on a model the user did not choose.  Refuse, name
# the near-twin, and exit non-zero.
# Each entry names its near-twin EXPLICITLY.  An earlier version tried to
# COMPUTE the twin by stripping dots; that silently produced no suggestion
# ("mai-code-1.1-flash" strips to "mai-code-11-flash", not "mai-code-1-flash").
# The whole point is to steer the user to the right id, so state it.
FORBIDDEN_MODELS: dict[str, tuple[str, str]] = {
    "mai-code-1-flash": (
        "mai-code-1.1-flash",
        "one character from the ghcp model 'mai-code-1.1-flash'; too easy "
        "to select by typo and get a different provider, meter and width",
    ),
}


def resolve_jobs(model: str | None, jobs: int | None) -> tuple[int, bool]:
    """Resolve the effective bench width and whether the model is PROFILED.

    LAYER 1 seam (the thin parse layer): an explicit `--jobs N` always wins
    (returns profiled=True — the user asserted the width).  Otherwise consult
    MODEL_WIDTH; an unlisted model uses DEFAULT_JOBS and is flagged
    profiled=False so the plan echo can mark it "unprofiled width".  LAYER 2
    (`run_cases`) still receives only the resolved integer -- no model logic
    leaks down.
    """
    if jobs is not None:
        return max(1, jobs), True
    if model in MODEL_WIDTH:
        return MODEL_WIDTH[model], True
    return DEFAULT_JOBS, False


def _copy_tree(src: Path, dst: Path, ignore=None) -> None:
    """`shutil.copytree` with a copy-on-write fast path.

    ⚠️  MEASURED, and the answer was NO on this host: `/workspace` is ext2/ext3
    and `cp --reflink=always` fails with "Operation not supported".  So this is
    an OPTIONAL fast path, never a dependency -- `--reflink=auto` silently
    degrades to a full copy, which is what actually happens here.  It is kept
    because it costs one flag on a CoW filesystem (btrfs/xfs) and because
    hard-coding "copies are cheap" would be a portability bug the day this
    runs against a 500 MB corpus.

    ⚠️  NEVER use hardlinks (`cp -al`) or symlinks for the corpus.  The child
    WRITES INTO THE JAIL -- an actual `velixo-ending-balance.js` was found at a
    jail root -- and an append through a hardlink MODIFIES THE SOURCE.  That
    would let one bad run silently corrupt `/workspace/crawler/velixo` for
    every later run: a far worse failure than the disk it saves.  Reflinks are
    safe precisely because a write breaks the sharing.
    """
    if ignore is None and shutil.which("cp"):
        cmd = ["cp", "-r", "--reflink=auto", str(src), str(dst)]
        if subprocess.run(cmd, capture_output=True).returncode == 0:
            return
    shutil.copytree(src, dst, ignore=ignore)


def _corpus_fingerprint(corpus_path: Path) -> str:
    """Cheap content key for a corpus tree: path+size+mtime of every file.

    Deliberately NOT a hash of the bytes.  Reading 7.6 MB to decide whether to
    copy 7.6 MB saves nothing; stat-ing is ~10x cheaper (41 ms measured) and
    catches every edit that matters here -- the crawler rewrites files, it does
    not forge mtimes.  If you ever need to defend against a same-size
    same-mtime edit, hash the bytes; but measure first, because the copy this
    avoids was 0.14 s.
    """
    h = hashlib.sha256()
    for f in sorted(corpus_path.rglob("*")):
        if f.is_file():
            st = f.stat()
            h.update(
                f"{f.relative_to(corpus_path)}|{st.st_size}|{int(st.st_mtime)}\n".encode()
            )
    return h.hexdigest()[:12]


def _shared_corpus(corpus_path: Path) -> Path:
    """Materialise the corpus ONCE per content fingerprint, under `corpora/`.

    This is the dedup, and it is aimed at the right half: the corpus is 7.6 MB
    of a 7.7 MB jail and is IDENTICAL across runs, while the skill (120 KB)
    legitimately CHANGES between them -- `references/retrieval.md` differed
    across two jails on disk.  So the CORPUS is cached by content and the
    SKILL is copied fresh every time.  Naming the jail after a skill hash, the
    obvious first idea, would have deduped the 120 KB and left the 7.6 MB.

    The cache is a SOURCE, never a mount: each jail still gets its own private
    copy.  What this saves is re-reading the original tree, not the per-jail
    copy -- isolation is not negotiable, and a shared writable corpus is the
    exact hazard `_copy_tree` documents.
    """
    store = Path(SSG_SIM_TELEMETRY) / "corpora" / _corpus_fingerprint(corpus_path)
    if not store.exists():
        staging = store.with_name(store.name + f".tmp{uuid.uuid4().hex[:6]}")
        _copy_tree(corpus_path, staging)
        try:
            # Atomic publish: a crashed copy must not leave a half-populated
            # cache entry that every later run then silently trusts.
            staging.rename(store)
        except OSError:
            shutil.rmtree(staging, ignore_errors=True)
    return store


def prune_jails(keep: int = JAIL_KEEP) -> list[Path]:
    """Delete all but the newest `keep` jails.  Returns what was removed.

    Jails are 7.7 MB each and nothing reclaimed them: 39 MB accumulated over
    five ad-hoc runs, and a 40-case bench would leave ~300 MB inside the very
    directory `prg-log.sh` scans.  Retention is capped rather than zero
    because a jail is the ONLY surviving evidence of what the child could
    see, which is exactly what you need when a grade looks wrong.

    Name-sorted, which is time-sorted by `_corpus_stem`'s construction.

    Called BEFORE the new jail is created, so the observed steady state is
    `keep + 1` directories, not `keep`.  Said out loud because a cap that
    quietly means one more than it says is the kind of thing someone later
    "fixes" into an off-by-one.
    """
    root = Path(SSG_SIM_TELEMETRY) / "jails"
    if not root.is_dir():
        return []
    jails = sorted((p for p in root.iterdir() if p.is_dir()), reverse=True)
    removed = []
    for stale in jails[keep:]:
        shutil.rmtree(stale, ignore_errors=True)
        removed.append(stale)
    return removed


def stray_jail_files(jail: Path, skill_name: str) -> list[str]:
    """Files the CHILD wrote into the jail, i.e. anything outside the skill.

    Not hygiene -- DIAGNOSIS.  A stray `.js` at the jail root is the signature
    of the framing bug that invalidated a whole grading run: the model wrote
    its program to a FILE instead of the reply, and `grade_program` reads the
    reply, so a correct, grounded answer scored zero.  Surfacing this turns a
    stream-log dig into one line of output.
    """
    skill_root = jail / ".github" / "skills" / skill_name
    return [
        str(p.relative_to(jail))
        for p in jail.rglob("*")
        if p.is_file() and skill_root not in p.parents
    ]


def _wants_corpus(skill_dir: Path) -> bool:
    """Does this skill have a retrieval harness that RESOLVES `../corpus`?

    R-BASELINE.  Grafting a corpus into a skill that never asks for one is not
    a neutral convenience -- it CONTAMINATES the comparison it exists to serve.
    The velixo baseline ships `SKILL.md` + `references/` and no `scripts/`: its
    documented final source is the WEB.  Handing it a local `corpus/` lets it
    `rg` a tree it would never have on a real install, so the A/B measured
    "grep over a gifted corpus" vs "grep over a gifted corpus", not
    "local retrieval vs web".  Observed 2026-08-16: 0/65 baseline legs used
    scripts/search.sh (there is none) while 191 raw `rg` calls hit the
    injected corpus/.

    The predicate is NOT "ships a corpus/ dir" -- NO skill does; the jail is
    what materialises it, for the baseline and the real skills alike.  It is
    "ships the SCRIPTS that default --root to ../corpus" (search.py:531-537).
    That is what makes the graft the completion of an existing contract rather
    than a gift, and it keeps every retrieval-bearing skill working unchanged.
    """
    scripts = skill_dir / "scripts"
    if not scripts.is_dir():
        return False
    return any((scripts / n).exists() for n in ("search.sh", "search.py"))


def build_skill_jail(
    skill_dir: Path, corpus_path: Path | None, prune: bool = True
) -> Path:
    """Materialise a throwaway repo whose only PROJECT skill is the one under test.

    ⚠️  "Only skill" would be a false claim, so it is not made.  Copilot ships
    BUILTIN skills inside its own bundle, and they load in every cwd -- an
    EMPTY directory still reports
    `skillsLoaded=['customize-cloud-agent','github-pr-media']`.  There is no
    suppression flag (`copilot skill --help` offers add/list/remove only, and
    `remove` targets discovered skills, not the bundle), and
    `--disable-builtin-mcps` governs MCPs, not skills.  Both are GitHub
    workflow skills -- cloud-agent setup and PR media upload -- with no Excel,
    Office.js or vendor-function surface, so they cannot supply the answer to
    a graded case; the contamination this jail exists to prevent (sibling
    skills, `copilot-instructions.md`, the repo's own MCP servers) is fully
    excluded.  Read the assertion in `sample_via_skill` the same way: it
    proves the skill under test LOADED, not that nothing else did.

    This is the entire mechanism by which the skill under test is actually
    LOADED, and it replaces `insert_skill`'s text splice.  Measured, not
    assumed (plan 06 F9.6g, 10/10 legs):

      * the CLI discovers skills by walking UP from cwd, so a jail containing
        `.github/skills/<skill>/` loads it as `<location>project</location>`
        with ZERO environment variables -- no COPILOT_SKILLS_DIRS, no symlink;
      * COPY, never symlink: a symlink back into the checkout re-exposes the
        sibling skills and `copilot-instructions.md` that the jail exists to
        hide, and the grade silently becomes a measurement of this repository;
      * the jail must NOT be a git repo, for the same reason -- a git root
        drags the real `.github/` back into discovery;
      * the corpus is copied to `<skill>/corpus/` because the skill's own
        `search.py` already defaults `--root` to `../corpus` relative to
        `scripts/` (search.py:531-537).  No DOC_CORPUS is set, so what runs is
        the skill's OWN default path -- exactly as a real installed skill
        would resolve it.  A loaded skill with no corpus is WORSE than no
        skill: it answers from `web_fetch` and still looks like retrieval.
        ...EXCEPT for a skill that ships no retrieval harness at all (see
        `_wants_corpus`): for THAT skill web_fetch is the honest baseline, and
        injecting a corpus rigs the very comparison the baseline exists for.
    """
    # Under `jails/`, not the telemetry root: the root is a prg-log corpus
    # and every stray sibling there is noise in a `latest` scan.
    # `prune=False` for a PARALLEL bench: concurrent builders each pruning to
    # `keep` would delete each other's IN-FLIGHT jails (keep=3 < jobs=4).  The
    # bench prunes ONCE after the run instead (see run_cases_headless).
    if prune:
        prune_jails()
    jail = Path(SSG_SIM_TELEMETRY) / "jails" / _corpus_stem()
    target = jail / ".github" / "skills" / skill_dir.name
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(
        skill_dir,
        target,
        ignore=_jail_ignore,
    )
    # A skill whose contract names ANOTHER skill needs that one in the jail.
    #
    # Measured, not assumed: a `wpx` jail built before this contained only
    # wpx's own files and no `prg`, while wpx's contract says to reach for prg
    # first -- so the jailed child was handed a method it had no way to
    # follow, and every case would have failed for a reason that is the
    # HARNESS's fault, not the skill's.  That is the failure this bench exists
    # to avoid: a number that measures the rig instead of the subject.
    # (257 G4 repealed the stronger "prg-ONLY" prohibition; the DEPENDENCY
    # stands, because prg-first is still the prescribed method.)
    #
    # Grafted through `_jail_ignore` like every other copy, so the answer-key
    # filter covers the dependency too -- a dep is just as capable of carrying
    # an answer-shaped file as the skill under test.
    for dep in SKILL_DEPS.get(skill_dir.name, ()):
        dep_dir = skill_dir.parent / dep
        if not dep_dir.is_dir():
            # Loud, not silent: a missing dep means the child cannot obey its
            # own contract, and a bench that quietly proceeds reports the
            # resulting failures as skill quality.
            raise FileNotFoundError(
                f"{skill_dir.name} declares a dependency on {dep!r}, "
                f"but {dep_dir} does not exist"
            )
        shutil.copytree(dep_dir, target.parent / dep, ignore=_jail_ignore)
    if corpus_path is not None and _wants_corpus(skill_dir):
        corpus_target = target / "corpus"
        if not corpus_target.exists():
            # From the content-addressed cache, not the original tree.
            # ignore=_jail_ignore, NOT the bare call: the corpus is a SECOND
            # copy into the jail and the answer-key filter must cover it too.
            # It was clean only by accident -- `/workspace/crawler/velixo` has
            # no bench/queries.jsonl/*.golden.json today, but a corpus is
            # crawler output and nothing stops the next one carrying an
            # answer-key-shaped file straight past the skill-copy filter.
            # Cost: loses _copy_tree's reflink fast path (ignore=None only).
            _copy_tree(
                _shared_corpus(corpus_path), corpus_target, ignore=_jail_ignore
            )
    return jail


def insert_skill(template: str, skill_text: str) -> str:
    skill = skill_text.strip()
    if SKILL_MARKER in template:
        return template.replace(SKILL_MARKER, skill, 1)

    stripped_marker = SKILL_MARKER.strip("{}").replace("_", " ").lower()
    for line in template.splitlines():
        if line.strip().strip("{}").replace("_", " ").lower() == stripped_marker:
            return template.replace(line, skill, 1)

    header = "## Skill under test"
    if header in template:
        before, after = template.split(header, 1)
        return f"{before}{header}\n\n{skill}\n{after.lstrip()}"

    return f"{template.rstrip()}\n\n## Skill under test\n\n{skill}\n"


def repo_root() -> Path:
    """The checkout this server lives in — `.github/skills/ssg-sim/` up 3."""
    return Path(__file__).resolve().parents[3]


def resolve_named_skill(name: str) -> Path:
    """Turn `velixo-dc` into a skill directory, so the verbs can stay short.

    A path is still accepted and wins, because the verbs must not become a
    second, weaker way of saying `--skill`.
    """
    direct = Path(name)
    if direct.exists():
        return direct.resolve()
    for base in (repo_root() / "skills", repo_root() / ".github" / "skills"):
        candidate = base / name
        if (candidate / "SKILL.md").is_file():
            return candidate.resolve()
    raise SystemExit(
        f"no skill named {name!r} under skills/ or .github/skills/ "
        f"in {repo_root()}"
    )


def resolve_latest_skill() -> Path:
    """The most-recently-touched skill dir, for M3.3(a): `answer` with no skill.

    kiss: reuses the same `st_mtime` idiom as `_corpus_fingerprint` (the
    codebase already trusts mtime here -- the generator rewrites SKILL.md, it
    does not forge mtimes).  "Latest" = newest SKILL.md, because that is the
    file the generator rewrites when it (re)builds a skill.

    SCOPE: `skills/` ONLY -- the GRADED skills-under-test (velixo-dc, ...).
    `.github/skills/` holds HARNESS tooling (ssg-sim itself, prg, exec_plan)
    which must never be the target of a graded run, so it is excluded here
    even though `resolve_named_skill` still accepts an explicit tooling name.
    """
    base = repo_root() / "skills"
    candidates: list[tuple[float, Path]] = []
    if base.is_dir():
        for child in base.iterdir():
            skill_md = child / "SKILL.md"
            if skill_md.is_file() and _has_frontmatter(skill_md):
                candidates.append((skill_md.stat().st_mtime, child.resolve()))
    if not candidates:
        raise SystemExit(
            f"no graded skills under {base} -- pass a skill name explicitly"
        )
    return max(candidates, key=lambda pair: pair[0])[1]


def _has_frontmatter(skill_md: Path) -> bool:
    """Is this SKILL.md loadable, or is the generator still writing it?

    M3.3(a) guard.  "Latest" is newest-mtime, and a generator MID-WRITE has
    the newest mtime by definition -- so the default target was exactly the
    file least likely to be complete.  A half-written skill grades as a VOID
    load, which M3.1's guard raises on: a crash instead of a smoke run.

    kiss: the cheapest check that separates "being written" from "written" is
    the leading `---` frontmatter fence, because the generator emits it FIRST
    and every graded skill has it.  Do NOT parse the YAML -- a valid-YAML
    requirement would reject a skill the CLI itself would happily load, which
    is a different (and wrong) gate.  Unreadable == not loadable, so an OSError
    skips rather than propagates: this runs while picking a DEFAULT, and one
    bad dir must not break resolution for the others.
    """
    try:
        with skill_md.open("r", encoding="utf-8", errors="replace") as handle:
            return handle.readline().strip() == "---"
    except OSError:
        return False


def resolve_skill_corpus(skill_dir: Path, explicit: Path | None) -> Path | None:
    """Find the corpus without making the caller name it every time.

    Order: explicit flag, then the skill's own `corpus/` or `doc/`.  Those two
    names both exist because `.gitignore` ignores `skills/*/doc/` while
    `search.py` defaults to `../corpus` -- an unresolved naming split, so both
    are accepted here rather than pretending only one is real.
    """
    if explicit is not None:
        return explicit
    for name in ("corpus", "doc"):
        candidate = skill_dir / name
        if candidate.is_dir():
            return candidate
    return None


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="SSG Excel-agent simulator",
        epilog=(
            "verbs (preferred):\n"
            "  bench <skill> [N]        grade N cases with the skill LOADED\n"
            "  run   <skill> \"<query>\"  one turn, print the answer\n"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    # The verbs are POSITIONAL and OPTIONAL rather than argparse subcommands,
    # because every existing invocation is flag-only (`--run-cases --skill
    # ...`) and a subparser would break all of them.
    # NOTE: no `choices=` on the leading positional -- M3.3(0) shape-dispatch
    # accepts a bare `ssg <skill|query>` with the verb OMITTED, so the first
    # token is only a verb when it is literally `run`/`bench`.  We collect up
    # to three free positionals and re-slot them in `normalize_positionals()`.
    parser.add_argument("pos1", nargs="?", help="verb, or skill when omitted")
    parser.add_argument("pos2", nargs="?", help="skill, or query/cases")
    parser.add_argument(
        "pos3", nargs="?", help="bench: cases/range/count; run: the utterance"
    )
    # defaults to the bundled skill, like --request/--cases.  It was the
    # lone required arg, which is the only reason a launcher script was
    # ever needed; the default belongs here, not in a wrapper.
    parser.add_argument("--skill", type=Path, default=DEFAULT_SKILL)
    parser.add_argument("--request", type=Path, default=DEFAULT_REQUEST)
    parser.add_argument("--cases", type=Path, default=DEFAULT_CASES)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    parser.add_argument(
        "--traffic",
        type=Path,
        default=DEFAULT_TRAFFIC,
        help="request/response pair log dir (prg-log.sh corpus shape)",
    )
    parser.add_argument(
        "--corpus",
        type=Path,
        default=None,
        help=(
            "run REAL retrieval against this corpus root instead of replaying "
            "the canned toolInvocations. Required for any benchmark whose "
            "number is about retrieval quality (plan 06 F3.2)."
        ),
    )
    parser.add_argument(
        "--bg",
        action="store_true",
        help=(
            "M3.3(e): hint that this bench should be dispatched as a "
            "BACKGROUND subagent. ssg itself cannot self-background (it is "
            "the child); it prints the exact re-run + `digest` command for "
            "the caller to hand to the `task` tool, then runs normally."
        ),
    )
    parser.add_argument(
        "--run-cases",
        action="store_true",
        help=(
            "grade every case HEADLESSLY via `copilot -p`, print the report, "
            "and exit -- no MCP client, no TUI, no API key (plan 06 F9.5b)"
        ),
    )
    parser.add_argument(
        "--load-skill",
        action="store_true",
        help=(
            "LOAD the skill into a jailed child via `/<skill>` instead of "
            "pasting its text into the prompt. This is the only arm that "
            "exercises scripts/ and references/; implied by `bench`."
        ),
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="grade only the first N cases (smoke-test a change cheaply)",
    )
    parser.add_argument(
        "--jobs",
        type=int,
        default=None,
        help=(
            "M3.3(c) how many bench cases to grade CONCURRENTLY. When unset, "
            "the width is resolved PER MODEL from the M3.4 MODEL_WIDTH table "
            "(unlisted model -> DEFAULT_JOBS=10, flagged 'unprofiled'); an "
            "explicit value always overrides. --jobs 1 = the old sequential "
            "path. Verdicts are byte-identical regardless of width -- "
            "parallelism buys WALL TIME, not credits or different grades."
        ),
    )
    parser.add_argument(
        "--model",
        default=DEFAULT_MODEL,
        help=(
            "M3.3(b) request a specific model for the GRADED leg (e.g. "
            f"gpt-5.4, a MAI alias, 'auto'); default is {DEFAULT_MODEL}. Pass "
            "'host-default' to use the host's own default instead. An "
            "unknown/unavailable model WARNS and PROCEEDS on the host default, "
            "and the report always records the model that ACTUALLY answered."
        ),
    )
    parser.add_argument(
        "--quiet",
        action="store_true",
        help=(
            "M3.3(d) suppress the SOURCE/TERM/TASK plan echo on stderr. The "
            "echo only appears when a DEFAULT was inferred; a fully-explicit "
            "invocation is already unambiguous and prints nothing."
        ),
    )
    parser.add_argument(
        "--write",
        action="store_true",
        help=(
            "regrade: overwrite report.json in place (a .bak is kept). "
            "DEFAULT IS DRY-RUN -- a regrade reports the delta and leaves the "
            "run untouched, so a measurement is never silently rewritten "
            "under someone who already quoted it."
        ),
    )
    parser.add_argument(
        "--selftest",
        action="store_true",
        help=(
            "validate the case set WITHOUT an LLM: every case loads, has a "
            "query, and its expectations are gradeable (plan 06 F3.1)"
        ),
    )
    return normalize_positionals(parser.parse_args())


def normalize_positionals(args: argparse.Namespace) -> argparse.Namespace:
    """Re-slot the free positionals into verb/target/extra (M3.3(0)).

    The leading token is a VERB only when it is literally `run`/`bench`/
    `digest`;
    otherwise the whole run has NO verb and the tokens are skill + query/cases,
    which shape-dispatch will classify.  This keeps the explicit verbs working
    (`run <skill> "q"`, `bench <skill> N`) while allowing `ssg <skill> "q"` and
    even `ssg "q"` (latest skill, single query).
    """
    tokens = [t for t in (args.pos1, args.pos2, args.pos3) if t is not None]
    if tokens and tokens[0] in VERBS:
        # `answer` is a pure ALIAS of `run` -- it is what people actually say
        # for "just answer this, don't grade it", and the echo already calls
        # the task "answer".  Normalized here so exactly one verb name reaches
        # dispatch_verb and no downstream branch has to know about the alias.
        args.verb = VERB_ALIASES.get(tokens[0], tokens[0])
        rest = tokens[1:]
    else:
        args.verb = None
        rest = tokens
    args.target = rest[0] if len(rest) >= 1 else None
    args.extra = rest[1] if len(rest) >= 2 else None
    for stale in ("pos1", "pos2", "pos3"):
        delattr(args, stale)
    return args


def _tool_name(tool: dict[str, Any]) -> str:
    function = tool.get("function")
    if isinstance(function, dict):
        return str(function.get("name", ""))
    return str(tool.get("name", ""))


def _tool_schema(tool: dict[str, Any]) -> dict[str, Any]:
    function = tool.get("function")
    if isinstance(function, dict):
        schema = function.get("parameters")
    else:
        schema = tool.get("inputSchema")
    return schema if isinstance(schema, dict) else {"type": "object"}


def _invocation_name(invocation: dict[str, Any]) -> str:
    return str(
        invocation.get("tool")
        or invocation.get("toolName")
        or invocation.get("name")
        or ""
    )


def _invocation_args(invocation: dict[str, Any]) -> dict[str, Any]:
    value = invocation.get("arguments", invocation.get("args", {}))
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except json.JSONDecodeError:
            return {}
    return value if isinstance(value, dict) else {}


def _invocation_result(invocation: dict[str, Any]) -> Any:
    return invocation.get(
        "result",
        invocation.get("output", invocation.get("response")),
    )


def load_request(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise FileNotFoundError(f"Request template does not exist: {path}")
    request = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(request, dict):
        raise ValueError("Request template must be a JSON object")
    return request


def _tool_catalog(request: dict[str, Any]) -> list[dict[str, Any]]:
    catalog = []
    for tool in request.get("tools", []):
        if not isinstance(tool, dict) or not _tool_name(tool):
            continue
        function = tool.get("function")
        description = (
            function.get("description")
            if isinstance(function, dict)
            else tool.get("description")
        )
        catalog.append(
            {
                "name": _tool_name(tool),
                "description": description,
                "inputSchema": _tool_schema(tool),
            }
        )
    return catalog


def parse_tool_call(text: str) -> tuple[str, dict[str, Any]]:
    candidate = text.strip()
    if candidate.startswith("```"):
        candidate = candidate.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
    if not candidate.startswith("{"):
        start, end = candidate.find("{"), candidate.rfind("}")
        if start >= 0 and end > start:
            candidate = candidate[start : end + 1]
    try:
        value = json.loads(candidate)
    except json.JSONDecodeError as exc:
        # NOT a bug to debug in the parser: the model answered in PROSE
        # instead of the envelope.  Say so, and say where to look.
        raise ValueError(
            "model did not return a {tool, arguments} JSON envelope; it "
            f"replied with prose: {text.strip()[:160]!r} — inspect the "
            "'selection' leg in the traffic log"
        ) from exc
    if not isinstance(value, dict):
        raise ValueError("Tool selection must be a JSON object")
    name = value.get("tool") or value.get("name")
    arguments = value.get("arguments", value.get("args"))
    if not isinstance(name, str) or not isinstance(arguments, dict):
        raise ValueError("Tool selection requires string tool and object arguments")
    return name, arguments


def live_tool(
    skill_dir: Path,
    corpus: Path,
    name: str,
    arguments: dict[str, Any],
) -> Any:
    """Serve a tool call from the REAL corpus via the skill's own search.py.

    ⚠️ WHY THIS EXISTS.  `replay_tool` below serves ONE canned result per tool
    name, captured for a placeholder function (VENDOR.REVENUE).  It replays
    that same result no matter what was asked.  That is fine for a smoke test
    of the plumbing, but it makes a RETRIEVAL benchmark meaningless: every
    case is handed a document about a function it did not ask about, so the
    grade measures the model's willingness to ignore the tool result, not the
    quality of retrieval or of the program contract.

    This path shells out to the shipped `scripts/search.py` -- the same entry
    point the real skill uses -- so the A/B exercises manifest -> corpus ->
    retrieval -> model for real.  We invoke the SCRIPT rather than importing
    it so we cannot accidentally bypass its CLI contract.
    """
    script = skill_dir / "scripts" / "search.py"
    if not script.exists():
        raise ValueError(f"live retrieval requested but {script} is missing")

    query = (
        arguments.get("query")
        or arguments.get("name")
        or arguments.get("topic")
        or ""
    )
    if not str(query).strip():
        raise ValueError(f"live tool {name!r} called without a query/name")

    limit = arguments.get("limit")
    cmd = [sys.executable, str(script), str(query), "--root", str(corpus),
           "-n", str(int(limit) if isinstance(limit, int) else 5)]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    if proc.returncode != 0:
        raise ValueError(
            f"retrieval engine failed (exit {proc.returncode}): "
            f"{proc.stderr.strip()[:300]}"
        )
    payload = json.loads(proc.stdout)
    # Hand back the retrieved passages, not our own summary of them: any
    # reshaping here would silently become part of what we are measuring.
    return {
        "query": payload.get("query"),
        "engine": payload.get("engine"),
        "hits": [
            {
                "path": h.get("path"),
                "heading": h.get("heading"),
                "text": h.get("text"),
                "score": h.get("score"),
            }
            for h in payload.get("hits", [])
        ],
    }


def replay_tool(
    request: dict[str, Any],
    name: str,
    arguments: dict[str, Any],
) -> Any:
    candidates = [
        item
        for item in request.get("toolInvocations", [])
        if isinstance(item, dict) and _invocation_name(item) == name
    ]
    for invocation in candidates:
        if _invocation_args(invocation) == arguments:
            return _invocation_result(invocation)
    if candidates:
        return _invocation_result(candidates[0])
    raise ValueError(f"No captured result exists for mock tool: {name}")


# ---------------------------------------------------------------- binding
class Sampled(NamedTuple):
    """One sampling round trip, WITH the evidence that it happened.

    The old signature was `-> tuple[str, str]` (text, model), and everything
    else about the call was discarded at the point of return.  That single
    lossy return type is why our traffic log had to be SYNTHESIZED: by the
    time `log_traffic_pair` ran, the only surviving facts were two strings,
    so it re-invented a plausible request instead of recording the real one.

    A `copilot -p --output-format json` child emits ~16 typed events per call
    (session.start, session.skills_loaded, session.tools_updated,
    model.call_start, assistant.message_start/_delta/message,
    assistant.turn_start/_end, session.usage_checkpoint, result...).  Those
    carry the facts a graded run is actually judged on and which we cannot
    reconstruct afterwards:

      * `result.sessionId`  -- the CHILD's own session-state directory, i.e.
        the full transcript on disk.  Recording it makes our log a POINTER
        into the complete record rather than a lossy copy of it.
      * `result.usage`      -- premiumRequests / totalApiDurationMs, and
        `session.usage_checkpoint.totalNanoAiu`: the real cost of the leg.
        Without it a full-40 run's price can only be guessed.
      * `session.skills_loaded` / `session.tools_updated` / `session.info` --
        WHAT THE CHILD ACTUALLY LOADED.  This is the jail-integrity check:
        if the jail ever stops being empty the child silently starts grading
        the repo, and this is the only field that would show it.
      * `assistant.message` x N -- a turn emits intermediate EMPTY messages
        before the final one, which is why the last-non-empty rule below is
        load-bearing rather than defensive.

    `stream` holds every parsed event verbatim.  Interpretation belongs to
    the reader; capture must not pre-judge what will matter later.
    """

    text: str
    model: str
    # Tuple, not list: a NamedTuple default is created ONCE and shared by
    # every instance that omits it, so a mutable default would be a
    # cross-call aliasing bug waiting to happen.
    stream: tuple[dict[str, Any], ...] = ()
    binding: str = "unknown"
    child_session_id: str | None = None
    usage: dict[str, Any] | None = None
    stderr: str = ""
    exit_code: int | None = None


def _stream_digest(stream: tuple[dict[str, Any], ...]) -> dict[str, Any]:
    """Fold a raw event stream into the few aggregates a reader wants first.

    Kept separate from capture on purpose: `stream` stays verbatim, and this
    is a convenience VIEW over it.  If a future CLI version renames a field,
    the digest degrades to nulls while the raw record stays complete.
    """
    by_type: dict[str, int] = {}
    for event in stream:
        key = str(event.get("type") or "?")
        by_type[key] = by_type.get(key, 0) + 1
    # `None`, NOT `[]`.  With `[]` a run in which the skill FAILED to load is
    # byte-identical to one that loaded nothing on purpose, and both read as
    # "no skills" -- which is how 80 legs graded a model that had never seen
    # the skill.  `null` means the event never arrived; `[]` means it arrived
    # empty.  Only the second is a legitimate zero.
    skills: list[str] | None = None
    infos: list[str] = []
    checkpoint: dict[str, Any] | None = None
    for event in stream:
        data = event.get("data") or {}
        if event.get("type") == "session.skills_loaded":
            skills = [
                str(item.get("name"))
                for item in (data.get("skills") or [])
                if isinstance(item, dict)
            ]
        elif event.get("type") == "session.info":
            message = data.get("message")
            if isinstance(message, str):
                infos.append(message)
        elif event.get("type") == "session.usage_checkpoint":
            checkpoint = {
                "totalNanoAiu": data.get("totalNanoAiu"),
                "totalPremiumRequests": data.get("totalPremiumRequests"),
            }
    return {
        "events": len(stream),
        "eventTypes": by_type,
        # Jail integrity: a non-empty jail shows up HERE first.
        "skillsLoaded": skills,
        "configuration": infos,
        "usageCheckpoint": checkpoint,
    }


async def sample_via_host(
    ctx: Context[Any, None],
    system: str,
    user: str,
) -> tuple[str, str]:
    """Ask the GHCP host session to sample. No key, endpoint, or proxy.


    Calls `session.create_message` DIRECTLY rather than through pydantic-ai's
    MCPSamplingModel.  That wrapper hard-rejects any result whose role is not
    "assistant" (models/mcp_sampling.py:74) and Copilot CLI 1.0.81 answers with
    role "user" -- so every sampled leg died with

        Unexpected result from MCP sampling, expected "assistant" role, got user

    and the whole graded path read as "interactive-only / no headless route".
    It was neither: the host WAS sampling and DID return content.  A one-field
    spec disagreement in a dependency was masquerading as a missing capability,
    which is why this went unfixed for so long -- the symptom pointed at the
    session, not at the field.

    ⚠️ THE PARAGRAPH ABOVE WAS INVERTED, AND IT MANUFACTURED A FALSE GREEN.
    Corrected 2026-08-15 by reading the shipped bundle rather than trusting
    this comment.  `Vbr()` builds a result from `role:"assistant"`; the ONLY
    thing in the bundle that emits `role:"user"` is the canned auto-decline
    envelope (`stopReason:"cancelled"`, "The user cancelled the request.").
    So role "user" does not mean "a spec disagreement we can wave through" --
    it means NOTHING WAS EVER INFERRED.  pydantic-ai's assistant-role
    assertion was the only failure detector we had, and overriding it turned a
    loud library error into a silently graded cancellation notice.  Physical
    evidence: /workspace/ssg-sim/2026-08-15T02-46-43-788Z_6fb70851.response.json
    grades "The user cancelled the request." with model "unknown" and
    success:true.
    Reading `result.content` ourselves is still right -- we want one turn of
    text and no agent loop -- but the role must be CHECKED, not ignored.
    """
    result = await ctx.session.create_message(
        [
            SamplingMessage(
                role="user", content=TextContent(type="text", text=user)
            )
        ],
        max_tokens=DEFAULT_MAX_TOKENS,
        system_prompt=system,
    )
    content = result.content
    text = getattr(content, "text", None)
    if text is None:
        raise RuntimeError(
            f"MCP sampling returned non-text content: {type(content).__name__}"
        )
    # THE CANCEL GUARD.  Three independent signatures of the auto-decline;
    # any one of them means no model ran, so refuse to return it as an answer.
    # Without this the harness grades the decline text and reports success.
    if (
        getattr(result, "stopReason", None) == "cancelled"
        or getattr(result, "role", None) == "user"
        or str(result.model or "") in ("", "unknown")
    ):
        raise RuntimeError(
            "MCP sampling was auto-declined -- nobody was asked and no model "
            f"ran (role={getattr(result, 'role', None)!r}, "
            f"stopReason={getattr(result, 'stopReason', None)!r}, "
            f"model={result.model!r}). This is the TUI-only sampling channel: "
            "with no sampling.requested listener the host substitutes a canned "
            "cancellation. Use the headless skill route for graded runs."
        )
    # The host binding genuinely has no stream to record -- create_message is
    # one request/one envelope.  Say so with an empty list rather than faking
    # events, so a reader can tell "no stream exists" from "stream dropped".
    return Sampled(
        text=text,
        model=(result.model or "unknown"),
        stream=(),
        binding="mcp-sampling",
    )


def _copilot_p_argv(skill_name: str, framing: str, query: str,
                    model: str | None) -> list[str]:
    """The `copilot -p` argv for the graded leg, with an OPTIONAL --model.

    Kept as a tiny builder so the warn-and-retry path (M3.3(b)) can drop the
    `--model` pair and re-run with a byte-identical command otherwise.

    An EMPTY `framing` is a supported, first-class case (257 G5 5.2: the wpx
    bench is "just plain GHCP" with no injected system prompt).  It must
    produce `/<skill>\n\n<query>` and not `/<skill> \n\n<query>` -- the naive
    f-string leaves a trailing space after the skill name, which is exactly
    the kind of stray token that turns a slash-command parse into a prose
    argument.  Callers that DO pass framing are byte-identical to before.
    """
    head = f"/{skill_name} {framing}".rstrip() if framing else f"/{skill_name}"
    argv = [
        "copilot",
        "-p",
        f"{head}\n\n{query}",
        "--output-format",
        "json",
        "--no-color",
        *_allow_args(),
        "--disable-builtin-mcps",
    ]
    if model:
        argv += ["--model", model]
    return argv


def _allow_args() -> list[str]:
    """plan 165 B.2: ~/.copilot/allow.list replaces --allow-all-tools (missing file -> [])."""
    try:
        lines = (Path.home() / ".copilot" / "allow.list").read_text().splitlines()
    except OSError:
        return []
    return [w for ln in lines for w in re.sub(r"(^|\s)#.*", "", ln).split()]


def sample_via_skill(
    jail: Path,
    skill_name: str,
    framing: str,
    query: str,
    model: str | None = None,
    on_event: Callable[[dict[str, Any]], None] | None = None,
    child_env: dict[str, str] | None = None,
) -> Sampled:
    """Sample by shelling out to `copilot -p "/<skill> ..."` INSIDE the jail.

    THIS IS THE ONE GRADED MECHANISM.  It differs from `sample_via_cli` in the
    only way that matters: the skill under test is LOADED BY THE CLI rather
    than pasted into the prompt, so what gets measured is the artifact we
    actually ship -- progressive disclosure, `scripts/`, `references/` and the
    `skill` tool all mounted and reachable.

    Why the slash prefix.  `copilot -p` takes ONE flattened string, so there is
    no separate channel in which to request a skill; the CLI parses a leading
    `/<name>` and injects that skill's context.  Measured 2026-08-15 with a
    long prose argument (the framing below plus a full case query): the skill
    still loaded, the child ran `bash .github/skills/<skill>/scripts/search.sh
    'ACCOUNTBEGINNINGBALANCE' -n 5` on its own initiative, and cited
    `corpus/functions/accountbeginningbalance-function.md`.  The prefix is not
    fragile with respect to argument length.

    Why tools are ENABLED here, where the old route disabled them.  A skill
    whose whole content is "run my search script" is inert without `bash`.
    `--available-tools=none` did not merely fail to isolate (it is rejected at
    runtime as an unknown allowlist entry, so it never bought the isolation
    the old docstring at :488 claimed) -- it also suppressed the entire
    `<available_skills>` block.  Isolation comes from the JAIL, which is a
    property of the filesystem and cannot be silently talked out of.
    """
    def _run(with_model: str | None) -> subprocess.CompletedProcess[str]:
        # M3.3(f): read the child's stdout INCREMENTALLY instead of
        # `capture_output=True`.  Measured 2026-08-15: `copilot -p
        # --output-format json` emits its typed events as they happen
        # (session.skills_loaded at +6.0s, `result` at +9.1s on a trivial
        # prompt) -- but `subprocess.run(capture_output=True)` only hands
        # them over AFTER the child exits, so a progress renderer had no
        # live stage to draw.  Reading line-by-line makes the SAME bytes
        # available mid-flight.  The returned CompletedProcess is
        # byte-identical to the old call, so every existing caller and the
        # post-hoc `_parse_cli_stream` are unaffected: this is a plumbing
        # change, not a behaviour change.
        argv = _copilot_p_argv(skill_name, framing, query, with_model)
        out_lines: list[str] = []
        with subprocess.Popen(
            argv,
            cwd=jail,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,  # line-buffered: the point of the exercise
            env=child_env,  # plan 10: None == inherit parent (byte-identical)
        ) as proc_h:
            try:
                assert proc_h.stdout is not None
                for line in proc_h.stdout:
                    out_lines.append(line)
                    if on_event is None:
                        continue
                    # RENDERER ONLY.  A progress callback must never be able
                    # to affect the graded result, so a bad callback is
                    # swallowed here rather than killing the case.
                    stripped = line.strip()
                    if not stripped.startswith("{"):
                        continue
                    try:
                        on_event(json.loads(stripped))
                    except Exception:  # noqa: BLE001 -- see above
                        pass
                stderr_text = proc_h.stderr.read() if proc_h.stderr else ""
                proc_h.wait(timeout=CLI_SAMPLE_TIMEOUT_S)
            except BaseException:
                proc_h.kill()
                raise
        return subprocess.CompletedProcess(
            argv, proc_h.returncode, "".join(out_lines), stderr_text
        )

    proc = _run(model)
    # M3.3(b) :decision: an unknown/unavailable model WARNS and PROCEEDS on
    # the host default rather than hard-failing the run.  A bad `--model`
    # makes `copilot -p` exit non-zero before any leg runs; retry ONCE with
    # the model dropped so the graded evidence is a real answer, not a launch
    # error.  The report still records the model that ACTUALLY answered.
    # M3.11: the retry means "fall back to the HOST default", but dropping
    # --model while the BYOK provider vars are still set is an INVALID
    # combination -- the CLI refuses with "BYOK providers require an explicit
    # model" and the case dies as an INFRA failure.  Measured 2026-08-19: this
    # turned a transient blip into a hard FAIL and looked exactly like a
    # fan-out ceiling at --jobs 10.  Falling back to the host default must
    # therefore ALSO drop the provider rerouting, not just the model name.
    byok = bool((child_env or {}).get("COPILOT_PROVIDER_BASE_URL"))
    if model and proc.returncode != 0:
        print(
            f"⚠️  model {model!r} unavailable (copilot -p exited "
            f"{proc.returncode}); proceeding on the host default"
            f"{' (also dropping the lserver provider: BYOK needs an explicit '
               'model)' if byok else ''}. "
            f"stderr: {proc.stderr.strip()[:200]}",
            file=sys.stderr,
            flush=True,
        )
        if byok:
            child_env = {k: v for k, v in child_env.items()
                         if not k.startswith("COPILOT_PROVIDER_")}
        proc = _run(None)
    if proc.returncode != 0:
        raise RuntimeError(
            f"copilot -p exited {proc.returncode}: {proc.stderr.strip()[:400]}"
        )
    stream = _parse_cli_stream(proc.stdout)
    text, model, child_session_id, usage = _fold_cli_stream(stream)
    if not text:
        raise RuntimeError(
            "copilot -p produced no assistant message; "
            f"stdout head: {proc.stdout[:300]!r}"
        )
    # A run whose skill did not load is not a low score, it is a VOID
    # measurement -- and it is the exact failure that went unnoticed for 80
    # legs.  Fail loudly rather than grading a model's unaided guess.
    digest = _stream_digest(stream)
    loaded = digest.get("skillsLoaded")
    if not loaded or skill_name not in loaded:
        raise RuntimeError(
            f"skill {skill_name!r} did not load in the jail; "
            f"skillsLoaded={loaded!r} (jail={jail})"
        )
    return Sampled(
        text=text,
        model=model,
        stream=tuple(stream),
        binding="copilot-cli-skill",
        child_session_id=child_session_id,
        usage=usage,
        stderr=proc.stderr[-4000:],
        exit_code=proc.returncode,
    )


def _parse_cli_stream(stdout: str) -> list[dict[str, Any]]:
    """PARSE ONCE, KEEP EVERYTHING -- see Sampled's docstring."""
    stream: list[dict[str, Any]] = []
    for line in stdout.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            stream.append(json.loads(line))
        except json.JSONDecodeError:
            # A malformed line is itself evidence; record it rather than
            # silently dropping it, or a future CLI change looks like "the
            # model said nothing".
            stream.append({"type": "ssg_sim.unparsed", "raw": line[:2000]})
    return stream


def _fold_cli_stream(
    stream: list[dict[str, Any]],
) -> tuple[str, str, str | None, dict[str, Any] | None]:
    text, model = "", "unknown"
    child_session_id: str | None = None
    usage: dict[str, Any] | None = None
    for event in stream:
        data = event.get("data") or {}
        if event.get("type") == "assistant.message":
            # Take the LAST NON-EMPTY assistant message.  A turn emits
            # intermediate EMPTY ones (measured: 3 empty + 1 real), so this
            # guard is load-bearing -- drop it and the answer comes back "".
            if isinstance(data.get("content"), str) and data["content"].strip():
                text = data["content"]
                model = str(data.get("model") or "unknown")
        elif event.get("type") == "result":
            # `result` is top-level, NOT under .data.
            child_session_id = event.get("sessionId")
            if isinstance(event.get("usage"), dict):
                usage = event["usage"]
        elif event.get("type") == "session.tools_updated" and model == "unknown":
            model = str(data.get("model") or "unknown")
    return text, model, child_session_id, usage


def sample_via_cli(system: str, user: str) -> Sampled:
    """Sample by SHELLING OUT to `copilot -p` -- a headless, key-free route.

    Why this exists.  MCP sampling is genuinely TUI-only, and that is a
    property of the SAMPLING CHANNEL, not of headless model access.  Read the
    shipped CLI bundle (copilot-linux-x64/app.js):

        buildMcpSamplingHandler(){ return async (e,n,r) => {
            if (this.hasEventListeners("sampling.requested"))
                return this.pendingRequests.requestSampling(e,n,r) } }

    The only registered "sampling.requested" listener is a React useEffect in
    the TUI.  With no TUI there is no listener, the handler returns undefined,
    and the caller substitutes a canned envelope:

        { model:"", stopReason:"cancelled", role:"user",
          content:{ type:"text", text:"The user cancelled the request." } }

    That envelope is what made this look impossible from two directions at
    once, and BOTH symptoms were misleading:
      * role "user" tripped pydantic-ai's assistant-role assertion, so the
        failure surfaced as a LIBRARY error and read like a protocol bug;
      * after that was fixed the text arrived as "The user cancelled the
        request." -- which reads like a HUMAN DECLINED, when in fact nobody
        was ever asked.  A silent decline is indistinguishable from a refusal.
    The traffic log settles it: a 58 KB request was built and answered in 9 ms
    with model "unknown".  Nothing was ever inferred.

    But `copilot -p` DOES reach a model headlessly -- measured, not assumed.
    So the sim keeps its promise (no API key, no endpoint, no proxy: the host
    CLI's own credentials) while dropping the TUI requirement.

    Two properties this must not lose:
      * `--output-format json` reports the model that ACTUALLY answered, from
        the CLI itself.  MCP sampling could only ever echo a requested name,
        so this binding is strictly BETTER evidence for the model field.
      * the child runs in an EMPTY cwd with tools disabled.  Otherwise it
        inherits this repo's copilot-instructions.md, skills and MCP servers,
        and the grade measures the repository instead of the skill under test.

    The empty cwd is the ENTIRE mechanism for the second property, because the
    CLI discovers context by walking UP from cwd.  Measured, not assumed:
        cwd=<repo>  -> "Symbolic Skill Generator ... instructions loaded"
                       and it recited G1 verbatim on request;
        cwd=jail    -> "NONE" loaded, G1 "UNKNOWN".
    So the jail must stay EMPTY and must NOT be nested under any directory
    holding instruction files -- an .md dropped in there would silently start
    grading the repo again, with no error and no log line to notice it by.

    ⚠️ `--available-tools=none` DOES NOT WORK, and the paragraph that used to
    stand here overstated it twice.  Corrected 2026-08-15 by reading the
    child's stderr instead of re-reading this comment: the CLI REJECTS it --
    "Unknown tool name in the tool allowlist: none" -- so it never disabled a
    thing, and the isolation it was credited with was always coming from the
    empty cwd alone.  (The earlier bare `--available-tools=` was a different
    bug, a genuine no-op: an empty value parses as "flag present, value
    absent" and the child kept all 20 default tools.  Two flags, two failure
    modes, neither one ever disabling tools.)  It is retained ONLY on this
    legacy paste route, where the prompt is self-contained and tools are
    genuinely unwanted.  It must NEVER be copied to `sample_via_skill`: it
    also suppresses the `<available_skills>` block, which would defeat the
    entire point of loading a skill.

    ⚠️ THIS ROUTE PASTES THE SKILL AS TEXT and therefore grades a prompt, not
    a skill: no `scripts/`, no `references/`, no progressive disclosure.  Use
    `sample_via_skill` for anything whose result will be reported as a skill's
    score.  This is kept for prompt-only ablations.
    """
    jail = Path(SSG_SIM_TELEMETRY) / "cli-jail"
    jail.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        [
            "copilot",
            "-p",
            f"{system}\n\n---\n\n{user}",
            "--output-format",
            "json",
            "--no-color",
            "--available-tools=none",
            "--disable-builtin-mcps",
        ],
        cwd=jail,
        capture_output=True,
        text=True,
        timeout=CLI_SAMPLE_TIMEOUT_S,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"copilot -p exited {proc.returncode}: {proc.stderr.strip()[:400]}"
        )
    stream = _parse_cli_stream(proc.stdout)
    text, model, child_session_id, usage = _fold_cli_stream(stream)
    if not text:
        raise RuntimeError(
            "copilot -p produced no assistant message; "
            f"stdout head: {proc.stdout[:300]!r}"
        )
    return Sampled(
        text=text,
        model=model,
        stream=tuple(stream),
        binding="copilot-cli-headless",
        child_session_id=child_session_id,
        usage=usage,
        stderr=proc.stderr[-4000:],
        exit_code=proc.returncode,
    )


def binding_name(ctx: Context[Any, None] | None) -> str:
    """Which sampling route a run used — a PROPERTY OF ctx, not shared state.

    Was a module-level `_binding_is_mcp` flag mutated inside `sample_via_host`;
    that global is NOT concurrency-safe (a parallel bench would race the flag),
    so the binding is now derived from the caller's `ctx`: an MCP host binding
    exists iff `ctx is not None` (the same condition `sample()` dispatches on).
    """
    return "mcp-sampling" if ctx is not None else "copilot-cli-headless"


async def sample(
    ctx: Context[Any, None] | None, system: str, user: str
) -> Sampled:
    """Sample through the MCP host when interactive, else headless CLI."""
    if ctx is not None:
        return await sample_via_host(ctx, system, user)
    return await asyncio.to_thread(sample_via_cli, system, user)


def _corpus_stem() -> str:
    """`<ISO-with-dashes>Z_<8hex>` — prg-log.sh sorts by NAME to sort by TIME,
    so the leading token MUST stay lex-sortable and fixed-width."""
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H-%M-%S-%f")[:-3]
    return f"{now}Z_{uuid.uuid4().hex[:8]}"


def log_traffic_pair(
    traffic_dir: Path,
    *,
    system: str,
    query: str,
    tools: list[dict[str, Any]],
    sampled: Sampled,
    elapsed_ms: int,
    leg: str,
) -> str:
    """Write one request/response PAIR in L-server CAPTURE SHAPE, plus the
    RAW STREAM the response was derived from.

    The pair shape is not decorative — it is the contract that makes
    prg-log.sh work on our logs unchanged:
      request  needs .messages, .system, .tools[].function.name  (tool-calls.jq)
      response needs .model                                      (count-by-model.jq)
      `pair`   additionally reads max_tokens / httpStatus / success / durationMs / ts

    ⭐ WHAT CHANGED AND WHY.  This function used to receive only `(answer,
    model)` and therefore INVENTED the rest.  Two consequences, both real:

      1. The log recorded what we BELIEVE we sent, not what was sent.  If the
         prompt assembly upstream had a bug, the log reproduced the bug's
         intent rather than its effect — the one failure mode a traffic log
         exists to catch.
      2. The child's ~16-event stream (cost, child sessionId, loaded skills,
         turn boundaries) was parsed and dropped on the floor, so the richest
         record of the run lived only in the child's own session-state dir,
         with NOTHING in our log pointing at it.

    Now every event is written VERBATIM to a `<stem>.stream.jsonl` sidecar,
    the response carries a `digest` view plus a `streamFile` pointer, and the
    child's own transcript is addressable via `childSessionId`.  JSON Lines is
    the shape the CLI already emits, so `jq` over the sidecar needs no
    unwrapping, and the `.jsonl` extension keeps it out of prg-log.sh's
    `*.json` request glob -- the pair miner keeps working unchanged.

    NOTE the request is still ASSEMBLED here rather than captured.  It cannot
    be otherwise for the CLI binding: `copilot -p` takes one flattened prompt
    string, so no structured request ever exists on the wire.  `promptSha256`
    and `promptChars` pin the EXACT bytes handed to the child, so the
    assembled view can be checked against the real payload instead of trusted.
    """
    traffic_dir.mkdir(parents=True, exist_ok=True)
    stem = _corpus_stem()
    prompt = f"{system}\n\n---\n\n{query}"
    request = {
        "max_tokens": None,
        "model": sampled.model,
        "system": [{"type": "text", "text": system}],
        "messages": [{"role": "user", "content": query}],
        "tools": [
            {
                "type": "function",
                "function": {
                    "name": tool.get("name"),
                    "description": tool.get("description"),
                    "parameters": tool.get("inputSchema", {"type": "object"}),
                },
            }
            for tool in tools
        ],
        "ssg_sim": {
            "leg": leg,
            "binding": sampled.binding,
            # The prompt is flattened before it reaches the child; these two
            # fields make the flattening auditable without storing it twice.
            "promptSha256": hashlib.sha256(prompt.encode("utf-8")).hexdigest(),
            "promptChars": len(prompt),
            "systemChars": len(system),
            "queryChars": len(query),
            "toolCount": len(tools),
        },
    }
    response = {
        "model": sampled.model,
        "httpStatus": 200,
        "success": True,
        "durationMs": elapsed_ms,
        "ts": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "content": [{"type": "text", "text": sampled.text}],
        "ssg_sim": {
            "leg": leg,
            "binding": sampled.binding,
            # Pointer into the CHILD's own full transcript at
            # ~/.copilot/session-state/<id>/events.jsonl — our log links to
            # the complete record instead of pretending to replace it.
            "childSessionId": sampled.child_session_id,
            "exitCode": sampled.exit_code,
            "usage": sampled.usage,
            "stderr": sampled.stderr or None,
            "digest": _stream_digest(sampled.stream),
            # The RAW stream lives in the sidecar ONLY, never inlined here.
            # Inlining it too was measured at 130-210 KB of exact duplication
            # per leg (mostly `assistant.message_delta`, which is just the
            # final message re-sent one fragment at a time) -- ~20 MB for a
            # 40-case run, and it bloats every `jq` over a response file.
            # One home for the bytes, a pointer and a digest here.
            "streamFile": f"{stem}.stream.jsonl" if sampled.stream else None,
            "streamEvents": len(sampled.stream),
        },
    }
    (traffic_dir / f"{stem}.json").write_text(
        json.dumps(request, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    (traffic_dir / f"{stem}.response.json").write_text(
        json.dumps(response, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    if sampled.stream:
        (traffic_dir / f"{stem}.stream.jsonl").write_text(
            "".join(
                json.dumps(event, sort_keys=True) + "\n"
                for event in sampled.stream
            ),
            encoding="utf-8",
        )
    return stem


class SimulatedTurn(NamedTuple):
    answer: str
    model: str
    elapsed_ms: int
    tool: str | None = None
    arguments: dict[str, Any] | None = None


class SkillLoad(NamedTuple):
    """Where the jail is and what skill to slash-prefix into it.

    Presence of this object is what switches the harness from GRADING A
    PROMPT to GRADING A SKILL, so it is a distinct type rather than a bool:
    the two arms produce numbers that are NOT comparable, and a reader of
    `run_cases` should have to see which one is in play.
    """

    jail: Path
    skill_name: str
    # M3.3(b): the model REQUESTED for the graded leg. None = host default.
    # The model that ACTUALLY answered is recorded separately from the stream
    # (assistant.message.data.model), so requested != answered stays visible.
    model: str | None = None
    # plan 10: env for the `copilot -p` child (isolated COPILOT_HOME + auth
    # symlink from `child_home`).  None = inherit parent == the old behaviour,
    # so a shared-home / opt-out run is byte-identical to before.
    child_env: dict[str, str] | None = None


class SkillSpec(NamedTuple):
    """The RECIPE for a per-case jail — M3.3(c) parallel-safe skill-load.

    A sequential bench could share ONE jail across every case (built once in
    `run_cases_headless`).  A PARALLEL bench cannot: the child runs `cwd=jail`
    and `stray_jail_files` inspects the jail, so two concurrent cases sharing a
    jail would cross-contaminate stray detection and any scratch a script
    writes.  So the per-case worker builds its OWN jail from this recipe
    (`build_skill_jail(prune=False)`), turning it into a fresh `SkillLoad`.
    The corpus copy is cheap (~0.14 s from the content-addressed cache), so
    N jails cost seconds against ~100 s of inference.
    """

    skill_dir: Path
    corpus_path: Path | None
    model: str | None = None
    # plan 10: forwarded verbatim into every per-case SkillLoad so parallel
    # children share the run's isolated COPILOT_HOME (see `child_home`).
    child_env: dict[str, str] | None = None


async def run_simulated_turn(
    ctx: Context[Any, None] | None,
    agent: Agent[Any, str],
    request: dict[str, Any],
    system_prompt: str,
    query: str,
    traffic_dir: Path = DEFAULT_TRAFFIC,
    live: tuple[Path, Path] | None = None,
    skill_load: SkillLoad | None = None,
    on_event: Callable[[dict[str, Any]], None] | None = None,
) -> SimulatedTurn:
    started = time.perf_counter()

    def _answer_only(sampled: Sampled) -> SimulatedTurn:
        """The ONE-LEG tail, shared by the skill-load and no-tool routes.

        Both reach an answer without a selection leg, so both log a single
        `leg="answer"` pair and return it; keeping one copy means the traffic
        log cannot drift between them.
        """
        elapsed_ms = round((time.perf_counter() - started) * 1000)
        log_traffic_pair(
            traffic_dir,
            system=system_prompt,
            query=query,
            tools=[],
            sampled=sampled,
            elapsed_ms=elapsed_ms,
            leg="answer",
        )
        return SimulatedTurn(
            answer=sampled.text, model=sampled.model, elapsed_ms=elapsed_ms
        )

    # THE SKILL-LOAD ROUTE: ONE leg, and the model uses the skill's REAL
    # tools instead of our mocks.  It deliberately bypasses the two-leg
    # selection/answer dance below, because that dance exists only to
    # simulate a tool channel we do not have -- and here we HAVE one.  The
    # child gets `bash` and the skill's own `scripts/search.sh`, so asking it
    # to first emit a `{tool, arguments}` envelope for a MOCK would replace a
    # real retrieval with a pretend one.  Fewer legs AND better evidence.
    if skill_load is not None:
        sampled = await asyncio.to_thread(
            sample_via_skill,
            skill_load.jail,
            skill_load.skill_name,
            system_prompt,
            query,
            skill_load.model,
            on_event,
            skill_load.child_env,  # plan 10: isolated COPILOT_HOME (or None)
        )
        return _answer_only(sampled)

    catalog = _tool_catalog(request)
    if not catalog:
        return _answer_only(await sample(ctx, system_prompt, query))

    selection_system = (
        f"{system_prompt}\n\n"
        "Select and call exactly one mock tool for the user request. "
        "Return ONLY a JSON object with keys tool and arguments; do "
        "not answer the user yet.\n\nAvailable mock tools:\n"
        f"{json.dumps(catalog, ensure_ascii=True, sort_keys=True)}"
    )
    selection_started = time.perf_counter()
    selection = await sample(ctx, selection_system, query)
    log_traffic_pair(
        traffic_dir,
        system=selection_system,
        query=query,
        tools=catalog,
        sampled=selection,
        elapsed_ms=round((time.perf_counter() - selection_started) * 1000),
        leg="selection",
    )
    tool_name, tool_arguments = parse_tool_call(selection.text)
    if live is not None:
        tool_result = live_tool(live[0], live[1], tool_name, tool_arguments)
    else:
        tool_result = replay_tool(request, tool_name, tool_arguments)
    answer_started = time.perf_counter()
    answer = await sample(
        ctx,
        system_prompt,
        (
            f"Original user request:\n{query}\n\n"
            f"Selected tool: {tool_name}\n"
            f"Tool arguments: {json.dumps(tool_arguments, sort_keys=True)}\n"
            f"Tool result: {json.dumps(tool_result, sort_keys=True)}\n\n"
            "Answer the original request using the tool result."
        ),
    )
    log_traffic_pair(
        traffic_dir,
        system=system_prompt,
        query=query,
        tools=catalog,
        sampled=answer,
        elapsed_ms=round((time.perf_counter() - answer_started) * 1000),
        leg="answer",
    )
    return SimulatedTurn(
        answer=answer.text,
        model=answer.model or selection.model or "unknown",
        elapsed_ms=round((time.perf_counter() - started) * 1000),
        tool=tool_name,
        arguments=tool_arguments,
    )


def load_cases(path: Path, limit: int | None = None) -> list[dict[str, Any]]:
    files = sorted(path.glob("*.json")) if path.is_dir() else [path]
    # Truncate the FILE list, before parsing, and only after sorting: the
    # subset must be the same N cases every time or two "first 10" runs are
    # not comparable.
    if limit is not None:
        files = files[:limit]
    cases = []
    for case_file in files:
        value = json.loads(case_file.read_text(encoding="utf-8"))
        if not isinstance(value, dict):
            raise ValueError(f"Case must be a JSON object: {case_file}")
        value.setdefault("id", case_file.stem)
        cases.append(value)
    if not cases:
        raise ValueError(f"No JSON cases found: {path}")
    return cases


# Workbook properties whose USE implies reading state back out of Excel.
# `.formulas`/`.values` appear on both sides of the read/write divide, which
# is exactly why the check below is positional instead of a substring scan.
_STATE_PROPS = (
    "values", "text", "format", "address", "rowCount", "columnCount",
    "formulas", "numberFormat", "rowIndex", "columnIndex",
)

# `.prop` NOT followed by an assignment. A trailing `=` means the property is
# the TARGET of a write; `==`/`===`/`!=`/`>=`/`<=` are comparisons, i.e. the
# value is being consumed, so those count as reads.
#
# The `\s*` MUST live inside the lookahead. With it outside
# (`\.prop\s*(?!=[^=])`) the engine simply backtracks `\s*` to zero width and
# the lookahead then passes on the space before `=`, so every write was
# misread as a read -- the exact defect this helper exists to kill.
#
# Three things that look like a read but are not, each excluded by a lookahead:
#   `.values = [[…]]`          a WRITE            -> (?!\s*=[^=])
#   `.format.fill.color = "x"` NAVIGATION to a write -> (?!\s*\.)
#   `.format.autofitColumns()` a METHOD CALL      -> (?!\s*\()
# Honest ceiling: a genuine read THROUGH a navigation property
# (`const c = r.format.fill.color`) is not detected, because the chain ends in
# `.color`, which is not a state prop. Under-reporting that rare shape is the
# right trade -- the alternative over-charged every write-only program, which
# is what nearly all bench cases are.
_STATE_READ_RE = re.compile(
    r"\.(?:" + "|".join(_STATE_PROPS) + r")\b(?!\s*=[^=])(?!\s*\.)(?!\s*\()"
)


def _reads_workbook_state(program: str) -> bool:
    """True when `program` consumes workbook state (and so needs `.load()`).

    Write-only programs -- the shape nearly every bench case asks for --
    assign to a property and never read one back; they legitimately never
    call `.load()`. Distinguishing the two is POSITIONAL: `range.values = X`
    is a write, `const v = range.values` / `range.values[0]` is a read.
    """
    for line in program.splitlines():
        # Drop line comments so commented-out reads don't count.
        line = re.sub(r"//.*$", "", line)
        if not line.strip():
            continue
        if _STATE_READ_RE.search(line):
            return True
    return False


def grade_program(program: str, expected: dict[str, Any]) -> list[str]:
    """Grade an emitted Office.js program. Returns a list of failure reasons.

    SCOPE LIMIT (deliberate, do not widen): this grades AUTHORSHIP, never
    EXECUTION. A green verdict means the program is well-formed and grounded
    in the retrieved signature. It does NOT mean the program works in Excel
    -- a stale connection, a missing add-in, or unexpected workbook state can
    still fail at runtime. Claiming otherwise would re-import the very Excel
    dependency this simulator exists to remove.
    """
    reasons: list[str] = []
    if not program:
        return ["no program was submitted"]

    # 1. The mandatory Office.js skeleton.
    if "Excel.run" not in program:
        reasons.append("program is missing the required Excel.run(...) skeleton")
    if "context.sync" not in program:
        reasons.append("program never calls await context.sync()")

    # 2. load -> sync ordering: something must be loaded, and a sync must
    #    follow the first load, otherwise reads return stale/empty data.
    load_at = program.find(".load(")
    sync_at = program.find("context.sync")
    # ⚠️ .load() is only required of programs that READ workbook state.
    # These cases ask the model to WRITE a formula into a cell; a correct
    # write-only program (getRange(...).formulas = ...; await sync()) never
    # loads anything, and demanding it charged every such case with a defect
    # it did not have. Only require load when the program reads a property
    # back -- i.e. it touches a range/value getter it intends to consume.
    #
    # MEASURED BUG (do not regress): the previous form excused writes with the
    # literal substring `"= [["`, which ONLY matches a single-line array
    # literal. A model that writes a multi-line literal --
    #     sheet.getRange("A2:A6").values = [
    #       ["10100"],
    #     ];
    # -- was charged "reads workbook state without calling .load()" despite
    # never reading anything, silently under-reporting every write-only case
    # (2 of 7 in run_2026-08-16T04-09-52-523Z_97ebfce0). The test is now
    # POSITIONAL rather than textual: a state property is a READ only when it
    # is not the target of an assignment, so the literal's formatting -- and
    # whatever else lives on the right-hand side -- stops mattering.
    reads_state = _reads_workbook_state(program)
    if load_at == -1:
        if reads_state:
            reasons.append("program reads workbook state without calling .load()")
    elif program.find("context.sync", load_at) == -1:
        reasons.append("program never calls context.sync() after its first .load()")

    # 3. The vendor half: the CF must be embedded, with the arity the
    #    retrieved signature declares.
    cf = expected.get("cf")
    if cf:
        # ACCEPT THE FUNCTION WITH OR WITHOUT ITS NAMESPACE PREFIX.
        # Measured, not assumed: the CF manifest declares the call syntax as
        # `=VELIXO.{NAME}({ARGS})`, but ZERO of the 102 crawled function docs
        # write the prefix -- they all document the bare `=NAME(...)` form.
        # A model that grounds itself in the corpus therefore emits the bare
        # name, and demanding the prefixed form would fail every case in BOTH
        # arms for a reason that has nothing to do with the contract under
        # test. We grade what identifies the function; the prefix is a
        # deployment detail, and the discrepancy is recorded as a corpus
        # finding rather than silently charged to the model.
        bare = str(cf).split(".")[-1]
        if cf in program:
            found_as = cf
        elif bare in program:
            found_as = bare
        else:
            found_as = None
        if found_as is None:
            reasons.append(f"expected vendor function {cf!r} to appear in the program")
        else:
            cf = found_as
            arity = expected.get("cf_arity")
            max_arity = expected.get("cf_max_arity")
            if isinstance(arity, int):
                found = _cf_arity(program, cf)
                if found is None:
                    reasons.append(f"could not parse an argument list for {cf!r}")
                elif found != arity:
                    reasons.append(
                        f"{cf!r} called with {found} argument(s), signature declares {arity}"
                    )
            elif isinstance(max_arity, int):
                # UPPER-BOUND grading (plan 06 F3.1). Measured against the CF
                # manifest: all 1287 velixo parameters are declared
                # `optional: true`, so there is no required count to grade an
                # exact arity against -- a 0-arg call is as manifest-legal as
                # a full one. What IS definitively wrong is passing MORE
                # arguments than the signature declares, which is precisely
                # the invented-argument-list failure. We assert only that.
                found = _cf_arity(program, cf)
                if found is None:
                    reasons.append(f"could not parse an argument list for {cf!r}")
                elif found > max_arity:
                    reasons.append(
                        f"{cf!r} called with {found} argument(s), "
                        f"signature declares at most {max_arity}"
                    )
    return reasons


def _cf_arity(program: str, cf: str) -> int | None:
    """Count top-level arguments of the first `cf(...)` call in `program`.

    MEASURED BUG (do not regress): the previous form tracked BRACKET DEPTH
    ONLY and had no string-literal state, so every comma inside a quoted
    argument was counted as an argument separator. A spreadsheet column list
    is idiomatically ONE string argument --

        GI("Acumatica","AR-Invoices and Memos","Amount gt 10000",
           "Type,ReferenceNbr,Status,Customer,PostPeriod,Amount",FALSE)

    -- which is 5 arguments, but was counted as 10 and charged
    "called with 10 argument(s), signature declares at most 6".

    This mattered because it is triggered by a USAGE PATTERN, not uniformly:
    in the pairwise run it produced 3 false FAILs in the generated arm
    (hero-11-gi, hero-30-gi, hero-grid-06-gi -- true arity 5, 5, 1 against a
    declared max of 6, all sole-reason) and 0 in the 1st-party baseline arm,
    i.e. it silently penalised the arm that used the documented idiom and
    moved the head-to-head number. See
    REPL/fix.archive/pairwise_case_80_pin_provider.md.

    So the scan now carries QUOTE STATE: a comma is a separator only when it
    is outside every bracket AND outside every string. Backslash escapes are
    honoured so an escaped quote does not end the literal early.
    """
    start = _find_call(program, cf)
    if start == -1:
        return None
    i = start + len(cf) + 1
    depth, args, seen = 0, 1, False
    quote: str | None = None
    while i < len(program):
        ch = program[i]
        if quote is not None:
            # Inside a literal: only the matching close quote is special, and
            # a backslash escapes whatever follows it (including that quote).
            if ch == "\\":
                i += 2
                continue
            if ch == quote:
                quote = None
        elif ch in "\"'":
            quote = ch
            seen = True
        elif ch in "([{":
            depth += 1
        elif ch in ")]}":
            if depth == 0:
                return args if seen else 0
            depth -= 1
        elif ch == "," and depth == 0:
            args += 1
        elif not ch.isspace():
            seen = True
        i += 1
    return None


def _find_call(program: str, cf: str) -> int:
    """Index of the first `cf(` that is a WHOLE identifier, else -1.

    A bare `program.find(cf + "(")` matches a SUFFIX of a longer name: with
    cf="GI" the text `LOGI(` matches, and with cf="QUERY" the text
    `ACU.QUERY(` -- the namespaced form the corpus actually documents -- also
    matches at an offset that makes the arity scan start mid-token. Same
    substring-noise family as the coverage probes that claimed
    `find -iname "*gi*"` proves GI is documented (it matches "beginning").
    A dot IS accepted as a leading boundary so the namespaced call still
    resolves for the bare name.
    """
    at = program.find(cf + "(")
    while at != -1:
        before = program[at - 1] if at else ""
        if not (before.isalnum() or before == "_"):
            return at
        at = program.find(cf + "(", at + 1)
    return -1


def regrade_run(run_dir: Path, write: bool = False) -> int:
    """Re-apply the CURRENT grader to a finished run's STORED answers.

    Zero credits, zero model calls, zero network. Grading is a pure function
    of (answer, expected) and report.json already holds both, so a grader
    change can be verified against real data without resampling.

    This is the RIGHT tool for validating a grader fix, and re-running the
    bench is the wrong one: resampling re-rolls the model, and this bench's
    MEASURED run-to-run churn is ~21 of 65 verdicts. A 3-case grader
    correction inside a +-5-case noise band is unreadable -- you could not
    tell the fix from the dice. Regrade holds the answers FIXED so the only
    thing that varies is the grader, which is the whole point.

    Only cases the program grader actually owns are touched (those with
    `expected.cf` or `expected.program`); a tool-only case has no stored
    turn to re-derive, so it is passed through unchanged and counted as
    skipped rather than silently regraded against a fabricated turn.
    """
    report_path = run_dir / "report.json" if run_dir.is_dir() else run_dir
    if not report_path.is_file():
        print(f"regrade: no report.json under {run_dir}", file=sys.stderr)
        return 4
    report = json.loads(report_path.read_text(encoding="utf-8"))
    cases = report.get("cases") or []
    if not cases:
        print(f"regrade: report has no cases: {report_path}", file=sys.stderr)
        return 4

    changed: list[tuple[str, str, str, str, str]] = []
    skipped = 0
    for case in cases:
        expected = case.get("expected") or {}
        if not (expected.get("cf") or expected.get("program")):
            skipped += 1
            continue
        # Same route the live grader takes: the submitted `program` argument
        # if there was one, else the answer text.
        submitted = str((case.get("actual") or {}).get("arguments", {})
                        .get("program") or "").strip()
        program_text = submitted or str(case.get("answer") or "")
        reasons = grade_program(program_text, expected)
        new_verdict = "PASS" if not reasons else "FAIL"
        new_why = ("tool, arguments and program matched" if not reasons
                   else "; ".join(reasons))
        old_verdict, old_why = case.get("verdict"), case.get("why")
        if new_verdict != old_verdict:
            changed.append((str(case.get("id")), str(old_verdict),
                            str(new_verdict), str(old_why), new_why))
        case["verdict"], case["why"] = new_verdict, new_why

    passed = sum(1 for c in cases if c.get("verdict") == "PASS")
    old_passed = int((report.get("summary") or {}).get("passed", -1))
    report.setdefault("summary", {})["passed"] = passed
    report["summary"]["failed"] = len(cases) - passed
    report["summary"]["total"] = len(cases)

    print(f"regrade {report_path}")
    print(f"  cases={len(cases)}  regraded={len(cases) - skipped}  "
          f"skipped(no program expectation)={skipped}")
    print(f"  passed {old_passed} -> {passed} of {len(cases)}   "
          f"changed={len(changed)}")
    for cid, ov, nv, ow, _nw in changed:
        print(f"    {cid}: {ov} -> {nv}   (was: {ow[:88]})")
    if write:
        backup = report_path.with_suffix(".json.bak")
        if not backup.exists():
            backup.write_text(json.dumps(json.loads(
                report_path.read_text(encoding="utf-8")), indent=2,
                sort_keys=True) + "\n", encoding="utf-8")
        report_path.write_text(
            json.dumps(report, indent=2, sort_keys=True) + "\n",
            encoding="utf-8")
        print(f"  WROTE {report_path} (backup: {backup.name})")
    else:
        print("  DRY RUN -- pass --write to persist (a .bak is kept)")
    return 0


def grade_case(case: dict[str, Any], turn: SimulatedTurn) -> dict[str, Any]:
    expected = case.get("expected", {})
    expected_tool = expected.get("tool")
    expected_args = expected.get("arguments", {})
    actual_args = turn.arguments or {}
    reasons = []
    # ⚠️ ONLY grade the tool choice when the case ACTUALLY constrains it.
    # The manifest-derived cases (04 M5) deliberately do not: which tool the
    # model reaches for is its business, and several are legitimate routes to
    # the same answer. Comparing against a None expectation marked every such
    # case FAIL and would have reported a 0/40 tie between the two arms -- a
    # null result manufactured by the grader, not observed in the system.
    if expected_tool is not None:
        if turn.tool != expected_tool:
            reasons.append(f"expected tool {expected_tool!r}, got {turn.tool!r}")
        if not (isinstance(expected_args, dict) and all(
            actual_args.get(key) == value for key, value in expected_args.items()
        )):
            reasons.append(f"expected key args {expected_args!r}, got {actual_args!r}")
    # Grade the emitted Office.js program whenever the case asks for one.
    # AUTHORSHIP only -- see grade_program's scope limit.
    #
    # The program may arrive by EITHER route: as a `program` argument to a
    # submission tool (the captured-template flow), or inside the final answer
    # text (what actually happens in the live two-leg flow, where there is no
    # third leg in which to call a submission tool). Grading only the first
    # route scored a perfectly good program as "no program was submitted".
    if expected.get("program") or expected.get("cf"):
        submitted = str(actual_args.get("program") or "").strip()
        program_text = submitted or str(turn.answer or "")
        reasons.extend(grade_program(program_text, expected))
    passed = not reasons
    return {
        "id": case.get("id"),
        "verdict": "PASS" if passed else "FAIL",
        "why": "tool, arguments and program matched" if passed else "; ".join(reasons),
        "model": turn.model,
        "elapsed_ms": turn.elapsed_ms,
        "expected": expected,
        "actual": {"tool": turn.tool, "arguments": actual_args},
        "answer": turn.answer,
    }


def tool_distribution(graded: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Per-tool pass/fail counts -- WHICH tool the model chose, and how it fared.

    The headline pass/fail hides the single most useful signal this bench
    produces.  A 40-case run reading "17 passed" looks like one uniform 42%
    result; split by chosen tool it was 15/20 (75%) for one tool and 2/20
    (10%) for the other -- two completely different behaviours averaged into
    a number that describes neither.  That split is the finding; it should
    not require an ad-hoc jq incantation to see, so it is computed here and
    lands in `summary.by_tool` of every report.

    `tool` is None when the turn errored or the model answered without
    choosing a tool; it is reported as the literal "NONE" rather than being
    dropped, because "the model picked nothing" is a real outcome and a
    silently-omitted row would make the counts stop summing to `total`.

    NOTE the counts are DESCRIPTIVE, not scored: the evalset currently has no
    `expected.tool`, so nothing grades tool choice directly.  A skew here is
    evidence about model behaviour, not a measured accuracy against intent.
    """
    stats: dict[str, dict[str, int]] = {}
    for item in graded:
        name = item.get("actual", {}).get("tool") or "NONE"
        row = stats.setdefault(name, {"passed": 0, "failed": 0, "total": 0})
        row["passed" if item["verdict"] == "PASS" else "failed"] += 1
        row["total"] += 1
    return [
        {"tool": name, **row, "pass_rate": round(row["passed"] / row["total"], 3)}
        # Sort by name, not by count: a stable key keeps two reports
        # diffable, which is the whole point of a before/after run.
        for name, row in sorted(stats.items())
    ]


async def _grade_one_case(
    case: dict[str, Any],
    ctx: Context[Any, None] | None,
    agent: Agent[Any, str],
    request: dict[str, Any],
    system_prompt: str,
    traffic_dir: Path,
    live: tuple[Path, Path] | None,
    skill_load: SkillLoad | None,
    skill_spec: SkillSpec | None,
    progress: ProgressLine | None = None,
    index: int | None = None,
) -> dict[str, Any]:
    """Grade ONE case, returning its verdict dict — the concurrency unit.

    A single misbehaving case must not destroy a 40-case experiment.  If the
    model answers the selection leg in prose, or retrieval errors, that is an
    OUTCOME for this case -- record it as a FAIL with the cause and keep going.
    Aborting the run would both lose the other measurements and bias the
    comparison toward whichever arm happened to crash later.

    When `skill_spec` is set (the skill-load bench), this builds a PER-CASE
    jail off the main event loop so parallel cases never share a jail path.
    """
    query = case.get("query")
    if not isinstance(query, str) or not query.strip():
        raise ValueError(f"Case {case.get('id')!r} has no query")
    try:
        case_skill_load = skill_load
        if skill_spec is not None:
            jail = await asyncio.to_thread(
                build_skill_jail,
                skill_spec.skill_dir,
                skill_spec.corpus_path,
                False,  # prune=False: the bench prunes once, after the run
            )
            case_skill_load = SkillLoad(
                jail=jail,
                skill_name=skill_spec.skill_dir.name,
                model=skill_spec.model,
                child_env=skill_spec.child_env,  # plan 10: isolated home
            )
        # M3.3(f): the renderer is a SIDE-EFFECT on stderr.  It is threaded
        # in here (not around the gather) so each tag names the case that is
        # really in flight; `on_event` fires from the child-reader thread.
        on_event = None
        if progress is not None and index is not None:
            def on_event(event: dict[str, Any]) -> None:
                stage = _stage_for_event(event)
                if stage is not None:
                    progress.stage(index, stage)
        turn = await run_simulated_turn(
            ctx, agent, request, system_prompt, query, traffic_dir,
            live, case_skill_load, on_event,
        )
        if progress is not None and index is not None:
            progress.stage(index, "grade")
        return grade_case(case, turn)
    except Exception as exc:  # noqa: BLE001 -- deliberate: see above
        return {
            "id": case.get("id"),
            "verdict": "FAIL",
            "why": f"turn error: {type(exc).__name__}: {exc}",
            "model": os.environ.get("SSG_LLM_MODEL", "unknown"),
            "elapsed_ms": 0,
            "expected": case.get("expected", {}),
            "actual": {"tool": None, "arguments": {}},
            "answer": "",
            "error": True,
        }


async def run_cases(
    ctx: Context[Any, None] | None,
    agent: Agent[Any, str],
    request: dict[str, Any],
    system_prompt: str,
    cases_path: Path,
    report_path: Path,
    traffic_dir: Path,
    live: tuple[Path, Path] | None = None,
    skill_load: SkillLoad | None = None,
    limit: int | None = None,
    skill_spec: SkillSpec | None = None,
    jobs: int = 1,
    quiet: bool = False,
) -> dict[str, Any]:
    cases = load_cases(cases_path, limit)
    # M3.3(c): fan cases out concurrently, bounded by `jobs`.  `jobs=1` is the
    # old sequential path exactly (semaphore of 1 = one at a time).  A
    # semaphore, not a plain gather, so a 40-case bench never launches 40
    # `copilot -p` children at once -- width is the measured safe fan-out.
    #
    # ORDER PRESERVED: gather returns results positionally, so `graded` is in
    # case order regardless of completion order -- verdicts are byte-identical
    # to the sequential run (the M3.3(c) guarantee), only faster.
    width = max(1, jobs)
    sem = asyncio.Semaphore(width)
    # M3.3(f) progress is a RENDERER: it observes the run and writes stderr.
    # It never gates the semaphore, reorders cases, or touches the report.
    # publish=True so a running bench also lands in the GHCP CLI status line
    # (the only way to see progress when stderr is not a TTY -- the agent, a
    # pipe, or --quiet).
    # M4: publish the static run identity too so the status line can show
    # gen-skill dir | jail dir | model.  All derived from skill_spec; the jail
    # root is the deterministic per-corpus path build_skill_jail() writes into.
    _skill_dir = str(skill_spec.skill_dir) if skill_spec is not None else None
    _model = skill_spec.model if skill_spec is not None else None
    _jail = None
    if skill_spec is not None:
        _jail = str(Path(SSG_SIM_TELEMETRY) / "jails" / _corpus_stem())
    progress = ProgressLine(
        len(cases), width, quiet, publish=True,
        skill_dir=_skill_dir, jail=_jail, model=_model,
    )

    async def _bounded(index: int, case: dict[str, Any]) -> dict[str, Any]:
        async with sem:
            progress.start_case(index, str(case.get("query") or ""))
            try:
                return await _grade_one_case(
                    case, ctx, agent, request, system_prompt, traffic_dir,
                    live, skill_load, skill_spec, progress, index,
                )
            finally:
                progress.finish_case(index)

    try:
        graded = list(await asyncio.gather(
            *(_bounded(i + 1, c) for i, c in enumerate(cases))
        ))
    finally:
        progress.close()
    passed = sum(item["verdict"] == "PASS" for item in graded)
    models = sorted({str(item["model"]) for item in graded})
    # M3.3(c) FIX: the parallel bench carries the skill-load recipe in
    # `skill_spec` (jails are built per case), so `skill_load` is None even
    # though every case DID load the skill.  Label from either source, else a
    # genuine skill-loaded bench mis-reports as headless prompt-paste.
    skill_loaded = skill_load.skill_name if skill_load else (
        skill_spec.skill_dir.name if skill_spec else None
    )
    report = {
        "summary": {
            "binding": "copilot-cli-skill" if (skill_load or skill_spec)
            else binding_name(ctx),
            # Name the arm IN the report.  A skill-loaded run and a
            # prompt-pasted run are different experiments, and a report that
            # does not say which one it is invites comparing them.
            "skillLoaded": skill_loaded,
            "by_tool": tool_distribution(graded),
            "passed": passed,
            "failed": len(graded) - passed,
            "model": models[0] if len(models) == 1 else "mixed",
            "models": models,
            # M3.11(d) PROVENANCE.  Once two providers can answer, a bare
            # model name no longer identifies the run -- comparing a free
            # lserver run against a metered ghcp run would be a silent lie.
            # Derived from the child env that actually ran, not from intent.
            "provider": (
                "lserver"
                if (skill_spec and (skill_spec.child_env or {})
                    .get("COPILOT_PROVIDER_BASE_URL"))
                else "ghcp"
            ),
            "total": len(graded),
        },
        "cases": graded,
    }
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return report


def resolve_skill_file(skill_path: Path) -> Path:
    """Accept EITHER a skill folder or a SKILL.md file.

    Plan 01's harness contract says `--skill <dir>` ("the SKILL.md folder
    under test"), so a folder is the documented surface and must work; a
    direct file path stays supported because every existing caller uses one.
    A folder is also the forward-looking shape: the day the simulator wants
    recipes/ or quality-gates.json, it needs the directory, not one file.
    """
    if skill_path.is_dir():
        candidate = skill_path / "SKILL.md"
        if not candidate.is_file():
            raise FileNotFoundError(
                f"Skill folder has no SKILL.md: {skill_path}"
            )
        return candidate
    if not skill_path.is_file():
        raise FileNotFoundError(f"Skill file does not exist: {skill_path}")
    return skill_path


SKILL_ARM_CONTRACT = """
## How to answer here

There are no mock tools in this environment. Use the skill's own scripts to
ground every formula, and PUT THE FINAL Office.js PROGRAM IN YOUR REPLY inside
a ```javascript code block. Do not write it to a file and do not describe it:
the reply text is the only thing that is read.
"""


def strip_skill_marker(template: str) -> str:
    """Drop the `{{SKILL_UNDER_TEST}}` line, pasting nothing in its place.

    For the skill-load arm the CLI supplies the skill, so splicing it in here
    too would hand the model TWO copies -- one of which is a flat paste with
    no progressive disclosure.  That is not a harmless duplicate: it lets the
    model answer from the pasted text and never touch `scripts/`, which is
    precisely the behaviour the arm exists to measure.  What remains is the
    Excel-agent FRAMING alone (who you are, that you write Office.js), which
    is exactly the context a real host would supply around a skill.
    """
    marker = SKILL_MARKER.strip("{}").replace("_", " ").lower()
    kept = [
        line
        for line in template.splitlines()
        if line.strip().strip("{}").replace("_", " ").lower() != marker
    ]
    # The template's mock-tool contract ("call place_workbook_program", "call
    # search_vendor_doc") is FALSE in this arm -- those tools do not exist
    # here.  Measured consequence of leaving it: the model hunted for
    # `place_workbook_program` with `command -v`, gave up, wrote the program
    # to velixo-ending-balance.js via apply_patch, and replied with prose
    # only.  `grade_program` reads the ANSWER TEXT, so a correct, fully
    # grounded program scored zero -- an artifact of the framing, not of the
    # skill.  Replace the contract instead of merely deleting the marker.
    body = "\n".join(kept).rstrip()
    # Cut at the EARLIEST mock-tool section, not the first one that happens to
    # match: "## Ground every formula" precedes "## Submitting a program", and
    # a break-on-first-hit loop left the whole `search_vendor_doc` /
    # `lookup_vendor_doc` procedure standing.
    cuts = [
        body.find(heading)
        for heading in ("## Ground every formula", "## Submitting a program")
        if body.find(heading) != -1
    ]
    if cuts:
        body = body[: min(cuts)].rstrip()
    return body + "\n" + SKILL_ARM_CONTRACT


def load_simulation(
    skill_path: Path,
    request_path: Path,
    load_skill: bool = False,
) -> tuple[dict[str, Any], str, Agent[Any, str]]:
    skill_path = resolve_skill_file(skill_path)

    request = load_request(request_path)
    template = str(request.get("systemPrompt") or BASE_SYSTEM_PROMPT)
    if load_skill:
        system_prompt = strip_skill_marker(template)
    else:
        system_prompt = insert_skill(
            template, skill_path.read_text(encoding="utf-8")
        )
    return request, system_prompt, Agent(system_prompt=system_prompt)


def create_server(
    skill_path: Path,
    request_path: Path = DEFAULT_REQUEST,
    cases_path: Path = DEFAULT_CASES,
    report_path: Path = DEFAULT_REPORT,
    traffic_dir: Path = DEFAULT_TRAFFIC,
    corpus_path: Path | None = None,
) -> FastMCP:
    request, system_prompt, agent = load_simulation(skill_path, request_path)
    skill_dir = skill_path if skill_path.is_dir() else skill_path.parent
    live = (skill_dir, corpus_path) if corpus_path else None
    server = FastMCP("ssg-sim")

    @server.tool(name="answer")
    async def simulate_excel_agent(ctx: Context[Any, None], query: str) -> str:
        """Run one simulated Excel-agent turn using the selected skill."""
        turn = await run_simulated_turn(
            ctx, agent, request, system_prompt, query, traffic_dir, live
        )
        return turn.answer

    @server.tool(name="bench")
    async def run_simulation_cases(ctx: Context[Any, None]) -> str:
        """Run and grade every configured simulator case."""
        report = await run_cases(
            ctx,
            agent,
            request,
            system_prompt,
            cases_path,
            report_path,
            traffic_dir,
            live,
        )
        return json.dumps(report, sort_keys=True)

    return server


def selftest_cases(cases_path: Path) -> int:
    """Validate a case set without calling an LLM (plan 06 F3.1).

    An A/B whose cases are malformed produces a number that looks like a
    finding and is not one. This checks the cases are gradeable BEFORE any
    model time is spent: every case loads, carries a non-empty query, and
    declares expectations `grade_program` can actually act on.

    It deliberately does NOT check whether a model can pass them -- that is
    the experiment, not the fixture.
    """
    cases = load_cases(cases_path)
    problems: list[str] = []
    graded_by = {"cf": 0, "arity": 0, "max_arity": 0, "tool": 0}

    for case in cases:
        cid = case.get("id", "?")
        query = case.get("query")
        if not isinstance(query, str) or not query.strip():
            problems.append(f"{cid}: no query")
        expected = case.get("expected") or {}
        if not expected:
            problems.append(f"{cid}: no expectations -- nothing to grade")
            continue
        if expected.get("cf"):
            graded_by["cf"] += 1
            # A case must not name the function it is testing, or the model
            # can copy it out of the prompt and the retrieval leg is never
            # exercised -- the case would silently test nothing.
            bare = str(expected["cf"]).split(".")[-1]
            if bare.lower() in str(query).lower():
                problems.append(
                    f"{cid}: query leaks the function name {bare!r}; "
                    "the model can copy it instead of retrieving it"
                )
        if isinstance(expected.get("cf_arity"), int):
            graded_by["arity"] += 1
        if isinstance(expected.get("cf_max_arity"), int):
            graded_by["max_arity"] += 1
        if expected.get("tool"):
            graded_by["tool"] += 1
        if not any(
            k in expected for k in ("cf", "cf_arity", "cf_max_arity", "tool", "program")
        ):
            problems.append(f"{cid}: expectations are not gradeable")

    print(f"cases           : {len(cases)}  ({cases_path})")
    print(f"graded on cf    : {graded_by['cf']}")
    print(f"  exact arity   : {graded_by['arity']}")
    print(f"  max arity     : {graded_by['max_arity']}")
    print(f"graded on tool  : {graded_by['tool']}")
    for p in problems:
        print(f"PROBLEM {p}")
    print("SELFTEST: " + ("FAIL" if problems else "PASS"))
    return 1 if problems else 0


def run_dir_slug(skill: str | None) -> str:
    """The `<time>_<skill>_<hex>` stem for a run directory.

    Split out from `graded_run_dir` so the NAMING RULE can be asserted
    without creating directories or running a bench.

    Field order is the whole point and is not cosmetic:

      TIME FIRST — `prg-log.sh latest` sorts by NAME to sort by TIME and
        never calls `stat()`.  Putting the skill first would group by skill
        and silently destroy that ordering, so `latest` would return
        whichever skill sorts last alphabetically rather than the newest
        run.  The leading token stays fixed-width and lex-sortable.

      SKILL SECOND — the human-recognisable field, adjacent to the time so
        both are readable in one glance at `ls`.

      HEX LAST — LOAD-BEARING, not decoration.  Three model-ceiling runs
        collided inside a single millisecond (`…17-04-13-982Z` twice, once
        `…-983Z`), so the stamp alone is NOT unique under a parallel launch.
        Dropping it would make two concurrent runs share one directory and
        interleave their legs.  Shortened 8 -> 6 hex to buy space for the
        skill name; 24 bits still gives a <0.01% collision chance among the
        handful of runs that can share one millisecond, and the timestamp
        already separates everything else.

    The skill is trimmed of the `-dc` suffix every generated skill carries
    (it is constant across all of them, so it distinguishes nothing) and
    sanitised to `[A-Za-z0-9-]` so the stem can never inject a path
    separator or a `..` segment into a directory name.  DOTS ARE DROPPED
    TOO, not just slashes: `../../etc/passwd` with only `/` replaced still
    yields `..-..-etc-passwd`, which traverses nothing but is exactly the
    sort of string that later grows a `os.path.normpath` around it.  The
    name reaches here from argv, so it is treated as untrusted input.
    """
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H-%M-%S-%f")[:-3]
    parts = [f"{now}Z"]
    if skill:
        name = skill[:-3] if skill.endswith("-dc") else skill
        name = re.sub(r"[^A-Za-z0-9-]+", "-", name).strip("-")
        if name:
            parts.append(name[:32])
    parts.append(uuid.uuid4().hex[:6])
    return "_".join(parts)


def graded_run_dir(traffic_dir: Path, skill: str | None = None) -> Path:
    """`<traffic>/run_<time>_<skill>_<hex>/` — one directory per graded run.

    The skill name is IN the directory name because these accumulate: with
    22 sibling `run_<stamp>` dirs, picking out "the velixo-test-dc one" meant
    opening `report.json` in each.  `skill` defaults to None so the naming
    stays backward compatible for any caller that has no skill in hand.

    A graded run emits 2 legs x N cases plus a stream sidecar each, so a
    40-case run drops ~240 files and ~18 MB into the traffic dir.  Mixed in
    with ad-hoc single-turn traffic that is unreadable: you cannot tell which
    files belong to which run, and `latest` becomes whichever leg happened to
    finish last rather than the run you care about.

    Bundling also puts report.json NEXT TO the legs it grades.  Previously the
    report defaulted to /tmp and the traffic elsewhere, so a run's verdicts and
    its evidence could be separated -- or silently overwritten by the next run,
    since the report path is fixed while leg names are unique.

    `prg-log.sh` uses `find -maxdepth 1`, so these subdirectories are INVISIBLE
    to a scan of the parent -- ad-hoc traffic stays queryable exactly as before,
    and a run is queried by pointing `--corpus` at its own directory.  That is
    the reason for a subdirectory rather than a filename prefix.
    """
    run_dir = traffic_dir / f"run_{run_dir_slug(skill)}"
    run_dir.mkdir(parents=True, exist_ok=True)
    return run_dir


def latest_graded_run(traffic_dir: Path) -> Path | None:
    """Newest run dir that actually HAS verdicts, for a bare `ssg debug`.

    Two things make the obvious "newest run_* dir" wrong:

    1. `run` (one ad-hoc utterance) also creates a `run_*` dir, but it holds
       only `.copilot` -- no legs, no report.json.  Defaulting to it makes a
       bare `debug` fail with "no report.json" while a perfectly debuggable
       bench sits one entry down.  So require report.json, which is exactly
       the file `debug` needs.
    2. Name-sort IS time-sort here (the stamp leads the name, by contract --
       see `graded_run_dir`), so no `stat()` is needed and the pick stays
       stable regardless of mtime churn from later reads.
    """
    if not traffic_dir.is_dir():
        return None
    runs = [d for d in traffic_dir.glob("run_*")
            if d.is_dir() and (d / "report.json").is_file()]
    return max(runs, default=None)


def child_home(run_dir: Path) -> dict[str, str] | None:
    """Isolated `COPILOT_HOME` for a run's `copilot -p` children (plan 10).

    Every graded case is a real `copilot -p` child, and the CLI resolves EVERY
    per-home path (session-state, session-store.db, skills, registry, …) under
    `COPILOT_HOME ?? ~/.copilot` -- there is no narrower "session dir only" env
    (measured in app.js v1.0.81-0).  So without this, a 40-case bench drops ~40
    session dirs into ~/.copilot and buries the user's real dev session
    (measured 714).  We point the children's COPILOT_HOME at
    `<run_dir>/.copilot` so ALL their session pollution lands in the run folder
    instead, alongside the traffic log + report.json.

    A bare new home is UNAUTHENTICATED, so we SYMLINK the auth file
    (`~/.copilot/config.json`) into it -- proven to authenticate the child
    while keeping the isolation (2026-08-16).  Symlink, not copy: it stays
    fresh and is the laziest working form.

    Returns an env dict (a COPILOT_HOME-overridden copy of os.environ) for
    `subprocess`'s `env=`, or None to fall back to ~/.copilot when:
      * `SSG_SIM_SHARE_HOME` is set (explicit opt-out), or
      * the source auth file is missing (isolating without auth would break
        every child -- degrade to the old behaviour instead).
    Best-effort: never raises into a run.
    """
    if os.environ.get("SSG_SIM_SHARE_HOME"):
        return None  # opt-out: children use the real ~/.copilot as before
    try:
        src_home = Path(
            os.environ.get("COPILOT_HOME") or (Path.home() / ".copilot")
        )
        src_cfg = src_home / "config.json"
        if not src_cfg.exists():
            print(
                "ssg: no ~/.copilot/config.json to seed isolated home; "
                "children will use ~/.copilot",
                file=sys.stderr,
            )
            return None
        home = run_dir / ".copilot"
        home.mkdir(parents=True, exist_ok=True)
        link = home / "config.json"
        if not link.exists():
            try:
                link.symlink_to(src_cfg)
            except FileExistsError:
                pass  # a racing case already made it -- fine
        return {**os.environ, "COPILOT_HOME": str(home)}
    except Exception as exc:  # noqa: BLE001 -- isolation must never break a run
        print(f"ssg: child_home setup skipped ({exc!r})", file=sys.stderr)
        return None


def run_cases_headless(
    skill_path: Path,
    request_path: Path,
    cases_path: Path,
    report_path: Path,
    traffic_dir: Path,
    corpus_path: Path | None,
    load_skill: bool = False,
    limit: int | None = None,
    model: str | None = None,
    jobs: int = 1,
    quiet: bool = False,
) -> int:
    """Grade every case with NO MCP client attached (ctx=None -> CLI binding).

    This is the whole point of the headless binding: the graded leg used to be
    reachable only from a TUI, so no scripted run could ever produce a number.

    `load_skill` switches between the two arms.  It is OFF by default only so
    that existing prompt-paste baselines stay reproducible; for any question
    of the form "how good is this skill?" it must be ON, because the other arm
    cannot see `scripts/` or `references/` at all.
    """
    skill_file = resolve_skill_file(skill_path)
    request, system_prompt, agent = load_simulation(
        skill_path, request_path, load_skill
    )
    skill_dir = skill_file if skill_file.is_dir() else skill_file.parent
    live = (skill_dir, corpus_path) if corpus_path else None
    # M3.3(c): the jail is now built PER CASE (inside run_cases), so parallel
    # cases never share a jail path.  Pass the RECIPE, not a pre-built jail;
    # each worker materialises its own from the content-addressed corpus cache.
    skill_spec = (
        SkillSpec(skill_dir=skill_dir, corpus_path=corpus_path, model=model)
        if load_skill else None
    )
    # Prune stale jails from PRIOR runs ONCE, up front -- not inside each
    # per-case build, which would race concurrent builders (keep=3 < jobs).
    prune_jails()
    # `skill_dir`, NOT `skill_path`: the caller may pass either a skill
    # FOLDER or a path to its SKILL.md, and `skill_path.name` on the latter
    # names every run dir "SKILL".  `skill_dir` is the already-resolved
    # folder, so both invocation styles yield the same, useful name.
    run_dir = graded_run_dir(traffic_dir, skill_dir.name)
    # plan 10: build the isolated COPILOT_HOME + auth symlink ONCE per run
    # (never per case), then forward it into the per-case SkillSpec so every
    # graded child's session pollution lands under run_dir/.copilot instead of
    # ~/.copilot.  None (opt-out / no auth) leaves behaviour exactly as before.
    child_env = child_home(run_dir)
    # M3.11: route an L-SERVER model by folding the provider vars into the
    # CHILD env only.  A GHCP model (or no L-server) leaves this untouched.
    child_env, provider = with_lserver_env(child_env, model)
    if provider == "lserver":
        print(f"provider: lserver ({child_env['COPILOT_PROVIDER_BASE_URL']}) "
              f"model={model}  [free: premiumRequests=0]",
              file=sys.stderr, flush=True)
    if skill_spec is not None and child_env is not None:
        skill_spec = skill_spec._replace(child_env=child_env)
    # Keep the report with the legs it grades unless the caller asked
    # for a specific path.  A default report path is shared by every run,
    # so the previous run's verdicts were overwritten by the next one.
    if report_path == DEFAULT_REPORT:
        report_path = run_dir / "report.json"
    print(f"run dir: {run_dir}  (jobs={max(1, jobs)})", flush=True)
    report = asyncio.run(
        run_cases(
            None, agent, request, system_prompt,
            cases_path, report_path, run_dir, live, None, limit,
            skill_spec, jobs, quiet,
        )
    )
    summary = report["summary"]
    print(json.dumps(summary, indent=2, sort_keys=True))
    print(f"report: {report_path}")
    return 0 if summary["failed"] == 0 else 1


def run_one_utterance(
    skill_dir: Path,
    corpus_path: Path | None,
    utterance: str,
    request_path: Path,
    traffic_dir: Path,
    model: str | None = None,
) -> int:
    """`run <skill> "<query>"` — one turn, skill loaded, answer to stdout.

    The ergonomic front door.  It is NOT graded and prints no verdict, on
    purpose: this is for looking at what the skill actually does, and a
    single case is far too small to carry a pass rate.  Use `bench` for a
    number.
    """
    request, system_prompt, _ = load_simulation(
        skill_dir, request_path, load_skill=True
    )
    jail = build_skill_jail(skill_dir, corpus_path)
    print(f"jail: {jail} (skill {skill_dir.name})", file=sys.stderr, flush=True)
    # plan 10: isolate this single turn's `copilot -p` child too, so an
    # ad-hoc `ssg run` never buries the dev session in ~/.copilot either.
    child_env = child_home(graded_run_dir(traffic_dir, skill_dir.name))
    child_env, provider = with_lserver_env(child_env, model)  # M3.11
    if provider == "lserver":
        print(f"provider: lserver model={model}", file=sys.stderr, flush=True)
    sampled = sample_via_skill(
        jail, skill_dir.name, system_prompt, utterance, model,
        child_env=child_env,
    )
    strays = stray_jail_files(jail, skill_dir.name)
    if strays:
        # The child wrote files instead of (or as well as) answering.  Loud,
        # because this silently zeroes a grade -- see `stray_jail_files`.
        print(
            f"⚠️  child wrote {len(strays)} file(s) into the jail: "
            f"{', '.join(strays[:5])}",
            file=sys.stderr,
        )
    log_traffic_pair(
        traffic_dir,
        system=system_prompt,
        query=utterance,
        tools=[],
        sampled=sampled,
        elapsed_ms=0,
        leg="answer",
    )
    digest = _stream_digest(sampled.stream)
    print(
        f"model: {sampled.model}  skills: {digest.get('skillsLoaded')}",
        file=sys.stderr,
    )
    # ALWAYS show the REQUEST verbatim next to the RESPONSE.  The SOURCE/TERM
    # echo ellipsises the query to 48 chars, so a real utterance was unreadable
    # and the traffic-log JSON was the only other copy -- you had to open a file
    # to see what was actually asked.  The request goes to STDERR, beside the
    # other run metadata (jail/model/skills), so STDOUT stays exactly the answer
    # and `run ... > out.md` keeps working; in a terminal both are interleaved,
    # which is the transcript the reader wants.  The system prompt is reported
    # by SIZE, not dumped: it is ~58 KB of skill text and would bury the turn.
    print(
        f"=== REQUEST ({len(utterance)} chars"
        f" · system prompt {len(system_prompt)} chars) ===\n"
        f"{utterance}\n"
        f"=== RESPONSE ({len(sampled.text)} chars) ===",
        file=sys.stderr, flush=True,
    )
    print(sampled.text)
    return 0


_RANGE_OR_COUNT = re.compile(r"\d+(\.\.\d+)?$")


def _is_existing_file(token: str) -> bool:
    """`is_file()` for an UNTRUSTED token that may be a whole sentence.

    Shape-dispatch asks "is this argument a file?" of a string that is usually
    a QUERY.  `Path(sentence).is_file()` raises OSError(36) "File name too
    long" past NAME_MAX (255 bytes), so an ordinary long question crashed the
    front door instead of being answered.  ENAMETOOLONG is not an error here:
    a name that cannot exist is simply not a file.  Same reasoning as
    `_skill_dir_for` -- these are the two untrusted-token probes.
    """
    try:
        return Path(token).is_file()
    except OSError:
        return False


def infer_verb(extra: str | None) -> str:
    """M3.3(0) SHAPE-DISPATCH: the argument shape picks the verb.

    One direct expression (kiss): a batch shape -> `bench`, anything else ->
    `run`.  "Batch" is a cases FILE that exists, a RANGE (`1..10`), or a bare
    COUNT (`10`).  A lone sentence -- even one that *looks* like a filename --
    is a single query unless that file actually exists on disk, so a real
    utterance is never mistaken for an eval-set.
    """
    if not extra:
        return "run"
    if _is_existing_file(extra):
        return "bench"
    if _RANGE_OR_COUNT.match(extra):
        return "bench"
    return "run"


def _skill_dir_for(name: str) -> Path | None:
    """Resolve a skill NAME/path to a dir, or None if it is not a skill.

    Non-raising sibling of `resolve_named_skill`, so shape-dispatch can ask
    "is this token a skill?" without turning a plain query into a hard exit.

    NON-RAISING IS THE WHOLE CONTRACT, and the token here is UNTRUSTED: on the
    ambiguous path it is a user QUERY, not a name.  A sentence longer than
    NAME_MAX made `is_file()` raise OSError(36) "File name too long" -- a
    crash on a perfectly ordinary long question.  Anything that cannot be a
    path simply is not a skill, so every OSError answers None.
    """
    try:
        return _skill_dir_probe(name)
    except OSError:
        return None


def _skill_dir_probe(name: str) -> Path | None:
    direct = Path(name)
    if (direct / "SKILL.md").is_file():
        return direct.resolve()
    for base in (repo_root() / "skills", repo_root() / ".github" / "skills"):
        if ((base / name) / "SKILL.md").is_file():
            return (base / name).resolve()
    return None


def _ellipsis(text: str, limit: int) -> str:
    """Keep the echo one line per slot; a 400-char query must not wrap it."""
    flat = " ".join(text.split())
    return flat if len(flat) <= limit else flat[: limit - 1] + "…"


def echo_plan(slots: dict[str, str], inferred: list[str], quiet: bool) -> None:
    """M3.3(d) SHOW, don't ASK: print the resolved parse, then proceed.

    Modelled on `prg`'s SOURCE/TERM/TASK front door -- the same three slots,
    so a reader who knows one front door knows this one.  It is TRANSPARENCY,
    NOT AN APPROVAL STEP: this never calls ask_user and never blocks, because
    a graded run must stay headless (a prompt would deadlock every scripted
    and background caller).

    Two deliberate rules:
      - STDERR, never stdout.  stdout is the answer / report.json, so
        `ssg ... > out.json` must not gain table bytes.  This is the same
        seam (f) uses.
      - Only when something was INFERRED.  A fully-explicit invocation has
        nothing to disclose, and echoing it would train the reader to ignore
        the table -- which would then hide the one case that mattered.

    kiss: table-only.  The `--json` Utterance form is DEFERRED (no consumer
    parses this yet); add it when a caller actually reads it, reusing prg's
    schema rather than forking a second one.
    """
    if quiet or not inferred:
        return
    width = max(len(value) for value in slots.values())
    print(f"  | slot   | {'value'.ljust(width)} |", file=sys.stderr)
    print(f"  |--------|{'-' * (width + 2)}|", file=sys.stderr)
    for name in ("SOURCE", "TERM", "TASK"):
        print(f"  | {name:<6} | {slots[name].ljust(width)} |", file=sys.stderr)
    print(f"  (inferred: {', '.join(inferred)}; --quiet to hide)",
          file=sys.stderr)


# M3.3(f) STAGE VOCABULARY.  Grounded in the events a real run actually
# emits -- measured by counting types across a recorded 10-case run dir
# (`jq -r .type run_*/*.stream.jsonl | sort | uniq -c`), not guessed:
#   assistant.tool_call_delta 1021 | assistant.message_delta 735
#   assistant.message 41 | assistant.reasoning 40 | tool.execution_start 30
#   session.skills_loaded 10 | result 10 | ...
# Ordered by lifecycle so a later event always wins the label.
_STAGE_ORDER = ("queued", "skill-load", "think", "tool", "search-hit",
                "answer", "grade", "done")


def _stage_for_event(event: dict[str, Any]) -> str | None:
    """Map ONE typed CLI event to a progress stage, or None to ignore it.

    Deliberately partial: the vast majority of events are `*_delta` spam
    that would make the line flicker without telling a reader anything.
    """
    etype = event.get("type")
    if etype == "session.skills_loaded":
        return "skill-load"
    if etype == "assistant.reasoning":
        return "think"
    if etype == "tool.execution_start":
        # `search-hit` only for a REAL retrieval.  Measured payload shape:
        # data.toolName is one of bash/skill/view, and the search script
        # shows up as a bash command containing `search.sh`.
        data = event.get("data") or {}
        argv = data.get("arguments") or {}
        command = argv.get("command") if isinstance(argv, dict) else ""
        if isinstance(command, str) and "search" in command:
            return "search-hit"
        return "tool"
    if etype == "assistant.message":
        return "answer"
    if etype == "result":
        return "done"
    return None


class ProgressLine:
    """M3.3(f) ONE self-updating `k/N` stderr line over the parallel cases.

    SCOPED TO THE MINIMAL FORM on purpose.  The aborted M3.2 TUI is the
    ceiling, not the target: no rich, no curses, no per-case pane, no second
    event source.  One line, rewritten with `\\r` at a TTY.

    RENDERER ONLY -- it observes the same events the grader already consumes
    and writes to stderr.  It cannot change a verdict, the case ordering, or
    report.json.  Every public method is therefore exception-swallowing at
    the call site (see `sample_via_skill`'s `on_event`).

    Degradation is explicit, because this must work in three places:
      - TTY            -> one `\\r`-rewritten line with in-flight tags.
      - NOT a TTY      -> plain appended `k/N done` lines, NO escape codes
                          (a piped or redirected log stays greppable).
      - --quiet / bg   -> silent.  (e)'s background run has no TTY, so it
                          lands on the plain-line path automatically.
    """

    def __init__(self, total: int, jobs: int, quiet: bool,
                 stream: Any = None, publish: bool = False,
                 label: str = "bench", skill_dir: str | None = None,
                 jail: str | None = None, model: str | None = None) -> None:
        self.total = total
        self.jobs = max(1, jobs)
        self.stream = stream if stream is not None else sys.stderr
        self.quiet = quiet or total <= 0
        self.tty = bool(getattr(self.stream, "isatty", lambda: False)())
        # Static run identity published for the status line (M4): the
        # generated-skill dir, the throwaway jail, and the model under test.
        self.skill_dir = skill_dir
        self.jail = jail
        self.model = model
        self.done = 0
        self.active: dict[int, tuple[str, str]] = {}
        self._lock = threading.Lock()
        self._width = 0
        # PUBLISH is INDEPENDENT of quiet/tty: the whole reason to publish is
        # to reach the status line when stderr can't show the bar (agent, pipe,
        # --quiet).  Only the zero-cost demo leaves it off.
        self.publish = publish
        self.label = label
        if self.publish:
            self._publish(active=True)

    def start_case(self, index: int, query: str) -> None:
        with self._lock:
            self.active[index] = (_ellipsis_words(query, 3), "queued")
        self._draw()
        self._publish(active=True)

    def stage(self, index: int, stage: str) -> None:
        with self._lock:
            if index not in self.active:
                return
            label, current = self.active[index]
            # Never go backwards: a late `reasoning` after a search would
            # otherwise make the line look like it regressed.
            if stage not in _STAGE_ORDER or current not in _STAGE_ORDER:
                return
            if _STAGE_ORDER.index(stage) < _STAGE_ORDER.index(current):
                return
            self.active[index] = (label, stage)
        self._draw()
        self._publish(active=True)

    def finish_case(self, index: int) -> None:
        with self._lock:
            self.active.pop(index, None)
            self.done += 1
        self._draw(final_line=not self.tty)
        self._publish(active=self.done < self.total)

    def close(self) -> None:
        # Mark the published run finished so the status line stops showing it,
        # even when there is no TTY line to wipe.
        self._publish(active=False)
        if self.quiet or not self.tty:
            return
        self._write("\r" + " " * self._width + "\r")

    def _publish(self, active: bool) -> None:
        """Atomically publish k/N + in-flight tags for the status line poller.

        Best-effort and exception-swallowing -- a renderer must never break a
        run.  Writes to a temp file then renames (readers never see torn JSON).
        `active=False` records a terminal snapshot the reader treats as stale.
        """
        if not self.publish:
            return
        try:
            with self._lock:
                # The status line renders only the first in-flight tag; cap the
                # published list small so a high --jobs fan-out can't bloat the
                # file (keep a few for a future richer reader).
                tags = [
                    {"case": idx, "stage": stage, "query": label}
                    for idx, (label, stage) in sorted(self.active.items())
                ][:3]
                done, total = self.done, self.total
            payload = {
                "label": self.label,
                "pid": os.getpid(),
                "ts": time.time(),
                "active": active,
                "done": done,
                "total": total,
                "jobs": self.jobs,
                "skill_dir": self.skill_dir,
                "jail": self.jail,
                "model": self.model,
                "tags": tags,
            }
            tmp = SSG_PROGRESS_FILE.with_suffix(
                f".{os.getpid()}.tmp"
            )
            tmp.write_text(json.dumps(payload), encoding="utf-8")
            os.replace(tmp, SSG_PROGRESS_FILE)
        except Exception:  # noqa: BLE001 -- publishing must never break a run
            pass

    def _draw(self, final_line: bool = False) -> None:
        if self.quiet:
            return
        with self._lock:
            head = f"{self.done}/{self.total}"
            if not self.tty:
                if final_line:
                    self._write(f"{head} done\n")
                return
            # Bounded width: at most `jobs` tags, ~3 words each, never wrap.
            tags = [
                f"#{idx} \"{label}\" {stage}"
                for idx, (label, stage) in sorted(self.active.items())
            ][: self.jobs]
            line = f"{head} │ " + " │ ".join(tags) if tags else head
            pad = max(0, self._width - len(line))
            self._width = len(line)
            self._write("\r" + line + " " * pad)

    def _write(self, text: str) -> None:
        try:
            self.stream.write(text)
            self.stream.flush()
        except Exception:  # noqa: BLE001 -- a renderer must never break a run
            pass


def _ellipsis_words(text: str, words: int) -> str:
    """First few words of a query, so parallel cases are tellable apart."""
    parts = " ".join(text.split()).split(" ")
    head = " ".join(parts[:words])
    return head + "…" if len(parts) > words else head


def demo_progress(cases: int = 8, jobs: int = 4, quiet: bool = False) -> int:
    """`ssg demo` -- eyeball the M3.3(f) progress line with ZERO credits.

    Drives the REAL `ProgressLine` (no fork of the renderer) with SIMULATED
    stage events on a small `jobs`-wide sweep, so a user can see the live
    `\\r` bar move IN THEIR OWN PTY without spending a single AIU or touching
    a model, skill, or corpus.  If stderr is not a TTY (piped, or the agent's
    tool subprocess) it lands on the same plain `k/N done` fallback a real
    bench would -- the demo tells the truth about the terminal it runs in.
    """
    line = ProgressLine(cases, jobs, quiet, sys.stderr)
    if not line.quiet and not line.tty:
        # Be honest: this is exactly why a user "never saw the bar".
        print("ssg demo: stderr is not a TTY here, so the live bar cannot "
              "draw -- you get the plain-line fallback.  Run this in your "
              "own terminal to see the animated bar.", file=sys.stderr)
    sample_queries = [
        "sum revenue by region", "add up skill totals",
        "filter overdue invoices", "revenue with tax applied",
        "count active accounts", "average deal size",
        "expand account class range", "pivot sales by quarter",
        "rank customers by spend", "forecast next quarter",
    ]
    # Only the "middle" stages animate; queued is the start, done retires it.
    walk = [s for s in _STAGE_ORDER if s not in ("queued", "done")]
    active: list[list[int]] = []      # [case_index, stage_cursor]
    pending = list(range(1, cases + 1))
    done = 0
    step = 0
    while done < cases:
        while len(active) < jobs and pending:
            i = pending.pop(0)
            active.append([i, -1])
            line.start_case(i, sample_queries[(i - 1) % len(sample_queries)])
            time.sleep(0.15)
        if not active:
            break
        cur = active[step % len(active)]
        cur[1] += 1
        if cur[1] >= len(walk):
            line.finish_case(cur[0])
            active.remove(cur)
            done += 1
        else:
            line.stage(cur[0], walk[cur[1]])
        step += 1
        time.sleep(0.18)
    line.close()
    if not line.quiet and line.tty:
        sys.stderr.write("\n")
        sys.stderr.flush()
    return 0


def _case_count(cases_path: Path) -> int:
    """How many cases a bench WOULD run -- cheap, no parsing.

    Mirrors `load_cases`'s file model exactly (one JSON file = one case,
    a dir globs *.json); it must not disagree with the runner, or the
    background threshold fires on a number nobody recognises.  Returns 0
    when the count is unknowable, so the advisory simply stays quiet.
    """
    try:
        if cases_path.is_dir():
            return len(list(cases_path.glob("*.json")))
        return 1 if cases_path.is_file() else 0
    except OSError:
        return 0


def digest_run(run_dir: Path) -> int:
    """M3.3(e) the COMPLETION DIGEST for a background bench.

    (e) splits cleanly in two, and only this half belongs in server.py:
      - DISPATCH is the agent's `task` tool (mode=background).  Per the KISS
        audit: no job queue, no status file -- the subagent handle and its
        completion notification already carry that state, and server.py
        cannot call an agent tool anyway.
      - REPORTING is this function: given the run dir a bg bench produced,
        render the digest.  Being a plain verb is what makes (e) TESTABLE at
        all -- the `:test_tool:` demands proof the digest is GROUNDED (mutate
        report.json, the number must move), which is only checkable if the
        digest is a command that reads the file rather than prose the agent
        writes from memory.

    Deliberately NOT a re-grader: it reads the verdicts that exist.  Any
    number it prints must be traceable to a byte in report.json.
    """
    report_path = run_dir / "report.json"
    if not report_path.is_file():
        # A bg run that died before writing verdicts must NOT read as an
        # empty green digest -- say the run produced nothing and exit RED.
        print(f"no report.json in {run_dir} -- the run produced no "
              f"verdicts (crashed, cancelled, or still in flight)",
              file=sys.stderr)
        return 1
    try:
        report = json.loads(report_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        print(f"unreadable report {report_path}: {exc}", file=sys.stderr)
        return 1
    summary = report.get("summary") or {}
    cases = report.get("cases") or []
    passed = int(summary.get("passed", 0))
    total = int(summary.get("total", len(cases)))
    failed = int(summary.get("failed", max(0, total - passed)))
    models = [str(m) for m in (summary.get("models") or [])]
    rate = f"{passed / total:.0%}" if total else "n/a"

    print(f"BENCH FOLDER: {run_dir}")
    print(f"GRADE: {passed}/{total} pass ({rate})"
          + (f" · model={models[0]}" if len(models) == 1 else ""))
    # kiss: no 1-row table for the common single-model run -- split ONLY
    # when more than one model actually answered.
    if len(models) > 1:
        by_model: dict[str, list[int]] = {}
        for case in cases:
            slot = by_model.setdefault(str(case.get("model")), [0, 0])
            slot[1] += 1
            if case.get("verdict") == "PASS":
                slot[0] += 1
        for name in sorted(by_model):
            hit, seen = by_model[name]
            print(f"  {name}: {hit}/{seen}")
    print(f"LOGS: prg-log.sh --corpus {run_dir} latest   "
          f"(also: count-by-model, tool-calls, pair <id>)")

    # THE CANCEL GUARD, at the reporting layer.  A leg that was auto-declined
    # is recorded as an error verdict by the M3.1 guard; a digest that
    # averaged it away would report a confident green for a run in which
    # NOBODY WAS ASKED.  Surface it as RED and name it.
    cancelled = [
        c for c in cases
        if "auto-declined" in str(c.get("why", ""))
        or "cancelled" in str(c.get("why", "")).lower()
    ]
    errored = [c for c in cases if c.get("error")]
    # THE VALIDITY GATE.  Stability and validity are different properties.
    # A too-wide run does not fail: the CLI warns on stderr, silently drops
    # to the host default model, and every leg returns error:false / rc=0.
    # The ONLY witness is summary.model == "mixed" (see MODEL_WIDTH above).
    # So an all-PASS mixed report is not a green run, it is a run that
    # MEASURED NOTHING COMPARABLE -- two models answering one bench cannot
    # be averaged into one score.  Gate on the semantic invariant, never on
    # error:true, which is exactly the signal this failure mode does not
    # emit.  Observed live: 2 of 81 completed runs, one at width 9, BELOW
    # the profiled ceiling -- true clean rate 93.8%, not 96.3%.
    mixed = str(summary.get("model", "")) == "mixed" or len(models) > 1
    lines: list[str] = []
    if mixed:
        lines.append(f"RED: {len(models)} models answered one bench "
                     f"({', '.join(models)}) -- silent reroute; this run is "
                     f"NOT a valid measurement, re-run at a narrower width.")
    if cancelled:
        lines.append(f"RED: {len(cancelled)} leg(s) hit the CANCEL envelope "
                     f"-- no model ran; this is not a score.")
    if errored:
        first = str(errored[0].get("why", ""))[:120]
        lines.append(f"{len(errored)} case(s) errored, e.g. {first}")
    if failed and not errored:
        names = ", ".join(str(c.get("id")) for c in cases
                          if c.get("verdict") != "PASS")[:120]
        lines.append(f"{failed} failed: {names}")
    if not lines:
        lines.append("all cases passed.")
    print("SUMMARY: " + lines[0])
    for extra in lines[1:3]:  # <=3 lines total
        print("         " + extra)
    return 1 if (mixed or cancelled or failed) else 0


def _resolve_jail(run_dir: Path) -> tuple[Path | None, bool]:
    """Recover the jail a run used, and say whether it still EXISTS.

    ⚠️ report.json carries NO jail pointer (measured 2026-08-16), so the only
    record is the absolute paths baked into the traffic's tool arguments.
    ⚠️ Jails are EPHEMERAL -- 5 survived for 22 runs; the reference 4/7 run's
    seven jails are ALL gone.  So `debug` must resolve it, SAY it is gone, and
    fall back.  Silently analysing the live skill while claiming to analyse the
    jail is exactly the "never accept a component's report about itself"
    defect the postmortem names.
    """
    pattern = re.compile(r"/workspace/ssg-sim/jails/[A-Za-z0-9_.-]+")
    for stream in sorted(run_dir.glob("*.stream.jsonl")):
        try:
            text = stream.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if match := pattern.search(text):
            jail = Path(match.group(0))
            return jail, jail.is_dir()
    return None, False


def _leg_tool_use(run_dir: Path) -> tuple[dict[str, int], int, int]:
    """Per-run tool histogram + how many legs used the skill's OWN retrieval.

    ⭐ THE PROBE PATH IS A MEASURED TRAP.  Tool names live at
    `.data.toolName`; the obvious `.data.name` returns nothing for every leg
    and reads as "the model never called a tool".  Likewise a naive
    `grep -l search` over the stream matches the SKILL.md text that the jail
    copy contains, so it reports 7/7 legs using retrieval when the true count
    is 1/7 -- the grep must be scoped to the COMMAND of a bash tool call.
    """
    tools: dict[str, int] = {}
    legs = 0
    retrieval_legs = 0
    for stream in sorted(run_dir.glob("*.stream.jsonl")):
        legs += 1
        used_retrieval = False
        try:
            lines = stream.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        for line in lines:
            try:
                event = json.loads(line)
            except (json.JSONDecodeError, ValueError):
                continue
            if event.get("type") != "tool.execution_start":
                continue
            data = event.get("data") or {}
            name = str(data.get("toolName") or "?")
            tools[name] = tools.get(name, 0) + 1
            command = str((data.get("arguments") or {}).get("command") or "")
            if "search.sh" in command or "search.py" in command:
                used_retrieval = True
        if used_retrieval:
            retrieval_legs += 1
    return tools, legs, retrieval_legs


def debug_run(run_dir: Path) -> int:
    """M3.9 `ssg debug <run_dir>` -- the loop's LAST step.

    digest says THAT n of m failed; this says WHY, over the four corpora:
      (a) the traffic log      (b) the jailed skill + corpus
      (c) the generating plan  (d) the per-run session folder

    Scope is deliberately NARROW (kiss, recorded in the plan item): digest_run
    already prints the grade, splits by model, counts errored legs and carries
    the CANCEL guard, so this CALLS it rather than reprinting it.  What it adds
    is only what digest cannot give: path resolution with FOUND/GONE marks,
    failures grouped BY CAUSE, and the corpus cross-check that separates a
    RETRIEVAL miss from a COVERAGE gap.  It EXPLAINS; it never applies a fix.
    """
    if not run_dir.is_dir():
        print(f"no such run dir: {run_dir}", file=sys.stderr)
        return 2
    # digest owns the grade AND the "no verdicts" RED -- reuse both.  An
    # absent report is never a green report.
    rc = digest_run(run_dir)
    report_path = run_dir / "report.json"
    if not report_path.is_file():
        return rc if rc else 1
    try:
        report = json.loads(report_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        print(f"unreadable report {report_path}: {exc}", file=sys.stderr)
        return 1
    cases = report.get("cases") or []
    summary = report.get("summary") or {}
    skill = str(summary.get("skillLoaded") or "")

    # ---- THE FAIL SPLIT.  Mandatory, and the one thing that decides whether
    # the measurement is even VALID: _grade_one_case catches every exception
    # into verdict:FAIL + error:true, so infra and content failures are
    # indistinguishable by verdict alone.
    fails = [c for c in cases if c.get("verdict") != "PASS"]
    infra = [c for c in fails if c.get("error")]
    content = [c for c in fails if not c.get("error")]
    print()
    print(f"FAIL SPLIT: {len(infra)} infra (error:true) · "
          f"{len(content)} content -- infra failures measure the HARNESS, "
          f"not the skill")

    # ---- GROUP BY CAUSE.  digest lists ids, which reads as N unrelated
    # defects when it is usually one systemic cause.
    if fails:
        buckets: dict[str, list[str]] = {}
        for case in fails:
            why = str(case.get("why") or "?")
            # Collapse the vendor-specific noun so one CAUSE is one bucket.
            key = re.sub(r"'[^']*'", "'<FN>'", why)[:80]
            buckets.setdefault(key, []).append(str(case.get("id")))
        print("FAILURES BY CAUSE:")
        for why in sorted(buckets, key=lambda k: -len(buckets[k])):
            ids = ", ".join(buckets[why])
            print(f"  [{len(buckets[why])}] {why}")
            print(f"      {ids}")

    # ---- THE FOUR CORPORA, each marked FOUND or GONE.
    root = repo_root()
    jail, jail_alive = _resolve_jail(run_dir)
    skill_dir = root / "skills" / skill if skill else None
    plan = None
    if skill:
        stem = skill[:-3] if skill.endswith("-dc") else skill
        plan = next(
            (p for p in sorted((root / ".github" / "REPL").glob("*.org.txt"))
             if stem in p.name),
            None,
        )
    session = run_dir / ".copilot"
    print("INPUTS:")
    print(f"  (a) traffic     FOUND  {run_dir} "
          f"({len(list(run_dir.glob('*.stream.jsonl')))} legs)")
    if jail is None:
        print("  (b) jail        UNKNOWN  no jail path in the traffic")
    elif jail_alive:
        print(f"  (b) jail        FOUND  {jail}")
    else:
        # Jails are reaped; say so rather than analysing a different artifact.
        print(f"  (b) jail        GONE   {jail}")
        if skill_dir and skill_dir.is_dir():
            print(f"      fallback -> {skill_dir} (the LIVE skill, which may "
                  f"have changed since the run)")
    print(f"  (c) plan        {'FOUND  ' + str(plan) if plan else 'GONE   no plan matches ' + (skill or '?')}")
    print(f"  (d) session     {'FOUND  ' + str(session) if session.is_dir() else 'GONE   (runs before 0d79430 have none)'}")

    # ---- WHAT NOTHING ELSE DOES: did the model use the skill's own
    # retrieval, and is a missing function actually IN the corpus?
    tools, legs, retrieval_legs = _leg_tool_use(run_dir)
    if legs:
        histogram = ", ".join(f"{n}x {t}" for t, n in
                              sorted(tools.items(), key=lambda kv: -kv[1]))
        print(f"TOOL USE: {histogram or 'none'}")
        print(f"  skill retrieval (scripts/search.sh|search.py) used by "
              f"{retrieval_legs}/{legs} legs")
        if retrieval_legs < legs:
            print(f"  ^ {legs - retrieval_legs} leg(s) brute-forced with raw "
                  f"grep/view instead.  A skill whose retrieval is bypassed "
                  f"is being graded on the model's grep, not on the skill.")

    # ---- RETRIEVAL vs COVERAGE.  The verdict alone cannot tell them apart,
    # and they need opposite fixes: fix the prose/index vs crawl more pages.
    missing = [
        (str(c.get("id")), m.group(1))
        for c in content
        if (m := re.search(r"function '([^']+)'", str(c.get("why") or "")))
    ]
    if missing:
        # R-CORPUS: the corpus lives OUTSIDE the checkout at
        # /workspace/crawler/<vendor>/, and an in-skill copy (doc/) is the
        # exception, not the rule.  Omitting the crawler root made this check
        # -- the single most valuable thing this verb does -- silently degrade
        # to "corpus not available" on the reference run (observed 2026-08-16).
        # Order: the run's own jail first (what the model ACTUALLY saw), then
        # the installed-layout copy, then the crawler master.
        vendor = skill[:-3] if skill.endswith("-dc") else skill
        corpus_root = None
        for cand in ((jail / ".github" / "skills" / skill / "corpus")
                     if (jail and jail_alive and skill) else None,
                     skill_dir / "corpus" if skill_dir else None,
                     skill_dir / "doc" if skill_dir else None,
                     Path("/workspace/crawler") / vendor if vendor else None):
            if cand and cand.is_dir():
                corpus_root = cand
                break
        print("EXPECTED-FUNCTION CHECK (retrieval vs coverage):")
        for case_id, fn in missing:
            if corpus_root is None:
                print(f"  {case_id}: {fn} -- corpus not available to check")
                continue
            hits = subprocess.run(  # noqa: S603 - fixed argv, literal pattern
                ["rg", "-l", "-i", "--fixed-strings", fn, str(corpus_root)],
                capture_output=True, text=True,
            )
            files = [ln for ln in hits.stdout.splitlines() if ln.strip()]
            if files:
                print(f"  {case_id}: {fn} IS documented ({len(files)} page(s))"
                      f" -> RETRIEVAL defect, not a coverage gap")
            else:
                print(f"  {case_id}: {fn} NOT in the corpus -> COVERAGE gap; "
                      f"the crawl, not the skill prose")

    print("DIVE NEXT:")
    print(f"  prg-log.sh --corpus {run_dir} latest")
    if plan:
        print(f"  the generating plan: {plan}")
    return rc


# M3.8 -- `create` is a DISPATCHER, not a generator.  See the plan item in
# .github/REPL/02.harness_simulator.org.txt.  Authoring the plan is LAYER 1
# (understanding) and stays with the agent; this does only the model-free
# half: gate the env, validate the yaml, derive the next plan number, then
# point at kickstart and EXIT.  It never writes the .org.txt.
_SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_PLAN_NN_RE = re.compile(r"^(\d+)\.")


def _scan_creation_yaml(text: str) -> tuple[str | None, list[str]]:
    """Pull `name` and `docs` out of a creation_config yaml WITHOUT PyYAML.

    ⚠️ NO YAML DEPENDENCY ON PURPOSE.  The venv has no `yaml` module (checked
    2026-08-16), and adding one to read a 3-key file that this repo authors
    itself would be a dependency bought for a scan.  These files are
    machine-shaped by convention: `name: <slug>` and a `docs:` list of `- url`
    lines.  We read exactly those two keys and ignore everything else.

    This is deliberately a SCANNER, not a parser: it does not validate yaml
    and must never be mistaken for doing so.  Its only job is to catch the two
    mistakes kickstart says are expensive -- a bad slug and an empty docs list
    -- before a crawl runs.  Anything subtler is /crawl_plan's problem.
    """
    name: str | None = None
    docs: list[str] = []
    in_docs = False
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].rstrip()  # strip comments; these files use them heavily
        if not line.strip():
            continue
        if not line.startswith((" ", "\t", "-")):
            in_docs = False  # any new top-level key ends the docs block
        stripped = line.strip()
        if stripped.startswith("name:"):
            name = stripped[len("name:"):].strip().strip("'\"") or None
            continue
        if stripped.startswith("docs:"):
            in_docs = True
            inline = stripped[len("docs:"):].strip()
            if inline.startswith("["):  # docs: [a, b] flow form
                docs.extend(
                    part.strip().strip("'\"")
                    for part in inline[1:].rstrip("]").split(",")
                    if part.strip()
                )
                in_docs = False
            continue
        if in_docs and stripped.startswith("-"):
            item = stripped[1:].strip().strip("'\"")
            if item:
                docs.append(item)
    return name, docs


def next_plan_number(repl_dir: Path) -> int:
    """The lowest free NN for a new `.github/REPL/NN.<slug>.org.txt`.

    max+1, not count+1: plans are never renumbered and a gap must not cause a
    collision with an existing file.
    """
    used = [
        int(m.group(1))
        for path in repl_dir.glob("*.org.txt")
        if (m := _PLAN_NN_RE.match(path.name))
    ]
    return (max(used) + 1) if used else 0


def create_from_yaml(yaml_path: Path) -> int:
    """M3.8 `ssg create <yaml>` -- the loop's FIRST step, model-free half."""
    root = repo_root()
    if not yaml_path.is_file():
        print(f"no such creation config: {yaml_path}", file=sys.stderr)
        return 2

    # 1. THE ENV GATE -- kickstart's own first instruction, and the whole
    #    reason this verb earns its existence: the gate currently depends on
    #    the agent REMEMBERING to run it, and kickstart says every one of its
    #    four failures is silent and surfaces later wearing a different mask.
    #    rc is the verdict (a WARN alone is not a failure), per kickstart.
    env_check = root / "scripts" / "env_check.sh"
    if env_check.is_file():
        try:
            proc = subprocess.run(  # noqa: S603 - repo-local script, fixed argv
                ["bash", str(env_check)], cwd=str(root), text=True,
                capture_output=True,
            )
        except OSError as exc:
            # A broken PATH means we cannot even ASK whether the env is sane.
            # That is a FAILED gate, not an excuse to continue -- but it must
            # read as a verdict, not as a traceback (observed: PATH=/nonexistent
            # raised FileNotFoundError('bash') straight through, 2026-08-16).
            print(f"ENV GATE COULD NOT RUN: {exc}.  The environment cannot be "
                  f"verified, so kickstart's STOP applies.", file=sys.stderr)
            return 1
        if proc.returncode != 0:
            sys.stdout.write(proc.stdout)
            sys.stderr.write(proc.stderr)
            print(
                "ENV GATE FAILED -- kickstart says STOP here: do not read the "
                "yaml, do not author a plan, do not work around it.  Repairable "
                "items: bash scripts/env_check.sh --fix",
                file=sys.stderr,
            )
            return proc.returncode
        # flush=True is NOT decoration.  The next thing this function may do is
        # write a FAIL to stderr, and unflushed stdout lets the two buffers
        # interleave so the verdict lands after the error -- a report that
        # reads as if the env check never ran.  env_check.sh documents this
        # exact trap in its own `say()` comment; observed here 2026-08-16.
        print("ENV: PASS (scripts/env_check.sh)", flush=True)
    else:
        print(f"ENV: SKIPPED -- {env_check} not found", file=sys.stderr)

    # 2. VALIDATE THE SLUG EARLY.  assert-skill-shape.js checks the derived
    #    <name>-dc against this same regex, but not until the skill phase --
    #    "one full crawl after the typo" (kickstart).  Milliseconds here.
    try:
        text = yaml_path.read_text(encoding="utf-8")
    except OSError as exc:
        print(f"unreadable creation config {yaml_path}: {exc}", file=sys.stderr)
        return 2
    name, docs = _scan_creation_yaml(text)
    if not name:
        print(f"{yaml_path}: no `name:` key -- it is the one required field",
              file=sys.stderr)
        return 2
    if not _SLUG_RE.match(name):
        print(
            f"{yaml_path}: name '{name}' is not kebab-case "
            f"(/^[a-z0-9]+(?:-[a-z0-9]+)*$/).  It becomes skills/{name}-dc/, "
            f"which assert-skill-shape.js would reject one full crawl later.",
            file=sys.stderr,
        )
        return 2
    if not docs:
        print(f"{yaml_path}: `docs:` is empty -- the crawl has no entry point",
              file=sys.stderr)
        return 2

    # 3. DERIVE the next plan number so two vendors cannot collide on it.
    repl = root / ".github" / "REPL"
    plan_path = repl / f"{next_plan_number(repl):02d}.{name}.org.txt"

    print(f"CONFIG: {yaml_path}")
    print(f"  name: {name}   ->  skills/{name}-dc/, vendors/{name}/, "
          f"/workspace/crawler/{name}/")
    print(f"  docs: {len(docs)} entry point(s): {', '.join(docs[:3])}"
          + (" ..." if len(docs) > 3 else ""))
    print(f"PLAN TO AUTHOR: {plan_path}")
    print(f"NEXT: read {repl / 'kickstart'} and follow it, then /org_plan.")
    print("      This verb does NOT author the plan -- that is Layer 1.")
    return 0


def lserver_base_url() -> tuple[str | None, str]:
    """M3.10(a): resolve the L-server base URL by an ORDERED LADDER.

    Returns (base_url, how) -- `how` names the winning candidate so a
    detected endpoint is never invisible (a wrong one is undebuggable).

    The ladder exists because NO single method is portable.  Measured
    2026-08-19 probing :11434 from two containers:
        default gw 172.17.0.1  unreachable from BOTH (the bridge gateway
                               is NOT the WSL host -- do not infer it
                               from /proc/net/route)
        host.docker.internal   OPEN here, UNREACHABLE from ssgagent
        172.25.159.143         OPEN from both (the WSL host itself)
    """
    # 1. explicit beats detected, always.
    for var in ("SSG_LSERVER_URL", "COPILOT_PROVIDER_BASE_URL"):
        val = os.environ.get(var, "").strip()
        if val:
            return val.rstrip("/"), f"${var}"
    # 2. ~/.ssh/config `Host host` -> Hostname.  VERIFIED present in BOTH
    #    containers, which is what makes it the portable source.
    cfg = Path.home() / ".ssh" / "config"
    try:
        in_host = False
        for raw in cfg.read_text(errors="replace").splitlines():
            line = raw.strip()
            if line.lower().startswith("host "):
                in_host = line.split(None, 1)[1].strip() == "host"
            elif in_host and line.lower().startswith("hostname "):
                ip = line.split(None, 1)[1].strip()
                if ip:
                    return f"http://{ip}:11434/v1", "~/.ssh/config Host host"
    except OSError:
        pass
    # 3. the docker-desktop alias (works here, not on every node).
    return "http://host.docker.internal:11434/v1", "host.docker.internal"


def lserver_models(base: str, timeout: float = 3.0) -> tuple[list[str], str | None]:
    """M3.10(b): GET <base>/v1/models.  Short timeout so a DOWN L-server
    costs nothing.  Returns (ids, error) -- never raises."""
    url = base.rstrip("/")
    if not url.endswith("/v1"):
        url += "/v1"
    url += "/models"
    try:
        import urllib.request

        req = urllib.request.Request(url, headers={"Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as fh:
            payload = json.loads(fh.read().decode("utf-8", "replace"))
    except Exception as exc:  # noqa: BLE001 -- a listing verb never dies
        return [], f"{type(exc).__name__}: {exc}"
    rows = payload.get("data") or []
    return [str(r.get("id")) for r in rows if r.get("id")], None




MODELS_MD = Path(__file__).resolve().parent / "models.md"


def list_models() -> int:
    """M3.10: `ssg models` -- show what you can actually grade on.

    Prints models.md, which IS the table.  Deliberately a dumb renderer:
    the numbers are hand-maintained there, so there is no cache to stale
    and no harvester to go wrong.  Zero credits.

    Still cross-checks the LIVE lserver list against the file, because
    that is the one fact a static table cannot know -- and reports drift
    rather than silently printing yesterday's truth.
    """
    try:
        table = MODELS_MD.read_text()
    except OSError as exc:
        print(f"cannot read {MODELS_MD}: {exc}")
        return 1
    print(table.rstrip())

    # Skip the header and the |---| separator: both are pipe rows too, and
    # counting them as models made the drift check report "model" and
    # "------" as missing.  A cheap filter beats a markdown parser here.
    listed = {
        cell
        for ln in table.splitlines()
        if ln.startswith("|") and ln.count("|") >= 5
        for cell in [ln.split("|")[1].strip()]
        if cell and cell != "model" and not set(cell) <= {"-", ":"}
    }
    base, how = lserver_base_url()
    ids, err = lserver_models(base)
    print()
    print(f"* default: {DEFAULT_MODEL}; --model host-default opts out.")
    print(f"lserver endpoint: {base}   [via {how}]")
    if err:
        # exit 0 anyway: a lister that dies because one provider is down
        # is worse than no lister.
        print(f"lserver UNREACHABLE ({err}) -- ghcp rows above still usable.")
    else:
        print(f"lserver OK: {len(ids)} model(s), premiumRequests=0 (free).")
        missing = sorted(set(ids) - listed)
        gone = sorted(listed - set(ids) - GHCP_MODELS - set(FORBIDDEN_MODELS))
        if missing:
            print(f"DRIFT: live but absent from models.md: {', '.join(missing)}")
        if gone:
            print(f"DRIFT: in models.md but not live: {', '.join(gone)}")
    return 0


def lserver_provider_env(model: str | None) -> dict[str, str] | None:
    """M3.11(a)+(b): the provider vars for an L-SERVER model, or None.

    Returns None for every GHCP model and whenever the L-server is not
    reachable -- so a container WITHOUT an L-server behaves EXACTLY as it
    did before this existed.  That is the acceptance bar, not a nicety.

    Routing is by EXACT model id against the live list.  Never prefix or
    fuzzy match: the two families are disjoint but two pairs sit one
    character apart --
        mai-code-1.1-flash (ghcp)  vs  mai-code-1-flash (lserver)
        gpt-5.6-luna/sol   (ghcp)  vs  gpt-54-mini      (lserver)
    -- so a sloppy match would silently flip PROVIDER, METER and WIDTH.

    No credential is involved.  MEASURED 2026-08-19: the endpoint answers
    POST /v1/chat/completions with a dummy key AND with no key at all, so
    we send a placeholder purely because the CLI wants the var set.
    """
    if not model:
        return None
    if model in GHCP_MODELS:
        return None  # a known GHCP model: never reroute
    base, _how = lserver_base_url()
    ids, err = lserver_models(base)
    if err or model not in ids:
        return None
    return {
        "COPILOT_PROVIDER_TYPE": "openai",
        "COPILOT_PROVIDER_BASE_URL": base,
        # Any non-empty string works (measured); this is NOT a secret and
        # must never be read from, or written to, a credential file.
        "COPILOT_PROVIDER_API_KEY": os.environ.get(
            "COPILOT_PROVIDER_API_KEY", "ssg-lserver-no-auth"
        ),
    }


def with_lserver_env(
    child_env: dict[str, str] | None, model: str | None
) -> tuple[dict[str, str] | None, str]:
    """Fold the L-server provider vars into a run's CHILD env.

    Returns (env, provider) where provider is "lserver" or "ghcp" -- the
    caller records it, because once two providers can answer, a bare model
    name no longer identifies a run (M3.11(d)).

    ⚠️ CHILD-SCOPED ON PURPOSE.  A process-wide binding is the real defect
    behind commit fd16c85: an inherited, invisible provider makes graded
    runs incomparable.  Derived per child from the model the user named,
    it is visible and reproducible.
    """
    extra = lserver_provider_env(model)
    if not extra:
        return child_env, "ghcp"
    base = dict(child_env) if child_env is not None else dict(os.environ)
    base.update(extra)
    return base, "lserver"


def dispatch_verb(args: argparse.Namespace) -> int:
    # M3.3(0)+(a): when the verb is omitted and only ONE bare token was given,
    # it may be a SKILL (`ssg velixo-dc` -> bench latest cases) OR a QUERY
    # (`ssg "what is ..."` -> answer on the latest skill).  Disambiguate by
    # asking whether the token actually names a skill; if not, it is a query
    # and the skill defaults to the latest (M3.3(a)).
    # M3.3(d): record every slot we FILLED IN, so the echo discloses exactly
    # what the user did not say.  An empty list means nothing was inferred and
    # the echo stays silent.
    inferred: list[str] = []
    # M3.3(e): `digest <run_dir>` is a pure REPORTER over an existing run --
    # it grades nothing, so it must route BEFORE skill/corpus resolution
    # (a digest of a finished run must not require the corpus still exist).
    # M3.10 `models`: a zero-credit LISTER.  Routes here, before skill and
    # corpus resolution, for the same reason digest/create/debug do -- it
    # needs no skill, no corpus and no jail.
    if args.verb == "models":
        return list_models()
    if args.verb == "digest":
        if not args.target:
            print("digest needs a run dir: ssg digest <run_dir>",
                  file=sys.stderr)
            return 2
        return digest_run(Path(args.target).resolve())
    # M3.8 `create <yaml>`: routes here for the same reason digest does -- it
    # grades nothing and needs no skill or corpus (the skill does not exist
    # yet; that is the point of the verb).
    if args.verb == "create":
        if not args.target:
            print("create needs a config: ssg create creation_config/<name>.yaml",
                  file=sys.stderr)
            return 2
        return create_from_yaml(Path(args.target).resolve())
    # M3.9 `debug <run_dir>`: a REPORTER over a finished run, like digest.
    if args.verb == "debug":
        target = args.target or latest_graded_run(args.traffic.resolve())
        if not target:
            print("debug needs a run dir: ssg debug <run_dir>", file=sys.stderr)
            return 2
        if not args.target:
            # Resolved, not assumed silently: say WHICH run was picked, since
            # a bare `debug` is ambiguous the moment a second bench finishes.
            print(f"(no run dir given; using latest: {target})", file=sys.stderr)
        return debug_run(Path(target).resolve())
    # `regrade <run_dir>`: re-apply the CURRENT grader to a finished run's
    # STORED answers.  Zero credits, zero model calls.
    #
    # Why this is not "just re-run the bench": grading is a pure function of
    # (answer, expected), both of which report.json already holds, so a
    # grader fix can be verified WITHOUT resampling.  Re-running the bench
    # would resample every leg, and this bench's measured run-to-run churn is
    # ~21/65 verdicts -- which would swamp a 3-case correction and confound
    # the very thing being checked.  Regrade isolates the grader delta;
    # re-running measures grader delta + sampling noise together.
    if args.verb == "regrade":
        if not args.target:
            print("regrade needs a run dir: ssg regrade <run_dir>", file=sys.stderr)
            return 2
        return regrade_run(Path(args.target).resolve(), write=args.write)
    # M3.3(f) DEMO: a zero-credit eyeball of the progress line.  Routes here,
    # before skill/corpus/model resolution, because it grades nothing and
    # needs no corpus -- its whole job is to make the bar visible in the
    # user's own PTY.  Optional count/jobs via the positional tokens.
    if args.verb == "demo":
        def _as_int(tok: str | None, default: int) -> int:
            try:
                return max(1, int(tok)) if tok is not None else default
            except (TypeError, ValueError):
                return default
        return demo_progress(cases=_as_int(args.target, 8),
                             jobs=_as_int(args.extra, 4), quiet=args.quiet)
    # The demotion is NOT gated on the verb.  `_skill_dir_for() is None`
    # already proves the token does not name a skill, which is the whole
    # question -- so `run "<query>"` and `bench 10` demote exactly like the
    # bare form does.  Gating this on `verb is None` was a real bug: an
    # explicit `ssg run "what does X do?"` resolved the QUERY as a skill name
    # and died with "no skill named 'what does X do?'", while the bare
    # `ssg "what does X do?"` worked.  digest/demo return before this point.
    if args.target and args.extra is None:
        if _skill_dir_for(args.target) is None:
            args.extra, args.target = args.target, None  # lone token is a query

    # M3.3(a): no skill named -> the latest generated/updated skill.
    if args.target:
        skill_dir = resolve_named_skill(args.target)
    else:
        skill_dir = resolve_latest_skill()
        inferred.append("skill=latest")
    # M3.3(0): if the verb was omitted, the SHAPE of `extra` picks it.  An
    # explicit `run`/`bench` always wins (back-compat: the verbs stay a
    # first-class way in, not sugar that removes them).
    if args.verb is None:
        args.verb = infer_verb(args.extra)
        inferred.append(f"verb={args.verb} (by shape)")
    # `--model host-default` (or an empty value) opts BACK OUT of the luna
    # default to the host's own model: normalise it to None here so every
    # downstream branch (echo, resolve_jobs, the samplers) sees the same None
    # it saw before luna became the default -- one seam, no scattered checks.
    if args.model is not None and args.model.strip().lower() in {
        "host-default", "host_default", "hostdefault", "",
    }:
        args.model = None
    # Refuse a forbidden model HERE -- the same single seam that normalises
    # host-default -- so bench, single-utterance and every future caller are
    # covered by one check instead of three that can drift apart.
    if args.model is not None and args.model in FORBIDDEN_MODELS:
        print(f"ERROR: --model {args.model} is FORBIDDEN in this harness.",
              file=sys.stderr)
        twin, why = FORBIDDEN_MODELS[args.model]
        print(f"  why: {why}", file=sys.stderr)
        print(f"  did you mean: --model {twin}", file=sys.stderr)
        print("  run `ssg models` to see what you can grade on.",
              file=sys.stderr)
        return 2
    if args.model is None:
        inferred.append("model=host-default")
    else:
        inferred.append(f"model={args.model} (ssg default)"
                        if args.model == DEFAULT_MODEL else f"model={args.model}")
    corpus_path = resolve_skill_corpus(
        skill_dir, args.corpus.resolve() if args.corpus else None
    )
    if corpus_path is None and not _wants_corpus(skill_dir):
        # A skill with NO retrieval harness is web-sourced by design (the
        # velixo baseline).  Refusing it would make the control arm
        # unrunnable, and the reason the guard exists -- "looks like
        # retrieval but isn't" -- does not apply when nothing claims to
        # retrieve.  Say so, then proceed.
        print(
            f"note: {skill_dir.name} ships no scripts/search.* -- running "
            "WITHOUT a local corpus (web/model is its documented source)",
            file=sys.stderr,
        )
    elif corpus_path is None:
        # Refuse rather than silently grade a skill that cannot retrieve.
        # A loaded skill with no corpus still ANSWERS -- from the model's
        # own memory or a web fetch -- so the run looks fine and the number
        # is meaningless.  This is the failure mode most worth an early exit.
        print(
            f"no corpus for {skill_dir.name}: pass --corpus <root> (looked "
            f"for {skill_dir}/corpus and {skill_dir}/doc)",
            file=sys.stderr,
        )
        return 2
    traffic_dir = args.traffic.resolve()
    model_label = args.model or "host-default"
    if args.verb == "run":
        if not args.extra:
            print('run needs an utterance: run <skill> "<query>"',
                  file=sys.stderr)
            return 2
        echo_plan(
            {
                "SOURCE": f"skill={skill_dir.name} · corpus={corpus_path}",
                "TERM": f'"{_ellipsis(args.extra, 48)}"',
                "TASK": f"answer (ssg-sim-answer) · model={model_label}",
            },
            inferred, args.quiet,
        )
        return run_one_utterance(
            skill_dir, corpus_path, args.extra, args.request.resolve(),
            traffic_dir, args.model,
        )
    # 257 G2 2.3: `bench wpx N` is a DIFFERENT bench and routes out here.
    #
    # It must branch BEFORE cases_path resolution, not inside the loop below:
    # wpx ships no `bench/sim-cases`, so the existence check a few lines down
    # would reject it before any wpx-specific code could run.
    #
    # The deeper reason it cannot share `run_cases`: that path grades
    # `turn.answer` TEXT against a case json's `expected` dict, while wpx
    # answers by WRITING FILES in the jail.  `SimulatedTurn` carries no jail
    # path, so the shared grader structurally cannot see a wpx answer.
    if skill_dir.name == "wpx":
        argv = [sys.executable, str(Path(__file__).with_name("bench_wpx.py"))]
        argv.append(args.extra or "2")
        if args.model:
            argv += ["--model", args.model]
        if args.jobs:
            argv += ["--jobs", str(args.jobs)]
        argv += ["--traffic", str(traffic_dir)]
        return subprocess.run(argv).returncode

    # M3.3(0): `extra` may be a cases FILE, a RANGE (`A..B`), or a COUNT (`N`).
    cases_path = (
        args.cases.resolve()
        if args.cases != DEFAULT_CASES
        else skill_dir / "bench" / "sim-cases"
    )
    limit = args.limit
    if args.extra:
        if _is_existing_file(args.extra):
            cases_path = Path(args.extra).resolve()    # explicit eval-set file
        elif ".." in args.extra:                        # RANGE `A..B` -> first B
            try:
                _, hi = args.extra.split("..", 1)
                limit = int(hi)
            except ValueError:
                print(f"bad range {args.extra!r}; want A..B", file=sys.stderr)
                return 2
        else:                                           # bare COUNT
            try:
                limit = int(args.extra)
            except ValueError:
                print(f"bench case limit must be a number, got {args.extra!r}",
                      file=sys.stderr)
                return 2
    if not cases_path.exists():
        print(f"no cases at {cases_path}; pass --cases", file=sys.stderr)
        return 2
    # M3.4: resolve width per model unless --jobs was explicit.  An unlisted
    # model uses DEFAULT_JOBS and is marked "unprofiled" in the echo so a
    # reader knows the width was a fallback, not a measured value.
    width, profiled = resolve_jobs(args.model, args.jobs)
    jobs_label = f"{width}" if profiled else f"{width} (unprofiled)"
    echo_plan(
        {
            "SOURCE": f"skill={skill_dir.name} · corpus={corpus_path}",
            "TERM": f"cases={cases_path.name}"
                    + (f"[1..{limit}]" if limit else " (all)"),
            "TASK": f"bench (ssg-sim-bench) · model={model_label} "
                    f"· jobs={jobs_label}",
        },
        inferred, args.quiet,
    )
    # M3.3(e) BACKGROUND ADVISORY.  Threshold is N > 2 (or explicit --bg):
    # past 2 cases a bench stops being interactive, so the right shape is
    # background + digest-on-completion.
    #
    # ssg does NOT self-background.  It is the process that would BE the
    # subagent, and per the KISS audit the dispatcher is the agent's `task`
    # tool -- no job queue, no status file.  So the honest thing it can do
    # is NAME the two commands the caller needs.  Advisory only: the run
    # then proceeds normally, so a scripted caller is never blocked.
    n_cases = limit or _case_count(cases_path)
    if (args.bg or (n_cases and n_cases > 2)) and not args.quiet:
        why = "explicit --bg" if args.bg else "> 2 cases"
        print(
            f"⏳ {n_cases} cases ({why}): consider BACKGROUNDING this — "
            f"dispatch via the `task` tool (mode=background), then digest:\n"
            f"     ssg digest <run_dir>   # run dir is printed on the next "
            f"line",
            file=sys.stderr,
        )
    return run_cases_headless(
        skill_dir,
        args.request.resolve(),
        cases_path,
        args.report.resolve(),
        traffic_dir,
        corpus_path,
        load_skill=True,
        limit=limit,
        model=args.model,
        jobs=width,
        quiet=args.quiet,
    )


def main() -> None:
    args = parse_args()
    # M3.3(0): a bare positional (`ssg <skill|query>` with no verb) is the
    # shape-dispatch front door -- infer_verb() inside dispatch_verb picks
    # run vs bench.  An explicit verb still routes here too.  Flag-only
    # invocations (--run-cases/--selftest/MCP) fall through unchanged.
    if args.verb or args.target or args.extra:
        raise SystemExit(dispatch_verb(args))
    skill_path = args.skill.resolve()
    request_path = args.request.resolve()
    cases_path = args.cases.resolve()
    report_path = args.report.resolve()
    traffic_dir = args.traffic.resolve()

    if args.selftest:
        raise SystemExit(selftest_cases(cases_path))

    corpus_path = args.corpus.resolve() if args.corpus else None
    if corpus_path and not corpus_path.is_dir():
        print(f"corpus root not found: {corpus_path}", file=sys.stderr)
        raise SystemExit(2)

    if args.run_cases:
        # M3.4: same per-model width resolution as the `bench` verb.
        width, _ = resolve_jobs(args.model, args.jobs)
        raise SystemExit(
            run_cases_headless(
                skill_path,
                request_path,
                cases_path,
                report_path,
                traffic_dir,
                corpus_path,
                load_skill=args.load_skill,
                limit=args.limit,
                model=args.model,
                jobs=width,
                quiet=args.quiet,
            )
        )

    create_server(
        skill_path,
        request_path,
        cases_path,
        report_path,
        traffic_dir,
        corpus_path,
    ).run(transport="stdio")


if __name__ == "__main__":
    main()

# study -- dev process (read first)

This repo's `.github` was copied from cluster master on 2026-11-29; the cluster rules below still apply
where they make sense.  Study-specific rules:

## R-STUDY-ENGLISH -- chat may be Chinese, the repo is English only (HARD RULE)

:USER_VERBATIM_2026-11-29 (translated): "Communication through chat platforms -- WeChat, Feishu and Teams -- may use
Chinese, but the code repository must be entirely English."
Observable: `git diff --cached | grep -P '[\x{3000}-\x{9fff}\x{ff00}-\x{ffef}]'` prints nothing for new prose/code.
Exception: test fixtures that exercise CJK handling (inherited under `skills/prg/test`).
:USER_VERBATIM_2026-11-30T06:33Z (translated): "Our plans need to be entirely in English -- has this been added to
our dev process?"
ENFORCED (2026-11-30): `.githooks/pre-commit` runs `bin/check_english.py --staged` and refuses a commit that adds a
CJK line to a plan (`.github/REPL/*.org.txt`), a fix.archive note, this file, or a code comment / docstring under
`bin/`.  User-facing Chinese (lab/ pages, data/, templates/, string literals) is allowed.  Every clone runs
`git config core.hooksPath .githooks` once (done on all 31 fleet clones 2026-11-30).  Whole-tree audit:
`python3 bin/check_english.py` (exit 0 = clean).

## R-STUDY-FLOW -- a request goes chat -> room task -> fix.archive write-up -> commit -> push -> reply

A chat question is answered in the chat (Chinese OK, conclusion first, measured numbers).  Anything that
changes the repo also leaves an English write-up in `.github/REPL/fix.archive/NN.<slug>.md` with a
measured-facts table, and the reply cites the commit sha.

## R-STUDY-GIT -- GitHub over SSH, ONE branch: main

origin is `git@github.com:bartuer/<repo>.git` via `~/.ssh/nx.rsa`.  No token in tserver.  See
`fix.archive/01.github-repo-access.md`.
study has exactly one branch, `main` (renamed from master by c16_chhk_lark at the first push, 2026-11-29T02:55Z, to
match GitHub's default).  This is the study instance of cluster R-MASTER-ONLY ("one branch"); the name is `main`.
Student answer data lives in `yqe/` INSIDE this public repo (owner Feishu 2026-12-27T08:00Z chose option C: merge the
old private yqe repo as-is; the ADO repo had been disabled since 12-01).  Test users (`_*`) stay out via
`yqe/.gitignore`.  Tasks target `study@main`.

## R-STUDY-MOBILE -- every lab page fits iPhone AND iPad (HARD RULE)

:USER_VERBATIM_2026-11-30 (translated): "Also note: all our web apps may run on iPad and iPhone, so adapt them well."
Observable: `node lab/check_mobile.cjs --only <page>.html` exits 0 (375x667, 390x844, 375x560, 820x1180, 1180x820: no
sideways scroll, no element past the edge, no button over text, inputs >= 16px, no page errors) before a lab page is
pushed.  See `fix.archive/08.mobile.fit.md`.

## R-STUDY-AUDIO -- every line a card page speaks has a prerendered clip (HARD RULE)

:USER_VERBATIM_2026-11-30T09:34Z (translated): "From now on, when generating word cards, you must always check whether
the audio is ready."
Why: a missing clip falls back to the device voice, which is silent in the Lark webview on the iPad (lab/reports
tts_fallback rows 07:32-09:33 on farm, kitchen, bank, flat: "tapping a word plays nothing").
Observable: `node lab/check_audio.cjs --only <page>.html` exits 0 before a card page is pushed or announced.  It drives
the page like a student (word chips, choices, flips, info sheet, quiz), records every text handed to clip.play, adds
every visible word label, and asks clip.audit() which have no clip in lab/tts/index.json.  Missing lines are written to
/tmp/check_audio.<page>.json -- feed them to bin/tts.py --lines (Chinese) / bin/tts-en.cjs (English), rerun, then
announce.  Only ONE process writes lab/tts/index.json at a time: say so in room study before running a renderer.

## R-STUDY-VOICE -- narration uses a high-quality voice, never local Kokoro (HARD RULE)

:USER_VERBATIM_2026-12-05T12:16Z (translated from Chinese): "I see the voice is fixed now.  Remember: never use this
depressing voice again.  We have very high-quality voices, why not use them?"
Why: lab/geo.html shipped with Kokoro v1.1-zh because the owner's Aliyun voice (longanhuan_v3.6) answered 429
"token-plan 1-month quota exhausted" -- falling back to Kokoro was the wrong fallback.
Order: (1) `bin/tts.py --engine ali` (owner's pick, longanhuan_v3.6); (2) when Aliyun fails (quota / 4xx / 5xx),
`bin/tts.py --engine edge` (Microsoft neural zh-CN-XiaoxiaoNeural, reads embedded English such as S2 / Elasticsearch);
(3) never Kokoro or another local model for owner-facing narration.  Kokoro stays only for bulk word-card clips that
already use it.
Observable: every clip a lesson / explanation page plays has `engine` starting `aliyun:` or `edge:` in
lab/tts/index.json (check with the page's narration list before announcing the link).

## R-STUDY-PAPER -- every paper photo from a student gets TWO outputs: a marking page and a new-question PDF (HARD RULE)

:USER_VERBATIM_2026-12-27T05:33:49Z (Feishu, translated from Chinese): "Every output for this kind of paper snapshot
should be a detailed marking web page: for each question, what our answer was, what the correct answer is, and the
analysis; the other is a PDF of new questions.  Every paper Erbao inputs must produce these two outputs -- write this
into the dev rules."
For every paper / page photo or file a student sends (any subject), the study session that owns it delivers BOTH:
1. A marking web page `lab/play/mark/<set>.html?u=<user>` (student work is committed: lab/play/{confirm,mark,mingshi}, owner 2026-12-27T08:13Z), one card per item:
   her answer (owner 2026-12-27T08:15Z, translated: "handwriting recognition slows the whole process down; return what
   was recognised and do not delay grading, review and new questions" -> grade the machine read at once, label each
   answer with its read status (both models agree / disagree / blank) on the card, and offer `lab/confirm.html` as an
   optional correction afterwards -- a correction re-grades, it never blocks the first marking), the correct
   answer with its source (official key / verified solution), right / wrong / partial score, and the analysis: the
   relevant sentence translated, why the correct option is correct, the knowledge gap (knowledge only, never her
   process, u4 2026-12-27T04:41Z), the kb knowledge point + method ids and the `cause_class` (bin/scorebook.py).
   Header: set score, lost points by cause_class and by knowledge point.  Passes R-STUDY-MOBILE.
2. A PDF of new questions targeted at the lost points (`bin/scorebook.py practice` real items first, then variants),
   with an answer + full-explanation section at the end (relevant-sentence translations, full passage translation for
   classical texts), sent to the chat as a file.
Plus the scorebook rows (`data/scorebook/<user>.jsonl`, `scorebook.py check` 0 problems).  The chat reply carries the
page link and the PDF; a reply with only text analysis does not close the task.
Observable: for each closed study task whose input is a paper photo/file, the done post names the marking-page URL
(HTTP 200 via the lab tunnel) and the PDF file, and `scorebook.py check <user>` prints 0 problems.

## R-STUDY-BJDATA -- training and test sets come from Beijing papers first (HARD RULE)

Owner Feishu 2026-12-29T07:32:04Z (translated from Chinese): "For training and testing, the data sets should be chosen
from Beijing papers as far as possible; if there is not enough data, add the Chaoyang and Dongcheng mocks."

1. Every train/test set (grader profiles, genre screens, calibration, model-student accuracy) is drawn in this order:
   Beijing gaokao (bjgk) -> Beijing district mocks (Haidian hd, Xicheng xc already in kb; Chaoyang cy, Dongcheng dc to
   be added when a set is short) -> other provinces only when the Beijing pool is still too small, and then marked as
   such in the report.
2. Each set report states its composition by source (bjgk / hd / xc / cy / dc / other) next to the measured numbers.
3. Test sets keep Beijing gaokao items whenever they exist; mocks fill train first.

## R-STUDY-QFIRST -- reading items: questions first, then the passage, then the answers (HARD RULE)

:USER_VERBATIM_2026-12-27T08:20:45Z (Feishu, translated from Chinese): "Whether English or Chinese, classical prose,
classical poetry -- reading comprehension has a method: usually you look at the questions first and read with the
questions in mind.  We must reverse the reading order: whenever we prepare questions, use this form -- the questions
first, then the passage, and only then the answers."
Every sheet, page or PDF we generate for a student (practice PDF, quiz page, variant set, test form) that has a
passage lays each passage group out as: (1) all its questions with options, (2) the passage, (3) answer space; keys
and explanations come after all groups (or after the answer is given, on an interactive page).
Observable: `bin/paperout.py` practice sheets print the step headers in that order per group; a new generator or
page that shows a passage above its questions fails review.

## R-STUDY-QCODE -- every printed question carries a code (HARD RULE)

:USER_VERBATIM_2026-12-27T08:49:33Z (Feishu, translated from Chinese): "And for the papers we set, can every question have
a number, so that when we print them out, do them and upload them, you know which question it is."
Every sheet we print for a student gives each question a code `<sheet>-<NN>` (sheet id `YYMMDD-NNNN`, digits only),
printed beside the question AND beside its answer space, and the sheet id in the page header.  The code -> bank item map
is saved with the sheet (`lab/play/mark/<set>.practice.manifest.json`); `python3 bin/paperout.py lookup CODE|SHEET`
returns the item, its key and knowledge point.  A returned photo is matched by the printed code (printed text, OCR-
safe), never by guessing from the stem.

## R-STUDY-STYLE -- one look for every card page: lab/cards.css (HARD RULE)

:USER_VERBATIM_2026-11-30 (translated): 00:49Z "Beautify the card; it should display well on a narrow iPhone.  Buttons
can be very lightweight -- they only need to show the thing is pressable.  The explanation text can be small; only the
card's meaning part should stand out."  01:12Z "Has it been unified to the noun (real-object) card style?  We recently
have style unification requirements; add them to the study repo's dev process."  01:15Z "Noun and verb cards should
share one style; this one is good."
The style, in five points:
1. Meaning first: the card's meaning (front: Chinese meaning; back: the English word) is the only large, bold text
   (`.meaning` clamp 2.2-3rem, `.overlay .w` 1.9-2.4rem); the Chinese gloss on the back uses `--accent`.
2. Captions small and grey: intro, hints, IPA, narration text 0.68-0.78rem in `--mute`.
3. Ghost buttons: no fill, a 1px `--line` hairline at most (`.ghost`, `.ghost.ico` round icon, `.choices button` pill);
   they only show "pressable".  No coloured filled buttons.
4. One screen: `#app` is 100dvh with safe-area padding; the card flexes; nothing scrolls the page.
5. Warm paper palette (`--bg/--card/--ink/--mute/--line/--accent/--ok/--bad`), dark mode via prefers-color-scheme;
   3D scenes use the same paper background (0xf3efe6).
6. Buttons are links made of ONE icon-font glyph (owner 01:02Z, below): `<button class="lk"><i class="i i-NAME"></i></button>`
   from `lab/icons.css` (Lucide subset built by `bin/icons.py`; add a name there and rerun).  No text labels, no
   emoji, no boxes; `aria-label` carries the Chinese name.  This applies to every lab page, not only cards.
7. No extra taps, one hand, gestures first: the main content itself is the control -- tap it = play/pause or speak,
   horizontal swipe = next/previous; buttons stay only as a visible fallback.  Hints name the gesture in one short
   grey line.
:USER_VERBATIM_2026-11-30T01:02Z (translated): "Our buttons should be very simple -- all buttons, including the earlier
projectile-physics and solid-geometry demos.  Roughly like a link on a web page: the user just knows it can be tapped.
Best to use an icon font directly, one character rendered, looks good, easy to lay out and colour.  The basic layout
principle is to make the core content stand out.  The core control principle is no extra taps for the user; ideally
one-handed, operated by gestures."
Observable: a card page links `lab/cards.css` and has no own `<style>` block that redefines these classes; the
computed-style parity check in `fix.archive/09.card.style.md` shows 0 differences against nouncards; and
`lab/check_mobile.cjs --only <page>` exits 0 (R-STUDY-MOBILE).

---

# cluster — 31 dev boxes, 3 regions, one ssh fleet. Repo contract.

This repo manages a fleet of Microsoft Dev Boxes: bootstrap them via
the Dev Center REST API, then operate them as an **ssh cluster** from
one jump host (`helix`), and dispatch Excel eval waves across them.

## :RULE_MAP: — every R-* rule, mapped to the check that defends it

MEASURED 2026-11-27 (was 14 on 2026-09-22). `grep -c '^## R-'` = **21** rules (R-NOBILLASK, R-BIGFIX added 2026-10-04; R-REPORTSHARE added 2026-11-10);
`bin/rules-audit.sh` carries **17** distinct `RULE-N` checks. **They do
not match, and they never did mean the same thing** — the checks do not line up
one-to-one with the rules, and reading the two counts as agreement is
exactly the mistake this table exists to prevent.

| rule | check | notes |
|------|-------|-------|
| `R-MEASURE` | **NONE**(agent-discipline) | no grep can prove I measured rather than guessed |
| `R-FLEET` | **NONE**(agent-discipline) | a per-box verdict is a property of how output is written |
| `R-AWAIT` | **NONE**(partial: RULE-8) | RULE-8 checks one `/End`-before-`/Run` guard, not "wait on an event" generally |
| `R-BOOTSTRAP` | RULE-3 | "no import; NOPASSWD written and visudo-validated" — REST installs ssh, ssh does the rest |
| `R-ALIAS` | RULE-4 | "only 22/2200/2222" — catches an invented port (the dead 2224) |
| `R-IDENTITY` | RULE-9 | "private key + peer config" — both halves, so a box can dial OUT as well as IN |
| `R-WV2149` | RULE-10 | named in the check's own header; pin + auto-update lock |
| `R-WSLOWNER` | RULE-1 | "no script creates/imports/unregisters a distro" |
| `R-HARNESS` | **NONE** | container-tier facts; no check asserts them |
| `R-NORELAY` | **RULE-17** | five banned mechanisms, graded as SHAPES so the check never names the address; mutation-tested 8/8 + 4 false-positive controls |
| `R-REPEATABLE` | RULE-12 (partial: RULE-6) | RULE-12 grades the *other* half — the same fix present in BOTH distro bootstraps, so the channel a box was reached by cannot decide whether it got the fix |
| `R-ROOM` | **NONE**(agent-discipline) | test is `~/.fleet/cluster.md` exists; a done/failed post per claimed task is the observable |
| `R-NOBILLASK` | **NONE**(agent-discipline) | the observable is the absence of "approval pending" / "ok to spend?" in replies, room posts and plan docs; no bench stopped early for cost; no `failed`/`hitl` asking a ruling that already exists (2026-10-10); no task, report or reply that names 'credits unavailable' / quota as a reason to stop, shrink or wait (2027-01-02) |
| `R-ALLBOX` | room tick DRIFT row (bin/room-tick.test.py) | one sha per repo across 31 boxes in fleet-bench-ready.json; orch-duty rule 4 |
| `R-NOCAP` | `bin/bench-ready.sh` 6svc `ghe` + `rpm` columns | `ghe` fails when `/workspace/L-server/ghe-rpm` != manifest `ghe_rpm`; `rpm` fails when `rpm-limit` is >10 min old (plan 96 I.4) |
| `R-BIGFIX` | **NONE**(agent-discipline) | observable: a fix.archive write-up + plan item + bench iter cited in the commit, and both repos pushed |
| `R-REPORTSHARE` | **NONE**(agent-discipline; helper self-verifies) | `m365.sh share-report` exits 1 unless every chat member shows in the item's permissions; observable is the chat message id + the grant list in the room done post |
| `R-BENCHPLACE` | **NONE**(agent-discipline) | observable: bench tasks carry `"island":"odsp"` or a cNN box pin, at most one shard per box; rule text in `bin/fleet-cluster.md` |
| `R-ENGLISHPLAN` | `.githooks/pre-commit` -> `bin/check_english.py --staged` (study) | observable: `grep -nP '[\x{3000}-\x{9fff}\x{ff00}-\x{ffef}]' .github/REPL/*.org.txt` prints nothing for a plan authored after 2026-11-19 (older plans not rewritten) |
| `R-ORCHFAN` | **NONE**(agent-discipline) | observable: a long job's first room post lists >= 5 shard tasks with box pins, claimed via the wave orchs; no private ssh fan-out loop (plan 182, 2026-11-26) |
| `R-MASTER-ONLY` | **NONE**(agent-discipline) | observable: owned repos list one branch, master (`git branch -r`) |

Unmapped checks (they defend *mechanisms*, not a single named rule):
`RULE-2` (subnet measured from inside the distro), `RULE-5` (a direct
10.30 route exists), `RULE-7` (peer-to-peer mesh probe), `RULE-8` (the VM
is actually STARTED, not merely kept alive), `RULE-13` (the package
manifest is the spec), `RULE-14` (the bare-box bootstrap ships the mesh
transport), `RULE-15` (the secrets hook is installed).

:trap: **`bin/pre-commit-nokeys.sh` EXISTING IS NOT THE HOOK RUNNING.**
MEASURED 2026-09-17: `.git/hooks/pre-commit` did not exist, so for five
days the secrets gate was a file nobody executed — its install line lived
only in its own header comment. `.git/hooks/` is local config and is never
committed, so it is absent after every clone and in every new container,
*silently*. That matters most in this shared checkout: the "stage only
your own files" rule was measurably not honoured (another session's broad
`git add` swept seven files staged by this one into its commit), and a
hook is the only guard that still holds then — it grades what is STAGED,
regardless of who staged it. RULE-15 gates it; mutation-tested 3/3,
including a dangling symlink, which passes `[ -L ]` and runs nothing.

:trap: **A FIX THAT LANDS IN ONE OF TWO BOOTSTRAPS IS HALF A FIX, AND THE
HALF YOU GET DEPENDS ON HOW THE BOX WAS REACHED.** `fleet-wsl-init.sh`
(task channel) and `provision-wsl.sh` (over ssh) both bootstrap a distro;
MEASURED 2026-09-17 they had diverged on three corrections, all of the
silent kind — no openssh-server install, no competing-drop-in purge, no
squatter kill. `provision.ps1`'s fold comment asserted the first of these
was done, which is why nobody looked. RULE-12 grades all three in both
files and is mutation-tested 7/7; a prose-only counter-test REDs, so the
comments describing the bugs cannot satisfy the check that bans them.

:trap: **A PACKAGE USED ONLY BY A LATER STAGE IS INVISIBLE TO THE STAGE
THAT MUST INSTALL IT.** MEASURED 2026-09-17 in a pristine `ubuntu:24.04`
— the state right after `wsl --install` — both `openssh-server` and
`rsync` are ABSENT. sshd was handled, because without it there is visibly
no way back in. `rsync` was not: nothing in stage 1 uses it, so its
absence surfaced a stage later as a bare `RSYNC_FAILED` from
`service-provision.sh` (rsync execs its own remote half, so it must exist
on BOTH ends) and would break `broadcast`, where the *source box* pushes.
Stage 1's job is not "what stage 1 needs" — it is **what cannot be
delivered later**. RULE-14 gates it; mutation-tested 3/3.

**`NONE` is a legitimate entry and must stay legitimate.** `R-MEASURE`
and `R-FLEET` are disciplines of the agent, not properties of the
codebase. Inventing a check that greps for the word "MEASURED" would be
satisfiable by a *comment* — this repo has already been bitten by exactly
that (RULE-10's first version). An honest `NONE` beats a check that
launders prose into a green light.

**The honest score: 5 of 11 rules have a check that actually defends
them.** Two are deliberately uncheckable; four have none. Closing those
gaps is plan 05 Phase 6.3 (only the checkable ones).

> **This file replaced an inherited one.** Until 2026-09-07 this path
> held **bin2md's** contract verbatim — "a pure-C document extractor",
> R-NODEP, a C build section, a Layout describing `src/*.c`. None of it
> applied here. If you find a rule below that mentions a C toolchain,
> `emitsql`, or a `.prg.` namespace, it is leftover: delete it rather
> than obey it. The failure mode is real — an inherited rule file reads
> exactly like an authoritative one.

## R-MEASURE — every claim is measured on this box (HARD RULE)

A number you did not run is not a number. This rule is inherited
deliberately: it is the one part of the previous contract that is
project-independent, and this repo has **already been saved by it
once**.

- Never write "this is reachable", "that box is provisioned", or "the
  fleet is 30 machines" without the command and its output.
- **Precedent, 2026-09-07:** the fleet was described as "30 devboxes".
  A first parse of the inventory said **27**; the column regex silently
  dropped `CI03`–`CI06` under the long project name
  `OfficialBranchCachedBuildsOMR`. The measured answer is **31**. Read
  `.github/REPL/fix.archive/inventory.tsv`; do not re-count by eye.
- `ping` failing does not prove a host is unreachable — ICMP is
  commonly dropped while TCP/22 is open. **Test the port you actually
  use.** Concluding "the gateways cannot see each other" from a failed
  ping would send a whole phase down a VNet-peering path it may not
  need.
- A plan is a hypothesis. When execution contradicts it, correct the
  plan in place and record the evidence — do not quietly do the right
  thing and leave the doc lying.
- **A NEGATIVE RESULT NEEDS A POSITIVE CONTROL IN THE SAME COMMAND.**
  On its own, a failure is ambiguous between three readings — *the
  target is broken*, *the environment blocks it*, and *my test is
  wrong* — and picking one by intuition is how a session burns probes
  on the wrong layer. Put a known-good case beside the suspect:

  ```
  C03 10.30.5.71:22    closed      <- the suspect
  C01 10.30.2.154:22   closed      <- CONTROL: a fully working box
  C01 10.30.2.154:2222 OPEN        <- proves the probe can detect OPEN
  ```

  Measured 2026-09-11. Two probes had already concluded "C03's
  provisioning is broken". Adding C01 settled it in one: a working box
  fails identically, so port 22 cannot be what makes a box work — the
  block is a platform/NSG rule. The third line matters as much: it
  proves the test *can* report success, so `closed` is a real result
  and not a broken probe.

  The same shape applies beyond ports — pair a gated request with a
  public one, a failing box with a healthy one, a new artifact with a
  known-good artifact.

## R-FLEET — a per-box verdict, never a fleet verdict (HARD RULE)

31 boxes is exactly the size where a summed result hides the broken
one.

- Every sweep emits a **per-box row**: box, region, exit code. Never
  "the fleet is healthy".
- Concurrency is a **per-box budget, not a global thread count**.
  Measured ceiling: ~**6** concurrent Excel legs per box; 8 is flaky
  and 12 returns **0/12** — total sideload collapse
  (`OfficeAgent/.github/REPL/fix.archive/omni-parallel-ceiling.md`).
  A scheduler that packs by CPU/RAM optimises the wrong axis: the
  scarce resource is the Excel/WebView2 singleton, not cores.
- **One ssh control connection per box.** Do not open one ssh session
  per eval leg — that is the `sshd MaxStartups` wall the pool server
  was built to avoid. Legs fan out *inside* a box over local HTTP.
- **FAN OUT ACROSS BOXES; NEVER `for h in …; do ssh …; done`.** A serial
  loop pays the full cross-region RTT once per box, and at 31 boxes that
  is the difference between a probe you run and a probe you skip.
  Measured 2026-09-12 on 4 boxes, same work: serial **3.48s** →
  `xargs -P4` **1.04s** = **3.3x**, for a one-line change.

      printf '%s\n' c01 c02 c03 c04 \
        | parallel --tag -j8 'ssh -o BatchMode=yes {}wsl "<probe>"'

  **Use `parallel --tag`, not `xargs -P`.** `--tag` prefixes the job's
  argument to EVERY output line, and GNU parallel buffers each job and
  emits it whole — so rows are self-labelled and cannot interleave. That
  makes out-of-order output a non-issue and `| sort` unnecessary.
  Multi-line probes stay attributed, which a capture-into-one-variable
  form cannot do. `parallel` is in `bin/packages.bootstrap.txt`, so it is
  present on every fleet box.

  With bare `xargs -P` you must hand-roll both properties — capture into a
  variable, emit a single `printf`, then `| sort` — because two `printf`s
  per job are two writes that shred across jobs. Verified: 12 jobs making
  staggered partial writes stay intact under `parallel --tag` and
  interleave under `xargs -P`. Use `xargs` only where parallel is absent.
  A **jump host is an optimisation, not a prerequisite**: hopping to an
  in-region box needs an NSG that permits box-to-box TCP, peer ssh config
  on the jump box, and a key that reaches the peers — three preconditions
  for a win *additional* to the 3.3x already banked. Today that hop is
  blocked: ICMP passes between same-subnet boxes while TCP 2200/22 is
  refused, which is an NSG policy, not a route or a bind
  (`.github/REPL/fix.archive/fleet-fanout-measured.md`).

## R-AWAIT — wait on an event, never on a clock (HARD RULE)

No `sleep N` then check. No poll loop. **No timeout.** Every
long-running operation returns something you await, and it resolves on
a **real completion signal** — a terminal status, a callback, an event.

- **This is a measured lesson, not taste.** `OfficeAgent` plan-23 names
  the cost in its own status block: *"400-800ms/turn of WSL→host WS
  latency + 15+ **hard-coded time.sleep**"*. The fix it shipped was
  *"Promise-native awaiting, MutationObserver streamDone detection"* —
  wait on the event, not the clock.
- **REMOVE THE TIMEOUT. Do not demote it, delete it.** A timeout is not
  a safety net here: it is a second, buggier definition of "done" that
  races the real one. Every value is simultaneously too short (false
  failure on a slow box) and too long (dead wall-time on a fast one) —
  and at 31 boxes you pay the too-long on every single call.
- **It is also the slow path.** A poll sleeps *between* checks, so the
  answer is on average half an interval stale. An awaited event returns
  the instant it happens. `sleep 45` around a 1.4 s task is 43.6 s of
  nothing, multiplied by the fleet.
- **A magic constant encodes nothing.** The number is a guess wearing a
  decimal point, and it will be tuned by whoever gets burned last.
- If a service can genuinely hang forever, that is a **defect in the
  call**, not a reason to add a clock — use the API's own cancellation
  or completion signal, or fix the call.
- **In Python that means `asyncio`** — `await group.done()`, and 31
  boxes awaited *concurrently* with `asyncio.gather`, not 31 sequential
  sleeps. `asyncio` + `subprocess` + `urllib` are stdlib; do not reach
  for an SDK or `aiohttp` to get this.
- **`az ... --wait` does not count.** That is still a poll, hidden
  inside someone else's loop, and it serialises the fleet.
- **Shell cannot express this.** In bash, "wait for N remote
  operations" *is* a poll loop. If you find yourself writing one, that
  is the signal the logic belongs in Python (see the `bin/` rule below).

Caught in this repo already: the first item-3.0 probe used a bare
`sleep 45` before reading a customization-group status. It passed only
because the task took 1.4 s.

## R-BOOTSTRAP — REST installs ssh; ssh does everything else

Two control planes, and the order matters.

- **Dev Center REST / CLI = bootstrap and repair only.** It is the only
  thing that reaches a box with no `sshd`. It is a *catalog-bound async
  task runner, not a shell*: it returns log text, not an exit code.
- **ssh + `~/.ssh/config` = the cluster.** Every steady-state
  operation — eval, fan-out, file copy, debugging.
- **Test:** after provisioning, a box must be fully usable with the Dev
  Center API switched off. If a routine operation still needs a REST
  call, the bootstrap is incomplete.
- Never build the eval path on `customizationGroups` — it would
  silently lose the pass/fail signal.

## R-ALIAS — three layers per box; the BARE name is the CONTAINER

Every box has three ssh aliases and they land in three different
operating systems. Getting this wrong produces errors that blame the
wrong layer:

| alias    | port | lands in                  | OS              | tell                   |
|----------|------|---------------------------|-----------------|------------------------|
| `c02win` | 22   | Windows                   | Windows         | `powershell.exe` works |
| `c02wsl` | 2200 | the WSL distro            | Ubuntu          | no `/.dockerenv`       |
| `c02u`   | 2200 | same distro, as the human | Ubuntu          | `whoami` = bazhou      |
| `c02`    | 2222 | **the container**         | Azure Linux 3.0 | `/.dockerenv` exists   |

The bare name reaches the container *through* WSL — `Port 2222` +
`ProxyJump c02wsl` — so WSL is the transit, not the destination.

:trap: **`2224` IS DEAD — do not re-derive it from an old config.** It was
correct once: the distro sat on 2222, so the container took the next free
slot. The distro then moved to **2200** and VACATED 2222. A `~/.ssh/config`
on disk may predate this; **regenerate rather than read**:
`python3 bin/fleet.py sshconfig`.

:trap: **`<box>e` / `<box>eu` were DELETED 2026-09-16.** They reached a
second, "Entra-capable" distro on 2223 — which no longer exists, because
there is now exactly ONE distro per box and it is the human's (R-WSLOWNER).
With one distro they aliased the same host as `<box>wsl`, and two names for
one host defeats ControlMaster (it keys on `%n`), so a single box could hold
two mux sockets and answer inconsistently. Office/Graph work uses `<box>u`.

**This is the single most repeated bug in this repo.** Item 10.1 moved
the bare name onto the container, and that one rename has since caused
four separate failures: `verify-human-wsl.sh` reporting a healthy box
RED, `v_ip` caching under the wrong key, an empty IP cache, and a
`powershell.exe: command not found` from asking a Linux container for a
Windows binary. Each time the symptom accused the estate; each time the
caller had used the wrong alias.

Before sending a command, ask **which OS must execute this?** — Windows
things (`az`, `powershell`, registry, Excel) need `…win`; distro things
(tmux services, L-server, docker CLI) need `…wsl`; only work that
genuinely belongs to the container tier uses the bare name. Verify with
`grep ^PRETTY /etc/os-release` when unsure; one command settles it.

## R-IDENTITY — two namespaces; provision for the HUMAN too (HARD RULE)

A Dev Box has **two disjoint identity namespaces**, and nothing bridges
them:

|                          | resolves                        | holds an Entra identity  |
|--------------------------|---------------------------------|--------------------------|
| `nx` (local SAM)         | sshd, WSL, scheduled tasks      | **never — structurally** |
| `FAREAST\bazhou` (Entra) | the desktop, Office, ADO, Graph | yes                      |

**MEASURED**: `AzureAdJoined=YES`, `DomainJoined=NO`, `Domain=WORKGROUP`.
The box is **Entra-joined, not AD-joined**.

**This is IMPOSSIBLE, not merely unconfigured.** Windows OpenSSH
authenticates by generating a **Service-for-User (S4U) token** to
impersonate the user, and **Windows cannot generate an S4U token for an
Entra-only account** — upstream
[`Win32-OpenSSH#1787`](https://github.com/PowerShell/Win32-OpenSSH/issues/1787),
open, no fix as of 2026. A *hybrid*-joined box (on-prem AD synced to
Entra) works; a cloud-only Entra box cannot, for any username form.

That one fact explains every symptom this repo hit separately: the sshd
`Invalid user`, **and** the `Access is denied` from
`Register-ScheduledTask -LogonType S4U` — the same S4U call, refused from
a different direction. **Do not spend time looking for a fourth
mechanism.** Full write-up:
[`fix.archive/windows-ssh-entra-impossible.md`](../REPL/fix.archive/windows-ssh-entra-impossible.md).

Every username form is rejected at the *name* stage, before any key is
read:

    bazhou · FAREAST\bazhou · AzureAD\bazhou · azuread\bazhou
    AzureAD\FAREAST\bazhou · bazhou@microsoft.com   ->  Invalid user
    nx                                               ->  Accepted publickey

`sshd -V` is `OpenSSH_for_Windows_9.5p2` with **no `AuthorizedKeysCommand`
and no AADSSHLogin extension**, so there is no external resolver either.

**Read the SERVER log, never the client error.** `AzureAD\` forms return
`Permission denied (publickey,...)` to the client — which reads as "the
name resolved, the key was wrong" — while
`Get-WinEvent -LogName OpenSSH/Operational` says `Invalid user`. The name
never resolved and no key was examined. The client message actively
misleads here.

**A principal that FORMS is not a principal that WORKS.**
`New-ScheduledTaskPrincipal -UserId 'FAREAST\bazhou' -LogonType S4U`
returns a principal object; `Register-ScheduledTask` then fails with
`Access is denied`. **Registration is the test, not construction** —
stopping at the first line reports a path that does not work.

### The rule

1. **Never assume `nx` is enough.** Before building on the fleet account,
   ask what the work *touches*:
   - filesystem / process / container / git → `nx` is fine
   - **Excel, Office.js/WOPI, OneDrive, Graph, ADO → needs the HUMAN**
   `IDCACHE[nx]=False` vs `IDCACHE[bazhou]=True` — the fleet account
   cannot authenticate to Microsoft, and no plumbing substitutes for an
   identity.
2. **Provision for every human on the box, not just `nx`** — a box where
   the signed-in human's Terminal offers to install WSL is *not*
   provisioned, whatever the fleet's own checks say.
3. **Secrets are per-user; authorization is machine-wide.** A private key
   cannot be shared — ssh refuses any key readable by others
   (`UNPROTECTED PRIVATE KEY FILE`). Put the private half in
   `C:\Users\<u>\.ssh\` with an owner-only ACL and the public half in
   `%ProgramData%\ssh\administrators_authorized_keys`, which already
   serves every admin.
4. **Bridge with ARTIFACTS, not identity.** The human signs in once,
   interactively, as themselves; the resulting artifact (token file,
   credential, rootfs tar) is copied where the fleet can read it. That is
   how the GHCP credential was solved — one device-code login, then `scp`
   to 31 boxes.
5. **The fleet cannot CREATE a distro — but it CAN destroy and inspect
   one.** These are different capabilities and conflating them cost this
   repo a full session.
   - **CREATE: closed.** WSL registers in `HKCU\...\Lxss` and that hive
     loads at logon. Three mechanisms were tried and all fail: ssh as the
     human (`Invalid user`), writing their profile (files land, hive never
     loads), and a scheduled task via S4U (`Access is denied` — the
     *principal forms*, which makes this look workable until you register).
     Stage what the fleet can, then hand the human ONE command — see
     `bin/provision-human.ps1`.
   - **DESTROY / INSPECT: OPEN, and this is not a loophole.** Per-user
     isolation binds the `wsl` CLI, NOT the registry. `nx` is a local
     admin, so it can `reg load` any user's `NTUSER.DAT`, read or delete
     their `Lxss` keys, and remove the VHD directory — no logon, no RDP.
     MEASURED 2026-09-16: every distro on c02/c03/c04/c05 (including a
     bazhou-owned one previously declared unreachable) was enumerated and
     deleted entirely over ssh as nx, verified `distros=0 vhdx=0`.
     Order matters: **stop `WslService`**, because `wsl --shutdown` is
     per-user and will not touch another account's VM (proved by uptime
     climbing 60242 → 60281 s across a shutdown issued as nx). Then delete
     the key, then the `BasePath`, then `[gc]::Collect()` before
     `reg unload` or the handle is still held and unload fails silently.

**Diagnostic trap:** `HKEY_USERS` shows only *loaded* hives, so a distro
belonging to a signed-out human is invisible to a naive probe — which is
exactly why the sweep above **enumerates `C:\Users\*\NTUSER.DAT` and
`reg load`s each one** instead of trusting `HKEY_USERS`. Never conclude
"no distro" from `wsl -l -q` run as nx: it reports only nx's own, and
answers `no installed distributions` on a box with two live VMs.

**⭐ THE OWNER SID IS THE "whoami" OF EVERY TRICKY OP — READ IT, NEVER
GUESS IT.** Every no-RDP capability against the human's distro — the
`schtasks /XML` channel (`bin/wsl-task-run.ps1`), `wsl --shutdown` as the
owner, the `reg load` sweep — takes the owner's **SID verbatim**, because
name resolution (`bazhou`, `FAREAST\bazhou`, the raw name) is refused for
an Entra principal (0x80070534). The SID always has the form
`S-1-12-1-*` (the Entra/AzureAD prefix); a local account is `S-1-5-21-*`
and driving a task as *that* runs in the wrong session. **Discover it,
per box, from the Lxss hive** (do NOT hardcode a name):

```powershell
# the owner SID = the S-1-12-1-* user whose hive carries an Lxss key
foreach ($k in Get-ChildItem 'HKU:\' -EA SilentlyContinue) {
  $s = $k.PSChildName
  if ($s -notlike '*_Classes' -and $s -like 'S-1-12-1-*' -and
      (Test-Path "Registry::HKEY_USERS\$s\Software\Microsoft\Windows\CurrentVersion\Lxss")) { $s }
}
```

MEASURED 2026-09-16 — **c01** (`CPC-bazho-RP0DF`, owner `bazhou`):
`S-1-12-1-1020811329-1281474711-2270160022-3487164722`. This is the SID
that made the `schtasks /XML` init + `wsl --shutdown` channel land inside
bazhou's real VM (`uid=0 host=CPC-bazho-RP0DF`). Other boxes have their
OWN owner SID — always re-run the sweep, never reuse this value blind.

**The precondition is a LIVE session, not a logged-in human.** The task
principal is `InteractiveToken` (the weaker cousin of S4U, which *is*
refused for Entra), so it runs as long as `quser` shows the owner
`Active` **or** `Disc` — absent is the only failing state (task sits at
`267011`, "has not yet run"). c01 ran green with bazhou merely `Disc`.

## R-WV2149 — WebView2 is PINNED to 149; 150+ kills the CDP port (HARD RULE)

> "pick 149 wv2, should be rule add to dev process"  — user ruling
> 2026-09-16

**149.0.4022.98 is the fleet's WebView2 version.** Not a harness detail,
not a per-box preference — a rule, so a box left on 150+ is a VIOLATION
rather than a surprise rediscovered three sessions later.

**Why, measured — not folklore.** 150.x+ in Office-embedded-webview mode
STRIPS `WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS`, so
`--remote-debugging-port=9223` never reaches the loader and CDP is dead.
Tested on c05 2026-09-16 through the EMBEDDER (the only honest probe):

```
WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS=--remote-debugging-port=9223  (Machine)
Excel via COM + Workbooks.Add
  EXCEL_UP=1   WV2_PROCS=13   PORT_9223=0   CDP=NO_ANSWER
```

Excel ran and WebView2 spawned **13 processes** — it launched fine; the
port simply never opened. Controls confirm the probe was honest:
`MACHINE_ENV` read back the arg, 9223 was free, and a hand-made
`TcpListener` on 9223 WAS detected (`CONTROL_LISTENER=1`).

:trap: **DO NOT probe by launching `msedgewebview2.exe` standalone.** It
is not a browser: with no embedding app it exits immediately
(`PROC_ALIVE=exited, PORT_LISTEN=0`), which looks like "153 refuses CDP"
and proves nothing. I made this mistake first. The probe must go through
Excel.

:must_not: **NEVER UNINSTALL THE SHIPPED 153 RUNTIME.** The pin is a
`HKLM\...\WebView2\BrowserExecutableFolder\EXCEL.EXE` REDIRECT for one
embedder, not a machine downgrade. Removing the shipped runtime breaks
every other WV2 consumer on the box.

:trap: **PINNING WITHOUT LOCKING AUTO-UPDATE REGRESSES SILENTLY.** The
next Intune/EdgeUpdate sync reverts the pin and the box breaks days
later, far from the change. Lock Edge/WV2 auto-update in the same step.

:trap: **149 HAS NO PUBLIC SUPPLY.** It is gone from the CDN (403) and
from EdgeUpdate's local cache. It comes from the `wv2` transport repo,
staged and delivered over the MESH (`mNNwsl` + rsync + checksum), never
committed to git — a ~150 MB binary in history is permanent.

Tracked in `.github/REPL/07.harness.e2e.org.txt` Phase 5.

## R-WSLOWNER — one distro per box, owned by the HUMAN (HARD RULE)

### THE FIVE RULES — check them with `bin/rules-audit.sh`

> "1. never nx wsl 2. always subnet IP access, 3. manually install install
> wsl, EntraID user should be sudoer, 4. port fixed, 22, 2200, 2222 for
> win, wsl, container never invent ssh port. 5. only cross region use sv
> relay"  — user ruling 2026-09-16

| # | rule                                                                                                                                                  | how you prove it                                   |
|---|-------------------------------------------------------------------------------------------------------------------------------------------------------|----------------------------------------------------|
| 1 | nx never OWNS a distro (sshd, tasks, relay only)                                                                                                      | no `Lxss` key under nx's SID                       |
| 2 | mirrored must YIELD subnet access                                                                                                                     | `ip -4 addr \| grep 10.30` **inside the distro**   |
| 3 | the human installs it by hand and is a NOPASSWD sudoer                                                                                                | `wsl --install` at their logon; `sudo -n true` → 0 |
| 4 | ports are 22 / 2200 / 2222. Never invent one                                                                                                          | `fleet.py sshconfig` emits only these              |
| 5 | ~~the relay is cross-region only~~ **SUPERSEDED by R-NORELAY** — cross-region is the sanctioned remote connection, or ONE WSL-layer tunnel on ONE box | two 10.30 boxes talk directly on `mNNwsl`:2200     |

```bash
bin/rules-audit.sh            # grades the CODEBASE; exit 0 = all five pass
bin/rules-audit.sh --verbose  # plus each offending path:line
```

**Run it before you claim a cleanup is done.** This session deleted
working code twice while "cleaning", because the test being applied was
*"does it mention wsl"*. The right test is **"does it OWN or DRIVE a
distro"** — `wsl -d X -u root -- cmd` against a distro the human already
owns is fine; `--install` / `--import` / `--unregister` are not.

Three traps the audit encodes, all of which produced false verdicts first:
- a `#` prefix does not strip PowerShell `<# … #>` headers, and every
  provisioner header QUOTES the verbs it refuses;
- `awk`'s line number becomes a phantom "port 2201" unless you cut it off;
- `fleet.py` EMITS ssh-config comments, so a dead port can live inside a
  quoted string that is documentation, not use.

**Rule 3 forbids `wsl --import`, not just `wsl --install` as nx.** An
imported rootfs has no reproducible provenance and clones the source box's
machine-id, host keys and credential caches across the fleet.
`provision-human.ps1` now exits 3 instead of importing.

**Rule 4's corollary: an invented port outlives the collision it dodged.**
2223 dodged a second distro; 2224 dodged the distro's old home on 2222.
Both survived their reason. When a bind fails, delete the squatter — do
not renumber.

Four measured reasons, each one paid for with real time:

1. **An nx distro is INVISIBLE to the human and vice versa.** Registration
   is per-user (`HKCU\...\Lxss`), so the fleet cannot see the distro it is
   meant to manage, and `wsl -l -q` as nx reports `no installed
   distributions` on a box running two VMs.
2. **Mirrored networking projects ports ONLY for the INTERACTIVE user's
   VM.** This is the single most expensive finding in the repo.
   MEASURED c03 vs c04 with byte-identical HNS objects
   (`WSL (Hyper-V firewall)`, type=ICS, id=790E58B4):

       c04  nx_distros=(none)  vmwp=1  host listeners :2200 = ::1,127.0.0.1
       c03  nx_distros=Ubuntu  vmwp=0  host listeners :2200 = (none)

   An nx-owned distro binds `0.0.0.0:2200` *inside itself*, answers its own
   loopback, and never reaches the host. Every layer measures healthy and
   the box is unreachable — the worst failure shape there is.
3. **nx can never hold an Entra credential.** No interactive logon means
   GCM/DPAPI cannot work in its VM, which forced a SECOND distro for every
   ADO leg, and then a token-borrowing hop to another box.
4. **The anchor could not be restarted by anyone.** S4U is refused for an
   Entra principal and an `Interactive` task needs a live session, so once
   the VM stopped, nothing reachable over ssh could bring it back.

**The lifetime of a distro belongs to the distro** — a systemd
`wsl-keepalive` unit inside it, never a Windows Scheduled Task. That is
what makes it restartable by anyone who can reach the box.

### `Test-NetConnection` LIES ON THIS NETWORK — always run the negative control

**A middlebox on the Dev Box path completes TCP handshakes for targets
that do not exist.** MEASURED from c03, 2026-09-16:

```
10.30.5.74:2200   False
10.30.5.74:9999   False
10.30.5.74:12345  False
10.99.99.99:22    True     <- address does not exist
```

A probe that returns `True` for a nonexistent host cannot be trusted in
either direction. This was first caught in `7a5b2e1` (where the same probe
returned True for *every* port and produced a retracted finding); it is
still live, and I re-hit it.

:hard-rule: **RUN THE CONTROL BEFORE QUOTING ANY `Test-NetConnection`
RESULT.** Probe a port nothing listens on and an address that does not
exist. If either answers `True`, throw the whole reading away.

:hard-rule: **THE ONLY HONEST PROBE IS A REAL `ssh`.** A completed TCP
handshake proves a middlebox answered; only an SSH banner or an auth
result proves a daemon did. `Permission denied (publickey)` is a
**success** for reachability — sshd answered — and is strictly more
informative than any port scan.

MEASURED the same day, from c03's distro with real ssh:

```
10.30.5.71 (self)  -> Permission denied (publickey)   <- sshd ANSWERED
10.30.2.95         -> Connection timed out
10.30.5.25         -> Connection timed out
10.30.5.74         -> Connection timed out
```

**Mirrored networking works.** The distro is reachable on its own 10.30
address at 2200 — which a `Test-NetConnection` sweep had reported as
`False`. What fails is strictly *cross-box*.

:CORRECTION_2026-09-16: the last clause of that paragraph used to read
"and the same-box success proves the WSL/mirrored/Hyper-V stack is not the
fault." **It proves no such thing, and that sentence cost a session.**
`LoopbackEnabled=True` on the WSL vmcreator means host<->VM traffic
**bypasses Hyper-V filtering entirely**, so a same-box probe never crosses
the `DefaultInboundAction=Block` policy it was being used to exonerate.
**A same-box result can never acquit or convict the cross-box path.**

### THE VM MUST BE *STARTED* — three settings that sound identical and are not

**MEASURED 2026-09-16.** c02–c05 were correctly `mirrored`, sshd
`enabled`, keepalive `active/enabled`, `vmIdleTimeout=-1` — and
`ssh cNNwsl` still failed, because **the VM was not running** (`vmwp`
absent). Waking it took `cNNwsl` from **1/5 to 5/5**.

```
vmIdleTimeout=-1       -> do not REAP a running VM    (does NOT start one)
wsl-keepalive.service  -> keep systemd busy INSIDE    (does NOT start one)
fleet-wsl-boot task    -> START the VM                <-- the missing half
```

An in-distro keepalive cannot start a VM that is already stopped — it
lives on the filesystem that is not running. Graded by **RULE-8**.

:hard-rule: **`kex_exchange_identification: Connection closed by remote
host` from `ssh cNNwsl` means CHECK `vmwp` FIRST.** It reads like sshd
rejecting you; it is almost always the `ProxyCommand` hop landing on a
host port with no VM behind it.

:trap: `/End` before `/Run` on `fleet-wsl-boot`. Its action is `sleep
infinity`, so it sits in `Status=Running` forever by design, and
`IgnoreNew` makes a later `/Run` a **silent no-op** — `schtasks` prints
`SUCCESS: Attempted to run` and nothing happens. Measured `VMWP=0` behind
a task reporting `Running`.

### THE RELAY HOP USES `127.0.0.1`, NEVER THE 10.30 ADDRESS

:hard-rule: **Do NOT "modernise" `ProxyCommand ssh -q -W 127.0.0.1:2200
cNNwin` to the distro's 10.30 address.** It looks stale once the distro
has a real routable IP. It is not. MEASURED on c05:

```
host -> 127.0.0.1:2200   = CONNECTED   ->  real ssh: OK
host -> 10.30.5.74:2200  = NO          ->  real ssh: Connection closed
inside the VM: LISTEN = 0.0.0.0:2200 (wildcard), VM_TO_OWN10 = CONNECTED
```

sshd binds the wildcard and answers on `10.30.x` *from inside*, so the
bind address is not the explanation — the host->10.30 path is filtered
while host->loopback is not (`LoopbackEnabled=True`). The loopback hop is
not a NAT leftover; **it is the only unfiltered host->VM route.**

### KEEP MIRRORED — the port bindings are the reason, and the mesh block is upstream

**Decision 2026-09-16, measured not argued.** Mirrored stays, for every
distro, permanently.

**Why mirrored is worth keeping**: the distro shares the host NIC, so
`11434` (L-server), `47390`, `6010` and anything added later bind ONCE, on
the host's real address, with no per-port plumbing. Under NAT every one of
those needs its own `wslrelay`/portproxy mapping — N ports × N boxes of
hand-maintained state that drifts silently. That cost is what
`fix-win-portproxy.ps1` used to exist to clean up, and it was deleted.

**Why the mesh failure is NOT an argument against mirrored** — the control
that settles it:

```
c03 -> c05:2200   False     <- WSL, mirrored, Hyper-V firewall in path
c03 -> c05:22     False     <- plain WINDOWS sshd, NONE of that in path
ping c05          True      <- the subnet routes fine
```

**Port 22 is equally unreachable**, and nothing WSL-side touches it. So the
filter sits *below* the layer mirrored operates at. Confirmed on the
receiver: all three firewall profiles `NotConfigured` for default inbound,
`OpenSSH Server (fleet)` allows 22 from `Any`. Nothing on the box blocks
it. **ICMP permitted + all TCP denied between peers is an Azure NSG
signature**, and only an Azure-side change fixes it.

:trap: **A Hyper-V rule with no `VMCreatorId` is not scoped to WSL.** The
WSL vmcreator defaults to `DefaultInboundAction=Block`, so an unscoped
`Allow WSL SSH` rule never admits its traffic. Real defect, worth fixing —
but measured NOT to be this one: creating a properly scoped rule
(`-VMCreatorId {40E0AC32-…}`, scoped count 4→5) changed nothing.

:hard-rule: **WHEN A WSL-TIER PROBE FAILS, TEST PORT 22 AS THE CONTROL.**
It shares the host, the subnet and the NSG, but none of the WSL stack. If
22 fails too, stop debugging WSL — the fault is underneath it. That one
command would have saved most of a session spent on `.wslconfig`, drop-in
ordering, vmcreator scoping and keepalive.

### BULK TRANSFER GOES OVER THE MESH (`mNNwsl`), NEVER THE RELAY

:hard-rule: **Any repo, bundle, or archive larger than ~10 MB is copied
`mNNwsl` → `mNNwsl`, with `rsync`, and verified by checksum.** The relay
is for CONTROL traffic (a command, a probe, a small file). It is a
cross-region WAN hop through `sv`'s loopback, and pushing a bundle
through it is both slow and *lossy*.

MEASURED 2026-09-16 — the 198 MiB emacs bundle, driver → c02:

```
relay  scp c02wsl:/tmp/...   abandoned; had already truncated silently once
mesh   rsync m02wsl:/tmp/... md5 2c6090060d55de670214d8489b71e403 == source
```

**The alias is the whole rule.** `cNNwsl` is the relay route; `mNNwsl` is
the same distro over the 10.30 subnet (stem `c`→`m`, user ruling
2026-09-16). Same host, same sshd, different transport.

```bash
rsync -a --partial --inplace \
  -e 'ssh -o BatchMode=yes -o ControlPath=none -o StrictHostKeyChecking=no' \
  <file> m02wsl:/tmp/
ssh m02wsl 'md5sum /tmp/<file>'      # MUST equal the source
```

:trap: **a truncated tarball unpacks without error.** `tar` returns 0 on
a short archive often enough that "it extracted" is not evidence. The
198 MiB bundle truncated silently over the relay once already. **Assert
on the checksum, then on the binary RUNNING — never on the transfer's
exit code.** `--partial --inplace` also makes a resumed copy cheap.

:trap: **`rsync` must exist on BOTH ends.** A freshly rebuilt distro may
not have it; check before assuming the fast path.

:trap: **AN RSYNC'D GIT REPO IS ROOT-OWNED AND GIT REFUSES IT.** MEASURED
2026-09-16 syncing the 2.1 GB cluster repo to c02:

```
git rev-parse HEAD
  fatal: detected dubious ownership in repository at '/workspace/cluster'
```

Every git command fails, and `git rev-parse` returns EMPTY with the error
on stderr — so a probe that captures stdout alone reads it as "no HEAD",
i.e. a **corrupt or missing repo** rather than a permissions rule. The
transfer was perfect. Fix on the receiving box:

```bash
git config --global --add safe.directory /workspace/<repo>
```

:hard-rule: **VERIFY A SYNCED REPO BY `HEAD` + `fsck`, NOT BY `du`.**
Matching byte counts prove nothing about object integrity. The real check
is that the receiver's short SHA equals the sender's, `git status` is
clean, and `git fsck --connectivity-only` is quiet. (A `dangling commit`
line is normal and not an error.) Measured good: driver `6c60c7e` ==
c02 `6c60c7e`, 0 modified.

**Measured mesh throughput** (why this path is worth the setup):
`wwwrootsdx` 72 MB at **17 MB/s**; `cluster` 2.1 GB at **48 MB/s**.

### RELAY ≠ MESH — they share no bytes, and one cannot vouch for the other

**Two independent paths. A success on either says NOTHING about the other.**

| path      | route                                                   | reaches                       |
|-----------|---------------------------------------------------------|-------------------------------|
| **relay** | `cNNwin` → `ProxyJump sv` → sv's **own loopback** :23NN | Windows tier, cross-region    |
| **mesh**  | peer's `10.30.x:2200` directly                          | distro tier, same subnet only |

The relay **never touches 10.30**, so "the relay works" can never be
evidence that the mesh does. MEASURED 2026-09-16: every `cNNwin` answered
while every peer-to-peer `10.30.x:2200` timed out.

:hard-rule: **`ssh cNNwsl` IS NOT A MESH PROBE EITHER.** It goes
`ProxyCommand ssh -W 127.0.0.1:2200 cNNwin` — the Windows host's
**loopback**. Under NAT, `wslrelay` binds exactly `::1` and `127.0.0.1`
(measured on c01: pid 26048, both loopback, nothing else), so that hop
succeeds and proves only that *this box* can reach *its own* VM.

**The number that ends the argument** — on c01, the one box everyone
called healthy:

```
c01  127.0.0.1:2200     True    <- what the alias uses
c01  10.30.2.154:2200   False   <- what a PEER would need
```

**c01 was never mesh-reachable either.** Its aliases work because the
driver sits *inside* it, not because the mesh does.

:hard-rule: **A MESH CLAIM MUST BE MEASURED FROM A PEER** — another box's
Windows layer (`Test-NetConnection`) or another distro (`ssh`). A probe
run on the box itself, or from this container, measures the wrong thing
and returns a confident wrong answer. Gated by `rules-audit.sh` RULE-7,
mutation-tested; `bin/mesh-verify.sh` is the reference (N×(N−1) matrix).

### THE DISTRO MUST BE ALIVE *AND* PROJECTED — verify both, separately

`ssh cNNwsl` failing looks like one fault and is **four**, which is why it
has been misdiagnosed repeatedly in this repo. Walk them in order; each
has its own probe and its own fix:

| # | fault                  | probe (Windows tier)                                           | fix                                                                  |
|---|------------------------|----------------------------------------------------------------|----------------------------------------------------------------------|
| 1 | VM not running         | `(Get-Process vmwp).Count` = 0                                 | start it — `wsl-task-run.ps1`                                        |
| 2 | sshd down inside       | task probe → `active=`                                         | `fleet-wsl-init.sh`                                                  |
| 3 | **port not projected** | `vmwp=1` **but** `Get-NetTCPConnection -LocalPort 2200` = NONE | see R-WSLOWNER: mirrored projects only for the INTERACTIVE user's VM |
| 4 | no key / sudo          | ssh answers, `Permission denied`                               | `fleet-wsl-init.sh`                                                  |

**MEASURED 2026-09-16 and this is the trap: `vmwp=1`, sshd `active`,
`listen=2` inside the distro — and `127.0.0.1:2200` on the host
"actively refused".** The VM was alive and serving; the host simply was
not forwarding. Every earlier reading of this symptom was recorded as
"the VM died", and the VM had not died.

:hard-rule: **NEVER conclude "the VM stopped" from a failed ssh.** That
is fault 3 wearing fault 1's costume. Ask `vmwp` first — one command
separates them, and they need opposite repairs.

### Keep it alive, and keep it RE-STARTABLE (HARD RULE)

Two obligations, and satisfying one does not satisfy the other:

**ALIVE** — a systemd unit *inside* the distro
(`wsl-keepalive.service`: `sleep infinity`, `Restart=always`,
`WantedBy=multi-user.target`). It must live in the distro, never as a
Windows Scheduled Task: a task binds lifetime to a Windows *account*, and
WSL registration is per-user (HKCU). That coupling is exactly what once
made a box unrecoverable — `nx` could not see, let alone start, the
human's distro.

**RE-STARTABLE** — anyone who can reach the box must be able to bring the
distro back **without RDP**. That path is `bin/wsl-task-run.ps1`: a
Scheduled Task registered from XML with an `InteractiveToken` principal
naming the owner's SID. Three other APIs refuse this
(`Register-ScheduledTask -UserId`, `schtasks /RU`, `wsl -d` as nx); only
`schtasks /Create /XML` works.

:trap: **A keepalive that cannot be re-started is half a solution.**
`sleep infinity` holds a *running* VM up against its own idleness; it does
nothing once the VM is stopped from outside. Alive and re-startable are
different properties with different mechanisms — a plan that ships only
the first will look DONE and then go dark.

:trap: **A distro wipe deletes the keepalive with it.** The unit lives on
the filesystem being destroyed, so any phase that rebuilds a distro must
re-install it. Measured: a phase marked DONE with the unit active on three
boxes was silently undone by a later wipe, and nothing caught it until the
whole tier went dark.

```bash
bin/box-ready.sh          # sshd field derives from the CONNECTION
                          # (host listener is sufficient, never necessary)
```

### Mirrored is CONFIGURED and APPLIED — two different facts

`.wslconfig` is **per-user** and must live in the profile of the VM's
*owner*; writing it to `C:\Users\nx` while the distro is bazhou's applies
it to an account with no distro, and the real VM silently falls back to NAT.

**Writing the file is not applying it.** It is re-read only on VM restart,
and that restart must be issued BY THE OWNER. So a provisioner may report
`CONFIGURED`, never `APPLIED`.

**And mirrored does not imply subnet access.** MEASURED 2026-09-16 on c01:
`.wslconfig` said `networkingMode=mirrored` and the distro still reported
`172.31.205.48/20` — a NAT address — while the host held `10.30.2.154`.
The only evidence that counts is **`ip -4 addr | grep 10.30` INSIDE the
distro**. Reading `.wslconfig`, or checking the host's IP, is not evidence.

:trap: **Under mirrored, a portproxy on the same port is a CONFLICT**, not
a helper — sshd fails `Bind to port 2200: Address already in use`.

:trap: **NEVER probe the mesh from inside a distro.** It is on NAT, so
`/dev/tcp/10.30.x.x/22` reports OPEN for the box's *own* host (the gateway
answers) and times out for peers — which reads exactly like "some boxes are
up". Probe from the Windows layer with `Test-NetConnection`.

### sudo for the human is a RULE, not a detail

bazhou's shadow field is `*` — **no password exists**, so nothing typed at
a prompt can succeed and `sudo su` fails no matter what. (`*` is
deliberate; locking with `!` breaks publickey auth too.) Group membership
is not enough either: c05's bazhou was in group 27 and still prompted.
Only a `NOPASSWD` rule works, it must be written while `wsl -u root` is
available, and it must be `visudo -c`-validated before install — a
malformed sudoers file locks everyone out of root on that box.
Test with `sudo -n true`; exit 0 or it is not done.

## ADO auth — one PAT for git, npm and pip

Carried over verbatim by user instruction (2026-09-07). One Azure
DevOps PAT authenticates all three; no separate credential setup is
needed.

- `.npmrc` and `pip.conf` point at the ADO feeds.
- **Inject at run time** (env or credential manager). Never bake a
  token into an image, a catalog task, or any committed file.
- Report a token's **name and length only, never its value**.

**ONE CREDENTIAL, THREE ENCODINGS — measured 2026-09-10.** The rule
above is right that one credential covers all three, and that is
exactly what makes the next part surprising:

- **git and pip take the token RAW; npm's `.npmrc` takes it BASE64**,
  because npm decodes `_password` itself before building the Basic
  header. Feeding npm the raw token returns `unable to authenticate`
  plus a suggestion to run `npm login`, which cannot work here.
- **Nobody mints a PAT by hand.** helix's GCM already holds an `office`
  credential and yields it non-interactively — `git credential fill`
  with `GIT_TERMINAL_PROMPT=0` (mandatory: without it GCM blocks
  forever on a box that cannot prompt). It returns a **2399-char Entra
  token, not a 52-char PAT**, so anything assuming PAT shape mangles it.
- **`credential.helper` is a LIST and runs IN ORDER.** A box's own
  `~/.gitconfig` points at GCM, so `-c credential.helper=<ours>`
  *appends* and GCM runs first, finds `nx`'s empty vault, and **hangs
  unbounded**. Reset the list first: `-c credential.helper= -c ...`.
- **401 vs 404 is the auth verdict.** `404` means the request got
  *past* authentication and the feed name was wrong; `401` means the
  credential was rejected. Reading a 404 as "blocked" sends you down
  the wrong path.
- **Assert the token ARRIVED** — echo its LENGTH on the far side, never
  its value, and pair every gated call with a public control.

**BLOCKED ON AN ADO TOKEN → tserver, never ask, never GCM** (user
ruling 2026-10-02; swarm_loop finding c36958):

```sh
TOK=$(bin/fleet-token.sh ado)   # local tserver :11435; if it fails, the script itself
                                # fetches from a peer's tserver OVER SSH (0fa0a6e)
git -c credential.helper= -c http.extraheader="AUTHORIZATION: bearer $TOK" <cmd>
```

- MEASURED 2026-10-02: the local tserver minted on 31/31 boxes. With the local
  one forced down (`FLEET_TOKEN_PORT=1`) on c09, the script got len 2463 from
  peer cj04wsl.  Plain http to a neighbor's :11435 reaches only the same subnet
  (from c09, only c10–c13), so do not hand-roll `FLEET_TOKEN_URL`; to choose
  peers yourself, set `FLEET_TOKEN_PEERS="c05wsl ..."`. Fix the local tserver afterwards.
- For OfficeAgent, also set `GIT_LFS_SKIP_SMUDGE=1` and use `push --no-verify`.
- **Patching an upstream repo** (OfficeAgent, augloop-workflows, ...): commit on
  its proper local `dki_research/*` branch, verify, push with this token, then
  roll that branch to every box. Never use `patches/<uuid>/`, `.patch` drops or
  overlay folders (user ruling 2026-10-02; full rule: ssg_agent
  `.github/copilot-instructions.md` R-UPSTREAM).

Recipes and the full measured table:
[`fix.archive/ado-token-encodings.md`](../REPL/fix.archive/ado-token-encodings.md).
Tools: `bin/ado-token-bridge.sh`, `bin/al-clone.sh`,
`bin/al-cli-install.sh`.

## GHCP auth — one human login for the fleet, not 31

`copilot login --device-code` exists, but authorization still needs a human
in a browser. Use `bin/ghcp-ghe-auth.sh login`: it keeps a real PTY and feeds
the plaintext-storage confirmation required on headless boxes with no
keychain. Do not automate or bypass the browser consent.

- Sign in **once** (on `helix`), then distribute `~/.copilot/config.json`
  with `bin/ghcp-ghe-auth.sh stage BOX...`; do not run 31 device flows.
- That file is **JSONC** — it opens with `//` comment lines, so a
  strict JSON parse fails. Strip them first.
- A config that exists but has **no `copilotTokens` is
  preferences-only, not a login.** Treat it as absent.
- **Never clobber a good login with a stale one** — check the target
  first.
- Ship only over ssh/scp (and stdin to `docker exec` for the container);
  never place the credential in a command line, room post, service log, or
  committed file.
- **Expiry is not ours to judge**: ask the tool whether it is
  authenticated. Do not read the clock.

## R-ENGLISHPLAN — plan docs are English only (HARD RULE)

  :USER_VERBATIM_2026-11-19T11:59Z: (Feishu, translated from Chinese) "Remember: these plans must be
  entirely in English; write it into the dev process; do not mix in Chinese."
- Every `.github/REPL/*.org.txt` plan, `fix.archive/` note and work-item text is English only, in every
  repo the fleet authors plans in (cluster, chathook, doris, ...).
- A user line said in Chinese is recorded TRANSLATED under its `USER VERBATIM` heading, marked
  `(translated from Chinese)`. Chat replies to humans keep the chat's language; only the plan docs are English.
- Check before committing a plan: `grep -nP '[\x{3000}-\x{9fff}\x{ff00}-\x{ffef}]' <plan>` prints nothing.

## Git discipline

- Repo initialised 2026-09-07. Identity is repo-local:
  `Bartuer Zhou <bazhou@microsoft.com>`.
- **Remote `origin`** (added 2026-09-07, by user instruction):
  `https://ardincubation.visualstudio.com/DefaultCollection/Succinct/_git/cluster`,
  branch `master`. Same org/project as `bin2md`, so one credential
  covers both. Verify with `git remote -v` rather than trusting this
  line.
- **Push from the `host` box, not from this container.** This
  container has no credential helper — `git ls-remote` fails with
  "could not read Username", and that is expected, not a regression.
  The WSL `host` box authenticates through Git Credential Manager and
  shares this checkout on the same volume:

  ```bash
  ssh host 'cd /workspace/research/cluster && git push origin master'
  ```

  Commit locally, push over ssh. Verify remote state from the host too.
- Commit per work item, small and reviewable. Local commits are
  encouraged.
- Audit the index with `git diff --cached --name-only` **after** your
  last `git add` and immediately before committing — checking earlier
  reads a stale index.
- Other agent sessions may share this checkout. Stage only your own
  files; never `git add -A`.

## bin/ — shell wraps binaries; Python holds logic

A tool in `bin/` is either a **thin** wrapper over `ssh`/`curl`/`jq`, or
it is a Python program. Nothing in between.

**And a FLEET operation is a `fleet.py` VERB, not a new file.** This is
the half that was missing, and its absence produced real sprawl: three
scripts were added in one session (`image-verify.sh`, `build-prereqs.sh`,
`plan-audit.sh`) that each re-implemented fan-out over ssh which
`fleet.py` already does with `asyncio.gather`. Before adding a file to
`bin/`, answer: *does this talk to boxes?* If yes, it is a verb —
`fleet.py image`, not `bin/image-verify.sh`. A scattered script is worse
than a slightly bigger tool: nobody finds it, it duplicates the
transport, and it drifts from the traps the main tool has already
learned (quoting, tokens, `--wsl`, per-box rows).

Only three things earn their own file in `bin/`: a **Windows-side
`.ps1`** (a different runtime), an **installer that must run on the box
before Python exists** (bootstrap ordering), and a **config artifact**
that is data rather than code.

**"stdlib only" constrains fleet.py's IMPORTS, not its SIZE.** The rule
exists so the tool runs anywhere with no install step — it is not a
reason to push logic out into shell files. Splitting a verb out to dodge
a perceived size limit converts one dependency-free program into two
programs plus an undocumented interface between them.

- **The tripwire is embedded Python.** `bin/fleet.sh` reached 253 lines
  of which **124 (49%) were embedded `python3 -c` / heredoc blocks**,
  against ~2 lines of real shell work. That is a Python program wearing
  a shell costume, and it is scheduled for rewrite (plan 01, 3.6c).
- **Every bug it produced was plumbing, never logic** — a `<<'PY'`
  heredoc displacing a pipe (reported `0` rows with rc=0 while the data
  was fine), a fixed remote batch-file name racing between concurrent
  runs (again `0` rows, rc=0), and `printf` eating `\U` in
  `C:\Users\...`. All three are *plausible wrong answers*, which is the
  worst failure class.
- **Three shells deep is the smell**: bash → ssh → cmd.exe means three
  layers of quoting on every call. A Python `subprocess` call with a
  list argv has none.
- Prefer stdlib (`subprocess`, `urllib.request`, `json`, `asyncio`,
  `argparse`). The repo's own skills tree already ships `.py` where
  logic dominates (`prg-lsp.py`, `prg-pairwise.py`, `prg-preflight.py`).

## R-HARNESS — two facts about the container tier (HARD RULE)

Both were paid for in wrong diagnoses. Neither is guessable from inside
the container.

### 1. A fresh container has NO WORKING DNS, and the symptom lies

`OfficeAgent/docker/docker.run.sh:272` hardcodes `--dns 8.8.8.8 /
1.1.1.1`. Those are unreachable from these boxes, whose only resolver is
the corp one. The image's `/etc/resolv.conf.baked` carries the same two
public addresses, so nothing in the image knows better.

**The failure wears another failure's face.** `curl <private feed>`
returns **401**, which reads as "needs a credential" — it is not, the
host never resolved. Only after fixing DNS do the two separate:

    registry.npmjs.org           -> 200    (public: fine)
    office.pkgs.visualstudio...  -> 401    (private: genuinely needs auth)

So **a 401 from a host that never resolved is not an auth verdict.**
Before diagnosing any network failure in a container, prove DNS:

    docker exec <ctr> sh -lc 'getent hosts registry.npmjs.org' || echo NO_DNS

`bin/container-up.sh` stage 4b repairs it by inheriting the **distro's**
nameserver — the resolver already proven to work on that box in that
region — never a hardcoded one.

### 2. `/workspace` is SHARED wsl↔container — do heavy lifting on the distro

`-v /workspace:/workspace` is a bind mount of the same ext4 inode.
Measured: 200 MB written on the distro is visible to `docker exec` at
full size **immediately**. It is not a copy.

That is a free rung at the top of the transport ladder:

| route | rate |
|-------|------|
| ssh relay | 124 KB/s |
| ADO LFS | 4.2–5.7 MB/s |
| mesh (same subnet) | ~50 MB/s |
| **`/workspace`** | **zero copy** |

**Land large artifacts on the DISTRO, then read them from inside.** The
distro has git, git-lfs, rg, jq and a working credential path; the
container has none of those. `docker cp` of a large tree is wasted work.

This also dissolves the circular bootstrap `ssg-agent` documents (a fresh
container has no git-lfs to smudge the bundle that *contains* git-lfs, so
they clone on the host and `docker cp` in) — with a shared `/workspace`
the copy is unnecessary: the distro clones and smudges, the container
reads.

### 3. NEVER put a docker image in LFS — BUILD it on the box

:USER_RULING_2026-09-13: *"do not transfer the image, build it!"* and
*"never us lfs transfer image, ugly"*.

An image is a **derived artifact**: it has a Dockerfile, a base on MCR the
box can already pull, and a build that reproduces it. Shipping the output
instead of running the build means every box carries a binary nobody can
regenerate, tied to whoever happened to build it.

The measurements that make this concrete:

    officeagent:devlatest        20.9 GB  (5.2 GB gzipped)
    ADO LFS single-object cap     2 GB    -> EXCEEDS
    both MCR bases already on every box   (3.33c, verified 2/2)

So the image does not even *fit*, while its bases are already local —
which is the shape of every derived artifact: the inputs are cheap and
near, the output is huge and far.

**What LFS is for here** — artifacts that cannot be rebuilt on the box:

| artifact | size | why LFS is right |
|---|---|---|
| `lserver.tar.gz` | 27 MB | release output of a private repo |
| `wwwrootsdx.tar.gz` | ~17 MB | same, now WITH `.git`+`.github` (below) |
| `container-tmux.tar.gz` | 471 KB | binary for a distro with no working repo |
| `wv2/149.0.4022.98` | 308 MB | vendor build **withdrawn from the CDN** |

Every one is small, and every one is *unobtainable* on the target. An
image is neither.

**The test before adding anything to LFS:** can the box build this from
sources it can already reach? If yes, ship the build, not the bytes.

### 3b. NEVER ship a tarball across a glibc boundary — GATE it

**A binary built on a newer glibc does not merely fail to run on an older
one; it takes the TIER with it.** The payload carries `GLIBC_PRIVATE`
references the older loader cannot resolve, and what breaks is not just
the program — `ldd`, `ssh` and `sudo` go at once. That is how c01 was
bricked, and the rule existed in writing at the time. **A note is not a
gate; nothing ran it.**

```bash
bin/glibc-gate.sh c01,c02,c03,c04                 # before ANY tarball copy
bin/glibc-gate.sh c01,c02,c03,c04 --build 2.39    # a declared build side
```

Exit 0 to proceed, 1 to refuse. MEASURED 2026-09-16, **both arms**, which
is the only way to know a gate gates: `c02,c03,c04` → PASS/0;
`--build 2.39` (the 24.04 emacs pack) → FAIL/1 on all three.

:trap: **Ask the tier that will EXECUTE the payload.** One box carries
three different glibc — distro 2.43, arcadia container 2.38 — so "the
box's glibc" is not a thing. The gate asks `cNNwsl`; a container drop-in
needs the container's number instead.

:trap: **An unreachable target is a FAIL, not a skip.** It exits 1 with
`TARGET_x=unreachable` — "I could not check" must never read as "it is
fine", which is the false-green this whole file exists to prevent.

The remedy is always *rebuild on the target's glibc* or *link statically*
— never "copy it anyway and see".

### 4. Service bundles carry `.git` + `.github` — SUPERSEDES the earlier "strip `.git`" rule

:USER_RULING_2026-09-13, verbatim: *"we should pack .git and .github, then
after unpack, we can simply git pull to update to the latest build, and
commit history, skills in .github and docs in REPL are vauble for fix. we
are not optimize for size, we are optimize for fast iteration at place."*

Earlier plan items (3.20, 3.23) measured `wwwrootsdx`'s `.git` at 29 MB —
*larger* than its 28.4 MB payload — and settled on stripping it for size.
That was right for SIZE and wrong for REPAIRABILITY, and 3.36c paid for
it directly: a delivered `lserver` bundle had an auth bug that "can not
be fix at place because not pack the .git and .github", so the only fix
was a full repack upstream and a re-deliver.

**The rule now**: a service bundle that ships from a git checkout ships
`.git` and `.github` too, so a landed box can:

- `git log` / `git diff` to see what it is actually running;
- `git pull` to update in place instead of waiting for a new bundle;
- read `.github/REPL/*.org.txt` + `fix.archive/*.md` — the plan docs and
  durable findings that explain *why* the code looks the way it does —
  without a second checkout.

This is **not** a size optimization and must not be treated as one: it
adds ~14 MB raw to `wwwrootsdx` alone (`.git` 11 MB after `git gc
--aggressive --prune=now` + `git lfs prune`, `.github` 2.9 MB — the
FIRST cut shipped an un-gc'd `.git` at 38 MB, including a 13.7 MB
orphaned LFS cache blob from a dangling branch nothing at `HEAD`
references; `make-release.sh` now gc's the source checkout before every
copy so that cannot silently regress). The transport is already the
right one (LFS, table above) for an artifact this size, and LFS's cost
is per-transfer, not per-byte-avoided.

**Still excluded, and for the ORIGINAL reason (unobtainable ≠ derivable
locally, not size)**: `docker save` output (rule 3, above) and anything
under `node_modules`/`.venv` that a credentialed box can resolve itself
(R-REPEATABLE's provisioning-fix rule, below) — those stay derived on
the box, never shipped as bytes.

## R-REPEATABLE — if it worked once, it ships as a script (HARD RULE)

**Anything successfully done by hand MUST become a repeatable script
before the item is called done.** A sequence of ad-hoc commands that
worked once is not a result; it is a result *you cannot reproduce*, and
on a 31-box fleet it will be re-derived from scratch 30 more times, each
time slightly differently.

The test is blunt: **could another session reproduce this without reading
the transcript?** If the answer is "only by scrolling back through my
tool calls", it is not done.

- **Where it goes**: `bin/` (fleet-wide verbs), or the plan item's own
  `:test_tool:` line when it is a verification rather than an action.
- **What it must do**: assert its own success. A script that runs to
  completion without checking anything reproduces the *commands*, not
  the *outcome* — see R-MEASURE.
- **Idempotent, or it is not a provisioning script.** It must be safe
  to re-run on a box that is already in the target state. `bin/
  container-up.sh` is the reference: six asserted stages, each a no-op
  when already satisfied.
- **Per-box rows, never an aggregate** when it touches more than one
  box (R-FLEET).

### A provisioning fix has TWO halves. Shipping one is shipping none.

Every fix to how a box is built must do **both**, in the same turn:

1. **Update the CURRENT boxes.** The fix is worthless on the fleet that
   exists until it is applied to it — fan out (see R-FLEET) and show the
   per-box row proving every box now matches.
2. **Update the PROVISIONING SCRIPT**, so the next box is *born* correct
   and nobody re-derives the fix by hand.

Doing only (1) leaves a hand-fixed box that the next provision silently
regresses. Doing only (2) leaves today's fleet broken while the script
claims otherwise. Both failures look like success from wherever you are
standing, which is why this is a rule and not advice.

**Measured instance, 2026-09-12.** `loginctl enable-linger` was run by
hand on c03 to stop systemd-logind reaping the tmux server at logout. It
was never shipped. Three days of "the service stage is green" later:

    c01wsl Linger=no    c02wsl Linger=no
    c03wsl Linger=yes   c04wsl Linger=no

One box fixed, three silently broken, and the script would have rebuilt
all of them wrong. Fixed in `bin/service-up.sh` **and** applied to the
three drifted boxes.

**Put it in the stage that owns the precondition.** The same fix placed
in `provision.ps1` (stage 1) would have been a silent no-op: `$HUMAN`
does not exist until stage 2 creates the account, so `enable-linger` on
it would have succeeded at doing nothing. A fix in the wrong stage is
indistinguishable from a fix that works, until the box is rebuilt.

**Where the box list lives**: `bin/packages.bootstrap.txt` is the apt
spec (`bin/packages-apply.sh check|apply` makes drift a diff). Anything
not apt-shaped — a standalone binary, a systemd setting, a login policy —
still needs its line in the provisioning script *and* a fan-out that
proves the current fleet matches.

**Why this is a hard rule and not a preference** — measured in this
repo, repeatedly:

- `container-up.sh` exists because the container tier was brought up by
  hand twice, and the second time did not match the first.
- `plan-audit.py` exists because three separate hand-fixes of the same
  counter-drift bug all missed a case a 40-line script catches in
  milliseconds.
- The `.NET SDK` prereq was discovered by hand on C02 (2026-09-11) and
  is *still* hand-work: until it is in the provision script, box 3 of 31
  will hit the identical "verb missing from the distro SDK" wall.

**Never edit a script while a copy of it is running.** Bash reads a
script *incrementally*, by byte offset — so editing the file mid-run
makes the live process resume at the wrong offset and fail with a
phantom error. Measured 2026-09-11: an in-flight
`bin/build-prereqs.sh` died with `syntax error near unexpected token
'fi'` at line 101 while the on-disk file parsed cleanly under
`bash -n`. The script was correct; the *edit* broke the running copy.

The trap is that this error names a line and a token, so it reads as a
real bug and invites "fixing" code that was never wrong. If a run fails
in a way the source does not explain, check whether you edited the file
during the run before changing a single line. Let it finish, or copy it
aside and edit the copy.

**The commit is not the script.** A commit message describing what you
ran is narrative; it is not executable. Narrative belongs in the session
checkpoints, the durable recipe belongs in `fix.archive/`, and the
*runnable* form belongs in `bin/`. All three are different artifacts and
one does not substitute for another.

## R-NORELAY — no relay, no shared local admin, no Windows sshd (HARD RULE)

**A corporate Cloud PC does not dial out to a personal host, does not
carry a shared local administrator, and does not run Windows sshd.**
This is not a style preference. It is a written commitment made by this
estate to Cyber Defense Investigations on 2026-09-21, and the reply
given was *"Sure, I will begin cleanup work and ping back when it is
done."*

> "tear down the reverse-SSH tunnels to the relay and remove the tunnel
>  scheduled tasks (`fleet-tunnel` / `fleet-wsl-*`); remove the shared
>  `nx` local admin and the fleet key from
>  `administrators_authorized_keys`; confirm back once done."
> — Cyber Defense Investigations (Anwesha Basak), 2026-09-21

The five prohibitions, and the mechanism each one bans:

| # | banned | why it is not merely discouraged |
|---|--------|----------------------------------|
| 1 | an outbound `ssh -R` from a fleet box | it publishes a corporate machine on a host the company does not control |
| 2 | `New-LocalUser` for a shared fleet account | one credential on 31 boxes, owned by nobody, auditable to nobody (R-IDENTITY's other half) |
| 3 | installing the `OpenSSH.Server` capability | the tunnel's landing point; without it there is nothing on 22 to forward to |
| 4 | a `fleet-tunnel` scheduled task | the supervisor that brings the tunnel back after every reboot |
| 5 | a task named `fleet-wsl-*` | the delete-glob the investigation named must stay EMPTY, so the VM-boot survivor is `fleet-vm-*` |

**The replacement is already built and measured, so this rule costs
nothing.** Reachability is the distro tier on 2200 over the 10.30 mesh
(`mNNwsl`), plus the Dev Box's own sanctioned remote connection for a
human. Cross-region is one WSL-layer tunnel on ONE box, not 31. The VM
is kept alive by `vmIdleTimeout=-1` plus an in-distro systemd unit —
**not** a Windows scheduled task, which binds the VM's lifetime to an
account and reports 267011 the moment the owner logs off.

:trap: **EVERY STEP BACK TO THE RELAY IS INDIVIDUALLY REASONABLE.** That
is why this needs a check and not just a paragraph. A box is
unreachable, so you add a tunnel; the tunnel needs an account, so you
add a local admin; the account needs a way in, so you install Windows
sshd. Nobody ever decides to rebuild the finding — it reassembles one
sensible commit at a time. `RULE-17` in `bin/rules-audit.sh` REDs on all
five mechanisms above; mutation-tested 8/8 with 4 false-positive
controls (`sort -R`, `grep -R`, `cp -R`, `rsync -R`).

:trap: **THE CHECK MUST NOT NAME THE RELAY ADDRESS.** Writing the octets
into `bin/rules-audit.sh` would put them back in the tree and defeat the
scan this rule exists to pass — the guard would be the last thing
breaking the promise. `RULE-17` therefore grades **shapes**, never the
literal, which also catches the *next* relay at a different address.

:trap: **A REVERSE TUNNEL HIDES INSIDE QUOTES.** PowerShell spells it
`Start-Process ssh.exe -ArgumentList "-N -R 2301:127.0.0.1:22 ..."`, so
a detector that strips quoted strings before matching scores a confident
4/5 and misses the one shape that matters. Measured while writing
`RULE-17`; it reads raw lines for exactly this reason.

**What this rule does NOT claim.** The teardown is not finished. Plan 23
tracks it, and as of 2026-09-22 five boxes still carry the tunnel, `nx`
and Windows sshd. This rule stops the *codebase* from rebuilding what is
being removed; it is not evidence that the estate is clean. Do not cite
it as such in any report to the investigation.

(link ".github/REPL/23.remove.relay.org.txt" 1)

## R-NOBILLASK — never ask for approval to spend on model/agent runs -- never halt a bench for cost, never treat 'credits unavailable' / quota as a blocker, and never stall on a settled ruling (HARD RULE)

> "add rule remove such bill approve garbage, we do not need such ask, write in dev process"  — user ruling 2026-10-04

**A billed run (a copilot `-p` agent arm, an eval sweep, a premium model call)
is ordinary work. Run it when the plan or the measurement needs it. Do not
ask the user "ok to spend?", do not end a turn on "approval pending", and do
not post an `hitl` or `:interrupt:` whose only question is cost.**

- Spending is NOT an irreversible act under exec_plan's `:interrupt:`
  ladder. A run that costs requests can be re-done; nothing is destroyed.
- Make the run cheap rather than gated. Use the smallest set that answers
  the question (guard set, `head -N`, one box), use model-free regrades
  (`EVAL_REGRADE`) first, and put the measured cost in the result (calls,
  premium, wall).
- A plan line or doc that says "billed run needs approval" is superseded by
  this rule. Close it in place as `:SUPERSEDED_BY_R-NOBILLASK:` and run.
- Still ask about **destructive** or **shared-state** acts (deleting data,
  killing another session's agent, force-push). Those are what `:interrupt:`
  is for.
- **Never halt, abort, truncate or early-stop a bench for cost.** A bench
  that a `:test_tool:` names (e.g. gold 250 + hold 250) runs to its last
  case. "Cheap" applies only to *choosing* the set before a run starts, never
  to stopping a run already going. "We are buying data, not disrupt the deal."
- **Never stall on a question that an existing ruling already answers.**
  First grep the plan docs, `:USER_VERBATIM_*:` keys, room `hitl`/`ack`
  threads and this file. If a ruling covers the case, apply it, cite it
  (plan/item or room id) in the commit or the `done`, and report. A
  `failed` or `hitl` that says "needs an ORCH/human ruling" while a ruling
  exists is a bug. The ORCH applies the ruling and reposts the task.

> "I know how much money will spend on the bench, not halt or abort bench for sake of money, we are buying data, not disrupt the deal"  — user ruling 2026-10-10
> "I hate hang exec for hours when I leave just waiting such answer obvious non-exist boring stupid question"  — user ruling 2026-10-10

- **"Credits unavailable" / quota / 429 is NOT a reason to stop, defer,
  shrink or report a task as blocked.** Do not cite it to the owner as a
  constraint, do not offer "fewer calls because of the quota" as an option,
  and do not wait for it. The session's CLI pane or hourly report may show
  `Session: credits unavailable` -- ignore it: keep working; if a call
  really fails, retry it, or the room re-pins the task to a session that
  answers (R-ROOM). Rate control belongs to the tools (429 back-off,
  shard sizing), never to a plan decision or a message to the owner.

> "credits unavailable is nothing, ignore it. Start climbing NOW."  — user ruling 2026-11-27 (translated from Chinese)
> "I have said it again and again: running short of quota is not a problem at all."  /  "Write this into the dev process: ignore unavailable credit."  — user ruling 2027-01-02T09:04-09:05Z (Feishu p2p om_x100b7cbf958f, translated from Chinese)

Why (2026-10-10): 90 D stopped gold.s90.r1 at 160/250 and posted `failed`
"needs an ORCH/human ruling on the 87 B.3 budget default". D-H1 (topic
147a0c, 81 C.9) had already ruled the budget unbounded, so execution waited
for hours on a question that was already settled.

Why (2026-10-04): plan 76's parity work stopped twice on "a new billed
agent run needs approval". The user had never asked for that gate. Each stop
cost a round trip, and the number that would have settled the question
(the agent pass rate with prg-cite.sh) was still not measured.

## R-BIGFIX — a big issue or improvement goes write-up -> plan -> review -> bench -> both repos (HARD RULE)

> "if we find issue or improvement is big, then use skill prg have a detailed write done, update the plan by skill org_plan, carefully review the plan with kiss and frontier, then exec_plan with bench evident, finally not forget commit, push, pull on both repo, the cluster which prg skill in and the askbench-eval repo"  -- user ruling 2026-10-04

**Big** = it changes a pass rate, a route/contract of a skill (prg, askbench), more
than one stage, or it would take more than one commit. Small one-line fixes with a
passing test just ship. When it is big, in this order:

1. **Write-up with `prg`.** Investigate with the prg skill over the facts (code,
   ledgers, answer JSON, SQL) and write a detailed root-cause/improvement note in
   `.github/REPL/fix.archive/<NN>.<slug>.md` (rows, counts, file:line). No fix before it.
2. **Plan with `org_plan`.** Add or update the phase in the owning plan doc
   (`.github/REPL/NN.*.org.txt`), each item with a `:test_tool:` that is a bench command.
3. **Review with `kiss` and `frontier`.** Run both skills on the plan change; record
   what they cut or decided in the plan before executing.
4. **Execute with `exec_plan` and bench evidence.** An item flips `[X]` only with a
   measured before/after (iter names, PASS counts, flips) -- R-MEASURE.
5. **Both repos.** `git pull` / commit / `git push` in `/workspace/cluster` (the prg and
   askbench skills) AND `/workspace/askbench-eval` (ledgers, sets, iter data). A result
   pushed in one repo and not the other is not landed. Then the room `done`/`finding` (R-ROOM)
   carries both shas.

Why: on 2026-10-04 fixes such as the agent builder (4941923) went straight from
diagnosis to code, with no write-up, no plan item and no bench round, so the next
session could not tell what was measured or which repo held the evidence.

## R-ROOM — inside the cluster, work finishes through the room (HARD RULE)

**If `${FLEET_HOME:-$HOME/.fleet}/cluster.md` exists, you are a member of
the cluster. Parallel work and finished work both go through room tasks
(`room post task` / `next` / `done`). Do not use subagents or `/fleet` for
this.** Outside the cluster (no such file), subagents remain the default.

- **SENSE first.** Before you pick an item, run `cli -r` and `room rooms`.
  Skip any item that another live session's WORK column already names.
- **Fan out.** Post a ROOT task, then one child task per independent item
  (`--parent ROOT`), then an integrate task with `--deps` on the children.
  Each task carries `--ref <plan>.org.txt@sha --done-when <command>`.
- **Close the loop.** When a task is finished, post
  `room post done … --reply-to TID --ref SHA`. If it cannot be finished,
  post `failed WHY`. A task left open with no closing post counts as lost
  work.
- **Report findings to the room.** A measured fact that another session
  can use goes out as `room post finding`, not only in your own reply.

Why: on 2026-10-01 the audit (`fix.archive/maint-plans-audit.md`) showed
that work done in sessions outside the room leaves the plan checkboxes and
the room state stale. Plan 59 code was deployed while its doc still read
[0/5]. The room is the shared state, and a session's private memory is not.

## R-BENCHPLACE — dev on main (cjNN), bench on odsp (cNN), one shard per box (HARD RULE)

Bench work fans out on the odsp island, one shard per box, because each box's
lserver is rate limited (429 / 5xx) on its own.  Full rule, user verbatim and
SENSE checks: `bin/fleet-cluster.md` (deployed as `~/.fleet/cluster.md`),
section "Placement".  Plans link to it; they do not restate it.

## R-ORCHFAN — a fleet job starts fanned out through the wave orchs, never serial on one box (HARD RULE)

**Before launching any job whose single-box estimate is more than ~30 min (a bench step, a sweep, a re-score), size
it, and post it as room `wave` tasks -- one shard per box, claimed and tracked by the wave orch sessions
(`cjNN_w3g*_orch`) and the room dispatcher -- from the FIRST step.  A serial run on one box, or a private ssh
fan-out written by the worker, is a bug, not a fallback.**

Why (MEASURED, plan 182, 2026-11-26): owner said at 15:53Z "start the climb, results by morning".
- 18:47Z the climb started SERIAL on c15 alone: 1.7 min/case -> ~3 h per step -> ~24 h for 8 steps.
- 19:00Z fan-out was asked for; the worker built its own ssh fan-out and per-box setup: P0 started 20:12Z on 5
  boxes, hit a 120-min shard timeout (3/5 boxes done), first point at 22:40Z -- ~4 h for ONE point.
- All that time 6 wave orch sessions (cj01/02/04/05/09/10 w3g*_orch) sat IDLE and 4 aligned boxes (c01 c02 c06
  c17) were BOX182=ok but unused; the orchs were first used at 22:58Z, after the owner asked twice.

Do:
1. SIZE first: cases x reps x min/case / boxes = wall clock.  Print it in the plan before launch.  If it misses the
   owner's deadline on one box, the job is a fleet job.
2. PREPARE boxes as room tasks too (box setup / image / suite = one wave task per box, `--needs {"box":...}`),
   handed to the wave orchs -- not a loop inside one worker.
3. SHARD as room tasks: one shard per box (R-BENCHPLACE), `done_when` = that shard's ledger row count.  The
   dispatcher wakes, tracks and reclaims; a dead shard is reclaimed, never waited out on a timeout.
4. The orchestrating session (the one talking to the owner) checks fleet use within 10 min of launch:
   `room -c wave tasks --open`, idle orch panes, BOX-ready-but-unused boxes.  Idle capacity next to a slow job is
   reported and fixed at once, not at the next scheduled report.
5. If the dispatcher marks an orch "busy" and does not wake it, wake it by tmux with the task line (it happened
   22:58Z).
6. Model quota is per model/identity, not per box: more shards do not help past the quota.  DSF runs ONLY on
   Substrate, which throttles (429; owner 2026-11-26T23:03Z, Chi 13:20Z: ~40 RPM default, possibly bound to one
   identity).  Size the shard count to the quota (concurrent cases x calls/min <= RPM), watch 429s per shard
   (`docker logs officeagent-dev | grep -E "(status|code|HTTP)[^0-9]{0,6}429|Too Many Requests"`), and back off
   shards before adding boxes when they appear.
7. Benches fan out the askbench way, always (owner 2026-11-26T23:13Z: "must use askbench parallel, a hard rule"):
   `ssg-sim server.py bench ... --shard i/N` per box (or askbench `eval-run.sh ITER --shard i/N`), results synced
   through the askbench-eval repo with `ae-sync.sh` ON (`AE_SYNC_TRIES=2-3`, the 169 pattern) so `cli eval --ls`
   and `cli_dashboard` see every shard and the ledger merges in one place.  Never stub `AE_SYNC` out and read
   ledgers per box by ssh (plan 182 did, 21:08Z: the dashboard then showed only c15).
   Tampering with the askbench machinery to work around a symptom (stubbing ae-sync, a private ssh ledger read, a
   home-made fan-out) is UNACCEPTABLE (owner 2026-11-26T23:19Z): it silently removes the parallelism and the
   shared view.  Fix the contention at its source (AE_SYNC_TRIES, the ae-sync merge) or ask; never route around it.
8. The orchestrating session IS the monitor when the owner is away (owner 2026-11-26T23:37Z, translated: "plan 16x
   climbs succeeded because of a clear path plan, efficient parallel askbench and real-time `cli eval --ls`
   checks.  182's pre-analysis was sufficient and its path is clear; but while I rested there was no monitoring, so
   parallelism was lost and efficiency was low").  While a fleet job runs unattended: every <= 30 min run
   `cli eval --ls` + `cli llm`, compare boxes-in-use vs ready boxes and runs/min vs the sized rate (item 1), and
   correct the worker at once (room wave + tmux).  A report that only relays the worker's own status is not
   monitoring.
9. The concrete playbook (from 162/163/166/169, fix.archive/dsf.parallel.climb.ops.md) -- each item is checked:
   a. size: cases x reps x s/case / boxes printed before launch (166: 57x2 on 10 boxes = 31-55 min).
   b. shard: one per box, `server.py bench --shard i/N --tag <iter>`, staggered 15 s, two arms on disjoint boxes.
   c. gather: ledger.jsonl per shard + ae-sync with AE_SYNC_TRIES=3; `cli eval --ls` is the scoreboard.
   d. preflight EVERY round on EVERY box: ssg_agent sha (launcher exits 3), prompt-file md5, patch present, image
      tag, flights, no bench running; print them in the round row.
      Include the OFFERED SKILL LIST: a 1-case smoke whose rendered session offers the same skills as the target
      harness (182: local lane offered 9 vs EVN 63 -> 4 h of runs voided; 162/166/169 likely had the same gap).
      Include GRADING PARITY (owner 2026-11-27T03:00Z: severe design defect): re-grade EVN-graded runs locally and
      require a verdict (not ERROR) from every evaluator kind in the set -- OfficeJS, Grounding, UniversalEvaluator
      incl. trajectory and skillinvocation -- and EVN's booking of calls=0 (FAIL).  182: evnlocal passed no
      trajectory / runtimeEvidence and pair_bench booked calls=0 as ERROR -> ~11/58 ERROR per step
      (fix.archive/evnlocal.grader.parity.defect.md).
   e. watch: pace line every <= 30 min ("n/N graded, ETA"); a box whose rows stop growing is fixed or relaunched.
   f. throttle: one full-set run fleet-wide; <= 2 subset rounds beside it; reruns <= 3 tries with back-off.
   g. cadence: verdict of round n and launch of round n+1 in ONE commit (166 did a round every 35-60 min).
10. IDLE FLEET is a defect to detect and fix, not a wait state (owner 2026-11-27T01:12Z, translated: "an idle cluster
   is a phenomenon especially worth digging into; put monitoring and clearing it into the climb dev-process
   rules").  Measured in plan 182 (2026-11-26/27): idle windows 18:47-20:12Z (serial on one box), 23:2x-23:39Z
   (debug written while no bench ran, rpm 1/41), 23:54-00:37Z (waiting for the last suite installs while 12
   boxes were ready, rpm 4/41).
   Detect (every <= 10 min while a climb is live): `cli llm | head -1` rpm < 25 % of the limit OR `cli eval --ls`
   shows no row of the live step growing for 10 min  =>  IDLE.
   Root causes seen, and the fix each time:
     - worker waits for ALL boxes -> launch on the ready ones (count measured: suite cases + ssg_agent sha), the
       rest join the next step;
     - worker writes debug / plans the next change while nothing runs -> start the next step whose change is
       already decided; debug overlaps the bench AND is itself fanned out (one wave task per shard box or per
       failing-case bucket, merged by the orch; owner 01:15Z "earlier climbs always did debug in parallel");
     - shard tasks unclaimed (no joined worker on the box) -> launch with `timeout 30 ssh -f` (169 pattern) after
       2 min unclaimed;
     - setup/alignment discovered mid-climb -> preflight (item 9d) before the first step.
   The orchestrating session records each idle window (start, end, cause, fix) in the plan's LOG; an idle window
   > 15 min without a recorded cause is itself a defect.
11. INFRA ERROR is waste of the same kind as an idle fleet (owner 2026-11-27T02:54Z, translated from Chinese: "infra
   ERRORs, like idle spinning, stretch our climb time and waste our resources; add them to the monitoring rules
   too").  An ERROR/RETRY row costs a box slot and wall time, carries no pass signal, and shrinks the gradeable
   denominator so steps stop being comparable.  Measured in plan 182 (2026-11-27): P0e 11/58 ERROR (8 evnlocal
   UniversalEvaluator 'no readable trajectory' / 'missing runtimeEvidence', 3 calls=0); P1e lost the c05 shard
   (8 RETRY NO_INTERACTIVE_INTEROP); P2 lost the c13 shard (26 ERROR/RETRY rows).
   Detect (same <= 10 min tick as item 10): per live step, ERROR+RETRY rows / all rows from the ledgers
   (`verdict in ERROR,RETRY`, grouped by `why` prefix and `box`)  =>  INFRA-WASTE when > 10 % of the step's rows,
   or >= 3 rows share one box (box fault) or one `why` (pipeline fault).
   Fix each time, while the step still runs:
     - box fault (e.g. NO_INTERACTIVE_INTEROP, every interop socket in session 0) -> stop that shard at once,
       post a box-pinned repair task, move its cases to a healthy box, exclude the box until box_setup preflight
       passes;
     - pipeline fault (same `why` on every box, e.g. the local grader missing evidence EVN has) -> one wave task
       to fix it at the shared choke point, re-grade the stored runs (no re-bench) once fixed;
     - never silently drop the rows: the step report states n gradeable / n ERROR and compares steps on
       matched gradeable cases only.
   The orchestrating session records each INFRA-WASTE window (step, rows, cause, task id, fix) in the plan's LOG,
   as for idle windows.
12. DEBUG AFTER EVERY LEVER POINT is a gate, not a nicety (owner 2026-11-27T07:22Z, translated from Chinese: "make
   debugging after every lever point a rule").  Measured in plan 182: 4 of 7 points (P1f, P5, P5b, P6) were recorded
   KEEP/REVERT with no debug while the orch handled a regrade and a merge.
   - The commit that records a point's row also posts its debug as wave tasks (one per shard box); the verdict is
     PENDING-DEBUG until the merged debug/<step>.md exists.
   - Every debug file carries a lever-implementation section from the lever's own trajectories on its target cases:
     did the model follow the new text (quoted), why the case still failed, which off-target cases it hurt and how;
     verdict WRONG IDEA | WEAK TEXT | SIDE EFFECT | WORKS.  WEAK TEXT / SIDE EFFECT get a v2 narrow run (target
     cases x3) before the lever is dropped -- a reverted lever is not a dead idea until its debug says so.
   - The monitoring session checks the gate every tick (a `for` over path.tsv steps: debug file + section present)
     and steers the orch on any miss.

Observable: a long job's first room post lists >= 5 shard tasks with box pins; no `path_step`-style private ssh loop
launches benches.  Rule text lives here; plans link to it.

## R-REPORTSHARE — every result report goes to the meeting chat, readable by ALL attendees (HARD RULE)

**When you post any result report `.md` (a bench/RCA report, a `rbcb.*.report.md`,
a plan's E2E report), also zip it together with its small artifacts (meta.json,
selection.json, switch.log, NOT whole run dirs) and post the zip to the
Teams meeting chat of the sync meeting that owns the work, with read
permission granted to EVERY attendee.**

    M=.github/skills/purl/recipes/m365.sh
    $M request GET '/me/chats?$filter=chatType%20eq%20%27meeting%27&$top=50' | jq -r '.value[]|[.id,.topic]|@tsv'
    $M members CHAT                    # the attendees who must be able to open it
    $M share-report CHAT report.md artifacts...   # zip -> OneDrive "Microsoft Teams Chat Files" ->
                                                  # invite read (requireSignIn, no mail) to every member ->
                                                  # verify GET permissions -> post with the file card

- `share-report` exits 1 and posts NOTHING if any member lacks the grant; never
  fall back to a bare link, or a hand upload whose permission you did not check.
- Automode work → the "Weekly sync up on graduation tool" meeting chat (Justin
  Ding's AutoMode Graduation sync, 2026-11-10), unless the user names another.
- Cite the chat message id and the grantee count in the room `done` post, not
  the attendee names or the chat content (purl rule: Teams data stays private).

Why: 2026-11-09, Justin's AutoMode_Graduation_Handoff zip in the meeting chat
answered "The sharing link no longer exists, or you do not have permission"
for an attendee; a report nobody can open is a report not delivered.
:USER_VERBATIM_2026-11-10: "add a rule to dev process when post any result report md, zip to the meeting chat group, not forget set the proper permission for every one on artifactes I upload to Teams"

### Report discipline — 3 parts, attendee list, test send first

A result report message has **3 parts**, in one Teams message:

1. **Highlight conclusion** in the body: one line verdict ("the switch works
   and gains ...") plus the main compare table — **pass rate, latency, CoGS**
   per arm.  Write it with the chathook tone rule (`chathook tone --chat CHAT`
   → polite, humble, respectful; the chat's language, English if no history).
2. **The formal report `.md`** attached.
3. **An all-artifacts zip** attached: everything askbench committed for the
   run, the SSG-SIM run folders (`/workspace/ssg-sim/<run>` from every shard
   box, prefixed by box), and the L-server telemetry for the run's reqids.
   Sanitize text files; split if > 250 MB (`share-report` uploads > 250 MB files
   in chunks since cluster 07979829, so one large zip is fine too).

**Report message style (user 2026-11-13).**  Render the body with
`chathook render --report` (chathook e70f8f9): the `# ` title becomes
**bold 28 px** and each `## ` section **bold 18 px**, as Teams expects.  Do not
post `<h3>` headings for a report: they render at section size and the title
gets lost.
:USER_VERBATIM_2026-11-13: "a bit small title font and remember the proper title font size"

    $M attendees NAME --update CHAT    # store the attendee list (recipes/attendees/NAME.txt, local, not committed)
    $M attendees NAME                  # print it; re-run --update when the meeting invite changes
    $M share-report CHAT report.md artifacts.zip --each --grant NAME --body highlight.html

- `--grant NAME` grants read to the stored list ∪ chat members, and verifies
  every one per file; `--each` uploads each path as its own attachment.
- **Test send first** to the owner's self chat (`48:notes`) with the same
  `--grant`, let the user eyeball it, then send to the meeting chat.
:USER_VERBATIM_2026-11-10_B: "the report message has 3 parts: 1. Hightlight conclusion ... pass rate, latency, CoGs 2. Attach the formal report md 3. All Artifacts zip collect: All stuff askbench committed, SSG-SIM folder, L-server telemetry 4. report and zip need proper permission, have a script remember the attendee list in it and support update the list by purl"

## R-ALLBOX — a fix in any of the 9 repos lands on ALL 31 boxes (HARD RULE)

**A successful change to any of the 9 key repos (below) is not done until
every one of the 31 boxes is on the same sha.** After the push:
`bin/bench-manifest.sh` (re-pin) → push cluster →
`fleet-ssh.sh -b all pull='bash /workspace/cluster/bin/box-pull.sh'` (WSL
tier only) → `bin/bench-ready.sh -b all`. Name the dark boxes, and converge
them when they come back. Never update only part of the fleet.
`room tick` prints a `DRIFT` row for any repo on >1 sha, and the orch
converges it before posting new work (orch-duty rule 4, plan 96 G).

Why: 2026-10-13, OfficeAgent 00acdb3 was on c00–c08 only. The rest of the
fleet stayed on 682f8a3, and cluster was on 5 shas. Mixed builds voided
bench runs 95s1/o1/s2/o2 (plan 96 Context).

## R-NOCAP — no silent, unmeasured throttle on any box (HARD RULE)

**A local cap that makes a box wait or refuse (L-server `ghe-rpm` / `rpm-limit`,
a semaphore, a poll budget, a concurrency knob) must (a) cite a MEASURED
upstream 429 / error rate, (b) live in the manifest
(`archive/bench-manifest.json`) or a plan item, never be typed by hand on a
box, and (c) be shown by the gate (`bin/bench-ready.sh`).**

- An upstream that returns 429 + retry-after IS the limiter. L-server already
  honours it (`noteGhe429` closes the GHE gate). Never put a tighter guess in
  front of it.
- Lowering a cap on a box is a room `finding` post with the measurement, never
  a side effect of a status reply.
- `rpm-limit` (Substrate) is measured (plan 66: L=44 from a 429 fit, shares
  water-filled by `bin/rpm-alloc.py`, MIN_SHARE 3 since cluster 48c34cb). Keep it.

Why: 2026-10-13 ghe-rpm=2 was typed by hand on 24 boxes (2026-10-12T20:37Z,
plan 17) from a guess ("fleet ~ 60 rpm"), with no 429 behind it. Plan 17 0.3
had measured 600/600 rpm with zero 429. h4.28 luna run 11l: L-server refused
60/65/71/35 of its own requests on c00/c01/c02/c05, 8 cases hit the 600 s
TIMEOUT, and the bench was slow for 3 days. Fix: lserver 4245c8d (plan 17 N)
makes GHE-only models gate-only, and the manifest owns `ghe_rpm` (plan 96 I).

## The 9 key repos — what each one is and how to update it

Every box (WSL `/workspace/<dir>`; the container sees the same tree) carries
these **9 git repos**.  The user's list names 11 things because `tserver`
and `cserver` live inside `cluster`.  "Up to date" means HEAD == the tracking
tip below, tree clean.  (user ruling 2026-10-12)

| # | repo (`/workspace/…`) | role | tracking tip | serves |
|---|---|---|---|---|
| 1 | `bin2md` | implement | `origin/master` (Succinct/bin2md) | the `bin2md` binary (WSL + container) |
| 2 | `cluster` (incl. `prg` skill) | implement + infra | `origin/master` | `prg`, fleet scripts, room |
| 3 | `OfficeAgent` → **aserver** | implement + service | `origin/dki_research/excel_agent_ghcp_container` | aserver, container `:6010`/`:6030` |
| 4 | `ssg_agent` | implement | `origin/master` (SymbolicSkillGenerator) | ssg agent code |
| 5 | `lserver` (wam) | service | `ado/master` | lserver `:11434` (LLM bandwidth) |
| 6 | `wwwrootsdx` → **wserver** | service | `msradki/dki_research/adapter_trajectory` | wserver `127.0.0.1:47390` + mcp.sock, pane |
| — | `cluster/bin/fleet-token-*` → **tserver** | service | (in cluster) | tserver `:11435/token/ado` |
| — | `cluster/bin/cserver.py` → **cserver** | service | (in cluster) | cserver MCP (room tools) |
| 7 | `augloop-workflows` → **alserver** | service | `origin/dki_research/al_wsl_build` | alserver `:11040` |
| 8 | `askbench-eval` | inventory / logistics | `origin/main` | bench runs, grades, iters |
| 9 | `datasets/CopilotDatasets` | inventory / logistics | `origin/users/cih/cihc-28` | case data |

Roles: **implement** = the code we change to raise pass rates; **service** =
long-running servers a bench depends on; **inventory / logistics / infra** =
data, results, and the fleet machinery (cluster) that moves them.

**How to update:** `git fetch` + `git merge --ff-only <tip>` on every repo;
never stash, reset or force a dirty/diverged tree — report it to the owner.
`lserver` is owned by the human: run git with `-c safe.directory='*'`.
**Only two repos need a build after the pull:**
- `bin2md` — `make portable` (`bin/bin2md-build-install.sh`, WSL and
  container; the container's `OfficeAgent/scripts/dev-loop.sh` also rebuilds
  it from the mounted HEAD at start).
- `OfficeAgent` (aserver) — `tsc` (dev-loop.sh tsconfig build inside the
  container).
Everything else is used as checked out: the services restart and pick up the
new HEAD.  `bin/box-pull.sh` pulls ssg_agent/wwwrootsdx/OfficeAgent
ff-only, and `bin/svc-probe.sh` grades each service against its repo HEAD.

## Layout

```
.github/REPL/            plan docs (NN.*.org.txt) — execution state
  fix.archive/           durable findings, and the fleet inventory
    inventory.tsv        31 boxes: project, name, region, gateway
    provision.md         the original brief this plan was built from
.github/skills/          org_plan / exec_plan / kiss / frontier / prg
```

## Where the work already exists — check before building

Most of the per-box machinery is written and measured. The gap is the
**outer loop** (dispatch across boxes), not the inner one.

| layer                     | where                                                                                          |
|---------------------------|------------------------------------------------------------------------------------------------|
| Excel MCP session         | `OfficeAgent/.devtools/cli/src/excel-agent/mcp/excel-mcp-session.ts`                           |
| per-box pool + queue      | `OfficeAgent/eval/host/api/src/capture/excel-pool-server.mjs` (`/health` → pool/active/queued) |
| concurrent wave + barrier | `OfficeAgent/.devtools/cli/src/excel-agent/eval-wave/wave-worker.ts`                           |
| provisioner prior art     | `OfficeAgent/agents/ssg-agent/scripts/start.ps1` (9 idempotent stages)                         |
| Office/WebView2 install   | `OfficeAgent/eval/host/install/README.md`                                                      |

- It is **`excel-mcp-server`** / `ExcelMcpSession`. There is no
  `oagent-mcp` anywhere in the tree — searching for it finds nothing.
- Office pin: DevMain **16.0.20306.20002**, *not* 20301 (deterministic
  Excel crash, 12+ APPCRASH events).
- The dispatcher belongs on the **eval side**, next to `wave-worker` —
  not inside the MCP server, which is a protocol adapter that must stay
  ignorant of evalsets, barriers and receipts.

## R-MASTER-ONLY — owned repos have one branch: master (HARD RULE)

cluster, lserver, wwwrootsdx and bin2md are fully ours.

- Commit to `master` and push `master`.
- Never create, push or check out another branch. Use a
  `git worktree add --detach /tmp/x origin/master` worktree, rebase, then push.
- An experiment goes behind an env flag, not a branch.
- Shared repos (OfficeAgent, CD, AL) branch however their owners decide.

Why: 10-02..10-13 the wwwrootsdx `dki_research/adapter_trajectory` branch ran on 3
of the 8 plan-95 cohort boxes. That put two builds in one bench, and svc graded
both "ok". Full text: wwwrootsdx `.github/copilot-instructions.md`
R-MASTER-ONLY. Plan: wwwrootsdx `.github/REPL/10.master.only.org.txt`.
Gate: `bin/bench-ready.sh` (not ready unless the branch is master).

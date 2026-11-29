---
name: rea
description: Read a shipped binary/package directly with REA (reverse-engineer-anything, github.com/morluto/rea) -- native ELF/PE/Mach-O, .NET, Android APK, Electron/ASAR/JS trees, firmware, wasm/EVM, SQLite snapshots, HAR/SAZ captures -- and land its Evidence JSON in a folder prg can ask.  Say "rea", "reverse engineer X", "what does this binary/dll/apk do", "read the binary", "decompile". Not for a source repo (use prg).
argument-hint: "PATH [DIR]  |  capabilities"
location: project
---

# rea -- the binary leg of prg

prg reads telemetry -> repo -> source.  purl brings web search/download in as a FOLDER.
rea is the next producer: a binary in, Evidence JSON (observations / derivations /
inferences / unknowns, each with provenance) out, into a folder `bin2md --corpus` reads.

Status: SPIKE (plan 01 Z.1 passed on c05 2026-10-18; producer `rea.sh` = rea plan 02).
Learning + integration design is rea plan 01
(`/workspace/rea/.github/REPL/01.code.reading.org.txt`, room `rea`, odsp island).
Architecture postmortem: `/workspace/rea/.github/REPL/postmortem.md` (plan 01 Phase B).
Integration decision: `/workspace/rea/.github/REPL/fix.archive/rea-prg-integration.md` (Phase C).

## Use today (CLI, no MCP, no engine)

```bash
cd /workspace/rea && npm ci && npm run build:cached     # once per box
R="node /workspace/rea/scripts/rea.mjs"                 # or: npx -y rea-agents@latest
$R capabilities --json                                  # which tools work on THIS box (R-MEASURE)
$R analyze-javascript-application /abs/app_or.asar --json > DIR/app.rea.json
$R inspect-managed-artifact /abs/Assembly.dll --json > DIR/asm.rea.json
$R inspect-sqlite-database ./x.sqlite --json            # needs node >= 24.15 (fleet is 24.14)
```

Big Evidence (hundreds of MB): project before reading -- `rea inspect-analysis-view` (docs/cli.md).

## When to use

- The question is about a shipped artifact (a binary, .dll, .apk, .asar, firmware, a .sqlite
  snapshot) and no source repo answers it: "what does X link", "does X export Y", "which
  modules does this Electron app import".
- Source exists -> prg.  A web page / paper / video -> purl.  rea is the third producer.

## Spike recipe: one binary question through prg (plan 01 Z.1, MEASURED c05)

```bash
S=/workspace/rea/.github/REPL/spike
DIR=$PURL_HOME/rea_bin2md      # never /tmp for real work (purl rule); spike used /tmp/rea01/z1
$S/z1.sh $DIR /usr/local/bin/bin2md /usr/bin/jq    # rea --json -> raw/*.rea.prg.json + CSV -> bin2md --corpus (8 s)
#  tables: linkage (rea section_headers), symbols (rea symbols, 4748 rows),
#          needed/exports (objdump -p / nm -D, labelled "not rea"), manifest (evidence_id, sha256)
/prg ask $DIR "which libraries does bin2md link and which symbols does it export?"
$S/z1.check.sh $PRG_ASK_OUT/answer.json /usr/local/bin/bin2md   # == objdump -p | rg NEEDED -> MATCH
```

Result: bin2md is statically linked -- no .interp/.dynamic/.dynsym (rea Evidence
`ev_e7fed0a7...`), so it links no shared library and exports no dynamic symbol; its .symtab
has 1516 global functions (e.g. sqlite3_*), visible to `objdump -t`, not exported.  Control
/usr/bin/jq: libjq.so.1 libonig.so.5 libc.so.6 = objdump -p, MATCH.

Gaps seen: rea 6.7.0 has no dynamic-section op (no `objdump -p`), so NEEDED/exports come from
a labelled non-rea sibling.  An empty answer is written as a `(none)` row with its reason,
never left out: prg reads a 0-row table as "unknown", not "none".

## CLI fallback (no rea build on the box)

`npx -y rea-agents@latest <op> PATH --format json`; if node/npm is missing too, the plain
`objdump -f/-h/-t/-p` + `nm -D` text is the same raw data rea wraps (rea adds evidence_id, digest,
provenance).  Never install Ghidra/IDA to answer one question.

## Links

- Plan: `/workspace/rea/.github/REPL/01.code.reading.org.txt` (Phase Z = this recipe).
- Integration design (fix.archive): `/workspace/rea/.github/REPL/fix.archive/rea-prg-integration.md`.
- Spike scripts: `/workspace/rea/.github/REPL/spike/{z1.sh,z1.check.sh}`.

## Rules

- Ghidra / IDA / JADX / Binwalk are bring-your-own; none is installed fleet-wide.  Check
  `capabilities` first, do not install engines to answer one question.
- rea's own agent skill (full routing table): `/workspace/rea/.agents/skills/reverse-engineer-anything/SKILL.md`.
- For a complete source repository, use prg, not rea.

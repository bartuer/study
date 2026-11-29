---
name: sql
description: Write correct SQL against a bin2md corpus loaded into SQLite. Use when generating, reviewing, or debugging a query over scanned spreadsheet/document data — especially any query doing arithmetic, comparison, or joins on a mixed TEXT/NUM schema where typed columns still hold unconvertible text.
---

# SQL over a bin2md corpus

`--emit-ddl` declares the type the source declared — measured, **37.2% NUM /
62.8% TEXT** over 209,617 columns — and emission stays lossless, so typed
columns still hold values SQLite will not convert.

> **`--emit-ddl` is DDL-ONLY since 06/3.23.** To build a loadable database
> you must add **`--with-rows`**; without it `sqlite3 db < insert.prg.sql`
> gives **16 tables, 0 rows, exit 0** (verified) — an empty db that looks
> like a clean load. The default exists because rows were 98.40 % of the
> bytes and the DDL alone fits context in 1,222 of 1,222 cases.
>
> **Dates are three kinds, not one** (GUIDE §1b-ii): 12,437 absolute,
> 10 relative durations that **no date function can ever parse**, and 154
> `h:mm:ss` resolvable only by column *name*. All 12,601 are declared
> `TEXT`. Never declare `DATE` — it takes NUMERIC affinity and is lossier
> than TEXT. That single fact drives
every rule here: `CAST` is required on TEXT columns *and* on NUM columns,
because text sorts above every number. The reference material is
[GUIDE.md](GUIDE.md); this file is the operating summary.

## Boundary

- `sql` writes and audits queries against a loaded corpus.
- It does not scan or emit the corpus (`bin2md --emit-ddl [--with-rows]`), discover
  tables and join candidates (`prg/prg-join.sh`), or map a result row
  back to a worksheet cell (`prg/prg-addr.sh`).

## The one rule that outranks the others

**Arithmetic on a TEXT column is silently wrong.** Not just `CAST` —
`SUM`, `AVG` and `TOTAL` apply the same prefix-parsing coercion:

```
cast('1,234'  as real) -> 1.0      -- NOT 1234; looks like a small number
cast('$1,234' as real) -> 0.0
cast('(500)'  as real) -> 0.0      -- accounting negative
cast('45%'    as real) -> 45.0
cast('n/a'    as real) -> 0.0      -- enters AVG() as a real zero
```

This is the **silent-wrong-answer** class: a wrong table name returns zero
rows and looks like an error; a missing conversion returns rows that look
like an answer. Measured: **53.9%** of non-empty cells are numeric-looking
but stored TEXT, and **98.7%** of cases carry at least one column where
TEXT-order disagrees with numeric order.

**Do NOT use `CAST(x AS REAL)` with a `GLOB '[0-9]*'` guard.** That guard
admits `'1,234'` and `'45%'` — the two formats that corrupt the answer —
and rejects only `'(500)'`, which merely zeroes. It is worse than no guard
because it looks like the problem was handled. Use the recipe in
GUIDE.md §1, which is verified against all 14 adversarial inputs.

## Planner rules (prg ask)

`prg ask` reads the block between the markers below into its planner prompt
(prg-ask.sh, plan 107 B.1) and then rewrites every numeric site the model or
agent still writes in `where`/`agg` to `<col>__num` or the GUIDE.md §1 recipe
(`jq/num-rewrite.jq`, B.2; `meta.num_rewrite`, `PRG_ASK_NUM_REWRITE=0` = off)
-- **prg ask applies this rule for you**; hand-written SQL must follow it.

<!-- prg-ask:rules -->
Numbers: when the schema lists a twin <col>__num, compare and aggregate on t."<col>__num" (e.g. SUM(t."amt__num"), t."amt__num" > 1000); a text column with no twin goes through the sql/GUIDE.md §1 recipe.  Never CAST a text number (CAST('1,234' AS REAL) = 1, CAST('n/a' AS REAL) = 0) and never guard with GLOB '[0-9]*'.  Keys (IDs, codes, part numbers, join columns) stay TEXT: compare them as text, never convert them.  Dates compare on t."<col>__dt".  Shape (126 E3): group, join and rank on the key twin t."<col>__key" when the schema lists it; a top/best/rank ask = GROUP BY the entity ORDER BY the measure DESC LIMIT N (default 3, never one row); a per-month/quarter/year ask or a later-period scenario = GROUP BY strftime over t."<col>__dt" (one row per period, never one whole-range total); tiered/banded rates apply each rate only to the slice inside its band (SUM of MIN/MAX band slices, not the whole amount at one rate); a threshold check returns the computed value next to its threshold.
<!-- /prg-ask:rules -->

## Never convert a join key

Join keys are compared for **equality**, where lexical is correct.
Converting collapses `'007'` and `'7'`. Keys stay TEXT, always.

## Order of work

1. **Preflight** — `prg/prg-join.sh schema` for tables, header rows and
   join candidates. Cheap local work buys one-shot SQL.
2. **Do not prune the schema** — measured, this corpus is in the
   fits-in-context regime (GUIDE.md §2). Give the model the whole thing.
3. **Give the join, do not make the model guess** (GUIDE.md §3).
4. **Verify with a three-way probe, never two-way** (GUIDE.md §6). A query
   that runs is not a query that is right.
5. **Write back** — if the answer must land in the workbook, the address
   comes from `prg/prg-addr.sh`; see
   `REPL/fix.archive/cell-address-recovery.md`.

## Do not re-derive

GUIDE.md §7 lists what was tried and rejected. Read it before proposing
schema pruning, type inference in the DDL, or a REAL-typed emission — each
was considered and has a recorded reason for rejection.

## Evidence

Every number in GUIDE.md is reproducible; the scripts and TSVs live in
[evidence/](evidence/), and GUIDE.md §8 gives the exact commands.
Related durable findings:

- `REPL/fix.archive/cast-numeric-trap.md` — the full TEXT-arithmetic postmortem
- `REPL/fix.archive/cell-address-recovery.md` — mapping a result row back to a cell

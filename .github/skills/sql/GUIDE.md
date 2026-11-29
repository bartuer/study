# Writing SQL against a bin2md corpus

Every rule below carries **either** a citation into
`.github/REPL/fix.archive/text2sql-methodology.md` (with its published
benchmark delta) **or** a count measured over **1,224 real cases** from
`/workspace/datasets/microcosmo/crossapp-cases-1224` — ideally both. A rule
with neither is an opinion and is not in this file.

Where the published finding and our own sweep **disagree**, both are shown and
**our measurement wins**, because this guide is about our schemas.

Reproduce every number here with `./evidence/` (see §7).

---

## 0. The one-paragraph version

The schema fits in context — **do not prune it**. Give the model the real
header next to the sanitized name, three sample values per column, and the
ready-made join expression. Then **CAST every numeric and date comparison** —
still, even though columns are now typed. `'500' > '1000'` is true on a TEXT
column, and on a *typed* NUM column `max()` can return the string `"not seen
in 90d"`, because SQLite sorts text **above every number**. That rule is not a
nicety: measured over 300 cases, **49.4% of TEXT columns and 25.8% of NUM
columns** answer `max()` differently from `max(cast(...))`.

---

## 0b. READ THIS BEFORE TRUSTING ANY RECIPE BELOW — these are a tax, not a design

Almost every rule in this guide is a **query-time workaround for a defect that
belongs at CREATE time**. `CAST` on every comparison, reordering `MM/DD/YYYY`
with `substr()`, checking whether a column name is secretly a data value —
none of these are properties of SQL or of SQLite. **They are our emitter's
unpaid debt, charged to every query anyone will ever write against the
corpus.**

The debt compounds in a way a per-query fix cannot survive:

- **It is paid per query, forever.** One wrong emit costs one fix; one wrong
  emit *not* fixed costs a `CAST` in every future query, by every caller,
  including ones written by a model that never read this file.
- **Forgetting is silent, always.** Every failure mode documented here returns
  a plausible answer with **exit 0** — `julianday()` on a US date is NULL,
  a DDL-only load is `rc 0 / 0 rows`, a wrong table name returns no rows
  *fast*. There is no exception to this pattern in the whole guide. **A
  workaround that must be remembered will eventually not be**, and nothing
  will say so.
- **…with exactly one exception, added deliberately (07/T-M.6): the
  evidence scripts now REFUSE rather than answer 0 when the database is
  absent.** They used to append `case.prg.db` to the directory and swallow
  stderr, so a missing db and an empty one were indistinguishable —
  measured, 129 columns became **0 with rc 0** the moment the file was
  renamed away. A reader takes that as "this case has no data".
  Now: `rc 4` and a `NODB` sentinel on stderr; `0` again means a real
  database with no tables.
  **The probe was also a WRITER** — `sqlite3` creates the file it is
  pointed at, so merely asking left a zero-byte `case.prg.db` behind (the
  "loaded gun" 07/T-M.7 found: sqlite3 opens a zero-byte file happily and
  `pragma integrity_check` says `ok`). Guarding the read fixed both — no
  answer, and no artifact.
- **Runtime has no information left to work with.** By query time the sheet is
  gone: the cell's number format, its styles entry, its neighbours, its row
  position — all discarded. `'42m 11s'` in a TEXT column **cannot** be
  resolved into a duration at query time, and `1:30:00` cannot be told from a
  clock reading. The facts needed to decide were present at extraction and
  thrown away. **There is no room to fix this at runtime, because the evidence
  is upstream.**

**So: fix it at CREATE time.** Three fundamental flaws are under repair, and
this guide's job is to shrink as they land:

| flaw | the query-time tax it imposes today | fixed at create time by |
|---|---|---|
| **type** | `CAST` everywhere; date reordering; durations unanswerable | 06 3.11/3.22/3.25, 07 T.5/T.8 |
| **address** | a result row cannot be traced back to a worksheet cell | 07 address group |
| **interface** | data-as-column-names, mangled identifiers, DDL/rows split | 06 3.24/3.23, 07 interface group |

**How to read the rest of this file:** every workaround below is correct
*today* and you must apply it — corpora already on disk were emitted by older
binaries and will never improve. But **do not treat any of it as the intended
design**, and do not build tooling that assumes the tax is permanent. When an
item lands, the workaround becomes a compatibility note (see §Pending), not
the recipe.

---

## 1. The TEXT-arithmetic trap — the rule that matters most, and it is ours alone

**No paper has this rule**, because no benchmark schema is typed like ours.
`--emit-ddl` now declares the type the **source** declared: measured over the
full sweep, **37.2%** of 209,617 columns are `NUM` and the rest `TEXT` (plan
06, item T.5 — this section originally said "every column is TEXT", which was
true before typing landed and is no longer). Two consequences, and the second
is the one people miss:

1. On a **TEXT** column SQLite compares **lexically**, so `'500' > '1000'`.
2. On a **NUM** column SQLite sorts any non-convertible value **above every
   number**, so `max()` can return `"not seen in 90d"` — typed does *not*
   mean safe.

```sql
sqlite> select '500' > '1000';
1                       -- TRUE.  Lexical: '5' > '1'.
sqlite> select cast('500' as real) > cast('1000' as real);
0                       -- what the analyst meant
```

**Measured, and this is the finding that should change behaviour** — real
corpus columns where `max()` disagrees with `max(cast(...))`:

```
_2024_10_flash_package_xlsx_aurora.ytd_actual   TEXT-max=912  CAST-max=25317
_2024_10_flash_package_xlsx_aurora.oct_actual   TEXT-max=94   CAST-max=2610
_2024_10_flash_package_xlsx_consolidated.aurora TEXT-max=707  CAST-max=2610
```

"Largest YTD actual" answers **912** instead of **25,317** — and 912 *is a real
value from the column*, so nothing looks wrong.

| Measurement                                              | Value                                        |
|----------------------------------------------------------|----------------------------------------------|
| Non-empty cells that are numeric-looking but stored TEXT | **53.9%** (300-case sample, 1,001,103 cells) |
| Numeric-ish columns where TEXT-order ≠ CAST-order        | **45.8%** (5,335 of 11,649)                  |
| **Cases carrying ≥1 such column**                        | **98.7%** (296 of 300)                       |

> **Why this outranks everything else in the file.** The failure mode is
> *silent*. A wrong table name returns zero rows and looks like an error; a
> missing CAST returns rows that look like an answer. `text2sql-methodology.md`
> §4 classes this as the silent-wrong-answer family — the class that
> execution-accuracy benchmarks exist to catch.

**Rules.**

- `CAST(x AS REAL)` for money, quantities, variances, percentages.
- `CAST(x AS INTEGER)` only for true integers (counts, ids used arithmetically).
- **Never CAST a join key** — join keys are compared for *equality*, where
  lexical is correct and CAST would collapse `'007'` and `'7'`. §3 covers keys.
- Dates: our cells are text, and **`date(x)` does NOT rescue them** — see
  the dedicated rule below. Normalize to `YYYY-MM-DD` first; never `>` on
  raw text (`'9/9/24' > '10/1/24'` is true).
- Guard the conversion — `CAST('n/a' AS REAL)` is `0.0`, silently entering
  aggregates.

> **The naive `CAST` and the `GLOB '[0-9]*'` guard are BOTH broken.**
> This section previously shipped them as the recipe; that was wrong and
> is corrected here. `CAST ... AS REAL` parses a *leading numeric prefix*
> and stops at the first character it does not understand:
>
> ```
> cast('1,234'  as real) ->    1.0   -- NOT 1234.  Looks like a small number.
> cast('$1,234' as real) ->    0.0
> cast('(500)'  as real) ->    0.0   -- accounting negative
> cast('45%'    as real) ->   45.0
> cast('n/a'    as real) ->    0.0
> ```
>
> And the guard admits exactly the values that break:
> `'1,234' GLOB '[0-9]*'` → 1 (admitted, casts to 1.0);
> `'45%'` → 1 (admitted, casts to 45.0); `'(500)'` → 0 (the only catch).
> It passes the two formats that corrupt the answer and rejects the one
> that merely zeroes — **worse than no guard**, because it creates the
> impression the problem was handled.
>
> It is also not a `CAST` problem. Bare `SUM`/`AVG`/`TOTAL` coerce
> identically: measured on `est_total`, `sum(est_total)` and
> `sum(cast(est_total as real))` both give `9253.55`. **Apply the recipe
> below at every arithmetic site, not only where a `CAST` appears.**

**The conversion that actually works** — verified against all 14
adversarial inputs and the real `est_total` column:

```sql
-- numeric value of a TEXT cell
case
  when trim(x) glob '(*)'                       -- accounting negative
    then -1.0 * cast(replace(replace(replace(trim(x),'(',''),')',''),',','') as real)
  else cast(replace(replace(replace(trim(x),',',''),'$',''),'%','') as real)
end

-- validity guard: TRUE only if a digit survives stripping
replace(replace(replace(replace(replace(replace(trim(x),
  ',',''),'$',''),'%',''),'(',''),')',''),'-','') glob '*[0-9]*'
```

```
1,234 -> 1234.0 | $1,234 -> 1234.0 | (500) -> -500.0 | (1,200) -> -1200.0
45%   ->   45.0 | 1,234.56 -> 1234.56 | '  88 ' -> 88.0
n/a, N/A, '', abc -> is_num 0   <- correctly rejected
```

Always pair the conversion with the guard in a `WHERE` or `CASE`:
`cast('n/a' as real)` = 0.0 enters an `AVG()` as a real zero and drags
the mean down without warning.

Two limits, stated rather than hidden:

1. **`%` is stripped, not divided** — `45%` becomes `45.0`, not `0.45`.
   Right default for a spreadsheet corpus, but a convention, not a truth.
   If a query mixes percent and ratio columns, say which is which.
2. **European decimal comma (`1.234,56`) is NOT handled** — it would
   silently become `1.23456`. Not found in the sampled cases, so the
   recipe does not pay for it; first thing to re-check on a non-US corpus.

A DDL-side fix (a generated `__num` column) would beat all of this and is
tracked as plan 06 item 3.11, gated behind the column-name uniquifier.
See `REPL/fix.archive/cast-numeric-trap.md` §6a.

---

## 1b. Dates are worse than numbers — the CAST rule does not cover them

**Earned from a real wrong answer** (plan 07, T.4), not imported from a paper.

`--emit-ddl` stores dates as TEXT in the sheet's own format, which here is
`MM/DD/YYYY`. SQLite's date functions accept **only ISO-8601**, so:

```sql
select julianday('10/01/2024');      -- NULL.  Not an error.  NULL.
```

Every date function returns NULL, and **NULL propagates without complaint**:

| Question                           | Naive SQL answers | Truth   |
|------------------------------------|-------------------|---------|
| shipments taking more than 5 days  | **0**             | **345** |
| dates SQLite could parse, of 2,274 | **0**             | 2,274   |

`0` reads as a clean *"none matched"*. Nothing errors, no row is malformed,
and the count is a perfectly plausible business answer. This is the same
silent-failure family as the missing CAST, but **CAST cannot fix it** —
`cast('10/01/2024' as real)` is `10.0`, which is arguably worse.

**Scale, measured over all 1,222 dbs** (not the 9-file corpus this section
was first written against): of **14,583** date-like columns, only **26.1%**
are parseable by `julianday()`, **65.2% are entirely unparseable**, and 8.7%
are mixed — **52.8% of 2.9M date cells**. So assume a date column is broken
until you have checked it, but do **not** assume every one is: a quarter of
them are already ISO and need no rewriting at all.

**The recipe** (the 9-file corpus was 100% zero-padded `MM/DD/YYYY`; the full
sweep is **not** — `9/9/2024` and `9/99/9999` are among the most common
shapes, so the padding check below is mandatory, not optional):

```sql
-- MM/DD/YYYY -> YYYY-MM-DD, then use any date function
julianday(substr(d,7,4)||'-'||substr(d,1,2)||'-'||substr(d,4,2))
```

> **The substring reorder assumes ZERO PADDING.** On `9/9/2024` it yields
> `24-9/-/2` — garbage, and again not an error. Verify the format before
> trusting it:
> ```sql
> select count(*) from t where d glob '[0-9][0-9]/[0-9][0-9]/[0-9][0-9][0-9][0-9]';
> ```
> If that count is below the non-empty count, the column is mixed and needs
> per-row handling.

> **Never guess MM/DD vs DD/MM.** Measured, **233 corpus columns** have a
> first field greater than 12, so they are provably `DD/MM`. Reordering them
> as `MM/DD` yields `2024-13-01` — a *fabricated* date that sorts and compares
> without complaint. Infer the order from the whole column (any first field
> > 12 ⇒ DD/MM; any second field > 12 ⇒ MM/DD), and if neither appears the
> column is genuinely ambiguous: say so rather than pick one. A refusal is
> honest; an invented date is unfalsifiable from the answer.
> **LANDED — prefer `<col>__dt` to everything above.** Plan 06 item **3.22**
> moved this recipe into the schema as a generated column, the way 3.11 did
> for `__num`. Measured over the full corpus (1,222 cases, 24,942 tables,
> 224,354 columns): **7,458 `__dt` columns exist, in 829 of 1,222 cases —
> 67.8% of cases and 3.32% of all columns.** Two independent sweeps produced
> byte-identical output, so this is a measurement, not one run.
>
> ```sql
> -- do this
> select * from shipments where ship_date__dt >= '2024-10-01';
> -- not this
> select * from shipments
>  where substr(ship_date,7,4)||'-'||substr(ship_date,1,2)||'-'||... >= '2024-10-01';
> ```
>
> `__dt` holds ISO `YYYY-MM-DD`, so it sorts and compares correctly and
> `julianday()` works on it. **Filter and sort on `__dt`; keep the source
> column for display.**
>
> **A column with no `__dt` is not an oversight — it is a refusal.** The
> emitter declines to guess when a column proves *both* field orders or
> neither shape, because an invented date is worse than a missing one. So a
> date-looking column without `__dt` is either already ISO (use it directly)
> or genuinely unreadable (treat it as text). **The substring recipe above
> remains correct for those, and for corpora emitted by an older binary** —
> which is why it is still on this page.

### 1b-ii. "Date-like" is three kinds, and only one is a date

Everything above treats a date column as one thing. Measured over **196,073
columns in all 1,222 shipped DDLs**, it is three, and the third defeats every
recipe on this page. Full taxonomy:
`.github/REPL/fix.archive/column-type-taxonomy.md`.

**12,601 temporal columns, and 100 % are declared `TEXT` — zero exceptions.**
The declared vocabulary is two words (`TEXT` 122,790 / `NUM` 73,283), so
anything not numeric flattens to TEXT.

| kind | cols | example | what works |
|---|---|---|---|
| **A. absolute** | 12,437 | `2/13/2025`, `2025-01-06` | the reorder recipe above |
| **B. relative** | 10 | `42m 11s`, `1h 20m` | **nothing here** — parse to seconds |
| **C. ambiguous** | 154 | `1:30:00` | depends on the column *name* |

**B is the trap worth naming.** A duration contains **no date**, so no date
function can ever help it — `julianday('42m 11s')` is not unimplemented, it is
*meaningless*. Verified on a real shipped file: `julianday(last_leave) -
julianday(first_join)` returns **empty, exit 0**. A duration report comes back
blank with no warning, and a blank column looks like it ran.

**C cannot be resolved by looking at the value.** `1:30:00` is *elapsed* in
`avg_session_duration` and *clock time* in `log_time` — the same literal, two
meanings, split 41 vs 18 by name in the corpus. **Only the column name
disambiguates.** If the name does not clearly say elapsed, leave it TEXT: an
unconverted value the reader can see beats a confidently wrong number.

> **LANDED — `<col>__sec` answers B and C.** Plan 06 item **3.25** parses
> clock times to a generated `<col>__sec` holding **seconds since midnight**.
> Measured over the full corpus: **1,498 `__sec` columns, in 214 of 1,222
> cases** (17.5% of cases, 0.67% of all columns) — rarer than `__dt` by 5x,
> which matches the taxonomy above: temporal columns are mostly absolute.
>
> ```sql
> select count(*) from calls where start_time__sec < 32400;   -- before 9am
> order by duration__sec desc                                  -- longest first
> ```
>
> **Why this is not cosmetic:** SQLite does *not* tell you that `'14:08'` has
> no date in it — `date()` and `julianday()` **silently supply 2000-01-01**
> and hand back a real, wrong, sortable day. That is the same silent-wrong
> family as §1, and `__sec` is the only thing on this page that fixes it.
> **Never call `date()` on a clock column.**
>
> The name-based split above is exactly how the emitter decides: a column
> whose `HH:MM` is an *elapsed duration* rather than a clock reading gets no
> `__sec`, on purpose. So **class B is no longer unanswerable when `__sec` is
> present** — and when it is absent, the advice above still stands.

> **Do not "fix" this by declaring `DATE`.** SQLite has **no DATE type** —
> `DATE` matches none of INT/CHAR/CLOB/TEXT/BLOB/REAL/FLOA/DOUB and so falls
> to **NUMERIC** affinity. Verified on 3.45.3: a `DATE` column converts
> `'20250107'` and `'45678'` to **integer**, while `TEXT` preserves both.
> `DATE` is **lossier than TEXT at the one job it appears to do**, and
> enforces nothing. **Declare TEXT holding ISO-8601** — which sorts
> lexicographically = chronologically, and on which `date()`, `julianday()`,
> `strftime()` and `BETWEEN` all work today (verified, not assumed).

**A second trap, specific to single-period extracts.** Lexical `max(ship_date)`
returns `10/31/2024` here and is *correct* — but only because every row is in
`10/2024`. Sorting `MM/DD/YYYY` as text breaks the moment a second year
appears: `max()` over `12/31/2024` and `01/05/2025` returns `12/31/2024`.
**A date sort that works on a one-month extract is not evidence.**

---

## 2. Do NOT prune the schema — measured, we are in the fits-in-context regime

`text2sql-methodology.md` §3.7: schema linking is **contested and bounded by
schema size**. Pruning **hurts** when the schema fits; CHESS itself reports
that at ~100 columns linking "becomes unnecessary."

**Our sweep first appears to contradict this — and the resolution matters.**

| Per case (1,224 cases) | tables | columns | DDL bytes | ≈ tokens |
|------------------------|--------|---------|-----------|----------|
| median                 | 17     | **131** | 3,484     | **871**  |
| p75                    | 24     | 198     | 5,180     | 1,295    |
| p90                    | 35     | 293     | 7,788     | 1,947    |
| p99                    | 88     | 856     | 21,240    | 5,310    |
| max                    | 350    | 3,649   | 80,209    | 20,052   |

Median **131 columns** is *above* the ~100 threshold, so a naive read says
"prune." **That read is wrong**, and the reason is the unit: the threshold is
a proxy for *context pressure*, and measured directly, the median schema is
**871 tokens**. Even p99 is 5,310. **There is no context pressure to relieve.**

**Rule: never prune tables or columns. Minify by dropping noise** (blank lines,
redundant `TEXT` repetition), never content. Only above ~p99 (>20k tokens,
≈12 of 1,224 cases) is pruning worth *considering*, and even then prefer
splitting the question.

> **Corollary:** do not build a schema-pruner. Plan 06 item 3.2 was about to,
> and the sweep is what stopped it.

**Update (06 item 3.23, landed): the DDL is now the DEFAULT artifact.** The
numbers above are for the DDL *alone*, and they were only ever true of a slice
of the file — measured over all 1,222 shipped `insert.prg.sql`, the rows were
**98.40 % of the bytes** (540,381,657 of 549,159,136 B). The whole file does
*not* fit context (p90 ≈ 167k tokens, max ≈ 8.6M); the DDL fits in **1,222 of
1,222** cases. So the split shipped:

| you want | command | result |
|---|---|---|
| a **prompt** | `--emit-ddl` | `CREATE TABLE` only — the default |
| a **database** | `--emit-ddl --with-rows` | today's full dump, unchanged |

**This silently changes an old recipe.** `sqlite3 db < insert.prg.sql` on a
DDL-only file gives you **empty tables and exit 0** — a correct load of a
schema, not an error. If you are building a db, you must now pass
`--with-rows`. Measured on 40 real cases: 4,191,362 → 418,257 B, a **10.0×
shrink** (≈1,164k → ≈116k tokens). That is the pessimistic end — those 40 are
the smallest cases; corpus-wide the ratio is ≈62×.

---

## 3. Give the model the join, do not make it guess

**Citation:** schema linking is **37–42% of all failures** (§4) — the largest
class by far, and ~14× the syntax-error class. Stating foreign keys explicitly
is part of the winning prompt (§3.2), not decoration.

**Sweep (all 1,224 cases, 3,577,437 scored column pairs):**

| verdict   | pairs     |
|-----------|-----------|
| candidate | 3,133,080 |
| reject    | 444,357   |
| **weak**  | **0**     |

**Zero weak verdicts corpus-wide.** Two consequences:

1. When the graph proposes a join, it proposes an **exact-value** join. There
   is no normalization ledger silently in play — what you see is measured.
2. The `norm_rule` accumulation slot (plan 06 item 3.7) has **never fired over
   3.58M pairs**, not merely over a `--top 200` sample. Any rule added there
   will be the **first**, and its test must assert the `norm_rule` *string*,
   because the code path is completely unexercised.

**Rule:** take the join expression from `schema.prg.json`'s `fk[].join` (plan
06 item 3.6). Do not re-derive it — the SQL identifier is **not** the header
(§4), and hand-derivation is where the 37–42% lives.

---

## 4. The identifier traps

**(a) The SQL name is not the header.** `schema.prg.json` carries the real
header (`"Shipment Nbr"`); the DDL carries `shipment_nbr`. Look up with:

```jq
(.name|ascii_downcase|gsub("[^a-z0-9]+";"_")) == $sql
```

Using the raw name returns **empty**, which reads as "no data" rather than
"wrong key."

**(b) Duplicate names get `_2`, and the suffix is load-bearing.** Two sheets
with the same column produce `claims` and `claims_2`. Guessing `claims` names a
**real but different column** — no error, wrong answer.

**(c) Table names carry a format suffix**: `cass_paid_detail_oct2024_csv`. A
wrong table name returns no rows *fast*, which looks like a clean negative.
This is why the probe contract is **three-way** (§6).

**(d) A column name can be a DATA VALUE — and any DDL emitted before
06/3.24 may contain one.** A real shipped table declared:

```sql
CREATE TABLE "webinar_tracking_..._sheet1" (
  "delacroix_anne" TEXT, "adelacroix_stmargarets_org" TEXT, "_55m_03s" TEXT
);
```

Those are a person's name, her email and her attendance duration: the **first
data row became the header**, and the real header (`Name | Email | Total
attendance duration`) was silently dropped along with her row. Root cause: a
lone stray formula out at column 5 inflated the sheet's measured width, so the
3-cell real header failed the width test while the 4-cell data row passed.
Fixed in `b2m_sheet_analyze` by judging width against the **median populated
row** instead of the widest column index — one outlier cannot move a median.

**What this means for you:** if a column name looks like a *value* (contains
`@`, a duration, a person's name), the table's header row is wrong — **do not
query around it**, re-extract with a current binary. And when it happens the
first data row is *missing from the data*, so counts are short by one.

> **The inverse is NOT a defect.** Wide/pivot tables legitimately carry dates
> and periods as column names — `_1m`/`_3m`/`_1y` are tenor buckets and
> `fy2023`/`_9_30_2024` is a fiscal-period header. Measured, 24 such tables
> are correct. A "repair" that rewrites those corrupts 24 good tables to fix
> one bad one; `bench/assert-header-row.sh` check 3 pins them for that reason.

---

## 5. What to put in the prompt

**Citation:** column/value descriptions are the **largest single lever**,
**+11 to +20 EX** on BIRD (§3.2) — bigger than any format choice.

We have no hand-written descriptions and never will. Two generated substitutes:

**(a) The real header** *is* the description. Always emit it beside the
sanitized name.

**(b) Three sample values per column, COLUMN-WISE.** §3.4: **3 rows is the
measured optimum**, and the `INSERT INTO` serialization **flips the sign** of
the gain — the format is part of the finding.

```
oct_actual  TEXT  "Oct Actual"   e.g. 2610 | 94 | 1832
```

**A vocabulary exists and is worth exploiting.** 215,908 column occurrences,
**45,336 distinct** names:

|                | coverage |
|----------------|----------|
| top 100 names  | 23.7%    |
| top 500 names  | 41.0%    |
| top 1000 names | 49.9%    |

Most frequent: `notes` (6,314), `date` (3,153), `status` (2,043),
`description` (1,600), `acct` (1,193), `name` (1,120), `qty` (1,068),
`total` (1,020), `amount` (825), `customer` (685), `vendor` (667).

**But note the tail: 25,690 names appear exactly once.** So a shared glossary
covers the *common* half and never the specific half — which is why per-corpus
sample values (b) stay mandatory. Full list: `evidence/colfreq.top2000.txt`.

---

## 6. Verify with a three-way probe, never two-way

**Citation, and this REPLACES the obvious justification.** Un-executable SQL is
**≤3% of failures** (§4). A check that only proves SQL *runs* targets the
smallest class there is.

What is worth checking is the **distinction**:

```
rc 0 = hit             (witness row on stdout)
rc 1 = true negative   (query ran, returned zero rows)
rc 2 = query never ran (bad table/column; stderr non-empty)
```

Collapsing 1 and 2 is the real bug: a typo'd table name and a genuinely empty
result both look like "no rows," and the typo is schema linking — the **large**
class. Test sqlite's own rc **before** testing output emptiness.

```sql
SELECT a.key, a.rowid, b.rowid FROM t1 a JOIN t2 b ON <join> LIMIT 1;
```

Project the **joined key and both rowids, never `1`** — a hit must be
addressable. `LIMIT 1` stops at the first match (`explain query plan` confirms
`SEARCH b USING AUTOMATIC COVERING INDEX`), measured **0.005 s**.

---

## 7. Rejected — do not re-derive these

Measured elsewhere, at full cost. §3 of the methodology report.

| Technique                                   | Measured                                  | Do instead                                          |
|---------------------------------------------|-------------------------------------------|-----------------------------------------------------|
| Naive chain-of-thought                      | **−26 EX**                                | Give schema + samples; no "think step by step"      |
| Self-correction on the **raw error string** | **0.0** gain (−3.3 with a generic prompt) | Return the SQL **and a schema hint** with the error |
| Self-consistency as a first move            | 5–20× cost                                | Needs a *trained selector*; not a starting position |

The self-correction row binds our MCP layer directly: returning sqlite's
message alone in an `isError:true` result is measured **worthless**
(`mcp-sql-server.md` §3).

---

## 8. Reproducing every number

```bash
# stage a clean copy (the dataset already holds .prg.* sidecars, so an
# in-place scan reports cached=true and times are not honest)
cd /workspace/datasets/microcosmo/crossapp-cases-1224/cases
for c in *; do mkdir -p "/tmp/sweep1224/$c"
  find "$c" -type f ! -name '*.prg.*' -exec cp {} "/tmp/sweep1224/$c/" \; ; done

cd /tmp/sweep1224 && ls -d */ | tr -d '/' > cases.txt
mkdir -p lists logs
parallel -j16 -a cases.txt ./run1.sh > sweep.tsv     # the sweep
parallel -j16 -a cases.txt ./cols.sh > cols.tsv      # §2 columns
parallel -j16 -a cases.txt ./sz.sh   > sz.tsv        # §2 DDL bytes
parallel -j16 -a cases.txt ./jv.sh   > jv.tsv        # §3 verdicts
parallel -j16 -a cases.txt ./hdr.sh  > allcols.txt   # §5 vocabulary
parallel -j16 -a <(head -300 cases.txt) ./casttrap.sh > trap.tsv   # §1
```

**Measured cost, 16 cores:** staging 87.9 s; **full 1,224-case sweep 68.8 s**;
columns 5.1 s; verdicts 15.5 s; CAST probe (300 cases) 11.6 s.

**Completeness gate — 1,224 in must equal 1,224 out**, or the missing cases are
named. A silently short sweep biases every count above.

```
rows out            1224
scan rc=0           1224   (all clean)
load rc=0           1224   (all clean)
case.prg.db on disk     1224
```

*One load failure appeared on the first run and was traced to test
contamination — a smoke test had already built that case's `case.prg.db`, so the
sweep's load hit `table already exists`. Re-run from clean: rc 0, 37 tables.
Recorded because the gate is only worth having if failures are chased.*

**Why schema counts say 1,222 and not 1,224.** The two numbers are both
correct and mean different things: 1,224 cases exist, and **1,222 publish a
`insert.prg.sql`**. Per the gate's own rule, the gap is named rather than
rounded away:

| case | why no schema | verdict |
|---|---|---|
| `soc-15-1299.06_task-21787_v2` | 6 documents, **none containing tabular data** | correct — nothing to publish |
| `soc-19-1032.00_task-219_v2` | 8 files, 7 of them images; **exactly one convertible document** | **defect** — see below |

The second is a real gap, isolated and reproduced: a case whose `files/`
holds exactly **one** convertible document emits **no schema at all**. That
case's `cruise_master.xlsx` carries **14 sheets / ≈6,500 cells**, and all of
it is silently absent — `blocks: 1/1 converted`, exit 0, no warning. Scope
measured corpus-wide: **1 of 1,224 cases**. It is filed as a plan work item;
until it lands, **a missing `insert.prg.sql` is not proof that a case has no
tables** — check the file count first.

> **Re-running this sweep today needs `--with-rows`.** Every number above
> comes from a *loaded* `case.prg.db`, and since 06/3.23 `--emit-ddl` alone emits
> no rows: the load still returns **rc 0** and the completeness gate above
> still shows 1,224/1,224, but every table is empty and every count silently
> becomes 0. `evidence/run1.sh` has been updated; a hand-rolled copy of the
> old command has not.

**Environment:** Azure Linux 3, 16 cores, gcc 13.2.0, sqlite3 at
`/app/officepy/bin/sqlite3`. Corpus: 1,224 cases / 19,517 files / 622,165,518 B
staged.

---

## Pending — plan 06/07 items not yet landed

This guide is updated **as items land**, and these are the ones whose
recipes it will have to absorb next. Until then the workarounds above are
still the correct advice, not legacy text:

| item | when it lands, this guide changes |
|---|---|
| 07 **T.8** | date type carried as ISO TEXT ⇒ ~2,747 already-ISO columns become self-describing |
| 07 address/interface | result → worksheet-cell mapping ⇒ §6's three-way probe gains a fourth leg |

### Landed — what the product now does for you

| item | what changed | measured reach |
|---|---|---|
| 06 **3.22** | `<col>__dt` generated ISO column (§1b) | **7,458 cols in 829/1,222 cases** |
| 06 **3.25** | `<col>__sec` clock→seconds (§1b-ii) | **1,498 cols in 214/1,222 cases** |
| 06 **3.24** | header no longer stolen from the first data row (§4d) | the `_55m_03s` class |
| 06 **3.26** | sheets whose header was chosen *below* the data are recovered | **+19 tables** over 220 cases |
| cluster **107** | `prg ask` rewrites every model-written numeric site (`CAST`, `SUM/AVG/TOTAL/MIN/MAX`, `t.X <op> n`) to `t."X__num"` or the §1 recipe (`meta.num_rewrite`); three-way agg probe (§6, `meta.num_disagree`); schema cut on table boundaries, reported (§2, `meta.schema_cut`); keys untouched (§3) | gold250/hold250 replay: 0 flips (a correctness guard; 0 gold numeric sites hit a twin) |

**Do not delete a workaround when its item lands** — corpora emitted by an
older binary still need it, and §4(d) is the standing example of a defect
that survives in already-shipped artifacts. Every entry above kept its
pre-landing recipe on the page, demoted to a fallback and labelled as one.

**Coverage is measured, not assumed.** `__dt` reaches 67.8% of cases and
`__sec` 17.5% — so **the majority of columns still have neither**, and the
manual recipes remain the common path. A guide that claimed these items
"fixed dates" would be wrong by its own numbers.

---

## Sources

- `.github/REPL/fix.archive/text2sql-methodology.md` — published findings
  (BIRD, Spider 2.0, DAIL-SQL, DIN-SQL, MAC-SQL, CHESS, CHASE-SQL).
- `.github/REPL/fix.archive/mcp-sql-server.md` — the error channel (§7).
- `.github/REPL/06.emit.sql.org.txt` — the plan; items 3.1–3.9.
- `./evidence/` — raw TSVs and the scripts that produced them.

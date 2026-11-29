# join-candidates.jq -- JOIN CANDIDACY BY MEASURED VALUE OVERLAP.
#
# INPUT: the column-value index emitted by `prg-join.sh candidates` --
#   {file, sheet, col, hdr, n, vals:[...]}    one per (file,sheet,column)
# slurped with `jq -s`.
#
# OUTPUT, one object per ordered-insensitive column pair:
#   {l:{file,sheet,col,hdr}, r:{...}, n_l, n_r, n_shared, jaccard,
#    contain, verdict, why}
#
# THE ONE RULE.  `verdict` is derived ONLY from n_shared -- never from header
# names.  Two columns both called "NOTES" share a name and nothing else; two
# columns called `EmpID` and `EMP #` are the same key spelled differently.
# Measured on this corpus: EmpID vs EMP # share 0 of 21 values, and joining
# them by name produces a confident, silent, WRONG answer.  So:
#
#   n_shared == 0  ->  verdict "reject"  EVEN IF THE HEADERS ARE IDENTICAL.
#
# That case is the whole point of this lens.  A rejected pair carries its
# counter-evidence (n_l, n_r, n_shared, and a sample of each side) so that
# "these two tables cannot be joined" is a CITABLE FINDING rather than an
# absence -- in the reference QBR analysis the single most valuable line in the
# report was a broken join.
#
# NORMALISATION is deliberately WEAK: trim + casefold only.  Aggressive
# normalisation (stripping punctuation, leading zeros, "#") manufactures
# overlap that does not exist in the data, which is precisely the failure this
# lens exists to catch.  If two keys only match after mangling, that IS the
# finding, and the caller should see the raw miss.
#
# ...BUT "the caller should see the raw miss" WAS NOT HAPPENING, and that was a
# real defect (fixed here).  A pair sharing zero EXACT values is generated only
# if it lands in $samename; a pair that is neither exact-equal nor name-equal is
# never enumerated, so it is not a visible reject -- it is ABSENT.  Measured on
# soc-29-2072.00_task-22878: `NAME` vs `Patient` ("ABERNATHY,DUANE C" vs
# "ABERNATHY, DUANE C") and `Dis Dt` vs `Disch Dt` ("01/01/24" vs "01/01/2024")
# are genuine joins that a bare model found and this lens could not express.
#
# The fix keeps the doctrine and closes the hole: n_shared STILL counts EXACT
# matches only and STILL decides `verdict`.  We additionally count a SECOND,
# separately-labelled statistic, n_shared_norm, under `norm2` (collapse all
# whitespace + expand a 2-digit year), and emit the pair as verdict "weak" when
# it joins ONLY after mangling.  So the mangled match can never be mistaken for
# a measured one -- it is a distinct verdict carrying `norm_rule`, which is
# exactly the "that IS the finding" the paragraph above asks for.
#   n_shared > 0                        -> "candidate"  (exact; unchanged)
#   n_shared == 0, n_shared_norm > 0    -> "weak"       (NEW; states its rule)
#   both zero                           -> "reject"     (unchanged)
# A consumer that only knows "candidate" is unaffected: `weak` is a new value,
# and no existing caller admits an edge without checking the verdict.
#
# CARDINALITY (:trap: from the plan).  88 schemas x ~10 cols is ~880 columns,
# whose full pair space is ~386k comparisons.  We cut it with cheap tests
# BEFORE the expensive set intersection:
#   - never pair a column with one in the SAME sheet
#   - both sides need >= $minvals distinct values (a 1-value column joins to
#     everything and means nothing)
#   - domain sizes within $ratio x of each other
#
# USAGE
#   prg-join.sh candidates <folder>
#   ... | jq -s -c -f jq/join-candidates.jq --arg minshared 1 --arg top 0

  ($ARGS.named.minvals   // "2"   | tonumber) as $MINVALS
| ($ARGS.named.ratio     // "100" | tonumber) as $RATIO
| ($ARGS.named.minshared // "1"   | tonumber) as $MINSHARED
| ($ARGS.named.top       // "0"   | tonumber) as $TOP
| (($ARGS.named.all      // "0") == "1")      as $ALL


# ---- THE BACK-PROPAGATION LEDGER (06/4.3) ----------------------------------
# Stage 1 (this file) judges a join with no database.  Stage 2 (a real SQLite
# query) judges the same join with one.  A stage-2 finding used to have NO WAY
# BACK: the corpus re-derived the identical wrong verdict on every run --
# MEASURED in 4.1, two `dag` runs producing byte-identical rejects.tsv.
#
# $LEDGER is that return path.  Optional and absent by default, so every
# existing invocation is unchanged.  Read via --slurpfile, so a missing file
# is an absent $ARGS.named entry rather than an error.
#
# WHAT A LEDGER RECORD MAY AND MAY NOT DO.  It may CHANGE `verdict`.  It may
# NOT touch n_shared, n_shared_norm, contain, or any other measurement --
# those are what the data said, and the whole value of this lens is that the
# question "what did the DATA say" stays answerable after a promotion.  So a
# promoted row keeps every measured field intact and gains three:
#   verdict_measured   the verdict n_shared alone produced
#   promoted_by        "ledger" (never set by measurement)
#   ledger_rows        the n_rows_observed that earned it
# THE ONE RULE at the top of this file is therefore still true as written --
# `verdict` is derived from n_shared alone UNLESS a second engine has
# OBSERVED ROWS for that exact pair, and when it has, both verdicts are on
# the row and the disagreement is visible rather than resolved silently.
#
# A confirm with n_rows_observed <= 0 is IGNORED, not honoured.  4.2 makes
# "confirm REQUIRES n_rows_observed > 0" a rule of the format; a reader that
# trusts the format instead of checking it turns one bad line into a
# fabricated join, which is the exact failure class this plan is about.
# The check lives HERE, in the consumer, because the writer cannot be trusted
# by a file that travels with a corpus.
#
# Keyed on {file,sheet,hdr} and NOT on col: a column INDEX is a property of
# today's extraction and dies the moment a column is inserted upstream.
# Direction-insensitive -- a finding about (a,b) applies to the pair however
# this file happens to enumerate it.
| ( ($ARGS.named.ledger // []) | map(select(.k == "finding")) )       as $LEDGER
| def lkey($x): [($x.file // ""), ($x.sheet // ""), (($x.hdr // "") | tostring | ascii_downcase)];
  def pkey($l; $r): ([lkey($l), lkey($r)] | sort);
  ( reduce $LEDGER[] as $f ({};
      if ($f.kind == "confirm" and (($f.n_rows_observed // 0) > 0))
         or $f.kind == "refute"
      then .[pkey($f.l; $f.r) | tostring] = $f
      else . end) )                                                  as $LIDX

# Weak normalisation only -- see NORMALISATION above.  This is the one that
# decides `verdict`; norm2 below never does.
| def norm: tostring | gsub("^\\s+|\\s+$"; "") | ascii_downcase;

# AGGRESSIVE normalisation, used ONLY for the separately-labelled
# n_shared_norm / "weak" verdict.  Two rules, each measured on a real miss:
#   1. collapse ALL whitespace  -- "ABERNATHY, DUANE C" == "ABERNATHY,DUANE C"
#   2. 2-digit year -> 4-digit  -- "01/01/24"           == "01/01/2024"
# Deliberately NOT included: stripping punctuation, "#", or leading zeros.
# Those are the manglings the header warns about -- "0012" == "12" merges
# distinct account numbers.  Keep this list short and each entry justified.
  def norm2: norm
    | gsub("\\s+"; "")
    | if test("^[0-9]{1,2}/[0-9]{1,2}/[0-9]{2}$")
      then (split("/") | .[0] + "/" + .[1] + "/20" + .[2]) else . end;

  [ .[]
  | select((.vals | length) >= $MINVALS)
  | . + { set:  (.vals | map(norm)  | unique),
          set2: (.vals | map(norm2) | unique) } ]                    as $cols

# ---- WHICH PAIRS ARE WORTH LOOKING AT --------------------------------------
# This used to be `range(i) x range(j)` -- the full 173 755-pair space on the
# reference corpus, 14 338 ms.  MEASURED: mean column has 7 distinct values,
# and only 19 488 pairs (11%) share ANY value at all.  So 89% of the cost was
# per-pair overhead spent proving n_shared == 0 for pairs we can rule out
# without comparing them.
#
# n_shared > 0 REQUIRES sharing at least one value.  Invert the data once
# (value -> [column ids]) and only co-occurring pairs can survive.  The skip
# is EXACT, not a heuristic: every pair not generated here has n_shared == 0
# by construction.  Verified byte-identical to the old output (6110 rows,
# same pairs, same n_shared), with a red control -- sabotaging the index
# yields 353 rows, so the equivalence test can actually fail.
# Measured: 14 338 ms -> 315 ms, and the curve is now LINEAR (0.52 ms/col).
| ( reduce range(0; $cols | length) as $i ({};
      reduce $cols[$i].set[] as $v (.; .[$v] += [$i]) ) )            as $inv
#
# SORT-MERGE / SPIDER STEP (6.12).  n_shared for a pair is EXACTLY the number
# of index buckets the pair co-occurs in -- so count it WHILE walking the
# index instead of re-deriving it later with a per-pair set intersection.
# The intersection was doing work the sweep already knew the answer to:
# measured on the worst folder (354 cols, sum_p^2 766 293), enumeration alone
# is 3 975 ms, enumeration + intersections 46 486 ms -- i.e. 82% of stage 3
# was spent recomputing co-occurrence, and `sum(intersection sizes)` came to
# 348 050, precisely the raw co-occurrence count enumeration had produced.
# Counting during the sweep: 5 986 ms for the identical 10 427 pairs /
# 348 050 total.  Same answers, 7.8x less time.
#
# EMIT-THEN-GROUP (6.18).  The count above used to accumulate into an object,
# `reduce ... (.; .[$k] += 1)`.  jq values are IMMUTABLE: when the refcount
# fast path misses, each += 1 copies the accumulator, so cost scales with the
# accumulator's CURRENT SIZE (growing to 10 427 entries) -- not with the work.
# Measured in isolation on the worst folder: enumeration alone 1 875 ms;
# + accumulate 6 258 ms.  The key is NOT the cause -- swapping the string key
# for a single int and keeping the accumulator still cost 6 039 ms, and
# merely BUILDING the string then discarding it cost only 2 262 ms.
# WARNING, DO NOT "OPTIMISE" THIS INTO A PREALLOCATED FLAT ARRAY: the textbook
# skip-the-hashing fix (160 000-slot array, index by i*NC+j) measures
# 13 439 ms, 2.1x WORSE, because a bigger flatter accumulator copies more.
# Emitting is append-only -- no read-modify-write of a large shared value --
# and group_by then sorts once in C, the same sort-merge shape as above, one
# level down.  Whole-sweep measured 8 568 ms -> 5 253 ms, output byte-
# identical (10 193 rows), with three red controls: inflating n_shared,
# corrupting the packed key, and skipping one pair per bucket are all caught.
# Peak RSS 39 MB -> 60 MB (the emitted list is 348 004 ints) -- if that ever
# binds, chunk the emit per bucket group and merge the sorted runs.
| ($cols | length) as $NC
| ( [ ($inv[] | select(length > 1)) as $ids
    | range(0; $ids | length) as $a
    | range($a + 1; $ids | length) as $b
    | ($ids[$a] * $NC + $ids[$b]) ]
    | group_by(.)
    | map({ k: .[0], n: length }) )                                  as $grp
# $NC is the column count, so a * $NC + b is injective for a,b < $NC.
# Verified on the worst folder: 10 427 packed keys for 10 427 string keys.
| ( $grp | map({ key: "\((.k / $NC | floor)),\(.k % $NC)", value: .n })
         | from_entries )                                            as $cnt
| [ $grp[] | [ (.k / $NC | floor), (.k % $NC) ] ]                    as $cooccur

# THE SAME SWEEP, ONE LEVEL LOOSER (norm2) -- this is what makes the "weak"
# verdict reachable at all.  A pair that shares no EXACT value never enters
# $inv, and unless its headers also match it never enters $samename either, so
# before this pass it was not a visible reject but an ABSENCE (see the
# NORMALISATION note).  Identical shape to the exact sweep above, so the same
# three red controls apply; it is a second pass over the same index, measured
# at ~1.5x the stage cost, not a new algorithm.
| ( reduce range(0; $cols | length) as $i ({};
      reduce $cols[$i].set2[] as $v (.; .[$v] += [$i]) ) )           as $inv2
| ( [ ($inv2[] | select(length > 1)) as $ids
    | range(0; $ids | length) as $a
    | range($a + 1; $ids | length) as $b
    | ($ids[$a] * $NC + $ids[$b]) ]
    | group_by(.)
    | map({ k: .[0], n: length }) )                                  as $grp2
| ( $grp2 | map({ key: "\((.k / $NC | floor)),\(.k % $NC)", value: .n })
          | from_entries )                                           as $cnt2
| [ $grp2[] | [ (.k / $NC | floor), (.k % $NC) ] ]                   as $cooccur2

# The rejects this lens exists to surface -- IDENTICAL HEADER, ZERO SHARED
# VALUES -- are by definition the pairs the inverted index never visits.
# They need their own pass, but it is over same-name groups only (~809 pairs),
# not the N^2 space.  Dropping this would silently delete the finding the
# header comment calls the most valuable line in the report.
| [ $cols
  | to_entries
  | group_by(.value.hdr | norm)
  | .[]
  | select(length > 1)
  | map(.key) as $ids
  | range(0; $ids | length) as $a | range($a + 1; $ids | length) as $b
  | [$ids[$a], $ids[$b]] ]                                          as $samename

| [ ($cooccur + $cooccur2 + $samename | unique)[]
  | .[0] as $i | .[1] as $j
  | $cols[$i] as $L | $cols[$j] as $R
  | select($L.file != $R.file or $L.sheet != $R.sheet)
  | ($L.set | length) as $nl
  | ($R.set | length) as $nr
  # cheap domain-size gate before the intersection
  | select( ($nl <= $nr * $RATIO) and ($nr <= $nl * $RATIO) )
  # n_shared from the sweep counter, falling back to the intersection for
  # $samename pairs (which by construction never co-occur, so their count is
  # absent and the true answer is 0 -- but compute it rather than assume it,
  # since assuming is how this lens would start lying).
  | ( $cnt["\($i),\($j)"]
      // (($L.set - ($L.set - $R.set)) | length) )                   as $ns
  # The loose count, from the norm2 sweep.  Same fallback rule and same reason:
  # compute it rather than assume 0 for pairs that sweep never counted.
  | ( $cnt2["\($i),\($j)"]
      // (($L.set2 - ($L.set2 - $R.set2)) | length) )                as $ns2
  | ($nl + $nr - $ns)                                                as $uni
  | { l: {file: $L.file, sheet: $L.sheet, col: $L.col, hdr: $L.hdr},
      r: {file: $R.file, sheet: $R.sheet, col: $R.col, hdr: $R.hdr},
      n_l: $nl, n_r: $nr, n_shared: $ns,
      # SECOND statistic, never mixed into n_shared.  >= $ns by construction
      # (norm2 is a coarsening of norm, so it can only merge, never split).
      n_shared_norm: $ns2,
      # uniqueness = distinct/populated.  Carried HERE rather than recomputed
      # later because `dag` escalating name->value->pk must not need a second
      # pass over the sidecars: one call, everything the next decision needs.
      uniq_l: (if ($L.n_all // 0) == 0 then 0
               else (($nl / $L.n_all) * 1000 | round) / 1000 end),
      uniq_r: (if ($R.n_all // 0) == 0 then 0
               else (($nr / $R.n_all) * 1000 | round) / 1000 end),
      jaccard: (if $uni == 0 then 0 else (($ns / $uni) * 1000 | round) / 1000 end),
      # containment: the max side-coverage.  A small dimension table joining
      # into a big fact table has low jaccard but containment near 1.0, and
      # jaccard alone would hide it.
      contain: (if $nl == 0 or $nr == 0 then 0
                else ((([$ns / $nl, $ns / $nr] | max) * 1000 | round) / 1000) end),
      same_name: (($L.hdr | norm) == ($R.hdr | norm)),
      # EXACT overlap alone decides candidate-vs-not.  "weak" is strictly a
      # relabelling of what used to be an invisible absence -- it can never
      # promote a pair that exact matching already rejected on evidence,
      # because a pair with $ns == 0 was a "reject" either way.
      verdict: (if $ns >= $MINSHARED then "candidate"
                elif $ns2 >= $MINSHARED then "weak"
                else "reject" end),
      # Which mangling made it join -- so a "weak" edge is never citable
      # without stating the rule that produced it.  Null for exact matches.
      norm_rule: (if $ns >= $MINSHARED or $ns2 < $MINSHARED then null
                  else [ (if (($L.set2 - ($L.set2 - $R.set2)) | length) > 0
                              and (($L.set | map(gsub("\\s+";"")))
                                   - (($L.set | map(gsub("\\s+";"")))
                                      - ($R.set | map(gsub("\\s+";"")))) | length) > 0
                          then "whitespace" else empty end),
                         (if ($L.set + $R.set
                              | map(select(test("^[0-9]{1,2}/[0-9]{1,2}/[0-9]{2}$")))
                              | length) > 0
                          then "yy->yyyy" else empty end) ]
                       | if length == 0 then "norm2" else join("+") end end),
      why: (if $ns == 0 and $ns2 > 0 then
              "0 EXACT shared values; \($ns2) after normalisation -- joins only after mangling, state the rule"
            elif $ns == 0 then
              (if (($L.hdr | norm) == ($R.hdr | norm))
               then "IDENTICAL HEADER, ZERO SHARED VALUES -- name agreement is not evidence"
               else "no shared values" end)
            else "\($ns) shared values" end),
      # counter-evidence, so a reject is citable rather than an absence
      sample_l: ($L.set | .[0:3]),
      sample_r: ($R.set | .[0:3]) }
  # 06/4.3.  Apply the ledger LAST, after every measured field is final, so
  # the promotion is provably incapable of feeding back into a measurement.
  | . as $row
  | ($LIDX[pkey($row.l; $row.r) | tostring]) as $f
  | if $f == null then .
    elif $f.kind == "confirm" and $row.verdict != "candidate" then
      . + { verdict: "candidate",
            verdict_measured: $row.verdict,
            promoted_by: "ledger",
            ledger_rows: $f.n_rows_observed,
            norm_rule: ($f.norm_rule // $row.norm_rule),
            why: "PROMOTED FROM \($row.verdict) BY LEDGER: \($f.n_rows_observed) rows OBSERVED by \($f.by // "?") under \($f.norm_rule // "no rule") -- measured overlap here is still \($row.n_shared)" }
    elif $f.kind == "refute" and $row.verdict == "candidate" then
      . + { verdict: "reject",
            verdict_measured: $row.verdict,
            promoted_by: "ledger",
            ledger_rows: $f.n_rows_observed,
            why: "DEMOTED FROM candidate BY LEDGER: refuted by \($f.by // "?") -- measured overlap here is \($row.n_shared)" }
    # A finding that agrees with the measurement changes nothing and must not
    # add fields: an unnecessary diff is how a no-op reads as a regression.
    else . end ]


# ---- WHAT TO ACTUALLY EMIT -------------------------------------------------
# The full pair space on the reference corpus is 171630 pairs / 64MB.  Emitting
# that defeats the entire purpose: the point of this tool is to SAVE model
# round-trips, and no model can read 64MB.  So the default output is
# DECISION-SIZED, and `--all` is available when a human wants the raw space.
#
# Which rejects are worth printing?  Only the PLAUSIBLE ones.  A reject between
# two columns nobody would ever have joined is noise; a reject between two
# columns that SHARE A NAME is the finding -- it is exactly the join a
# name-matching agent (or a human skimming headers) would have made.  Measured
# here: 809 such pairs, every one a silent wrong join avoided.
| ( map(select(.verdict == "candidate"))
    | sort_by(-.contain, -.n_shared) )                               as $acc
#
# `.n_shared == 0` is NOT redundant with `.verdict == "reject"` (6.15).
# verdict is `n_shared >= $MINSHARED`, so raising the floor DEMOTES real
# candidates into this arm rather than dropping them: measured at
# --min-shared 20, 90 069 rows / 30 527 210 B arrive here with n_shared>0
# -- rows the caller explicitly asked to filter out.  The reject arm exists
# for ONE finding: identical header, ZERO shared values (the join a
# name-matching agent would confidently have made and gotten wrong).  Pin
# it to that finding so the floor removes rows instead of relabelling them.
| ( map(select(.verdict == "reject" and .same_name and .n_shared == 0))
    | sort_by(-.n_l) )                                               as $rej
#
# THE WEAK ARM MUST BE IN THE DEFAULT OUTPUT (6.19).  The whole defect this
# verdict was added to fix is that these pairs were INVISIBLE -- not
# rejected, never enumerated.  Computing the verdict and then emitting it
# only under `--all` reproduces that defect exactly one layer up: every
# default caller still cannot see them, and `--all` is documented as the
# raw-space escape hatch a human reaches for, not the path a tool takes.
# A finding that is only visible when you already suspected it is not a
# finding.  Ranked by normalised overlap so the strongest near-joins lead.
| ( map(select(.verdict == "weak"))
    | sort_by(-.n_shared_norm) )                                     as $weak
| ( if $ALL then (map(.) | .[])
    else
      ( (if $TOP > 0 then $acc[0:$TOP]  else $acc  end)[]
      , (if $TOP > 0 then $rej[0:$TOP]  else $rej  end)[]
      , (if $TOP > 0 then $weak[0:$TOP] else $weak end)[] )
    end )
# Samples are counter-evidence for a human reading ONE reject, not bulk output.
| if $ALL then . else del(.sample_l, .sample_r) end

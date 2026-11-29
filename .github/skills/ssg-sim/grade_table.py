#!/usr/bin/env python3
"""257 G2 2.2 -- the table-vs-table grader: wpx's loose csv vs a reference xlsx.

FOUR verdicts, not two:

    MATCH                     every reference value is present in the candidate
    MISMATCH                  reference values are missing from the candidate
    NOT-DECIDABLE-FROM-FILES  the case has no answer derivable from files/
    UNGRADED-NO-KEY           no reference exists (answer/ absent or empty)

Why four and not two, in the two places it actually bites:

  * UNGRADED-NO-KEY is forced by FACT-2 -- only 2 of 1,224 cases ship a
    populated `answer/`.  A binary grader scores the other 1,222 as ZERO and
    reports a catastrophic system failure where there is nothing but a missing
    reference.  The number that comes out of that is not a low score, it is a
    meaningless one.
  * NOT-DECIDABLE-FROM-FILES is inherited from 256 9.4 and is the one that
    changes behaviour under optimisation.  Several corpus cases are correctly
    answered by a REFUSAL (measured 2026-08-25: 4 of 10 in one batch -- a stat
    that is not in the cited source, a cost with no budget figure, a score
    whose formula exists nowhere in files/, a date range with no records).  A
    grader with only MATCH/MISMATCH marks the honest "I cannot derive this"
    as failure and rewards a confident fabrication, training in exactly the
    behaviour that made the DC04 run wrong.

NEVER compares bytes.  An .xlsx embeds a creation timestamp, so two runs of a
CORRECT solver differ byte-wise (verified 256 9.5).  Cell VALUES only.

Comparison is VALUE-SET, not positional: wpx emits a loose csv by design and
will not reproduce sheet layout, column order, or header spelling.  Demanding
positional identity would grade FORMATTING and call it correctness.  So the
question asked here is the weaker, honest one: does the candidate CONTAIN
every value the reference asserts?  That is a NECESSARY condition, and this
file states plainly that it is not a sufficient one -- see `--strict`.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from pathlib import Path

MATCH = "MATCH"
MISMATCH = "MISMATCH"
NOT_DECIDABLE = "NOT-DECIDABLE-FROM-FILES"
UNGRADED = "UNGRADED-NO-KEY"

# A refusal is a first-class deliverable, so it needs a machine-readable
# signal.  Prose sniffing ("I could not find...") would be a guess about
# intent; an explicit marker is a CLAIM the candidate makes and can be held
# to.  wpx writes NOT-DECIDABLE as the sole cell of its csv (or a
# NOT-DECIDABLE file) when the case has no answer in files/.
REFUSAL_TOKENS = {"not-decidable", "not-decidable-from-files", "no-answer"}


def norm(v: object) -> str:
    """Normalise ONE cell to a comparable token.

    The normalisations are the ones the corpus forces, each measured:
      * `1,234.50` / `$1,234.50` / `(1,234.50)` -- money arrives as a
        comma-formatted STRING in some cells and a JSON number in others
        (measured in the FY24 freight case), so `5116.53 != "5,116.53"`
        would be a false MISMATCH about formatting.
      * trailing `.0` -- openpyxl reads an integer-valued cell as float
        `104.0`; a csv writes `104`.  Same value, different repr.
      * case + whitespace -- header spelling is not the answer.
    """
    s = "" if v is None else str(v).strip()
    if not s:
        return ""
    t = s.replace("\u00a0", " ").strip()
    neg = t.startswith("(") and t.endswith(")")
    if neg:
        t = t[1:-1]
    t = t.lstrip("$£€").replace(",", "").strip().rstrip("%")
    if re.fullmatch(r"-?\d+(\.\d+)?", t):
        f = float(t)
        if neg:
            f = -f
        # Integral floats collapse to int repr so 104.0 == 104.
        return str(int(f)) if f == int(f) else str(f)
    return s.casefold()


def cells_from_xlsx(path: Path) -> list[str]:
    from openpyxl import load_workbook

    wb = load_workbook(path, data_only=True)
    out: list[str] = []
    for ws in wb:
        for row in ws.iter_rows(values_only=True):
            out.extend(n for n in (norm(c) for c in row) if n)
    return out


def cells_from_csv(path: Path) -> list[str]:
    # utf-8-sig: Excel-authored csv carries a BOM that would otherwise glue
    # itself to the first token and fail to match.
    with path.open(newline="", encoding="utf-8-sig", errors="replace") as fh:
        return [n for row in csv.reader(fh) for n in (norm(c) for c in row) if n]


def collect(root: Path) -> tuple[list[str], list[Path]]:
    """Every cell value under `root`, from .xlsx and .csv/.tsv/.txt alike."""
    vals: list[str] = []
    seen: list[Path] = []
    for p in sorted(root.rglob("*")):
        if not p.is_file():
            continue
        try:
            if p.suffix.lower() == ".xlsx":
                vals.extend(cells_from_xlsx(p))
            elif p.suffix.lower() in (".csv", ".tsv", ".txt"):
                vals.extend(cells_from_csv(p))
            else:
                continue
        except Exception as exc:  # noqa: BLE001
            # An unreadable reference must never silently become MATCH.
            print(f"warn: unreadable {p}: {exc.__class__.__name__}", file=sys.stderr)
            continue
        seen.append(p)
    return vals, seen


def is_refusal(vals: list[str]) -> bool:
    return bool(vals) and all(v in REFUSAL_TOKENS for v in vals)


def _is_number(v: str) -> bool:
    """True when a normalised cell is a bare number.

    `norm()` has already stripped currency symbols, thousands separators,
    parens-negatives and a trailing `%`, so an answer cell reaches here as a
    plain numeral.  Anything else is a label, a note or a date.
    """
    return bool(re.fullmatch(r"-?\d+(\.\d+)?", v or ""))


def grade(candidate: Path, key: Path, strict: bool = False,
          exact: bool = False) -> dict:
    key_vals, key_files = collect(key) if key.is_dir() else ([], [])
    cand_vals, cand_files = collect(candidate) if candidate.is_dir() else ([], [])

    # UNGRADED first: with no key there is nothing to be right or wrong about,
    # and any other verdict here would be manufactured.
    if not key_files or not key_vals:
        return {
            "verdict": UNGRADED,
            "reason": f"no reference values under {key}",
            "key_files": [str(p) for p in key_files],
            "candidate_files": [str(p) for p in cand_files],
        }

    key_refuses = is_refusal(key_vals)
    cand_refuses = is_refusal(cand_vals)
    if key_refuses:
        # The reference itself says the case is not answerable from files/.
        # Agreeing is CORRECT; producing numbers anyway is the failure.
        return {
            "verdict": NOT_DECIDABLE if cand_refuses else MISMATCH,
            "reason": (
                "reference is a refusal; candidate agrees"
                if cand_refuses
                else "reference is a refusal; candidate asserted values anyway"
            ),
            "key_files": [str(p) for p in key_files],
            "candidate_files": [str(p) for p in cand_files],
        }
    if cand_refuses:
        return {
            "verdict": MISMATCH,
            "reason": "candidate refused but the reference carries an answer",
            "missing": sorted(set(key_vals))[:25],
            "key_files": [str(p) for p in key_files],
            "candidate_files": [str(p) for p in cand_files],
        }

    cand_set = set(cand_vals)

    # 257 G2 2.3, MEASURED: an answer workbook is not all answer.  In the FY24
    # freight key, 115 values split into 57 numeric cells and 23 prose cells
    # like `source: "fy24 freight actuals by lane.xlsx" (gl export ...)` and
    # `- claims cols pending d.whitfield dec deck`.  Those are the analyst's
    # titles, provenance notes and open questions -- scaffolding around the
    # answer, not the answer.
    #
    # Requiring them turns the verdict into "did the candidate transcribe the
    # commentary?" when the question asked is "did it get the numbers right?".
    # A skill could compute every figure correctly and still MISMATCH for
    # failing to echo a colleague's to-do note.  So the REQUIRED set is the
    # key's numeric cells; labels remain visible in the report but do not
    # decide the verdict.
    #
    # This is a deliberate loosening, so it is fenced two ways:
    #   * a key with no numeric cells is UNGRADED, never a vacuous MATCH
    #     (that is exactly the case where "required set" would be empty and
    #     any candidate, including an empty one, would trivially contain it);
    #   * --exact restores whole-workbook containment.
    required = key_vals if exact else [v for v in key_vals if _is_number(v)]
    if not required:
        return {
            "verdict": UNGRADED,
            "reason": (
                f"no numeric reference values under {key}; nothing to require "
                "(pass --exact to grade on labels too)"
            ),
            "key_files": [str(p) for p in key_files],
            "candidate_files": [str(p) for p in cand_files],
        }
    missing = sorted({v for v in required if v not in cand_set})
    result = {
        "key_files": [str(p) for p in key_files],
        "candidate_files": [str(p) for p in cand_files],
        "graded_on": "all cells" if exact else "numeric cells",
        "required_values": len(set(required)),
        "key_values": len(set(key_vals)),
        "candidate_values": len(cand_set),
        "missing_count": len(missing),
    }
    if missing:
        result["verdict"] = MISMATCH
        result["reason"] = f"{len(missing)} reference value(s) absent from candidate"
        result["missing"] = missing[:25]
        return result
    # Containment holds.  Under --strict, a candidate that ALSO carries a pile
    # of unreferenced values is not a clean match: dumping the whole source
    # table trivially contains the answer and would otherwise score MATCH.
    extra = sorted(cand_set - set(key_vals))
    result["extra_count"] = len(extra)
    if strict and extra:
        result["verdict"] = MISMATCH
        result["reason"] = f"strict: {len(extra)} value(s) not in the reference"
        result["extra"] = extra[:25]
        return result
    result["verdict"] = MATCH
    result["reason"] = "every reference value present in candidate"
    return result


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("candidate", type=Path, help="wpx-out/ (loose csv)")
    ap.add_argument("key", type=Path, help="answer/ (reference xlsx)")
    ap.add_argument(
        "--strict",
        action="store_true",
        help="also fail when the candidate carries values absent from the key",
    )
    ap.add_argument(
        "--exact",
        action="store_true",
        help="require EVERY key cell, including titles and analyst notes",
    )
    ap.add_argument("--json", action="store_true", help="emit json only")
    args = ap.parse_args()

    res = grade(args.candidate, args.key, strict=args.strict,
                exact=args.exact)
    if args.json:
        print(json.dumps(res, indent=2))
    else:
        print(f"{res['verdict']}: {res['reason']}")
        for k in ("missing", "extra"):
            if res.get(k):
                print(f"  {k}: {res[k]}")
    # Exit code carries the verdict so a shell caller can branch WITHOUT
    # parsing prose.  UNGRADED is deliberately NOT 0: it is not a pass, and a
    # bench that counts it as one reports coverage it does not have.
    return {MATCH: 0, MISMATCH: 1, NOT_DECIDABLE: 0, UNGRADED: 3}[res["verdict"]]


if __name__ == "__main__":
    sys.exit(main())

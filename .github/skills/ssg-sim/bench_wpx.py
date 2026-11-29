#!/usr/bin/env python3
"""257 G2 2.3 -- `ssg bench wpx N`: headless wpx over N microcosmo cases.

WHY THIS IS NOT `run_cases`
---------------------------
The existing bench grades `turn.answer` -- the TEXT the child returned --
against an `expected` dict inside a case json.  wpx does not answer in text.
Its deliverables are FILES it writes inside the jail (`wpx-out/*.csv` plus
`wpx-run.jsonl`), and `SimulatedTurn` carries no jail path, so `grade_case`
structurally cannot see them.  Bending `run_cases` into this shape would mean
threading a jail path through five layers whose every other caller has no use
for it, to serve one skill.  A separate runner that REUSES the shared pieces
(`build_skill_jail`, `child_home`, `graded_run_dir`, `_copilot_p_argv`) is the
smaller change and keeps the text-grading path untouched.

WHAT IT GRADES
--------------
`grade_table.py`, verdict-for-verdict: MATCH / MISMATCH /
NOT-DECIDABLE-FROM-FILES / UNGRADED-NO-KEY.  Candidate = the run dir's
`wpx-out/`; key = the case's `answer/`.

THE CASE SELECTION IS THE MEASUREMENT
-------------------------------------
Only cases that have BOTH `utterance.json` (the query) and a populated
`answer/` (the key) are benchable -- 12 today.  Cases are taken in SORTED
order and truncated, so two `bench wpx 5` runs grade the same five cases;
otherwise successive runs are not comparable and the number drifts for
reasons that have nothing to do with the skill.

READ-ONLY OVER THE CORPUS
-------------------------
The corpus is not version-controlled.  This runner NEVER writes inside a case
directory: the jail gets symlinks to `files/`, and every artifact lands under
the run dir.  `--verify-corpus` re-fingerprints the cases afterwards and fails
loudly if anything moved.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import grade_table  # noqa: E402
import server  # noqa: E402

CORPUS_ROOT = Path(
    os.environ.get(
        "MICROCOSMO_ROOT",
        "/workspace/datasets/microcosmo/crossapp-cases-1224/cases",
    )
)

# NO FRAMING.  257 G5 5.2: "ssg-sim bench simulator config for wpx skill
# without system prompt inject part, just plain GHCP".  The child gets the
# skill and the case query, and nothing else.
#
# What used to be here, and why removing it is a CORRECTNESS fix rather than
# a purity one.  The old FRAMING string said:
#
#     "Read ONLY files/ and utterance.json in your working directory."
#
# After the 2026-08-26 ruling that sentence is FALSE and actively harmful.
# `summary.md` is now the brief -- wpx's SKILL.md prescribes "read summary.md
# FIRST" -- so the injected system prompt forbade, in the highest-priority
# channel available, the exact first step the skill under test mandates.  A
# bench that argues with its own candidate measures the argument.
#
# It was also the wrong MECHANISM for the job it claimed.  Its comment said
# the child "cannot be trusted ... before it starts globbing", but a sentence
# in a prompt is advice, not a fence: isolation is a property of the
# filesystem.  That fence is `setup_run` + CASE_ANSWER_CHANNELS, enforced by
# tests/assert-wpx-jail-answer-only.sh, which cannot be talked out of.
#
# The refusal-token instruction (NOT-DECIDABLE) is not lost: it lives in
# wpx/SKILL.md, which is where a claim about the skill's contract belongs and
# where the bench is actually measuring whether it was followed.
#
# MEASURED, and it corrects this item's own premise: the plan expected to
# strip "You are an Excel add-in assistant" (server.BASE_SYSTEM_PROMPT).  That
# string NEVER reached a wpx payload -- grep over every run_*_wpx_* traffic
# file returns zero hits, because BASE_SYSTEM_PROMPT is confined to the HTTP
# endpoint (server.py:2529) and the graded route is `copilot -p`.  Asserting
# its absence would have passed VACUOUSLY forever.  The string that really was
# injected is the FRAMING above, and that is what the gate now asserts on.


def benchable_cases(root: Path) -> list[Path]:
    """Cases with BOTH a query and a key, in stable sorted order.

    A case missing `answer/` is not a failure and must not be graded as one
    (FACT-2) -- it is simply not benchable yet, so it is not selected.
    """
    out = []
    if not root.is_dir():
        return out
    for case in sorted(root.iterdir()):
        if not case.is_dir():
            continue
        if not (case / "utterance.json").is_file():
            continue
        answer = case / "answer"
        if answer.is_dir() and any(answer.glob("*.xlsx")):
            out.append(case)
    return out


def fingerprint(cases: list[Path]) -> dict[str, str]:
    """sha256 over every input file, to prove the run did not mutate them."""
    fp = {}
    for case in cases:
        files = case / "files"
        if not files.is_dir():
            continue
        for f in sorted(files.rglob("*")):
            if f.is_file():
                h = hashlib.sha256(f.read_bytes()).hexdigest()
                fp[str(f.relative_to(case.parent))] = h
    return fp


def setup_run(case: Path, dest: Path) -> None:
    """Build the wpx bench payload: the whole case EXCEPT the withheld set.

    257 G5 5.1 / the 2026-08-26 ruling: "the only thing we need jail when
    bench wpx is answer".  This function used to link `files/` and nothing
    else, which was the old seven-channel jail expressed a second time.  It
    now mirrors `server.CASE_ANSWER_CHANNELS` -- ONE definition of what is
    withheld, so the two cannot drift apart.

    The withheld set is `answer/` AND `solver/`, which is one name wider than
    the ruling's literal text.  That is deliberate and it was MEASURED, not
    assumed.  Shipping `solver/` withheld only the answer while handing over
    the machine that prints it: on soc-13-1081.02_task-15905_cv-b61dd835,
    running `bash solver/solve.sh` inside the payload regenerated the graded
    workbook at 163/163 cells identical to the withheld key.  A candidate that
    typed one command would have scored 100% having learned nothing, and that
    score would be indistinguishable from real work.  The ruling itself asks
    for this reading elsewhere -- "JAIL the solver, it should not see the
    answer directly" -- so `solver/` is the jailed party, not a jail input.
    (Confirmed with the user 2026-08-26.)

    `summary.md`, `transcript.json`, `requirement.md` and `meta.json` all
    REMAIN visible: those are the brief, and withholding them was the old
    mistake this item exists to undo.

    That change is not cosmetic: wpx's SKILL.md prescribes "read summary.md
    FIRST".  With the old payload that file did not exist in the working
    directory, so the child was handed a method it could not follow and every
    case would have failed for the HARNESS's reason, not the skill's.

    ONE SYMLINK PER FILE inside REAL directories, never a symlinked `files/`
    directory.  A linked directory does not jail, because `files/..` resolves
    THROUGH the link to the real case dir -- `cat files/../answer/x.xlsx`
    would then reach the key with no traversal check to stop it.
    """
    (dest / "wpx-out").mkdir(parents=True, exist_ok=True)
    real_files = dest / "files"
    real_files.mkdir(exist_ok=True)
    for f in sorted((case / "files").iterdir()):
        link = real_files / f.name
        if not link.exists():
            link.symlink_to(f.resolve())
    # The rest of the case root: summary.md, transcript.json, requirement.md,
    # meta.json ... everything the ruling made an INPUT.  Only the members of
    # server.CASE_ANSWER_CHANNELS (answer/, solver/) are withheld.
    for entry in sorted(case.iterdir()):
        if entry.name in server.CASE_ANSWER_CHANNELS:
            continue
        if entry.name in ("files", "utterance.json"):
            continue  # handled above / rewritten below
        dst = dest / entry.name
        if dst.exists():
            continue
        if entry.is_dir():
            # A real dir of per-file symlinks, for the `..` reason above.
            dst.mkdir()
            for sub in sorted(entry.rglob("*")):
                target = dst / sub.relative_to(entry)
                if sub.is_dir():
                    target.mkdir(exist_ok=True)
                elif not target.exists():
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.symlink_to(sub.resolve())
        else:
            dst.symlink_to(entry.resolve())
    # utterance.json is REWRITTEN, not copied: solve.sh sets `corpus_dir` to
    # the case ROOT, which is right for solve and fatal here -- copying it
    # verbatim hands the child an absolute path to the unjailed case dir.
    utt = json.loads((case / "utterance.json").read_text(encoding="utf-8"))
    utt["corpus_dir"] = str(dest.resolve())
    (dest / "utterance.json").write_text(
        json.dumps(utt, indent=2), encoding="utf-8"
    )
    (dest / "wpx-run.jsonl").touch()


def query_of(case: Path) -> str:
    utt = json.loads((case / "utterance.json").read_text(encoding="utf-8"))
    for key in ("prompt", "scenario", "query", "utterance"):
        val = utt.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    raise ValueError(f"{case.name}: utterance.json carries no query text")


def run_one(case: Path, run_dir: Path, model: str | None,
            child_env: dict[str, str] | None, timeout: int) -> dict:
    started = time.time()
    case_dir = run_dir / case.name
    jail = Path(server.build_skill_jail(Path(__file__).resolve().parents[1] / "wpx",
                                        None, False))
    # The payload goes at the JAIL ROOT: that is the child's cwd, so
    # `files/` and `utterance.json` are where its SKILL.md says they are.
    setup_run(case, jail)

    # Sample through the SHARED `sample_via_skill`, not a local
    # `subprocess.run`.  The first draft here shelled out directly, which
    # worked and was wrong twice over:
    #   * it discarded the child's typed event stream, so the run dir held
    #     verdicts but NO traffic capture -- and `prg-log.sh --corpus <run>
    #     count-by-model` then exited 0 printing nothing.  A miner that finds
    #     zero files and a miner that finds zero MATCHES both "succeed", so
    #     the plan's "prg-log.sh can read it unchanged" would have been
    #     recorded as passing on the strength of an empty result.
    #   * it re-implemented the incremental read, model-retry and jail
    #     invocation that `sample_via_skill` already owns -- a second copy to
    #     keep in step with the first.
    query = query_of(case)
    sampled = server.sample_via_skill(
        jail, "wpx", "", query, model=model,
        child_env={**os.environ, **(child_env or {})} if child_env else None,
    )
    rc = sampled.exit_code if sampled.exit_code is not None else 0
    err = (sampled.stderr or "")[-400:]
    elapsed_ms = int((time.time() - started) * 1000)

    # Write the request/response pair into the RUN DIR, which is what
    # `--corpus <run_dir>` points at.  This is the line that makes the run
    # dir a prg-log corpus rather than just a folder of csvs.
    server.log_traffic_pair(
        run_dir, system="", query=query, tools=[], sampled=sampled,
        elapsed_ms=elapsed_ms, leg=f"wpx:{case.name}",
    )

    # Harvest BEFORE grading, so a graded run keeps its evidence even when the
    # verdict is MISMATCH -- the artifacts are the input to distill (G3).
    case_dir.mkdir(parents=True, exist_ok=True)
    for art in ("wpx-out", "wpx-run.jsonl", "wpx-gaps.md"):
        src = jail / art
        if src.is_dir():
            shutil.copytree(src, case_dir / art, dirs_exist_ok=True)
        elif src.is_file():
            shutil.copy2(src, case_dir / art)

    verdict = grade_table.grade(case_dir / "wpx-out", case / "answer")
    verdict.update({
        "id": case.name,
        "elapsed_ms": int((time.time() - started) * 1000),
        # The model the child REPORTED, not the one we asked for: with no
        # --model the request is "host default", and recording that string as
        # the model makes two runs on different hosts look identical.
        "model": sampled.model or model or "host-default",
        "child_rc": rc,
    })
    if rc != 0:
        verdict["child_stderr"] = err
    # A non-zero child that still produced no output is a HARNESS failure, not
    # a wrong answer.  Distinguish them: reporting an infrastructure crash as
    # MISMATCH would blame the skill for the rig breaking.
    if rc != 0 and not (case_dir / "wpx-out").exists():
        verdict["verdict"] = "ERROR"
        verdict["reason"] = f"child rc={rc}: {err[:200]}"
    return verdict


def main() -> int:
    ap = argparse.ArgumentParser(description="headless wpx bench")
    ap.add_argument("count", nargs="?", default="2")
    ap.add_argument("--model", default=None)
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--timeout", type=int, default=900)
    ap.add_argument("--root", type=Path, default=CORPUS_ROOT)
    ap.add_argument("--traffic", type=Path,
                    default=Path(server.DEFAULT_TRAFFIC))
    ap.add_argument("--case", action="append", default=None,
                    help="bench these case ids instead of the first N. "
                         "Repeatable. Needed to target a NAMED case: "
                         "selection is otherwise a prefix, so reaching "
                         "case #4 would mean paying for 4.")
    ap.add_argument("--dry-run", action="store_true",
                    help="select + set up + grade with NO model call "
                         "(zero credits): proves the rig, not the skill")
    args = ap.parse_args()

    cases = benchable_cases(args.root)
    if not cases:
        print(f"no benchable cases under {args.root} (need utterance.json "
              f"AND a populated answer/)", file=sys.stderr)
        return 2
    if args.case:
        by_name = {c.name: c for c in cases}
        missing = [c for c in args.case if c not in by_name]
        if missing:
            # Loud, not silent: a typo'd or un-benchable case id must not
            # quietly shrink the run into a smaller one that still says PASS.
            print(f"not benchable (need utterance.json AND a populated "
                  f"answer/): {', '.join(missing)}", file=sys.stderr)
            return 2
        selected = [by_name[c] for c in args.case]
        limit = len(selected)
    else:
        try:
            limit = max(1, int(args.count))
        except ValueError:
            print(f"bad count {args.count!r}", file=sys.stderr)
            return 2
        selected = cases[:limit]
    if len(selected) < limit:
        # Say so rather than silently grading fewer: "bench wpx 10" returning
        # 4 verdicts is otherwise indistinguishable from 6 lost cases.
        print(f"note: only {len(selected)} of {limit} requested cases are "
              f"benchable ({len(cases)} total have both query and key)",
              file=sys.stderr)

    run_dir = server.graded_run_dir(args.traffic.resolve(), "wpx")
    child_env = server.child_home(run_dir)
    before = fingerprint(selected)
    print(f"run dir: {run_dir}  (cases={len(selected)}, jobs={args.jobs})",
          flush=True)

    if args.dry_run:
        graded = []
        for case in selected:
            jail = Path(server.build_skill_jail(
                Path(__file__).resolve().parents[1] / "wpx", None, False))
            setup_run(case, jail)
            v = grade_table.grade(jail / "wpx-out", case / "answer")
            v.update({"id": case.name, "elapsed_ms": 0,
                      "model": "dry-run", "child_rc": 0})
            graded.append(v)
    else:
        with ThreadPoolExecutor(max_workers=max(1, args.jobs)) as pool:
            graded = list(pool.map(
                lambda c: run_one(c, run_dir, args.model, child_env,
                                  args.timeout),
                selected,
            ))

    after = fingerprint(selected)
    corpus_ok = before == after
    if not corpus_ok:
        changed = sorted(set(before) ^ set(after)) or [
            k for k in before if before[k] != after.get(k)
        ]
        print(f"CORPUS MUTATED: {changed[:10]}", file=sys.stderr)

    counts: dict[str, int] = {}
    for g in graded:
        counts[g["verdict"]] = counts.get(g["verdict"], 0) + 1
    report = {
        "summary": {
            "cases": len(graded),
            "by_verdict": counts,
            # `passed` counts BOTH match and an agreed refusal: a correct
            # refusal is a correct answer (see grade_table's header).
            "passed": counts.get("MATCH", 0)
                      + counts.get("NOT-DECIDABLE-FROM-FILES", 0),
            "failed": counts.get("MISMATCH", 0) + counts.get("ERROR", 0),
            "ungraded": counts.get("UNGRADED-NO-KEY", 0),
            "corpus_unchanged": corpus_ok,
            "model": args.model or "host-default",
        },
        "cases": graded,
    }
    (run_dir / "report.json").write_text(
        json.dumps(report, indent=2, sort_keys=True), encoding="utf-8"
    )
    print(json.dumps(report["summary"], indent=2, sort_keys=True))
    print(f"report: {run_dir / 'report.json'}")
    if not corpus_ok:
        return 2
    return 0 if report["summary"]["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())

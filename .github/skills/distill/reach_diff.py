#!/usr/bin/env python3
"""Diff the REACH of a wpx attempt against the teacher's solver, per case.

257 G3 3.3.  The comparable object is NOT the code -- diffing two 12KB
solve.py files is a research project.  It is the ORDERED SET OF REACHES:
which input file did each side open, and with which lens.  That is a set
operation, and it is what move 3 of the prg.polish precedent actually did
(the "42 silo vs 18 raw rg" monoculture finding was a reach-list diff).

RULE, from the plan: diff the REACH, not the ARITHMETIC.  We report
"wpx never opened the .sql file".  We do NOT report that wpx used a dict
where the teacher used a list -- that is style, and flagging style trains
wpx to imitate rather than to solve.

usage: reach_diff.py <case-dir> <wpx-case-dir>
"""
import fnmatch
import json
import re
import sys
from pathlib import Path

# A file is "reached" if its basename appears in the text.  Deliberately
# permissive on the teacher side (it may build the name by f-string) and
# exact on the wpx side (we have its real argv).  Over-crediting the
# teacher is the SAFE direction: it makes "wpx missed this" harder to
# claim, not easier.
SIDECAR = re.compile(r"\.prg\.(jsonl|md)$")


def case_inputs(case: Path) -> list[str]:
    files = case / "files"
    if not files.is_dir():
        return []
    return sorted(p.name for p in files.iterdir() if p.is_file())


def teacher_reach(case: Path, inputs: list[str]) -> set[str]:
    """Every input file named anywhere in solver/."""
    blob = ""
    solver = case / "solver"
    if solver.is_dir():
        for p in sorted(solver.rglob("*")):
            if p.is_file():
                try:
                    blob += p.read_text(errors="replace")
                except Exception:
                    pass
    reached = {n for n in inputs if n in blob}

    # The teacher usually reaches by GLOB, not by literal name:
    # `glob.glob(os.path.join(FILES, "DC04 read rate wk*.prg.jsonl"))`.
    # Literal matching alone reported teacher_reached=[] on a 33-input case
    # whose solver reads six of them -- so EVERY divergence came out "EXTRA:
    # wpx opened it, teacher did not", which is precisely backwards and would
    # have taught wpx to stop reading the files it needs.  A false negative
    # here does not just lose a row, it INVERTS the finding.
    for m in re.finditer(r'["\']([^"\']*\*[^"\']*)["\']', blob):
        pat = m.group(1).strip()
        if not pat or "/" in pat.rstrip("/"):
            pat = pat.rsplit("/", 1)[-1]
        if not pat:
            continue
        try:
            reached |= {n for n in inputs if fnmatch.fnmatch(n, pat)}
        except Exception:
            pass
    return reached


def _observed_commands(wpx_case: Path) -> list[str]:
    """Real tool traffic from the run's *.stream.jsonl.

    PREFERRED over wpx-run.jsonl, which the SKILL asks the model to write
    about itself.  Measured on run_2026-08-26T08-03-44-759Z_wpx_430964:
    wpx-run.jsonl was 0 lines while the stream held 21 real tool
    executions.  A self-report is a claim; the stream is evidence, and a
    distiller that grades a candidate on its own account of itself will
    report "wpx reached nothing" for a run that reached plenty.
    """
    out = []
    for stream in sorted(wpx_case.parent.glob("*.stream.jsonl")):
        for line in stream.read_text(errors="replace").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except Exception:
                continue
            if rec.get("type") != "tool.execution_start":
                continue
            d = rec.get("data", {}) or {}
            a = d.get("arguments", {}) or {}
            # `arguments` arrives as a dict OR as a JSON string depending on
            # the tool -- assuming dict raises AttributeError mid-corpus.
            if isinstance(a, str):
                try:
                    a = json.loads(a)
                except Exception:
                    a = {}
            if not isinstance(a, dict):
                a = {}
            cmd = a.get("command") or a.get("path") or ""
            if cmd:
                out.append(f"{d.get('toolName','')} {cmd}".strip())
    return out


# Distinctive domain terms a solver commits to in prose/comments.  Kept as
# an explicit list, not a frequency heuristic: a heuristic over ONE solver
# file has n=1 and would invent "concepts" out of variable names.
CONCEPT_HINTS = [
    "cartons-with-epc", "cartons with epc", "weighted", "select link",
    "ship_dttm", "reconcile", "dedupe", "de-dupe", "crosswalk",
    "fiscal", "calibrat", "sidecar", "pivot",
]


def teacher_concepts(case: Path) -> list[str]:
    solver = case / "solver"
    if not solver.is_dir():
        return []
    blob = ""
    for p in sorted(solver.rglob("*")):
        if p.is_file():
            try:
                blob += p.read_text(errors="replace").lower()
            except Exception:
                pass
    return [c for c in CONCEPT_HINTS if c in blob]


def wpx_reach(wpx_case: Path, inputs: list[str]) -> tuple[set[str], list[str]]:
    """Every input file named in the wpx traffic, plus the lens list."""
    reached, lenses = set(), []
    observed = _observed_commands(wpx_case)
    if observed:
        for text in observed:
            lenses.append(text)
            for n in inputs:
                if n in text:
                    reached.add(n)
        return reached, lenses
    log = wpx_case / "wpx-run.jsonl"
    if not log.is_file():
        return reached, lenses
    for line in log.read_text(errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rec = json.loads(line)
        except Exception:
            continue
        text = f"{rec.get('tool','')} {rec.get('args','')}"
        lenses.append(text.strip())
        for n in inputs:
            if n in text:
                reached.add(n)
    return reached, lenses


def main() -> int:
    if len(sys.argv) != 3:
        print(__doc__.strip().splitlines()[-1], file=sys.stderr)
        return 2
    case, wpx_case = Path(sys.argv[1]), Path(sys.argv[2])
    inputs = case_inputs(case)
    if not inputs:
        print(f"reach_diff: no files/ under {case}", file=sys.stderr)
        return 3

    t = teacher_reach(case, inputs)
    w, lenses = wpx_reach(wpx_case, inputs)

    # Sidecars are a PRE-EXTRACTED view of their parent, so reaching the
    # sidecar counts as reaching the parent.  Not folding them would
    # manufacture a divergence out of a naming convention.
    def fold(s: set[str]) -> set[str]:
        out = set(s)
        for n in s:
            if SIDECAR.search(n):
                out.add(SIDECAR.sub("", n))
        return out

    t, w = fold(t), fold(w)
    real = [n for n in inputs if not SIDECAR.search(n)]

    rows = []
    for n in real:
        if n in t and n not in w:
            rows.append(("MISSED", n, "teacher opened it, wpx never did"))
        elif n in w and n not in t:
            rows.append(("EXTRA", n, "wpx opened it, teacher did not"))

    # ---- concept reach --------------------------------------------------
    # A FILE-level diff cannot see the traps that matter.  On
    # soc-17-2072.01 the teacher's solver names the "cartons-with-EPC"
    # weighting explicitly and wpx never mentions it -- yet BOTH sides open
    # the same spreadsheets, so a file diff scores that case as near-clean.
    # The trap lives in the CONCEPT, so we diff distinctive multi-word terms
    # the teacher's solver commits to, and report the ones the candidate
    # never engaged.  Same rule as always: reach, not arithmetic.
    concepts = teacher_concepts(case)
    wtext = " ".join(lenses).lower()
    for extra in sorted((wpx_case).glob("wpx-out/*")):
        try:
            wtext += " " + extra.read_text(errors="replace").lower()
        except Exception:
            pass
    # Two failures taught the rule encoded here.
    #  (1) Scanning only wpx's prose reported "MISSED-CONCEPT sidecar" on 3/3
    #      cases while the streams showed wpx opening .prg.* sidecars 1204
    #      times -- engagement is BEHAVIOUR before it is vocabulary.
    #  (2) Scanning the whole stream then erased the real "cartons-with-EPC"
    #      finding, because that string occurs in a spreadsheet wpx merely
    #      DUMPED.  Data flowing past the model is not the model reasoning.
    # So: behaviour is judged by which FILES were opened (the reach diff
    # above), and concepts are judged from AUTHORED text only -- what wpx
    # wrote and the commands it chose -- never from tool result payloads.
    for blob in sorted(wpx_case.parent.glob("*.stream.jsonl")):
        try:
            for line in blob.read_text(errors="replace").splitlines():
                try:
                    ev = json.loads(line)
                except Exception:
                    continue
                d = ev.get("data") or {}
                if ev.get("type") in ("assistant.message", "user.message"):
                    wtext += " " + str(d.get("content") or "").lower()
                if ev.get("type") == "tool.execution_start":
                    wtext += " " + str(d.get("arguments") or "").lower()
        except Exception:
            pass
    missed_concepts = [c for c in concepts if c not in wtext]
    for c in missed_concepts:
        rows.append(("MISSED-CONCEPT", c,
                     "teacher's solver reasons about it; candidate never mentions it"))

    verbs = {}
    for l in lenses:
        parts = l.split()
        if len(parts) >= 2:
            verbs[f"{parts[0]} {parts[1]}"] = verbs.get(f"{parts[0]} {parts[1]}", 0) + 1

    json.dump(
        {
            "case": case.name,
            "n_inputs": len(real),
            "teacher_reached": sorted(t & set(real)),
            "wpx_reached": sorted(w & set(real)),
            "divergences": [
                {"kind": k, "file": f, "why": y} for k, f, y in rows
            ],
            "n_divergences": len(rows),
            "teacher_concepts": concepts,
            "missed_concepts": missed_concepts,
            "wpx_lens_histogram": dict(sorted(verbs.items())),
            "wpx_n_reaches": len(lenses),
        },
        sys.stdout,
        indent=2,
        sort_keys=True,
    )
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

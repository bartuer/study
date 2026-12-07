#!/usr/bin/env python3
"""lesson -- plan 12 Phase B: generate, check and voice narrated, animated solutions (lab/lesson/<subject>/<id>.json).

    python3 bin/lesson.py gen   ID... [--model opus-5-5] [--force]   # B.1 + B.3: kb item + verified solution -> lesson
    python3 bin/lesson.py check [ID...] [--clips]                    # B.2: exit 0 only when every lesson passes
    python3 bin/lesson.py selftest [ID]                              # B.2 gate: 3 broken copies of ID -> 3/3 caught
    python3 bin/lesson.py voice ID... [--engine ali|edge] [--no-announce]   # B.4: render the say lines with no clip
    python3 bin/lesson.py picks [--cap 200] [--seed 12]                   # E.1: lab/lesson/picks.json (hard + good non-bjgk)
    python3 bin/lesson.py report [--picks] [--subject S]                 # D/E test_tool: questions, passing, failed + reasons

gen (B.1): the prompt is the item stem (+ choices, shared stem, figure crops) + its verified solutions + the schema +
lab/lesson/math/li5.p3.json as the one worked example.  The model EXPLAINS the known solution, it does not re-solve.
The reply is checked before anything is written; on failure gen is re-run once with the failure lines appended (B.3);
a second failure goes to lab/lesson/<subject>/failed.jsonl with the reasons and no lesson file is written.
check (B.2), one line per failure, prefixed with the check that failed:
  schema   lab/lesson/schema.json (Draft 2020-12)
  tex      every steps[].tex line typesets in MathJax 3.2.2 (node, bin/lesson_tex.cjs, no browser); say has no TeX
  answer   lesson.answer == kb answer (kb_verify.same: option letters, exact text, else the kb judge model);
           a choice lesson's last step names the letter
  object   every show / focus key is in objects.items; every op / label names a defined point; points have the
           kind's dimension (3 for solid3d, 2 for plane2d)
  assert   every lesson.asserts row recomputed from objects.points holds within 1e-6 (lengths, perpendiculars,
           midpoints, points on lines / curves, angles, values); a figure lesson needs at least one
  clip     (--clips) every say line has a clip in lab/tts/index.json whose engine is aliyun: or edge: (R-STUDY-VOICE)
"""
import argparse
import ast
import json
import math
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "bin"))
import kb_verify as kv  # noqa: E402  (chat, same, figure_parts, item_text, passages)

LESSON = ROOT / "lab/lesson"
SCHEMA = LESSON / "schema.json"
EXAMPLE = LESSON / "math/li5.p3.json"
TTS = ROOT / "lab/tts"
TTS_PY = os.environ.get("TTS_PY", "/tmp/tts-venv/bin/python")   # tts.py imports sherpa_onnx at the top
MODELS = {"opus-5-5": "claude-opus-5-5", "neon": "gemini-4-neon", "gemini-4-neon": "gemini-4-neon"}
EPS = 1e-6


# ---- kb + lesson files -----------------------------------------------------------------------------------------------
_items = {}


def kb_item(iid):
    """-> (subject, item, passages) or (subject, None, {}) when the id is not a kb item (hand-built lessons: li5.p3)"""
    subject = iid.split(".")[0]
    if subject not in kv.SUBJECT_ZH:
        return None, None, {}
    if subject not in _items:
        _items[subject] = {it["id"]: it for rows in kv.load(subject).values() for it in rows}
    return subject, _items[subject].get(iid), kv.passages(subject)


def lesson_path(iid, subject=None):
    if subject:
        return LESSON / subject / f"{iid}.json"
    hits = sorted(LESSON.glob(f"*/{iid}.json"))
    return hits[0] if hits else LESSON / (iid.split(".")[0]) / f"{iid}.json"


def all_lessons():
    """lesson files only: pick lists (a JSON object with "ids", e.g. math/pilot.json) are not lessons."""
    return sorted(p.stem for p in LESSON.glob("*/*.json") if "." in p.stem)


# ---- check (B.2) -----------------------------------------------------------------------------------------------------
def check_schema(L):
    import jsonschema
    v = jsonschema.Draft202012Validator(json.loads(SCHEMA.read_text()))
    return [f"schema {'/'.join(map(str, e.absolute_path)) or '.'}: {e.message[:160]}" for e in v.iter_errors(L)]


def tex_errors(lines):
    """[(tag, tex)] -> ['tex tag: error | tex'] via node MathJax (one process for all lines)"""
    if not lines:
        return []
    p = subprocess.run(["node", str(ROOT / "bin/lesson_tex.cjs")], input=json.dumps(lines, ensure_ascii=False),
                       capture_output=True, text=True, timeout=300)
    try:
        bad = json.loads(p.stdout.strip().splitlines()[-1])
    except Exception:  # noqa: BLE001
        return [f"tex: MathJax did not run ({p.stderr.strip()[-160:]})"]
    return [f"tex {tag}: {err} | {t[:80]}" for tag, t, err in bad]


def check_tex(L):
    out, lines = [], []
    for i, s in enumerate(L.get("steps") or []):
        for j, t in enumerate(s.get("tex") or []):
            lines.append([f"step{i + 1}.{j + 1}", t])
        if re.search(r"[$\\]|\\\(|\^|_\{", s.get("say") or ""):
            out.append(f"tex step{i + 1}: say carries TeX (the clip would read it aloud): {s['say'][:60]}")
    return out + tex_errors(lines)


def norm_ans(a):
    a = re.sub(r"\$|\\[,;!: ]|\s+|\\left|\\right|[。.]$", "", a or "")
    a = a.replace("\\dfrac", "\\frac").replace("\\tfrac", "\\frac").replace("；", ",").replace("，", ",").replace(";", ",")
    return re.sub(r"\\sqrt(\d)", r"\\sqrt{\1}", a)


def check_answer(L, it, pas):
    if it is None:
        return [], "no kb item"
    ref, mine = it.get("answer"), L.get("answer")
    if not ref or ref == "pending":
        return [], "kb has no answer"
    if not mine:
        return ["answer: the lesson states no answer (lesson.answer missing)"], None
    out = []
    if it.get("type") == "choice":
        last = L["steps"][-1]; letters = kv.norm_choice(ref)
        if not all(c in (last.get("say", "") + " ".join(last.get("tex") or [])) for c in letters):
            out.append(f"answer: the last step does not name option {letters}")
    if norm_ans(mine) == norm_ans(ref) or kv.same(it, mine, ref, pas):
        return out, "same"
    return out + [f"answer: lesson says {mine[:60]!r}, kb says {ref[:60]!r}"], None


POINT_OPS = {"seg": (1, 2), "dash": (1, 2), "dot": (1,), "sphere": (1,), "circle": (1,)}


def op_points(op):
    k = op[0]
    if k == "face":
        return list(op[1]) if isinstance(op[1], list) else [op[1]]
    return [op[i] for i in POINT_OPS.get(k, ()) if i < len(op)]


def check_objects(L):
    out, kind, O = [], L.get("kind"), L.get("objects") or {}
    if kind in ("solid3d", "plane2d") and not O.get("points"):
        return [f"object: kind {kind} has no objects.points"]
    P, items = O.get("points") or {}, O.get("items") or {}
    dim = {"solid3d": 3, "plane2d": 2}.get(kind)
    for n, c in P.items():
        if dim and len(c) != dim:
            out.append(f"object: point {n} has {len(c)} coordinates, {kind} needs {dim}")
    for n in O.get("labels") or []:
        if n not in P:
            out.append(f"object: label {n} is not a defined point")
    for where, op in [("base", o) for o in O.get("base") or []] + [(f"items.{k}", o) for k, o in items.items()]:
        if kind == "solid3d" and op[0] in ("circle", "curve") or kind == "plane2d" and op[0] == "sphere":
            out.append(f"object: {where} op {op[0]} is not drawn by the {kind} renderer")
        for n in op_points(op):
            if n not in P:
                out.append(f"object: {where} names undefined point {n}")
    for i, s in enumerate(L.get("steps") or []):
        for k in s.get("show") or []:
            if k not in items:
                out.append(f"object step{i + 1}: show key {k} is not in objects.items")
        if s.get("focus") and s["focus"] not in items:
            out.append(f"object step{i + 1}: focus key {s['focus']} is not in objects.items")
    return out


# asserts: a tiny safe evaluator over point names, A.x / A.y / A.z and a few math functions
class Pt(tuple):
    x = property(lambda s: s[0]); y = property(lambda s: s[1]); z = property(lambda s: s[2] if len(s) > 2 else 0.0)


def _v(a, b):
    return [q - p for p, q in zip(a, b)]


def _dot(u, v):
    return sum(p * q for p, q in zip(u, v))


def _norm(u):
    return math.sqrt(_dot(u, u))


def _cross(u, v):
    u, v = (list(u) + [0, 0])[:3], (list(v) + [0, 0])[:3]
    return [u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0]]


FUNCS = {"sqrt": math.sqrt, "sin": math.sin, "cos": math.cos, "tan": math.tan, "asin": math.asin, "acos": math.acos,
         "atan": math.atan, "log": math.log, "ln": math.log, "exp": math.exp, "abs": abs, "pi": math.pi, "PI": math.pi,
         "e": math.e, "deg": math.radians, "min": min, "max": max,
         "dist": lambda a, b: _norm(_v(a, b)), "dot": lambda a, b, c, d: _dot(_v(a, b), _v(c, d))}
NODES = (ast.Expression, ast.BinOp, ast.UnaryOp, ast.Call, ast.Name, ast.Load, ast.Constant, ast.Attribute,
         ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Pow, ast.USub, ast.UAdd, ast.Mod)


def ev(expr, env):
    """a JessieCode / plain expression ('x^2', '2*sqrt(5)', 'dist(O,M)', 'A.x+1') -> float"""
    if isinstance(expr, (int, float)):
        return float(expr)
    t = ast.parse(str(expr).replace("^", "**"), mode="eval")
    for n in ast.walk(t):
        if not isinstance(n, NODES) or isinstance(n, ast.Attribute) and n.attr not in ("x", "y", "z"):
            raise ValueError(f"not allowed in an assert: {ast.dump(n)[:40]}")
    return eval(compile(t, "<assert>", "eval"), {"__builtins__": {}}, {**FUNCS, **env})


def one_assert(a, P, items):
    """-> (lhs, rhs, text) for one asserts row"""
    k, args = a[0], a[1:]
    env = {n: Pt(map(float, c)) for n, c in P.items() if n.isidentifier()}
    pt = lambda n: env[n] if n in env else (_ for _ in ()).throw(KeyError(f"undefined point {n}"))
    if k == "len":
        return _norm(_v(pt(args[0]), pt(args[1]))), ev(args[2], env), f"|{args[0]}{args[1]}|"
    if k == "perp":
        return _dot(_v(pt(args[0]), pt(args[1])), _v(pt(args[2]), pt(args[3]))), 0.0, f"{args[0]}{args[1]}.{args[2]}{args[3]}"
    if k == "par":
        return _norm(_cross(_v(pt(args[0]), pt(args[1])), _v(pt(args[2]), pt(args[3])))), 0.0, f"{args[0]}{args[1]}x{args[2]}{args[3]}"
    if k == "mid":
        m, a1, b1 = pt(args[0]), pt(args[1]), pt(args[2])
        return _norm(_v(m, [(p + q) / 2 for p, q in zip(a1, b1)])), 0.0, f"{args[0]}-mid({args[1]}{args[2]})"
    if k == "on":
        p, a1, b1 = pt(args[0]), pt(args[1]), pt(args[2])
        return _norm(_cross(_v(a1, p), _v(a1, b1))), 0.0, f"{args[0]} on {args[1]}{args[2]}"
    if k == "angle":
        u, v = _v(pt(args[1]), pt(args[0])), _v(pt(args[1]), pt(args[2]))
        return math.degrees(math.acos(max(-1, min(1, _dot(u, v) / (_norm(u) * _norm(v)))))), ev(args[3], env), f"angle {args[0]}{args[1]}{args[2]}"
    if k == "val":
        return ev(args[0], {**env, "x": ev(args[1], env)}), ev(args[2], env), f"{args[0]} at x={args[1]}"
    if k == "oncurve":
        op, p = items.get(args[0]), pt(args[1])
        if not op or op[0] != "curve":
            raise KeyError(f"{args[0]} is not a curve item")
        return ev(op[1], {**env, "x": p.x}), p.y, f"{args[1]} on curve {args[0]}"
    if k == "eq":
        return ev(args[0], env), ev(args[1], env), f"{args[0]} = {args[1]}"
    raise ValueError(f"unknown assert kind {k}")


def check_asserts(L):
    O = L.get("objects") or {}
    P, items, A = O.get("points") or {}, O.get("items") or {}, L.get("asserts") or []
    if L.get("kind") in ("solid3d", "plane2d") and not A:
        return ["assert: a figure lesson lists no asserts (the stem's conditions are not checked)"]
    out = []
    for a in A:
        try:
            lhs, rhs, txt = one_assert(a, P, items)
            if not (abs(lhs - rhs) <= EPS * max(1.0, abs(rhs))):
                out.append(f"assert {json.dumps(a, ensure_ascii=False)}: {txt} = {lhs:.6g}, expected {rhs:.6g}")
        except Exception as e:  # noqa: BLE001 -- an assert that cannot be evaluated is a failure, never a pass
            out.append(f"assert {json.dumps(a, ensure_ascii=False)}: {type(e).__name__}: {str(e)[:80]}")
    return out


def clip_index():
    f = TTS / "index.json"
    return json.loads(f.read_text()) if f.exists() else {}


def key(text):
    import hashlib
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:16]


def good_clip(idx, line):
    r = idx.get(key(line)) or {}
    return (TTS / f"{key(line)}.m4a").exists() and str(r.get("engine", "")).startswith(("aliyun:", "edge:"))


def check_clips(L, idx=None):
    idx = clip_index() if idx is None else idx
    return [f"clip step{i + 1}: no aliyun/edge clip for {s['say'][:40]!r}" for i, s in enumerate(L.get("steps") or [])
            if s.get("say") and not good_clip(idx, s["say"])]


def check(L, iid=None, clips=False):
    """-> list of failure lines ([] = pass).  Later checks run only when the schema holds."""
    out = check_schema(L)
    if out:
        return out
    subject, it, pas = kb_item(iid or L["id"])
    if iid and L["id"] != iid:
        out.append(f"schema id: lesson id {L['id']} != {iid}")
    out += check_tex(L) + check_objects(L) + check_asserts(L)
    out += check_answer(L, it, pas)[0]
    if clips:
        out += check_clips(L)
    return out


# ---- gen (B.1 + B.3) -------------------------------------------------------------------------------------------------
GEN_PROMPT = """You turn a solved Beijing high-school {subject} question into a narrated, animated lesson: ONE JSON
object that follows the JSON Schema below and is played by a web page step by step (each step: a short Chinese voice
line, LaTeX formulas, and which figure objects are visible).

EXPLAIN THE KNOWN SOLUTION.  Do not re-solve the question and do not change its answer: follow the reference
solution(s) below (the first one is the official / book solution when present), in their order of ideas.

Rules:
- "id" = "{iid}", "subject" = "{subject}".  "title": short Chinese title: year + "Beijing paper" + question number + " · " + topic, in Chinese.
  "stem": the question in plain text (formulas in readable plain text, no $, no backslashes).
- "kind": "solid3d" for solid geometry (3D coordinates, three.js), "plane2d" for function graphs, conics, plane
  geometry and physics motion / field diagrams (2D coordinates, JSXGraph), "text" for everything where a figure does
  not help (algebra, sequences, counting, equations) -- "text" lessons have no "objects".
- "objects" (figure kinds): "points": name -> coordinates in a convenient frame CONSISTENT with every number in the
  stem (choose coordinates so the stated lengths, right angles, midpoints, tangencies hold exactly); point names are
  identifiers (A, B, P, O, M, F1, Q2 ...).  "labels": the points that show a name.  "base": ops always visible
  (the given figure).  "items": key -> op, shown only in the steps whose "show" lists the key (constructions,
  auxiliary lines, highlighted faces, curves).  Ops: ["seg",A,B,color?,w?] ["dash",A,B,color?] ["dot",A,color]
  ["face",[A,B,C..],color,opacity] ["sphere",O,r,color,opacity] (solid3d only) ["circle",O,r,color,opacity?] and
  ["curve","<expression in x, JessieCode: ^ for powers, sqrt, sin, cos, exp, log>",color?,w?] (plane2d only).
  A conic that is not a function is drawn as two curves (upper half "sqrt(...)" and lower half "-sqrt(...)").
  plane2d: set "axis": true for function graphs and conics; the view is framed by the POINTS, so include points
  that frame the interesting part of every curve.  Colors are "#rrggbb".
- "asserts" (figure kinds, REQUIRED, >= 3 when the stem gives that many conditions): every numeric condition of the
  stem, written so a program can recompute it from objects.points: ["len",A,B,"<value expr>"] |AB| = value;
  ["perp",A,B,C,D] AB is perpendicular to CD; ["par",A,B,C,D] AB parallel to CD; ["mid",M,A,B] M is the midpoint;
  ["on",P,A,B] P lies on line AB; ["angle",A,B,C,"<degrees>"] angle ABC; ["oncurve","<items key of a curve>",P] P lies
  on that curve; ["val","<expr in x>","<x>","<y>"]; ["eq","<expr>","<expr>"] with A.x, A.y, A.z, dist(A,B),
  dot(A,B,C,D) (= vector AB . vector CD), sqrt, sin, cos, tan, log, exp, abs, pi.  Values are expressions such as
  "2*sqrt(3)".  Every assert must hold to 1e-6 with your coordinates.
- "steps": 4-9 steps.  "title": 2-8 Chinese characters.  "say": ONE Chinese narration line per step, spoken by a
  voice: short sentences, one idea, at most ~90 characters, NO LaTeX, no $ and no backslash -- write mathematics in
  words as a teacher reads it aloud, in Chinese (square root of 3, a squared, AB equals 2 -- spoken words, not symbols).  "tex": 1-4 LaTeX lines WITHOUT $ delimiters;
  Chinese inside \\text{{...}}; standard LaTeX only (\\frac \\sqrt \\vec \\overrightarrow \\perp \\angle \\triangle
  \\cdot \\le \\ge \\Rightarrow \\begin{{cases}}).  "show": the items keys visible in this step ([] for none).
- The LAST step states the final answer in "say" and "tex" (for a choice question: name the option letter).
- "answer": the final answer alone, in the form of the reference answer (option letter(s) for a choice question;
  blanks separated by a full-width semicolon U+FF1B).
Return the JSON object only.

=== JSON SCHEMA ===
{schema}

=== WORKED EXAMPLE (a solid3d lesson; follow its style, not its content) ===
{example}

=== QUESTION ({iid}, type {qtype}) ===
{question}

=== REFERENCE ANSWER ===
{answer}

=== REFERENCE SOLUTIONS ===
{solutions}
"""


def solutions_text(it):
    sols = sorted(it.get("solutions") or [], key=lambda s: (s.get("src") not in ("official", "book"), s.get("agrees") is False))
    rows = [s for s in sols if (s.get("text") or "").strip() and (s.get("agrees") is not False)]
    return "\n\n".join(f"[{i + 1}] ({s.get('src')}{', ' + s['method'] if s.get('method') else ''})\n{s['text'].strip()}"
                       for i, s in enumerate(rows[:3])) or "(none)"


def gen_one(iid, model, force=False):
    subject, it, pas = kb_item(iid)
    if it is None:
        return iid, "fail", ["gen: not a kb item"], 0
    dst = lesson_path(iid, subject)
    if dst.exists() and not force:
        return iid, "exists", [], 0
    q = kv.item_text(it, pas)
    prompt = GEN_PROMPT.format(subject=subject, iid=iid, schema=SCHEMA.read_text(), example=EXAMPLE.read_text(),
                               qtype=it.get("type"), question=q, answer=it.get("answer"), solutions=solutions_text(it))
    figs = kv.figure_parts(subject, it, pas)
    t0, fails, L = time.time(), [], None
    for rnd in range(2):   # B.3: one fix round
        text = prompt if rnd == 0 else (prompt + "\n=== YOUR PREVIOUS LESSON ===\n" + json.dumps(L, ensure_ascii=False)
                                        + "\n=== IT FAILED THESE CHECKS; return the corrected full JSON ===\n" + "\n".join(fails))
        msg = figs + [{"type": "text", "text": text}] if figs else text
        L = kv.chat(model, msg, js=True, timeout=900, tries=3)
        if L.get("error"):
            fails = [f"gen: model error {L['error'][:120]}"]; L = {}
            continue
        L.setdefault("id", iid); L.setdefault("subject", subject)
        fails = check(L, iid)
        if not fails:
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_text(json.dumps(L, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
            return iid, f"pass round {rnd + 1}", [], time.time() - t0
    with open(LESSON / subject / "failed.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps({"id": iid, "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "model": model,
                            "reasons": fails[:20]}, ensure_ascii=False) + "\n")
    return iid, "fail", fails, time.time() - t0


# ---- selftest: deliberately broken lessons must be caught ------------------------------------------------------------
def selftest(iid):
    src = lesson_path(iid)
    L = json.loads(src.read_text())
    if check(L, iid):
        print(f"selftest: base lesson {iid} does not pass, fix it first"); return 1
    subject, it, _ = kb_item(iid)
    wrong = json.loads(json.dumps(L))
    wrong["answer"] = "A" if it and it.get("type") == "choice" and kv.norm_choice(it.get("answer")) != "A" else "12345"
    undef = json.loads(json.dumps(L)); undef["steps"][-1].setdefault("show", []).append("NoSuchObject")
    length = json.loads(json.dumps(L))
    a = next((x for x in length.get("asserts") or [] if x[0] == "len"), None)
    if a:   # move the second point of the first length condition, so that length is wrong
        length["objects"]["points"][a[2]] = [c + 0.5 for c in length["objects"]["points"][a[2]]]
    cases = [("wrong answer", wrong, "answer"), ("undefined object", undef, "object"), ("wrong length", length, "assert")]
    n = 0
    for name, M, want in cases:
        f = check(M, iid)
        hit = any(x.startswith(want) for x in f)
        n += hit
        print(f"selftest {name:16s} {'CAUGHT' if hit else 'MISSED'}  " + (next((x for x in f if x.startswith(want)), "") or "; ".join(f))[:150])
    print(f"selftest {iid}: {n}/{len(cases)} caught")
    return 0 if n == len(cases) else 1


# ---- voice (B.4) -----------------------------------------------------------------------------------------------------
def voice(ids, engine, announce):
    idx = clip_index()
    lines = []
    for iid in ids:
        L = json.loads(lesson_path(iid).read_text())
        lines += [s["say"] for s in L["steps"] if s.get("say") and not good_clip(idx, s["say"])]
    lines = list(dict.fromkeys(lines))
    print(f"voice: {len(ids)} lessons, {len(lines)} lines without a clip")
    if not lines:
        return 0
    if announce:   # R-STUDY-AUDIO: one lab/tts/index.json writer at a time -> say so in the room first
        subprocess.run(["room", "-c", "topic", "post", "progress", f"lab/tts/index.json writer: bin/lesson.py voice, "
                        f"{len(lines)} lines, engine {engine} (plan 12 B.4)", "--wi", "12/B"], capture_output=True, timeout=60)
    order = [engine] + (["edge"] if engine == "ali" else [])   # R-STUDY-VOICE: Aliyun first, Edge neural when it fails
    for eng in order:
        todo = [l for l in lines if not good_clip(clip_index(), l)]
        if not todo:
            break
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as f:
            json.dump(todo, f, ensure_ascii=False)
        subprocess.run([TTS_PY, str(ROOT / "bin/tts.py"), "--engine", eng, "--lines", f.name, "--jobs", "6"], timeout=3600)
        os.unlink(f.name)
    miss = [l for l in lines if not good_clip(clip_index(), l)]
    print(f"voice: {len(lines) - len(miss)}/{len(lines)} rendered" + (f"; still missing {len(miss)}" if miss else ""))
    return 1 if miss else 0


# ---- picks (E.1) + report (D / E test_tool) --------------------------------------------------------------------------
PICKS = LESSON / "picks.json"
SUBJECTS = ["math", "physics", "chemtry", "biology", "chinese", "english"]


def qid_of(iid):
    """the printed question an item belongs to: math.hd-ym.2017-li.q18.2 -> math.hd-ym.2017-li.q18"""
    return re.sub(r"(\.q\d+)\.\d+$", r"\1", iid)


def _quality(it):
    q = it.get("quality")
    return (q.get("score") if isinstance(q, dict) else q) or 0


def weak_points(subject):
    """plan 12 E.1 'the student-loop data shows low mastery on their knowledge ids': knowledge ids a REAL user (not a
    _selftest / _e2e / _check / _dbg account) got wrong first, from the same DuckDB as bin/mastery.py.  -> {kid: n wrong}"""
    try:
        import mastery as M
        con = M.load(M.REPO, ":memory:", quiet=True)
        rows = con.execute("""SELECT card, outcome FROM events WHERE event IN ('answer','reveal','skip')
                              AND card LIKE ? AND user NOT LIKE '\\_%' ESCAPE '\\' AND user NOT IN ('test_bot')""",
                           [subject + ".%"]).fetchall()
    except Exception:  # noqa: BLE001 -- no event store on this box: the criterion simply selects nothing
        return {}
    kb_item(subject + ".x")
    byid = _items.get(subject, {})
    out = {}
    for card, outcome in rows:
        it = byid.get(card)
        if it and outcome != "right":
            for k in it.get("knowledge") or []:
                out[k] = out.get(k, 0) + 1
    return out


def picks(cap=200, seed=12):
    """E.1: non-bjgk items with quality >= 0.9 AND (question score >= 10 OR a knowledge id the student loop shows weak
    OR the two solver models disagreed before verification: verify.agree < 2), verified or official-only, not
    needs_review, not a same_as duplicate.  Unit = the printed question (all its sub-questions together); per subject
    at most `cap` items, filled question by question in rank order: reasons count, then question score, then mock
    (hd-/xc-) before other sources, ties by a seeded hash.  Chinese / English picks are text-kind walk-throughs."""
    import hashlib
    out = {"plan": "12 E.1", "rule": picks.__doc__.split("\n")[0].strip() + " (see bin/lesson.py picks)", "cap": cap,
           "seed": seed, "by_subject": {}, "ids": []}
    for s in SUBJECTS:
        kb_item(s + ".x"); byid = _items.get(s, {})
        weak = weak_points(s)
        qscore, rows = {}, []
        for iid, it in byid.items():
            if (it.get("source") or "").startswith("bjgk"):
                continue
            qscore[qid_of(iid)] = qscore.get(qid_of(iid), 0) + float(it.get("score") or 0)
        for iid, it in byid.items():
            src = it.get("source") or ""
            v = it.get("verify") or {}
            if src.startswith("bjgk") or _quality(it) < 0.9 or it.get("needs_review") or it.get("same_as"):
                continue
            if v.get("status") not in ("verified", "official-only") or not it.get("answer") or it.get("answer") == "pending":
                continue
            why = []
            if qscore[qid_of(iid)] >= 10:
                why.append("score>=10")
            if any(k in weak for k in it.get("knowledge") or []):
                why.append("weak-kp")
            if v.get("agree") is not None and v.get("agree") < 2:
                why.append("models-disagreed")
            if why:
                rows.append((iid, why))
        groups = {}
        for iid, why in rows:
            groups.setdefault(qid_of(iid), []).append((iid, why))
        rank = lambda q: (-max(len(w) for _, w in groups[q]), -qscore[q], not (byid[groups[q][0][0]].get("source") or "")[:3] in ("hd-", "xc-"),
                          hashlib.sha1(f"{seed}{q}".encode()).hexdigest())
        chosen = []
        for q in sorted(groups, key=rank):
            g = sorted(groups[q])
            if len(chosen) + len(g) > cap:
                continue
            chosen += g
        out["by_subject"][s] = {"eligible_items": len(rows), "eligible_questions": len(groups), "picked": len(chosen),
                                "reasons": {r: sum(r in w for _, w in chosen) for r in ("score>=10", "weak-kp", "models-disagreed")},
                                "weak_kp_from_users": len(weak)}
        out["ids"] += [i for i, _ in chosen]
        out.setdefault("why", {}).update({i: w for i, w in chosen})
    PICKS.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for s, r in out["by_subject"].items():
        print(f"picks {s:8s} eligible {r['eligible_items']:4d} items / {r['eligible_questions']:4d} questions -> picked {r['picked']:3d}  {r['reasons']}")
    print(f"picks: {len(out['ids'])} items -> {PICKS.relative_to(ROOT)}")
    return 0


def failed_reasons(subject):
    """last failed.jsonl row per id (a later pass supersedes it: the lesson file exists)"""
    f, out = LESSON / subject / "failed.jsonl", {}
    if f.exists():
        for l in f.read_text().splitlines():
            try:
                r = json.loads(l); out[r["id"]] = r.get("reasons") or []
            except Exception:  # noqa: BLE001
                pass
    return out


def report(use_picks=False, subject=None, clips=False):
    """D/E test_tool.  Without --picks: per subject, the bjgk items (G4 scope) -> lesson passing / failing check /
    failed in gen (failed.jsonl, with reasons) / not generated.  With --picks: the same over lab/lesson/picks.json."""
    if use_picks:
        if not PICKS.exists():
            print("report: no lab/lesson/picks.json (run: bin/lesson.py picks)"); return 1
        ids = json.loads(PICKS.read_text())["ids"]
    else:
        ids = []
        for s in SUBJECTS:
            kb_item(s + ".x")
            ids += sorted(i for i, it in _items.get(s, {}).items() if (it.get("source") or "").startswith("bjgk"))
    by = {}
    for iid in ids:
        by.setdefault(iid.split(".")[0], []).append(iid)
    total = {"items": 0, "pass": 0, "fail": 0, "gen_failed": 0, "missing": 0}
    print(f"report {'picks' if use_picks else 'bjgk'}: subject  items  pass  fail(check)  failed(gen)  not-generated")
    for s in SUBJECTS:
        if subject and s != subject or s not in by:
            continue
        fr = failed_reasons(s); n = {"items": len(by[s]), "pass": 0, "fail": 0, "gen_failed": 0, "missing": 0}; lines = []
        for iid in by[s]:
            p = lesson_path(iid, s)
            if p.exists():
                f = check(json.loads(p.read_text()), iid, clips)
                if f:
                    n["fail"] += 1; lines.append(f"  FAIL {iid}: " + "; ".join(f)[:200])
                else:
                    n["pass"] += 1
            elif iid in fr:
                n["gen_failed"] += 1; lines.append(f"  GENFAIL {iid}: " + "; ".join(fr[iid])[:200])
            else:
                n["missing"] += 1
        print(f"report {s:8s} {n['items']:5d} {n['pass']:5d} {n['fail']:6d} {n['gen_failed']:12d} {n['missing']:14d}")
        for l in lines[:40]:
            print(l)
        if len(lines) > 40:
            print(f"  ... {len(lines) - 40} more")
        for k in total:
            total[k] += n[k]
    print(f"report total: {total['items']} items, {total['pass']} passing, {total['fail']} failing check, "
          f"{total['gen_failed']} failed in gen (reasons above), {total['missing']} not generated yet")
    return 0


# ---- main ------------------------------------------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    g = sp.add_parser("gen"); g.add_argument("ids", nargs="+"); g.add_argument("--model", default="opus-5-5")
    g.add_argument("--force", action="store_true"); g.add_argument("--jobs", type=int, default=3)
    c = sp.add_parser("check"); c.add_argument("ids", nargs="*"); c.add_argument("--clips", action="store_true")
    c.add_argument("--all", metavar="SUBJECT", help="every lesson of SUBJECT (with --only: of that pick list)")
    c.add_argument("--only", metavar="LIST", help="lab/lesson/<SUBJECT>/<LIST>.json pick list, e.g. pilot (plan 12 C.1); "
                   "a listed id without a lesson file counts as a failure")
    s = sp.add_parser("selftest"); s.add_argument("id", nargs="?", default="math.bjgk.2026.q14")
    v = sp.add_parser("voice"); v.add_argument("ids", nargs="+"); v.add_argument("--engine", choices=["ali", "edge"], default="ali")
    v.add_argument("--no-announce", action="store_true")
    pk = sp.add_parser("picks"); pk.add_argument("--cap", type=int, default=200); pk.add_argument("--seed", type=int, default=12)
    r = sp.add_parser("report"); r.add_argument("--picks", action="store_true"); r.add_argument("--subject")
    r.add_argument("--clips", action="store_true")
    a = ap.parse_args()
    if a.cmd == "gen":
        from concurrent.futures import ThreadPoolExecutor
        model = MODELS.get(a.model, a.model)
        with ThreadPoolExecutor(max(1, a.jobs)) as ex:
            res = list(ex.map(lambda i: gen_one(i, model, a.force), a.ids))
        for iid, st, fails, dt in res:
            print(f"gen {iid}: {st} ({dt:.0f} s)" + "".join(f"\n  {x}" for x in fails[:12]))
        return 0 if all(st != "fail" for _, st, _, _ in res) else 1
    if a.cmd == "check":
        if a.all and a.only:
            ids = json.loads((LESSON / a.all / f"{a.only}.json").read_text())["ids"]
        elif a.all:
            ids = [i for i in all_lessons() if i.startswith(a.all + ".") or (LESSON / a.all / f"{i}.json").exists()]
        else:
            ids = a.ids or all_lessons()
        ok = 0
        for iid in ids:
            p = lesson_path(iid)
            if not p.exists():
                print(f"FAIL {iid}: no lesson file {p.relative_to(ROOT)}"); continue
            f = check(json.loads(p.read_text()), iid, a.clips)
            ok += not f
            print(f"{'PASS' if not f else 'FAIL'} {iid}" + "".join(f"\n  {x}" for x in f))
        print(f"check: {ok}/{len(ids)} pass")
        return 0 if ok == len(ids) else 1
    if a.cmd == "selftest":
        return selftest(a.id)
    if a.cmd == "voice":
        return voice(a.ids, a.engine, not a.no_announce)
    if a.cmd == "picks":
        return picks(a.cap, a.seed)
    if a.cmd == "report":
        return report(a.picks, a.subject, a.clips)


if __name__ == "__main__":
    sys.exit(main())

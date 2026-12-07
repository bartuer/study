#!/usr/bin/env python3
"""kb_generate -- plan 13 Phase G: generate gaokao-like items from blueprints and accept them only through 4 gates.

    python3 bin/kb_generate.py math --per 3 [--limit N] [--dry-run] [--jobs 6]   # G.1 -> kb/math/generated/<bp>.jsonl
    python3 bin/kb_generate.py verify math [--jobs 6]                             # G.2 gates 1-4, report per gate
    python3 bin/kb_generate.py report math                                         # G.3 lab/kb/gen-samples-math.html
    python3 bin/kb_generate.py blind math --n 40 [--judge M] [--batch 10]          # J.1 + J.2 lab/kb/gen-blind-math.html

G.1 setter = claude-opus-5-5 (KB_SETTER): the prompt is the blueprint (parts, knowledge combination, method sequence,
step count, score, time, rubric shape, context) + its real question as the model to imitate + the generation rules of
plan 13 Context (keep the blueprint, vary context / numbers / function family / point order, never numbers-only).
One candidate per call; --per N calls per blueprint, each told what the earlier ones did so they differ.
A candidate row is an item (kb/schema/item.schema.json) plus "gen": {blueprint, setter, steps, rubric, gates, status}.
Its id is <subject>.gen.<bp source>.<bp q>-g<k>; parts of a multi-part blueprint become .1 .2 ... like real items.

G.2 gates, cheapest first (plan 13 Context); the first failure ends the candidate (status "rejected:<gate>"):
  1 schema    every part validates against item.schema.json; rubric parts sum to the blueprint score (+-0.5) and each
              rubric row names a solution step that exists (rubric step index <= step count)
  2 dist      knowledge count, step count and time_s inside the real range of the blueprint's type (min..max over
              blueprints.jsonl of that type), step count within blueprint steps +-1 per the generation rules, and
              every knowledge id is in the subject tree
  3 novelty   bge-m3 cosine of full_stem (same text kb_blueprint.novelty embeds) to every bank item < the threshold in
              generated/novelty.json (B.3); also < threshold to the other candidates already accepted
  4 solve     solver A = claude-opus-5-5 run cold (fresh call, no setter answer) and solver B = gemini-4-neon solve each
              part; both must agree with the setter's answer (kb_verify.same: letters / exact / judge model); sympy
              (kb_verify.check_sym) must not contradict when both sides parse
Accepted parts get source_rank 5, answer_src "llm-checked", generated_from = the blueprint id, quality 0.8, tag
"generated".  Rejected rows stay in the file with their failing gate and are never served (they carry tag
"generated-rejected" and the probe/item readers skip kb/*/generated/).
"""
import argparse
import json
import os
import re
import sys
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kb_verify as kv  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
KB = Path(os.environ.get("KB_DIR") or ROOT / "kb")
SETTER = os.environ.get("KB_SETTER", "claude-opus-5-5")
SOLVER_A = os.environ.get("KB_GEN_SOLVER_A", "claude-opus-5-5")
SOLVER_B = os.environ.get("KB_GEN_SOLVER_B", "gemini-4-neon")
ZH = kv.SUBJECT_ZH
try:   # the sympy cross-check runs where sympy is installed (c16: /tmp/tts-venv has it, system python has jsonschema)
    import sympy  # noqa: F401
    HAVE_SYMPY = True
except ImportError:
    HAVE_SYMPY = False


def jl(p):
    p = Path(p)
    return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()] if p.exists() else []


def gen_dir(subject):
    d = KB / subject / "generated"; d.mkdir(parents=True, exist_ok=True); return d


def bp_file(subject, bp):
    return gen_dir(subject) / f"{bp['id'].split('.', 2)[2]}.jsonl"   # math.bp.bjgk-2016-li.q15 -> bjgk-2016-li.q15.jsonl


def real_items(subject):
    by = {}
    for f in sorted((KB / subject / "items").glob("*.jsonl")):
        for r in jl(f):
            by[r["id"]] = r
    return by


def knowledge(subject):
    return {r["id"]: r for r in jl(KB / subject / "knowledge.jsonl")}


# ---- G.1 generate ------------------------------------------------------------------------------------------------------
GEN_PROMPT = """You are a senior setter of the Beijing gaokao {zh} ({subject}) paper.  Write ONE new question that
follows this blueprint (the setter's plan behind a real gaokao question) but is a different question.

=== BLUEPRINT ===
{bp}
Knowledge points (id: name), with their weight in the question:
{kps}
Method sequence the solution should follow: {methods}

=== THE REAL QUESTION THIS BLUEPRINT CAME FROM (imitate its style, level and length; do NOT copy it) ===
{real}

=== RULES ===
- KEEP: the knowledge combination, the method sequence, the number of parts ({parts}), the question type ({type}),
  the step count ({steps} steps in total, +-1), the score per part ({scores}) and the difficulty.
- VARY at least one of: the context (pure / applied), the numbers, the function family or figure, the order in which the
  knowledge points combine.  A copy of the real question with only the numbers changed is rejected.
- Use only knowledge from the Beijing high-school syllabus.
- The answer must be exact and unique.  For a choice question give 4 options A-D with exactly one correct.
- Write in Chinese, math in LaTeX inside $...$ like a printed paper.
=== STYLE OF THE BEIJING PAPER (plan 13 Phase H: a blind judge caught model-written items by these habits) ===
{figure_rule}
- Economical wording: no longer than the real question (about {real_len} characters); state each condition once; no
  redundant or decorative conditions, no restating what follows from the others, no procedural walk-throughs.
- Natural context: when applied, use an ordinary situation of the real paper (survey, sales, test scores, travel);
  never invent indices, units, rules or games.  Pure questions stay pure.
- Round numbers by construction: choose the data so that answers and intermediate values are small integers or simple
  fractions / radicals (like $\\frac{{3}}{{2}}$, $2\\sqrt3$); no reverse-engineered values such as $\\frac{{23}}{{26}}$,
  $\\frac{{\\sqrt{{57}}}}{{2}}$, $12e^{{-2}}$, and no decimals with 3+ digits.
{typeset}
{avoid}
Return JSON only:
{{"stem": "<shared stem of the question (for one part: the whole question without the options)>",
 "parts": [{{"stem": "<this part's own question; empty string when the question has one part>",
            "choices": ["A. ...", "B. ...", "C. ...", "D. ..."] (choice only, else []),
            "answer": "<final answer only: the option letter, or the exact value / expression / conclusion>",
            "score": <points>,
            "solution_steps": ["<step 1>", "<step 2>", ...]}}],
 "rubric": [{{"part": 1, "points": <points>, "step": <1-based index of the solution step that earns them>, "what": "<the scoring point>"}}],
 "knowledge": ["<knowledge id from the list above>", ...],
 "figure": null or {{"kind": "<three-view|flowchart|function-graph|geometry|solid|statistics-chart|table>",
            "data": <the figure as structured data a renderer can draw: vertices / edges / views / nodes / points>,
            "caption": "<short caption, Chinese>"}},
 "context": "pure|applied", "varied": "<what was changed relative to the real question>"}}
"""
TYPESET = ("- Typesetting: $\\frac$ (never \\dfrac, \\tfrac, \\displaystyle), no \\left / \\right; a fill-in blank is ____ "
           "(never \\underline or \\qquad); a choice stem ends with \uff08 \uff09; numeric options in ascending order; Chinese "
           "full-width punctuation (\uff0c\uff1b\uff1a\uff08\uff09) and the sentence end \"\uff0e\" -- never \"\u3002\", never an "
           "ASCII period after Chinese text.")
FIG_YES = ("- Figure: the real question has a figure.  Keep it a FIGURE: put the drawing into \"figure\" as structured data and "
           "refer to it in the stem the way the paper does (如图所示 / 如图), stating in words only what the printed paper states "
           "-- never describe a three-view, a solid, arcs or a flowchart vertex by vertex in the stem.")
FIG_NO = ("- Figure: the real question has no figure; set \"figure\": null and do not ask for one.")


def real_text(bp, items, pas):
    parts = [items[i] for i in bp["from"] if i in items]
    if not parts:
        return ""
    s = ""
    p = pas.get(parts[0].get("passage") or "", {})
    if p:
        s += (p.get("text") or "")[:3000] + "\n"
    for k, it in enumerate(parts, 1):
        s += (f"({k}) " if len(parts) > 1 else "") + (it.get("stem") or "")
        if it.get("choices"):
            s += "\n" + "\n".join(it["choices"])
        s += f"\n[answer: {it.get('answer')}]\n"
    return s[:5000]


def gen_prompt(subject, bp, items, pas, K, avoid):
    kps = "\n".join(f"- {k}: {K.get(k, {}).get('name', '?')} ({w})" for k, w in bp["knowledge"])
    scores = ", ".join(f"part {r['part']}: {r['points']}" for r in bp["rubric"])
    small = {k: bp[k] for k in ("type", "parts", "score", "time_s", "steps", "rubric", "difficulty", "context") if k in bp}
    av = ("- The other candidates for this blueprint already did: " + "; ".join(avoid) + ".  Make this one different.") if avoid else ""
    return GEN_PROMPT.format(zh=ZH[subject], subject=subject, bp=json.dumps(small, ensure_ascii=False), kps=kps,
                             methods=" -> ".join(bp.get("method_names") or bp.get("methods") or []),
                             real=real_text(bp, items, pas), parts=bp["parts"], type=bp["type"], steps=bp["steps"],
                             scores=scores, avoid=av, figure_rule=FIG_YES if has_figure(bp, items) else FIG_NO, typeset=TYPESET,
                             real_len=len(real_blind(bp, items, pas)))


def has_figure(bp, items):
    return any(items.get(i, {}).get("figures") for i in bp["from"])


def real_blind(bp, items, pas):
    return blind_text(bp["from"], items, pas)


def to_rows(subject, bp, k, g, model, dt):
    """setter reply -> one item row per part (ids like real multi-part items)"""
    src, q = bp["id"].split(".", 2)[2].rsplit(".", 1)
    base = f"{subject}.gen.{src}.{q}-g{k}"
    parts = g.get("parts") or []
    rows = []
    for n, p in enumerate(parts, 1):
        iid = base if len(parts) == 1 else f"{base}.{n}"
        stem = (g.get("stem") or "").strip()
        ps = (p.get("stem") or "").strip()
        if len(parts) > 1:
            stem = ps or stem
        elif ps:
            stem = (stem + "\n" + ps).strip()
        steps = [str(s) for s in p.get("solution_steps") or []]
        rows.append({"id": iid, "knowledge": [x for x in (g.get("knowledge") or []) if isinstance(x, str)],
                     "time_s": round(bp["time_s"] * (float(p.get("score") or 0) / bp["score"]) if bp["score"] else bp["time_s"], 1),
                     "answer": str(p.get("answer") or ""), "stem": stem, "type": bp["types"][n - 1] if n <= len(bp.get("types", [])) else bp["type"],
                     "choices": [str(c) for c in p.get("choices") or []], "score": float(p.get("score") or 0),
                     "solutions": [{"src": "llm-checked", "model": model, "method": "setter", "text": "\n".join(steps)}],
                     "source": "generated", "year": bp.get("year"), "region": "beijing",
                     "tags": ["generated"],
                     "gen": {"blueprint": bp["id"], "k": k, "part": n, "parts": len(parts), "setter": model,
                             "steps": len(steps), "rubric": [r for r in g.get("rubric") or [] if r.get("part") == n],
                             "shared_stem": (g.get("stem") or "").strip() if len(parts) > 1 else "",
                             "context": g.get("context"), "varied": g.get("varied"), "gen_s": round(dt, 1),
                             "figure": g.get("figure") if isinstance(g.get("figure"), dict) else None,
                             "style": STYLE_V, "status": "generated"}})
    return norm_rows(rows)


def set_one(prompt):
    """one setter call; when the reply's outer JSON does not decode (raw LaTeX backslashes -- MEASURED Phase H: 10/99
    "no parts", first_json then found only the inner figure object), repair the escapes like chat_json does"""
    g = kv.chat(SETTER, prompt, timeout=900, tries=3)
    if isinstance(g, dict) and g.get("parts"):
        return g
    txt = kv.chat(SETTER, prompt, js=False, timeout=900, tries=3)
    if not isinstance(txt, str):
        return g if isinstance(g, dict) else {"error": "setter returned nothing"}
    fixed = re.sub(r'\\(?!["\\/bfnrtu])', r"\\\\", txt)
    fixed = re.sub(r'\\([bfnrt])(?=[a-zA-Z])', r"\\\\\1", fixed)
    dec = json.JSONDecoder(strict=False)
    for m in re.finditer(r"\{", fixed):
        try:
            v, _ = dec.raw_decode(fixed, m.start())
        except ValueError:
            continue
        if isinstance(v, dict) and v.get("parts"):
            return v
    return g if isinstance(g, dict) else {"error": "no parts"}


def generate(subject, per=3, limit=None, dry=False, jobs=6, only=None):
    bps = jl(KB / subject / "blueprints.jsonl")
    if only:
        bps = [b for b in bps if b["id"] in only]
    if limit:
        bps = bps[:limit]
    items, pas, K = real_items(subject), kv.passages(subject), knowledge(subject)
    if dry:
        print(gen_prompt(subject, bps[0], items, pas, K, []))
        return 0

    def one(bp):
        f = bp_file(subject, bp)
        have = jl(f)
        ks = sorted({r["gen"]["k"] for r in have})
        avoid = [r["gen"].get("varied") or "" for r in have if r["gen"]["part"] == 1]
        out = []
        for k in range(1, per + 1):
            if k in ks:
                continue
            t0 = time.time()
            g = set_one(gen_prompt(subject, bp, items, pas, K, avoid))
            if g.get("error") or not g.get("parts"):
                print(f"  {bp['id']} g{k}: setter failed {str(g.get('error') or 'no parts')[:120]}", flush=True)
                continue
            rows = to_rows(subject, bp, k, g, SETTER, time.time() - t0)
            out += rows; avoid.append(g.get("varied") or "")
        if out:
            with open(f, "a", encoding="utf-8") as fh:
                for r in out:
                    fh.write(json.dumps(r, ensure_ascii=False) + "\n")
        return bp["id"], len({r["gen"]["k"] for r in out})

    t0 = time.time(); n = 0
    with ThreadPoolExecutor(max(1, jobs)) as ex:
        for bid, c in ex.map(one, bps):
            n += c
    print(f"G.1 {subject}: {n} new candidates over {len(bps)} blueprints (--per {per}) with {SETTER} in {time.time() - t0:.0f} s")
    return 0


# ---- gate 5: style (plan 13 Phase H; fix.archive/60 give-aways) ---------------------------------------------------------
STYLE_V = 2   # 1 = Phase G prompt (no style rules); 2 = Phase H prompt (Beijing typesetting, figures as data, economy)
COORD = re.compile(r"\(\s*-?\d+(?:\.\d+)?\s*,\s*-?\d+(?:\.\d+)?(?:\s*,\s*-?\d+(?:\.\d+)?)?\s*\)")
CJK_ASCII_PERIOD = re.compile(r"[\u4e00-\u9fff\uff09]\.(?:\s|$)")


BLANK = r"\\underline\{(?:\\q?quad|\\hspace\{[^{}]*\}|\\[ ,;]|~|\s)*\}"


def fix_ctrl(t):
    """undo JSON escapes that ate a LaTeX backslash: "\frac" decodes as form feed + "rac", "\times" as tab + "imes"
    (MEASURED Phase H: 114 \x0crac + 17 \t.. fields over kb/math/generated, 18 accepted Phase G/H candidates; a blind
    judge called it 'corrupted fraction command')"""
    if not t:
        return t
    t = re.sub(r"\x0c(?=[a-zA-Z])", r"\\f", t)
    t = re.sub(r"\x08(?=[a-zA-Z])", r"\\b", t)
    t = re.sub(r"\t(?=[a-zA-Z])", r"\\t", t)
    return re.sub(r"\r(?=[a-zA-Z])", r"\\r", t)


def style_norm(t):
    """Beijing typesetting, deterministic (gate 5 then checks what is left): \\frac, ____ blanks, full-width ( ) choice parens,
    no \\left / \\right, sentence end U+FF0E, no ASCII period after Chinese"""
    if not t:
        return t
    t = fix_ctrl(t)
    t = re.sub(r"\\[dt]frac", r"\\frac", t)
    t = re.sub(r"\\displaystyle\s*", "", t)
    t = re.sub(r"\$\s*" + BLANK + r"\s*\$", "____", t)       # $\underline{\qquad}$ -> ____
    t = re.sub(r"\s*" + BLANK + r"\s*\$", "$____", t)         # $a=\underline{\qquad}$ -> $a=$____
    t = re.sub(r"\$\s*" + BLANK + r"\s*", "____$", t)
    t = re.sub(BLANK, "____", t)
    t = re.sub(r"\$\$", "", t)
    t = re.sub(r"[（(]\s*\$?\s*\\q?quad\s*\$?\s*[）)]", "（ ）", t)
    t = re.sub(r"\\(?:left|right)\s*\.", "", t)
    t = re.sub(r"\\(?:left|right)(?=\s*(?:[()\[\]|]|\\[{}|]|\\[lr]?[av]ert|\\langle|\\rangle))", "", t)
    t = t.replace("\u3002", "\uff0e")
    t = re.sub(r"(?<=[\u4e00-\u9fff\uff09])\.(?=\s|$)", "\uff0e", t)
    t = re.sub(r"(?<=\$)\.(?=\s*$|\s*\n)", "\uff0e", t)
    return t


def norm_rows(rows):
    """style_norm the reader-visible text of one candidate; sort numeric options ascending and remap the answer letter"""
    for r in rows:
        r["answer"] = fix_ctrl(r["answer"])
        for x in r.get("solutions") or []:
            x["text"] = fix_ctrl(x.get("text") or "")
        r["stem"] = style_norm(r["stem"]); r["choices"] = [style_norm(c) for c in r["choices"]]
        if r["gen"].get("shared_stem"):
            r["gen"]["shared_stem"] = style_norm(r["gen"]["shared_stem"])
        if r["type"] == "choice" and len(r["choices"]) == 4:
            v = [option_value(c) for c in r["choices"]]
            a = kv.norm_choice(r["answer"])
            if all(x is not None for x in v) and v != sorted(v) and len(a) == 1 and len(set(v)) == 4:
                body = [re.sub(r"^[A-D]\s*[.\uff0e\u3001]\s*", "", c) for c in r["choices"]]
                order = sorted(range(4), key=lambda i: v[i])
                r["choices"] = [f"{'ABCD'[j]}. {body[i]}" for j, i in enumerate(order)]
                r["answer"] = "ABCD"[order.index("ABCD".index(a))]
    return rows


def option_value(c):
    """'B. $-\\frac{3}{2}$' -> -1.5; None when the option is not a plain number"""
    v = re.sub(r"^[A-D]\s*[.\uff0e\u3001]\s*", "", c).strip().strip("$").strip()
    v = re.sub(r"\\[dt]?frac", r"\\frac", v)
    m = re.fullmatch(r"(-?)\\frac\{?(\d+)\}?\{?(\d+)\}?", v)
    if m:
        return (-1 if m[1] else 1) * int(m[2]) / int(m[3])
    return float(v) if re.fullmatch(r"-?\d+(?:\.\d+)?", v) else None


def g_style(rows, bp, real_len, real_fig):
    """gate 5, regex only (no model).  Each rule is a judge give-away from fix.archive/60, calibrated on the 307 real
    Beijing questions (fix.archive/61: share of real questions each rule would reject)."""
    f = []
    if (rows[0]["gen"].get("style") or 1) < STYLE_V:
        return [f"setter prompt v{rows[0]['gen'].get('style') or 1} predates the style rules (v{STYLE_V})"]
    pre = rows[0]["gen"].get("shared_stem") or ""
    txt = "\n".join([pre] + [r["stem"] for r in rows] + [c for r in rows for c in r["choices"]])
    if re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", txt + "".join(r["answer"] for r in rows)):
        f.append("control character (a LaTeX backslash eaten by a JSON escape)")
    if re.search(r"\\(?:dfrac|tfrac|displaystyle)", txt):
        f.append("\\dfrac / \\tfrac / \\displaystyle (the paper prints \\frac)")
    if re.search(r"\\left\b|\\right\b", txt):
        f.append("\\left / \\right")
    if re.search(r"\\underline", txt):
        f.append("\\underline / \\qquad blank (the paper prints ____)")
    if "\u3002" in txt:
        f.append("sentence end \u3002 (the paper prints \uff0e)")
    if CJK_ASCII_PERIOD.search(txt):
        f.append("ASCII period after Chinese text")
    if "\uff0e" in txt and "\u3002" in txt:
        f.append("mixed sentence ends")
    for r in rows:
        if r["type"] == "blank" and "____" not in r["stem"] and "____" not in pre:
            f.append(f"{r['id']}: blank without ____")
        if r["type"] == "choice":
            v = [option_value(c) for c in r["choices"]]
            if all(x is not None for x in v) and v != sorted(v):
                f.append(f"{r['id']}: numeric options not ascending")
    if re.search(r"\d+\.\d{3,}", txt):
        f.append("decimal with 3+ digits")
    for m in re.finditer(r"\\frac\{?(\d+)\}?\{?(\d+)\}?", txt):
        if int(m[2]) >= 20 and int(m[2]) not in (25, 50, 100, 1000) or int(m[1]) >= 100:
            f.append(f"awkward fraction {m[0]}"); break
    for m in re.finditer(r"\\sqrt\{?(\d+)\}?", txt):
        n = int(m[1])
        if n > 30 and int(n ** 0.5) ** 2 != n:
            f.append(f"awkward radical {m[0]}"); break
    n_co = len(COORD.findall(txt))
    if n_co > 4:
        f.append(f"{n_co} coordinate tuples (figure written out as prose)")
    if len(blind_text(rows)) > max(1.5 * real_len, real_len + 120):
        f.append(f"length {len(blind_text(rows))} > 1.5 x the real question ({real_len})")
    fig = rows[0]["gen"].get("figure")
    if real_fig and not fig:
        f.append("the real question has a figure but the candidate has no figure data")
    if fig and not re.search(r"\u56fe", txt):
        f.append("figure data but the stem never refers to the figure")
    return f


def real_rows(bp, items, pas):
    """the real question of a blueprint in candidate-row shape (for calibrating gate 5 on real items)"""
    parts = [items[i] for i in bp["from"] if i in items]
    pre = (pas.get(parts[0].get("passage") or "", {}).get("text") or "") if parts else ""
    return [{"id": it["id"], "answer": it.get("answer") or "", "stem": it.get("stem") or "", "choices": list(it.get("choices") or []), "type": it.get("type"),
             "gen": {"shared_stem": pre, "style": STYLE_V, "figure": {"kind": "real"} if it.get("figures") else None}}
            for it in parts]


def style_calibrate(subject):
    """gate 5 on the real questions (must be ~all pass) and on the current candidates (style version ignored)"""
    bps = {b["id"]: b for b in jl(KB / subject / "blueprints.jsonl")}
    items = real_items(subject); pas = {p["id"]: p for p in jl(KB / subject / "passages.jsonl")}
    rl = {k: len(real_blind(b, items, pas)) for k, b in bps.items()}
    rf = {k: has_figure(b, items) for k, b in bps.items()}

    def rule(x):
        return re.sub(r"^\S+: ", "", re.sub(r"\d+", "N", x.split(" (")[0]))[:60]
    out = {}
    for name, sets in (("real", [real_rows(b, items, pas) for b in bps.values()]),
                       ("accepted", [r for r in candidates(subject).values() if r[0]["gen"]["status"] == "accepted"])):
        c = Counter(); bad = 0
        for rows in sets:
            bp = bps[rows[0]["gen"].get("blueprint") or rows[0]["id"].replace(".bjgk.", ".bp.bjgk-", 1).rsplit(".", 1)[0]] \
                if rows[0]["gen"].get("blueprint") else next(b for b in bps.values() if rows[0]["id"] in b["from"])
            rr = norm_rows([json.loads(json.dumps(dict(r, gen=dict(r["gen"], style=STYLE_V)), ensure_ascii=False)) for r in rows])
            for r in rr:
                r.setdefault("answer", "")
            f = g_style(rr, bp, rl[bp["id"]], rf[bp["id"]] and name == "accepted")
            bad += bool(f)
            for x in set(rule(y) for y in f):
                c[x] += 1
        out[name] = {"n": len(sets), "fail": bad, "rules": dict(c.most_common())}
        print(f"gate 5 on {name}: {bad}/{len(sets)} fail; " + "; ".join(f"{k} {v}" for k, v in c.most_common()))
    return out


# ---- G.2 verify --------------------------------------------------------------------------------------------------------
def type_ranges(subject):
    R = defaultdict(lambda: {"kn": [], "steps": [], "time": []})
    for b in jl(KB / subject / "blueprints.jsonl"):
        r = R[b["type"]]; r["kn"].append(len(b["knowledge"])); r["steps"].append(b["steps"]); r["time"].append(b["time_s"])
    return {t: {k: (min(v), max(v)) for k, v in r.items()} for t, r in R.items()}


def candidates(subject):
    """-> {(blueprint, k): [rows]} over kb/<subject>/generated/*.jsonl (rows of one candidate = its parts)"""
    C = defaultdict(list)
    for f in sorted(gen_dir(subject).glob("*.jsonl")):
        if f.name.startswith("ord."):   # plan 14 V/S fills (kb_order.py fill_gen): gated there, keyed by order, not by blueprint
            continue
        for r in jl(f):
            C[(r["gen"]["blueprint"], r["gen"]["k"])].append(r)
    return C


def g_schema(rows, bp, V):
    f = []
    for r in rows:
        f += [f"{r['id']}: schema {e.message[:100]}" for e in V.iter_errors({k: v for k, v in r.items() if k != "gen"})]
        if not r["stem"] or not r["answer"]:
            f.append(f"{r['id']}: empty stem or answer")
        if r["type"] == "choice" and (len(r["choices"]) < 4 or not kv.norm_choice(r["answer"])):
            f.append(f"{r['id']}: choice needs >= 4 options and a letter answer")
    if len(rows) != bp["parts"]:
        f.append(f"parts {len(rows)} != blueprint {bp['parts']}")
    tot = sum(r["score"] for r in rows)
    rub = [x for r in rows for x in r["gen"]["rubric"]]
    if abs(tot - bp["score"]) > 0.5:
        f.append(f"score {tot} != blueprint {bp['score']}")
    if not rub or abs(sum(float(x.get("points") or 0) for x in rub) - tot) > 0.5:
        f.append(f"rubric points {sum(float(x.get('points') or 0) for x in rub)} != score {tot}")
    for r in rows:
        for x in r["gen"]["rubric"]:
            if not isinstance(x.get("step"), int) or not 1 <= x["step"] <= r["gen"]["steps"]:
                f.append(f"{r['id']}: rubric step {x.get('step')} not a solution step (1..{r['gen']['steps']})")
    return f


def g_dist(rows, bp, TR, K):
    f = []; t = TR[bp["type"]]
    kn = set(rows[0]["knowledge"]); steps = sum(r["gen"]["steps"] for r in rows); tm = sum(r["time_s"] for r in rows)
    bad = [k for k in kn if k not in K]
    if bad:
        f.append(f"knowledge not in tree: {bad[:3]}")
    if not t["kn"][0] <= len(kn) <= t["kn"][1]:
        f.append(f"knowledge count {len(kn)} outside {bp['type']} range {t['kn']}")
    if not t["steps"][0] <= steps <= t["steps"][1]:
        f.append(f"steps {steps} outside {bp['type']} range {t['steps']}")
    if abs(steps - bp["steps"]) > 1:
        f.append(f"steps {steps} vs blueprint {bp['steps']} (+-1)")
    if not t["time"][0] <= tm <= t["time"][1]:
        f.append(f"time_s {tm} outside {bp['type']} range {t['time']}")
    return f


def full_stem(r):
    pre = r["gen"].get("shared_stem") or ""
    return "\n".join(([pre] if pre else []) + [r.get("stem") or ""] + list(r.get("choices") or []))[:1200]


def chat_json(model, prompt):
    """kv.chat, plus one repair for replies whose JSON carries raw LaTeX backslashes (MEASURED 12-07: 73/500 gemini-4-neon
    solves were "no JSON object": ```json {"solution": "... $\\{a_n\\}$ ..."} with invalid escapes like \\{ \\l \\f)"""
    a = kv.chat(model, prompt, timeout=900, tries=3)
    if not (a.get("error") or "").startswith("no JSON object"):
        return a
    txt = kv.chat(model, prompt, js=False, timeout=900, tries=3)
    if not isinstance(txt, str):
        return a
    fixed = re.sub(r'\\(?!["\\/bfnrtu])', r"\\\\", txt)                 # lone backslash -> escaped
    fixed = re.sub(r'\\([bfnrt])(?=[a-zA-Z])', r"\\\\\1", fixed)        # \frac \beta \neq \times \right: LaTeX, not escapes
    dec = json.JSONDecoder(strict=False)   # raw newlines inside strings, as the models write them
    for m in re.finditer(r"\{", fixed):
        try:
            v, _ = dec.raw_decode(fixed, m.start())
        except ValueError:
            continue
        if isinstance(v, dict) and v.get("answer") is not None:
            return v
    m = re.search(r'"answer"\s*:\s*"((?:[^"\\]|\\.)*)"', txt)
    return {"answer": m.group(1).replace("\\\\", "\\"), "solution": txt[:4000], "repair": "answer field only"} if m else a


def g_solve(rows):
    """-> (fails, solutions): both solvers, cold, per part; agree with the setter's answer"""
    f, sols = [], {}
    pas = {}
    for r in rows:
        it = dict(r)
        if r["gen"].get("shared_stem"):
            it["stem"] = r["gen"]["shared_stem"] + "\n" + r["stem"]
        q = kv.item_text(it, pas)
        if r["gen"].get("figure"):   # the figure the paper would print, as data (the solver cannot see a drawing)
            q += "\n\n【图 / figure (data)】\n" + json.dumps(r["gen"]["figure"], ensure_ascii=False)[:3000]
        res = {}
        for m, meth in ((SOLVER_A, "A"), (SOLVER_B, "B")):
            a = chat_json(m, kv.SOLVE_PROMPT.format(zh=ZH[r["id"].split(".")[0]], subject=r["id"].split(".")[0], method=kv.METHOD[meth], q=q))
            res[m] = a
            if a.get("error") or not a.get("answer"):
                f.append(f"{r['id']}: {m} gave no answer ({str(a.get('error'))[:80]})"); continue
            if not kv.same(it, a["answer"], r["answer"], pas):
                f.append(f"{r['id']}: {m} answer {str(a['answer'])[:60]!r} != setter {r['answer'][:60]!r}")
        sym = kv.check_sym(res.get(SOLVER_A, {}).get("answer", ""), r["answer"]) if r["id"].startswith("math.") and HAVE_SYMPY else None
        if sym and not sym["answer_matches"]:
            f.append(f"{r['id']}: sympy {sym['sympy']} disagree")
        sols[r["id"]] = res
    return f, sols


def verify(subject, jobs=6):
    import numpy as np
    import kb_embed as E
    import kb_blueprint as BP
    from kb import validator
    V = validator("item"); K = knowledge(subject); TR = type_ranges(subject)
    bps = {b["id"]: b for b in jl(KB / subject / "blueprints.jsonl")}
    C = candidates(subject)
    for rows in C.values():   # Beijing typesetting + LaTeX escape repair, idempotent (also repairs rows written before H)
        norm_rows(rows)
    thr = json.loads((gen_dir(subject) / "novelty.json").read_text())["threshold"]
    cnt = Counter(); t0 = time.time()
    items = real_items(subject); pas_r = {p["id"]: p for p in jl(KB / subject / "passages.jsonl")}
    RL = {k: len(real_blind(b, items, pas_r)) for k, b in bps.items()}; RF = {k: has_figure(b, items) for k, b in bps.items()}
    # gates 1 + 2 + 5 (no model; gate 5 style runs before the novelty embedding and the solve calls because it is cheap)
    stage = {}
    for key, rows in C.items():
        bp = bps[key[0]]
        st = rows[0]["gen"].get("status", "generated")
        if st == "accepted":   # Phase H: accepted rows are re-checked against gate 5 (style rules added after G)
            f = g_style(rows, bp, RL[bp["id"]], RF[bp["id"]])
            stage[key] = ("rejected:style", f) if f else st; continue
        if st != "generated" and not st.startswith("rejected:solve-error"):
            stage[key] = st; continue
        f = g_schema(rows, bp, V)
        if f:
            stage[key] = ("rejected:schema", f); continue
        f = g_dist(rows, bp, TR, K)
        if f:
            stage[key] = ("rejected:dist", f); continue
        f = g_style(rows, bp, RL[bp["id"]], RF[bp["id"]])
        stage[key] = ("rejected:style", f) if f else ("pass2", [])
    # gate 3: novelty vs the bank (+ earlier accepted candidates)
    bank = BP.S.items(subject); pas = BP._passages(subject)
    btxt = [BP.full_stem(x, pas) for x in bank]
    todo = [k for k, v in stage.items() if isinstance(v, tuple) and v[0] == "pass2"]
    ctxt = [full_stem(r) for k in todo for r in C[k]]
    prev_acc = [k for k, v in stage.items() if v == "accepted"]
    atxt = [full_stem(r) for k in prev_acc for r in C[k]]
    if todo:
        M = E._embed_texts(subject, btxt + ctxt + atxt).astype(np.float32)
        M /= np.linalg.norm(M, axis=1, keepdims=True) + 1e-9
        B, Cm, A = M[:len(btxt)], M[len(btxt):len(btxt) + len(ctxt)], M[len(btxt) + len(ctxt):]
        sims = Cm @ B.T
        i = 0; acc_vecs = list(A)
        for k in todo:
            n = len(C[k]); s = sims[i:i + n]; cv = Cm[i:i + n]; i += n
            best = float(s.max()); j = int(s.max(axis=0).argmax())
            for r, row in zip(C[k], s):
                r["gen"]["novelty"] = {"max_sim": round(float(row.max()), 4), "nearest": bank[int(row.argmax())]["id"]}
            if best >= thr:
                stage[k] = ("rejected:novelty", [f"max sim {best:.3f} >= {thr} to {bank[j]['id']}"]); continue
            if acc_vecs:
                ss = float((cv @ np.array(acc_vecs).T).max())
                if ss >= thr:
                    stage[k] = ("rejected:novelty", [f"sim {ss:.3f} >= {thr} to an earlier accepted candidate"]); continue
            stage[k] = ("pass3", []); acc_vecs += list(cv)
    # gate 4: two solvers, cold (expensive, last)
    t4 = [k for k, v in stage.items() if isinstance(v, tuple) and v[0] == "pass3"]
    print(f"G.2 {subject}: {len(C)} candidates; gate 4 solve for {len(t4)} with {SOLVER_A} + {SOLVER_B} ({jobs} jobs)", flush=True)
    sol = {}
    with ThreadPoolExecutor(max(1, jobs)) as ex:
        for k, (f, s) in zip(t4, ex.map(lambda k: g_solve(C[k]), t4)):
            errs = [x for x in f if "gave no answer" in x]
            stage[k] = ("rejected:solve-error" if errs and len(errs) == len(f) else "rejected:solve", f) if f else ("accepted", [])
            sol[k] = s
    # write back
    for key, rows in C.items():
        v = stage[key]
        st, why = (v, rows[0]["gen"].get("why", [])) if isinstance(v, str) else v
        for r in rows:
            r["gen"]["status"] = st; r["gen"]["why"] = why[:8]
            for m, a in (sol.get(key, {}).get(r["id"]) or {}).items():
                r["gen"].setdefault("solves", {})[m] = {"answer": a.get("answer"), "error": a.get("error")}
            if st == "accepted":
                r.update(source_rank=5, answer_src="llm-checked", quality=0.8, generated_from=key[0])
                r["tags"] = sorted(set(r.get("tags", [])) - {"generated-rejected"} | {"generated"})
                r["solutions"] = r["solutions"][:1] + [{"src": "llm-checked", "model": m, "method": "cold solve",
                                                        "text": str((sol[key][r["id"]][m] or {}).get("solution") or "")[:4000]}
                                                       for m in (SOLVER_A, SOLVER_B) if key in sol]
            elif st.startswith("rejected"):
                r["tags"] = sorted(set(r.get("tags", [])) | {"generated-rejected"})
                for k_ in ("source_rank", "answer_src", "quality", "generated_from"):   # a once-accepted row is no longer served
                    r.pop(k_, None)
    by_file = defaultdict(list)
    for f in sorted(gen_dir(subject).glob("*.jsonl")):
        if f.name.startswith("ord."):
            continue
        for r in jl(f):
            by_file[f].append(r["id"])
    rows_by_id = {r["id"]: r for rows in C.values() for r in rows}
    for f, ids in by_file.items():
        f.write_text("".join(json.dumps(rows_by_id[i], ensure_ascii=False) + "\n" for i in ids), encoding="utf-8")
    return report_counts(subject, t0)


def report_counts(subject, t0=None):
    C = candidates(subject)
    st = Counter(rows[0]["gen"]["status"] for rows in C.values())
    n = len(C)
    order = ["rejected:schema", "rejected:dist", "rejected:style", "rejected:novelty", "rejected:solve", "rejected:solve-error"]
    left = n; line = []
    for g, name in zip(order[:5], ["1 schema", "2 dist", "5 style", "3 novelty", "4 solve"]):
        left -= st[g] + (st["rejected:solve-error"] if g == "rejected:solve" else 0)
        line.append(f"gate {name}: {left}/{n} pass")
    print(f"G.2 {subject}: generated {n} candidates ({sum(len(r) for r in C.values())} part rows); " + "; ".join(line))
    print(f"  accepted {st['accepted']}/{n}; rejected " + ", ".join(f"{k.split(':')[1]} {st[k]}" for k in order if st[k]) +
          (f"; pending {st['generated']}" if st["generated"] else "") + (f"; {time.time() - t0:.0f} s" if t0 else ""))
    # recheck: 0 accepted items failing a gate (re-run gates 1-2 + stored novelty on accepted rows)
    from kb import validator
    V = validator("item"); K = knowledge(subject); TR = type_ranges(subject)
    bps = {b["id"]: b for b in jl(KB / subject / "blueprints.jsonl")}
    thr = json.loads((gen_dir(subject) / "novelty.json").read_text())["threshold"]
    items = real_items(subject); pas_r = {p["id"]: p for p in jl(KB / subject / "passages.jsonl")}
    bad = 0
    for k, rows in C.items():
        if rows[0]["gen"]["status"] != "accepted":
            continue
        b = bps[k[0]]
        f = g_schema(rows, b, V) + g_dist(rows, b, TR, K) + g_style(rows, b, len(real_blind(b, items, pas_r)), has_figure(b, items))
        f += [f"{r['id']}: novelty {r['gen']['novelty']['max_sim']}" for r in rows if (r["gen"].get("novelty") or {}).get("max_sim", 1) >= thr]
        f += [f"{r['id']}: solve missing" for r in rows if len([1 for a in (r["gen"].get("solves") or {}).values() if a.get("answer")]) < 2]
        f += [f"{r['id']}: source_rank/generated_from" for r in rows if r.get("source_rank") != 5 or r.get("generated_from") != k[0]]
        if f:
            bad += 1; print("  ACCEPTED BUT FAILS", k, f[:3])
    print(f"  accepted items failing a gate: {bad}")
    return 1 if bad else 0


# ---- G.3 samples page ----------------------------------------------------------------------------------------------------
def report(subject, n_acc=20, n_rej=10, seed=13):
    import html
    import random
    C = candidates(subject); rnd = random.Random(seed)
    acc = [k for k, r in C.items() if r[0]["gen"]["status"] == "accepted"]
    rej = [k for k, r in C.items() if r[0]["gen"]["status"].startswith("rejected")]
    rnd.shuffle(acc); rnd.shuffle(rej)
    bps = {b["id"]: b for b in jl(KB / subject / "blueprints.jsonl")}
    items = real_items(subject)

    T = json.loads((ROOT / "data" / "gen-samples.zh.json").read_text(encoding="utf-8"))   # user-facing strings live in data/

    def esc(s):
        """escape, but keep the <table>/<tr>/<td>/<br> markup the setter writes for data tables (as bank items do)"""
        s = html.escape(s or "")
        return re.sub(r"&lt;(/?(?:table|tr|td|th|thead|tbody|br)\b[^&]*)&gt;", r"<\1>", s)

    def card(k, ok):
        rows = C[k]; bp = bps[k[0]]; g = rows[0]["gen"]
        h = f'<div class="c {"ok" if ok else "no"}"><div class="h">{html.escape(rows[0]["id"].rsplit(".", 1)[0] if len(rows) > 1 else rows[0]["id"])}' \
            f' · {T["accepted"] if ok else T["rejected"] + html.escape(g["status"].split(":")[1])} · {T["blueprint"]} {html.escape(bp["id"])}' \
            f'{T["lp"]}{bp["type"]}{T["sep"]}{bp["score"]} {T["points"]}{T["sep"]}{bp["steps"]} {T["steps"]}{T["rp"]}</div>'
        if not ok:
            h += '<div class="why">' + html.escape("; ".join(g.get("why") or [])[:400]) + "</div>"
        if g.get("shared_stem"):
            h += f'<p>{esc(g["shared_stem"])}</p>'
        for r in rows:
            num = T["lp"] + str(r["gen"]["part"]) + T["rp"] if len(rows) > 1 and not re.match(r"\s*[（(]\s*\d", r["stem"]) else ""
            h += f'<p>{num}{esc(r["stem"])}</p>'
            if r["choices"]:
                h += "<p>" + "　".join(esc(c) for c in r["choices"]) + "</p>"
            h += f'<p class="a">{T["answer"]}{html.escape(r["answer"])}{T["sp"]}{T["lp"]}{r["score"]} {T["points"]}{T["rp"]}</p>'
            h += f'<details><summary>{T["solution"]}</summary><pre>{html.escape(r["solutions"][0]["text"])}</pre><pre>' + \
                 html.escape(json.dumps(r["gen"]["rubric"], ensure_ascii=False)) + "</pre></details>"
        real = " ".join((items.get(i, {}).get("stem") or "")[:200] for i in bp["from"][:1])
        h += f'<details><summary>{T["real"]}</summary><p>{html.escape(real)}</p></details></div>'
        return h

    body = "".join(card(k, True) for k in acc[:n_acc]) + "".join(card(k, False) for k in rej[:n_rej])
    st = Counter(r[0]["gen"]["status"] for r in C.values())
    out = ROOT / "lab" / "kb"; out.mkdir(parents=True, exist_ok=True)
    (out / f"gen-samples-{subject}.html").write_text(f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{T["title"].format(subject=subject)}</title>
<script>window.MathJax={{tex:{{inlineMath:[['$','$'],['\\\\(','\\\\)']]}}}};</script>
<script src="../vendor/mathjax@3.2.2/tex-svg.js" async></script>
<style>body{{font:15px/1.6 system-ui,sans-serif;max-width:860px;margin:auto;padding:10px}}.c{{border:1px solid #ccc;border-radius:8px;padding:8px 12px;margin:10px 0}}
.ok{{border-left:5px solid #2a2}}.no{{border-left:5px solid #c33}}.h{{font-size:13px;color:#555}}.why{{font-size:13px;color:#c33}}.a{{color:#036}}pre{{white-space:pre-wrap;font-size:13px}}table{{border-collapse:collapse;margin:4px 0}}td,th{{border:1px solid #999;padding:2px 6px}}</style></head><body>
<h1 style="font-size:19px">{T["h1"].format(na=min(n_acc, len(acc)), nr=min(n_rej, len(rej)))}</h1>
<p style="color:#555">{T["intro"].format(n=len(C), acc=st['accepted'])}</p>
{body}</body></html>""", encoding="utf-8")
    print(f"G.3 {subject}: lab/kb/gen-samples-{subject}.html ({min(n_acc, len(acc))} accepted + {min(n_rej, len(rej))} rejected)")
    return 0

BLIND_PROMPT = """You are an experienced setter of the Beijing gaokao ({zh}) examination.  Below are {n} exam questions,
numbered.  Some are REAL questions taken from past Beijing gaokao papers; the others were WRITTEN BY A LANGUAGE MODEL to
imitate them.  The mix is not necessarily half and half.  For each question decide which it is.
Look at wording, conventions of the Beijing paper, how numbers and conditions are chosen, the naturalness of the
context, typesetting habits, and anything that gives a model-written question away.  You cannot see figures.

{qs}

Reply with JSON only: {{"answers": [{{"n": 1, "guess": "real" | "generated", "confidence": 0.5-1.0, "reason":
"<one short sentence>"}}, ... one entry for every question ...]}}"""


def blind_text(rows, items=None, pas=None):
    """the question as a reader sees it: shared stem + parts (numbered) + choices; no ids, no metadata"""
    if items is not None:   # real question: rows are item ids of one bjgk question
        parts = [items[i] for i in rows if i in items]
        p = (pas or {}).get(parts[0].get("passage") or "", {})
        pre = (p.get("text") or "") if p else ""
    else:
        parts = rows; pre = rows[0]["gen"].get("shared_stem") or ""
    s = (pre + "\n") if pre else ""
    for k, it in enumerate(parts, 1):
        st = (it.get("stem") or "").strip()
        if len(parts) > 1 and not re.match(r"\s*[(\uff08]\s*\d", st):
            st = f"({k}) " + st
        s += st + "\n"
        if it.get("choices"):
            s += "\n".join(it["choices"]) + "\n"
    return s.strip()


def blind(subject, n=40, seed=13, judge=None, batch=10):
    """J.1: n/2 accepted generated + n/2 held-out real (bjgk) questions, type-stratified the same way, shuffled; a judge
    model that is NOT the setter guesses real vs generated.  Real questions are held out = their blueprint produced none
    of the sampled generated items.  Batches of `batch` questions per call (the judge sees a mix, as a reader would);
    -> generated/blind.json (sample, guesses, accuracy, confusion) and J.2 lab/kb/gen-blind-<subject>.html"""
    import random
    judge = judge or os.environ.get("KB_BLIND_JUDGE", "gpt-6.1-sol")
    assert judge != SETTER, "the judge must not be the setter"
    rnd = random.Random(seed)
    C = candidates(subject); bps = {b["id"]: b for b in jl(KB / subject / "blueprints.jsonl")}
    items = real_items(subject); pas = {p["id"]: p for p in jl(KB / subject / "passages.jsonl")}
    acc = sorted(k for k, r in C.items() if r[0]["gen"]["status"] == "accepted")
    half = n // 2
    # type mix of the sample = the real paper's mix (blueprint types), so type alone gives nothing away
    tcount = Counter(b["type"] for b in bps.values()); tot = sum(tcount.values())
    quota = {t: round(half * c / tot) for t, c in tcount.items()}
    while sum(quota.values()) != half:
        t = max(tcount, key=lambda t: half * tcount[t] / tot - quota[t]) if sum(quota.values()) < half else max(quota, key=quota.get)
        quota[t] += 1 if sum(quota.values()) < half else -1
    gen_pick, used_bp = [], set()
    for t, q in sorted(quota.items()):
        pool = [k for k in acc if bps[k[0]]["type"] == t and k[0] not in used_bp]
        rnd.shuffle(pool)
        for k in pool:
            if len([x for x in gen_pick if bps[x[0]]["type"] == t]) >= q:
                break
            if k[0] in used_bp:
                continue
            gen_pick.append(k); used_bp.add(k[0])
    real_pick = []
    for t, q in sorted(quota.items()):
        pool = [b for b in bps.values() if b["type"] == t and b["id"] not in used_bp]
        rnd.shuffle(pool); real_pick += pool[:q]
    sample = [{"truth": "generated", "key": list(k), "id": C[k][0]["id"].rsplit(".", 1)[0] if len(C[k]) > 1 else C[k][0]["id"],
               "type": bps[k[0]]["type"], "text": blind_text(C[k])} for k in gen_pick] + \
             [{"truth": "real", "key": [b["id"]], "id": b["id"], "type": b["type"], "text": blind_text(b["from"], items, pas)}
              for b in real_pick]
    rnd.shuffle(sample)
    for i, x in enumerate(sample, 1):
        x["n"] = i
    t0 = time.time()

    def ask(chunk):
        qs = "\n\n".join(f"Question {x['n']}:\n{x['text']}" for x in chunk)
        a = kv.chat(judge, BLIND_PROMPT.format(zh=ZH[subject], n=len(chunk), qs=qs), timeout=900, tries=4)
        got = {}
        for r in (a.get("answers") or []) if isinstance(a, dict) else []:
            try:
                got[int(r.get("n"))] = r
            except (TypeError, ValueError):
                pass
        return got, (a.get("error") if isinstance(a, dict) else None)

    chunks = [sample[i:i + batch] for i in range(0, len(sample), batch)]
    with ThreadPoolExecutor(len(chunks)) as ex:
        res = list(ex.map(ask, chunks))
    miss = []
    for got, err in res:
        for x in sample:
            if x["n"] in got:
                g = got[x["n"]]; x["guess"] = str(g.get("guess", "")).strip().lower(); x["confidence"] = g.get("confidence")
                x["reason"] = str(g.get("reason") or "")[:300]
    for x in sample:
        if x.get("guess") not in ("real", "generated"):
            miss.append(x["n"]); x["guess"] = None
    scored = [x for x in sample if x["guess"]]
    acc_ = sum(x["guess"] == x["truth"] for x in scored) / max(1, len(scored))
    conf = Counter((x["truth"], x["guess"]) for x in scored)
    by_t = {t: round(sum(x["guess"] == x["truth"] for x in scored if x["type"] == t) / max(1, sum(1 for x in scored if x["type"] == t)), 3)
            for t in quota}
    out = {"subject": subject, "n": len(sample), "judge": judge, "setter": SETTER, "batch": batch, "seed": seed,
           "accuracy": round(acc_, 4), "scored": len(scored), "unanswered": miss, "pass": acc_ <= 0.60 and not miss,
           "rule": "PASS when judge accuracy <= 60 % (chance + 10 points)", "type_quota": quota, "accuracy_by_type": by_t,
           "confusion": {f"{a}->{b}": c for (a, b), c in sorted(conf.items())}, "wall_s": round(time.time() - t0, 1),
           "sample": sample}
    (gen_dir(subject) / "blind.json").write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    blind_sheet(subject, sample)
    print(f"J.1 {subject}: {len(sample)} questions ({sum(x['truth'] == 'generated' for x in sample)} generated + "
          f"{sum(x['truth'] == 'real' for x in sample)} held-out real, types {quota} each), judge {judge}, "
          f"batches of {batch}, {out['wall_s']} s")
    print(f"  accuracy {acc_:.1%} ({sum(x['guess'] == x['truth'] for x in scored)}/{len(scored)}){' unanswered ' + str(miss) if miss else ''}"
          f"  by type {by_t}")
    print("  confusion (truth -> guess):")
    for a in ("real", "generated"):
        print(f"    {a:<10} -> real {conf[(a, 'real')]:>3}   generated {conf[(a, 'generated')]:>3}")
    print(f"  {'PASS' if out['pass'] else 'FAIL'} (<= 60 %) -> generated/blind.json, lab/kb/gen-blind-{subject}.html")
    return 0 if out["pass"] else 1


def blind_sheet(subject, sample):
    """J.2: the same questions as a human sheet; the answer key is embedded but shown only after submit"""
    import html
    T = json.loads((ROOT / "data" / "gen-blind.zh.json").read_text(encoding="utf-8"))   # user-facing strings live in data/

    def esc(s):
        s = html.escape(s or "")
        s = re.sub(r"&lt;(/?(?:table|tr|td|th|thead|tbody|br)\b[^&]*)&gt;", r"<\1>", s)
        return s.replace("\n", "<br>")
    cards = "".join(f'<div class="c" id="q{x["n"]}"><div class="h">{x["n"]}.</div><div class="t">{esc(x["text"])}</div>'
                    f'<div class="b"><label><input type="radio" name="g{x["n"]}" value="real"> {T["real"]}</label>'
                    f'<label><input type="radio" name="g{x["n"]}" value="generated"> {T["generated"]}</label>'
                    f'<span class="k"></span></div></div>' for x in sample)
    key = json.dumps({str(x["n"]): x["truth"] for x in sample})
    out = ROOT / "lab" / "kb"; out.mkdir(parents=True, exist_ok=True)
    (out / f"gen-blind-{subject}.html").write_text(f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{T["title"]}</title>
<meta property="og:title" content="{T["title"]}"><meta property="og:description" content="{T["og"]}">
<script>window.MathJax={{tex:{{inlineMath:[['$','$'],['\\\\(','\\\\)']]}}}};</script>
<script src="../vendor/mathjax@3.2.2/tex-svg.js" async></script>
<style>body{{font:15px/1.6 system-ui,sans-serif;max-width:860px;margin:auto;padding:10px}}.c{{border:1px solid #ccc;border-radius:8px;padding:8px 12px;margin:10px 0}}
.h{{font-weight:600;color:#555}}.b{{margin-top:6px;display:flex;gap:18px;flex-wrap:wrap;align-items:center}}.b label{{padding:6px 2px}}
.b input{{width:20px;height:20px;vertical-align:middle}}.ok{{border-left:5px solid #2a2}}.no{{border-left:5px solid #c33}}.k{{font-size:13px;color:#555}}
button{{font-size:17px;padding:10px 22px;margin:10px 0}}#res{{font-weight:600;font-size:17px}}table{{border-collapse:collapse;margin:4px 0}}td,th{{border:1px solid #999;padding:2px 6px}}
mjx-container{{max-width:100%;overflow-x:auto;overflow-y:hidden}}</style></head><body>
<h1 style="font-size:19px">{T["h1"].format(n=len(sample))}</h1><p style="color:#555">{T["intro"]}</p>
{cards}
<button id="go">{T["submit"]}</button><div id="res"></div>
<script>const KEY={key};
document.getElementById('go').onclick=()=>{{let ok=0,n=0,un=0;for(const k in KEY){{const v=(document.querySelector('input[name=g'+k+']:checked')||{{}}).value;
const c=document.getElementById('q'+k);const s=c.querySelector('.k');s.textContent=KEY[k]==='real'?{json.dumps(T["is_real"])}:{json.dumps(T["is_gen"])};
if(!v){{un++;continue}}n++;if(v===KEY[k]){{ok++;c.classList.add('ok')}}else c.classList.add('no')}}
document.getElementById('res').textContent={json.dumps(T["result"])}.replace('{{ok}}',ok).replace('{{n}}',n).replace('{{pct}}',n?Math.round(100*ok/n):0).replace('{{un}}',un);}};
</script></body></html>""", encoding="utf-8")


if __name__ == "__main__":
    a = sys.argv[1:]
    if a and a[0] == "style":
        sys.exit(style_calibrate(a[1]) and 0)
    if a and a[0] in ("verify", "report", "blind"):
        ap = argparse.ArgumentParser(); ap.add_argument("cmd"); ap.add_argument("subject"); ap.add_argument("--jobs", type=int, default=6)
        ap.add_argument("--n", type=int, default=40); ap.add_argument("--seed", type=int, default=13); ap.add_argument("--judge")
        ap.add_argument("--batch", type=int, default=10)
        x = ap.parse_args()
        sys.exit(verify(x.subject, x.jobs) if x.cmd == "verify" else report(x.subject) if x.cmd == "report"
                 else blind(x.subject, x.n, x.seed, x.judge, x.batch))
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("subject"); ap.add_argument("--per", type=int, default=3); ap.add_argument("--limit", type=int)
    ap.add_argument("--dry-run", action="store_true"); ap.add_argument("--jobs", type=int, default=6)
    ap.add_argument("--only", help="comma list of blueprint ids")
    x = ap.parse_args()
    sys.exit(generate(x.subject, x.per, x.limit, x.dry_run, x.jobs, x.only.split(",") if x.only else None))

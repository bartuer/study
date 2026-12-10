#!/usr/bin/env python3
"""kb_verify -- Phase E of plans 06-11: cross-verified answers, knowledge tags, dedup, quality.

    python3 bin/kb_verify.py solve   <subject> [--sources a,b] [--limit N]   # E.1 two independent AI solutions
    python3 bin/kb_verify.py tag     <subject> [--recheck 30]                # E.2 knowledge ids + 2nd-model re-tag
    python3 bin/kb_verify.py dedup   <subject>                               # E.3 same_as by normalised stem
    python3 bin/kb_verify.py quality <subject>                               # E.4 quality per item
    python3 bin/kb_verify.py all     <subject>

E.1 (owner 2026-11-30T16:14Z, R.1): each item is solved by TWO DIFFERENT models, independently (neither sees the key
nor the other answer), prompted for different methods (A: direct reasoning from principles; B: elimination /
counter-example / step-by-step derivation).  A third model JUDGES whether two final answers are equivalent (open
answers are text: "agree" is semantic, not string equality).  Rules:
  official key + >= 1 agreeing AI         -> verified (answer_src official, both AI solutions kept when they agree)
  official key, no AI agrees              -> needs_review, with every answer listed in review[]
  no key, the 2 AI answers agree (+check) -> answer := the AI answer, answer_src llm-checked, verified
  no key, they disagree                   -> answer stays "pending"-free: the A answer is kept but needs_review
Subject check: biology genetics ratios are re-derived by enumeration (Punnett, check_ratio below) when the item states
the parents; chemtry equations in the answer are balance-checked (atoms + charge per side, check_eq; only reactions
that parse are judged); the check result is recorded.  verify: {"status": verified|disagree|official-only, "agree": n, "models":
[...], "check": ...}.  An item whose shown answer is not verified carries needs_review (kb.py check --answers).
E.2: one model tags 1-3 leaf ids of kb/<subject>/knowledge.jsonl per item (the prompt carries the tree); a random
--recheck items are tagged again by a different model; agreement = Jaccard >= 0.5 (and exact rate) -> tag_check.json.
E.3: stems folded (punctuation, spaces, digits kept) -> sha1; a group points at its best source_rank member (same_as).
E.4: quality = 0.35 answer verified (0.2 official-only) + 0.2 OCR (fidelity >= .9, not needs_review) + 0.15 tags agreed
(tagger + rechecker, or a confident single tag) + 0.15 source_rank (1 -> 0.15 .. 6 -> 0.025) + 0.15 figure present when
the stem refers to one (else 0.15).  needs_review caps quality at 0.6.
Models: fleet lserver (OpenAI-compatible :11434); Token Plan qwen4-max quota is exhausted until 12-29 (measured).
"""
import argparse
import hashlib
import json
import os
import random
import re
import sys
import time
import urllib.error
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from fractions import Fraction
from itertools import product
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KB = ROOT / "kb"
LSERVER = os.environ.get("KB_LSERVER", "http://127.0.0.1:11434/v1/chat/completions")
# Owner 12-10 19:14Z / 19:18Z (translated): "when an answer is uncertain the rule is the strongest model plus another
# one; there is no GPT-6.1 + Sonnet 5.5 combination, the default pair is opus-5-5 and neon" -- the fix.archive/47 pair
# (95.6-99.7 % on keyed Beijing gaokao items).  The key judge is opus too; JUDGE2 must differ from both solvers (it
# re-judges A-vs-B disagreements), so it stays gpt-6.1-sol.  Every value is still overridable by its KB_* variable.
SOLVER_A = os.environ.get("KB_SOLVER_A", "claude-opus-5-5")
SOLVER_B = os.environ.get("KB_SOLVER_B", "gemini-4-neon")
JUDGE = os.environ.get("KB_JUDGE", "claude-opus-5-5")
JUDGE2 = os.environ.get("KB_JUDGE2", "gpt-6.1-sol")
TAGGER = os.environ.get("KB_TAGGER", "gpt-6.1-sol")
RETAGGER = os.environ.get("KB_RETAGGER", "claude-sonnet-5-5")
WORKERS = int(os.environ.get("KB_WORKERS", "12"))
SUBJECT_ZH = {"math": "数学", "physics": "物理", "chemtry": "化学", "biology": "生物", "chinese": "语文", "english": "英语"}


def first_json(txt):
    """the first {...} in txt that decodes as a JSON object.  MEASURED 12-03 (math xc-em-2019-li q13, u20.3): a greedy
    \\{.*\\} grabbed from a LaTeX '$\\{a_n\\}$' in the prose before the JSON -> 'Expecting property name', on every retry."""
    dec = json.JSONDecoder()
    for m in re.finditer(r"\{", txt):
        try:
            v, _ = dec.raw_decode(txt, m.start())
        except ValueError:
            continue
        if isinstance(v, dict):
            return v
    raise ValueError("no JSON object in reply: " + txt[:120])


def chat(model, content, js=True, timeout=600, tries=int(os.environ.get("KB_TRIES", "5"))):
    body = {"model": model, "messages": [{"role": "user", "content": content}]}
    if js and model.startswith("gpt"):   # MEASURED: claude rejects json_object (wants json_schema); the regex parse covers it
        body["response_format"] = {"type": "json_object"}
    err = None
    for i in range(tries):
        try:
            rq = urllib.request.Request(LSERVER, json.dumps(body).encode(), {"Content-Type": "application/json",
                                                                             "Authorization": "Bearer x"})
            with urllib.request.urlopen(rq, timeout=timeout) as r:
                txt = json.loads(r.read())["choices"][0]["message"]["content"]
            return first_json(txt) if js else txt
        except urllib.error.HTTPError as e:   # MEASURED 12-02: lserver 429 {"retry_after_s": 25, "scope": "workspace"}
            err = e
            try:
                wait = float(json.loads(e.read() or b"{}").get("error", {}).get("retry_after_s") or 0)
            except Exception:  # noqa: BLE001
                wait = 0
            time.sleep(max(wait, 5 * (i + 1)) + random.uniform(0, 5))
        except Exception as e:  # noqa: BLE001 -- transport, bad JSON: back off and retry
            err = e
            time.sleep(5 * (i + 1))
    return {"error": str(err)[:200]}


def load(subject):
    files = sorted((KB / subject / "items").glob("*.jsonl"))
    return {f.stem: [json.loads(l) for l in f.read_text().splitlines() if l.strip()] for f in files}


def save(subject, by_src):
    for src, rows in by_src.items():
        (KB / subject / "items" / f"{src}.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows),
                                                             encoding="utf-8")


def passages(subject):
    f = KB / subject / "passages.jsonl"
    return {json.loads(l)["id"]: json.loads(l) for l in f.read_text().splitlines() if l.strip()} if f.exists() else {}


def figure_parts(subject, it, pas, cap=6):
    """the item's (and its shared stem's) figure crops as OpenAI image parts; also images referenced inline"""
    import base64
    paths = list(it.get("figures") or []) + list(it.get("page_images") or [])
    for t in ((pas.get(it.get("passage") or "", {}) or {}).get("text", ""), it.get("stem") or ""):
        paths += re.findall(r"!\[[^\]]*\]\(([^)]+)\)", t)
    out, seen = [], set()
    for p in paths:
        cand = [KB / subject / p] + list((KB / subject / "ocr" / it["source"]).rglob(Path(p).name))
        f = next((c for c in cand if c.is_file()), None)
        if f and f not in seen and len(out) < cap:
            seen.add(f)
            if f.read_bytes()[:40].startswith(b"version https://git-lfs"):   # MEASURED 12-02: an un-pulled LFS pointer -> 502/429 stalls
                sys.exit(f"figure {f} is an LFS pointer: run  git -C kb lfs pull --include='{subject}/**'")
            mime = "image/png" if f.suffix.lower() == ".png" else "image/jpeg"
            out.append({"type": "image_url", "image_url": {"url": f"data:{mime};base64," + base64.b64encode(f.read_bytes()).decode()}})
    return out


def item_text(it, pas):
    p = pas.get(it.get("passage") or "", {})
    s = ""
    if p:
        s += "【材料 / shared stem】\n" + p.get("text", "")[:6000] + "\n\n"
    s += "【题目 / question】\n" + (it.get("stem") or "")
    if it.get("choices"):
        s += "\n" + "\n".join(it["choices"])
    if it.get("page_text"):
        s += "\n\n【source page text (the question's page and the next; the reading text / sentences it refers to)】\n" + it["page_text"]
    return s


METHOD = {"A": "Solve it directly from the underlying principles, reasoning forwards step by step.",
          "B": "Solve it by a different route: for a choice question test every option and eliminate the wrong ones "
               "(give the reason for each); otherwise work backwards from what is asked / check each condition in turn."}

SOLVE_PROMPT = """You are an expert Beijing high-school {zh} ({subject}) teacher.  Solve this gaokao / textbook
question.  {method}  If the question refers to a figure you cannot see, use the text; if it cannot be answered without
the figure, say so in "note".  Figures (when the question has them) are attached as images.  Return JSON {{"answer": "<final answer only: the option letter(s) for a choice question;
for a fill-in / short-answer question the expected answer text in the language of the question, one answer per blank
separated by a full-width semicolon>", "solution": "<your full worked solution, in the question's language>", "method": "<3-6 words>",
"confidence": <0..1>, "note": "..."}}
=== QUESTION ===
{q}
"""

JUDGE_PROMPT = """Final answers were given to the same {subject} question.  Grade each candidate against the
reference as a gaokao marker would: "full" = same option letters, or for a text answer the same meaning and every key
point of the reference (wording may differ, extra correct detail is fine); "partial" = consistent with the reference
and hits its main point but misses a secondary point; "wrong" = contradicts the reference or misses its main point.
Return JSON {{"grade": ["full"|"partial"|"wrong", ...]}} in candidate order.
=== QUESTION ===
{q}
=== REFERENCE ===
{ref}
=== CANDIDATES ===
{cands}
"""


def norm_choice(a):
    s = re.sub(r"[^A-G]", "", (a or "").upper())
    return "".join(sorted(set(s)))


def same(it, a, b, pas):
    """-> bool: answer a equivalent to b"""
    if not a or not b:
        return False
    if it.get("type") == "choice":
        na, nb = norm_choice(a), norm_choice(b)
        if na and nb:
            return na == nb
    fa = re.sub(r"\s+", "", a); fb = re.sub(r"\s+", "", b)
    if fa == fb:
        return True
    r = chat(JUDGE, JUDGE_PROMPT.format(subject=it["id"].split(".")[0], q=item_text(it, pas)[:6000], ref=b,
                                        cands=json.dumps([a], ensure_ascii=False)))
    g = (r.get("grade") or ["wrong"])[0]
    return g in ("full", "partial") if it.get("type") != "choice" else g == "full"


# ---- biology: genetics ratio re-check by enumeration -------------------------------------------------------------------
def cross(p1, p2):
    """'AaBb' x 'Aabb' -> phenotype ratio over dominant/recessive per gene, by enumerating gametes (Punnett)"""
    genes = [(p1[i:i + 2], p2[i:i + 2]) for i in range(0, len(p1), 2)]
    gam = lambda g: [list(x) for x in product(*[[g[i], g[i + 1]] for i in range(0, len(g), 2)])]
    counts = {}
    for g1 in gam(p1):
        for g2 in gam(p2):
            ph = "".join(("D" if (a.isupper() or b.isupper()) else "r") for a, b in zip(g1, g2))
            counts[ph] = counts.get(ph, 0) + 1
    tot = sum(counts.values())
    return {k: Fraction(v, tot) for k, v in sorted(counts.items(), key=lambda kv: -kv[1])}


def to_sym(t):
    """a short final LaTeX/plain answer -> sympy expr, else None (only plain numbers / expressions, never prose)"""
    import sympy
    t = re.sub(r"^\$+|\$+$|[。.，,]$", "", (t or "").strip()).strip("$ ")
    t = re.sub(r"^[a-zA-Z]\w*\s*=\s*", "", t)   # "x = 3" -> "3"
    if not t or len(t) > 40 or re.search(r"[\u4e00-\u9fff；;，,]", t):
        return None
    for a, b in ((r"\\[dt]?frac\{([^{}]*)\}\{([^{}]*)\}", r"((\1)/(\2))"), (r"\\sqrt\{([^{}]*)\}", r"sqrt(\1)"),
                 (r"\\pi", "pi"), (r"\\left|\\right", ""), (r"\\cdot|\\times", "*"), (r"\^", "**"), (r"\{", "("), (r"\}", ")")):
        t = re.sub(a, b, t)
    try:
        return sympy.sympify(t, rational=True)
    except Exception:  # noqa: BLE001
        return None


def check_sym(a, b):
    """math E.1: two AI final answers that both parse -> sympy decides equality (None when either is not a plain expr)"""
    import sympy
    x, y = to_sym(a), to_sym(b)
    if x is None or y is None:
        return None
    try:
        ok = sympy.simplify(x - y) == 0
    except Exception:  # noqa: BLE001
        return None
    return {"sympy": [str(x), str(y)], "answer_matches": bool(ok)}


# ---- chemtry: equation balance check (atoms + charge per side) --------------------------------------------------------
ELEMENTS = set("""H He Li Be B C N O F Ne Na Mg Al Si P S Cl Ar K Ca Sc Ti V Cr Mn Fe Co Ni Cu Zn Ga Ge As Se Br Kr Rb Sr Y Zr
Nb Mo Tc Ru Rh Pd Ag Cd In Sn Sb Te I Xe Cs Ba La Ce Pr Nd Pm Sm Eu Gd Tb Dy Ho Er Tm Yb Lu Hf Ta W Re Os Ir Pt Au Hg Tl Pb
Bi Po At Rn Fr Ra Ac Th Pa U Np Pu""".split())
SUPMAP = str.maketrans("⁺⁻¹²³⁴⁵⁶⁷⁸⁹⁰", "+-1234567890")
SUBMAP = str.maketrans("₀₁₂₃₄₅₆₇₈₉", "0123456789")


def _clean(s):
    s = re.sub(r"\\(?:xrightarrow|xlongequal|overset|underset|stackrel)\s*(\[[^\]]*\])?\s*\{[^{}]*\}", " = ", s)
    s = re.sub(r"\{\s*=+\s*\}|\{\s*\\rightleftharpoons\s*\}", " = ", s)
    for a in ("\\rightleftharpoons", "\\longrightarrow", "\\rightarrow", "\\to", "⇌", "→", "⟶", "═"):
        s = s.replace(a, "=")
    s = re.sub(r"\\(?:mathrm|text|rm|ce)\s*", "", s)
    for a, b in (("\\cdot", "·"), ("\\bullet", "·"), ("•", "·"), ("\\,", ""), ("\\ ", ""), ("\\uparrow", ""),
                 ("\\downarrow", ""), ("↑", ""), ("↓", ""), ("$", ""), ("_", "")):
        s = s.replace(a, b)
    s = re.sub(r"[（(]\s*(?:[\u4e00-\u9fff]+|s|l|g|aq)\s*[）)]", "", s)
    s = re.sub(r"[⁺⁻¹²³⁴⁵⁶⁷⁸⁹⁰]+", lambda m: "^{" + m.group(0).translate(SUPMAP) + "}", s)   # explicit charge
    s = s.translate(SUBMAP)
    s = re.sub(r"\^\{?([0-9]*[+-])\}?", r"^\1", s)   # ^{2+} -> ^2+
    return s.replace("{", "").replace("}", "")


def _atoms(s):
    stack = [Counter()]
    i = 0
    while i < len(s):
        c = s[i]
        if c in "([":
            stack.append(Counter()); i += 1
        elif c in ")]":
            i += 1
            m = re.match(r"\d*", s[i:]); n = int(m.group(0) or 1); i += len(m.group(0))
            top = stack.pop()
            if not stack:
                return None
            for a, v in top.items():
                stack[-1][a] += v * n
        elif c.isupper():
            m = re.match(r"([A-Z][a-z]?)(\d*)", s[i:])
            if not m or m.group(1) not in ELEMENTS:
                return None
            stack[-1][m.group(1)] += int(m.group(2) or 1); i += len(m.group(0))
        else:
            return None
    return stack[0] if len(stack) == 1 else None


def _body(body):
    cnt = Counter()
    for part in re.split(r"·|\.(?!\d)", body):
        pm = re.match(r"(\d+(?:\.\d+)?)?(.*)", part)
        c = _atoms(pm.group(2))
        if not c:
            return None
        for a, v in c.items():
            cnt[a] += v * Fraction(pm.group(1) or 1)
    return cnt


def _species(f):
    """-> list of (atoms, charge) readings; ascii 'Fe2+' / 'NO3-' is ambiguous (charge digits vs subscript): both"""
    m = re.fullmatch(r"(\d*)(.+)", f)
    coef, rest = int(m.group(1) or 1), m.group(2)
    if rest in ("e^-", "e-", "e"):
        return [(Counter(), -coef)]
    out = []
    mc = re.fullmatch(r"(.+?)\^(\d*)([+-])", rest)
    if mc:
        reads = [(mc.group(1), int(mc.group(2) or 1) * (1 if mc.group(3) == "+" else -1))]
    else:
        reads = [(rest, 0)]
        ma = re.fullmatch(r"(.+?)([+-])", rest)
        if ma:
            reads = [(ma.group(1), 1 if ma.group(2) == "+" else -1)]
            md = re.fullmatch(r"(.+?[A-Za-z)\]])(\d+)([+-])", rest)
            if md:
                reads.append((md.group(1), int(md.group(2)) * (1 if md.group(3) == "+" else -1)))
    for body, ch in reads:
        c = _body(body)
        if c:
            out.append((Counter({a: v * coef for a, v in c.items()}), ch * coef))
    return out


def _side(s):
    parts = [p.replace(" ", "") for p in re.split(r"\s+\+\s+|(?<=[A-Za-z0-9)\]])\+(?=\d*[A-Z(\[])", s.strip())]
    if not all(parts):
        return None, 0
    reads = [_species(p) for p in parts]
    return (None, 0) if not all(reads) else (reads, len(parts))


def check_eq(ans):
    """chemistry equations in an answer: atoms + charge per side (only reactions that parse: real element symbols,
    >= 2 species on some side -- an organic C=C structure or a 'NH3 = NO' scheme is not judged)"""
    s = _clean(ans or "")
    out = []
    for seg in re.split(r"[；;，,。\n]|（|）|\(\d\)|①|②|③|④|⑤|⑥", s):
        if seg.count("=") != 1 or not re.search(r"[A-Z]", seg):
            continue
        L, R = seg.split("=")
        (a, na), (b, nb) = _side(L), _side(R)
        if a is None or b is None or max(na, nb) < 2:
            continue
        ok = False
        for ra in product(*a):
            for rb in product(*b):
                ta, tb = sum((x[0] for x in ra), Counter()), sum((x[0] for x in rb), Counter())
                if +ta == +tb and sum(x[1] for x in ra) == sum(x[1] for x in rb):
                    ok = True; break
            if ok:
                break
        out.append({"eq": seg.strip()[:120], "ok": ok})
    if not out:
        return None
    return {"equations": len(out), "unbalanced": [o["eq"] for o in out if not o["ok"]], "answer_matches": all(o["ok"] for o in out)}


def check_ratio(it, ans):
    """when the stem names a cross like AaBb×Aabb and the answer is a ratio / fraction, recompute it"""
    s = (it.get("stem") or "")
    m = re.search(r"\b((?:[A-Z][a-z]|[A-Z]{2}|[a-z]{2}){1,3})\s*[×xX]\s*((?:[A-Z][a-z]|[A-Z]{2}|[a-z]{2}){1,3})\b", s)
    if not m or len(m.group(1)) != len(m.group(2)) or not ans:
        return None
    try:
        ratio = cross(m.group(1), m.group(2))
    except Exception:  # noqa: BLE001
        return None
    vals = sorted(ratio.values(), reverse=True)
    lcm = 1
    for v in vals:
        lcm = lcm * v.denominator // __import__("math").gcd(lcm, v.denominator)
    ints = [int(v * lcm) for v in vals]
    g = __import__("math").gcd(*ints) if len(ints) > 1 else ints[0]
    ratio_txt = ":".join(str(x // g) for x in ints)
    fr = {str(v) for v in vals}
    a = ans.replace("∶", ":").replace("：", ":").replace(" ", "")
    hit = ratio_txt in a or any(f in a for f in fr)
    return {"cross": f"{m.group(1)}x{m.group(2)}", "enumerated": ratio_txt, "fractions": sorted(fr), "answer_matches": hit}


# ---- E.1 ----------------------------------------------------------------------------------------------------------------
def solve(subject, sources=None, limit=None):
    by = {src: rows for src, rows in load(subject).items() if not sources or src in sources}   # shards (--sources) save only their files
    pas = passages(subject)
    zh = SUBJECT_ZH[subject]
    todo = [it for src, rows in by.items() if not sources or src in sources for it in rows
            if (it.get("verify") or {}).get("status") not in ("verified", "disagree", "official-only", "unanswerable")]
    if limit:
        todo = todo[:limit]
    print(f"E.1 {subject}: {len(todo)} items to solve with {SOLVER_A} + {SOLVER_B}, judge {JUDGE}")

    def one(it):
        q = item_text(it, pas)
        figs = figure_parts(subject, it, pas)
        msg = lambda m: figs + [{"type": "text", "text": SOLVE_PROMPT.format(zh=zh, subject=subject, method=METHOD[m], q=q)}] if figs else \
            SOLVE_PROMPT.format(zh=zh, subject=subject, method=METHOD[m], q=q)
        a = chat(SOLVER_A, msg("A"))
        b = chat(SOLVER_B, msg("B"))
        sols = [(SOLVER_A, a), (SOLVER_B, b)]
        if a.get("error") or b.get("error"):
            return it, sols, None, [False, False], "error", None
        official = it.get("answer") if it.get("answer") not in (None, "", "pending") and it.get("answer_src") in ("official", "book") else None
        agree = []
        if official:
            for m, s in sols:
                agree.append(bool(s.get("answer")) and same(it, s["answer"], official, pas))
            ok = any(agree)
            status = "verified" if ok else "official-only"
        else:
            ok = bool(a.get("answer")) and same(it, a.get("answer", ""), b.get("answer", ""), pas)
            agree = [ok, ok]
            status = "verified" if ok else "disagree"
        chk = check_ratio(it, official or a.get("answer", "")) if subject == "biology" else \
            check_sym(a.get("answer", ""), b.get("answer", "")) if subject == "math" and not official else \
            check_eq(official or a.get("answer", "")) if subject == "chemtry" else None
        if chk and not chk["answer_matches"] and status == "verified" and not official:
            status = "disagree"   # 2 AI agree but enumeration contradicts them
        return it, sols, official, agree, status, chk

    done = 0
    with ThreadPoolExecutor(WORKERS) as ex:
        for fut in as_completed([ex.submit(one, it) for it in todo]):   # not ex.map: one slow item stalled every later result
            it, sols, official, agree, status, chk = fut.result()
            if status == "error":   # a solver call failed: leave the item for the next run
                print(f"  solver error on {it['id']}: {[s.get('error') for m, s in sols if s.get('error')]}", flush=True)
                continue
            keep = [s for s in (it.get("solutions") or []) if s.get("src") in ("official", "book")]
            for (m, s), ag in zip(sols, agree):
                if s.get("solution") and (ag or status == "disagree"):
                    keep.append({"src": "llm-checked", "model": m, "method": s.get("method") or "", "text": s["solution"],
                                 "answer": s.get("answer", ""), "agrees": bool(ag)})
            it["solutions"] = keep
            if not official:
                it["answer"] = sols[0][1].get("answer") or sols[1][1].get("answer") or "pending"
                it["answer_src"] = "llm-checked"
                it["tags"] = [t for t in it.get("tags", []) if t != "answer-pending"]
            it["verify"] = {"status": status, "agree": sum(agree), "models": [SOLVER_A, SOLVER_B], "judge": JUDGE,
                            **({"check": chk} if chk else {})}
            if "needs_review" in it.get("tags", []) and "review" not in it:
                it["ocr_review"] = True   # flagged before E.1 (Phase D fidelity / blind check)
            if status != "verified":
                it["review"] = {"official": official, "answers": {m: s.get("answer") for m, s in sols},
                                "notes": {m: s.get("note") for m, s in sols if s.get("note")}}
                if "needs_review" not in it["tags"]:
                    it["tags"].append("needs_review")
            done += 1
            print(f"  ok {it['id']} {status}", flush=True)
            if done % 5 == 0:
                save(subject, by)
                print(f"  {done}/{len(todo)}", flush=True)
    save(subject, by)
    report_answers(subject)


def report_answers(subject):
    rows = [r for rs in load(subject).values() for r in rs]
    st = {}
    for r in rows:
        k = (r.get("verify") or {}).get("status", "none")
        st[k] = st.get(k, 0) + 1
    print(f"E.1 {subject}: {st}")


REJUDGE_PROMPT = """Two independent solvers answered the same Beijing high-school {subject} question.  Would a gaokao
marker give BOTH answers credit for the same key points, i.e. do they reach the same conclusion?  Wording, order,
detail and format may differ (e.g. "(1) correct; (2) wrong" equals "correct; wrong").  If either solver says it could not see a
figure / cannot determine the answer, they do NOT agree.  Return JSON {{"same": true|false, "why": "<one line>"}}.
=== QUESTION ===
{q}
=== ANSWER 1 ===
{a}
=== ANSWER 2 ===
{b}
"""

CANNOT = ("无法确定", "无法判断", "无法回答", "缺少图", "看不到", "未见", "cannot", "can't see", "not visible", "unable to")


NOANS = re.compile(r"^\s*(无法确定|无法判断|无法回答|无法作答|缺少|cannot (be )?determine|can't (be )?determine|unable to)", re.I)


def unanswerable(subject):
    """E.1 guard (MEASURED 12-02): when the material is missing (no audio / video / transcript, no figure), both solvers
    answer "cannot determine" -- the judge then calls the two answers equal and the item was marked verified and SHOWN
    (english 336, physics 35, math 4).  An AI answer (no official key) that only says it cannot be determined is not an
    answer: verify.status := "unanswerable", tag needs_review + unanswerable (quality caps at 0.6, never served).
    Items whose answer is still empty / pending after E.1 with both solvers saying so get the same status."""
    by = load(subject)
    n = 0
    for rs in by.values():
        for it in rs:
            v = it.get("verify") or {}
            off = it.get("answer_src") in ("official", "book")
            ans = str(it.get("answer") or "")
            empty = not ans.strip() or ans == "pending"
            if off or not v or not (NOANS.search(ans) or empty):
                continue
            v["status"] = "unanswerable"; it["verify"] = v
            for t in ("needs_review", "unanswerable"):
                if t not in it.setdefault("tags", []):
                    it["tags"].append(t)
            n += 1
    save(subject, by)
    print(f"E.1 unanswerable {subject}: {n} items (AI 'cannot determine' / no answer, no key) -> needs_review")
    report_answers(subject)


AV = re.compile(r"\b(listen\w*|audio|video|watch\w*|recording|hear\w*|viewing|tapescript|conversation \d|dialogue \d)\b", re.I)


def needs_av(it):
    """the item needs audio / video the bank does not hold (listening part, Listen / Watch tasks)"""
    return it.get("type") == "listening" or bool(AV.search(it.get("stem") or "")) or \
        bool(re.search(r"\.(wb\.)?(listening|video|viewing)\b", it["id"]))


def context(subject, retry=False):
    """E.1 retry for 'unanswerable' items that do NOT need audio / video (MEASURED 12-02, english 46: the split kept the
    task line but not the reading text / the Chinese sentences to translate, which sit on the same pdf page): attach the
    pdf text layer of the item's page and the next one (pdftotext, 6000 chars) as page_text, reset verify so
    `solve` runs again; the solvers still never see a key.  `unanswerable` afterwards re-marks any that stay unsolved.
    A scan with no text layer (english tb-bnu-xb2 / xb4), or --retry (the text was not enough), attaches the two page
    images (raw/<src>/pages/pNNN.jpg, 110 dpi) instead.  A page that is the workbook LISTENING section retypes the item
    as listening (needs audio; excluded from the answer gate by the 12-02 ruling)."""
    import subprocess
    by = load(subject)
    n = 0
    for rs in by.values():
        for it in rs:
            if (it.get("verify") or {}).get("status") != "unanswerable" or needs_av(it) or not it.get("page"):
                continue
            pdf = next((f for f in (KB / subject / "raw" / it["source"]).glob("*.pdf")), None)
            if not pdf:
                continue
            p = int(it["page"])
            t = subprocess.run(["pdftotext", "-layout", "-f", str(p), "-l", str(p + 1), str(pdf), "-"],
                               capture_output=True, text=True).stdout
            t = re.sub(r"[ \t]+", " ", t).strip()
            if re.match(r"\W*LISTENING\b", t) and "Listen" in t[:200]:
                it["type"] = "listening"   # the page is the workbook's LISTENING section: the stem never says so
                continue
            if len(t) >= 40:
                it["page_text"] = t[:6000]
            if len(t) < 40 or retry:   # scan without a text layer, or the text was not enough: the vision models read the page
                d = KB / subject / "raw" / it["source"] / "pages"
                d.mkdir(exist_ok=True)
                imgs = []
                for q in (p, p + 1):
                    f = d / f"p{q:03d}.jpg"
                    if not f.exists():
                        subprocess.run(["pdftoppm", "-f", str(q), "-l", str(q), "-r", "110", "-jpeg", "-singlefile",
                                        str(pdf), str(f.with_suffix(""))], capture_output=True)
                    if f.exists():
                        imgs.append(str(f.relative_to(KB / subject)))
                if not imgs:
                    continue
                it["page_images"] = imgs
            it.pop("verify", None); it.pop("review", None)
            it["answer"] = "pending"
            drop = {"unanswerable"} if it.get("ocr_review") else {"unanswerable", "needs_review"}   # keep a Phase D flag only
            it["tags"] = [x for x in it.get("tags", []) if x not in drop]
            n += 1
    save(subject, by)
    print(f"E.1 context {subject}: {n} unanswerable non-audio items get their page text -> re-solve")


def rejudge(subject):
    """E.1 second judge for AI-vs-AI disagreements (no key): symmetric, by a different model (JUDGE2).  Agreement ->
    verified (answer = solver A, both solutions kept, verify.judge2); a solver that could not see the figure -> stays
    disagree.  MEASURED 12-01: 127 disagree items, sampled -> most were the same answer in other words."""
    by = load(subject)
    pas = passages(subject)
    todo = [it for rs in by.values() for it in rs if (it.get("verify") or {}).get("status") == "disagree"
            and not (it.get("verify") or {}).get("judge2")]
    print(f"E.1 rejudge {subject}: {len(todo)} disagreements, judge {JUDGE2}")

    def one(it):
        ans = list((it.get("review") or {}).get("answers", {}).values())
        if len(ans) < 2 or not all(ans):
            return it, False, "a solver gave no answer"
        notes = " ".join(str(v) for v in (it.get("review") or {}).get("notes", {}).values()) + " " + " ".join(ans)
        if any(c in notes for c in CANNOT):
            return it, False, "a solver could not see the figure / could not determine the answer"
        r = chat(JUDGE2, REJUDGE_PROMPT.format(subject=subject, q=item_text(it, pas)[:6000], a=ans[0], b=ans[1]))
        return it, bool(r.get("same")), r.get("why", "")
    n = 0
    with ThreadPoolExecutor(WORKERS) as ex:
        for it, ok, why in ex.map(one, todo):
            it["verify"]["judge2"] = {"model": JUDGE2, "same": ok, "why": why}
            if ok:
                n += 1
                it["verify"]["status"] = "verified"
                it["verify"]["agree"] = 2
                for s_ in it.get("solutions", []):
                    if s_.get("src") == "llm-checked":
                        s_["agrees"] = True
                it.pop("review", None)
                if not it.get("ocr_review"):   # keep a Phase D (OCR) needs_review; drop only the E.1 one
                    it["tags"] = [t for t in it["tags"] if t != "needs_review"]
    save(subject, by)
    print(f"E.1 rejudge {subject}: {n}/{len(todo)} judged the same -> verified")
    report_answers(subject)


# ---- E.2 ----------------------------------------------------------------------------------------------------------------
TAG_PROMPT = """Tag this Beijing high-school {subject} question with the 1-3 knowledge points it tests MOST directly,
chosen ONLY from the list (leaf ids).  Return JSON {{"ids": ["{subject}.K...", ...]}} -- most important first.
=== KNOWLEDGE POINTS (id | name | English) ===
{tree}
=== QUESTION ===
{q}
"""


def tree_text(subject):
    k = [json.loads(l) for l in (KB / subject / "knowledge.jsonl").read_text().splitlines() if l.strip()]
    parents = {x.get("parent") for x in k}
    leaves = [x for x in k if x["id"] not in parents]
    return "\n".join(f"{x['id']} | {x['name']} | {x.get('name_en', '')}" for x in leaves), {x["id"] for x in leaves}


def tag(subject, recheck=30, seed=7):
    by = load(subject)
    pas = passages(subject)
    tree, leaves = tree_text(subject)

    def ask(model, it):
        q = TAG_PROMPT.format(subject=subject, tree=tree, q=item_text(it, pas)[:5000])
        figs = figure_parts(subject, it, pas)   # MEASURED 08 E.2: a figure-only stem ("which pictured setup is right") got 0 ids
        r = chat(model, figs + [{"type": "text", "text": q}] if figs else q)
        ids = [i for i in (r.get("ids") or []) if i in leaves][:3]
        return ids

    todo = [it for rs in by.values() for it in rs if "knowledge-pending" in it.get("tags", [])]
    print(f"E.2 {subject}: {len(todo)} items to tag with {TAGGER} ({len(leaves)} leaf points)")
    done = 0
    with ThreadPoolExecutor(WORKERS) as ex:
        for it, ids in ex.map(lambda it: (it, ask(TAGGER, it)), todo):
            if ids:
                it["knowledge"] = ids
                it["tags"] = [t for t in it["tags"] if t != "knowledge-pending"]
                it["tagged_by"] = TAGGER
            done += 1
            if done % 200 == 0:
                save(subject, by)
                print(f"  {done}/{len(todo)}", flush=True)
    save(subject, by)
    rows = [it for rs in by.values() for it in rs if "knowledge-pending" not in it.get("tags", [])]
    rnd = random.Random(seed)
    sample = rnd.sample(rows, min(recheck, len(rows)))
    with ThreadPoolExecutor(WORKERS) as ex:
        second = list(ex.map(lambda it: ask(RETAGGER, it), sample))
    res = []
    for it, ids2 in zip(sample, second):
        a, b = set(it["knowledge"]), set(ids2)
        jac = len(a & b) / len(a | b) if a | b else 0
        res.append({"id": it["id"], "tagger": it["knowledge"], "retagger": ids2, "jaccard": round(jac, 3),
                    "first_equal": bool(ids2) and ids2[0] == it["knowledge"][0], "agree": jac >= 0.5 or (bool(ids2) and ids2[0] in a)})
        it["tag_check"] = {"model": RETAGGER, "ids": ids2, "agree": res[-1]["agree"]}
    save(subject, by)
    summ = {"tagger": TAGGER, "retagger": RETAGGER, "n": len(res), "agree": sum(r["agree"] for r in res),
            "mean_jaccard": round(sum(r["jaccard"] for r in res) / max(1, len(res)), 3),
            "first_equal": sum(r["first_equal"] for r in res), "rows": res}
    (KB / subject / "tag_check.json").write_text(json.dumps(summ, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"E.2 {subject}: re-tag {summ['agree']}/{summ['n']} agree, mean Jaccard {summ['mean_jaccard']}, "
          f"first id equal {summ['first_equal']}/{summ['n']}")


# ---- E.3 ----------------------------------------------------------------------------------------------------------------
def fold_stem(s):
    s = re.sub(r"^\s*[（(]?\d+[)）．.、]\s*", "", s or "")
    s = re.sub(r"[（(]\s*\d+\s*分\s*[)）]", "", s)
    return re.sub(r"[\s\W_]+", "", s.lower())


def dedup(subject):
    by = load(subject)
    pas = passages(subject)
    groups = {}
    for rs in by.values():
        for it in rs:
            # the shared stem (passage) is part of the item: sub-question stems like "(1) find the current I" repeat
            # across unrelated papers (MEASURED plan 07 M: 2 false same_as between different Haidian qimo papers)
            shared = (pas.get(it.get("passage")) or {}).get("text") or ""
            f = fold_stem(shared + (it.get("stem") or "") + "".join(it.get("choices") or []))
            if len(f) >= 20:
                groups.setdefault(hashlib.sha1(f.encode()).hexdigest(), []).append(it)
    n = 0
    for g in groups.values():
        if len(g) < 2:
            continue
        g.sort(key=lambda x: (x.get("source_rank") or 9, x["id"]))
        for it in g[1:]:
            it["same_as"] = g[0]["id"]; n += 1
    save(subject, by)
    print(f"E.3 {subject}: {n} items marked same_as in {sum(len(g) > 1 for g in groups.values())} groups")


# ---- E.4 ----------------------------------------------------------------------------------------------------------------
FIG_WORDS = ("图", "如图", "下图", "示意图", "曲线", "表", "figure", "graph", "chart", "diagram")


def quality(subject):
    by = load(subject)
    hist = [0] * 10
    for rs in by.values():
        for it in rs:
            v = (it.get("verify") or {}).get("status")
            q = 0.35 if v == "verified" else 0.2 if v == "official-only" else 0.0
            tags = it.get("tags", [])
            q += 0.2 if (it.get("fidelity", 1) >= 0.9 or "vision-read" in tags or "vision-fixed" in tags) and "needs_review" not in tags else 0.1 if "needs_review" not in tags else 0
            if "knowledge-pending" not in tags:
                tc = it.get("tag_check")
                q += 0.15 if (tc is None or tc.get("agree")) else 0.05
            q += 0.15 * (7 - min(int(it.get("source_rank") or 6), 6)) / 6
            refers = any(w in (it.get("stem") or "") for w in FIG_WORDS)
            q += 0.15 if (not refers or it.get("figures") or it.get("passage")) else 0.05
            if "needs_review" in tags:
                q = min(q, 0.6)
            it["quality"] = round(min(q, 1.0), 3)
            hist[min(int(it["quality"] * 10), 9)] += 1
    save(subject, by)
    print(f"E.4 {subject}: quality histogram " + " ".join(f"{i / 10:.1f}:{h}" for i, h in enumerate(hist)))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["context", "solve", "rejudge", "unanswerable", "tag", "dedup", "quality", "all"])
    ap.add_argument("subject")
    ap.add_argument("--sources"); ap.add_argument("--limit", type=int); ap.add_argument("--recheck", type=int, default=30)
    ap.add_argument("--retry", action="store_true", help="context: attach page images even when the text layer exists")
    a = ap.parse_args()
    srcs = a.sources.split(",") if a.sources else None
    if a.cmd == "context":
        context(a.subject, a.retry)
    if a.cmd in ("solve", "all"):
        solve(a.subject, srcs, a.limit)
    if a.cmd in ("rejudge", "all"):
        rejudge(a.subject)
    if a.cmd in ("unanswerable", "all"):
        unanswerable(a.subject)
    if a.cmd in ("tag", "all"):
        tag(a.subject, a.recheck)
    if a.cmd in ("dedup", "all"):
        dedup(a.subject)
    if a.cmd in ("quality", "all"):
        quality(a.subject)

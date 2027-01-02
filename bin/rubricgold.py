#!/usr/bin/env python3
"""Plan 21 A.2: gold rubrics for the Beijing poetry open items that carry an official answer (the test set).

    python3 bin/rubricgold.py            # build kb/chinese/rubrics/gold.jsonl (cached per item; --force rebuilds)
    python3 bin/rubricgold.py --check    # test_tool: schema-valid, sum(pts) == total, keywords drawn from the answer

Gold = the official answer text, never model knowledge.  Items whose answer prints per-point marks ("(1 fen)")
keep that split exactly (src gold-inline); the rest are split by the model under the book ch.2 rules and validated
(src gold-derived).  Prompt text: data/grader/rubric.zh.json.
"""
import glob, json, os, re, sys, time, urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# plan 21 E.2: the knowledge code picks the item type (profile); poetry = K.4.2 (default), classical prose = K.4.1
PROFILE = next((a.split("=", 1)[1] for a in sys.argv if a.startswith("--profile=")), "poetry")
# plan 23 A: the profile table lives in data/grader/profiles.json (knowledge code, rubric dir, prompt names);
# poetry and classical keep exactly the values that were hard-coded here before
_PROF = json.loads((ROOT / "data/grader/profiles.json").read_text(encoding="utf-8"))["profiles"][PROFILE]
KCODE = _PROF.get("kcode")
OUT = ROOT / _PROF["dir"] / _PROF["gold"]
PROMPT_GOLD, PROMPT_GEN = _PROF["prompts"]["gold"], os.environ.get("GEN_PROMPT") or _PROF["prompts"]["gen"]   # GEN_PROMPT: try another setter prompt without a new profile
SCHEMA = ROOT / "data/grader/rubric.schema.json"
PROMPT = json.loads((ROOT / "data/grader/rubric.zh.json").read_text(encoding="utf-8"))
LSERVER = os.environ.get("KB_LSERVER", "http://127.0.0.1:11434/v1/chat/completions")
MARK = re.compile(r"[（(]\s*(\d+(?:\.\d+)?)\s*分\s*[)）]")
INLINE_HINT = "官方答案已逐点标出分值（形如“（1 分）”），必须严格按这些标注拆分，每个标注对应一个得分点，分值不变。"


def chat(p, model=None):
    body = json.dumps({"model": model or os.environ.get("RUBRIC_MODEL", "gpt-6.1-sol"), "messages": [{"role": "user", "content": p}],
                       "max_tokens": 8000, "temperature": 0}).encode()
    req = urllib.request.Request(LSERVER, body, {"Authorization": "Bearer x", "Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=900))["choices"][0]["message"]["content"] or ""


SUBJECT = _PROF.get("subject", "chinese")   # plan 32: the same core serves English reading expression


def _garbled(r):
    """plan 32: an OCR-damaged English key (more than 20 % of its words absent from the whole English passage vocabulary,
    e.g. bjgk 2024 q41 'Theuthor would spen threemonths') is not a usable gold answer"""
    if SUBJECT != "english":
        return False
    global _VOCAB
    if "_VOCAB" not in globals():
        _VOCAB = set()
        for l in open(ROOT / "kb/english/passages.jsonl", encoding="utf-8"):
            _VOCAB |= {w.lower() for w in re.findall(r"[A-Za-z]+", json.loads(l).get("text", ""))}
    w = [x.lower() for x in re.findall(r"[A-Za-z]+", r.get("answer") or "")]
    return len(w) >= 3 and sum(x not in _VOCAB for x in w) / len(w) > 0.2


def items():
    out = []
    for f in sorted(glob.glob(str(ROOT / f"kb/{SUBJECT}/items/*.jsonl"))):
        for line in open(f, encoding="utf-8"):
            r = json.loads(line)
            # a profile selects by knowledge code (poetry K.4.2, classical K.4.1) or by section (plan 23: literary ...),
            # Beijing sources only (R-STUDY-BJDATA)
            hit = (KCODE in json.dumps(r.get("knowledge"), ensure_ascii=False)) if KCODE else \
                (r.get("section") in _PROF["sections"] if _PROF.get("sections") else r.get("section") == _PROF.get("section"))
            if hit and _PROF.get("source_re") and not re.search(_PROF["source_re"], r["id"]):
                hit = False   # plan 23 D pilot: a source window (e.g. 2023-2025 cy/dc mocks)
            if hit and r.get("type") in _PROF.get("types", ["open", "essay"]) and r.get("answer_src") == "official" \
                    and re.match(r"^[a-z]+\.(bjgk|hd|xc|cy|dc)[.-]", r["id"]) and not _garbled(r):
                out.append(r)
    if _PROF.get("shared_stem"):   # plan 23 D: a math part stem is only "(2) find c"; the givens live in the shared stem
        pf = ROOT / f"kb/{SUBJECT}/passages.jsonl"
        ps = {json.loads(l)["id"]: json.loads(l) for l in open(pf, encoding="utf-8") if l.strip()} if pf.exists() else {}
        for r in out:
            t = (ps.get(r.get("passage")) or {}).get("text", "").strip()
            if t:
                r["stem"] = t + "\n" + r["stem"]
    return sorted(out, key=lambda r: r["id"])


def total_of(r):
    """item score; else the stem's trailing mark; else 6 (the Beijing poetry open item in every paper 2016-2025)"""
    if not r.get("score") and (SUBJECT == "math" or not MARK.findall(r["stem"])) and PROFILE != "poetry":
        return None, "missing"
    if r.get("score"):
        s = float(r["score"])
        return (round(2 * s) / 2 if SUBJECT == "math" else s), "item"   # plan 23 D: math part = question total / parts
    m = MARK.findall(r["stem"])
    if m:
        return float(m[-1]), "stem"
    return 6.0, "inferred"


def inline_pts(ans):
    return [float(x) for x in MARK.findall(ans)]


def norm(s):
    s = (s or "").lower()   # plan 32: English keywords match case-insensitively (no effect on Chinese)
    return re.sub(r"[\s，。、；：“”‘’（）()《》！？,.;:!?\"'—…·]", "", s)


def validate(rb, ans):
    """errors for one rubric (empty = ok)"""
    errs = []
    if abs(sum(p["pts"] for p in rb["points"]) - rb["total"]) > 1e-6:
        errs.append(f"sum {sum(p['pts'] for p in rb['points'])} != {rb['total']}")
    a = norm(ans + "".join(rb.get("alternatives") or []))
    for p in rb["points"]:
        if not p["must"] and p.get("slot") != "other":
            errs.append(f"{p['id']} has no keyword group (only slot 'other' may be holistic)")
    for p in rb["points"]:
        for g in p["must"]:
            if not any(norm(w) and norm(w) in a for w in g):
                errs.append(f"{p['id']} keyword group {g} not in the official answer")
    if rb["src"] == "gold-inline" and [p["pts"] for p in rb["points"]] != inline_pts(ans):
        errs.append(f"inline split {inline_pts(ans)} != {[p['pts'] for p in rb['points']]}")
    return errs


def key_text(r):
    """the official key a gold rubric is built from and checked against; math (plan 23 D): the worked solution
    (solutions[0]) when it is longer than the final value in answer"""
    ans = r["answer"]
    if SUBJECT == "math":
        sol = ((r.get("solutions") or [{}])[0].get("text") or "").strip()
        ans = sol if len(sol) > len(ans) else ans
    return ans


def build(r):
    total, tsrc = total_of(r)
    if total is None:
        return {"item": r["id"], "error": "no score on the item or in the stem"}
    ans = key_text(r)
    inl = inline_pts(ans)
    src = "gold-inline" if inl and abs(sum(inl) - total) < 1e-6 else "gold-derived"
    # a mark that covers a whole sub-question ("first question (3 fen)") is a SECTION total that the key itself splits
    # further ("1 point each") -> the split is derived, not inline (plan 21 E.2, classical prose)
    # same for a sub-question header "(1) (3 fen)" whose key then says "1 point each" (plan 23 B.1, literary reading)
    if src == "gold-inline" and (re.search(r"第[一二三四]问[：:]?[（(]\s*\d+\s*分", ans)
                                 or (re.match(r"^\s*[（(]\s*\d\s*[)）]\s*[（(]\s*\d+\s*分", ans) and len(inl) == 1)):
        src = "gold-derived"
    p = PROMPT[PROMPT_GOLD].replace("{total}", f"{total:g}").replace("{stem}", r["stem"]).replace("{answer}", ans) \
        .replace("{inline}", INLINE_HINT if src == "gold-inline" else "")
    err = None
    for _ in range(4):
        try:
            j = json.loads(re.sub(r"^```(json)?|```$", "", chat(p).strip(), flags=re.M))
            rb = {"item": r["id"], "total": total, "total_src": tsrc, "time_s": r.get("time_s") or 360.0, "src": src,
                  "answer": ans, "points": j["points"], "looseness": {"strict": "tight", "moderate": "loose"}.get(j.get("looseness"), j.get("looseness", "loose")),
                  "alternatives": j.get("alternatives") or [], "notes": j.get("notes", "")}
            e = validate(rb, ans)
            if not e:
                return rb
            err = "; ".join(e)
            p += f"\n\n上次输出有问题：{err}。请修正后重新输出。"
        except Exception as e:  # malformed JSON / transport -> retry
            err = str(e)[:200]; time.sleep(3)
    return {"item": r["id"], "error": err}


def check():
    import jsonschema
    schema = json.loads(SCHEMA.read_text())
    want = {r["id"]: r for r in items()}
    got = [json.loads(l) for l in OUT.open(encoding="utf-8")]
    # items whose paper prints no per-question marks cannot carry an honest total -> excluded from the test set
    noscore = {g["item"] for g in got if str(g.get("error", "")).startswith("no score")}
    if noscore:
        print(f"excluded (no official score printed): {len(noscore)}")
    got = [g for g in got if g["item"] not in noscore]
    want = {k: v for k, v in want.items() if k not in noscore}
    bad = 0
    for rb in got:
        try:
            jsonschema.validate(rb, schema)
            e = validate(rb, key_text(want[rb["item"]]))
        except Exception as x:
            e = [str(x)[:160]]
        if e:
            bad += 1; print("BAD", rb.get("item"), e)
    srcs = {}
    for rb in got:
        srcs[rb.get("src")] = srcs.get(rb.get("src"), 0) + 1
    print(f"rows {len(got)} / items {len(want)}  bad {bad}  src {srcs}  points {sum(len(r.get('points', [])) for r in got)}")
    return 0 if bad == 0 and len(got) == len(want) else 1


def main():
    if "--check" in sys.argv:
        sys.exit(check())
    have = {}
    if OUT.exists() and "--force" not in sys.argv:
        for l in OUT.open(encoding="utf-8"):
            rb = json.loads(l)
            if "error" not in rb:
                have[rb["item"]] = rb
    todo = [r for r in items() if r["id"] not in have]
    with ThreadPoolExecutor(6) as ex:
        for rb in ex.map(build, todo):
            have[rb["item"]] = rb
            print(rb["item"], rb.get("src"), rb.get("error", ""), flush=True)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", encoding="utf-8") as f:
        for k in sorted(have):
            f.write(json.dumps(have[k], ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()

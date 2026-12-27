#!/usr/bin/env python3
"""en_src: where do Beijing English reading / cloze / 7-of-5 passages come from (owner Feishu 2026-12-27T10:54Z, translated:
"classical texts can be guessed by famous authors, works, genre and era -- does English have such a distribution of
famous authors and works?  The ancients are dead, but English text is endless; the internet produces articles very fast").

    en_src.py build    # one fleet-model call per Beijing gaokao + Haidian/Xicheng mock English passage -> data/en_src.json
    en_src.py report   # distributions (genre, topic, likely source type, lag, length, readability), gaokao vs mocks"""
import glob, json, os, re, sys, urllib.request
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LS = os.environ.get("KB_LSERVER", "http://127.0.0.1:11434/v1/chat/completions")
SECTIONS = ("reading", "cloze", "seven-choose-five")
PROMPT = """You catalogue an English passage used in a Beijing gaokao / district mock English paper (the exam adapts real
published texts).  Judge from the text; say "unknown" rather than invent a specific source.
Return ONLY one JSON object:
{"genre": "personal_story|news_feature|popular_science|research_report|opinion_essay|how_to_advice|book_excerpt|letter|ad_notice|biography|other",
 "topic": "school_education|family_relationship|personal_growth|volunteering_community|science_research|technology_ai|health_psychology|environment_animals|culture_arts|history|sports|travel|work_career|social_issue|other",
 "theme_zh": "<= 15 Chinese characters",
 "likely_source": "news_site_or_paper|science_magazine_or_site (e.g. Scientific American, Science Daily, The Conversation)|research_summary|teen_magazine_or_reader (e.g. Reader's Digest, Chicken Soup)|blog_or_personal_site|book|textbook_or_written_for_exam|unknown",
 "named_source": "a specific outlet / book / study the text names or you recognise with confidence, else unknown",
 "content_year": "the year the events / research appear to be from, or unknown",
 "famous_person_or_work": "a well-known person, book or study central to the text, else none",
 "needs_outside_knowledge": 1-3 (3 = everything in the text),
 "cefr": "B1|B2|C1"}
Passage ({section}, {paper} {year}):
{text}"""


def chat(p):
    body = json.dumps({"model": os.environ.get("ENSRC_MODEL", "gpt-6.1-sol"), "messages": [{"role": "user", "content": p}], "temperature": 0}).encode()
    r = urllib.request.Request(LS, body, {"Authorization": "Bearer x", "Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(r, timeout=240))["choices"][0]["message"]["content"]


def load():
    its = [json.loads(l) for f in glob.glob(str(ROOT / "kb/english/items/*.jsonl")) for l in open(f, encoding="utf-8")]
    P = {json.loads(l)["id"]: json.loads(l) for l in open(ROOT / "kb/english/passages.jsonl", encoding="utf-8")}
    want = {}
    for i in its:
        p = i.get("passage")
        src = p.split(".")[1] if p else ""
        if p in P and i.get("section") in SECTIONS and (src == "bjgk" or src[:3] in ("hd-", "xc-")):
            want[p] = i["section"]
    return P, want


def F():
    return ROOT / "data/en_src.json"


def build():
    P, want = load()
    out = json.loads(F().read_text(encoding="utf-8")) if F().exists() else {}
    todo = [p for p in want if p not in out]

    def one(pid):
        t = re.sub(r"^.{0,200}?(\u9605\u8bfb|\u7b2c.\u8282)[^\n]*\n", "", P[pid]["text"])     # drop the Chinese instruction line
        pr = (PROMPT.replace("{section}", want[pid]).replace("{paper}", pid.split(".")[1]).replace("{year}", pid.split(".")[2])
              .replace("{text}", t[:4000]))
        for _ in range(3):
            try:
                s = chat(pr); d = json.loads(s[s.find("{"): s.rfind("}") + 1])
                d.update(section=want[pid], paper=pid.split(".")[1], year=pid.split(".")[2], words=len(re.findall(r"[A-Za-z']+", t)))
                return pid, d
            except Exception:
                continue
        return pid, None

    with ThreadPoolExecutor(10) as ex:
        for pid, d in ex.map(one, todo):
            if d:
                out[pid] = d
    F().write_text(json.dumps(out, ensure_ascii=False, indent=0) + "\n", encoding="utf-8")
    print(json.dumps({"passages": len(want), "catalogued": len(out)}))


def report():
    D = json.loads(F().read_text(encoding="utf-8"))
    g = lambda d: "bjgk" if d["paper"] == "bjgk" else "mock"
    res = {"passages": Counter(g(d) for d in D.values())}
    for k in ("genre", "topic", "likely_source", "cefr", "needs_outside_knowledge"):
        res[k] = {grp: Counter(str(d.get(k)) for d in D.values() if g(d) == grp).most_common() for grp in ("bjgk", "mock")}
    res["by_section_genre_bjgk"] = {s: Counter(d["genre"] for d in D.values() if g(d) == "bjgk" and d["section"] == s).most_common()
                                    for s in SECTIONS}
    lag = []
    for d in D.values():
        try:
            lag.append((g(d), int(d["year"]) - int(str(d.get("content_year"))[:4])))
        except (ValueError, TypeError):
            pass
    res["lag_years(exam - content)"] = {grp: Counter(x for gg, x in lag if gg == grp).most_common() for grp in ("bjgk", "mock")}
    res["dated"] = {grp: sum(1 for gg, _ in lag if gg == grp) for grp in ("bjgk", "mock")}
    res["named_source"] = Counter(d.get("named_source") for d in D.values() if d.get("named_source") not in (None, "unknown")).most_common(25)
    res["famous"] = Counter(d.get("famous_person_or_work") for d in D.values() if d.get("famous_person_or_work") not in (None, "none", "unknown")).most_common(20)
    res["words_mean"] = {f"{grp}/{s}": round(sum(d["words"] for d in D.values() if g(d) == grp and d["section"] == s) /
                                              max(1, sum(1 for d in D.values() if g(d) == grp and d["section"] == s)))
                         for grp in ("bjgk", "mock") for s in SECTIONS}
    print(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    {"build": build, "report": report}[(sys.argv[1:] or ["report"])[0]]()

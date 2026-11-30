#!/usr/bin/env python3
"""Gaokao word bank and stem taxonomy (plan 04).

  stems.py bank [--src 3500.txt] [--out data/gaokao3500.json]   build the word bank
  stems.py bank --check                                         check the built bank
  stems.py split [--batch 200] [--jobs 6] [--only W,W]          LLM split pass -> data/stem-splits.json (cache)
  stems.py piles                                                splits -> data/stem-taxonomy.json (+ pile pictures)
  stems.py check [data/stem-taxonomy.json]                      Phase C gate
  stems.py rootmap [--out lab/rootmap.html]                     D.1 root piles -> map page (+ voice line lists)

Source: pluto0x0/word3500 3500.txt (MIT), pinned at SRC_SHA.  The file is 3-line
blocks (head word / [IPA] / POS + Chinese gloss) with a few known defects; the
fix-ups below are explicit and counted in the build report.
"""
import argparse
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unicodedata
import os
import random
import urllib.request
from concurrent.futures import ThreadPoolExecutor

ROOT = Path(__file__).resolve().parents[1]
BANK = ROOT / "data" / "gaokao3500.json"
SRC_REPO = "https://github.com/pluto0x0/word3500"
SRC_SHA = "7af7d3170cf4ea2676463f37d271408dca2d1680"
SRC_FILE = "3500.txt"
LICENCE = "MIT (c) 2019 pluto0x0"

POS_RE = re.compile(r"(?<![A-Za-z])(n|v|vt|vi|a|adj|ad|adv|prep|conj|pron|num|art|int|interj|aux|modal)\s*\.")
WORD_RE = re.compile(r"[A-Za-z][A-Za-z'\-. ]*[A-Za-z.]|[A-Za-z]")
# U+02C8 (primary stress) is used as an apostrophe in a few head words (can't, o'clock).
APOS = {"\u02c8": "'", "\u2019": "'"}

# Head words the general rules cannot read: raw head -> (word, alt, forms).
HEAD_FIX = {
    "can (could) can\u02c8t = can not modal": ("can", ["can't", "cannot"], ["could"]),
    "do (did, done) don\u02c8t=do not": ("do", ["don't"], ["did", "done"]),
    "does doesn\u02c8t = does not": ("does", ["doesn't"], []),
    "could modal": ("could", [], []),
    "may modal": ("may", [], []),
    "must modal": ("must", [], []),
    "practice(s)e": ("practice", ["practise"], []),
    "roller skatingn": ("roller skating", [], []),
    "turning n": ("turning", [], []),
    "spoken man/ woman (pl. spokemen/ women)": ("spokesman", ["spokeswoman"], ["spokesmen", "spokeswomen"]),
    "statesman/ woman (pl. statesmen/ women)": ("statesman", ["stateswoman"], ["statesmen", "stateswomen"]),
    "f (\u7f29) =female (\u6216 =foot,feet)": ("f", ["female", "foot"], []),
    "mathematics =math / maths": ("mathematics", ["math", "maths"], []),
    "p.m./pm, P.M. /PM": ("p.m.", ["pm", "P.M.", "PM"], []),
    "\uff41.m./A.M.": ("a.m.", ["am", "A.M."], []),
    "U.K./ UK(\u7f29) = United Kingdom": ("UK", ["U.K.", "United Kingdom"], []),
    "U.N./ UN(\u7f29) = the United Nations": ("UN", ["U.N.", "the United Nations"], []),
    "U.S.A./USA(\u7f29) = the United States of America": ("USA", ["U.S.A.", "the United States of America"], []),
    "the North (South) Pole": ("the North Pole", ["the South Pole"], []),
    "the butterfly": ("butterfly stroke", [], []),
    "CD\ue011ROM": ("CD-ROM", [], []),
    "become (became, be come)": ("become", [], ["became", "become"]),
    "break (broke, bro ken)": ("break", [], ["broke", "broken"]),
    "shake (shook, shak en)": ("shake", [], ["shook", "shaken"]),
    "acut": ("acute", [], []),
    "commericia": ("commercial", [], []),
    "spaghettiv": ("spaghetti", [], []),
    "tiresomev": ("tiresome", [], []),
    "taxipayer": ("taxpayer", [], []),
    "Lost & Found": ("lost and found", [], []),
    "from mouth to mouth": ("from mouth to mouth", [], []),
    "Mr. (mister)": ("Mr.", ["mister"], []),
    "Mrs. (mistress)": ("Mrs.", [], []),
}

# IPA for head words whose source IPA is "[]" (checked against standard BrE dictionaries).
IPA_FIX = {
    "acute": "[\u0259\u02c8kju\u02d0t]", "AD": "[\u02cce\u026a \u02c8di\u02d0]", "airline": "[\u02c8e\u0259la\u026an]",
    "a.m.": "[\u02cce\u026a \u02c8em]", "anchor": "[\u02c8\u00e6\u014bk\u0259(r)]",
    "biochemistry": "[\u02ccba\u026a\u0259\u028a\u02c8kem\u026astr\u026a]", "butterfly stroke": "[\u02c8b\u028ct\u0259fla\u026a str\u0259\u028ak]",
    "centre": "[\u02c8sent\u0259(r)]", "commercial": "[k\u0259\u02c8m\u025c\u02d0\u0283(\u0259)l]", "does": "[d\u028cz]",
    "Dr": "[\u02c8d\u0252kt\u0259(r)]", "everybody": "[\u02c8evr\u026ab\u0252d\u026a]", "exploit": "[\u026ak\u02c8spl\u0254\u026at]",
    "factory": "[\u02c8f\u00e6kt(\u0259)r\u026a]", "family name": "[\u02c8f\u00e6m\u0259l\u026a ne\u026am]",
    "fantastic": "[f\u00e6n\u02c8t\u00e6st\u026ak]", "firefighter": "[\u02c8fa\u026a\u0259fa\u026at\u0259(r)]",
    "headteacher": "[\u02cched\u02c8ti\u02d0t\u0283\u0259(r)]", "hopeless": "[\u02c8h\u0259\u028apl\u0259s]", "mad": "[m\u00e6d]",
    "from mouth to mouth": "[fr\u0252m ma\u028a\u03b8 t\u0259 ma\u028a\u03b8]", "Oceania": "[\u02cc\u0259\u028a\u0283\u026a\u02c8\u0251\u02d0n\u026a\u0259]",
    "parallel": "[\u02c8p\u00e6r\u0259lel]", "patience": "[\u02c8pe\u026a\u0283(\u0259)ns]", "pink": "[p\u026a\u014bk]",
    "playroom": "[\u02c8ple\u026aru\u02d0m]", "possibly": "[\u02c8p\u0252s\u0259bl\u026a]", "programme": "[\u02c8pr\u0259\u028a\u0261r\u00e6m]",
    "punctuation": "[\u02ccp\u028c\u014bkt\u0283\u028a\u02c8e\u026a\u0283(\u0259)n]", "relevant": "[\u02c8rel\u0259v\u0259nt]",
    "rocket": "[\u02c8r\u0252k\u026at]", "roller skating": "[\u02c8r\u0259\u028al\u0259 ske\u026at\u026a\u014b]", "shaver": "[\u02c8\u0283e\u026av\u0259(r)]",
    "spaghetti": "[sp\u0259\u02c8\u0261et\u026a]", "squeeze": "[skwi\u02d0z]", "tablet": "[\u02c8t\u00e6bl\u0259t]",
    "taxpayer": "[\u02c8t\u00e6kspe\u026a\u0259(r)]", "telephone-booth": "[\u02c8tel\u026af\u0259\u028an bu\u02d0\u00f0]",
    "textbook": "[\u02c8tekstb\u028ak]", "tiresome": "[\u02c8ta\u026a\u0259s\u0259m]", "trooping": "[\u02c8tru\u02d0p\u026a\u014b]",
    "twentieth": "[\u02c8twent\u026a\u0259\u03b8]", "used": "[ju\u02d0st]", "VCD": "[\u02ccvi\u02d0 si\u02d0 \u02c8di\u02d0]",
}


# word -> correct BrE IPA, for blocks whose source IPA was copied from a neighbour
IPA_COPY_FIX = {
"available":"əˈveɪləb(ə)l","cloud":"klaʊd","consume":"kənˈsjuːm","diet":"ˈdaɪət","dollar":"ˈdɒlə(r)",
"dozen":"ˈdʌz(ə)n","flashlight":"ˈflæʃlaɪt","fly":"flaɪ","food":"fuːd","forget":"fəˈɡet","fourth":"fɔːθ",
"he":"hiː","honey":"ˈhʌnɪ","lab":"læb","menu":"ˈmenjuː","newspaper":"ˈnjuːzpeɪpə(r)","park":"pɑːk",
"performance":"pəˈfɔːməns","persuade":"pəˈsweɪd","pianist":"ˈpɪənɪst","piece":"piːs","pig":"pɪɡ","pile":"paɪl",
"pillow":"ˈpɪləʊ","pleasure":"ˈpleʒə(r)","plenty":"ˈplentɪ","polish":"ˈpɒlɪʃ","possess":"pəˈzes","pound":"paʊnd",
"power":"ˈpaʊə(r)","preserve":"prɪˈzɜːv","press":"pres","pretend":"prɪˈtend","puzzled":"ˈpʌz(ə)ld",
"regards":"rɪˈɡɑːdz","repairs":"rɪˈpeəz","should":"ʃʊd","shout":"ʃaʊt","side":"saɪd","sideway":"ˈsaɪdweɪ",
"sight":"saɪt","singer":"ˈsɪŋə(r)","sixteen":"ˌsɪksˈtiːn","size":"saɪz","skate":"skeɪt","skill":"skɪl",
"skilled":"skɪld","sleepy":"ˈsliːpɪ","slice":"slaɪs","slow":"sləʊ","smog":"smɒɡ","smoke":"sməʊk","smooth":"smuːð",
"snatch":"snætʃ","sneaker":"ˈsniːkə(r)","sneeze":"sniːz","sob":"sɒb","sofa":"ˈsəʊfə","somewhere":"ˈsʌmweə(r)",
"song":"sɒŋ","soon":"suːn","south":"saʊθ","speak":"spiːk","spell":"spel","spend":"spend","Swiss":"swɪs",
"symptom":"ˈsɪmptəm","teach":"tiːtʃ","technique":"tekˈniːk","telephone":"ˈtelɪfəʊn","television":"ˈtelɪvɪʒ(ə)n",
"tentative":"ˈtentətɪv","terminal":"ˈtɜːmɪn(ə)l","theory":"ˈθɪərɪ","these":"ðiːz","thirst":"θɜːst","tidy":"ˈtaɪdɪ",
"title":"ˈtaɪt(ə)l","tobacco":"təˈbækəʊ","today":"təˈdeɪ","together":"təˈɡeðə(r)","ton":"tʌn","too":"tuː",
"tortoise":"ˈtɔːtəs","traditional":"trəˈdɪʃən(ə)l","try":"traɪ","twin":"twɪn","unable":"ʌnˈeɪb(ə)l",
"unfortunate":"ʌnˈfɔːtʃənət","unhappy":"ʌnˈhæpɪ","unknown":"ˌʌnˈnəʊn","vinegar":"ˈvɪnɪɡə(r)","visit":"ˈvɪzɪt",
"volleyball":"ˈvɒlɪbɔːl","wag":"wæɡ","wash":"wɒʃ","wayside":"ˈweɪsaɪd","weather":"ˈweðə(r)","whistle":"ˈwɪs(ə)l",
"with":"wɪð","wood":"wʊd","workmate":"ˈwɜːkmeɪt","worthy":"ˈwɜːðɪ","writing":"ˈraɪtɪŋ","your":"jɔː(r)",
"yourselves":"jɔːˈselvz","zoo":"zuː","zone":"zəʊn","telescope":"ˈtelɪskəʊp","UN":"ˌjuː ˈen",
}


def clean(s, apos=True):
    s = unicodedata.normalize("NFKC", s).strip()
    for k, v in (APOS.items() if apos else ()):
        s = s.replace(k, v)
    return re.sub(r"\s+", " ", s)


def blocks(lines):
    """Yield raw (head, ipa, gloss) triples, repairing the source's split/fragment blocks."""
    lines = [l.strip() for l in lines]
    out = []
    for i, l in enumerate(lines):
        if not l.startswith("[") or i == 0:
            continue
        head, ipa, gloss = lines[i - 1], l, lines[i + 1] if i + 1 < len(lines) else ""
        if not head and out and not out[-1][2]:          # "short wave": [short] / "" / [wave]
            out[-1] = (out[-1][0], out[-1][1][:-1] + " " + ipa[1:], gloss)
            continue
        if head in ("ad", "ad.") and "advertisement" not in gloss:   # adverb sense of either/off
            p = out[-1]
            out[-1] = (p[0], p[1], p[2] + " ad. " + gloss.lstrip(". "))
            continue
        out.append((head, ipa, gloss))
    return out


def parse_head(raw):
    """raw head line -> (word, alt[], forms[])."""
    raw = raw.strip()
    if raw in HEAD_FIX:
        w, alt, forms = HEAD_FIX[raw]
        return w, list(alt), list(forms)
    s = clean(raw).rstrip("*").strip()
    alt, forms = [], []
    s = re.sub(r"\s*-\s*", "-", s) if re.search(r"\w -\w|\w- \w", s) else s   # "department -store"
    for m in re.findall(r"\(([^()]*)\)", s):
        inner = m.strip()
        if re.search(r"\u7f29", inner):                   # (abbr. mark)
            pass
        elif re.match(r"^(\u7f8e|AmE)\s*", inner):          # (AmE x)
            alt.append(re.sub(r"^(\u7f8e|AmE)\s*", "", inner).strip())
        elif re.match(r"^(\u590d|pl\.)\s*", inner):        # (pl. x)
            forms += [x.strip() for x in re.sub(r"^(\u590d|pl\.)\s*", "", inner).split(",")]
        elif re.search(r"[\u3000-\u9fff]", inner):          # (comparative of good, well) etc.
            pass
        elif re.fullmatch(r"[a-z]{1,2}", inner) and re.search(r"\w\(" + inner + r"\)", s):   # afterward(s)
            pass
        elif "," in inner or ";" in inner or "/" in inner:   # irregular forms
            for x in re.split(r"[,;/]", inner):
                x = re.sub(r"[\u3000-\u9fff]", " ", x).strip()
                if x.startswith("--") or x.startswith("-"):
                    continue
                if x and WORD_RE.fullmatch(x):
                    forms.append(x)
        else:
            alt.append(inner)
    s = re.sub(r"\(([a-z]{1,2})\)", "", s)                  # afterward(s) -> afterward
    s = re.sub(r"\s*\([^()]*\)\s*", " ", s).strip()
    parts = [p.strip() for p in re.split(r"\s*=\s*|\s*/\s*", s) if p.strip()]
    word, alt = parts[0], [p for p in parts[1:] if p] + alt
    if word.startswith("the ") and word[4:].lower() not in ("north pole",):
        word = word[4:] if not re.search(r"Ocean|Middle", word) else word
    if word.endswith(" n"):
        word = word[:-2]
    return word, [a for a in dict.fromkeys(alt) if a and a != word], [f for f in dict.fromkeys(forms) if f]


def parse_gloss(g):
    g = clean(g)
    m = re.match(r"^\(([^()]*)\)\s*", g)
    forms = []
    if m and re.search(r"[a-z]{2}", m.group(1)) and not re.search(r"[\u3000-\u9fff]", m.group(1)):
        forms = [x.strip() for x in re.split(r"[,;]|\u6216", m.group(1)) if WORD_RE.fullmatch(x.strip() or "-")]
        g = g[m.end():]
    pos = list(dict.fromkeys(p if p != "adj" else "a" for p in POS_RE.findall(g)))
    return pos, g, forms


def build(src_lines):
    rows, by_word, merged = [], {}, 0
    for head, ipa, gloss in blocks(src_lines):
        word, alt, forms = parse_head(head)
        pos, gloss_zh, gforms = parse_gloss(gloss)
        ipa = clean(ipa, apos=False)
        if ipa in ("[]", "") and word in IPA_FIX:
            ipa = IPA_FIX[word]
        elif word in IPA_COPY_FIX:
            ipa = "[" + IPA_COPY_FIX[word] + "]"
        row = {"word": word, "ipa": ipa if ipa not in ("[]", "") else "", "pos": pos, "gloss_zh": gloss_zh}
        if alt:
            row["alt"] = alt
        f = list(dict.fromkeys(forms + gforms))
        if f:
            row["forms"] = f
        if clean(head) != word:
            row["head"] = clean(head)
        if word in by_word:                                # same head word twice (fall, order, show ...)
            r = by_word[word]
            merged += 1
            if row["ipa"] and row["ipa"] not in r["ipa"].split(" | "):
                r["ipa"] = (r["ipa"] + " | " + row["ipa"]).strip(" |")
            r["pos"] = list(dict.fromkeys(r["pos"] + pos))
            r["gloss_zh"] = r["gloss_zh"] + "; " + gloss_zh
            for k in ("alt", "forms"):
                if k in row:
                    r[k] = list(dict.fromkeys(r.get(k, []) + row[k]))
            continue
        by_word[word] = row
        rows.append(row)
    return rows, merged


def fetch_src():
    d = Path(tempfile.gettempdir()) / f"word3500-{SRC_SHA[:7]}"
    f = d / SRC_FILE
    if not f.exists():
        subprocess.run(["git", "clone", "-q", SRC_REPO, str(d)], check=True)
        subprocess.run(["git", "-C", str(d), "checkout", "-q", SRC_SHA], check=True)
    return f


def read_src(path):
    return Path(path).read_text(encoding="utf-8-sig").splitlines()


def check(bank_path, src_lines):
    bank = json.loads(Path(bank_path).read_text(encoding="utf-8"))
    rows = bank["words"]
    raw = len(blocks(src_lines))
    want, merged = build(src_lines)
    words = [r["word"] for r in rows]
    empty = sum(1 for w in words if not w.strip())
    dup = len(words) - len(set(words))
    ipa = sum(1 for r in rows if r.get("ipa"))
    gloss = sum(1 for r in rows if r.get("gloss_zh"))
    both = sum(1 for r in rows if r.get("ipa") and r.get("gloss_zh"))
    pct = 100.0 * both / max(len(rows), 1)
    ok = len(rows) == len(want) and empty == 0 and dup == 0 and pct >= 99.0 and rows == want
    ipa_lines = sum(1 for l in src_lines if l.strip().startswith("["))
    print(json.dumps({"src_ipa_lines": ipa_lines, "fragment_blocks_joined": ipa_lines - raw, "src_blocks": raw, "merged_same_word": merged, "head_words": len(want), "count": len(rows),
                      "empty_word": empty, "duplicate_word": dup, "with_ipa": ipa, "with_gloss": gloss,
                      "ipa_and_gloss_pct": round(pct, 2), "matches_rebuild": rows == want,
                      "ok": ok}))
    return 0 if ok else 1


# ---------------------------------------------------------------- Phase C: stem taxonomy (piles)

SPLITS = ROOT / "data" / "stem-splits.json"
TAXO = ROOT / "data" / "stem-taxonomy.json"
REVIEW = ROOT / ".github" / "REPL" / "fix.archive" / "07.stem.review.md"
LLM_URL = os.environ.get("STEMS_LLM_URL", "http://127.0.0.1:11434/v1/chat/completions")
LLM_MODEL = os.environ.get("STEMS_LLM_MODEL", "gpt-6.1-sol")

# canonical prefix -> (direction, surface variants incl. assimilations listed in plan 04 Context)
PREFIX = {
    "re": ("back, again", ["re", "red"]),
    "in": ("into, in", ["in", "im", "il", "ir", "en", "em"]),
    "un": ("not", ["un"]),
    "non": ("not", ["non"]),
    "dis": ("apart, not", ["dis", "di", "dif"]),
    "ex": ("out", ["ex", "e", "ef", "es"]),
    "pro": ("forward", ["pro", "pur", "por"]),
    "pre": ("before", ["pre"]),
    "ob": ("against, toward", ["ob", "op", "oc", "of", "o"]),
    "sub": ("under", ["sub", "sup", "suc", "suf", "sug", "sus", "sur", "su"]),
    "super": ("over, above", ["super", "sur"]),
    "trans": ("across", ["trans", "tra", "tres"]),
    "con": ("together, fully", ["con", "com", "col", "cor", "co", "coun"]),
    "de": ("down, away", ["de"]),
    "inter": ("between", ["inter", "enter"]),
    "ad": ("to, toward", ["ad", "ac", "af", "ag", "al", "an", "ap", "ar", "as", "at", "a"]),
    "ab": ("away from", ["ab", "abs", "a", "adv"]),
    "per": ("through", ["per", "pel"]),
    "se": ("aside", ["se", "sed"]),
    "dia": ("through, across", ["dia"]),
    "anti": ("against", ["anti", "ant"]),
    "auto": ("self", ["auto"]),
    "tele": ("far", ["tele"]),
    "mis": ("wrong", ["mis"]),
    "over": ("over, too much", ["over"]),
    "out": ("out, beyond", ["out"]),
    "under": ("under", ["under"]),
    "fore": ("before", ["fore"]),
    "mono": ("one", ["mono"]),
    "uni": ("one", ["uni"]),
    "bi": ("two", ["bi"]),
    "tri": ("three", ["tri"]),
    "multi": ("many", ["multi"]),
    "micro": ("small", ["micro"]),
    "inter": ("between", ["inter"]),
    "intro": ("inward", ["intro", "intra"]),
    "contra": ("against", ["contra", "contr", "counter"]),
    "circum": ("around", ["circum", "circu"]),
    "ambi": ("both, around", ["amb", "ambi"]),
    "bene": ("well", ["bene"]),
    "mal": ("bad", ["mal"]),
    "post": ("after", ["post"]),
    "sym": ("together", ["sym", "syn", "syl"]),
    "with": ("against, back", ["with"]),
    "be": ("make, around", ["be"]),
    "a": ("on, in (Old English)", ["a"]),
    "ana": ("up, again", ["ana"]),
    "apo": ("away", ["apo"]),
    "cata": ("down", ["cata"]),
    "epi": ("upon", ["epi"]),
    "para": ("beside", ["para"]),
    "peri": ("around", ["peri"]),
    "pan": ("all", ["pan"]),
    "ultra": ("beyond", ["ultra"]),
    "extra": ("outside", ["extra"]),
    "semi": ("half", ["semi"]),
    "vice": ("in place of", ["vice"]),
}

# semantic piles: <= 30 domain labels (plan 04 C.2)
DOMAINS = ["body", "health", "family", "people", "food", "clothing", "home", "time", "number", "place",
           "nature", "animal", "plant", "weather", "feeling", "character", "school", "work", "sport", "travel",
           "money", "society", "communication", "art", "science", "tool", "quality", "action", "function", "abstract"]
assert len(DOMAINS) <= 30

SPLIT_PROMPT = """You split English words into morphemes for Chinese high-school students learning word roots.
For each input word return ONE JSON object per line (JSONL, no prose, no code fence) with keys:
  "word": the word exactly as given,
  "prefix": list of prefixes AS SPELLED in the word (assimilated form, e.g. "ac" in accept, "im" in import, "e" in eject), [] if none,
  "root": the root AS SPELLED in the word (e.g. "ject", "duc", "mitt", "fac"), or null,
  "suffix": list of suffixes AS SPELLED in the word (e.g. ["ion"], ["e"], ["ive","ly"]), [] if none,
  "root_key": canonical lowercase root with its spelling variants joined by "/", e.g. "ject", "duc/duct", "mit/miss",
              "fac/fact/fect/fic", "port", "spect/spic", "tain/ten/tin", "pos/pon", "vert/vers", "cap/cept/ceiv/cip", or null,
  "root_meaning": short English meaning of the root as an action or thing ("throw", "carry", "lead"), or null,
  "domain": one label from: {domains}.
Rules:
- prefix + root + suffix concatenated MUST spell the word exactly (lowercase, ignore spaces/hyphens/dots).
- Split ONLY with a real, productive etymology (Latin/Greek root, or an English base word plus affixes such as
  un+happ+y, kind+ness, friend+ship, teach+er). Never force a split that only looks right ("car+pet" is false).
- Plain one-morpheme words (cat, run, table, carpet) and opaque words: root null, prefix [], suffix [].
- Compounds of two English words (blackboard, football): root = the head word ("board", "ball"), prefix = ["black"],
  root_key the head word.
- Prefer the classic school root list (ject, port, fer, mit, duc, fac, struct, form, press, ply, tract, tend, pend, vert,
  rupt, clud, cept, tain, pos, sist, gress, cur, spect, vid/vis, dict, scrib, voc, mov/mot, ven/vent, sent, pel, cede).
- Same root -> same root_key in every word (always "duc/duct", never "duce" or "duct" alone).
Words:
{words}"""


def llm(prompt, effort="low", timeout=900):
    body = json.dumps({"model": LLM_MODEL, "reasoning_effort": effort,
                       "messages": [{"role": "user", "content": prompt}]}).encode()
    req = urllib.request.Request(LLM_URL, body, {"content-type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())["choices"][0]["message"]["content"]


def jsonl(text):
    out = []
    for line in text.splitlines():
        line = line.strip().rstrip(",")
        if line.startswith("{"):
            try:
                out.append(json.loads(line))
            except ValueError:
                pass
    return out


def norm(w):
    return re.sub(r"[^a-z]", "", w.lower())


def spells(word, sp):
    """True when prefix + root + suffix concatenate to the word (plan 04 C.1 split check)."""
    if not sp or not sp.get("root"):
        return False
    parts = list(sp.get("prefix") or []) + [sp["root"]] + list(sp.get("suffix") or [])
    return all(isinstance(p, str) and p for p in parts) and norm("".join(parts)) == norm(word)


def direction(pfx):
    """Direction of the first prefix (surface form), via the assimilation table; None when unknown."""
    p = norm(pfx)
    for canon, (dirn, forms) in PREFIX.items():
        if p == canon:
            return canon, dirn
    for canon, (dirn, forms) in PREFIX.items():
        if p in forms:
            return canon, dirn
    return None, None


def bank_words(path=BANK):
    return [r["word"] for r in json.loads(Path(path).read_text(encoding="utf-8"))["words"]]


def split_batch(words, effort):
    got = {}
    try:
        for o in jsonl(llm(SPLIT_PROMPT.format(domains=", ".join(DOMAINS), words="\n".join(words)), effort)):
            if isinstance(o, dict) and o.get("word") in words:
                got[o["word"]] = o
    except Exception as e:                                  # noqa: BLE001 -- a failed batch is retried by the caller
        print(f"batch {words[0]}..: {e}", file=sys.stderr)
    return got


def cmd_split(a):
    words = bank_words()
    cache = json.loads(SPLITS.read_text(encoding="utf-8")) if SPLITS.exists() else {}
    if a.only:
        for w in a.only.split(","):
            cache.pop(w, None)
    for attempt in (1, 2):                                  # first pass, then ONE retry of rejected/missing (C.1)
        todo = [w for w in words if w not in cache or (attempt == 2 and cache[w].get("_try", 1) == 1
                and cache[w].get("root") and not spells(w, cache[w]))]
        if a.only:
            todo = [w for w in todo if w in a.only.split(",")]
        if not todo:
            continue
        if attempt == 2:
            for w in todo:
                cache.pop(w, None)
        batches = [todo[i:i + a.batch] for i in range(0, len(todo), a.batch)]
        print(f"pass {attempt}: {len(todo)} words in {len(batches)} batches", file=sys.stderr)
        with ThreadPoolExecutor(a.jobs) as ex:
            for got in ex.map(lambda b: split_batch(b, a.effort), batches):
                for w, o in got.items():
                    o["_try"] = attempt
                    cache[w] = o
                SPLITS.write_text(json.dumps(cache, ensure_ascii=False, indent=0) + "\n", encoding="utf-8")
    miss = [w for w in words if w not in cache]
    bad = [w for w in words if w in cache and cache[w].get("root") and not spells(w, cache[w])]
    print(json.dumps({"words": len(words), "answered": len(words) - len(miss), "missing": len(miss),
                      "split": sum(1 for w in cache if cache[w].get("root")), "split_rejected": len(bad),
                      "rejected_sample": bad[:15]}))
    return 0


PILE_PROMPT = """For each word root below write a one-line physical action picture IN CHINESE (<= 20 Chinese characters), in
the style of the reference video ("ject: the arm swings, the stone leaves the hand" -- written in Chinese) -- a concrete
motion a student can see, not a definition.  Also a short English gloss of the same picture.
Return JSONL, one object per line: {{"root_key": ..., "action_zh": ..., "action_en": ...}}.
Roots (root_key | meaning | sample words):
{rows}"""


VERIFY_PROMPT = """Word root "{root}" (meaning: {meaning}).  Candidate words: {words}
Which candidates do NOT really contain this root with this meaning (a homograph, a different etymon, or a false
split)?  Example: for root "man" (person) -> "permanent", "remain" (Latin manere, stay) are NOT members; for a number
root "four", "forty" IS a member; for "port" (carry) "airport", "passport" (port = harbour) are NOT members.
Answer with ONE JSON object and nothing else: {{"members": [...], "non_members": [...]}} -- every candidate in exactly
one list."""


def keyset(k):
    return [norm(x) for x in str(k).split("/") if norm(x)]


def cmd_piles(a):
    bank = json.loads(BANK.read_text(encoding="utf-8"))["words"]
    cache = json.loads(SPLITS.read_text(encoding="utf-8"))
    # union root_keys that share a spelling variant (duc/duct + duct -> one pile)
    parent = {}

    def find(x):
        while parent.setdefault(x, x) != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    good = {}
    for r in bank:
        w = r["word"]
        sp = cache.get(w) or {}
        if spells(w, sp) and sp.get("root_key"):
            # identity = the canonical root_key (first variant); surface spellings and short variants are NOT
            # unioned -- measured: unioning "lat"/"late"/"man"/"fore" merged later into fer, permanent into man.
            ks = keyset(sp["root_key"]) or [norm(sp["root"])]
            find(ks[0])
            good[w] = (sp, ks)
    groups = {}
    for w, (sp, ks) in good.items():
        groups.setdefault(find(ks[0]), []).append(w)
    # C.2 membership check: per candidate pile, the LLM names words that do NOT carry the root's meaning
    # (homographs: "man" person vs "man/main" stay; "put" vs Latin putare).  Cached in stem-splits.json as _pile_out.
    todo = [(g, ws) for g, ws in groups.items() if len(ws) >= 3 and any("_pile_out" not in cache[w] for w in ws)]

    def verify(item):
        g, ws = item
        # majority meaning, not ws[0]: measured, ws[0] of "port" is airport (harbour) and inverted the pile
        means = [good[w][0].get("root_meaning") or "" for w in ws]
        mean = max(set(means), key=means.count)
        try:
            o = json.loads(re.search(r"\{.*\}", llm(VERIFY_PROMPT.format(root=g, meaning=mean, words=", ".join(ws)), "medium"), re.S).group(0))
            mem, non = set(map(str, o["members"])), set(map(str, o["non_members"]))
            if mem | non != set(ws) or mem & non:            # answer must partition the candidates
                raise ValueError(f"not a partition: {sorted(set(ws) ^ (mem | non))[:5]}")
        except Exception as e:                              # noqa: BLE001 -- unverified pile is retried next run
            print(f"verify {g}: {e}", file=sys.stderr)
            return g, ws, None
        return g, ws, non
    with ThreadPoolExecutor(4) as ex:
        for g, ws, out in ex.map(verify, todo):
            if out is None:
                continue
            for w in ws:
                cache[w]["_pile_out"] = w in out
    SPLITS.write_text(json.dumps(cache, ensure_ascii=False, indent=0) + "\n", encoding="utf-8")
    for g in list(groups):
        groups[g] = [w for w in groups[g] if not cache[w].get("_pile_out")]
    for g, ws in groups.items():
        if len(ws) < 3:
            for w in ws:
                good.pop(w, None)
    order = [r["word"] for r in bank]
    piles, placed = [], set()
    old = {}
    if TAXO.exists():
        for p in json.loads(TAXO.read_text(encoding="utf-8"))["piles"]:
            if p["kind"] == "root" and p.get("action_zh"):
                old[p["root"]] = p
    root_piles = []
    for g, ws in groups.items():
        if len(ws) < 3:
            continue
        variants = sorted({k for w in ws for k in good[w][1]}, key=lambda k: (len(k), k))
        rows = []
        for w in sorted(ws, key=order.index):
            sp = good[w][0]
            pre = [p for p in sp.get("prefix") or []]
            canon, dirn = direction(pre[0]) if pre else (None, None)
            rows.append({"word": w, "split": {"prefix": pre, "root": sp["root"], "suffix": sp.get("suffix") or []},
                         **({"direction": {"prefix": canon, "means": dirn}} if dirn else {})})
            placed.add(w)
        meaning = max(set(good[w][0].get("root_meaning") or "" for w in ws),
                      key=lambda m: sum(1 for w in ws if (good[w][0].get("root_meaning") or "") == m))
        root_piles.append({"id": "root:" + "/".join(variants), "kind": "root", "root": "/".join(variants),
                           "root_meaning": meaning, "words": rows})
    # action pictures for root piles (LLM, cached by root)
    need = [p for p in root_piles if p["root"] not in old]
    for i in range(0, len(need), 60):
        chunk = need[i:i + 60]
        rows = "\n".join(f"{p['root']} | {p['root_meaning']} | {', '.join(x['word'] for x in p['words'][:6])}" for p in chunk)
        for o in jsonl(llm(PILE_PROMPT.format(rows=rows), "low")):
            for p in chunk:
                if o.get("root_key") == p["root"] and o.get("action_zh"):
                    p["action_zh"], p["action_en"] = o["action_zh"], o.get("action_en", "")
    for p in root_piles:
        if p["root"] in old:
            p["action_zh"], p["action_en"] = old[p["root"]]["action_zh"], old[p["root"]].get("action_en", "")
    root_piles.sort(key=lambda p: (-len(p["words"]), p["root"]))
    sem = {}
    for w in order:
        if w in placed:
            continue
        sp = cache.get(w) or {}
        d = sp.get("domain") if sp.get("domain") in DOMAINS else "abstract"
        row = {"word": w}
        if spells(w, sp):
            row["split"] = {"prefix": sp.get("prefix") or [], "root": sp["root"], "suffix": sp.get("suffix") or []}
        sem.setdefault(d, []).append(row)
    piles = root_piles + [{"id": "sem:" + d, "kind": "semantic", "domain": d, "words": sem[d]} for d in DOMAINS if d in sem]
    doc = {"source": {"bank": "data/gaokao3500.json", "splits": "data/stem-splits.json", "model": LLM_MODEL,
                      "rule": "root pile = >= 3 list words share a root (variants unioned); parts spell the word; rest -> semantic pile by domain"},
           "prefix_directions": {k: v[0] for k, v in PREFIX.items()}, "domains": DOMAINS,
           "count": {"piles": len(piles), "root_piles": len(root_piles), "semantic_piles": len(piles) - len(root_piles),
                     "words": sum(len(p["words"]) for p in piles),
                     "root_pile_words": sum(len(p["words"]) for p in root_piles)},
           "piles": piles}
    TAXO.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(doc["count"]))
    return 0


# ---- owner 2026-11-30T00:12Z: raise root-combination coverage from ~21 % toward ~50 %.
# Measured on the 3849-word bank: root piles (>= 3) 794 (20.6 %); root families >= 2 -> 1188 (30.9 %); adding
# DERIVATIONAL families (a base word + its suffix forms, both in the list: care/careful/careless) -> ~44 %; adding
# COMPOUNDS that share a part (airport/passport, blackboard/keyboard) -> ~47 %.  The suffix rule over-matches
# (measured sample: can>canal, car>carry, dig>digest, statue>status, off>offer, let>letter, corn>corner, fine>finance),
# so every candidate pair is VERIFIED by the LLM (same partition check as C.2) and cached in stem-splits.json under
# "_family" = {base: verdict}.  Output: extra piles kind "family" (base + suffix forms) and "compound" (shared part),
# appended to data/stem-taxonomy.json after the root piles; their words leave the semantic piles.  Root piles and
# their consumers (rootmap, next.py --pile filter kind == "root") are unchanged.
SUFFIXES = ["ation", "ition", "tion", "sion", "ment", "ness", "less", "ship", "hood", "able", "ible", "ance", "ence", "ful",
            "ous", "ive", "ist", "ism", "ity", "ize", "ise", "ish", "dom", "ial", "al", "ic", "ly", "er", "or", "en", "ty",
            "y", "ant", "ent", "ing", "ed", "est", "s", "es"]
FAMILY_PROMPT = """Each line is BASE -> CANDIDATE derived words (English, Chinese gaokao list).  Keep a candidate only if it is a
real derivation of the BASE word in today's English and keeps its meaning (care -> careful YES; can -> canal NO; car -> carry
NO; dig -> digest NO; let -> letter NO; statue -> status NO; fine -> finance NO).
Return one JSON object per line: {{"base": "...", "keep": ["..."], "drop": ["..."]}} -- keep + drop = exactly the candidates.
{rows}"""
COMPOUND_PROMPT = """Each line is a PART followed by English compound words that contain it as a whole word.  Keep a compound only
if the part keeps its everyday meaning inside it (air -> airport YES; pass -> passport YES; man -> manner NO; car -> career NO).
Return one JSON object per line: {{"part": "...", "keep": ["..."], "drop": ["..."]}} -- keep + drop = exactly the words.
{rows}"""


def derive_candidates(words):
    """base -> sorted derived words, both in the list (suffix rule incl. e-drop, doubled consonant, y->i)."""
    ws = {w.lower(): w for w in words if w.isalpha()}
    out = {}
    for lw, w in ws.items():
        for suf in SUFFIXES:
            if not lw.endswith(suf) or len(lw) - len(suf) < 3:
                continue
            b = lw[:-len(suf)]
            for cand in (b, b + "e", b[:-1] if len(b) > 3 and b[-1] == b[-2] else None, b[:-1] + "y" if b.endswith("i") else None):
                if cand and cand in ws and cand != lw:
                    out.setdefault(ws[cand], set()).add(w)
                    break
            else:
                continue
            break
    return {b: sorted(v) for b, v in out.items()}


def compound_candidates(cache, words):
    ws = {w.lower(): w for w in words}
    out = {}
    for w in words:
        sp = cache.get(w) or {}
        parts = (sp.get("prefix") or []) + [sp.get("root") or ""]
        if len(parts) == 2 and all(p.lower() in ws for p in parts) and norm("".join(parts)) == norm(w):
            for p in parts:
                out.setdefault(ws[p.lower()], set()).add(w)
    return {p: sorted(v) for p, v in out.items() if len(v) >= 2}


def _verify(cands, key, prompt, cache_key, cache):
    """LLM keep/drop per candidate group; cached in cache["_meta"][cache_key][key] so reruns are free."""
    meta = cache.setdefault("_meta", {}).setdefault(cache_key, {})
    todo = [(b, ws) for b, ws in cands.items() if meta.get(b, {}).get("cands") != ws]
    def run(chunk):
        rows = "\n".join(f"{b} -> {', '.join(ws)}" for b, ws in chunk)
        try:
            return jsonl(llm(prompt.format(rows=rows), "low"))
        except Exception as e:                               # noqa: BLE001 -- unverified groups retried next run
            print(f"{cache_key}: {e}", file=sys.stderr)
            return []
    chunks = [todo[i:i + 40] for i in range(0, len(todo), 40)]
    with ThreadPoolExecutor(4) as ex:
        for chunk, res in zip(chunks, ex.map(run, chunks)):
            got = {o.get(key): o for o in res if isinstance(o, dict)}
            for b, ws in chunk:
                o = got.get(b)
                if not o:
                    continue
                keep, drop = set(map(str, o.get("keep") or [])), set(map(str, o.get("drop") or []))
                if keep | drop == set(ws) and not keep & drop:  # must partition, else retry later
                    meta[b] = {"cands": ws, "keep": sorted(keep)}
    return {b: meta[b]["keep"] for b in cands if b in meta and meta[b].get("cands") == cands[b]}


def cmd_families(a):
    """kind family/compound piles from the words NOT in a root pile; rewrites data/stem-taxonomy.json."""
    doc = json.loads(TAXO.read_text(encoding="utf-8"))
    cache = json.loads(SPLITS.read_text(encoding="utf-8"))
    root_piles = [p for p in doc["piles"] if p["kind"] == "root"]
    in_root = {w["word"] for p in root_piles for w in p["words"]}
    bank = [r["word"] for r in json.loads(BANK.read_text(encoding="utf-8"))["words"]]
    free = [w for w in bank if w not in in_root]
    fam = _verify({b: ws for b, ws in derive_candidates(bank).items() if b not in in_root or any(x not in in_root for x in ws)},
                  "base", FAMILY_PROMPT, "family", cache)
    SPLITS.write_text(json.dumps(cache, ensure_ascii=False, indent=0) + "\n", encoding="utf-8")
    taken, fam_piles = set(in_root), []
    for b in sorted(fam, key=lambda b: (-len(fam[b]), b)):
        ws = [w for w in [b] + fam[b] if w not in taken]
        if len(ws) < 2:
            continue
        rows = [{"word": w, "base": b} for w in ws]
        fam_piles.append({"id": "fam:" + b, "kind": "family", "root": b, "words": rows})
        taken.update(ws)
    comp = _verify(compound_candidates(cache, [w for w in bank if w not in taken] + [w for w in bank]), "part", COMPOUND_PROMPT, "compound", cache)
    SPLITS.write_text(json.dumps(cache, ensure_ascii=False, indent=0) + "\n", encoding="utf-8")
    comp_piles = []
    for p in sorted(comp, key=lambda p: (-len(comp[p]), p)):
        ws = [w for w in comp[p] if w not in taken]
        if len(ws) < 2:
            continue
        comp_piles.append({"id": "cmp:" + p, "kind": "compound", "root": p, "words": [{"word": w, "part": p} for w in ws]})
        taken.update(ws)
    sem = [dict(p, words=[w for w in p["words"] if w["word"] not in taken]) for p in doc["piles"] if p["kind"] == "semantic"]
    sem = [p for p in sem if p["words"]]
    doc["piles"] = root_piles + fam_piles + comp_piles + sem
    n = len(bank); c = doc["count"]
    c.update({"piles": len(doc["piles"]), "family_piles": len(fam_piles), "compound_piles": len(comp_piles),
              "family_words": sum(len(p["words"]) for p in fam_piles), "compound_words": sum(len(p["words"]) for p in comp_piles),
              "semantic_piles": len(sem), "words": sum(len(p["words"]) for p in doc["piles"])})
    c["combination_words"] = c["root_pile_words"] + c["family_words"] + c["compound_words"]
    c["combination_coverage"] = round(c["combination_words"] / n, 3)
    doc["source"]["rule_family"] = "family pile = a base word + its LLM-verified suffix derivations (both in the list), not in a root pile; compound pile = >= 2 LLM-verified compounds sharing a whole-word part"
    TAXO.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({k: c[k] for k in ("root_pile_words", "family_words", "compound_words", "combination_words", "combination_coverage", "piles")}))
    return 0


# --- tree (owner 11-30 00:26Z, translated: "balance it again; the whole structure can be a tree; with a tree there is an
# exploration path and full coverage").  Output data/stem-tree.json: root -> 8 branches -> topics -> leaf card sets.
# Every bank word sits in exactly one leaf; leaves hold LEAF_MIN..LEAF_MAX words; "path" = leaf ids in depth-first order.
TREE = ROOT / "data" / "stem-tree.json"
LEAF_MIN, LEAF_TARGET, LEAF_MAX = 12, 22, 32
BRANCHES = [("people", ["body", "health", "family", "people", "feeling", "character"]),
            ("life", ["food", "clothing", "home", "money", "tool"]),
            ("world", ["place", "nature", "animal", "plant", "weather", "travel"]),
            ("time-number", ["time", "number"]),
            ("society", ["school", "work", "sport", "society", "communication", "art", "science"]),
            ("describe-act", ["quality", "action", "function", "abstract"]),
            ("roots", []), ("word-building", [])]
SUBTOPIC_PROMPT = """Split this English word list (theme: {theme}) into exactly {k} sub-themes of similar size ({lo}-{hi} words
each) for vocabulary card sets.  Group by a clear shared meaning a student can feel.  Every word goes to exactly one group.
First line: {{"theme_zh": "<2-4 Chinese chars naming the theme>"}}
Then one JSON object per line: {{"name": "<short English name>", "name_zh": "<2-6 Chinese chars>", "words": ["..."]}}
Words:
{words}"""
ROOTGROUP_PROMPT = """Below are word-root piles (id: meaning: words).  Group the piles into about {k} card sets of {lo}-{hi} words
each, putting roots with related meanings together (e.g. carry/send/throw; see/look/hear; stand/sit/put).  Every pile id goes
to exactly one set; never split a pile.
One JSON object per line: {{"name": "<short English name>", "name_zh": "<2-6 Chinese chars>", "piles": ["<pile id>", ...]}}
{rows}"""


def _balance(groups, words_of):
    """groups: [{name, name_zh, words}] -> merge groups < LEAF_MIN into the smallest neighbour, halve groups > LEAF_MAX."""
    groups = [g for g in groups if g["words"]]
    while len(groups) > 1:
        small = min(groups, key=lambda g: len(words_of(g)))
        if len(words_of(small)) >= LEAF_MIN:
            break
        groups.remove(small)
        other = min(groups, key=lambda g: len(words_of(g)))
        other["words"] += small["words"]
        other["name"] += " + " + small["name"]
        other["name_zh"] += "·" + small["name_zh"]
    out = []
    for g in groups:
        n = -(-len(words_of(g)) // LEAF_MAX) if len(words_of(g)) > LEAF_MAX else 1
        size = -(-len(g["words"]) // n)
        for i in range(n):
            part = g["words"][i * size:(i + 1) * size]
            if part:
                out.append(dict(g, words=part, part=f"{i + 1}/{n}" if n > 1 else None))
    return out


def _subtopics(theme, words, cache):
    """LLM split of one theme into balanced sub-themes; cached in stem-splits.json _meta.tree[theme]."""
    meta = cache.setdefault("_meta", {}).setdefault("tree", {})
    key = sorted(words)
    if meta.get(theme, {}).get("words") != key:
        k = max(1, round(len(words) / LEAF_TARGET))
        if k == 1:
            meta[theme] = {"words": key, "theme_zh": "", "groups": [{"name": theme, "name_zh": "", "words": key}]}
        for _ in range(3 if k > 1 else 0):
            try:
                rows = jsonl(llm(SUBTOPIC_PROMPT.format(theme=theme, k=k, lo=LEAF_MIN, hi=LEAF_MAX, words="\n".join(words)), "low"))
            except Exception as e:                           # noqa: BLE001
                print(f"tree {theme}: {e}", file=sys.stderr)
                continue
            zh = next((r.get("theme_zh") for r in rows if "theme_zh" in r), "")
            gs = [{"name": r.get("name", ""), "name_zh": r.get("name_zh", ""), "words": [w for w in r.get("words", []) if w in words]}
                  for r in rows if "words" in r]
            seen, clean = set(), []
            for g in gs:                                     # drop duplicates; strays go to the smallest group
                g["words"] = [w for w in g["words"] if not (w in seen or seen.add(w))]
                clean.append(g)
            stray = [w for w in words if w not in seen]
            if clean and len(stray) <= len(words) // 10:
                for w in stray:
                    min(clean, key=lambda g: len(g["words"]))["words"].append(w)
                meta[theme] = {"words": key, "theme_zh": zh, "groups": clean}
                break
    return meta.get(theme)


def cmd_tree(a):
    doc = json.loads(TAXO.read_text(encoding="utf-8"))
    cache = json.loads(SPLITS.read_text(encoding="utf-8"))
    bank = [r["word"] for r in json.loads(BANK.read_text(encoding="utf-8"))["words"]]
    piles = doc["piles"]
    sem = {p["domain"]: [w["word"] for w in p["words"]] for p in piles if p["kind"] == "semantic"}
    with ThreadPoolExecutor(6) as ex:
        subs = dict(zip(sem, ex.map(lambda d: _subtopics(d, sem[d], cache), sem)))
    SPLITS.write_text(json.dumps(cache, ensure_ascii=False, indent=0) + "\n", encoding="utf-8")
    missing = [d for d, v in subs.items() if not v]
    if missing:
        print(f"tree: LLM split failed for {missing}; rerun", file=sys.stderr)
        return 1
    tree = {"id": "all", "name": "all words", "children": []}
    for bid, doms in BRANCHES:
        tree["children"].append({"id": bid, "name": bid, "children": []})
    br = {b["id"]: b for b in tree["children"]}
    for bid, doms in BRANCHES:
        for d in doms:
            if d not in subs:
                continue
            leaves = _balance([dict(g, words=list(g["words"])) for g in subs[d]["groups"]], lambda g: g["words"])
            br[bid]["children"].append({"id": "t:" + d, "name": d, "name_zh": subs[d]["theme_zh"], "children": [
                {"id": f"t:{d}:{i}", "kind": "semantic", "name": g["name"], "name_zh": g["name_zh"], "part": g.get("part"),
                 "words": g["words"]} for i, g in enumerate(leaves)]})
    # roots: LLM groups whole root piles into sets of related meaning
    rp = [p for p in piles if p["kind"] == "root"]
    meta = cache["_meta"].setdefault("tree", {})
    ids = sorted(p["id"] for p in rp)
    if meta.get("_roots", {}).get("ids") != ids:
        rows = "\n".join(f'{p["id"]}: {p.get("root_meaning", "")}: {", ".join(w["word"] for w in p["words"])}' for p in rp)
        k = round(sum(len(p["words"]) for p in rp) / LEAF_TARGET)
        got = jsonl(llm(ROOTGROUP_PROMPT.format(k=k, lo=LEAF_MIN, hi=LEAF_MAX, rows=rows), "medium"))
        seen, gs = set(), []
        for r in got:
            ps = [i for i in r.get("piles", []) if i in ids and i not in seen]
            seen.update(ps)
            if ps:
                gs.append({"name": r.get("name", ""), "name_zh": r.get("name_zh", ""), "words": ps})
        for i in ids:
            if i not in seen:
                gs.append({"name": "more roots", "name_zh": "更多词根", "words": [i]})
        meta["_roots"] = {"ids": ids, "groups": gs}
        SPLITS.write_text(json.dumps(cache, ensure_ascii=False, indent=0) + "\n", encoding="utf-8")
    by_id = {p["id"]: p for p in rp}
    size = lambda g: sum(len(by_id[i]["words"]) for i in g["words"])
    groups = [dict(g, words=list(g["words"])) for g in meta["_roots"]["groups"]]
    while len(groups) > 1 and min(map(size, groups)) < LEAF_MIN:     # merge only; a pile is never split
        small = min(groups, key=size); groups.remove(small)
        other = min(groups, key=size); other["words"] += small["words"]
        other["name"] += " + " + small["name"]; other["name_zh"] += "·" + small["name_zh"]
    br["roots"]["children"] = [{"id": f"r:{i}", "kind": "root", "name": g["name"], "name_zh": g["name_zh"],
                                "piles": [{"id": pid, "root": by_id[pid]["root"], "meaning": by_id[pid].get("root_meaning"),
                                           "words": [w["word"] for w in by_id[pid]["words"]]} for pid in g["words"]],
                                "words": [w["word"] for pid in g["words"] for w in by_id[pid]["words"]]}
                               for i, g in enumerate(groups)]
    # word-building: family piles grouped by their main suffix, compounds as one topic; packed whole into leaves
    def suffix(p):
        b = p["root"].lower()
        tails = sorted({w["word"].lower()[len(b):] if w["word"].lower().startswith(b) else "~" for w in p["words"]} - {""})
        return tails[0] if tails else "~"
    topics = {}
    for p in piles:
        if p["kind"] == "family":
            t = suffix(p)
            t = next((s for s in ("ful", "less", "ly", "ness", "ment", "tion", "ation", "ing", "ed", "er", "or", "y", "al") if t.endswith(s)), "other")
            topics.setdefault("-" + t, []).append(p)
        elif p["kind"] == "compound":
            topics.setdefault("compound", []).append(p)
    merged = {}                                                   # tiny suffix topics fold into "other"
    for t, ps in sorted(topics.items(), key=lambda kv: -sum(len(p["words"]) for p in kv[1])):
        n = sum(len(p["words"]) for p in ps)
        merged.setdefault(t if n >= LEAF_MIN or t == "compound" else "-other", []).extend(ps)
    wb = []
    for t, ps in merged.items():
        leaves, cur = [], []
        for p in ps:
            cur.append(p)
            if sum(len(q["words"]) for q in cur) >= LEAF_TARGET:
                leaves.append(cur); cur = []
        if cur:
            if leaves and sum(len(q["words"]) for q in cur) < LEAF_MIN:
                leaves[-1] += cur
            else:
                leaves.append(cur)
        wb.append({"id": "w:" + t, "name": t, "children": [
            {"id": f"w:{t}:{i}", "kind": "family", "name": f"{t} {i + 1}", "part": f"{i + 1}/{len(leaves)}" if len(leaves) > 1 else None,
             "piles": [{"id": p["id"], "root": p["root"], "words": [w["word"] for w in p["words"]]} for p in lf],
             "words": [w["word"] for p in lf for w in p["words"]]} for i, lf in enumerate(leaves)]})
    br["word-building"]["children"] = wb
    # path + counts
    path, sizes = [], []
    def walk(n, depth):
        if "words" in n and "children" not in n:
            path.append(n["id"]); sizes.append(len(n["words"]))
            n["n"] = len(n["words"]); return n["n"]
        n["n"] = sum(walk(c, depth + 1) for c in n["children"]); return n["n"]
    walk(tree, 0)
    placed = [w for leaf in _leaves(tree) for w in leaf["words"]]
    srt = sorted(sizes)
    count = {"words": len(bank), "placed": len(placed), "unique": len(set(placed)), "branches": len(tree["children"]),
             "topics": sum(len(b["children"]) for b in tree["children"]), "leaves": len(path),
             "leaf_min": srt[0], "leaf_median": srt[len(srt) // 2], "leaf_max": srt[-1],
             "leaves_in_range": sum(LEAF_MIN <= x <= LEAF_MAX + 8 for x in sizes)}
    out = {"source": {"taxonomy": str(TAXO.relative_to(ROOT)), "model": LLM_MODEL,
                      "rule": f"root -> branch -> topic -> leaf card set ({LEAF_MIN}-{LEAF_MAX} words, target {LEAF_TARGET}); "
                              "each bank word in exactly one leaf; path = leaves depth-first"},
           "count": count, "path": path, "tree": tree}
    TREE.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(count))
    return 0 if count["placed"] == count["unique"] == len(set(bank)) else 1


def _leaves(n):
    if "children" not in n:
        return [n]
    return [x for c in n["children"] for x in _leaves(c)]


def review_error(path=REVIEW):
    """Read the C.3 review table: rows '| n | word | split | pile | ok|wrong | ...'."""
    if not Path(path).exists():
        return None, 0
    rows = [l.split("|") for l in Path(path).read_text(encoding="utf-8").splitlines() if re.match(r"^\|\s*\d+\s*\|", l)]
    verdict = [c[5].strip().lower() for c in rows if len(c) > 5]
    n = len(verdict)
    return (100.0 * sum(v.startswith("wrong") for v in verdict) / n if n else None), n


def cmd_check(a):
    doc = json.loads(Path(a.path).read_text(encoding="utf-8"))
    words = bank_words()
    seen = {}
    for p in doc["piles"]:
        for r in p["words"]:
            seen.setdefault(r["word"], []).append(p["id"])
    multi = [w for w, ps in seen.items() if len(ps) > 1]
    extra = [w for w in seen if w not in set(words)]
    cov = 100.0 * sum(1 for w in words if w in seen) / len(words)
    rp = [p for p in doc["piles"] if p["kind"] == "root"]
    splits = [(r["word"], r.get("split")) for p in rp for r in p["words"]]
    spelled = sum(1 for w, s in splits if spells(w, s))
    no_action = [p["id"] for p in rp if not (p.get("action_zh") or "").strip()]
    small = [p["id"] for p in rp if len(p["words"]) < 3]
    sem_labels = {p.get("domain") for p in doc["piles"] if p["kind"] == "semantic"}
    err, n = review_error()
    ok = (not multi and not extra and cov >= 95.0 and spelled == len(splits) and not no_action and not small
          and len(sem_labels) <= 30 and err is not None and n >= 50 and err <= 10.0)
    print(json.dumps({"bank_words": len(words), "placed": sum(1 for w in words if w in seen), "coverage_pct": round(cov, 2),
                      "in_more_than_one_pile": len(multi), "not_in_bank": len(extra), "piles": len(doc["piles"]),
                      "root_piles": len(rp), "root_pile_words": len(splits), "root_splits_spell_pct": round(100.0 * spelled / max(len(splits), 1), 2),
                      "root_piles_without_action_zh": len(no_action), "root_piles_under_3": len(small),
                      "semantic_labels": len(sem_labels), "review_rows": n,
                      "review_error_pct": None if err is None else round(err, 1), "ok": ok}))
    return 0 if ok else 1


def cmd_sample(a):
    """Print a seeded random sample (C.3) as review-table rows, verdict column left for the reviewer."""
    doc = json.loads(TAXO.read_text(encoding="utf-8"))
    where = {r["word"]: (p, r) for p in doc["piles"] for r in p["words"]}
    rnd = random.Random(a.seed)
    for i, w in enumerate(rnd.sample(sorted(where), a.n), 1):
        p, r = where[w]
        s = r.get("split")
        sp = "+".join((s.get("prefix") or []) + [s["root"]] + (s.get("suffix") or [])) if s else "-"
        print(f"| {i} | {w} | {sp} | {p['id']} | ? | |")
    return 0


def cmd_rootmap(a):
    """D.1: root piles -> cities on a phyllotaxis spiral (video roots first, then by size), prefix rails, embedded
    in templates/rootmap.html via gen.embed.  Also writes the D.2 voice line lists (English words, Chinese actions)."""
    import math
    sys.path.insert(0, str(ROOT / "bin"))
    from gen import embed
    from next import load_piles
    piles, gloss = load_piles()
    rp = [p for p in piles if p["kind"] == "root"]
    cities, golden = [], math.pi * (3 - math.sqrt(5))
    for i, p in enumerate(rp):
        r, t = 46 * math.sqrt(i + 0.6), i * golden
        words = []
        for w in p["words"]:
            g = gloss.get(w["word"], {})
            sp = w["split"]
            words.append({"w": w["word"], "p": sp.get("prefix") or [], "r": sp["root"], "s": sp.get("suffix") or [],
                          "d": (w.get("direction") or {}).get("prefix"), "ipa": g.get("ipa", ""), "zh": g.get("gloss_zh", "")})
        cities.append({"id": p["id"], "root": p["root"], "meaning": p.get("root_meaning", ""), "zh": p["action_zh"],
                       "en": p.get("action_en", ""), "x": round(r * math.cos(t), 1), "y": round(r * math.sin(t), 1),
                       "n": len(words), "words": words})
    # rails: one per direction prefix, through every city that has a word with it, nearest-neighbour order
    rails = {}
    for ci, c in enumerate(cities):
        for w in c["words"]:
            if w["d"] and ci not in rails.setdefault(w["d"], []):
                rails[w["d"]].append(ci)
    lines = []
    for d, idx in sorted(rails.items(), key=lambda kv: -len(kv[1])):
        if len(idx) < 2:
            continue
        rest, path = set(idx[1:]), [idx[0]]
        while rest:
            last = cities[path[-1]]
            nxt = min(rest, key=lambda j: (cities[j]["x"] - last["x"]) ** 2 + (cities[j]["y"] - last["y"]) ** 2)
            path.append(nxt); rest.discard(nxt)
        lines.append({"prefix": d, "means": PREFIX.get(d, ("",))[0], "cities": path})
    doc = {"source": "data/stem-taxonomy.json (plan 04 C)", "cities": cities, "rails": lines}
    tpl = (ROOT / "templates" / "rootmap.html").read_text(encoding="utf-8")
    Path(a.out).write_text(embed(tpl, doc), encoding="utf-8")
    en = sorted({w["w"] for c in cities for w in c["words"]})
    zh = [c["zh"] for c in cities]
    (ROOT / "lab" / "tts").mkdir(exist_ok=True)   # gitignored; bin/tts-en.cjs + bin/tts.py --lines read these on c16
    (ROOT / "lab" / "tts" / "rootmap-en.json").write_text(json.dumps(en, indent=0) + "\n", encoding="utf-8")
    (ROOT / "lab" / "tts" / "rootmap-zh.json").write_text(json.dumps(zh, ensure_ascii=False, indent=0) + "\n", encoding="utf-8")
    print(f"rootmap: {a.out} {Path(a.out).stat().st_size} bytes; {len(cities)} cities, {sum(c['n'] for c in cities)} words, "
          f"{len(lines)} rails; voice lines en={len(en)} zh={len(zh)} -> lab/tts/rootmap-{{en,zh}}.json")
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("bank", help="build or check data/gaokao3500.json")
    b.add_argument("--src", help="local 3500.txt (default: clone the pinned commit)")
    b.add_argument("--out", default=str(BANK))
    b.add_argument("--check", action="store_true")
    sp = sub.add_parser("split", help="C.1 LLM split pass -> data/stem-splits.json")
    sp.add_argument("--batch", type=int, default=200)
    sp.add_argument("--jobs", type=int, default=6)
    sp.add_argument("--effort", default="medium")
    sp.add_argument("--only", help="comma list: redo just these words")
    sub.add_parser("piles", help="C.2 splits -> data/stem-taxonomy.json")
    sub.add_parser("families", help="owner 11-30 00:12Z: + verified derivational-family and compound piles (coverage toward 50 pct)")
    sub.add_parser("tree", help="owner 11-30 00:26Z: balanced tree -> data/stem-tree.json (exploration path, full coverage)")
    ck = sub.add_parser("check", help="C gate")
    ck.add_argument("path", nargs="?", default=str(TAXO))
    sm = sub.add_parser("sample", help="C.3 review sample rows")
    sm.add_argument("--n", type=int, default=50)
    sm.add_argument("--seed", type=int, default=4)
    rm = sub.add_parser("rootmap", help="D.1 map page lab/rootmap.html")
    rm.add_argument("--out", default=str(ROOT / "lab" / "rootmap.html"))
    a = ap.parse_args()
    if a.cmd != "bank":
        return {"split": cmd_split, "piles": cmd_piles, "families": cmd_families, "tree": cmd_tree, "check": cmd_check, "sample": cmd_sample,
                "rootmap": cmd_rootmap}[a.cmd](a)
    src = read_src(a.src or fetch_src())
    if a.check:
        return check(a.out, src)
    rows, merged = build(src)
    doc = {"source": {"repo": SRC_REPO, "sha": SRC_SHA, "file": SRC_FILE, "licence": LICENCE},
           "fields": "word, ipa, pos[], gloss_zh, alt[]?, forms[]?, head? (raw head line when it differs)",
           "count": len(rows), "words": rows}
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(doc, ensure_ascii=False, indent=0) + "\n", encoding="utf-8")
    print(f"{a.out}: {len(rows)} words ({merged} same-word blocks merged)")
    return 0


if __name__ == "__main__":
    sys.exit(main())

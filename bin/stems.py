#!/usr/bin/env python3
"""Gaokao word bank and stem taxonomy (plan 04).

  stems.py bank [--src 3500.txt] [--out data/gaokao3500.json]   build the word bank
  stems.py bank --check                                         check the built bank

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


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("bank", help="build or check data/gaokao3500.json")
    b.add_argument("--src", help="local 3500.txt (default: clone the pinned commit)")
    b.add_argument("--out", default=str(BANK))
    b.add_argument("--check", action="store_true")
    a = ap.parse_args()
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

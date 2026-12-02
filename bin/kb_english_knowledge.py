#!/usr/bin/env python3
"""Build kb/english/knowledge.jsonl, kb/english/textbooks.jsonl and kb/english/syllabi.jsonl (plan 11 Phase B).

Tree = the national high-school English curriculum standard (2017 ed., 2020 rev.).  The standard's content has six
elements (themes, text types, language knowledge, cultural knowledge, language skills, learning strategies); the
modules here follow them, regrouped by what the Beijing written paper + listening/speaking test examine:
module -> unit -> point.  Id = english.K.<module>.<unit>.<point>.
`level` = the standard's verb mapped to know / understand / master / apply (know, recognise -> know; understand,
infer -> understand; use accurately in context -> master; produce / express / write -> apply).
`exam_level` = the level the Beijing paper examines it at (null = not examined in the 2016-2025 Beijing papers measured
in hskb english/items: shape counted per year), source in `exam_level_src`.  `weight` stays null until plan 11 E.2 tags
the 10 Beijing papers.
`textbooks.jsonl`: one section per unit of the two editions used in Beijing districts -- PEP 2019 (7 books: compulsory
1-3, selective compulsory 1-4, 35 units + the welcome unit) and BNU / beishida 2019 (7 books, units 1-12 + 7-9) --
mapped onto points by the unit's measured contents: theme (themes module), grammar ("Discovering / Using structures"
PEP, "Focus on Language" BNU, cross-checked with each book's Grammar appendix), writing task, plus the skills every
unit trains.  Unit titles, grammar and writing tasks were read from the MinerU OCR of the official e-textbooks
(kb/english/ocr/tb-*/auto/*.md, the unit opener "In this unit, you will" + the contents table).

    python3 bin/kb_english_knowledge.py     # writes the three files into $KB_DIR/english (default study/kb/english)
"""
import json
import os
from pathlib import Path

KB = Path(os.environ.get("KB_DIR") or Path(__file__).resolve().parents[1] / "kb")

STD = "curriculum standard 2017 ed. 2020 rev."
EXAM_SRC = ("Beijing English paper shape 2016-2025 measured in hskb english/items (2021+: grammar-in-text fill 10 "
            "blanks / cloze 10 / reading 14 + 4 open / seven-choose-five 5 / writing; listening-speaking computer test "
            "50 points separate) + BEEA 2021 exam-explanation revision note")

L = {"K": "know", "U": "understand", "M": "master", "A": "apply"}
# (module, name, name_en, [(unit, name, name_en, [(point name, name_en, level, examined)])])
TREE = [
    ("1", "主题语境", "Thematic contexts (the standard's three theme groups)", [
        ("1", "人与自我", "Man and self", [
            ("学校生活与个人成长", "school life and personal growth", "U", True),
            ("健康生活、体育与健身", "healthy living, sports and fitness", "U", True),
            ("做人与做事（品格、成功、逆境）", "character, success and adversity", "U", True),
            ("职业规划与生涯", "careers and planning a future", "U", True)]),
        ("2", "人与社会", "Man and society", [
            ("人际关系与沟通", "relationships and communication", "U", True),
            ("文学、艺术、音乐与体育", "literature, art, music and performance", "U", True),
            ("历史、社会与文化（节日、遗产、跨文化）", "history, society and culture: festivals, heritage, cross-cultural", "U", True),
            ("科学与技术（互联网、创新、太空）", "science and technology: internet, innovation, space", "U", True),
            ("语言学习与世界语言", "language learning and the languages of the world", "U", True),
            ("媒体、教育与社会热点", "media, education and social issues", "U", True)]),
        ("3", "人与自然", "Man and nature", [
            ("自然生态与野生动物保护", "nature, ecology and wildlife protection", "U", True),
            ("环境保护与绿色生活", "environmental protection and green living", "U", True),
            ("自然灾害与安全急救", "natural disasters, safety and first aid", "U", True),
            ("地理旅行与宇宙探索", "geography, travel and exploring the universe and sea", "U", True)]),
    ]),
    ("2", "语言知识", "Language knowledge", [
        ("1", "词汇", "Vocabulary", [
            ("课标词汇（约3000词）的音形义", "curriculum vocabulary (about 3000 words): form, sound and meaning", "K", True),
            ("构词法（派生、合成、转化）", "word formation: derivation, compounding, conversion", "M", True),
            ("词语搭配与短语动词", "collocations and phrasal verbs", "M", True),
            ("语境中推断词义", "inferring word meaning from context", "U", True)]),
        ("2", "动词时态、语态与非谓语", "Verb tense, voice and non-finite forms", [
            ("一般与进行时态（含将来进行、过去将来）", "simple and progressive tenses incl. future progressive and past future", "M", True),
            ("完成时态（含现在完成进行、过去完成）", "perfect tenses incl. present perfect continuous and past perfect", "M", True),
            ("被动语态（各时态被动）", "the passive in all tenses", "M", True),
            ("动词-ing形式", "the -ing form as subject, object, attribute, adverbial, complement", "M", True),
            ("过去分词", "the past participle as attribute, complement, predicative, adverbial", "M", True),
            ("动词不定式", "the infinitive as subject, object, attribute, adverbial, predicative", "M", True),
            ("情态动词", "modal verbs", "M", True)]),
        ("3", "从句与句子结构", "Clauses and sentence structure", [
            ("基本句型与句子成分", "basic sentence patterns and sentence elements", "M", True),
            ("限制性与非限制性定语从句", "restrictive and non-restrictive relative clauses", "M", True),
            ("名词性从句（主语、宾语、表语、同位语）", "noun clauses: subject, object, predicative, appositive", "M", True),
            ("状语从句与连接词", "adverbial clauses and conjunctions", "M", True),
            ("特殊句式（反义疑问、省略、倒装、强调、it 句型）", "special patterns: tag questions, ellipsis, inversion, emphasis, it-structures", "M", True),
            ("直接引语与间接引语", "direct and indirect speech", "M", True),
            ("长难句分析", "analysing long sentences", "U", True)]),
        ("4", "词类与短语", "Word classes and phrases", [
            ("名词短语、形容词短语与副词短语", "noun, adjective and adverb phrases", "M", True),
            ("冠词、代词（含不定代词）", "articles and pronouns incl. indefinite pronouns", "M", True),
            ("形容词、副词与介词短语", "adjectives, adverbs and prepositional phrases", "M", True)]),
        ("5", "语音与语篇知识", "Pronunciation and discourse knowledge", [
            ("语音、重音、语调与连读", "sounds, stress, intonation and linking", "K", True),
            ("语篇衔接与连贯（衔接词、指代）", "cohesion and coherence: linkers and reference", "U", True),
            ("语用：得体的交际用语", "pragmatics: fitting functional language", "M", True)]),
    ]),
    ("3", "语言技能", "Language skills", [
        ("1", "听", "Listening", [
            ("听取主旨与细节信息", "listening for gist and detail", "M", True),
            ("听后推断说话人意图与态度", "inferring speakers' intention and attitude", "M", True)]),
        ("2", "说", "Speaking", [
            ("朗读与模仿", "reading aloud and imitation", "A", True),
            ("口头表达（描述、观点、建议、请求等功能）", "oral expression: describe, give opinions, suggest, request", "A", True),
            ("转述与回答问题", "retelling and answering questions", "A", True)]),
        ("3", "读", "Reading", [
            ("理解主旨大意", "main idea of a text", "M", True),
            ("理解具体信息与细节", "specific information and detail", "M", True),
            ("推理判断与作者观点态度", "inference; the writer's view and attitude", "M", True),
            ("语篇结构与段落衔接（七选五）", "text structure; restoring sentences (seven-choose-five)", "M", True),
            ("完形填空：语境中的词义与逻辑", "cloze: word meaning and logic in context", "M", True),
            ("语篇语法填空", "grammar in a text: fill one word per blank", "M", True),
            ("阅读表达（回答问题、观点表达）", "reading and expression: short answers and opinion", "A", True)]),
        ("4", "看与写", "Viewing and writing", [
            ("看：理解图片、视频与多模态语篇", "viewing: pictures, video and multimodal texts", "U", False),
            ("应用文写作（书信、邮件、通知、倡议）", "practical writing: letters, emails, notices, proposals", "A", True),
            ("记叙文写作（故事、经历、续写）", "narrative writing: stories, experiences, continuing a story", "A", True),
            ("说明与报告写作（介绍、调查报告、新闻报道、简历）", "expository writing: introductions, survey and news reports, CV", "A", True),
            ("议论文写作（观点、利弊、评论）", "argumentative writing: opinion, for and against, reviews", "A", True),
            ("概要写作与文本改写", "summary writing and rewriting texts", "A", False)]),
    ]),
    ("4", "文化知识与学习策略", "Cultural knowledge and learning strategies", [
        ("1", "文化知识", "Cultural knowledge", [
            ("中外文化比较与跨文化意识", "comparing Chinese and foreign cultures; intercultural awareness", "U", True),
            ("用英语讲中国故事", "telling China's stories in English", "A", True),
            ("英语文学作品欣赏（诗歌、小说、戏剧）", "appreciating English literature: poems, fiction, drama", "U", False),
            ("英语的变体（英式与美式英语）", "varieties of English: British and American", "K", False)]),
        ("2", "学习策略", "Learning strategies", [
            ("元认知与认知策略（预测、略读、扫读、记笔记）", "metacognitive and cognitive strategies: predict, skim, scan, take notes", "U", False),
            ("交际与情感策略", "communicative and affective strategies", "U", False)]),
    ]),
]

PREREQ = {
    "2.2.2": ["2.2.1"], "2.2.3": ["2.2.1", "2.2.2"], "2.2.5": ["2.2.3"], "2.2.4": ["2.3.1"], "2.2.6": ["2.3.1"],
    "2.3.2": ["2.3.1"], "2.3.3": ["2.3.1"], "2.3.4": ["2.3.1"], "2.3.7": ["2.3.2", "2.3.3", "2.3.4", "2.2.4", "2.2.6"],
    "2.3.6": ["2.2.1", "2.2.2"], "3.3.6": ["2.2.1", "2.2.3", "2.3.2", "2.3.3"], "3.3.5": ["2.1.1", "2.1.4"],
    "3.3.4": ["2.5.2"], "3.3.3": ["3.3.1", "3.3.2"], "3.3.7": ["3.3.2"], "3.2.3": ["3.1.1"],
    "3.4.2": ["2.3.1"], "3.4.3": ["2.3.1"], "3.4.4": ["2.3.1"], "3.4.5": ["2.5.2", "3.3.1"], "3.4.6": ["3.3.1"],
}

# groups used by the section map (short names -> points)
G = {
    # themes
    "school": ["1.1.1"], "health": ["1.1.2"], "character": ["1.1.3"], "career": ["1.1.4"],
    "relations": ["1.2.1"], "arts": ["1.2.2"], "culture": ["1.2.3", "4.1.1"], "scitech": ["1.2.4"], "lang": ["1.2.5"],
    "media": ["1.2.6"], "wildlife": ["1.3.1"], "env": ["1.3.2"], "disaster": ["1.3.3"], "travel": ["1.3.4"],
    "lit": ["1.2.2", "4.1.3"],
    # grammar
    "prog": ["2.2.1"], "perf": ["2.2.2"], "pass": ["2.2.3"], "ing": ["2.2.4"], "pp": ["2.2.5"], "inf": ["2.2.6"],
    "modal": ["2.2.7"], "basic": ["2.3.1"], "rel": ["2.3.2"], "noun": ["2.3.3"], "adv": ["2.3.4"], "special": ["2.3.5"],
    "speech": ["2.3.6"], "long": ["2.3.7"], "phr": ["2.4.1"], "art": ["2.4.2"], "adj": ["2.4.3"],
    "wf": ["2.1.2"], "coll": ["2.1.3"], "var": ["4.1.4"],
    # writing kinds
    "w_prac": ["3.4.2"], "w_narr": ["3.4.3"], "w_expo": ["3.4.4"], "w_arg": ["3.4.5"], "w_sum": ["3.4.6"],
}
# every unit trains these (listening, speaking, reading strategies, viewing, vocabulary in context, cohesion) and the
# three exam-format skills: measured in all 14 books -- "complete the passage with the correct form(s)" (grammar fill)
# 2-22 per book, word-choice-in-context passages (cloze), and texts with sentences / parts restored (structure)
EVERY = ["2.1.1", "2.1.4", "2.5.1", "2.5.2", "2.5.3", "3.1.1", "3.1.2", "3.2.2", "3.3.1", "3.3.2", "3.3.3", "3.3.4",
         "3.3.5", "3.3.6", "4.2.1", "4.2.2"]

# (book, unit, title, [groups]) -- measured from the OCR (see module doc); PEP unit numbers follow the book
PEP_BOOKS = {"bx1": "compulsory 1", "bx2": "compulsory 2", "bx3": "compulsory 3", "xb1": "selective compulsory 1",
             "xb2": "selective compulsory 2", "xb3": "selective compulsory 3", "xb4": "selective compulsory 4"}
PEP = [
    ("bx1", "0", "Welcome Unit", ["school", "basic", "w_expo"]),
    ("bx1", "1", "Teenage Life", ["school", "phr", "w_prac"]),
    ("bx1", "2", "Travelling Around", ["travel", "prog", "w_expo"]),
    ("bx1", "3", "Sports and Fitness", ["health", "special", "w_expo"]),
    ("bx1", "4", "Natural Disasters", ["disaster", "rel", "w_sum"]),
    ("bx1", "5", "Languages Around the World", ["lang", "culture", "rel", "w_expo"]),
    ("bx2", "1", "Cultural Heritage", ["culture", "rel", "w_expo"]),
    ("bx2", "2", "Wildlife Protection", ["wildlife", "pass", "w_prac"]),
    ("bx2", "3", "The Internet", ["scitech", "pass", "perf", "w_prac"]),
    ("bx2", "4", "History and Traditions", ["culture", "pp", "w_narr"]),
    ("bx2", "5", "Music", ["arts", "pp", "w_arg"]),
    ("bx3", "1", "Festivals and Celebrations", ["culture", "ing", "w_narr"]),
    ("bx3", "2", "Generosity", ["character", "ing", "w_arg"]),
    ("bx3", "3", "Diverse Cultures", ["culture", "special", "w_expo"]),
    ("bx3", "4", "Space Exploration", ["scitech", "travel", "inf", "w_arg"]),
    ("bx3", "5", "The Value of Money", ["lit", "modal", "w_narr"]),
    ("xb1", "1", "People of Achievement", ["character", "rel", "w_narr"]),
    ("xb1", "2", "Looking into the Future", ["scitech", "prog", "w_arg"]),
    ("xb1", "3", "Fascinating Parks", ["travel", "env", "ing", "w_expo"]),
    ("xb1", "4", "Body Language", ["relations", "culture", "ing", "w_expo"]),
    ("xb1", "5", "Working the Land", ["env", "scitech", "noun", "w_arg"]),
    ("xb2", "1", "Science and Scientists", ["scitech", "character", "noun", "w_arg"]),
    ("xb2", "2", "Bridging Cultures", ["culture", "noun", "w_arg"]),
    ("xb2", "3", "Food and Culture", ["culture", "health", "perf", "pass", "w_expo"]),
    ("xb2", "4", "Journey Across a Vast Land", ["travel", "pp", "ing", "w_prac"]),
    ("xb2", "5", "First Aid", ["disaster", "health", "pp", "ing", "w_narr"]),
    ("xb3", "1", "Art", ["arts", "inf", "w_prac"]),
    ("xb3", "2", "Healthy Lifestyle", ["health", "inf", "w_narr"]),
    ("xb3", "3", "Environmental Protection", ["env", "speech", "w_expo"]),
    ("xb3", "4", "Adversity and Courage", ["character", "perf", "w_arg"]),
    ("xb3", "5", "Poems", ["lit", "rel", "w_narr"]),
    ("xb4", "1", "Science Fiction", ["scitech", "lit", "pass", "w_narr"]),
    ("xb4", "2", "Iconic Attractions", ["travel", "wildlife", "pp", "w_expo"]),
    ("xb4", "3", "Sea Exploration", ["scitech", "travel", "inf", "w_arg"]),
    ("xb4", "4", "Sharing", ["relations", "character", "phr", "w_narr"]),
    ("xb4", "5", "Launching Your Career", ["career", "long", "w_prac"]),
]
BNU_BOOKS = {"bx1": "compulsory 1", "bx2": "compulsory 2", "bx3": "compulsory 3", "xb1": "selective compulsory 1",
             "xb2": "selective compulsory 2", "xb3": "selective compulsory 3", "xb4": "selective compulsory 4"}
BNU = [
    ("bx1", "1", "Life Choices", ["school", "inf", "adj", "w_prac"]),
    ("bx1", "2", "Sports and Fitness", ["health", "rel", "art", "w_narr"]),
    ("bx1", "3", "Celebrations", ["culture", "pass", "coll", "w_narr"]),
    ("bx2", "4", "Information Technology", ["scitech", "prog", "wf", "w_expo"]),
    ("bx2", "5", "Humans and Nature", ["disaster", "env", "rel", "wf", "w_expo"]),
    ("bx2", "6", "The Admirable", ["character", "rel", "w_arg"]),
    ("bx3", "7", "Art", ["arts", "noun", "wf", "w_prac"]),
    ("bx3", "8", "Green Living", ["env", "ing", "pp", "w_expo"]),
    ("bx3", "9", "Learning", ["school", "lang", "ing", "inf", "w_arg"]),
    ("xb1", "1", "Relationships", ["relations", "perf", "w_prac"]),
    ("xb1", "2", "Success", ["character", "ing", "art", "w_narr"]),
    ("xb1", "3", "Conservation", ["env", "wildlife", "rel", "coll", "w_arg"]),
    ("xb2", "4", "Humour", ["relations", "prog", "adj", "w_narr"]),
    ("xb2", "5", "Education", ["school", "media", "pp", "coll", "w_expo"]),
    ("xb2", "6", "The Media", ["media", "special", "modal", "w_arg"]),
    ("xb3", "7", "Careers", ["career", "pp", "special", "w_prac"]),
    ("xb3", "8", "Literature", ["lit", "prog", "w_narr"]),
    ("xb3", "9", "Human Biology", ["health", "scitech", "perf", "coll", "w_sum"]),
    ("xb4", "10", "Connections", ["relations", "pass", "var", "w_expo"]),
    ("xb4", "11", "Conflict and Compromise", ["relations", "modal", "w_arg"]),
    ("xb4", "12", "Innovation", ["scitech", "adj", "w_expo"]),
]
TOC_SRC = {"pep": "PEP 2019 high-school English, unit opener + contents table + Grammar appendix, read from the MinerU "
                  "OCR of the official e-textbook (kb/english/ocr/tb-pep-*); writing task = the unit opener's 'write ...'",
           "bnu": "BNU (beishida) 2019 high-school English, unit opener ('In this unit, you will: learn to use ...') + "
                  "contents table ('Focus on Language', 'Writing Workshop'), read from the MinerU OCR of the official "
                  "e-textbook (kb/english/ocr/tb-bnu-*)"}

# what each syllabus document is and whether it exists (B.3, measured by web search 2026-12-02 + the items' shape)
SYLLABI = [
    {"id": "cs-2017-2020", "title": "Curriculum standard for high-school English, 2017 ed., 2020 rev. (MOE)",
     "role": "teaching syllabus", "status": "current",
     "used_for": "tree (six content elements: themes, text types, language knowledge, culture, skills, strategies), level"},
    {"id": "bj-kaoshi-shuoming-2021", "title": "Beijing gaokao exam explanation (kaoshi shuoming), English, 2021 revision (BEEA)",
     "role": "exam specification", "status": "exists (2021 revision note published; full text not fetched)",
     "used_for": "exam_level, paper blocks",
     "note": "revision note: knowledge-use part 1 changed from single-sentence multiple choice to a grammar-in-text fill "
             "(one word per blank, with or without a given word); the rest kept stable.  Copy of the note: "
             "docin.com p-3694000857"},
    {"id": "bj-tingshuo-2021", "title": "Beijing English listening and speaking computer-based test (tingshuo jikao), from the 2021 cohort",
     "role": "exam specification", "status": "current",
     "note": "50 points, taken twice (December, March), the higher score counts; the written paper is 100 points "
             "(was 120 in 2020, 150 with listening in 2016-2019).  No public papers or audio (Phase C source "
             "bj-tingshuo = unavailable)"},
    {"id": "bj-paper-shape", "title": "Beijing English written paper shape 2016-2025 (measured from hskb english/items)",
     "role": "exam evidence", "status": "measured",
     "note": "2016-2017: listening 20 / single choice 15 / cloze 20 / reading 15 / seven-choose-five 5 / writing 2 "
             "(150 points); 2018: same without listening; 2019-2020: grammar fill 10 / cloze 20 / reading 15 / "
             "seven-choose-five 5 / writing 2; 2021-2025: cloze 10 (15 points) / grammar fill 10 (15) / reading 14 "
             "choice + 4 open reading-expression items / seven-choose-five 5 (10) / writing 1 (20) = 100 points"},
    {"id": "bj-xueye-2024", "title": "Beijing academic level exam implementation measures (MEC, 2024-09)",
     "role": "exam regulation", "status": "current (later cohort)",
     "note": "foreign language 90 min, 100 points: written 60 min 75 points (city) + listening 30 min 25 points "
             "(district, school-run).  Applies to the academic level (hekao) exam, not the gaokao paper; re-measure "
             "before tagging that cohort"},
    {"id": "gkpj-2019", "title": "China gaokao evaluation system (MOE National Education Examinations Authority, 2019)",
     "role": "exam framework", "status": "current", "used_for": "context"},
    {"id": "moe-dagang", "title": "National gaokao exam syllabus (kaoshi dagang) and its explanation (MOE NEEA)",
     "role": "exam syllabus", "status": "discontinued",
     "note": "NEEA stopped issuing it after the 2019/2020 cycle; Beijing writes its own paper"},
]


def build():
    rows, keys = [], {}
    for m, mname, men, units in TREE:
        rows.append({"id": f"english.K.{m}", "name": mname, "name_en": men, "parent": None, "level": None})
        for u, uname, uen, points in units:
            rows.append({"id": f"english.K.{m}.{u}", "name": uname, "name_en": uen, "parent": f"english.K.{m}", "level": None})
            for p, (pname, pen, lv, ex) in enumerate(points, 1):
                k = f"{m}.{u}.{p}"
                r = {"id": f"english.K.{k}", "name": pname, "name_en": pen, "parent": f"english.K.{m}.{u}", "level": L[lv],
                     "level_src": STD, "exam_level": L[lv] if ex else None, "exam_level_src": EXAM_SRC if ex else None,
                     "weight": None, "prereq": [f"english.K.{x}" for x in PREREQ.get(k, [])], "textbook": []}
                rows.append(r); keys[k] = r
    bad = [f"{k}->{x}" for k, xs in PREREQ.items() for x in [k] + xs if x not in keys]
    assert not bad, f"PREREQ names unknown points: {bad}"

    def pts(groups):
        out = []
        for g in groups:
            for p in G.get(g, [g]):
                assert p in keys, f"unknown point {p} (group {g})"
                if p not in out:
                    out.append(p)
        return out

    secs = []
    for ed, books, units in (("pep", PEP_BOOKS, PEP), ("bnu", BNU_BOOKS, BNU)):
        for book, unit, title, groups in units:
            ps = pts(groups) + [p for p in EVERY if p not in pts(groups)]
            sec = f"u{unit}"
            secs.append({"edition": ed, "book": book, "book_en": books[book], "chapter": unit, "section": sec,
                         "title": title, "knowledge": [f"english.K.{p}" for p in ps], "toc_src": TOC_SRC[ed]})
            for p in ps:
                keys[p]["textbook"].append({"edition": ed, "book": book, "chapter": unit, "section": sec})
    # points the textbooks teach outside unit openers: the BNU 'Learning to Learn' + PEP workbook/appendix strands
    for ed, book, sec, title, ps in (
            ("pep", "bx1", "appendix.grammar", "Grammar appendix: phrases, tenses, tag questions, relative clauses",
             ["2.4.1", "2.2.1", "2.3.5", "2.3.2", "2.5.1"]),
            ("pep", "xb4", "appendix.grammar", "Grammar appendix: passive, past participle, infinitive, phrases, long sentences",
             ["2.2.3", "2.2.5", "2.2.6", "2.4.1", "2.3.7"]),
            ("bnu", "bx1", "l2l", "Learning to Learn: A New Start for English", ["4.2.1", "4.2.2", "3.4.1"]),
            ("bnu", "bx3", "l2l", "Learning to Learn: Public Speaking", ["3.2.1", "3.2.2", "3.2.3", "4.2.2"]),
            ("pep", "xb2", "reading.expression", "Reading for writing: answering questions on a text",
             ["3.3.7", "3.2.3", "4.1.2"]),
            ("bnu", "xb2", "adverbial", "Sentence Builder: linking expressions and adverbial clauses", ["2.3.4", "2.5.2"])):
        secs.append({"edition": ed, "book": book, "book_en": (PEP_BOOKS if ed == "pep" else BNU_BOOKS)[book],
                     "chapter": sec.split(".")[0], "section": sec, "title": title,
                     "knowledge": [f"english.K.{p}" for p in pts(ps)], "toc_src": TOC_SRC[ed]})
        for p in pts(ps):
            keys[p]["textbook"].append({"edition": ed, "book": book, "chapter": sec.split(".")[0], "section": sec})
    return rows, secs


def main():
    rows, secs = build()
    d = KB / "english"; d.mkdir(parents=True, exist_ok=True)
    for name, data in (("knowledge.jsonl", rows), ("textbooks.jsonl", secs), ("syllabi.jsonl", SYLLABI)):
        (d / name).write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in data), encoding="utf-8")
    pts = [r for r in rows if r["level"]]
    print(f"english: {len(rows)} rows ({len(pts)} points), {len(secs)} textbook sections, {len(SYLLABI)} syllabus docs -> {d}")


if __name__ == "__main__":
    main()

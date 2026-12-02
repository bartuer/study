#!/usr/bin/env python3
"""Build kb/chinese/knowledge.jsonl, kb/chinese/textbooks.jsonl and kb/chinese/syllabi.jsonl (plan 10 Phase B).

Tree = the national high-school Chinese (yuwen) curriculum standard (2017 ed., 2020 rev.).  The standard is organised
by 18 "learning task groups" and four core competences, not by a topic tree, so the modules here are the task groups
regrouped by what the Beijing paper examines: module -> unit (a task group or one exam block) -> point (an ability or
body of knowledge the standard names).  Id = chinese.K.<module>.<unit>.<point>.
`level` = the standard's verb mapped to know / understand / master / apply (accumulate, recite, know -> know;
understand, grasp the content -> understand; analyse, appreciate, evaluate -> master; write, express, use in a real
situation -> apply).  `exam_level` = the level the Beijing paper examines (null = not examined in the 2020-2025 Beijing
papers by the BEEA analyses), source in `exam_level_src`.  `weight` stays null until plan 10 E.2 tags the 10 Beijing
papers.
`textbooks.jsonl` maps every text (lesson item) of the national unified edition (tongbian, PEP 2019) -- five books:
compulsory upper / lower, selective compulsory upper / middle / lower -- plus every unit learning task, every
whole-book reading unit and every activity unit onto the points.  Section id: u<unit>.<lesson>.<n> for a text,
u<unit>.task for the unit learning task, u<unit>.<activity> for an activity unit, gs.<n> for the end-of-book
classical poems for recitation.

    python3 bin/kb_chinese_knowledge.py     # writes the three files into $KB_DIR/chinese (default study/kb/chinese)
"""
import json
import os
from pathlib import Path

KB = Path(os.environ.get("KB_DIR") or Path(__file__).resolve().parents[1] / "kb")

STD = "curriculum standard 2017 ed. 2020 rev."
EXAM_SRC = ("curriculum standard 2017/2020 + Beijing Chinese exam explanation (kaoshi shuoming, last 2021 ed.) + "
            "BEEA paper analyses 2020-2025 + China gaokao evaluation system 2019")

L = {"K": "know", "U": "understand", "M": "master", "A": "apply"}
# (module, name, name_en, [(unit, name, name_en, [(point name, name_en, level, examined)])]); examined: True / False
TREE = [
    ("1", "语言积累、梳理与运用", "Language accumulation, sorting and use", [
        ("1", "语言基础知识", "Basic language knowledge", [
            ("现代汉语字音", "standard pronunciation of characters", "K", True),
            ("现代汉语字形（规范汉字）", "standard written forms of characters", "K", True),
            ("实词与成语的理解和使用", "content words and idioms in context", "M", True),
            ("虚词（关联词）的用法", "function words and connectives", "M", True),
            ("句子结构与病句辨析", "sentence structure; spotting faulty sentences", "M", True),
            ("标点符号的规范使用", "standard punctuation", "U", True)]),
        ("2", "语言表达与修辞", "Expression and rhetoric", [
            ("常见修辞手法的辨识与效果", "rhetorical devices and their effect", "M", True),
            ("语句衔接与语段连贯", "cohesion and coherence of sentences", "M", True),
            ("语言表达简明、得体、准确", "concise, fitting and precise expression", "A", True),
            ("句式变换与仿写", "rewriting sentence patterns; imitation", "A", True)]),
        ("3", "词语积累与词语解释", "Vocabulary accumulation and explanation (task group)", [
            ("丰富词语积累", "enlarging vocabulary", "K", True),
            ("古今词义的联系与区别", "ancient versus modern word meanings", "U", True),
            ("词义辨析与词语使用", "distinguishing near-synonyms; word choice", "M", True)]),
        ("4", "逻辑的力量", "The power of logic (task group)", [
            ("发现潜藏的逻辑谬误", "detecting hidden logical fallacies", "U", True),
            ("运用有效的推理形式", "valid forms of inference", "M", True),
            ("采用合理的论证方法", "sound methods of argument", "A", True)]),
    ]),
    ("2", "实用类与论述类文本阅读（多文本阅读）", "Practical and argumentative reading (multi-text reading)", [
        ("1", "信息类文本阅读", "Informational texts", [
            ("筛选、整合文本信息", "selecting and integrating information", "M", True),
            ("理解重要概念与语句含义", "key concepts and sentences", "U", True),
            ("推断与概括（多文本比较）", "inference and summary across texts", "M", True),
            ("图表等非连续性文本的阅读", "reading charts and non-continuous texts", "U", True)]),
        ("2", "实用性阅读与交流", "Practical reading and communication (task group)", [
            ("新闻、通讯与报告文学的阅读", "news, features and reportage", "U", True),
            ("演讲词与人物通讯的阅读", "speeches and profiles of people", "U", False),
            ("实用文写作（调查报告、人物志、倡议等）", "practical writing: survey report, profile, proposal", "A", False)]),
        ("3", "思辨性阅读与表达", "Critical reading and expression (task group)", [
            ("把握论点、论据与论证思路", "thesis, evidence and line of argument", "M", True),
            ("评价观点与论证的合理性", "evaluating views and arguments", "M", True),
            ("马克思主义经典与学术论著研读", "reading Marxist classics and scholarly works", "U", False)]),
        ("4", "科学与文化论著研习", "Scientific and cultural treatises (task group)", [
            ("科普与科学论文的阅读", "popular science and scientific papers", "U", True),
            ("文化论述的阅读（建筑、诗学等）", "cultural essays (architecture, poetics)", "U", True)]),
    ]),
    ("3", "文学阅读与写作", "Literary reading and writing", [
        ("1", "现当代散文", "Modern prose", [
            ("理解词句的语境义", "meaning of words and sentences in context", "U", True),
            ("把握散文的情感与主旨", "feeling and theme of an essay", "M", True),
            ("分析散文的结构与写法", "structure and techniques of an essay", "M", True),
            ("鉴赏散文的语言风格", "appreciating the style of prose", "M", True)]),
        ("2", "小说", "Fiction", [
            ("分析小说人物形象", "character analysis", "M", True),
            ("梳理情节与叙事结构", "plot and narrative structure", "M", True),
            ("理解环境描写的作用", "role of setting", "U", True),
            ("探究小说主题与意蕴", "theme and meaning of a story", "M", True),
            ("外国小说的阅读与比较", "foreign fiction and comparison", "U", False)]),
        ("3", "现当代诗歌", "Modern poetry", [
            ("新诗的意象与情感", "images and feeling in modern poetry", "U", True),
            ("新诗的语言与节奏", "language and rhythm of modern poetry", "U", False)]),
        ("4", "戏剧", "Drama", [
            ("戏剧冲突与人物语言", "dramatic conflict and dialogue", "U", False),
            ("中外戏剧的鉴赏", "appreciating Chinese and foreign drama", "U", False)]),
    ]),
    ("4", "古诗文阅读与积累", "Classical prose and poetry", [
        ("1", "文言文阅读", "Classical prose", [
            ("常见文言实词的含义", "common classical content words", "M", True),
            ("常见文言虚词的用法", "common classical function words", "M", True),
            ("文言句式与词类活用", "classical sentence patterns; word-class shift", "M", True),
            ("理解并翻译文言语句", "understanding and translating classical sentences", "A", True),
            ("概括文意与分析作者观点", "summarising the text and the author's view", "M", True),
            ("古代文化常识", "classical cultural knowledge", "K", True)]),
        ("2", "古代诗歌鉴赏", "Classical poetry", [
            ("理解诗句内容与作者情感", "content and feeling of a poem", "U", True),
            ("鉴赏诗歌意象与意境", "images and mood of a poem", "M", True),
            ("鉴赏诗歌语言与表达技巧", "language and techniques of a poem", "M", True),
            ("比较阅读与探究诗歌意蕴", "comparing poems; deeper meaning", "M", True)]),
        ("3", "古诗文积累", "Recitation of classical texts", [
            ("名句名篇默写（课标推荐背诵篇目）", "reciting and writing out set passages", "K", True),
            ("在情境中运用古诗文名句", "using classical lines in a situation", "A", True)]),
        ("4", "中华传统文化经典研习", "Chinese classic texts (task group)", [
            ("《论语》等先秦诸子经典的理解", "the Analects and pre-Qin masters", "U", True),
            ("经典语句的阐释与思辨", "interpreting and debating classic sayings", "M", True)]),
    ]),
    ("5", "整本书阅读与研讨", "Whole-book reading", [
        ("1", "《乡土中国》", "From the Soil (Fei Xiaotong)", [
            ("把握《乡土中国》的核心概念", "key concepts of From the Soil", "U", False),
            ("学术著作的阅读方法", "how to read a scholarly book", "U", False)]),
        ("2", "《红楼梦》", "Dream of the Red Chamber", [
            ("《红楼梦》人物形象与关系", "characters and relations in the novel", "M", True),
            ("《红楼梦》情节与结构", "plot and structure of the novel", "U", True),
            ("《红楼梦》主题、语言与艺术特色", "theme, language and art of the novel", "M", True)]),
    ]),
    ("6", "写作", "Writing", [
        ("1", "微写作", "Short writing (wei xiezuo)", [
            ("微写作：说理（议论性短文）", "short argumentative writing", "A", True),
            ("微写作：抒情或描写（诗歌、抒情文字）", "short lyric or descriptive writing", "A", True),
            ("微写作：情境应用（推荐、介绍、建议）", "short situational writing: recommend, introduce", "A", True)]),
        ("2", "议论文写作", "Argumentative essay", [
            ("审题立意", "reading the prompt; choosing a thesis", "A", True),
            ("论证结构与论证方法", "structure and methods of argument", "A", True),
            ("联系现实的说理", "reasoning tied to current life", "A", True)]),
        ("3", "记叙文写作", "Narrative essay", [
            ("记叙文选材与构思", "choosing material; planning a narrative", "A", True),
            ("记叙与描写的表达", "narration and description", "A", True)]),
    ]),
    ("7", "语文实践活动", "Language practice activities", [
        ("1", "当代文化参与", "Contemporary cultural participation (task group)", [
            ("家乡文化生活调查与参与", "surveying and joining home-town cultural life", "A", False)]),
        ("2", "跨媒介阅读与交流", "Cross-media reading and communication (task group)", [
            ("认识多媒介与善用多媒介", "knowing and using media", "U", False),
            ("辨识媒介信息", "judging media information", "M", True)]),
        ("3", "革命传统作品研习", "Revolutionary tradition works (task group)", [
            ("革命传统作品的情感与时代精神", "feeling and spirit of revolutionary works", "U", False)]),
    ]),
]

# prerequisite edges (point -> points it builds on)
PREREQ = {
    "1.1.3": ["1.3.1"], "1.1.5": ["1.1.4"], "1.2.2": ["1.1.4"], "1.2.3": ["1.1.3", "1.2.2"], "1.3.3": ["1.3.1"],
    "1.4.2": ["1.4.1"], "1.4.3": ["1.4.2"],
    "2.1.3": ["2.1.1", "2.1.2"], "2.3.2": ["2.3.1", "1.4.1"], "2.4.1": ["2.1.1"],
    "3.1.2": ["3.1.1"], "3.1.3": ["3.1.2"], "3.1.4": ["3.1.1"],
    "3.2.4": ["3.2.1", "3.2.2", "3.2.3"], "3.3.1": ["3.1.1"],
    "4.1.3": ["4.1.1", "4.1.2"], "4.1.4": ["4.1.1", "4.1.2", "4.1.3"], "4.1.5": ["4.1.4"], "4.1.2": ["1.1.4"],
    "4.1.1": ["1.3.2"], "4.2.2": ["4.2.1"], "4.2.3": ["4.2.1", "1.2.1"], "4.2.4": ["4.2.2", "4.2.3"],
    "4.3.2": ["4.3.1"], "4.4.2": ["4.4.1", "2.3.1"],
    "5.2.3": ["5.2.1", "5.2.2"], "5.1.1": ["5.1.2"],
    "6.1.1": ["2.3.1"], "6.1.3": ["1.2.3"], "6.2.2": ["6.2.1", "2.3.1"], "6.2.3": ["6.2.2"], "6.3.2": ["6.3.1", "1.2.1"],
    "7.2.2": ["7.2.1", "2.1.1"],
}

# text-type -> points, used to map each textbook section
G = {
    "prose": ["3.1.1", "3.1.2", "3.1.3", "3.1.4"],
    "fiction": ["3.2.1", "3.2.2", "3.2.3", "3.2.4"],
    "foreign_fiction": ["3.2.5", "3.2.1", "3.2.4"],
    "poem": ["3.3.1", "3.3.2"],
    "drama": ["4.0"],  # placeholder, replaced below
    "wenyan": ["4.1.1", "4.1.2", "4.1.3", "4.1.4", "4.1.5"],
    "wenyan_hist": ["4.1.1", "4.1.4", "4.1.5", "4.1.6"],
    "shici": ["4.2.1", "4.2.2", "4.2.3", "4.3.1"],
    "news": ["2.2.1", "2.1.1"],
    "speech": ["2.2.2", "2.3.1"],
    "argue": ["2.3.1", "2.3.2"],
    "marx": ["2.3.3", "2.3.1"],
    "science": ["2.4.1", "2.1.1"],
    "culture": ["2.4.2", "2.1.2"],
    "classic": ["4.4.1", "4.4.2", "4.1.4"],
    "revolution": ["7.3.1"],
}
G["drama"] = ["3.4.1", "3.4.2"]

P = "pep"
BOOKS = {"bxs": "compulsory, upper volume", "bxx": "compulsory, lower volume", "xbs": "selective compulsory, upper volume",
         "xbz": "selective compulsory, middle volume", "xbx": "selective compulsory, lower volume"}

# (book, unit, lesson, title, [text types or point ids]); each text one row; lesson "task" = unit learning task
T = []


def add(book, unit, lesson, texts):
    for n, (title, kinds) in enumerate(texts, 1):
        T.append((book, unit, lesson, n, title, kinds))


# compulsory upper volume
add("bxs", "1", "1", [("沁园春·长沙", ["poem", "shici"])])
add("bxs", "1", "2", [("立在地球边上放号", ["poem"]), ("红烛", ["poem"]), ("*峨日朵雪峰之侧", ["poem"]), ("*致云雀", ["poem"])])
add("bxs", "1", "3", [("百合花", ["fiction", "revolution"]), ("*哦，香雪", ["fiction"])])
add("bxs", "2", "4", [("喜看稻菽千重浪——记首届国家最高科技奖获得者袁隆平", ["news"]), ("*心有一团火，温暖众人心", ["news"]),
                      ("*“探界者”钟扬", ["news"])])
add("bxs", "2", "5", [("以工匠精神雕琢时代品质", ["argue", "news"])])
add("bxs", "2", "6", [("芣苢", ["shici"]), ("插秧歌", ["shici"])])
add("bxs", "3", "7", [("短歌行", ["shici"]), ("*归园田居（其一）", ["shici"])])
add("bxs", "3", "8", [("梦游天姥吟留别", ["shici"]), ("登高", ["shici"]), ("*琵琶行并序", ["shici"])])
add("bxs", "3", "9", [("念奴娇·赤壁怀古", ["shici"]), ("*永遇乐·京口北固亭怀古", ["shici"]), ("*声声慢（寻寻觅觅）", ["shici"])])
add("bxs", "6", "10", [("劝学", ["wenyan", "argue"]), ("*师说", ["wenyan", "argue"])])
add("bxs", "6", "11", [("反对党八股（节选）", ["argue"])])
add("bxs", "6", "12", [("拿来主义", ["argue"])])
add("bxs", "6", "13", [("*读书：目的和前提", ["argue"]), ("*上图书馆", ["prose"])])
add("bxs", "7", "14", [("故都的秋", ["prose"]), ("*荷塘月色", ["prose"])])
add("bxs", "7", "15", [("我与地坛（节选）", ["prose"])])
add("bxs", "7", "16", [("赤壁赋", ["wenyan", "prose"]), ("*登泰山记", ["wenyan", "prose"])])
# compulsory lower volume
add("bxx", "1", "1", [("子路、曾皙、冉有、公西华侍坐", ["wenyan", "classic"]), ("*齐桓晋文之事", ["wenyan", "classic"]),
                      ("庖丁解牛", ["wenyan", "classic"])])
add("bxx", "1", "2", [("烛之武退秦师", ["wenyan_hist", "wenyan"])])
add("bxx", "1", "3", [("鸿门宴", ["wenyan_hist", "wenyan"])])
add("bxx", "2", "4", [("窦娥冤（节选）", ["drama"])])
add("bxx", "2", "5", [("雷雨（节选）", ["drama"])])
add("bxx", "2", "6", [("*哈姆莱特（节选）", ["drama"])])
add("bxx", "3", "7", [("青蒿素：人类征服疾病的一小步", ["science"]), ("*一名物理学家的教育历程", ["science"])])
add("bxx", "3", "8", [("中国建筑的特征", ["culture"])])
add("bxx", "3", "9", [("说“木叶”", ["culture", "4.2.2"])])
add("bxx", "5", "10", [("在《人民报》创刊纪念会上的演说", ["speech", "marx"]), ("在马克思墓前的讲话", ["speech", "marx"])])
add("bxx", "5", "11", [("谏逐客书", ["wenyan", "argue"]), ("*与妻书", ["wenyan", "revolution"])])
add("bxx", "6", "12", [("祝福", ["fiction"])])
add("bxx", "6", "13", [("林教头风雪山神庙", ["fiction"]), ("*装在套子里的人", ["foreign_fiction"])])
add("bxx", "6", "14", [("促织", ["fiction", "wenyan"]), ("*变形记（节选）", ["foreign_fiction"])])
add("bxx", "8", "15", [("谏太宗十思疏", ["wenyan", "argue"]), ("*答司马谏议书", ["wenyan", "argue"])])
add("bxx", "8", "16", [("阿房宫赋", ["wenyan", "argue"]), ("*六国论", ["wenyan", "argue"])])
# selective compulsory upper volume
add("xbs", "1", "1", [("中国人民站起来了", ["speech", "revolution"])])
add("xbs", "1", "2", [("长征胜利万岁", ["news", "revolution"]), ("*大战中的插曲", ["news", "revolution"])])
add("xbs", "1", "3", [("别了，“不列颠尼亚”", ["news"]), ("*县委书记的榜样——焦裕禄", ["news", "revolution"])])
add("xbs", "1", "4", [("在民族复兴的历史丰碑上——2020中国抗疫记", ["news"])])
add("xbs", "2", "5", [("《论语》十二章", ["classic", "4.3.1"]), ("大学之道", ["classic", "wenyan"]),
                      ("*人皆有不忍人之心", ["classic", "wenyan"])])
add("xbs", "2", "6", [("《老子》四章", ["classic"]), ("*五石之瓠", ["classic", "wenyan"])])
add("xbs", "2", "7", [("*兼爱", ["classic", "wenyan"])])
add("xbs", "3", "8", [("大卫·科波菲尔（节选）", ["foreign_fiction"])])
add("xbs", "3", "9", [("复活（节选）", ["foreign_fiction"])])
add("xbs", "3", "10", [("老人与海（节选）", ["foreign_fiction"])])
add("xbs", "3", "11", [("*百年孤独（节选）", ["foreign_fiction"])])
# selective compulsory middle volume
add("xbz", "1", "1", [("社会历史的决定性基础", ["marx"])])
add("xbz", "1", "2", [("改造我们的学习", ["marx", "argue"]), ("*人的正确思想是从哪里来的？", ["marx", "argue"])])
add("xbz", "1", "3", [("实践是检验真理的唯一标准", ["argue"])])
add("xbz", "1", "4", [("深刻理解“两个结合”的重大意义", ["marx", "argue"])])
add("xbz", "1", "5", [("*修辞立其诚", ["argue"]), ("*人应当坚持正义", ["argue", "speech"])])
add("xbz", "2", "6", [("记念刘和珍君", ["prose", "revolution"]), ("*为了忘却的记念", ["prose", "revolution"])])
add("xbz", "2", "7", [("包身工", ["news", "revolution"])])
add("xbz", "2", "8", [("荷花淀", ["fiction", "revolution"]), ("*小二黑结婚（节选）", ["fiction"]), ("*党费", ["fiction", "revolution"])])
add("xbz", "3", "9", [("屈原列传", ["wenyan_hist", "wenyan"])])
add("xbz", "3", "10", [("*苏武传", ["wenyan_hist", "wenyan"])])
add("xbz", "3", "11", [("过秦论", ["wenyan", "argue"]), ("*五代史伶官传序", ["wenyan", "argue"])])
add("xbz", "4", "12", [("玩偶之家（节选）", ["drama"])])
add("xbz", "4", "13", [("迷娘（之一）", ["poem"]), ("致大海", ["poem"]), ("*自己之歌（节选）", ["poem"]), ("*树和天空", ["poem"])])
# selective compulsory lower volume
add("xbx", "1", "1", [("氓", ["shici"]), ("离骚（节选）", ["shici"])])
add("xbx", "1", "2", [("*孔雀东南飞并序", ["shici"])])
add("xbx", "1", "3", [("蜀道难", ["shici"]), ("*蜀相", ["shici"])])
add("xbx", "1", "4", [("*望海潮（东南形胜）", ["shici"]), ("*扬州慢（淮左名都）", ["shici"])])
add("xbx", "2", "5", [("阿Q正传（节选）", ["fiction"]), ("*边城（节选）", ["fiction"])])
add("xbx", "2", "6", [("大堰河——我的保姆", ["poem"]), ("*再别康桥", ["poem"])])
add("xbx", "2", "7", [("风景谈", ["prose"]), ("*秦腔", ["prose"])])
add("xbx", "2", "8", [("茶馆（节选）", ["drama"])])
add("xbx", "3", "9", [("陈情表", ["wenyan"]), ("*项脊轩志", ["wenyan", "prose"])])
add("xbx", "3", "10", [("兰亭集序", ["wenyan", "prose"]), ("归去来兮辞并序", ["wenyan", "shici"])])
add("xbx", "3", "11", [("*种树郭橐驼传", ["wenyan"])])
add("xbx", "3", "12", [("*石钟山记", ["wenyan"])])
add("xbx", "4", "13", [("自然选择的证明", ["science"]), ("*宇宙的边疆", ["science"])])
add("xbx", "4", "14", [("*天文学上的旷世之争", ["science"])])

# end-of-book classical poems for recitation (gs.<n>)
GUSHI = {
    "bxs": ["静女", "涉江采芙蓉", "虞美人（春花秋月何时了）", "鹊桥仙（纤云弄巧）"],
    "bxx": ["登岳阳楼", "桂枝香·金陵怀古", "游园（【皂罗袍】）"],
    "xbs": ["无衣", "春江花月夜", "将进酒", "江城子·乙卯正月二十日夜记梦"],
    "xbz": ["燕歌行并序", "李凭箜篌引", "锦瑟", "书愤"],
    "xbx": ["拟行路难（其四）", "客至", "登快阁", "临安春雨初霁"],
}
# unit learning tasks (u<unit>.task) and activity / whole-book units, by book: unit -> (title, points)
UNITS = {
    "bxs": {"1": ("单元学习任务（青春的价值）", ["3.3.1", "3.2.1", "6.1.2"]),
            "2": ("单元学习任务（劳动光荣）", ["2.2.1", "2.2.3"]),
            "3": ("单元学习任务（生命的诗意）", ["4.2.1", "4.2.3", "4.3.1"]),
            "6": ("单元学习任务（学习之道）", ["2.3.1", "6.2.2"]),
            "7": ("单元学习任务（自然情怀）", ["3.1.2", "3.1.4", "6.3.2"])},
    "bxx": {"1": ("单元学习任务（中华文明之光）", ["4.1.5", "4.4.1"]),
            "2": ("单元学习任务（良知与悲悯）", ["3.4.1", "3.4.2"]),
            "3": ("单元学习任务（探索与创新）", ["2.4.1", "2.4.2", "2.1.1"]),
            "5": ("单元学习任务（抱负与使命）", ["2.2.2", "2.3.1"]),
            "6": ("单元学习任务（观察与批判）", ["3.2.1", "3.2.4"]),
            "8": ("单元学习任务（责任与担当）", ["2.3.1", "4.1.5", "6.2.2"])},
    "xbs": {"1": ("单元研习任务（伟大的复兴）", ["2.2.1", "7.3.1"]),
            "2": ("单元研习任务（先秦诸子）", ["4.4.1", "4.4.2"]),
            "3": ("单元研习任务（外国小说）", ["3.2.5"])},
    "xbz": {"1": ("单元研习任务（社会科学论著）", ["2.3.3", "2.3.1"]),
            "2": ("单元研习任务（革命文化）", ["7.3.1", "3.1.2"]),
            "3": ("单元研习任务（历史与传记）", ["4.1.5", "4.1.6"]),
            "4": ("单元研习任务（外国诗歌与戏剧）", ["3.3.1", "3.4.2"])},
    "xbx": {"1": ("单元研习任务（古代诗歌）", ["4.2.2", "4.2.4"]),
            "2": ("单元研习任务（中国现当代作品）", ["3.2.4", "3.3.2"]),
            "3": ("单元研习任务（古代散文）", ["4.1.5", "4.1.4"]),
            "4": ("单元研习任务（自然科学论文）", ["2.4.1", "2.1.3"])},
}
ACTIVITIES = [  # (book, unit, section, title, points)
    ("bxs", "4", "u4.a1", "家乡文化生活：记录家乡的人和物", ["7.1.1", "2.2.3"]),
    ("bxs", "4", "u4.a2", "家乡文化生活：家乡文化生活现状调查", ["7.1.1", "2.2.3"]),
    ("bxs", "4", "u4.a3", "家乡文化生活：参与家乡文化建设", ["7.1.1"]),
    ("bxs", "5", "u5.xtzg", "整本书阅读《乡土中国》", ["5.1.1", "5.1.2"]),
    ("bxs", "8", "u8.a1", "词语积累与词语解释：丰富词语积累", ["1.3.1"]),
    ("bxs", "8", "u8.a2", "词语积累与词语解释：把握古今词义的联系与区别", ["1.3.2"]),
    ("bxs", "8", "u8.a3", "词语积累与词语解释：词义的辨析和词语的使用", ["1.3.3", "1.1.3"]),
    ("bxx", "4", "u4.a1", "信息时代的语文生活：认识多媒介", ["7.2.1"]),
    ("bxx", "4", "u4.a2", "信息时代的语文生活：善用多媒介", ["7.2.1"]),
    ("bxx", "4", "u4.a3", "信息时代的语文生活：辨识媒介信息", ["7.2.2", "2.1.1"]),
    ("bxx", "7", "u7.hlm", "整本书阅读《红楼梦》", ["5.2.1", "5.2.2", "5.2.3"]),
    ("xbs", "4", "u4.a1", "逻辑的力量：发现潜藏的逻辑谬误", ["1.4.1"]),
    ("xbs", "4", "u4.a2", "逻辑的力量：运用有效的推理形式", ["1.4.2"]),
    ("xbs", "4", "u4.a3", "逻辑的力量：采用合理的论证方法", ["1.4.3", "6.2.2"]),
]
# points the textbook teaches only through the paper-oriented skills, attached to the closest sections
EXTRA = {("bxs", "u8.a3"): ["1.1.1", "1.1.2", "1.1.4", "1.1.5", "1.1.6", "1.2.4"],
         ("bxs", "u1.task"): ["1.2.1"],
         ("bxs", "u6.task"): ["6.2.1", "6.2.3"],
         ("bxx", "u4.a3"): ["2.1.4"],
         ("bxx", "u5.task"): ["1.2.3", "6.1.1", "6.1.3"],
         ("bxs", "u7.task"): ["6.3.1"],
         ("xbs", "u4.a3"): ["1.2.2"]}
TOC_SRC = ("PEP national unified edition (tongbian) high-school Chinese TOC, read from the plan 10 C.2 textbook PDFs "
           "(tb-pep-bx1/xb1/xb2/xb3 text layer; tb-pep-bx2 scan via tesseract chi_sim 200-300 dpi)")

# what each syllabus document is and whether it exists (B.3, measured by web search 2026-12-01)
SYLLABI = [
    {"id": "cs-2017-2020", "title": "Curriculum standard for high-school Chinese, 2017 ed., 2020 rev. (MOE)",
     "role": "teaching syllabus", "status": "current", "used_for": "tree (18 learning task groups), level"},
    {"id": "bj-kaoshi-shuoming-2021", "title": "Beijing gaokao exam explanation (kaoshi shuoming), Chinese, 2021 ed. (BEEA)",
     "role": "exam specification", "status": "last seen edition 2021 (copy on wenku.baidu.com 94be9d0f)",
     "used_for": "exam_level, paper blocks",
     "note": "revision continues the Beijing paper line since 2014; based on the experimental curriculum standard and the "
             "2021 national exam syllabus; 71 reference sample items; stresses language basics, classic reading and "
             "quality of thinking.  A wenku.baidu.com copy titled '2023 Beijing exam explanation' (ce8cc98e) "
             "was seen 2026-12-02 but describes elective-choice blocks the Beijing paper does not have, so it is not "
             "treated as an official later edition"},
    {"id": "gkpj-2019", "title": "China gaokao evaluation system (MOE National Education Examinations Authority, 2019)",
     "role": "exam framework", "status": "current", "used_for": "exam_level_src"},
    {"id": "moe-dagang", "title": "National gaokao exam syllabus (kaoshi dagang) and its explanation (MOE NEEA)",
     "role": "exam syllabus", "status": "discontinued",
     "note": "NEEA stopped issuing the national exam syllabus after the 2019/2020 cycle; Beijing writes its own paper"},
    {"id": "bj-paper-analysis", "title": "BEEA / basic-education-research expert analyses of the Beijing Chinese paper (2020 onward)",
     "role": "exam evidence", "status": "current (published each year: people.com.cn edu, thepaper.cn)",
     "note": "stable paper shape 2020-2025 (150 points, 150 min): multi-text reading 5 items 18 points; classical prose "
             "incl. an Analects block; classical poem 3 items; recitation 4 blanks; literary (prose/fiction) reading 4 "
             "items; Dream of the Red Chamber whole-book item (new in 2020); language-basics block (new in 2020: "
             "function words, near-synonyms, sentence structure, cohesion); short writing pick 1 of 3; essay pick 1 of "
             "2 (argumentative or narrative).  Input to exam_level and E.2 weights"},
]


def build():
    rows, keys = [], {}
    for m, mname, men, units in TREE:
        rows.append({"id": f"chinese.K.{m}", "name": mname, "name_en": men, "parent": None, "level": None})
        for u, uname, uen, points in units:
            rows.append({"id": f"chinese.K.{m}.{u}", "name": uname, "name_en": uen, "parent": f"chinese.K.{m}", "level": None})
            for p, (pname, pen, lv, ex) in enumerate(points, 1):
                k = f"{m}.{u}.{p}"
                r = {"id": f"chinese.K.{k}", "name": pname, "name_en": pen, "parent": f"chinese.K.{m}.{u}", "level": L[lv],
                     "level_src": STD, "exam_level": L[lv] if ex else None, "exam_level_src": EXAM_SRC,
                     "weight": None, "prereq": [f"chinese.K.{x}" for x in PREREQ.get(k, [])], "textbook": []}
                rows.append(r); keys[k] = r
    bad = [f"{k}->{x}" for k, xs in PREREQ.items() for x in [k] + xs if x not in keys]
    assert not bad, f"PREREQ names unknown points: {bad}"

    def pts(kinds):
        out = []
        for x in kinds:
            for p in G.get(x, [x]):
                assert p in keys, f"unknown point {p}"
                if p not in out:
                    out.append(p)
        return out

    raw = []  # (book, unit, section, title, points)
    for book, unit, lesson, n, title, kinds in T:
        raw.append((book, unit, f"u{unit}.{lesson}.{n}", title, pts(kinds)))
    for book, units in UNITS.items():
        for unit, (title, ps) in units.items():
            raw.append((book, unit, f"u{unit}.task", title, pts(ps)))
    for book, unit, sec, title, ps in ACTIVITIES:
        raw.append((book, unit, sec, title, pts(ps)))
    for book, poems in GUSHI.items():
        for n, title in enumerate(poems, 1):
            raw.append((book, "gs", f"gs.{n}", "古诗词诵读 " + title, pts(["shici", "4.3.2"])))
    secs = []
    for book, unit, sec, title, ps in raw:
        ps = ps + [p for p in pts(EXTRA.get((book, sec), [])) if p not in ps]
        secs.append({"edition": P, "book": book, "book_en": BOOKS[book], "chapter": unit, "section": sec, "title": title,
                     "knowledge": [f"chinese.K.{p}" for p in ps], "toc_src": TOC_SRC})
        for p in ps:
            keys[p]["textbook"].append({"edition": P, "book": book, "chapter": unit, "section": sec})
    return rows, secs


def main():
    rows, secs = build()
    d = KB / "chinese"; d.mkdir(parents=True, exist_ok=True)
    for name, data in (("knowledge.jsonl", rows), ("textbooks.jsonl", secs), ("syllabi.jsonl", SYLLABI)):
        (d / name).write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in data), encoding="utf-8")
    pts = [r for r in rows if r["level"]]
    print(f"chinese: {len(rows)} rows ({len(pts)} points), {len(secs)} textbook sections, {len(SYLLABI)} syllabus docs -> {d}")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Build kb/chemtry/knowledge.jsonl, kb/chemtry/textbooks.jsonl and kb/chemtry/syllabi.jsonl (plan 08 Phase B).

Tree = the national high-school Chemistry curriculum standard (2017 ed., 2020 rev.): module -> unit (the standard's
content theme, "zhuti") -> point (its content requirement, plus the required student experiments that the Beijing
paper examines).  Modules: 1 compulsory (five themes: inquiry, matter and change, structure, organic, sustainable
development), 2 selective compulsory 1 "reaction principles", 3 selective compulsory 2 "structure and properties",
4 selective compulsory 3 "organic chemistry basics".  Id = chemtry.K.<module>.<unit>.<point> (the subject is spelled
chemtry by owner ruling).
`level` = the standard's verb mapped to know / understand / master / apply (know/list -> know; understand/explain ->
understand; master / use reasoning about a mechanism -> master; experiments, design, inquiry -> apply).  `exam_level`
= what the Beijing equal-grade chemistry exam examines (exam_level_src: the standard + the 2020 Beijing exam
explanation, which states the paper is written on the 2017 standard and covers the compulsory and all three selective
compulsory books).  `weight` stays null until E.2 tags the 10 Beijing papers (bin/kb_weight.py).
`textbooks.jsonl` maps every section, every PEP "experiment activity" and every Lu-ke "micro-project" of the two
Beijing editions -- PEP 2019 (pep, 5 books) and Lu-ke 2019 (lk, Shandong Sci-Tech, 5 books) -- onto the points.  TOCs
were read from the plan 08 C.2 textbook PDFs (PEP: text layer; Lu-ke: tesseract OCR of the TOC pages, 2026-12-01).

    python3 bin/kb_chemtry_knowledge.py     # writes the three files into $KB_DIR/chemtry (default study/kb/chemtry)
"""
import json
import os
from pathlib import Path

KB = Path(os.environ.get("KB_DIR") or Path(__file__).resolve().parents[1] / "kb")
S = "chemtry"
STD = "curriculum standard 2017 ed. 2020 rev."
EXAM_SRC = ("curriculum standard 2017/2020 + Beijing chemistry equal-grade exam explanation 2020 (BEEA) + "
            "China gaokao evaluation system 2019")
L = {"K": "know", "U": "understand", "M": "master", "A": "apply"}

# (module, name, name_en, [(unit, name, name_en, [(point name, name_en, level)])])
TREE = [
    ("1", "必修 化学基础", "Compulsory: foundations of chemistry", [
        ("1", "化学科学与实验探究", "Chemistry as a science; experimental inquiry", [
            ("化学科学的研究对象与发展", "what chemistry studies; history and frontiers", "K"),
            ("研究物质性质的基本方法和程序", "methods and procedure for studying properties (observe, experiment, classify, compare)", "U"),
            ("化学实验安全与基本操作", "laboratory safety and basic operations", "A"),
            ("物质的分离、提纯与检验", "separation, purification and identification of substances", "A")]),
        ("2", "常见的无机物及其应用", "Common inorganic substances and their uses", [
            ("物质的分类与胶体", "classification of matter; colloids", "U"),
            ("电解质的电离与离子反应", "electrolytes, ionisation, ionic reactions and equations", "M"),
            ("氧化还原反应", "redox reactions: electron transfer, oxidant and reductant, balancing", "M"),
            ("物质的量及其计算", "amount of substance, molar mass, molar volume, concentration", "M"),
            ("配制一定物质的量浓度的溶液", "experiment: preparing a solution of given molar concentration", "A"),
            ("钠及其化合物", "sodium and its compounds", "U"),
            ("氯及其化合物", "chlorine and its compounds", "U"),
            ("铁及其化合物", "iron and its compounds; Fe2+/Fe3+ conversion", "M"),
            ("金属材料（铝、合金）", "metallic materials: aluminium, alloys", "K"),
            ("硫及其化合物", "sulfur and its compounds; conversion between valence states", "M"),
            ("氮及其化合物", "nitrogen and its compounds; the nitrogen cycle", "M"),
            ("无机非金属材料（硅及其化合物）", "inorganic non-metallic materials; silicon and its compounds", "K"),
            ("元素及其化合物的转化与应用", "conversion between elements and compounds; inorganic process routes", "A")]),
        ("3", "物质结构基础与化学反应规律", "Basic structure of matter; laws of chemical reactions", [
            ("原子结构与核素、同位素", "atomic structure; nuclides and isotopes", "U"),
            ("元素周期表", "the periodic table: periods and groups", "U"),
            ("元素周期律与元素性质的递变", "the periodic law; trends of properties", "M"),
            ("化学键（离子键、共价键）与电子式", "chemical bonds (ionic, covalent); electron-dot formulae", "U"),
            ("化学反应与热能", "chemical reactions and heat; exo- and endothermic", "U"),
            ("化学能转化为电能（原电池初步）", "chemical energy to electrical energy: the simple cell", "U"),
            ("化学反应的速率与限度", "rate and limit (equilibrium) of a reaction", "U"),
            ("同周期、同主族元素性质递变的实验", "experiment: property trends along periods and groups", "A")]),
        ("4", "简单的有机化合物及其应用", "Simple organic compounds and their uses", [
            ("有机化合物的结构特点（甲烷、烷烃、同分异构）", "structure of organic compounds: methane, alkanes, isomers", "U"),
            ("乙烯与有机高分子材料", "ethene and organic polymer materials", "U"),
            ("乙醇与乙酸", "ethanol and ethanoic acid", "M"),
            ("基本营养物质（糖类、油脂、蛋白质）", "basic nutrients: sugars, fats, proteins", "K"),
            ("乙醇、乙酸性质的实验", "experiment: properties of ethanol and ethanoic acid", "A")]),
        ("5", "化学与社会发展", "Chemistry and sustainable development", [
            ("自然资源的开发利用（金属冶炼、海水、化石燃料）", "using natural resources: metal extraction, sea water, fossil fuels", "U"),
            ("化学品的合理使用", "proper use of chemicals: fertilisers, pesticides, drugs, food additives", "K"),
            ("环境保护与绿色化学", "environmental protection and green chemistry", "U")]),
    ]),
    ("2", "选择性必修1 化学反应原理", "Selective compulsory 1: reaction principles", [
        ("1", "化学反应与能量", "Reactions and energy", [
            ("反应热、焓变与热化学方程式", "heat of reaction, enthalpy change, thermochemical equations", "M"),
            ("盖斯定律与反应热的计算", "Hess's law and calculation of reaction heat", "M"),
            ("原电池原理与化学电源", "galvanic cells and practical batteries", "M"),
            ("电解原理及其应用", "electrolysis and its applications (chlor-alkali, plating, refining)", "M"),
            ("金属的腐蚀与防护", "corrosion of metals and protection", "U"),
            ("电化学实验（电镀、燃料电池）", "experiments: electroplating, a simple fuel cell", "A")]),
        ("2", "化学反应的方向、限度和速率", "Direction, limit and rate of reactions", [
            ("化学反应速率及其影响因素", "reaction rate and the factors affecting it; activation energy", "M"),
            ("化学平衡状态与平衡常数", "chemical equilibrium and the equilibrium constant", "M"),
            ("化学平衡的移动", "shift of equilibrium (Le Chatelier)", "M"),
            ("化学反应的方向（熵、自由能）", "direction of reactions: entropy, free energy", "U"),
            ("化学反应的调控（工业合成氨等）", "controlling reactions in industry (ammonia synthesis etc.)", "A"),
            ("探究影响化学平衡移动的因素", "experiment: factors that shift an equilibrium", "A")]),
        ("3", "水溶液中的离子反应与平衡", "Ionic reactions and equilibria in solution", [
            ("弱电解质的电离平衡", "ionisation equilibrium of weak electrolytes", "M"),
            ("水的电离与溶液的pH", "ionisation of water and pH", "M"),
            ("酸碱中和滴定", "acid-base titration", "A"),
            ("盐类的水解及其应用", "hydrolysis of salts and its uses", "M"),
            ("沉淀溶解平衡", "precipitation-dissolution equilibrium; Ksp", "M"),
            ("溶液中粒子浓度关系（守恒）", "relations between particle concentrations in solution (conservation)", "M")]),
    ]),
    ("3", "选择性必修2 物质结构与性质", "Selective compulsory 2: structure and properties", [
        ("1", "原子结构与性质", "Atomic structure and properties", [
            ("核外电子排布（能层、能级、轨道）", "electron configuration: shells, subshells, orbitals", "M"),
            ("元素周期律（电离能、电负性、原子半径）", "periodic trends: ionisation energy, electronegativity, radius", "M")]),
        ("2", "分子结构与性质", "Molecular structure and properties", [
            ("共价键（σ键、π键、键参数）", "covalent bonds: sigma and pi bonds, bond parameters", "U"),
            ("分子的空间结构（价层电子对互斥、杂化轨道）", "molecular shape: VSEPR, hybrid orbitals", "M"),
            ("分子的极性、分子间作用力与氢键", "polarity, intermolecular forces, hydrogen bonds", "M"),
            ("配位键与配合物、超分子", "coordinate bonds, complexes, supramolecules", "U")]),
        ("3", "晶体结构与性质", "Crystal structure and properties", [
            ("晶体与非晶体、晶胞", "crystals and amorphous solids; the unit cell", "U"),
            ("分子晶体与共价晶体", "molecular and covalent crystals", "U"),
            ("金属晶体与离子晶体", "metallic and ionic crystals", "U"),
            ("晶胞的计算（密度、配位数）", "unit-cell calculations: density, coordination number", "M")]),
    ]),
    ("4", "选择性必修3 有机化学基础", "Selective compulsory 3: organic chemistry", [
        ("1", "有机化合物的组成与结构", "Composition and structure of organic compounds", [
            ("有机化合物的分类与官能团", "classification and functional groups", "U"),
            ("有机物的结构特点与同分异构", "bonding in organic compounds; isomerism", "M"),
            ("有机物的分离、提纯与结构测定（波谱）", "separation, purification, structure determination (spectra)", "A")]),
        ("2", "烃及其衍生物的性质与应用", "Hydrocarbons and their derivatives", [
            ("烷烃、烯烃、炔烃", "alkanes, alkenes, alkynes", "M"),
            ("芳香烃（苯及其同系物）", "aromatic hydrocarbons: benzene and homologues", "M"),
            ("卤代烃", "halogenoalkanes", "M"),
            ("醇和酚", "alcohols and phenols", "M"),
            ("醛和酮", "aldehydes and ketones", "M"),
            ("羧酸及其衍生物（酯、酰胺）", "carboxylic acids and derivatives (esters, amides)", "M"),
            ("有机反应类型", "types of organic reactions", "M"),
            ("有机合成与推断", "organic synthesis and structure inference", "A"),
            ("官能团检验与乙酸乙酯制备实验", "experiments: testing functional groups; preparing ethyl ethanoate", "A")]),
        ("3", "生物大分子及合成高分子", "Biomolecules and synthetic polymers", [
            ("糖类", "carbohydrates", "U"),
            ("氨基酸与蛋白质", "amino acids and proteins", "U"),
            ("核酸", "nucleic acids", "K"),
            ("合成高分子的基本方法（加聚、缩聚）", "making polymers: addition and condensation polymerisation", "M"),
            ("高分子材料", "polymer materials", "K")]),
    ]),
]

NOT_EXAMINED = set()   # the 2020 Beijing exam explanation covers the compulsory and all three selective books

# prerequisite edges (the standard's order / "builds on"): point -> its prerequisites
PREREQ = {
    "1.1.4": ["1.1.3"], "1.2.2": ["1.2.1"], "1.2.3": ["1.2.2"], "1.2.5": ["1.2.4"],
    "1.2.6": ["1.2.3"], "1.2.7": ["1.2.3"], "1.2.8": ["1.2.3"], "1.2.10": ["1.2.3"], "1.2.11": ["1.2.3"],
    "1.2.13": ["1.2.6", "1.2.7", "1.2.8", "1.2.10", "1.2.11"],
    "1.3.2": ["1.3.1"], "1.3.3": ["1.3.2"], "1.3.4": ["1.3.1"], "1.3.6": ["1.2.3"], "1.3.7": ["1.3.5"], "1.3.8": ["1.3.3"],
    "1.4.2": ["1.4.1"], "1.4.3": ["1.4.1"], "1.4.5": ["1.4.3"], "1.5.1": ["1.2.13"], "1.5.3": ["1.5.1"],
    "2.1.1": ["1.3.5"], "2.1.2": ["2.1.1"], "2.1.3": ["1.3.6", "1.2.3"], "2.1.4": ["2.1.3"], "2.1.5": ["2.1.3"],
    "2.1.6": ["2.1.3", "2.1.4"], "2.2.1": ["1.3.7"], "2.2.2": ["1.3.7"], "2.2.3": ["2.2.2"], "2.2.4": ["2.1.1"],
    "2.2.5": ["2.2.1", "2.2.3"], "2.2.6": ["2.2.3"], "2.3.1": ["1.2.2", "2.2.2"], "2.3.2": ["2.3.1"], "2.3.3": ["2.3.2"],
    "2.3.4": ["2.3.1", "2.3.2"], "2.3.5": ["2.2.2"], "2.3.6": ["2.3.4", "2.3.1"],
    "3.1.1": ["1.3.1"], "3.1.2": ["3.1.1", "1.3.3"], "3.2.1": ["1.3.4"], "3.2.2": ["3.2.1", "3.1.1"], "3.2.3": ["3.2.2"],
    "3.2.4": ["3.2.1"], "3.3.1": ["3.2.1"], "3.3.2": ["3.3.1", "3.2.3"], "3.3.3": ["3.3.1"], "3.3.4": ["3.3.1", "1.2.4"],
    "4.1.1": ["1.4.1"], "4.1.2": ["4.1.1"], "4.1.3": ["4.1.2", "1.1.4"], "4.2.1": ["4.1.2", "1.4.2"], "4.2.2": ["4.2.1"],
    "4.2.3": ["4.2.1"], "4.2.4": ["4.2.3", "1.4.3"], "4.2.5": ["4.2.4"], "4.2.6": ["4.2.5", "1.4.3"],
    "4.2.7": ["4.2.1", "4.2.4", "4.2.6"], "4.2.8": ["4.2.7"], "4.2.9": ["4.2.6"], "4.3.1": ["1.4.4", "4.2.5"],
    "4.3.2": ["4.2.6"], "4.3.3": ["4.3.1"], "4.3.4": ["4.2.7", "1.4.2"], "4.3.5": ["4.3.4"],
}

BOOKS = {
    ("pep", "bx1"): "PEP compulsory 1", ("pep", "bx2"): "PEP compulsory 2", ("pep", "xb1"): "PEP selective 1: reaction principles",
    ("pep", "xb2"): "PEP selective 2: structure and properties", ("pep", "xb3"): "PEP selective 3: organic chemistry",
    ("lk", "bx1"): "Lu-ke compulsory 1", ("lk", "bx2"): "Lu-ke compulsory 2", ("lk", "xb1"): "Lu-ke selective 1: reaction principles",
    ("lk", "xb2"): "Lu-ke selective 2: structure and properties", ("lk", "xb3"): "Lu-ke selective 3: organic chemistry"}
TOC_SRC = {"pep": "PEP 2019 TOC, text layer of kb/chemtry/raw/tb-pep-*/book.pdf (plan 08 C.2)",
           "lk": "Lu-ke 2019 TOC, tesseract OCR of the TOC pages of kb/chemtry/raw/tb-lk-*/book.pdf (plan 08 C.2)"}

# (edition, book, chapter, section, title, [point keys]); "c.exN" = experiment activity / micro-project N of chapter c
SECTIONS = [
    ("pep", "bx1", "1", "1.1", "物质的分类及转化", ["1.2.1", "1.2.13"]),
    ("pep", "bx1", "1", "1.2", "离子反应", ["1.2.2"]),
    ("pep", "bx1", "1", "1.3", "氧化还原反应", ["1.2.3"]),
    ("pep", "bx1", "2", "2.1", "钠及其化合物", ["1.2.6"]),
    ("pep", "bx1", "2", "2.2", "氯及其化合物", ["1.2.7"]),
    ("pep", "bx1", "2", "2.3", "物质的量", ["1.2.4"]),
    ("pep", "bx1", "2", "2.ex1", "实验活动1 配制一定物质的量浓度的溶液", ["1.2.5"]),
    ("pep", "bx1", "3", "3.1", "铁及其化合物", ["1.2.8"]),
    ("pep", "bx1", "3", "3.2", "金属材料", ["1.2.9"]),
    ("pep", "bx1", "3", "3.ex1", "实验活动2 铁及其化合物的性质", ["1.2.8", "1.1.3"]),
    ("pep", "bx1", "4", "4.1", "原子结构与元素周期表", ["1.3.1", "1.3.2"]),
    ("pep", "bx1", "4", "4.2", "元素周期律", ["1.3.3"]),
    ("pep", "bx1", "4", "4.3", "化学键", ["1.3.4"]),
    ("pep", "bx1", "4", "4.ex1", "实验活动3 同周期、同主族元素性质的递变", ["1.3.8"]),
    ("pep", "bx2", "5", "5.1", "硫及其化合物", ["1.2.10"]),
    ("pep", "bx2", "5", "5.2", "氮及其化合物", ["1.2.11"]),
    ("pep", "bx2", "5", "5.3", "无机非金属材料", ["1.2.12"]),
    ("pep", "bx2", "5", "5.ex1", "实验活动4 用化学沉淀法去除粗盐中的杂质离子", ["1.1.4"]),
    ("pep", "bx2", "5", "5.ex2", "实验活动5 不同价态含硫物质的转化", ["1.2.10", "1.2.13"]),
    ("pep", "bx2", "6", "6.1", "化学反应与能量变化", ["1.3.5", "1.3.6"]),
    ("pep", "bx2", "6", "6.2", "化学反应的速率与限度", ["1.3.7"]),
    ("pep", "bx2", "6", "6.ex1", "实验活动6 化学能转化成电能", ["1.3.6"]),
    ("pep", "bx2", "6", "6.ex2", "实验活动7 化学反应速率的影响因素", ["1.3.7"]),
    ("pep", "bx2", "7", "7.1", "认识有机化合物", ["1.4.1"]),
    ("pep", "bx2", "7", "7.2", "乙烯与有机高分子材料", ["1.4.2"]),
    ("pep", "bx2", "7", "7.3", "乙醇与乙酸", ["1.4.3"]),
    ("pep", "bx2", "7", "7.4", "基本营养物质", ["1.4.4"]),
    ("pep", "bx2", "7", "7.ex1", "实验活动8 搭建球棍模型认识有机化合物分子", ["1.4.1"]),
    ("pep", "bx2", "7", "7.ex2", "实验活动9 乙醇、乙酸的主要性质", ["1.4.5"]),
    ("pep", "bx2", "8", "8.1", "自然资源的开发利用", ["1.5.1"]),
    ("pep", "bx2", "8", "8.2", "化学品的合理使用", ["1.5.2"]),
    ("pep", "bx2", "8", "8.3", "环境保护与绿色化学", ["1.5.3"]),
    ("pep", "xb1", "1", "1.1", "反应热", ["2.1.1"]),
    ("pep", "xb1", "1", "1.2", "反应热的计算", ["2.1.2"]),
    ("pep", "xb1", "2", "2.1", "化学反应速率", ["2.2.1"]),
    ("pep", "xb1", "2", "2.2", "化学平衡", ["2.2.2", "2.2.3"]),
    ("pep", "xb1", "2", "2.3", "化学反应的方向", ["2.2.4"]),
    ("pep", "xb1", "2", "2.4", "化学反应的调控", ["2.2.5"]),
    ("pep", "xb1", "2", "2.ex1", "实验活动1 探究影响化学平衡移动的因素", ["2.2.6"]),
    ("pep", "xb1", "3", "3.1", "电离平衡", ["2.3.1"]),
    ("pep", "xb1", "3", "3.2", "水的电离和溶液的pH", ["2.3.2"]),
    ("pep", "xb1", "3", "3.3", "盐类的水解", ["2.3.4", "2.3.6"]),
    ("pep", "xb1", "3", "3.4", "沉淀溶解平衡", ["2.3.5"]),
    ("pep", "xb1", "3", "3.ex1", "实验活动2 强酸与强碱的中和滴定", ["2.3.3"]),
    ("pep", "xb1", "3", "3.ex2", "实验活动3 盐类水解的应用", ["2.3.4"]),
    ("pep", "xb1", "4", "4.1", "原电池", ["2.1.3"]),
    ("pep", "xb1", "4", "4.2", "电解池", ["2.1.4"]),
    ("pep", "xb1", "4", "4.3", "金属的腐蚀与防护", ["2.1.5"]),
    ("pep", "xb1", "4", "4.ex1", "实验活动4 简单的电镀实验", ["2.1.6"]),
    ("pep", "xb1", "4", "4.ex2", "实验活动5 制作简单的燃料电池", ["2.1.6", "2.1.3"]),
    ("pep", "xb2", "1", "1.1", "原子结构", ["3.1.1"]),
    ("pep", "xb2", "1", "1.2", "原子结构与元素的性质", ["3.1.2"]),
    ("pep", "xb2", "2", "2.1", "共价键", ["3.2.1"]),
    ("pep", "xb2", "2", "2.2", "分子的空间结构", ["3.2.2"]),
    ("pep", "xb2", "2", "2.3", "分子结构与物质的性质", ["3.2.3"]),
    ("pep", "xb2", "3", "3.1", "物质的聚集状态与晶体的常识", ["3.3.1"]),
    ("pep", "xb2", "3", "3.2", "分子晶体与共价晶体", ["3.3.2"]),
    ("pep", "xb2", "3", "3.3", "金属晶体与离子晶体", ["3.3.3", "3.3.4"]),
    ("pep", "xb2", "3", "3.4", "配合物与超分子", ["3.2.4"]),
    ("pep", "xb2", "3", "3.ex1", "实验活动 简单配合物的形成", ["3.2.4"]),
    ("pep", "xb3", "1", "1.1", "有机化合物的结构特点", ["4.1.1", "4.1.2"]),
    ("pep", "xb3", "1", "1.2", "研究有机化合物的一般方法", ["4.1.3"]),
    ("pep", "xb3", "2", "2.1", "烷烃", ["4.2.1"]),
    ("pep", "xb3", "2", "2.2", "烯烃 炔烃", ["4.2.1"]),
    ("pep", "xb3", "2", "2.3", "芳香烃", ["4.2.2"]),
    ("pep", "xb3", "3", "3.1", "卤代烃", ["4.2.3"]),
    ("pep", "xb3", "3", "3.2", "醇 酚", ["4.2.4"]),
    ("pep", "xb3", "3", "3.3", "醛 酮", ["4.2.5"]),
    ("pep", "xb3", "3", "3.4", "羧酸 羧酸衍生物", ["4.2.6"]),
    ("pep", "xb3", "3", "3.5", "有机合成", ["4.2.8", "4.2.7"]),
    ("pep", "xb3", "3", "3.ex1", "实验活动1 乙酸乙酯的制备与性质", ["4.2.9"]),
    ("pep", "xb3", "3", "3.ex2", "实验活动2 有机化合物中常见官能团的检验", ["4.2.9"]),
    ("pep", "xb3", "4", "4.1", "糖类", ["4.3.1"]),
    ("pep", "xb3", "4", "4.2", "蛋白质", ["4.3.2"]),
    ("pep", "xb3", "4", "4.3", "核酸", ["4.3.3"]),
    ("pep", "xb3", "4", "4.ex1", "实验活动3 糖类的性质", ["4.3.1"]),
    ("pep", "xb3", "5", "5.1", "合成高分子的基本方法", ["4.3.4"]),
    ("pep", "xb3", "5", "5.2", "高分子材料", ["4.3.5"]),
    # Lu-ke 2019
    ("lk", "bx1", "1", "1.1", "走进化学科学", ["1.1.1"]),
    ("lk", "bx1", "1", "1.2", "研究物质性质的方法和程序", ["1.1.2", "1.2.6", "1.2.7"]),
    ("lk", "bx1", "1", "1.3", "化学中常用的物理量——物质的量", ["1.2.4", "1.2.5"]),
    ("lk", "bx1", "1", "1.ex1", "微项目 探秘膨松剂", ["1.2.6", "1.1.2"]),
    ("lk", "bx1", "2", "2.1", "元素与物质分类", ["1.2.1"]),
    ("lk", "bx1", "2", "2.2", "电解质的电离 离子反应", ["1.2.2"]),
    ("lk", "bx1", "2", "2.3", "氧化还原反应", ["1.2.3"]),
    ("lk", "bx1", "2", "2.ex1", "微项目 科学使用含氯消毒剂", ["1.2.7", "1.2.3"]),
    ("lk", "bx1", "3", "3.1", "铁的多样性", ["1.2.8"]),
    ("lk", "bx1", "3", "3.2", "硫的转化", ["1.2.10"]),
    ("lk", "bx1", "3", "3.3", "氮的循环", ["1.2.11"]),
    ("lk", "bx1", "3", "3.ex1", "微项目 论证重污染天气“汽车限行”的合理性", ["1.2.11", "1.5.3"]),
    ("lk", "bx2", "1", "1.1", "原子结构与元素性质", ["1.3.1"]),
    ("lk", "bx2", "1", "1.2", "元素周期律和元素周期表", ["1.3.2", "1.3.3"]),
    ("lk", "bx2", "1", "1.3", "元素周期表的应用", ["1.3.3", "1.3.8"]),
    ("lk", "bx2", "1", "1.ex1", "微项目 海带提碘与海水提溴", ["1.5.1", "1.2.3"]),
    ("lk", "bx2", "2", "2.1", "化学键与物质构成", ["1.3.4"]),
    ("lk", "bx2", "2", "2.2", "化学反应与能量转化", ["1.3.5", "1.3.6"]),
    ("lk", "bx2", "2", "2.3", "化学反应的快慢和限度", ["1.3.7"]),
    ("lk", "bx2", "2", "2.ex1", "微项目 研究车用燃料及安全气囊", ["1.3.5", "1.2.4"]),
    ("lk", "bx2", "3", "3.1", "认识有机化合物", ["1.4.1"]),
    ("lk", "bx2", "3", "3.2", "从化石燃料中获取有机化合物", ["1.4.2", "1.5.1"]),
    ("lk", "bx2", "3", "3.3", "饮食中的有机化合物", ["1.4.3", "1.4.4"]),
    ("lk", "bx2", "3", "3.ex1", "微项目 自制米酒", ["1.4.3", "1.4.4"]),
    ("lk", "xb1", "1", "1.1", "化学反应的热效应", ["2.1.1", "2.1.2"]),
    ("lk", "xb1", "1", "1.2", "化学能转化为电能——电池", ["2.1.3"]),
    ("lk", "xb1", "1", "1.3", "电能转化为化学能——电解", ["2.1.4"]),
    ("lk", "xb1", "1", "1.4", "金属的腐蚀与防护", ["2.1.5"]),
    ("lk", "xb1", "1", "1.ex1", "微项目 设计载人航天器用化学电池与氧气再生方案", ["2.1.3", "2.1.4"]),
    ("lk", "xb1", "2", "2.1", "化学反应的方向", ["2.2.4"]),
    ("lk", "xb1", "2", "2.2", "化学反应的限度", ["2.2.2", "2.2.3"]),
    ("lk", "xb1", "2", "2.3", "化学反应的速率", ["2.2.1"]),
    ("lk", "xb1", "2", "2.4", "化学反应条件的优化——工业合成氨", ["2.2.5"]),
    ("lk", "xb1", "2", "2.ex1", "微项目 探讨如何利用工业废气中的二氧化碳合成甲醇", ["2.2.5", "2.1.2"]),
    ("lk", "xb1", "3", "3.1", "水与水溶液", ["2.3.2"]),
    ("lk", "xb1", "3", "3.2", "弱电解质的电离 盐类的水解", ["2.3.1", "2.3.4"]),
    ("lk", "xb1", "3", "3.3", "沉淀溶解平衡", ["2.3.5"]),
    ("lk", "xb1", "3", "3.4", "离子反应", ["2.3.6", "2.3.3"]),
    ("lk", "xb1", "3", "3.ex1", "微项目 揭秘索尔维制碱法和侯氏制碱法", ["2.3.5", "1.2.13"]),
    ("lk", "xb2", "1", "1.1", "原子结构模型", ["3.1.1"]),
    ("lk", "xb2", "1", "1.2", "原子结构与元素周期表", ["3.1.1", "1.3.2"]),
    ("lk", "xb2", "1", "1.3", "元素性质及其变化规律", ["3.1.2"]),
    ("lk", "xb2", "1", "1.ex1", "微项目 甲醛的危害与去除", ["3.2.2", "1.5.3"]),
    ("lk", "xb2", "2", "2.1", "共价键模型", ["3.2.1"]),
    ("lk", "xb2", "2", "2.2", "共价键与分子的空间结构", ["3.2.2"]),
    ("lk", "xb2", "2", "2.3", "离子键、配位键与金属键", ["3.2.4", "3.3.3"]),
    ("lk", "xb2", "2", "2.4", "分子间作用力", ["3.2.3"]),
    ("lk", "xb2", "2", "2.ex1", "微项目 补铁剂中铁元素的检验——应用配合物进行物质检验", ["3.2.4", "1.2.8"]),
    ("lk", "xb2", "3", "3.1", "认识晶体", ["3.3.1"]),
    ("lk", "xb2", "3", "3.2", "几种简单的晶体结构模型", ["3.3.2", "3.3.3", "3.3.4"]),
    ("lk", "xb2", "3", "3.3", "液晶、纳米材料与超分子", ["3.2.4"]),
    ("lk", "xb2", "3", "3.ex1", "微项目 青蒿素分子的结构测定", ["4.1.3", "3.2.2"]),
    ("lk", "xb3", "1", "1.1", "认识有机化学", ["4.1.1"]),
    ("lk", "xb3", "1", "1.2", "有机化合物的结构与性质", ["4.1.2"]),
    ("lk", "xb3", "1", "1.3", "烃", ["4.2.1", "4.2.2"]),
    ("lk", "xb3", "1", "1.ex1", "微项目 模拟和表征有机化合物分子结构", ["4.1.2", "4.1.3"]),
    ("lk", "xb3", "2", "2.1", "有机化学反应类型", ["4.2.7", "4.2.3"]),
    ("lk", "xb3", "2", "2.2", "醇和酚", ["4.2.4"]),
    ("lk", "xb3", "2", "2.3", "醛和酮 糖类和核酸", ["4.2.5", "4.3.1", "4.3.3"]),
    ("lk", "xb3", "2", "2.4", "羧酸 氨基酸和蛋白质", ["4.2.6", "4.3.2"]),
    ("lk", "xb3", "2", "2.ex1", "微项目 探秘神奇的医用胶", ["4.3.4", "4.2.6"]),
    ("lk", "xb3", "3", "3.1", "有机化合物的合成", ["4.2.8"]),
    ("lk", "xb3", "3", "3.2", "有机化合物结构的测定", ["4.1.3"]),
    ("lk", "xb3", "3", "3.3", "合成高分子化合物", ["4.3.4", "4.3.5"]),
    ("lk", "xb3", "3", "3.ex1", "微项目 改进手机电池中的离子导体材料", ["4.3.5", "2.1.3"]),
]

SYLLABI = [
    {"id": "cs-2017-2020", "title": "Curriculum standard for high-school Chemistry, 2017 ed., 2020 rev. (MOE)",
     "role": "teaching syllabus", "status": "current", "used_for": "tree, level"},
    {"id": "bj-kaoshi-shuoming-2020", "title": "Beijing equal-grade exam explanation (kaoshi shuoming), Chemistry, 2020 (BEEA)",
     "role": "exam specification", "status": "current (2020 edition, first new-curriculum exam)", "used_for": "exam_level, paper shape",
     "note": "states the paper is written on the 2017 curriculum standard (compulsory + 3 selective compulsory books); "
             "100 points, 90 min; part 1 = 14 single-choice items (42 points), part 2 = 5 non-choice items (58 points) -- "
             "the shape of the 2020-2025 Beijing papers in kb/chemtry/raw (measured)"},
    {"id": "gkpj-2019", "title": "China gaokao evaluation system (MOE National Education Examinations Authority, 2019)",
     "role": "exam framework", "status": "current", "used_for": "exam_level_src"},
    {"id": "moe-dagang", "title": "National gaokao exam syllabus (kaoshi dagang) and its explanation (MOE NEEA)",
     "role": "exam syllabus", "status": "discontinued",
     "note": "NEEA stopped issuing the national exam syllabus from 2020; last edition 2019, old curriculum (the 2016-2019 "
             "Beijing chemistry items are part of the science-combined paper on the old curriculum)"},
    {"id": "bj-paper-analysis", "title": "BEEA per-year expert analysis of the Beijing chemistry paper (2020 onward)",
     "role": "exam evidence", "status": "current (published each year)", "note": "input to E.2 weights"},
]


def build():
    rows, keys = [], {}
    for m, mname, men, units in TREE:
        rows.append({"id": f"{S}.K.{m}", "name": mname, "name_en": men, "parent": None, "level": None})
        for u, uname, uen, points in units:
            rows.append({"id": f"{S}.K.{m}.{u}", "name": uname, "name_en": uen, "parent": f"{S}.K.{m}", "level": None})
            for p, (pname, pen, lv) in enumerate(points, 1):
                k = f"{m}.{u}.{p}"
                r = {"id": f"{S}.K.{k}", "name": pname, "name_en": pen, "parent": f"{S}.K.{m}.{u}", "level": L[lv],
                     "level_src": STD, "exam_level": None if k in NOT_EXAMINED else L[lv], "exam_level_src": EXAM_SRC,
                     "weight": None, "prereq": [f"{S}.K.{x}" for x in PREREQ.get(k, [])], "textbook": []}
                rows.append(r); keys[k] = r
    bad = [f"{k}->{x}" for k, xs in PREREQ.items() for x in [k] + xs if x not in keys]
    assert not bad, f"PREREQ names unknown points: {bad}"
    secs = []
    for ed, book, ch, sec, title, pts in SECTIONS:
        bad = [p for p in pts if p not in keys]
        assert not bad, f"section {ed} {book} {sec} names unknown points {bad}"
        secs.append({"edition": ed, "book": book, "book_en": BOOKS[(ed, book)], "chapter": ch, "section": sec,
                     "title": title, "knowledge": [f"{S}.K.{p}" for p in pts], "toc_src": TOC_SRC[ed]})
        for p in pts:
            keys[p]["textbook"].append({"edition": ed, "book": book, "chapter": ch, "section": sec})
    return rows, secs


def main():
    rows, secs = build()
    d = KB / S; d.mkdir(parents=True, exist_ok=True)
    for name, data in (("knowledge.jsonl", rows), ("textbooks.jsonl", secs), ("syllabi.jsonl", SYLLABI)):
        (d / name).write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in data), encoding="utf-8")
    pts = [r for r in rows if r["level"]]
    print(f"{S}: {len(rows)} rows ({len(pts)} points), {len(secs)} textbook sections "
          f"(pep {sum(s['edition'] == 'pep' for s in secs)}, lk {sum(s['edition'] == 'lk' for s in secs)}), "
          f"{len(SYLLABI)} syllabus docs, {sum(not r['textbook'] for r in pts)} points with no section -> {d}")


if __name__ == "__main__":
    main()

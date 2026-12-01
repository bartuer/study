#!/usr/bin/env python3
"""Build kb/biology/knowledge.jsonl, kb/biology/textbooks.jsonl and kb/biology/syllabi.jsonl (plan 09 Phase B).

Tree = the national high-school Biology curriculum standard (2017 ed., 2020 rev.): module (the five PEP books: two
compulsory, three selective compulsory) -> unit (the standard's "important concept", e.g. 1.2 "the parts of a cell
divide the work and cooperate") -> point (the standard's sub-concept, plus the required student activities /
experiments that the Beijing paper examines).  Id = biology.K.<module>.<unit>.<point>.
`level` = the standard's verb mapped to know / understand / master / apply (say/describe/list -> know;
outline/explain/illustrate -> understand; elucidate/clarify a mechanism -> master; experiments, design, investigate
-> apply).  `exam_level` = the level the Beijing equal-grade exam (dengjixing kaoshi) examines, with its source in
`exam_level_src` (see SYLLABI: the 2020 Beijing biology exam explanation is written on the 2017 standard and covers
all five books).  `weight` stays null until plan 09 E.2 tags the 10 Beijing papers.
`textbooks.jsonl` maps every main section and every "inquiry / practice" activity of the PEP 2019 edition (pep)
onto the points; feature boxes (interviews, careers, history, STS) are not sections.

    python3 bin/kb_biology_knowledge.py     # writes the three files into $KB_DIR/biology (default study/kb/biology)
"""
import json
import os
from pathlib import Path

KB = Path(os.environ.get("KB_DIR") or Path(__file__).resolve().parents[1] / "kb")

STD = "curriculum standard 2017 ed. 2020 rev."
EXAM_SRC = ("curriculum standard 2017/2020 + Beijing biology equal-grade exam explanation 2020 (BEEA) + "
            "China gaokao evaluation system 2019")

L = {"K": "know", "U": "understand", "M": "master", "A": "apply"}
# (module, name, name_en, [(unit, name, name_en, [(point name, name_en, level)])])
TREE = [
    ("1", "必修1 分子与细胞", "Compulsory 1: molecules and cells", [
        ("1", "细胞由多种多样的分子组成", "Cells are made of diverse molecules", [
            ("细胞中的元素和化合物（碳链为骨架）", "elements and compounds of the cell; carbon skeleton", "K"),
            ("细胞中的水", "water in the cell: content, forms, roles", "K"),
            ("细胞中的无机盐", "inorganic salts and their roles", "U"),
            ("糖类的种类和作用", "carbohydrates: kinds and roles", "U"),
            ("脂质的种类和作用", "lipids: kinds and roles", "U"),
            ("蛋白质的结构与功能（氨基酸、脱水缩合）", "proteins: amino acids, condensation, structure and function", "M"),
            ("核酸的结构与功能", "nucleic acids: nucleotides, storage of genetic information", "U"),
            ("检测生物组织中的糖类、脂肪和蛋白质", "experiment: detecting sugars, fats and proteins", "A")]),
        ("2", "细胞各部分结构既分工又合作", "Cell parts divide the work and cooperate", [
            ("细胞学说及其建立过程", "cell theory and its history", "K"),
            ("细胞膜的结构和功能（流动镶嵌模型）", "plasma membrane: fluid mosaic model, functions", "M"),
            ("细胞器的结构和功能", "organelles: structure and function", "U"),
            ("细胞器之间的协调配合与生物膜系统", "cooperation of organelles; endomembrane system", "M"),
            ("细胞核的结构和功能", "nucleus: structure; genetic information stored in the nucleus", "U"),
            ("用高倍显微镜观察叶绿体和细胞质的流动", "experiment: chloroplasts and cytoplasmic streaming under the microscope", "A")]),
        ("3", "各种细胞具有相似的基本结构", "Cells share a basic structure but differ in form and function", [
            ("细胞是生命活动的基本单位与生命系统的结构层次", "the cell as the basic unit of life; levels of organisation", "K"),
            ("原核细胞与真核细胞", "prokaryotic versus eukaryotic cells", "U"),
            ("使用高倍显微镜观察几种细胞", "experiment: using the high-power microscope", "A")]),
        ("4", "物质通过多种方式进出细胞", "Substances cross the membrane in several ways", [
            ("质膜的选择透过性与细胞的吸水和失水", "selective permeability; osmosis in cells", "U"),
            ("被动运输（自由扩散、协助扩散、通道蛋白）", "passive transport: diffusion, facilitated diffusion, channels", "M"),
            ("主动运输", "active transport", "M"),
            ("胞吞与胞吐", "endocytosis and exocytosis", "U"),
            ("探究植物细胞的吸水和失水（质壁分离）", "experiment: plasmolysis and water uptake of plant cells", "A")]),
        ("5", "细胞的功能绝大多数基于化学反应", "Most cell functions are chemical reactions", [
            ("酶的本质、作用和特性", "enzymes: nature, catalysis, specificity", "M"),
            ("影响酶活性的因素（探究实验）", "factors affecting enzyme activity (inquiry)", "A"),
            ("ATP是驱动细胞生命活动的直接能源物质", "ATP as the direct energy currency", "U"),
            ("细胞呼吸的原理（有氧呼吸、无氧呼吸）", "cellular respiration: aerobic and anaerobic", "M"),
            ("细胞呼吸原理的应用", "applications of cellular respiration", "A"),
            ("探究酵母菌细胞呼吸的方式", "experiment: modes of yeast respiration", "A"),
            ("捕获光能的色素和结构（色素的提取和分离）", "photosynthetic pigments; pigment extraction and separation", "A"),
            ("光合作用的原理（光反应与暗反应）", "photosynthesis: light reactions and carbon fixation", "M"),
            ("影响光合作用的环境因素及应用", "environmental factors on photosynthesis and applications", "A")]),
        ("6", "细胞会经历生长、增殖、分化、衰老和死亡", "Cells grow, divide, differentiate, age and die", [
            ("细胞增殖与有丝分裂", "cell cycle and mitosis", "M"),
            ("观察根尖分生区组织细胞的有丝分裂", "experiment: mitosis in root tip meristem", "A"),
            ("细胞分化与细胞的全能性（干细胞）", "cell differentiation, totipotency, stem cells", "U"),
            ("细胞的衰老和死亡（细胞凋亡）", "cell ageing and death; apoptosis", "U")]),
    ]),
    ("2", "必修2 遗传与进化", "Compulsory 2: heredity and evolution", [
        ("1", "遗传信息主要编码在DNA分子上", "Genetic information is encoded in DNA", [
            ("DNA是主要的遗传物质（肺炎链球菌转化、噬菌体侵染实验）", "DNA is the main genetic material (transformation, phage experiments)", "U"),
            ("DNA的结构（双螺旋、碱基互补配对）", "DNA structure: double helix, base pairing", "M"),
            ("DNA的半保留复制", "semi-conservative DNA replication", "M"),
            ("基因通常是有遗传效应的DNA片段", "a gene is usually a functional DNA segment", "U"),
            ("遗传信息的转录和翻译", "transcription and translation", "M"),
            ("中心法则", "the central dogma", "U"),
            ("基因表达与性状的关系（表观遗传）", "gene expression and traits; epigenetics", "U")]),
        ("2", "有性生殖中基因的分离和自由组合", "Segregation and independent assortment in sexual reproduction", [
            ("孟德尔的豌豆杂交实验与分离定律", "Mendel's monohybrid crosses; law of segregation", "M"),
            ("自由组合定律", "law of independent assortment", "M"),
            ("性状分离比的模拟实验", "experiment: simulating segregation ratios", "A"),
            ("减数分裂", "meiosis", "M"),
            ("受精作用", "fertilisation", "U"),
            ("基因在染色体上", "genes lie on chromosomes", "U"),
            ("伴性遗传", "sex-linked inheritance", "M")]),
        ("3", "可遗传的变异", "Heritable variation", [
            ("基因突变（含细胞癌变）", "gene mutation (and cancer)", "M"),
            ("基因重组", "genetic recombination", "U"),
            ("染色体结构变异和数目变异（单倍体、多倍体）", "chromosome structural and numerical variation", "M"),
            ("低温诱导植物细胞染色体数目的变化", "experiment: low temperature induces polyploidy", "A"),
            ("变异在育种上的应用", "variation in breeding", "A"),
            ("人类遗传病及其检测和预防", "human genetic disease, screening and prevention", "U"),
            ("调查人群中的遗传病", "investigation: genetic disease in a population", "A")]),
        ("4", "生物的多样性和适应性是进化的结果", "Diversity and adaptation result from evolution", [
            ("生物有共同祖先的证据", "evidence for common ancestry", "K"),
            ("自然选择与适应的形成", "natural selection and adaptation", "U"),
            ("种群基因频率的变化与自然选择", "gene pool, allele frequencies and selection", "M"),
            ("隔离与物种的形成", "isolation and speciation", "U"),
            ("协同进化与生物多样性的形成", "coevolution and the origin of biodiversity", "U")]),
    ]),
    ("3", "选择性必修1 稳态与调节", "Selective compulsory 1: homeostasis and regulation", [
        ("1", "内环境与稳态", "Internal environment and homeostasis", [
            ("细胞生活的环境（内环境的组成与理化性质）", "the internal environment: composition and properties", "U"),
            ("内环境的稳态及其调节机制", "homeostasis and its regulation network", "U"),
            ("模拟生物体维持pH的稳定", "experiment: buffering of pH", "A")]),
        ("2", "神经调节", "Nervous regulation", [
            ("神经调节的结构基础", "structural basis: nervous system, neurons", "K"),
            ("反射与反射弧", "reflexes and the reflex arc", "U"),
            ("神经冲动的产生和传导（兴奋在神经纤维上的传导）", "nerve impulses: resting and action potentials", "M"),
            ("兴奋在神经元之间的传递（突触）", "synaptic transmission", "M"),
            ("神经系统的分级调节", "hierarchical control by the nervous system", "U"),
            ("人脑的高级功能", "higher functions of the human brain", "K")]),
        ("3", "体液调节", "Humoral regulation", [
            ("激素与内分泌系统（激素的发现）", "hormones and the endocrine system", "U"),
            ("激素调节的过程（血糖调节、分级调节与反馈调节）", "hormone regulation: blood glucose, axes and feedback", "M"),
            ("体液调节与神经调节的关系（体温、水盐平衡）", "humoral and nervous regulation: temperature, water and salt", "M")]),
        ("4", "免疫调节", "Immune regulation", [
            ("免疫系统的组成和功能", "immune system: organs, cells, molecules, functions", "U"),
            ("体液免疫", "humoral immunity", "M"),
            ("细胞免疫", "cell-mediated immunity", "M"),
            ("免疫失调", "immune disorders: allergy, autoimmunity, immunodeficiency", "U"),
            ("免疫学的应用", "applications: vaccines, transplantation", "U")]),
        ("5", "植物生命活动的调节", "Regulation of plant life", [
            ("植物生长素的发现与作用", "auxin: discovery and effects", "M"),
            ("其他植物激素及其相互作用", "other plant hormones and their interactions", "U"),
            ("植物生长调节剂的应用（探索促进插条生根的最适浓度）", "plant growth regulators; optimal concentration for rooting", "A"),
            ("环境因素参与调节植物的生命活动", "environmental factors: light, temperature, gravity", "U")]),
    ]),
    ("4", "选择性必修2 生物与环境", "Selective compulsory 2: organisms and the environment", [
        ("1", "种群及其动态", "Populations and their dynamics", [
            ("种群的数量特征", "population characteristics", "U"),
            ("种群密度的调查方法（样方法、标记重捕法）", "estimating population density", "A"),
            ("种群数量的变化（J形、S形增长）", "population growth: J and S curves", "M"),
            ("培养液中酵母菌种群数量的变化", "experiment: yeast population in culture", "A"),
            ("影响种群数量变化的因素", "factors affecting population size", "U")]),
        ("2", "群落及其演替", "Communities and succession", [
            ("群落的物种组成与种间关系", "species composition and interspecific relations", "U"),
            ("群落的空间结构、季节性与生态位", "community structure, seasonality and niche", "U"),
            ("研究土壤中小动物类群的丰富度", "investigation: richness of soil animals", "A"),
            ("群落的主要类型", "main community types", "K"),
            ("群落的演替", "succession", "U")]),
        ("3", "生态系统及其稳定性", "Ecosystems and their stability", [
            ("生态系统的结构（组成成分、食物链和食物网）", "ecosystem structure: components, food webs", "U"),
            ("生态系统的能量流动", "energy flow", "M"),
            ("生态系统的物质循环（碳循环、生物富集）", "matter cycling: carbon cycle, biomagnification", "M"),
            ("生态系统的信息传递", "information transfer in ecosystems", "U"),
            ("生态系统的稳定性", "ecosystem stability: resistance and resilience", "U"),
            ("设计制作生态缸与探究土壤微生物的分解作用", "experiments: sealed ecosystem; soil microbial decomposition", "A")]),
        ("4", "人与环境", "Humans and the environment", [
            ("人类活动对生态环境的影响（生态足迹）", "human impact: ecological footprint, global problems", "U"),
            ("生物多样性及其保护", "biodiversity and its conservation", "U"),
            ("生态工程", "ecological engineering and its principles", "U")]),
    ]),
    ("5", "选择性必修3 生物技术与工程", "Selective compulsory 3: biotechnology and engineering", [
        ("1", "发酵工程", "Fermentation engineering", [
            ("传统发酵技术的应用（果酒、果醋、泡菜）", "traditional fermentation: wine, vinegar, pickles", "A"),
            ("微生物的培养技术（培养基、无菌技术）", "microbial culture: media and aseptic technique", "M"),
            ("微生物的选择培养和计数", "selective culture and counting of microbes", "A"),
            ("发酵工程及其应用", "industrial fermentation and its applications", "U")]),
        ("2", "细胞工程", "Cell engineering", [
            ("植物组织培养", "plant tissue culture", "M"),
            ("植物体细胞杂交及植物细胞工程的应用", "plant somatic hybridisation and applications", "U"),
            ("动物细胞培养", "animal cell culture; stem cells", "U"),
            ("动物细胞融合与单克隆抗体", "cell fusion and monoclonal antibodies", "M"),
            ("动物体细胞核移植技术", "somatic cell nuclear transfer (cloning)", "U"),
            ("胚胎工程", "embryo engineering", "U")]),
        ("3", "基因工程", "Genetic engineering", [
            ("重组DNA技术的基本工具", "tools: restriction enzymes, ligase, vectors", "M"),
            ("基因工程的基本操作程序", "the genetic engineering procedure", "M"),
            ("DNA片段的扩增（PCR）及电泳鉴定", "PCR amplification and gel electrophoresis", "A"),
            ("DNA的粗提取与鉴定", "experiment: crude DNA extraction and identification", "A"),
            ("基因工程的应用", "applications of genetic engineering", "U"),
            ("蛋白质工程的原理和应用", "protein engineering", "U")]),
        ("4", "生物技术的安全性与伦理问题", "Safety and ethics of biotechnology", [
            ("转基因产品的安全性", "safety of transgenic products", "K"),
            ("关注生殖性克隆人", "reproductive human cloning", "K"),
            ("禁止生物武器", "banning biological weapons", "K")]),
    ]),
]

# points the Beijing paper does not examine as written items: none -- the 2020 exam explanation covers all five books
# and the required experiments; ethics points are examined at "know".
NOT_EXAMINED = set()

# prerequisite edges (the standard's concept order / "builds on"): point -> its prerequisites
PREREQ = {
    "1.1.6": ["1.1.1"], "1.1.7": ["1.1.1"], "1.1.8": ["1.1.4", "1.1.5", "1.1.6"],
    "1.2.2": ["1.1.5", "1.1.6"], "1.2.4": ["1.2.2", "1.2.3"], "1.2.5": ["1.2.3", "1.3.3"], "1.2.3": ["1.3.1"],
    "1.3.2": ["1.3.1"], "1.4.1": ["1.2.2", "1.1.2"], "1.4.2": ["1.4.1"], "1.4.3": ["1.4.2", "1.5.3"],
    "1.4.4": ["1.2.4"], "1.4.5": ["1.4.1"], "1.5.1": ["1.1.6"], "1.5.2": ["1.5.1"], "1.5.4": ["1.5.1", "1.5.3"],
    "1.5.5": ["1.5.4"], "1.5.6": ["1.5.4"], "1.5.7": ["1.2.3"], "1.5.8": ["1.5.7", "1.5.3"], "1.5.9": ["1.5.8"],
    "1.6.1": ["1.2.5"], "1.6.2": ["1.6.1"], "1.6.3": ["1.6.1"], "1.6.4": ["1.6.3"],
    "2.1.2": ["1.1.7"], "2.1.3": ["2.1.2"], "2.1.4": ["2.1.2"], "2.1.5": ["2.1.2", "1.1.6"], "2.1.6": ["2.1.5", "2.1.3"],
    "2.1.7": ["2.1.5"], "2.2.2": ["2.2.1"], "2.2.3": ["2.2.1"], "2.2.4": ["1.6.1"], "2.2.5": ["2.2.4"],
    "2.2.6": ["2.2.4"], "2.2.7": ["2.2.6", "2.2.1"], "2.3.1": ["2.1.2", "2.1.3"], "2.3.2": ["2.2.4", "2.2.2"],
    "2.3.3": ["2.2.4", "2.2.6"], "2.3.4": ["2.3.3", "1.6.2"], "2.3.5": ["2.3.1", "2.3.2", "2.3.3"],
    "2.3.6": ["2.3.1", "2.3.3", "2.2.7"], "2.3.7": ["2.3.6"], "2.4.2": ["2.4.1"], "2.4.3": ["2.4.2", "2.2.1"],
    "2.4.4": ["2.4.3"], "2.4.5": ["2.4.4"],
    "3.1.2": ["1.4.1", "1.2.2"], "3.2.3": ["3.2.1"], "3.2.4": ["3.2.3", "3.1.1"], "3.2.5": ["3.2.1", "1.2.4"],
    "3.3.2": ["3.2.1"], "3.3.3": ["3.3.2"],
    "3.4.2": ["3.4.1"], "3.4.3": ["3.4.1", "3.4.2"], "3.4.4": ["3.4.2", "3.4.3"],
    "3.5.2": ["3.5.1"], "3.5.3": ["3.5.1", "3.5.2"], "3.5.4": ["3.5.1"],
    "4.1.2": ["4.1.1"], "4.1.3": ["4.1.1"], "4.1.4": ["4.1.3"], "4.1.5": ["4.1.3"],
    "4.2.2": ["4.2.1"], "4.2.5": ["4.2.1"], "4.3.1": ["4.2.1"], "4.3.2": ["4.3.1", "2.2.7", "2.2.4"],
    "4.3.3": ["4.3.1", "2.2.4"], "4.3.5": ["4.3.2", "4.3.3", "4.3.4"], "4.3.6": ["4.3.5"],
    "4.4.1": ["4.3.5"], "4.4.2": ["2.4.5"], "4.4.3": ["4.3.2", "4.3.3"],
    "5.1.1": ["2.2.4"], "5.1.3": ["5.1.2"], "5.1.4": ["5.1.2", "5.1.3"],
    "5.2.1": ["1.6.3"], "5.2.2": ["5.2.1"], "5.2.3": ["1.6.3"], "5.2.4": ["5.2.3", "3.4.2"], "5.2.5": ["5.2.3"],
    "5.2.6": ["5.2.5", "2.2.5"], "5.3.1": ["2.1.2"], "5.3.2": ["5.3.1", "2.1.3"], "5.3.3": ["2.1.3"],
    "5.3.4": ["2.1.2"], "5.3.5": ["5.3.2"], "5.3.6": ["5.3.2", "2.1.5"],
    "5.4.1": ["5.3.5"], "5.4.2": ["5.2.5"], "5.4.3": ["5.3.5"],
}

# PEP 2019 sections: (book, chapter, section, title, [point keys]).  Section keys: "c.s" = chapter c section s;
# "c.exN" = the N-th "inquiry / practice" activity of chapter c.
P = "pep"
SECTIONS = [
    ("bx1", "1", "1.1", "细胞是生命活动的基本单位", ["1.2.1", "1.3.1"]),
    ("bx1", "1", "1.2", "细胞的多样性和统一性", ["1.3.2", "1.2.1"]),
    ("bx1", "1", "1.ex1", "探究·实践 使用高倍显微镜观察几种细胞", ["1.3.3"]),
    ("bx1", "2", "2.1", "细胞中的元素和化合物", ["1.1.1", "1.1.8"]),
    ("bx1", "2", "2.2", "细胞中的无机物", ["1.1.2", "1.1.3"]),
    ("bx1", "2", "2.3", "细胞中的糖类和脂质", ["1.1.4", "1.1.5"]),
    ("bx1", "2", "2.4", "蛋白质是生命活动的主要承担者", ["1.1.6"]),
    ("bx1", "2", "2.5", "核酸是遗传信息的携带者", ["1.1.7"]),
    ("bx1", "2", "2.ex1", "探究·实践 检测生物组织中的糖类、脂肪和蛋白质", ["1.1.8"]),
    ("bx1", "3", "3.1", "细胞膜的结构和功能", ["1.2.2"]),
    ("bx1", "3", "3.2", "细胞器之间的分工合作", ["1.2.3", "1.2.4"]),
    ("bx1", "3", "3.3", "细胞核的结构和功能", ["1.2.5"]),
    ("bx1", "3", "3.ex1", "探究·实践 用高倍显微镜观察叶绿体和细胞质的流动", ["1.2.6"]),
    ("bx1", "3", "3.ex2", "探究·实践 尝试制作真核细胞的三维结构模型", ["1.2.3"]),
    ("bx1", "4", "4.1", "被动运输", ["1.4.1", "1.4.2"]),
    ("bx1", "4", "4.2", "主动运输与胞吞、胞吐", ["1.4.3", "1.4.4"]),
    ("bx1", "4", "4.ex1", "探究·实践 探究植物细胞的吸水和失水", ["1.4.5"]),
    ("bx1", "5", "5.1", "降低化学反应活化能的酶", ["1.5.1", "1.5.2"]),
    ("bx1", "5", "5.2", "细胞的能量“货币”ATP", ["1.5.3"]),
    ("bx1", "5", "5.3", "细胞呼吸的原理和应用", ["1.5.4", "1.5.5"]),
    ("bx1", "5", "5.4", "光合作用与能量转化", ["1.5.7", "1.5.8", "1.5.9"]),
    ("bx1", "5", "5.ex1", "探究·实践 探究酵母菌细胞呼吸的方式", ["1.5.6"]),
    ("bx1", "6", "6.1", "细胞的增殖", ["1.6.1"]),
    ("bx1", "6", "6.2", "细胞的分化", ["1.6.3"]),
    ("bx1", "6", "6.3", "细胞的衰老和死亡", ["1.6.4"]),
    ("bx1", "6", "6.ex1", "探究·实践 观察根尖分生区组织细胞的有丝分裂", ["1.6.2"]),
    ("bx2", "1", "1.1", "孟德尔的豌豆杂交实验（一）", ["2.2.1"]),
    ("bx2", "1", "1.2", "孟德尔的豌豆杂交实验（二）", ["2.2.2"]),
    ("bx2", "1", "1.ex1", "探究·实践 性状分离比的模拟实验", ["2.2.3"]),
    ("bx2", "2", "2.1", "减数分裂和受精作用", ["2.2.4", "2.2.5"]),
    ("bx2", "2", "2.2", "基因在染色体上", ["2.2.6"]),
    ("bx2", "2", "2.3", "伴性遗传", ["2.2.7"]),
    ("bx2", "3", "3.1", "DNA是主要的遗传物质", ["2.1.1"]),
    ("bx2", "3", "3.2", "DNA的结构", ["2.1.2"]),
    ("bx2", "3", "3.3", "DNA的复制", ["2.1.3"]),
    ("bx2", "3", "3.4", "基因通常是有遗传效应的DNA片段", ["2.1.4"]),
    ("bx2", "3", "3.ex1", "探究·实践 制作DNA双螺旋结构模型", ["2.1.2"]),
    ("bx2", "4", "4.1", "基因指导蛋白质的合成", ["2.1.5", "2.1.6"]),
    ("bx2", "4", "4.2", "基因表达与性状的关系", ["2.1.7"]),
    ("bx2", "5", "5.1", "基因突变和基因重组", ["2.3.1", "2.3.2", "2.3.5"]),
    ("bx2", "5", "5.2", "染色体变异", ["2.3.3", "2.3.5"]),
    ("bx2", "5", "5.3", "人类遗传病", ["2.3.6"]),
    ("bx2", "5", "5.ex1", "探究·实践 低温诱导植物细胞染色体数目的变化", ["2.3.4"]),
    ("bx2", "5", "5.ex2", "探究·实践 调查人群中的遗传病", ["2.3.7"]),
    ("bx2", "6", "6.1", "生物有共同祖先的证据", ["2.4.1"]),
    ("bx2", "6", "6.2", "自然选择与适应的形成", ["2.4.2"]),
    ("bx2", "6", "6.3", "种群基因组成的变化与物种的形成", ["2.4.3", "2.4.4"]),
    ("bx2", "6", "6.4", "协同进化与生物多样性的形成", ["2.4.5"]),
    ("xb1", "1", "1.1", "细胞生活的环境", ["3.1.1"]),
    ("xb1", "1", "1.2", "内环境的稳态", ["3.1.2"]),
    ("xb1", "1", "1.ex1", "探究·实践 模拟生物体维持pH的稳定", ["3.1.3"]),
    ("xb1", "2", "2.1", "神经调节的结构基础", ["3.2.1"]),
    ("xb1", "2", "2.2", "神经调节的基本方式", ["3.2.2"]),
    ("xb1", "2", "2.3", "神经冲动的产生和传导", ["3.2.3", "3.2.4"]),
    ("xb1", "2", "2.4", "神经系统的分级调节", ["3.2.5"]),
    ("xb1", "2", "2.5", "人脑的高级功能", ["3.2.6"]),
    ("xb1", "3", "3.1", "激素与内分泌系统", ["3.3.1"]),
    ("xb1", "3", "3.2", "激素调节的过程", ["3.3.2"]),
    ("xb1", "3", "3.3", "体液调节与神经调节的关系", ["3.3.3"]),
    ("xb1", "4", "4.1", "免疫系统的组成和功能", ["3.4.1"]),
    ("xb1", "4", "4.2", "特异性免疫", ["3.4.2", "3.4.3"]),
    ("xb1", "4", "4.3", "免疫失调", ["3.4.4"]),
    ("xb1", "4", "4.4", "免疫学的应用", ["3.4.5"]),
    ("xb1", "5", "5.1", "植物生长素", ["3.5.1"]),
    ("xb1", "5", "5.2", "其他植物激素", ["3.5.2"]),
    ("xb1", "5", "5.3", "植物生长调节剂的应用", ["3.5.3"]),
    ("xb1", "5", "5.4", "环境因素参与调节植物的生命活动", ["3.5.4"]),
    ("xb1", "5", "5.ex1", "探究·实践 探索植物生长调节剂的应用", ["3.5.3"]),
    ("xb2", "1", "1.1", "种群的数量特征", ["4.1.1", "4.1.2"]),
    ("xb2", "1", "1.2", "种群数量的变化", ["4.1.3"]),
    ("xb2", "1", "1.3", "影响种群数量变化的因素", ["4.1.5"]),
    ("xb2", "1", "1.ex1", "探究·实践 调查草地中某种双子叶植物的种群密度", ["4.1.2"]),
    ("xb2", "1", "1.ex2", "探究·实践 培养液中酵母菌种群数量的变化", ["4.1.4"]),
    ("xb2", "2", "2.1", "群落的结构", ["4.2.1", "4.2.2"]),
    ("xb2", "2", "2.2", "群落的主要类型", ["4.2.4"]),
    ("xb2", "2", "2.3", "群落的演替", ["4.2.5"]),
    ("xb2", "2", "2.ex1", "探究·实践 研究土壤中小动物类群的丰富度", ["4.2.3"]),
    ("xb2", "3", "3.1", "生态系统的结构", ["4.3.1"]),
    ("xb2", "3", "3.2", "生态系统的能量流动", ["4.3.2"]),
    ("xb2", "3", "3.3", "生态系统的物质循环", ["4.3.3"]),
    ("xb2", "3", "3.4", "生态系统的信息传递", ["4.3.4"]),
    ("xb2", "3", "3.5", "生态系统的稳定性", ["4.3.5"]),
    ("xb2", "3", "3.ex1", "探究·实践 探究土壤微生物的分解作用", ["4.3.6", "4.3.3"]),
    ("xb2", "3", "3.ex2", "探究·实践 设计制作生态缸，观察其稳定性", ["4.3.6", "4.3.5"]),
    ("xb2", "3", "3.ex3", "探究·实践 调查当地某生态系统中的能量流动情况", ["4.3.2"]),
    ("xb2", "4", "4.1", "人类活动对生态环境的影响", ["4.4.1"]),
    ("xb2", "4", "4.2", "生物多样性及其保护", ["4.4.2"]),
    ("xb2", "4", "4.3", "生态工程", ["4.4.3"]),
    ("xb2", "4", "4.ex1", "探究·实践 搜集保护生物多样性的实例", ["4.4.2"]),
    ("xb2", "4", "4.ex2", "探究·实践 调查当地的环境状况，提出保护环境的建议或行动计划", ["4.4.1"]),
    ("xb3", "1", "1.1", "传统发酵技术的应用", ["5.1.1"]),
    ("xb3", "1", "1.2", "微生物的培养技术及应用", ["5.1.2", "5.1.3"]),
    ("xb3", "1", "1.3", "发酵工程及其应用", ["5.1.4"]),
    ("xb3", "1", "1.ex1", "探究·实践 制作传统发酵食品", ["5.1.1"]),
    ("xb3", "2", "2.1", "植物细胞工程", ["5.2.1", "5.2.2"]),
    ("xb3", "2", "2.2", "动物细胞工程", ["5.2.3", "5.2.4", "5.2.5"]),
    ("xb3", "2", "2.3", "胚胎工程", ["5.2.6"]),
    ("xb3", "3", "3.1", "重组DNA技术的基本工具", ["5.3.1"]),
    ("xb3", "3", "3.2", "基因工程的基本操作程序", ["5.3.2"]),
    ("xb3", "3", "3.3", "基因工程的应用", ["5.3.5"]),
    ("xb3", "3", "3.4", "蛋白质工程的原理和应用", ["5.3.6"]),
    ("xb3", "3", "3.ex1", "探究·实践 DNA的粗提取与鉴定", ["5.3.4"]),
    ("xb3", "3", "3.ex2", "探究·实践 DNA片段的扩增及电泳鉴定", ["5.3.3"]),
    ("xb3", "4", "4.1", "转基因产品的安全性", ["5.4.1"]),
    ("xb3", "4", "4.2", "关注生殖性克隆人", ["5.4.2"]),
    ("xb3", "4", "4.3", "禁止生物武器", ["5.4.3"]),
]
BOOKS = {"bx1": "compulsory 1: molecules and cells", "bx2": "compulsory 2: heredity and evolution",
         "xb1": "selective compulsory 1: homeostasis and regulation", "xb2": "selective compulsory 2: organisms and environment",
         "xb3": "selective compulsory 3: biotechnology and engineering"}
TOC_SRC = ("PEP 2019 biology TOC; cross-checked with mmlong818/k12-knowledge-points (pep-cn high-school biology chapter "
           "paths); re-verify against the plan 09 C.2 textbook PDFs")

# what each syllabus document is and whether it exists (B.3, measured by web search 2026-12-01)
SYLLABI = [
    {"id": "cs-2017-2020", "title": "Curriculum standard for high-school Biology, 2017 ed., 2020 rev. (MOE)",
     "role": "teaching syllabus", "status": "current", "used_for": "tree, level"},
    {"id": "bj-kaoshi-shuoming-2020", "title": "Beijing equal-grade exam explanation (kaoshi shuoming), Biology, 2020 (BEEA)",
     "role": "exam specification", "status": "current (2020 edition, first new-curriculum exam)", "used_for": "exam_level, paper shape",
     "note": "states the paper is written on the 2017 curriculum standard; 100 points, 90 min; part 1 = 15 single-choice "
             "items (30 points), part 2 = 6 multi-part items (70 points); targets the four core competences (life "
             "concepts, scientific thinking, scientific inquiry, social responsibility); copy seen on zxxk.com soft/13442790"},
    {"id": "gkpj-2019", "title": "China gaokao evaluation system (MOE National Education Examinations Authority, 2019)",
     "role": "exam framework", "status": "current", "used_for": "exam_level_src"},
    {"id": "moe-dagang", "title": "National gaokao exam syllabus (kaoshi dagang) and its explanation (MOE NEEA)",
     "role": "exam syllabus", "status": "discontinued",
     "note": "NEEA stopped issuing the national exam syllabus from 2020 (2021 gaokao notice no.1); last edition 2019, old curriculum"},
    {"id": "bj-paper-analysis", "title": "BEEA per-year expert analysis of the Beijing biology paper (2020 onward)",
     "role": "exam evidence", "status": "current (published each year)",
     "note": "2020 analysis: items drawn from textbook experiments (q4, q5, q14), Chinese research contexts in 4 of 6 "
             "long items, genetics of hybrid rice (q21), photosynthesis D1 protein reading item; input to E.2 weights"},
]


def build():
    rows, keys = [], {}
    for m, mname, men, units in TREE:
        rows.append({"id": f"biology.K.{m}", "name": mname, "name_en": men, "parent": None, "level": None})
        for u, uname, uen, points in units:
            rows.append({"id": f"biology.K.{m}.{u}", "name": uname, "name_en": uen, "parent": f"biology.K.{m}", "level": None})
            for p, (pname, pen, lv) in enumerate(points, 1):
                k = f"{m}.{u}.{p}"
                r = {"id": f"biology.K.{k}", "name": pname, "name_en": pen, "parent": f"biology.K.{m}.{u}", "level": L[lv],
                     "level_src": STD, "exam_level": None if k in NOT_EXAMINED else L[lv], "exam_level_src": EXAM_SRC,
                     "weight": None, "prereq": [f"biology.K.{x}" for x in PREREQ.get(k, [])], "textbook": []}
                rows.append(r); keys[k] = r
    bad = [f"{k}->{x}" for k, xs in PREREQ.items() for x in [k] + xs if x not in keys]
    assert not bad, f"PREREQ names unknown points: {bad}"
    secs = []
    for book, ch, sec, title, pts in SECTIONS:
        secs.append({"edition": P, "book": book, "book_en": BOOKS[book], "chapter": ch, "section": sec, "title": title,
                     "knowledge": [f"biology.K.{p}" for p in pts], "toc_src": TOC_SRC})
        for p in pts:
            keys[p]["textbook"].append({"edition": P, "book": book, "chapter": ch, "section": sec})
    return rows, secs


def main():
    rows, secs = build()
    d = KB / "biology"; d.mkdir(parents=True, exist_ok=True)
    for name, data in (("knowledge.jsonl", rows), ("textbooks.jsonl", secs), ("syllabi.jsonl", SYLLABI)):
        (d / name).write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in data), encoding="utf-8")
    pts = [r for r in rows if r["level"]]
    print(f"biology: {len(rows)} rows ({len(pts)} points), {len(secs)} textbook sections, {len(SYLLABI)} syllabus docs -> {d}")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""kb_steps -- plan 06 Phase K K.1-K.3: step-level knowledge + clusters (called by bin/kb.py steps|embed|cluster).

    python3 bin/kb.py steps <subject> [--limit N]        # K.1 LLM split of every solutions[] into steps (resumable)
    python3 bin/kb.py embed <subject>                    # K.2 bge-m3 vectors for steps + stems (batched, resumable)
    python3 bin/kb.py cluster <subject> [--check]        # K.3 EVoC layers, two views, names, datamapplot HTML

Files (kb/<subject>/, K owns them; items/*.jsonl stay read-only -- one writer per kb file, the E / M writers own items):
  methods.jsonl   the method vocabulary {id, name, name_en, example, src: seed|llm}; a new method is appended with the
                  step that introduced it as its example.
  steps.jsonl     one row per item {item, sol_hash, model, solutions:[{i, src, method, steps:[{k, text, method, kp:[[id, w]]}]}],
                  knowledge}; knowledge = union of the step kp (the item's E.2 tags are NOT overwritten -- agreement printed).
  emb/            steps.npy, stems.npy (float16, L2-normalised), index.jsonl, codes.npy -- gitignored, rebuilt.
  clusters.jsonl  {id, view, layer, size, persistence, name, kp_mix, method_mix, sample} per cluster; view = text (bge-m3 of
                  the step) | code (compact ids, below) | stem.
  step_clusters.jsonl  {step, text, code, stem} -> the best-layer cluster per view (-1 = noise) ("write cluster back").
The second view (owner's earlier idea, as EAEval devui_to_tracing/src/cp-encoder.ts encodes a trajectory): every step
becomes a compact code -- frequency-ranked short ids, M<n> = method, K<n> = knowledge point, the most frequent id is 1 --
e.g. "M3K12" for the step and "M1K40>M3K12" with its predecessor; the vectors are the bag of those codes (TF-IDF, L2)."""
import hashlib
import json
import os
import re
import sys
import threading
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KB = Path(os.environ.get("KB_DIR") or ROOT / "kb")
STEPPER = os.environ.get("KB_STEPPER", "gpt-6.1-sol")
NAMER = os.environ.get("KB_NAMER", "gpt-6.1-sol")
WORKERS = int(os.environ.get("KB_WORKERS", "8"))
VENV = os.environ.get("KB_VENV", "/workspace/kbk-venv/bin/python")   # torch-cpu + transformers + evoc + datamapplot
BGE = os.environ.get("KB_BGE", "BAAI/bge-m3")
EAEVAL = os.environ.get("EAEVAL", "/workspace/EAEval_Codebase/EAEval_calibration")

# Seed method vocabulary (math).  One reasoning MOVE each, so a weakness in a method can span many knowledge points.
SEED = {"math": [
    ("定义直接计算", "compute directly from the definition"), ("公式代入", "substitute into a formula"),
    ("等价变形化简", "equivalent transformation / simplification"), ("因式分解", "factorisation"),
    ("配方", "completing the square"), ("换元", "substitution of variable"), ("待定系数", "undetermined coefficients"),
    ("分类讨论（参数）", "case split on a parameter"), ("分类讨论（情形）", "case split on cases / positions"),
    ("数形结合", "use the graph / figure"), ("构造函数", "construct an auxiliary function"),
    ("求导判断单调性", "derivative -> monotonicity"), ("求导求极值最值", "derivative -> extrema"),
    ("零点存在性与个数", "existence / count of zeros"), ("不等式放缩", "bounding / scaling an inequality"),
    ("基本不等式", "AM-GM / basic inequality"), ("恒成立转化为最值", "for-all condition -> extreme value"),
    ("参变分离", "separate the parameter"), ("建立空间直角坐标系", "set up 3D coordinates"),
    ("法向量求角与距离", "normal vector -> angle / distance"), ("线面垂直平行的判定", "perpendicular / parallel theorems"),
    ("联立方程韦达定理", "simultaneous equations + Vieta"), ("设而不求", "set but not solve"),
    ("弦长与面积公式", "chord length / area formula"), ("几何条件代数化", "translate a geometric condition into algebra"),
    ("三角恒等变换", "trigonometric identities"), ("正余弦定理解三角形", "law of sines / cosines"),
    ("三角函数图像性质", "trig graph properties"), ("数列通项求法", "general term of a sequence"),
    ("数列求和（错位相减/裂项）", "sequence sums (shift-subtract / telescoping)"), ("数学归纳与递推", "induction / recursion"),
    ("等差等比性质", "arithmetic / geometric properties"), ("计数原理与排列组合", "counting / permutations"),
    ("概率计算（古典/独立/条件）", "probability computation"), ("分布列与期望方差", "distribution, mean, variance"),
    ("统计图表读取与估计", "read statistics charts / estimate"), ("向量运算与坐标表示", "vector operations / coordinates"),
    ("复数运算", "complex number arithmetic"), ("集合运算", "set operations"), ("逻辑与充要条件判断", "logic / necessary-sufficient"),
    ("逐项检验排除", "test each option and eliminate"), ("特殊值法", "special values"), ("反证法", "proof by contradiction"),
    ("对称性与周期性", "symmetry / periodicity"), ("函数性质（奇偶单调）", "function properties: parity, monotonicity"),
    ("新定义题理解与转化", "understand and translate a newly defined concept"), ("结论检验与作答", "check and state the answer"),
    ],
    # plan 11 E.5 (english): one reading / language MOVE each -- a weakness in a move spans many knowledge points
    "english": [
    ("定位原文信息", "locate the detail in the text"), ("同义替换识别", "match a paraphrase / synonym"),
    ("推断隐含意义", "infer an implied meaning"), ("概括主旨大意", "summarise the main idea"),
    ("判断作者态度意图", "judge the writer's attitude / purpose"), ("根据上下文猜词义", "guess a word's meaning from context"),
    ("指代关系判断", "resolve a reference (it / this / they)"), ("篇章结构分析", "analyse text structure / paragraph role"),
    ("逻辑关系与连接词", "logical relation / linking word"), ("上下文语义衔接", "check coherence with the sentences around"),
    ("原词复现与呼应", "spot a repeated / echoed word"), ("逐项检验排除", "test each option and eliminate"),
    ("词义辨析", "distinguish near-synonyms"), ("固定搭配与短语", "fixed collocation / phrase"),
    ("词性与构词转换", "word class / word formation"), ("动词时态语态", "verb tense / voice"),
    ("非谓语动词", "non-finite verb form"), ("主谓一致", "subject-verb agreement"),
    ("从句引导词选择", "choose a clause connector (relative / noun / adverbial)"), ("冠词代词介词", "article / pronoun / preposition"),
    ("情态动词与虚拟语气", "modal verb / subjunctive"), ("句子成分分析", "parse the sentence (subject, verb, object)"),
    ("听力关键词捕捉", "catch the key words in listening"), ("审题明确写作任务", "read the task: purpose, audience, points"),
    ("列提纲组织内容", "outline and organise the content"), ("运用高级词汇句式", "use richer vocabulary / sentence patterns"),
    ("段落衔接过渡", "link paragraphs / transitions"), ("观点论证与举例", "support a view with reasons / examples"),
    ("续写情节构思", "plan a story continuation consistent with the text"), ("结合自身经历表达观点", "give a personal view from one's own experience"),
    ("结论检验与作答", "check and state the answer"),
    ],
    # plan 08 E.5 (chemtry): one chemistry reasoning MOVE each -- a weakness in a move spans many knowledge points
    "chemtry": [
    ("提取题给信息", "extract the given information (text, figure, table)"), ("物质类别与性质推断", "infer a substance's class / properties"),
    ("元素推断（位构性）", "identify elements from position-structure-property"), ("原子结构与核外电子排布", "atomic structure / electron configuration"),
    ("化学键与分子结构判断", "bonding / molecular structure / hybridisation"), ("晶体结构分析与计算", "crystal structure analysis / calculation"),
    ("元素周期律比较", "compare by periodic trends"), ("书写化学方程式", "write a chemical equation"),
    ("书写离子方程式", "write an ionic equation"), ("氧化还原分析（化合价/电子守恒）", "redox analysis: oxidation states / electron balance"),
    ("守恒法计算（质量/原子/电荷）", "conservation calculation: mass / atom / charge"), ("物质的量与化学计量计算", "mole / stoichiometry calculation"),
    ("热化学与盖斯定律", "thermochemistry / Hess's law"), ("反应速率分析与计算", "reaction rate analysis / calculation"),
    ("化学平衡移动判断", "Le Chatelier: predict equilibrium shift"), ("平衡常数与转化率计算", "equilibrium constant / conversion calculation"),
    ("图像曲线分析", "read a curve / graph"), ("电离与水解平衡分析", "ionisation / hydrolysis equilibrium"),
    ("溶液中离子浓度比较", "compare ion concentrations in solution (charge / material / proton balance)"), ("pH与Ksp计算", "pH / Ksp calculation"),
    ("原电池与电解池分析", "galvanic / electrolytic cell analysis"), ("电极反应式书写", "write an electrode half-equation"),
    ("有机官能团识别与性质", "identify functional groups and their reactions"), ("有机反应类型判断", "classify an organic reaction"),
    ("有机合成路线推断", "deduce an organic synthesis route / unknown structure"), ("同分异构体书写与计数", "write / count isomers"),
    ("工艺流程分析", "analyse an industrial process flow"), ("实验装置与操作评价", "evaluate apparatus / operation"),
    ("物质分离提纯与检验", "separate, purify and test substances"), ("实验方案设计与控制变量", "design an experiment / control variables"),
    ("现象解释与原因分析", "explain an observation / give the reason"), ("逐项检验排除", "test each option and eliminate"),
    ("结论检验与作答", "check and state the answer"),
    ],
    # plan 16 B.1 (physics): one physics reasoning MOVE each -- a weakness in a move spans many knowledge points
    "physics": [
    ("提取题给信息", "extract the given information (text, figure, table)"), ("确定研究对象与过程", "choose the object / system and the process"),
    ("建立物理模型", "build a physical model (point mass, ideal gas, uniform field ...)"), ("受力分析", "free-body / force analysis"),
    ("运动过程分析", "analyse the motion stage by stage"), ("运动学公式计算", "kinematics equations"),
    ("牛顿第二定律列式", "write Newton's second law"), ("整体法与隔离法", "whole-system vs isolated-body method"),
    ("圆周运动向心力分析", "circular motion: centripetal force"), ("万有引力与天体运动", "gravitation / orbits"),
    ("动能定理", "work-energy theorem"), ("机械能守恒与能量守恒", "conservation of mechanical / total energy"),
    ("动量定理与动量守恒", "impulse-momentum / conservation of momentum"), ("功与功率计算", "work and power calculation"),
    ("电场力与电场能分析", "electric force / field / potential energy"), ("带电粒子在场中运动", "charged particle in a field"),
    ("电路分析与欧姆定律", "circuit analysis / Ohm's law"), ("电磁感应（楞次定律/法拉第定律）", "electromagnetic induction: Lenz / Faraday"),
    ("安培力与洛伦兹力", "Ampere / Lorentz force"), ("交流电与变压器", "alternating current / transformer"),
    ("振动与波的分析", "oscillation / wave analysis"), ("光的折射反射与干涉", "optics: reflection, refraction, interference"),
    ("热学与气体状态方程", "thermodynamics / gas laws"), ("原子与原子核物理", "atomic / nuclear physics"),
    ("图像分析（斜率/面积）", "read a graph: slope / area"), ("临界与极值条件分析", "critical / extreme condition"),
    ("矢量合成与分解", "compose / resolve vectors"), ("对称与等效法", "symmetry / equivalence method"),
    ("比例与估算", "proportion / order-of-magnitude estimate"), ("单位与量纲检验", "units / dimensional check"),
    ("实验原理与器材选择", "experiment principle / choose apparatus"), ("实验数据处理与误差分析", "process data / error analysis"),
    ("科学论证与解释现象", "argue scientifically / explain a phenomenon"), ("逐项检验排除", "test each option and eliminate"),
    ("结论检验与作答", "check and state the answer"),
],
    # plan 16 E.1 (chinese): one reading / writing MOVE each -- a weakness in a move spans many texts and knowledge points
    "chinese": [
    ("审题定位答题区间", "read the question and locate the answer region in the text"), ("筛选整合文本信息", "select and combine information"),
    ("分层概括要点", "summarise in layered points"), ("把握文章主旨与观点", "grasp the main idea / the author's view"),
    ("推断作者意图与态度", "infer the author's intent / attitude"), ("分析论证结构与方法", "analyse argument structure / method"),
    ("分析表现手法与修辞", "analyse a technique / rhetorical device"), ("分析结构与行文思路", "analyse structure / line of thought"),
    ("分析人物形象", "analyse a character"), ("分析情节与环境作用", "analyse plot / setting and its function"),
    ("赏析语言风格与表达效果", "appreciate language style / effect"), ("结合语境解释词句含义", "explain a word / sentence in context"),
    ("比较异同", "compare two texts / views"), ("联系材料迁移运用", "link materials / apply to a new case"),
    ("文言实词虚词推断", "infer a classical content / function word"), ("文言句式判断", "identify a classical sentence pattern"),
    ("文言翻译（落实关键词）", "translate classical Chinese (key words rendered)"), ("文言断句", "punctuate classical text"),
    ("古代文化常识判断", "ancient cultural knowledge"), ("诗歌意象与意境分析", "poem: imagery / mood"),
    ("诗歌情感与主旨把握", "poem: emotion / theme"), ("诗歌手法鉴赏", "poem: appreciate a technique"),
    ("名句默写与识记", "recite / recall a famous line"), ("字音字形辨析", "pronunciation / character form"),
    ("词语与成语辨析", "word / idiom usage"), ("病句辨析与修改", "spot and fix a faulty sentence"),
    ("语句衔接与连贯", "sentence linkage / coherence"), ("标点符号运用", "punctuation"),
    ("名著内容与人物理解", "classic novel: content / characters"), ("审题立意", "essay: interpret the prompt and set the thesis"),
    ("构思谋篇与选材", "essay: plan the structure and choose material"), ("论据与论证展开", "essay: evidence and argument"),
    ("记叙描写与抒情", "essay: narration / description / feeling"), ("组织语言规范作答", "write the answer in proper form"),
    ("逐项检验排除", "test each option and eliminate"), ("结论检验与作答", "check and state the answer"),
    ],
    "biology": [
    ("提取题给信息", "extract the given information (text, figure, table)"), ("新情境信息迁移", "transfer textbook knowledge to a new context / passage"),
    ("结构与功能相适应分析", "structure-function reasoning"), ("细胞结构与物质组成判断", "cell structure / molecular composition"),
    ("物质跨膜运输分析", "transport across membranes"), ("酶与ATP分析", "enzymes / ATP"),
    ("光合作用与细胞呼吸分析", "photosynthesis / cellular respiration"), ("细胞分裂过程分析（有丝/减数）", "cell division: mitosis / meiosis"),
    ("细胞分化衰老与凋亡", "differentiation / ageing / apoptosis"), ("遗传规律与分离比推断", "Mendelian ratios: segregation / independent assortment"),
    ("遗传系谱图分析", "pedigree analysis"), ("伴性遗传与连锁判断", "sex-linked inheritance / linkage"),
    ("遗传概率计算", "genetic probability calculation"), ("DNA复制转录与翻译分析", "DNA replication / transcription / translation"),
    ("基因表达调控与表观遗传", "gene regulation / epigenetics"), ("变异类型判断（突变/重组/染色体）", "classify a variation: mutation / recombination / chromosomal"),
    ("进化与种群基因频率", "evolution / allele frequency"), ("神经调节分析", "nervous regulation: reflex arc, potentials, synapse"),
    ("激素调节与反馈", "hormonal regulation / feedback"), ("免疫调节分析", "immune regulation"),
    ("植物激素作用分析", "plant hormones"), ("内环境稳态分析", "homeostasis of the internal environment"),
    ("种群与群落分析", "populations / communities"), ("生态系统能量流动与物质循环", "ecosystem energy flow / matter cycling"),
    ("生态计算（能量传递/种群数量）", "ecological calculation: energy transfer / population size"), ("生物技术与工程原理", "biotechnology: gene / cell / fermentation engineering"),
    ("实验目的与变量确定", "experiment aim / independent, dependent, controlled variables"), ("实验设计与对照设置", "design an experiment / set controls"),
    ("预测实验结果与结论", "predict results and conclusions"), ("图表数据分析", "analyse a graph / table of data"),
    ("构建模型与概念图", "build a model / concept map"), ("科学论证与解释现象", "argue scientifically / explain a phenomenon"),
    ("社会责任与应用判断", "apply to health, environment, society"), ("逐项检验排除", "test each option and eliminate"),
    ("结论检验与作答", "check and state the answer"),
]}

PROMPT = """You are a Beijing high-school {subj} teacher.  Split EVERY solution of the question below into steps: one
step = one reasoning move (one transformation, one judgement, one computation or one conclusion).  For each step give:
- text: the step's content in the solution's own language (keep the original wording and formulas, may compress, <= 120 chars)
- method: one id from the METHODS table; only when none fits write "new:<Chinese name>|<English name>" (a general,
  reusable method name -- never this question's specific content)
- kp: the 1-3 knowledge point ids (ONLY ids from the KNOWLEDGE POINTS table) the step uses, each with a weight; weights sum to 1
Output JSON only: {{"solutions":[{{"i":0,"steps":[{{"text":"...","method":"{subj}.M.3","kp":[["{subj}.K.1.1.2",1.0]]}}]}}]}}

METHODS
{methods}

KNOWLEDGE POINTS
{tree}

QUESTION
{stem}

{sols}"""

_lock = threading.Lock()


def jl(path):
    return [json.loads(l) for l in Path(path).read_text(encoding="utf-8").splitlines() if l.strip()] if Path(path).exists() else []


def items(subject):
    return [json.loads(l) for f in sorted((KB / subject / "items").glob("*.jsonl"))
            for l in f.read_text(encoding="utf-8").splitlines() if l.strip()]


def leaves(subject):
    k = jl(KB / subject / "knowledge.jsonl")
    par = {x.get("parent") for x in k}
    return [x for x in k if x["id"] not in par]


def sol_hash(it):
    return hashlib.sha1(json.dumps([s.get("text", "") for s in it.get("solutions") or []], ensure_ascii=False).encode()).hexdigest()[:12]


def methods(subject):
    f = KB / subject / "methods.jsonl"
    if not f.exists():
        rows = [{"id": f"{subject}.M.{i + 1}", "name": zh, "name_en": en, "src": "seed"} for i, (zh, en) in enumerate(SEED[subject])]
        f.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    return jl(f)


def add_method(subject, spec, example, vocab):
    """`new:<zh name>|<en name>` -> an id; appended once (same name -> same id), with the step that introduced it as the example."""
    zh, _, en = spec[4:].partition("|")
    zh = zh.strip()[:30]
    with _lock:
        for m in vocab:
            if m["name"] == zh:
                return m["id"]
        mid = f"{subject}.M.{max(int(m['id'].rsplit('.', 1)[1]) for m in vocab) + 1}"
        row = {"id": mid, "name": zh, "name_en": en.strip()[:60], "example": example[:200], "src": "llm"}
        vocab.append(row)
        with open(KB / subject / "methods.jsonl", "a", encoding="utf-8") as fh:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
        return mid


def steps(subject, limit=None, model=STEPPER, workers=WORKERS, sources=None):
    """K.1; plan 16 A.0: sources = source-id prefixes (e.g. ["bjgk", "hd-", "xc-"]) restricts the split to those papers,
    so a subject can be split real -> mock -> textbook in order or sharded over two workers; None = every item"""
    sys.path.insert(0, str(ROOT / "bin")); import kb_verify as V  # noqa: E402  (chat(): lserver + 429 back-off)
    vocab = methods(subject)
    lv = leaves(subject); leaf_ids = {x["id"] for x in lv}
    tree = "\n".join(f"{x['id']} {x['name']}" for x in lv)
    out = KB / subject / "steps.jsonl"
    done = {(r["item"], r["sol_hash"]) for r in jl(out)}
    todo = [it for it in items(subject) if it.get("solutions") and (it["id"], sol_hash(it)) not in done
            and (not sources or str(it.get("source") or "").startswith(tuple(sources)))]
    if limit:
        todo = todo[:limit]
    print(f"K.1 {subject}: {len(todo)} items to split with {model} ({len(done)} done, {len(vocab)} methods, {len(lv)} leaf points)", flush=True)
    stat = Counter()

    def one(it):
        sols = it["solutions"]
        st = "\n".join([it.get("stem") or ""] + list(it.get("choices") or []))[:2500]
        body = "\n\n".join(f"SOLUTION {i} ({s.get('method') or s.get('src')})\n{(s.get('text') or '')[:3000]}" for i, s in enumerate(sols))
        ms = "\n".join(f"{m['id']} {m['name']}" for m in vocab)
        r = V.chat(model, PROMPT.format(subj=subject, methods=ms, tree=tree, stem=st, sols=body))
        if "solutions" not in r:
            return it, None, r.get("error", "no solutions")
        rows = []
        for s in r["solutions"]:
            i = s.get("i")
            if not isinstance(i, int) or not 0 <= i < len(sols):
                continue
            ss = []
            for k, x in enumerate(s.get("steps") or []):
                txt = str(x.get("text") or "").strip()
                if not txt:
                    continue
                m = str(x.get("method") or "")
                if m.startswith("new:"):
                    m = add_method(subject, m, txt, vocab)
                elif m not in {v["id"] for v in vocab}:
                    m = None
                kp = [[a, float(w)] for a, w in (x.get("kp") or []) if a in leaf_ids][:3] if all(
                    isinstance(p, (list, tuple)) and len(p) == 2 for p in (x.get("kp") or [])) else []
                tot = sum(w for _, w in kp) or 1.0
                ss.append({"k": len(ss), "text": txt[:300], "method": m, "kp": [[a, round(w / tot, 3)] for a, w in kp]})
            rows.append({"i": i, "src": sols[i].get("src"), "method": sols[i].get("method"), "steps": ss})
        if not rows or not any(r_["steps"] for r_ in rows):
            return it, None, "empty"
        know = sorted({a for r_ in rows for s in r_["steps"] for a, _ in s["kp"]})
        return it, {"item": it["id"], "sol_hash": sol_hash(it), "model": model, "solutions": rows, "knowledge": know}, None

    t0 = time.time(); n = 0
    with ThreadPoolExecutor(workers) as ex:
        for it, row, err in ex.map(one, todo):
            n += 1
            if row:
                with _lock, open(out, "a", encoding="utf-8") as fh:
                    fh.write(json.dumps(row, ensure_ascii=False) + "\n")
                stat["ok"] += 1
            else:
                stat["fail"] += 1; stat[f"err:{str(err)[:40]}"] += 1
            if n % 50 == 0:
                print(f"  {n}/{len(todo)} ok {stat['ok']} fail {stat['fail']}  {n / (time.time() - t0) * 60:.0f}/min  methods {len(vocab)}", flush=True)
    print(f"K.1 {subject}: {dict(stat)} in {(time.time() - t0) / 60:.1f} min; methods {len(vocab)}", flush=True)
    return 0 if stat["ok"] or not todo else 1


# near-duplicate methods the LLM appended (MEASURED at 2600/3669 items): rows stay (append-only), merged by `same_as`
SAME_AS = {"math": {"逆向推理": "逆向分析", "辅助点构造": "辅助元素构造", "辅助线构造": "辅助元素构造", "斜二测作图": "斜二测画法",
                    "几何体示意图绘制": "空间几何体直观图绘制", "空间几何示意作图": "空间几何体直观图绘制", "极限运算": "极限计算",
                    "极限定义应用": "数列极限定义应用"}}


def merge_methods(subject):
    """write same_as onto the duplicate rows of methods.jsonl (idempotent); returns {id: canonical id}"""
    f = KB / subject / "methods.jsonl"; rows = jl(f); by = {r["name"]: r["id"] for r in rows}
    for r in rows:
        c = SAME_AS.get(subject, {}).get(r["name"])
        if c in by:
            r["same_as"] = by[c]
    f.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    return {r["id"]: r.get("same_as", r["id"]) for r in rows}


def flat_steps(subject):
    """every step of the LATEST row per item (a re-split after the solutions changed supersedes the old row); a merged
    method (methods.jsonl same_as) is read as its canonical id"""
    rows = {}
    for r in jl(KB / subject / "steps.jsonl"):
        rows[r["item"]] = r
    its = {it["id"]: it for it in items(subject)}
    canon = {r["id"]: r.get("same_as", r["id"]) for r in jl(KB / subject / "methods.jsonl")}
    out = []
    for iid, r in rows.items():
        if iid not in its:
            continue
        for s in r["solutions"]:
            prev = None
            for x in s["steps"]:
                m = canon.get(x["method"], x["method"])
                out.append({"step": f"{iid}#s{s['i']}.{x['k']}", "item": iid, "sol": s["i"], "k": x["k"], "text": x["text"],
                            "method": m, "kp": x["kp"], "prev_method": prev})
                prev = m
    return out, rows, its


def main_venv(cmd, subject, extra=()):
    """embed / cluster need torch + evoc (the venv); kb.py runs them there"""
    import subprocess
    return subprocess.call([VENV, str(Path(__file__).resolve()), cmd, subject, *extra])


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["steps", "embed", "cluster", "assign-near", "assign-new"])
    ap.add_argument("subject")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--sources", help="steps: comma list of source-id prefixes (plan 16 A.0)")
    a = ap.parse_args()
    if a.cmd == "steps":
        sys.exit(steps(a.subject, a.limit, sources=a.sources and a.sources.split(",")))
    import kb_embed  # noqa: E402  (venv side)
    sys.exit(kb_embed.embed(a.subject) if a.cmd == "embed" else kb_embed.assign_near(a.subject) if a.cmd == "assign-near"
             else kb_embed.assign_new(a.subject) if a.cmd == "assign-new"
             else kb_embed.cluster(a.subject, a.check))

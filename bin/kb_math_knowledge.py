#!/usr/bin/env python3
"""Build kb/math/knowledge.jsonl, kb/math/textbooks.jsonl and kb/math/syllabi.jsonl (plan 06 Phase B).

Tree = the national high-school Mathematics curriculum standard (2017 ed., 2020 rev.): module (theme, split by
compulsory / selective compulsory) -> unit -> point.  Id = math.K.<module>.<unit>.<point>.  `level` is the standard's
required level (know / understand / master / apply), `exam_level` the level the Beijing paper examines, with its source
in `exam_level_src` (see SYLLABI: the MOE exam syllabus was discontinued from 2020, so the exam level follows the
curriculum standard + the gaokao evaluation system; optional '*' sections and modelling / inquiry activities are not
examined as written items).  `weight` stays null until plan 06 E.2 tags the 10 Beijing papers.
`textbook` maps the sections (x.y level) of PEP A edition (pep-a) and PEP B edition (pep-b) onto the points.

    python3 bin/kb_math_knowledge.py            # writes the three files into $KB_DIR/math (default study/kb/math)
"""
import json
import os
from pathlib import Path

KB = Path(os.environ.get("KB_DIR") or Path(__file__).resolve().parents[1] / "kb")

STD = "curriculum standard 2017 ed. 2020 rev."
EXAM_SRC = "curriculum standard 2017/2020 + China gaokao evaluation system 2019 (MOE exam syllabus discontinued from 2020)"

# module, unit, point rows: (key, name, name_en, level).  K = know, U = understand, M = master, A = apply.
L = {"K": "know", "U": "understand", "M": "master", "A": "apply"}
TREE = [
    ("1", "预备知识", "Preliminaries (compulsory)", [
        ("1", "集合", "Sets", [
            ("集合的含义与表示", "meaning and notation of sets", "U"),
            ("集合间的基本关系", "subset and equality", "U"),
            ("集合的基本运算", "union, intersection, complement", "M"),
            ("Venn图表示集合关系与运算", "Venn diagrams", "A")]),
        ("2", "常用逻辑用语", "Common logical terms", [
            ("充分条件、必要条件、充要条件", "sufficient / necessary / iff conditions", "U"),
            ("全称量词与存在量词", "universal and existential quantifiers", "U"),
            ("全称量词命题与存在量词命题的否定", "negation of quantified propositions", "M")]),
        ("3", "相等关系与不等关系", "Equality and inequality", [
            ("等式与不等式的性质", "properties of equalities and inequalities", "M"),
            ("基本不等式", "AM-GM inequality and its use for extrema", "M")]),
        ("4", "从函数观点看一元二次方程和一元二次不等式", "Quadratic equations and inequalities via functions", [
            ("二次函数与一元二次方程的关系", "quadratic function and quadratic equation", "U"),
            ("一元二次不等式的解法", "solving quadratic inequalities", "M"),
            ("一元二次方程根与系数的关系", "Vieta relations", "U")]),
    ]),
    ("2", "函数（必修）", "Functions (compulsory)", [
        ("1", "函数概念与性质", "Function concept and properties", [
            ("函数的概念（定义域、值域）", "function concept, domain, range", "U"),
            ("函数的表示法（解析法、图象法、列表法、分段函数）", "representations, piecewise functions", "M"),
            ("函数的单调性与最值", "monotonicity and extrema", "M"),
            ("函数的奇偶性", "parity (odd / even)", "M"),
            ("函数的周期性", "periodicity", "U")]),
        ("2", "幂函数、指数函数、对数函数", "Power, exponential, logarithmic functions", [
            ("幂函数", "power functions", "U"),
            ("有理数指数幂与实数指数幂的运算", "rational and real exponents", "M"),
            ("指数函数的概念、图象与性质", "exponential functions", "M"),
            ("对数的概念与运算性质", "logarithms and their rules", "M"),
            ("对数函数的概念、图象与性质", "logarithmic functions", "M"),
            ("指数函数与对数函数互为反函数", "exp and log as inverse functions", "K"),
            ("不同函数增长速度的比较", "comparing growth rates", "U")]),
        ("3", "三角函数", "Trigonometric functions", [
            ("任意角与弧度制", "general angles and radians", "U"),
            ("任意角三角函数的定义", "trigonometric functions of any angle", "U"),
            ("同角三角函数基本关系与诱导公式", "basic identities and reduction formulas", "M"),
            ("正弦、余弦、正切函数的图象与性质", "graphs and properties of sin, cos, tan", "M"),
            ("函数y=Asin(ωx+φ)的图象与性质", "y = A sin(wx + phi)", "M"),
            ("两角和与差的三角函数公式", "sum and difference formulas", "M"),
            ("二倍角公式与简单的三角恒等变换", "double-angle formulas and identities", "M"),
            ("三角函数的应用（周期现象建模）", "modelling periodic phenomena", "A")]),
        ("4", "函数应用", "Function applications", [
            ("函数的零点与方程的解", "zeros of functions and roots of equations", "U"),
            ("零点存在定理与二分法", "intermediate value theorem and bisection", "U"),
            ("函数模型及其应用", "function models in real problems", "A")]),
    ]),
    ("3", "几何与代数（必修）", "Geometry and algebra (compulsory)", [
        ("1", "平面向量及其应用", "Plane vectors and applications", [
            ("向量的概念与几何表示", "vector concept and representation", "U"),
            ("向量的线性运算（加法、减法、数乘）", "linear operations of vectors", "M"),
            ("平面向量基本定理与坐标表示", "basis theorem and coordinates", "M"),
            ("平面向量的数量积", "dot product", "M"),
            ("向量在平面几何与物理中的应用", "vectors in geometry and physics", "A"),
            ("余弦定理与正弦定理", "laws of cosines and sines", "M"),
            ("解三角形的应用（测量问题）", "solving triangles in applications", "A")]),
        ("2", "复数", "Complex numbers", [
            ("复数的概念与几何意义", "complex numbers and the complex plane", "U"),
            ("复数的四则运算", "arithmetic of complex numbers", "M"),
            ("复数的三角表示（选学）", "trigonometric form of complex numbers (optional)", "K")]),
        ("3", "立体几何初步", "Solid geometry basics", [
            ("基本立体图形的结构特征", "basic solids", "U"),
            ("斜二测画法与直观图", "oblique drawings", "K"),
            ("简单几何体的表面积与体积", "surface area and volume", "M"),
            ("平面的基本事实与推论", "axioms of planes", "U"),
            ("空间点、直线、平面的位置关系", "positions of points, lines, planes", "U"),
            ("直线、平面平行的判定与性质", "parallelism of lines and planes", "M"),
            ("直线、平面垂直的判定与性质", "perpendicularity of lines and planes", "M"),
            ("空间角（异面直线所成角、线面角、二面角）的概念", "angles in space (concepts)", "U")]),
    ]),
    ("4", "概率与统计（必修）", "Probability and statistics (compulsory)", [
        ("1", "概率", "Probability", [
            ("样本空间与随机事件", "sample space and events", "U"),
            ("事件的关系与运算", "relations and operations of events", "U"),
            ("古典概型", "classical probability", "M"),
            ("概率的基本性质", "basic properties of probability", "U"),
            ("事件的相互独立性", "independent events", "U"),
            ("频率与概率（随机模拟）", "frequency, probability, simulation", "U")]),
        ("2", "统计", "Statistics", [
            ("获取数据的途径与随机抽样（简单随机、分层抽样）", "data collection and sampling", "U"),
            ("统计图表（频率分布直方图等）", "statistical charts and histograms", "M"),
            ("用样本估计总体的集中趋势参数（平均数、中位数、众数）", "measures of central tendency", "M"),
            ("用样本估计总体的离散程度参数（方差、标准差）", "measures of dispersion", "M"),
            ("百分位数", "percentiles", "U"),
            ("统计案例分析", "statistical case study", "A")]),
    ]),
    ("5", "数学建模活动与数学探究活动（必修）", "Modelling and inquiry activities (compulsory)", [
        ("1", "数学建模活动与数学探究活动", "Modelling and inquiry", [
            ("数学建模活动（必修）", "mathematical modelling project", "A"),
            ("数学探究活动（必修）", "mathematical inquiry project", "A")]),
    ]),
    ("6", "函数（选择性必修）", "Functions (selective compulsory)", [
        ("1", "数列", "Sequences", [
            ("数列的概念与表示（通项、递推）", "sequences, general term, recurrence", "U"),
            ("等差数列的通项与前n项和", "arithmetic sequences and sums", "M"),
            ("等比数列的通项与前n项和", "geometric sequences and sums", "M"),
            ("数列求和方法与综合应用", "summation techniques and applications", "A"),
            ("数学归纳法（选学）", "mathematical induction (optional)", "U")]),
        ("2", "一元函数导数及其应用", "Derivatives of one-variable functions", [
            ("导数的概念及其几何意义（切线）", "derivative concept, tangent lines", "U"),
            ("基本初等函数的导数公式与运算法则", "derivative rules", "M"),
            ("简单复合函数的导数", "chain rule for simple composites", "M"),
            ("利用导数研究函数的单调性", "monotonicity via derivatives", "M"),
            ("利用导数研究函数的极值与最值", "extrema via derivatives", "M"),
            ("导数的综合应用（不等式、零点、优化问题）", "derivative applications: inequalities, zeros, optimisation", "A")]),
    ]),
    ("7", "几何与代数（选择性必修）", "Geometry and algebra (selective compulsory)", [
        ("1", "空间向量与立体几何", "Space vectors and solid geometry", [
            ("空间向量及其线性运算", "space vectors and linear operations", "U"),
            ("空间向量基本定理与坐标表示", "basis theorem and coordinates in space", "M"),
            ("空间向量的数量积", "dot product in space", "M"),
            ("用空间向量证明平行与垂直", "parallelism and perpendicularity by vectors", "M"),
            ("用空间向量求空间角与距离", "angles and distances by vectors", "A")]),
        ("2", "平面解析几何", "Plane analytic geometry", [
            ("直线的倾斜角与斜率", "inclination and slope", "U"),
            ("直线方程的几种形式", "forms of line equations", "M"),
            ("两直线的位置关系、交点与距离公式", "two lines, intersection, distance formulas", "M"),
            ("圆的标准方程与一般方程", "equations of circles", "M"),
            ("直线与圆、圆与圆的位置关系", "line-circle and circle-circle positions", "M"),
            ("椭圆的定义、标准方程与几何性质", "ellipse", "M"),
            ("双曲线的定义、标准方程与几何性质", "hyperbola", "U"),
            ("抛物线的定义、标准方程与几何性质", "parabola", "M"),
            ("直线与圆锥曲线的位置关系（综合问题）", "line and conic: combined problems", "A"),
            ("曲线与方程（坐标法）", "curves and equations, coordinate method", "U")]),
    ]),
    ("8", "概率与统计（选择性必修）", "Probability and statistics (selective compulsory)", [
        ("1", "计数原理", "Counting", [
            ("分类加法与分步乘法计数原理", "addition and multiplication principles", "M"),
            ("排列与排列数", "permutations", "M"),
            ("组合与组合数", "combinations", "M"),
            ("二项式定理与杨辉三角", "binomial theorem and Pascal's triangle", "M")]),
        ("2", "概率（随机变量及其分布）", "Random variables and distributions", [
            ("条件概率与乘法公式", "conditional probability and multiplication rule", "U"),
            ("全概率公式（与贝叶斯公式）", "law of total probability (and Bayes)", "U"),
            ("离散型随机变量及其分布列", "discrete random variables and distributions", "M"),
            ("离散型随机变量的均值与方差", "expectation and variance", "M"),
            ("二项分布", "binomial distribution", "M"),
            ("超几何分布", "hypergeometric distribution", "U"),
            ("正态分布", "normal distribution", "U")]),
        ("3", "统计（成对数据的统计分析）", "Paired data analysis", [
            ("成对数据的统计相关性与样本相关系数", "correlation and sample correlation coefficient", "U"),
            ("一元线性回归模型与最小二乘法", "simple linear regression, least squares", "U"),
            ("2×2列联表与独立性检验", "2x2 contingency table and independence test", "U")]),
    ]),
    ("9", "数学建模活动与数学探究活动（选择性必修）", "Modelling and inquiry activities (selective compulsory)", [
        ("1", "数学建模活动与数学探究活动", "Modelling and inquiry", [
            ("数学建模活动（选择性必修）", "mathematical modelling project", "A"),
            ("数学探究活动（选择性必修）", "mathematical inquiry project", "A")]),
    ]),
]

# points not examined as written items in the Beijing paper (optional '*' content; project activities)
NOT_EXAMINED = {"3.2.3", "6.1.5", "5.1.1", "5.1.2", "9.1.1", "9.1.2"}

# prerequisite edges the standard states (theme order / "builds on"): point or unit -> its prerequisites
PREREQ = {
    "2.1.1": ["1.1.1"], "1.2.1": ["1.1.2"], "1.4.2": ["1.3.1", "1.4.1"], "1.4.1": ["2.1.1"],
    "2.2.3": ["2.2.2"], "2.2.5": ["2.2.4", "2.2.3"], "2.2.6": ["2.2.5", "2.2.3"], "2.2.4": ["2.2.2"],
    "2.3.2": ["2.3.1", "2.1.1"], "2.3.3": ["2.3.2"], "2.3.4": ["2.3.3", "2.1.3", "2.1.4", "2.1.5"], "2.3.5": ["2.3.4"],
    "2.3.6": ["2.3.3"], "2.3.7": ["2.3.6"], "2.4.1": ["2.1.1"], "2.4.2": ["2.4.1"],
    "3.1.2": ["3.1.1"], "3.1.3": ["3.1.2"], "3.1.4": ["3.1.2"], "3.1.6": ["3.1.4", "2.3.2"], "3.2.2": ["3.1.2"],
    "3.2.3": ["3.2.2", "2.3.6"], "3.3.3": ["3.3.1"], "3.3.6": ["3.3.5"], "3.3.7": ["3.3.6"],
    "4.1.3": ["4.1.1", "4.1.2"], "4.1.5": ["4.1.3"], "4.2.3": ["4.2.2"], "4.2.4": ["4.2.3"],
    "6.1.2": ["6.1.1"], "6.1.3": ["6.1.1"], "6.1.4": ["6.1.2", "6.1.3"], "6.1.5": ["6.1.1"],
    "6.2.1": ["2.1.1"], "6.2.2": ["6.2.1", "2.2.1", "2.2.2", "2.2.4", "2.2.5"], "6.2.3": ["6.2.2"],
    "6.2.4": ["6.2.2", "2.1.3"], "6.2.5": ["6.2.4"], "6.2.6": ["6.2.4", "6.2.5"],
    "7.1.1": ["3.1.2"], "7.1.2": ["7.1.1", "3.1.3"], "7.1.3": ["7.1.2", "3.1.4"], "7.1.4": ["7.1.3", "3.3.6", "3.3.7"],
    "7.1.5": ["7.1.4", "3.3.8"], "7.2.2": ["7.2.1"], "7.2.3": ["7.2.2"], "7.2.5": ["7.2.4", "7.2.3"],
    "7.2.6": ["7.2.2"], "7.2.7": ["7.2.6"], "7.2.8": ["7.2.6"], "7.2.9": ["7.2.5", "7.2.6", "7.2.8"],
    "7.2.10": ["7.2.1"],
    "8.1.2": ["8.1.1"], "8.1.3": ["8.1.1"], "8.1.4": ["8.1.2", "8.1.3"], "8.2.1": ["4.1.4", "4.1.5"],
    "8.2.2": ["8.2.1"], "8.2.3": ["4.1.3"], "8.2.4": ["8.2.3"], "8.2.5": ["8.2.4", "4.1.5"], "8.2.6": ["8.2.3", "8.1.3"],
    "8.2.7": ["4.2.4", "8.2.4"], "8.3.1": ["4.2.3"], "8.3.2": ["8.3.1"], "8.3.3": ["4.1.5"],
}

# textbook sections (x.y level): (edition, book, chapter, section, title, [point keys])
# pep-a = PEP A edition, toc from the K12 knowledge-points checklist (pep-cn A edition paths) + publisher TOC.
# pep-b = PEP B edition, toc from the publisher TOC (to be re-verified against the C.2 PDFs).
A = "pep-a"
B = "pep-b"
SECTIONS = [
    (A, "bx1", "1", "1.1", "集合的概念", ["1.1.1"]),
    (A, "bx1", "1", "1.2", "集合间的基本关系", ["1.1.2"]),
    (A, "bx1", "1", "1.3", "集合的基本运算", ["1.1.3", "1.1.4"]),
    (A, "bx1", "1", "1.4", "充分条件与必要条件", ["1.2.1"]),
    (A, "bx1", "1", "1.5", "全称量词与存在量词", ["1.2.2", "1.2.3"]),
    (A, "bx1", "2", "2.1", "等式性质与不等式性质", ["1.3.1"]),
    (A, "bx1", "2", "2.2", "基本不等式", ["1.3.2"]),
    (A, "bx1", "2", "2.3", "二次函数与一元二次方程、不等式", ["1.4.1", "1.4.2", "1.4.3"]),
    (A, "bx1", "3", "3.1", "函数的概念及其表示", ["2.1.1", "2.1.2"]),
    (A, "bx1", "3", "3.2", "函数的基本性质", ["2.1.3", "2.1.4"]),
    (A, "bx1", "3", "3.3", "幂函数", ["2.2.1"]),
    (A, "bx1", "3", "3.4", "函数的应用（一）", ["2.4.3"]),
    (A, "bx1", "4", "4.1", "指数", ["2.2.2"]),
    (A, "bx1", "4", "4.2", "指数函数", ["2.2.3"]),
    (A, "bx1", "4", "4.3", "对数", ["2.2.4"]),
    (A, "bx1", "4", "4.4", "对数函数", ["2.2.5", "2.2.6", "2.2.7"]),
    (A, "bx1", "4", "4.5", "函数的应用（二）", ["2.4.1", "2.4.2", "2.4.3"]),
    (A, "bx1", "4", "建模", "数学建模 建立函数模型解决实际问题", ["5.1.1"]),
    (A, "bx1", "5", "5.1", "任意角和弧度制", ["2.3.1"]),
    (A, "bx1", "5", "5.2", "三角函数的概念", ["2.3.2", "2.3.3"]),
    (A, "bx1", "5", "5.3", "诱导公式", ["2.3.3"]),
    (A, "bx1", "5", "5.4", "三角函数的图象与性质", ["2.3.4", "2.1.5"]),
    (A, "bx1", "5", "5.5", "三角恒等变换", ["2.3.6", "2.3.7"]),
    (A, "bx1", "5", "5.6", "函数y=Asin(ωx+φ)", ["2.3.5"]),
    (A, "bx1", "5", "5.7", "三角函数的应用", ["2.3.8"]),
    (A, "bx2", "6", "6.1", "平面向量的概念", ["3.1.1"]),
    (A, "bx2", "6", "6.2", "平面向量的运算", ["3.1.2", "3.1.4"]),
    (A, "bx2", "6", "6.3", "平面向量基本定理及坐标表示", ["3.1.3"]),
    (A, "bx2", "6", "6.4", "平面向量的应用", ["3.1.5", "3.1.6", "3.1.7"]),
    (A, "bx2", "6", "探究", "数学探究 用向量法研究三角形的性质", ["5.1.2"]),
    (A, "bx2", "7", "7.1", "复数的概念", ["3.2.1"]),
    (A, "bx2", "7", "7.2", "复数的四则运算", ["3.2.2"]),
    (A, "bx2", "7", "7.3*", "复数的三角表示", ["3.2.3"]),
    (A, "bx2", "8", "8.1", "基本立体图形", ["3.3.1"]),
    (A, "bx2", "8", "8.2", "立体图形的直观图", ["3.3.2"]),
    (A, "bx2", "8", "8.3", "简单几何体的表面积与体积", ["3.3.3"]),
    (A, "bx2", "8", "8.4", "空间点、直线、平面之间的位置关系", ["3.3.4", "3.3.5"]),
    (A, "bx2", "8", "8.5", "空间直线、平面的平行", ["3.3.6"]),
    (A, "bx2", "8", "8.6", "空间直线、平面的垂直", ["3.3.7", "3.3.8"]),
    (A, "bx2", "9", "9.1", "随机抽样", ["4.2.1"]),
    (A, "bx2", "9", "9.2", "用样本估计总体", ["4.2.2", "4.2.3", "4.2.4", "4.2.5"]),
    (A, "bx2", "9", "9.3", "统计案例 公司员工的肥胖情况调查分析", ["4.2.6"]),
    (A, "bx2", "10", "10.1", "随机事件与概率", ["4.1.1", "4.1.2", "4.1.3", "4.1.4"]),
    (A, "bx2", "10", "10.2", "事件的相互独立性", ["4.1.5"]),
    (A, "bx2", "10", "10.3", "频率与概率", ["4.1.6"]),
    (A, "xb1", "1", "1.1", "空间向量及其运算", ["7.1.1", "7.1.3"]),
    (A, "xb1", "1", "1.2", "空间向量基本定理", ["7.1.2"]),
    (A, "xb1", "1", "1.3", "空间向量及其运算的坐标表示", ["7.1.2", "7.1.3"]),
    (A, "xb1", "1", "1.4", "空间向量的应用", ["7.1.4", "7.1.5"]),
    (A, "xb1", "2", "2.1", "直线的倾斜角与斜率", ["7.2.1"]),
    (A, "xb1", "2", "2.2", "直线的方程", ["7.2.2"]),
    (A, "xb1", "2", "2.3", "直线的交点坐标与距离公式", ["7.2.3"]),
    (A, "xb1", "2", "2.4", "圆的方程", ["7.2.4"]),
    (A, "xb1", "2", "2.5", "直线与圆、圆与圆的位置关系", ["7.2.5"]),
    (A, "xb1", "3", "3.1", "椭圆", ["7.2.6", "7.2.9"]),
    (A, "xb1", "3", "3.2", "双曲线", ["7.2.7", "7.2.9"]),
    (A, "xb1", "3", "3.3", "抛物线", ["7.2.8", "7.2.9"]),
    (A, "xb2", "4", "4.1", "数列的概念", ["6.1.1"]),
    (A, "xb2", "4", "4.2", "等差数列", ["6.1.2", "6.1.4"]),
    (A, "xb2", "4", "4.3", "等比数列", ["6.1.3", "6.1.4"]),
    (A, "xb2", "4", "4.4*", "数学归纳法", ["6.1.5"]),
    (A, "xb2", "5", "5.1", "导数的概念及其意义", ["6.2.1"]),
    (A, "xb2", "5", "5.2", "导数的运算", ["6.2.2", "6.2.3"]),
    (A, "xb2", "5", "5.3", "导数在研究函数中的应用", ["6.2.4", "6.2.5", "6.2.6"]),
    (A, "xb3", "6", "6.1", "分类加法计数原理与分步乘法计数原理", ["8.1.1"]),
    (A, "xb3", "6", "6.2", "排列与组合", ["8.1.2", "8.1.3"]),
    (A, "xb3", "6", "6.3", "二项式定理", ["8.1.4"]),
    (A, "xb3", "6", "探究", "数学探究 杨辉三角的性质与应用", ["9.1.2", "8.1.4"]),
    (A, "xb3", "7", "7.1", "条件概率与全概率公式", ["8.2.1", "8.2.2"]),
    (A, "xb3", "7", "7.2", "离散型随机变量及其分布列", ["8.2.3"]),
    (A, "xb3", "7", "7.3", "离散型随机变量的数字特征", ["8.2.4"]),
    (A, "xb3", "7", "7.4", "二项分布与超几何分布", ["8.2.5", "8.2.6"]),
    (A, "xb3", "7", "7.5", "正态分布", ["8.2.7"]),
    (A, "xb3", "8", "8.1", "成对数据的统计相关性", ["8.3.1"]),
    (A, "xb3", "8", "8.2", "一元线性回归模型及其应用", ["8.3.2"]),
    (A, "xb3", "8", "8.3", "列联表与独立性检验", ["8.3.3"]),
    (A, "xb3", "8", "建模", "数学建模 建立统计模型进行预测", ["9.1.1"]),
    # PEP B edition (4 compulsory books + 3 selective compulsory books)
    (B, "bx1", "1", "1.1", "集合", ["1.1.1", "1.1.2", "1.1.3", "1.1.4"]),
    (B, "bx1", "1", "1.2", "常用逻辑用语", ["1.2.1", "1.2.2", "1.2.3"]),
    (B, "bx1", "2", "2.1", "等式", ["1.3.1", "1.4.3"]),
    (B, "bx1", "2", "2.2", "不等式", ["1.3.1", "1.3.2", "1.4.2"]),
    (B, "bx1", "3", "3.1", "函数的概念与性质", ["2.1.1", "2.1.2", "2.1.3", "2.1.4"]),
    (B, "bx1", "3", "3.2", "函数与方程、不等式之间的关系", ["1.4.1", "2.4.1", "2.4.2"]),
    (B, "bx1", "3", "3.3", "函数的应用（一）", ["2.4.3"]),
    (B, "bx1", "3", "3.4", "数学建模活动：决定苹果的最佳出售时间点", ["5.1.1"]),
    (B, "bx2", "4", "4.1", "指数与指数函数", ["2.2.2", "2.2.3"]),
    (B, "bx2", "4", "4.2", "对数与对数函数", ["2.2.4", "2.2.5"]),
    (B, "bx2", "4", "4.3", "指数函数与对数函数的关系", ["2.2.6"]),
    (B, "bx2", "4", "4.4", "幂函数", ["2.2.1"]),
    (B, "bx2", "4", "4.5", "增长速度的比较", ["2.2.7"]),
    (B, "bx2", "4", "4.6", "函数的应用（二）", ["2.4.3"]),
    (B, "bx2", "4", "4.7", "数学建模活动：生长规律的描述", ["5.1.1"]),
    (B, "bx2", "5", "5.1", "统计", ["4.2.1", "4.2.2", "4.2.3", "4.2.4", "4.2.5"]),
    (B, "bx2", "5", "5.2", "数学探究活动：由编号样本估计总数及其模拟", ["5.1.2"]),
    (B, "bx2", "5", "5.3", "概率", ["4.1.1", "4.1.2", "4.1.3", "4.1.4", "4.1.5", "4.1.6"]),
    (B, "bx2", "5", "5.4", "统计与概率的应用", ["4.2.6"]),
    (B, "bx2", "6", "6.1", "平面向量及其线性运算", ["3.1.1", "3.1.2"]),
    (B, "bx2", "6", "6.2", "向量基本定理与向量的坐标", ["3.1.3"]),
    (B, "bx2", "6", "6.3", "平面向量线性运算的应用", ["3.1.5"]),
    (B, "bx3", "7", "7.1", "任意角的概念与弧度制", ["2.3.1"]),
    (B, "bx3", "7", "7.2", "任意角的三角函数", ["2.3.2", "2.3.3"]),
    (B, "bx3", "7", "7.3", "三角函数的性质与图象", ["2.3.4", "2.3.5", "2.1.5"]),
    (B, "bx3", "7", "7.4", "数学建模活动：周期现象的描述", ["2.3.8", "5.1.1"]),
    (B, "bx3", "8", "8.1", "向量的数量积", ["3.1.4"]),
    (B, "bx3", "8", "8.2", "三角恒等变换", ["2.3.6", "2.3.7"]),
    (B, "bx4", "9", "9.1", "正弦定理与余弦定理", ["3.1.6"]),
    (B, "bx4", "9", "9.2", "正弦定理与余弦定理的应用", ["3.1.7"]),
    (B, "bx4", "9", "9.3", "数学探究活动：得到不可达两点之间的距离", ["5.1.2"]),
    (B, "bx4", "10", "10.1", "复数及其几何意义", ["3.2.1"]),
    (B, "bx4", "10", "10.2", "复数的运算", ["3.2.2"]),
    (B, "bx4", "10", "10.3", "复数的三角形式及其运算", ["3.2.3"]),
    (B, "bx4", "11", "11.1", "空间几何体", ["3.3.1", "3.3.2", "3.3.3"]),
    (B, "bx4", "11", "11.2", "平面的基本事实与推论", ["3.3.4"]),
    (B, "bx4", "11", "11.3", "空间中的平行关系", ["3.3.5", "3.3.6"]),
    (B, "bx4", "11", "11.4", "空间中的垂直关系", ["3.3.7", "3.3.8"]),
    (B, "xb1", "1", "1.1", "空间向量及其运算", ["7.1.1", "7.1.2", "7.1.3"]),
    (B, "xb1", "1", "1.2", "空间向量在立体几何中的应用", ["7.1.4", "7.1.5"]),
    (B, "xb1", "2", "2.1", "坐标法", ["7.2.10"]),
    (B, "xb1", "2", "2.2", "直线及其方程", ["7.2.1", "7.2.2", "7.2.3"]),
    (B, "xb1", "2", "2.3", "圆及其方程", ["7.2.4", "7.2.5"]),
    (B, "xb1", "2", "2.4", "曲线与方程", ["7.2.10"]),
    (B, "xb1", "2", "2.5", "椭圆及其方程", ["7.2.6"]),
    (B, "xb1", "2", "2.6", "双曲线及其方程", ["7.2.7"]),
    (B, "xb1", "2", "2.7", "抛物线及其方程", ["7.2.8"]),
    (B, "xb1", "2", "2.8", "直线与圆锥曲线的位置关系", ["7.2.9"]),
    (B, "xb2", "3", "3.1", "排列与组合", ["8.1.1", "8.1.2", "8.1.3"]),
    (B, "xb2", "3", "3.2", "数学探究活动：生日悖论的解释", ["9.1.2"]),
    (B, "xb2", "3", "3.3", "二项式定理与杨辉三角", ["8.1.4"]),
    (B, "xb2", "4", "4.1", "条件概率与事件的独立性", ["8.2.1", "8.2.2"]),
    (B, "xb2", "4", "4.2", "随机变量", ["8.2.3", "8.2.4", "8.2.5", "8.2.6", "8.2.7"]),
    (B, "xb2", "4", "4.3", "统计模型", ["8.3.1", "8.3.2", "8.3.3"]),
    (B, "xb3", "5", "5.1", "数列基础", ["6.1.1"]),
    (B, "xb3", "5", "5.2", "等差数列", ["6.1.2"]),
    (B, "xb3", "5", "5.3", "等比数列", ["6.1.3"]),
    (B, "xb3", "5", "5.4", "数列的应用", ["6.1.4"]),
    (B, "xb3", "5", "5.5", "数学归纳法", ["6.1.5"]),
    (B, "xb3", "6", "6.1", "导数", ["6.2.1", "6.2.2", "6.2.3"]),
    (B, "xb3", "6", "6.2", "利用导数研究函数的性质", ["6.2.4", "6.2.5"]),
    (B, "xb3", "6", "6.3", "利用导数解决实际问题", ["6.2.6"]),
    (B, "xb3", "6", "6.4", "数学建模活动：描述体重与脉搏率的关系", ["9.1.1"]),
]
BOOKS = {"bx1": "compulsory book 1", "bx2": "compulsory book 2", "bx3": "compulsory book 3", "bx4": "compulsory book 4",
         "xb1": "selective compulsory book 1", "xb2": "selective compulsory book 2", "xb3": "selective compulsory book 3"}
TOC_SRC = {A: "PEP A edition 2019 TOC; cross-checked with mmlong818/k12-knowledge-points (pep-cn A edition chapter paths)",
           B: "PEP B edition 2019 publisher TOC (x.y level); re-verify against the plan 06 C.2 textbook PDFs"}

# what each syllabus document is and whether it exists (B.3, measured by web search 2026-12-01)
SYLLABI = [
    {"id": "cs-2017-2020", "title": "Curriculum standard for high-school Mathematics, 2017 ed., 2020 rev. (MOE)",
     "role": "teaching syllabus", "status": "current", "used_for": "tree, level"},
    {"id": "gkpj-2019", "title": "China gaokao evaluation system (MOE National Education Examinations Authority, 2019)",
     "role": "exam framework", "status": "current", "used_for": "exam_level_src"},
    {"id": "moe-dagang", "title": "National gaokao exam syllabus (kaoshi dagang) and its explanation (MOE NEEA)",
     "role": "exam syllabus", "status": "discontinued",
     "note": "NEEA stopped issuing the national exam syllabus from 2020 (2021 gaokao notice no.1); last edition 2019, old curriculum"},
    {"id": "bj-kaoshi-shuoming", "title": "Beijing paper exam explanation (kaoshi shuoming), Beijing Education Examinations Authority",
     "role": "exam specification", "status": "not found for the new curriculum",
     "note": "Beijing papers since 2020 are written to the curriculum standard; BEEA publishes a per-year paper analysis "
             "(e.g. 2023, 2024: covers sets, complex numbers, lines and circles, binomial theorem, conditions, trig, "
             "sequences, solid geometry, probability/statistics, conics, function/derivative)"},
]


def build():
    rows, keys = [], {}
    for m, mname, men, units in TREE:
        rows.append({"id": f"math.K.{m}", "name": mname, "name_en": men, "parent": None, "level": None})
        for u, uname, uen, points in units:
            rows.append({"id": f"math.K.{m}.{u}", "name": uname, "name_en": uen, "parent": f"math.K.{m}", "level": None})
            for p, (pname, pen, lv) in enumerate(points, 1):
                k = f"{m}.{u}.{p}"
                r = {"id": f"math.K.{k}", "name": pname, "name_en": pen, "parent": f"math.K.{m}.{u}", "level": L[lv],
                     "level_src": STD, "exam_level": None if k in NOT_EXAMINED else L[lv],
                     "exam_level_src": EXAM_SRC if k not in NOT_EXAMINED else EXAM_SRC + "; optional or project content, not a written item",
                     "weight": None, "prereq": [f"math.K.{x}" for x in PREREQ.get(k, [])], "textbook": []}
                rows.append(r); keys[k] = r
    secs = []
    for ed, book, ch, sec, title, pts in SECTIONS:
        secs.append({"edition": ed, "book": book, "book_en": BOOKS[book], "chapter": ch, "section": sec, "title": title,
                     "knowledge": [f"math.K.{p}" for p in pts], "toc_src": TOC_SRC[ed]})
        for p in pts:
            keys[p]["textbook"].append({"edition": ed, "book": book, "chapter": ch, "section": sec})
    return rows, secs


def main():
    rows, secs = build()
    d = KB / "math"; d.mkdir(parents=True, exist_ok=True)
    for name, data in (("knowledge.jsonl", rows), ("textbooks.jsonl", secs), ("syllabi.jsonl", SYLLABI)):
        (d / name).write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in data), encoding="utf-8")
    pts = [r for r in rows if r["level"]]
    print(f"math: {len(rows)} rows ({len(pts)} points), {len(secs)} textbook sections, {len(SYLLABI)} syllabus docs -> {d}")


if __name__ == "__main__":
    main()

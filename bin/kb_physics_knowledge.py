#!/usr/bin/env python3
"""Build kb/physics/knowledge.jsonl, kb/physics/textbooks.jsonl and kb/physics/syllabi.jsonl (plan 07 Phase B).

Tree = the national high-school Physics curriculum standard (2017 ed., 2020 rev.): module (the six books: three
compulsory, three selective compulsory) -> unit (the standard's theme, e.g. 1.2 "interaction and the laws of motion")
-> point (a concept / law of the theme, plus the required student experiments).  Id = physics.K.<module>.<unit>.<point>.
`level` = the standard's verb mapped to know / understand / master / apply (know/recognise -> know;
understand/explain -> understand; derive/use a law quantitatively -> master; experiments and multi-step application
-> apply).
`exam_level` = the Beijing equal-grade exam explanation 2020 (BEEA) table 2 level of the items the point covers:
"II" (understand the exact meaning and links, use it in analysis and reasoning) beats "I" (know it, recognise and use
it directly); the required experiments (table 2 part 13) are "experiment".  `exam_items` lists the table 2 item
numbers.  A point no table 2 item covers (relativity, sustainable energy, elementary particles) gets exam_level null.
`weight` stays null until plan 07 E.2 tags the 10 Beijing papers.
`textbooks.jsonl` maps every numbered section of the PEP 2019 edition (pep, the default) and the Jiaoke 2019 edition
(jiaoke, used in some districts) onto the points; end-of-chapter reviews and the preface are not sections.

    python3 bin/kb_physics_knowledge.py     # writes the three files into $KB_DIR/physics (default study/kb/physics)
"""
import json
import os
from pathlib import Path

KB = Path(os.environ.get("KB_DIR") or Path(__file__).resolve().parents[1] / "kb")

STD = "curriculum standard 2017 ed. 2020 rev."
EXAM_SRC = "Beijing physics equal-grade exam explanation 2020 (BEEA), table 2"

L = {"K": "know", "U": "understand", "M": "master", "A": "apply"}

# BEEA 2020 table 2: item number -> level ("I", "II", "E" = required experiment).  Items 1-112, measured from the PDF.
EXPL = {}
for n, lv in ((1, "I"), (2, "II"), (3, "II"), (4, "II"), (5, "II"), (6, "II"), (7, "I"), (8, "II"), (9, "II"),
              (10, "II"), (11, "I"), (12, "I"), (13, "II"), (14, "II"), (15, "I"), (16, "I"), (17, "II"), (18, "II"),
              (19, "II"), (20, "II"), (21, "I"), (22, "II"), (23, "II"), (24, "II"), (25, "II"), (26, "II"), (27, "I"),
              (28, "I"), (29, "II"), (30, "I"), (31, "I"), (32, "I"), (33, "II"), (34, "II"), (35, "II"), (36, "II"),
              (37, "II"), (38, "I"), (39, "I"), (40, "II"), (41, "I"), (42, "I"), (43, "II"), (44, "II"), (45, "II"),
              (46, "II"), (47, "I"), (48, "I"), (49, "II"), (50, "II"), (51, "II"), (52, "I"), (53, "II"), (54, "II"),
              (55, "I"), (56, "I"), (57, "II"), (58, "I"), (59, "I"), (60, "I"), (66, "II"), (71, "II"), (72, "II"),
              (112, "I")):
    EXPL[n] = lv
for n in list(range(61, 66)) + list(range(67, 71)) + list(range(73, 91)):
    EXPL[n] = "I"
for n in range(91, 112):
    EXPL[n] = "E"
assert sorted(EXPL) == list(range(1, 113))

# (module, name, name_en, [(unit, name, name_en, [(point name, name_en, level, [table 2 items])])])
TREE = [
    ("1", "必修1", "Compulsory 1: motion and force", [
        ("1", "机械运动与物理模型", "Mechanical motion and physical models", [
            ("质点 参考系", "particle model; frame of reference", "U", [1]),
            ("时间 位移 路程", "time, displacement, distance", "U", [2]),
            ("速度", "velocity", "M", [2, 3]),
            ("加速度", "acceleration", "M", [2]),
            ("匀变速直线运动的规律", "uniformly accelerated linear motion: velocity and displacement laws", "M", [4]),
            ("运动图像（x-t、v-t）", "motion graphs: x-t and v-t", "M", [4]),
            ("自由落体运动", "free fall", "U", [4]),
            ("实验：研究匀变速直线运动的特点（打点计时器）", "experiment: uniformly accelerated motion with a timer", "A", [91]),
            ("实验基础：长度的测量、误差与有效数字", "experiment basics: length measurement, error, significant figures", "A", [101])]),
        ("2", "相互作用与运动定律", "Interaction and the laws of motion", [
            ("重力 弹力 胡克定律", "gravity force, elastic force, Hooke's law", "U", [5]),
            ("摩擦力（滑动摩擦、静摩擦）", "friction: sliding and static", "U", [6, 7]),
            ("矢量和标量 力的合成和分解", "vectors and scalars; composition and resolution of forces", "M", [8, 9]),
            ("共点力的平衡", "equilibrium of concurrent forces", "A", [10]),
            ("牛顿第一定律 惯性", "Newton's first law; inertia", "U", [10]),
            ("牛顿第二定律", "Newton's second law", "M", [10]),
            ("牛顿第三定律", "Newton's third law", "U", [10]),
            ("牛顿运动定律的应用", "applying Newton's laws", "A", [10]),
            ("超重和失重", "overweight and weightlessness", "U", [10]),
            ("力学单位制", "unit systems in mechanics; SI units", "K", [112]),
            ("实验：探究弹簧形变与弹力的关系", "experiment: spring extension and force", "A", [92]),
            ("实验：探究两个互成角度的力的合成规律", "experiment: composition of two forces at an angle", "A", [93]),
            ("实验：探究加速度与力、质量的关系", "experiment: acceleration versus force and mass", "A", [94])]),
    ]),
    ("2", "必修2", "Compulsory 2: curvilinear motion and mechanical energy", [
        ("1", "曲线运动与万有引力定律", "Curvilinear motion and the law of universal gravitation", [
            ("曲线运动（速度方向、做曲线运动的条件）", "curvilinear motion: velocity direction, condition", "U", [12]),
            ("运动的合成与分解", "composition and resolution of motion", "M", [11]),
            ("平抛运动", "horizontal projectile motion", "M", [13]),
            ("斜抛运动（定性）", "oblique projectile motion (qualitative)", "K", [13]),
            ("圆周运动（线速度、角速度、周期）", "circular motion: linear and angular velocity, period", "U", [14]),
            ("向心力 向心加速度", "centripetal force and acceleration", "M", [14]),
            ("生活中的圆周运动 离心现象", "circular motion in daily life; centrifugal phenomena", "A", [15]),
            ("行星的运动（开普勒定律）", "planetary motion: Kepler's laws", "K", [16]),
            ("万有引力定律", "law of universal gravitation", "M", [16, 17]),
            ("万有引力理论的成就（天体质量）", "achievements of gravitation theory: mass of a celestial body", "A", [17]),
            ("宇宙航行（人造卫星、宇宙速度）", "space flight: satellites, cosmic velocities", "A", [17]),
            ("实验：探究平抛运动的特点", "experiment: features of projectile motion", "A", [96]),
            ("实验：探究影响向心力大小的因素", "experiment: factors of centripetal force", "A", [97]),
            ("相对论时空观与牛顿力学的局限性", "relativistic space-time; limits of Newtonian mechanics", "K", [])]),
        ("2", "机械能及其守恒定律", "Mechanical energy and its conservation", [
            ("功", "work", "M", [18]),
            ("功率", "power", "U", [18]),
            ("重力势能", "gravitational potential energy", "U", [20]),
            ("弹性势能", "elastic potential energy", "K", [21]),
            ("动能和动能定理", "kinetic energy; work-energy theorem", "A", [19]),
            ("机械能守恒定律 功能关系", "conservation of mechanical energy; work-energy relations", "A", [22]),
            ("实验：验证机械能守恒定律", "experiment: verifying conservation of mechanical energy", "A", [95])]),
    ]),
    ("3", "必修3", "Compulsory 3: electricity and magnetism", [
        ("1", "静电场", "Electrostatic field", [
            ("电荷 电荷守恒定律 静电感应", "charge, conservation of charge, induction", "U", [32, 33]),
            ("库仑定律", "Coulomb's law", "M", [33]),
            ("电场 电场强度 电场线", "electric field, field strength, field lines", "M", [34, 35]),
            ("静电的防止与利用", "electrostatic hazards and uses", "K", [38]),
            ("电势能和电势 等势面", "electric potential energy, potential, equipotentials", "U", [34, 36]),
            ("电势差", "potential difference", "M", [36]),
            ("电势差与电场强度的关系", "potential difference and field strength", "U", [37]),
            ("电容器的电容", "capacitance of a capacitor", "U", [39]),
            ("带电粒子在电场中的运动", "charged particles moving in an electric field", "A", [34, 35]),
            ("实验：观察电容器的充、放电现象", "experiment: charging and discharging a capacitor", "A", [100])]),
        ("2", "电路及其应用", "Circuits and their applications", [
            ("电源和电流", "sources and current", "U", [40]),
            ("导体的电阻 欧姆定律 电阻率", "resistance, Ohm's law, resistivity", "U", [40, 41]),
            ("半导体 超导", "semiconductors and superconductors", "K", [42]),
            ("串联电路和并联电路（电表改装）", "series and parallel circuits; meter conversion", "M", [43, 46]),
            ("电功 电功率 焦耳定律", "electrical work, power, Joule's law", "U", [44]),
            ("闭合电路的欧姆定律", "Ohm's law for a closed circuit; emf and internal resistance", "M", [45]),
            ("实验：测量金属丝的电阻率", "experiment: resistivity of a metal wire", "A", [102]),
            ("实验：练习使用多用电表", "experiment: using a multimeter", "A", [46, 103]),
            ("实验：测量电源的电动势和内阻", "experiment: emf and internal resistance of a cell", "A", [104])]),
        ("3", "电磁场与电磁波初步", "Introduction to electromagnetic fields and waves", [
            ("磁场 磁感线（电流的磁场、地磁场）", "magnetic field and field lines; field of a current; Earth's field", "K", [48, 49]),
            ("磁感应强度 磁通量", "magnetic flux density; magnetic flux", "U", [49, 53]),
            ("电磁感应现象及应用", "electromagnetic induction: phenomenon and uses", "U", [53]),
            ("电磁波的发现及应用", "discovery and uses of electromagnetic waves", "K", [75, 80]),
            ("能量量子化", "quantisation of energy", "K", [82])]),
        ("4", "能源与可持续发展", "Energy and sustainable development", [
            ("能量守恒定律 能量转化的方向性", "conservation of energy; direction of energy conversion", "U", [69]),
            ("能源与可持续发展", "energy sources and sustainable development", "K", [])]),
    ]),
    ("4", "选择性必修1", "Selective compulsory 1: momentum, vibration, waves, light", [
        ("1", "动量与动量守恒定律", "Momentum and its conservation", [
            ("动量 冲量", "momentum and impulse", "U", [23]),
            ("动量定理", "impulse-momentum theorem", "A", [23]),
            ("动量守恒定律", "conservation of momentum", "A", [24]),
            ("弹性碰撞和非弹性碰撞", "elastic and inelastic collisions", "A", [24]),
            ("反冲现象 火箭", "recoil; rockets", "U", [24]),
            ("实验：验证动量守恒定律", "experiment: verifying conservation of momentum", "A", [98])]),
        ("2", "机械振动与机械波", "Mechanical vibration and waves", [
            ("简谐运动及其描述（公式、图像）", "simple harmonic motion: formula and graph", "U", [25]),
            ("简谐运动的回复力和能量", "restoring force and energy in SHM", "U", [25]),
            ("单摆", "simple pendulum; period formula", "U", [26]),
            ("受迫振动 共振", "forced vibration; resonance", "K", [27]),
            ("机械波的形成 横波和纵波", "formation of mechanical waves; transverse and longitudinal", "U", [28]),
            ("波的图像 波速、波长和频率的关系", "wave graphs; speed, wavelength and frequency", "M", [29]),
            ("波的反射、折射、叠加、干涉和衍射", "reflection, refraction, superposition, interference, diffraction of waves", "U", [30]),
            ("多普勒效应", "Doppler effect", "K", [31]),
            ("实验：用单摆测量重力加速度", "experiment: g from a simple pendulum", "A", [99])]),
        ("3", "光及其应用", "Light and its applications", [
            ("光的折射 折射率", "refraction of light; refractive index", "M", [71]),
            ("全反射 光导纤维", "total internal reflection; optical fibres", "U", [72, 73]),
            ("光的色散", "dispersion of light", "K", [74]),
            ("光的干涉（双缝干涉条纹间距）", "interference of light; double-slit fringe spacing", "U", [77]),
            ("光的衍射", "diffraction of light", "K", [78]),
            ("光的偏振", "polarisation of light", "K", [79]),
            ("激光", "lasers: properties and uses", "K", [81]),
            ("实验：测量玻璃的折射率", "experiment: refractive index of glass", "A", [110]),
            ("实验：用双缝干涉测量光的波长", "experiment: wavelength by double-slit interference", "A", [111])]),
    ]),
    ("5", "选择性必修2", "Selective compulsory 2: electromagnetism", [
        ("1", "磁场", "Magnetic field", [
            ("安培力 左手定则", "Ampere force; left-hand rule", "A", [50]),
            ("洛伦兹力", "Lorentz force", "U", [51]),
            ("带电粒子在匀强磁场中的运动", "charged particles in a uniform magnetic field", "A", [51]),
            ("质谱仪与回旋加速器", "mass spectrometer and cyclotron", "U", [52])]),
        ("2", "电磁感应及其应用", "Electromagnetic induction and its applications", [
            ("楞次定律 右手定则", "Lenz's law; right-hand rule", "M", [54]),
            ("法拉第电磁感应定律", "Faraday's law of induction", "A", [54]),
            ("涡流 电磁阻尼 电磁驱动", "eddy currents, electromagnetic damping and drive", "K", [56]),
            ("互感和自感", "mutual induction and self-induction", "K", [56]),
            ("电磁感应中的力与能量（反电动势、发电机与电动机）", "force and energy in induction: back emf, generators, motors", "A", [55, 60]),
            ("实验：探究影响感应电流方向的因素", "experiment: direction of induced current", "A", [105])]),
        ("3", "交变电流", "Alternating current", [
            ("交变电流的产生", "generation of alternating current", "U", [57]),
            ("交变电流的描述（峰值、有效值、周期）", "describing AC: peak, effective value, period", "U", [57]),
            ("变压器", "transformers", "U", [58]),
            ("电能的输送", "power transmission", "U", [59]),
            ("实验：探究变压器原、副线圈电压与匝数的关系", "experiment: transformer voltage and turns ratio", "A", [106])]),
        ("4", "电磁振荡与电磁波", "Electromagnetic oscillation and waves", [
            ("电磁振荡（LC振荡电路）", "electromagnetic oscillation: LC circuit", "K", [75]),
            ("电磁场与电磁波（麦克斯韦理论）", "electromagnetic field and waves: Maxwell's theory", "K", [75]),
            ("无线电波的发射和接收", "transmitting and receiving radio waves", "K", [76]),
            ("电磁波谱", "the electromagnetic spectrum", "K", [80])]),
        ("5", "传感器", "Sensors", [
            ("传感器的原理与常见传感器", "how sensors work; common sensors", "K", [47]),
            ("实验：利用传感器制作简单的自动控制装置", "experiment: a simple automatic control with a sensor", "A", [107])]),
    ]),
    ("6", "选择性必修3", "Selective compulsory 3: thermal physics, atoms and nuclei", [
        ("1", "分子动理论", "Kinetic molecular theory", [
            ("分子动理论的基本内容", "basic ideas of kinetic molecular theory", "U", [61]),
            ("阿伏加德罗常数 分子大小的估算", "Avogadro constant; estimating molecular size", "U", [62]),
            ("分子运动速率分布 气体压强的微观意义", "molecular speed distribution; microscopic meaning of pressure", "K", [62, 63]),
            ("分子动能 分子势能 内能", "molecular kinetic and potential energy; internal energy", "U", [67]),
            ("实验：用油膜法估测油酸分子的大小", "experiment: oil-film estimate of molecular size", "A", [108])]),
        ("2", "固体、液体和气体", "Solids, liquids and gases", [
            ("温度和温标", "temperature and temperature scales", "K", [62]),
            ("气体的等温变化（玻意耳定律）", "isothermal change of a gas: Boyle's law", "M", [66]),
            ("气体的等压变化和等容变化 理想气体", "isobaric and isochoric change; ideal gas", "M", [66]),
            ("固体（晶体与非晶体）", "solids: crystalline and amorphous", "K", [64]),
            ("液体（表面张力、液晶）", "liquids: surface tension, liquid crystals", "K", [65]),
            ("实验：探究等温情况下一定质量气体压强与体积的关系", "experiment: pressure and volume of a gas at constant temperature", "A", [109])]),
        ("3", "热力学定律", "Laws of thermodynamics", [
            ("功、热和内能的改变", "work, heat and change of internal energy", "U", [68]),
            ("热力学第一定律", "first law of thermodynamics", "A", [68]),
            ("能量守恒定律（热学）", "conservation of energy in thermal processes", "U", [69]),
            ("热力学第二定律", "second law of thermodynamics", "K", [70])]),
        ("4", "原子结构和波粒二象性", "Atomic structure and wave-particle duality", [
            ("黑体辐射 能量子", "black-body radiation; energy quanta", "K", [82]),
            ("光电效应", "photoelectric effect; Einstein's equation", "U", [82]),
            ("光的波粒二象性 物质波", "wave-particle duality of light; matter waves", "K", [83]),
            ("电子的发现", "discovery of the electron; charge-to-mass ratio", "K", [84]),
            ("原子的核式结构模型（α粒子散射）", "nuclear model of the atom: alpha scattering", "K", [85]),
            ("氢原子光谱 玻尔的原子模型 能级", "hydrogen spectrum; Bohr model; energy levels", "U", [86])]),
        ("5", "原子核", "The nucleus", [
            ("原子核的组成 核反应方程", "composition of the nucleus; nuclear equations", "K", [87]),
            ("放射性 衰变 半衰期", "radioactivity, decay, half-life", "U", [88]),
            ("核力与结合能 质量亏损", "nuclear force, binding energy, mass defect", "U", [87, 89]),
            ("核裂变与核聚变", "nuclear fission and fusion", "K", [90]),
            ("粒子物理（基本粒子）", "elementary particles", "K", [])]),
    ]),
]

# exam level overrides where the table 2 note narrows the item: oblique projectiles are qualitative only (item 13 note 1)
EXAM_OVERRIDE = {"2.1.4": "I"}

# prerequisite edges (the standard's order / "builds on"): point -> its prerequisites
PREREQ = {
    "1.1.3": ["1.1.2"], "1.1.4": ["1.1.3"], "1.1.5": ["1.1.4"], "1.1.6": ["1.1.5"], "1.1.7": ["1.1.5"], "1.1.8": ["1.1.5"],
    "1.2.3": ["1.2.1", "1.2.2"], "1.2.4": ["1.2.3"], "1.2.6": ["1.2.5", "1.1.4"], "1.2.7": ["1.2.1"],
    "1.2.8": ["1.2.6", "1.1.5"], "1.2.9": ["1.2.6"], "1.2.11": ["1.2.1"], "1.2.12": ["1.2.3"], "1.2.13": ["1.2.6"],
    "2.1.1": ["1.2.6"], "2.1.2": ["2.1.1", "1.2.3"], "2.1.3": ["2.1.2", "1.1.7"], "2.1.4": ["2.1.3"],
    "2.1.6": ["2.1.5", "1.2.6"], "2.1.7": ["2.1.6"], "2.1.9": ["2.1.8"], "2.1.10": ["2.1.9", "2.1.6"],
    "2.1.11": ["2.1.9", "2.1.6"], "2.1.12": ["2.1.3"], "2.1.13": ["2.1.6"], "2.1.14": ["2.1.9"],
    "2.2.1": ["1.2.3"], "2.2.2": ["2.2.1"], "2.2.3": ["2.2.1"], "2.2.4": ["2.2.1", "1.2.1"], "2.2.5": ["2.2.1", "1.2.6"],
    "2.2.6": ["2.2.3", "2.2.4", "2.2.5"], "2.2.7": ["2.2.6"],
    "3.1.2": ["3.1.1"], "3.1.3": ["3.1.2"], "3.1.5": ["3.1.3", "2.2.3"], "3.1.6": ["3.1.5"], "3.1.7": ["3.1.6", "3.1.3"],
    "3.1.8": ["3.1.6"], "3.1.9": ["3.1.3", "3.1.6", "2.1.3", "2.2.5"], "3.1.10": ["3.1.8"], "3.1.4": ["3.1.3"],
    "3.2.2": ["3.2.1"], "3.2.4": ["3.2.2"], "3.2.5": ["3.2.2"], "3.2.6": ["3.2.4", "3.2.5"], "3.2.7": ["3.2.2", "1.1.9"],
    "3.2.8": ["3.2.4"], "3.2.9": ["3.2.6"],
    "3.3.2": ["3.3.1"], "3.3.3": ["3.3.2"], "3.3.4": ["3.3.3"], "3.4.1": ["2.2.6"], "3.4.2": ["3.4.1"],
    "4.1.1": ["1.2.6"], "4.1.2": ["4.1.1"], "4.1.3": ["4.1.2", "1.2.7"], "4.1.4": ["4.1.3", "2.2.5"], "4.1.5": ["4.1.3"],
    "4.1.6": ["4.1.3"],
    "4.2.1": ["1.1.6"], "4.2.2": ["4.2.1", "2.2.6"], "4.2.3": ["4.2.2"], "4.2.4": ["4.2.1"], "4.2.5": ["4.2.1"],
    "4.2.6": ["4.2.5"], "4.2.7": ["4.2.6"], "4.2.8": ["4.2.6"], "4.2.9": ["4.2.3"],
    "4.3.2": ["4.3.1"], "4.3.3": ["4.3.1"], "4.3.4": ["4.2.7"], "4.3.5": ["4.2.7"], "4.3.6": ["4.2.5"],
    "4.3.7": ["4.3.4"], "4.3.8": ["4.3.1"], "4.3.9": ["4.3.4"],
    "5.1.1": ["3.3.2"], "5.1.2": ["5.1.1"], "5.1.3": ["5.1.2", "2.1.6"], "5.1.4": ["5.1.3", "3.1.9"],
    "5.2.1": ["3.3.3"], "5.2.2": ["5.2.1"], "5.2.3": ["5.2.2"], "5.2.4": ["5.2.2"], "5.2.5": ["5.2.2", "5.1.1", "2.2.6"],
    "5.2.6": ["5.2.1"], "5.3.1": ["5.2.2"], "5.3.2": ["5.3.1"], "5.3.3": ["5.2.4", "5.3.2"], "5.3.4": ["5.3.3", "3.2.5"],
    "5.3.5": ["5.3.3"], "5.4.1": ["3.1.8", "5.2.4"], "5.4.2": ["5.4.1", "3.3.4"], "5.4.3": ["5.4.2"], "5.4.4": ["5.4.2"],
    "5.5.1": ["3.2.6"], "5.5.2": ["5.5.1"],
    "6.1.2": ["6.1.1"], "6.1.3": ["6.1.1"], "6.1.4": ["6.1.1", "2.2.6"], "6.1.5": ["6.1.2"],
    "6.2.2": ["6.2.1", "6.1.3"], "6.2.3": ["6.2.2"], "6.2.6": ["6.2.2"],
    "6.3.1": ["6.1.4"], "6.3.2": ["6.3.1"], "6.3.3": ["6.3.2", "3.4.1"], "6.3.4": ["6.3.2"],
    "6.4.1": ["3.3.5"], "6.4.2": ["6.4.1"], "6.4.3": ["6.4.2", "4.3.4"], "6.4.5": ["6.4.4"], "6.4.6": ["6.4.5", "6.4.2"],
    "6.5.1": ["6.4.5"], "6.5.2": ["6.5.1"], "6.5.3": ["6.5.1"], "6.5.4": ["6.5.3"], "6.5.5": ["6.5.1"],
}

# textbook sections: (edition, book, chapter, section, title, [point keys]).  Section key "c.s" = chapter c section s.
P, J = "pep", "jiaoke"
SECTIONS = [
    # PEP 2019 (chapter numbers run on across the three compulsory books)
    (P, "bx1", "1", "1.1", "质点 参考系", ["1.1.1"]),
    (P, "bx1", "1", "1.2", "时间 位移", ["1.1.2"]),
    (P, "bx1", "1", "1.3", "位置变化快慢的描述——速度", ["1.1.3"]),
    (P, "bx1", "1", "1.4", "速度变化快慢的描述——加速度", ["1.1.4"]),
    (P, "bx1", "2", "2.1", "实验：探究小车速度随时间变化的规律", ["1.1.8"]),
    (P, "bx1", "2", "2.2", "匀变速直线运动的速度与时间的关系", ["1.1.5", "1.1.6"]),
    (P, "bx1", "2", "2.3", "匀变速直线运动的位移与时间的关系", ["1.1.5", "1.1.6"]),
    (P, "bx1", "2", "2.4", "自由落体运动", ["1.1.7"]),
    (P, "bx1", "3", "3.1", "重力与弹力", ["1.2.1", "1.2.11"]),
    (P, "bx1", "3", "3.2", "摩擦力", ["1.2.2"]),
    (P, "bx1", "3", "3.3", "牛顿第三定律", ["1.2.7"]),
    (P, "bx1", "3", "3.4", "力的合成和分解", ["1.2.3", "1.2.12"]),
    (P, "bx1", "3", "3.5", "共点力的平衡", ["1.2.4"]),
    (P, "bx1", "4", "4.1", "牛顿第一定律", ["1.2.5"]),
    (P, "bx1", "4", "4.2", "实验：探究加速度与力、质量的关系", ["1.2.13"]),
    (P, "bx1", "4", "4.3", "牛顿第二定律", ["1.2.6"]),
    (P, "bx1", "4", "4.4", "力学单位制", ["1.2.10"]),
    (P, "bx1", "4", "4.5", "牛顿运动定律的应用", ["1.2.8"]),
    (P, "bx1", "4", "4.6", "超重和失重", ["1.2.9"]),
    (P, "bx2", "5", "5.1", "曲线运动", ["2.1.1"]),
    (P, "bx2", "5", "5.2", "运动的合成与分解", ["2.1.2"]),
    (P, "bx2", "5", "5.3", "实验：探究平抛运动的特点", ["2.1.12"]),
    (P, "bx2", "5", "5.4", "抛体运动的规律", ["2.1.3", "2.1.4"]),
    (P, "bx2", "6", "6.1", "圆周运动", ["2.1.5"]),
    (P, "bx2", "6", "6.2", "向心力", ["2.1.6", "2.1.13"]),
    (P, "bx2", "6", "6.3", "向心加速度", ["2.1.6"]),
    (P, "bx2", "6", "6.4", "生活中的圆周运动", ["2.1.7"]),
    (P, "bx2", "7", "7.1", "行星的运动", ["2.1.8"]),
    (P, "bx2", "7", "7.2", "万有引力定律", ["2.1.9"]),
    (P, "bx2", "7", "7.3", "万有引力理论的成就", ["2.1.10"]),
    (P, "bx2", "7", "7.4", "宇宙航行", ["2.1.11"]),
    (P, "bx2", "7", "7.5", "相对论时空观与牛顿力学的局限性", ["2.1.14"]),
    (P, "bx2", "8", "8.1", "功与功率", ["2.2.1", "2.2.2"]),
    (P, "bx2", "8", "8.2", "重力势能", ["2.2.3", "2.2.4"]),
    (P, "bx2", "8", "8.3", "动能和动能定理", ["2.2.5"]),
    (P, "bx2", "8", "8.4", "机械能守恒定律", ["2.2.6"]),
    (P, "bx2", "8", "8.5", "实验：验证机械能守恒定律", ["2.2.7"]),
    (P, "bx3", "9", "9.1", "电荷", ["3.1.1"]),
    (P, "bx3", "9", "9.2", "库仑定律", ["3.1.2"]),
    (P, "bx3", "9", "9.3", "电场 电场强度", ["3.1.3"]),
    (P, "bx3", "9", "9.4", "静电的防止与利用", ["3.1.4"]),
    (P, "bx3", "10", "10.1", "电势能和电势", ["3.1.5"]),
    (P, "bx3", "10", "10.2", "电势差", ["3.1.6"]),
    (P, "bx3", "10", "10.3", "电势差与电场强度的关系", ["3.1.7"]),
    (P, "bx3", "10", "10.4", "电容器的电容", ["3.1.8", "3.1.10"]),
    (P, "bx3", "10", "10.5", "带电粒子在电场中的运动", ["3.1.9"]),
    (P, "bx3", "11", "11.1", "电源和电流", ["3.2.1"]),
    (P, "bx3", "11", "11.2", "导体的电阻", ["3.2.2", "3.2.3"]),
    (P, "bx3", "11", "11.3", "实验：导体电阻率的测量", ["3.2.7", "1.1.9"]),
    (P, "bx3", "11", "11.4", "串联电路和并联电路", ["3.2.4"]),
    (P, "bx3", "11", "11.5", "实验：练习使用多用电表", ["3.2.8"]),
    (P, "bx3", "12", "12.1", "电路中的能量转化", ["3.2.5"]),
    (P, "bx3", "12", "12.2", "闭合电路的欧姆定律", ["3.2.6"]),
    (P, "bx3", "12", "12.3", "实验：电池电动势和内阻的测量", ["3.2.9"]),
    (P, "bx3", "12", "12.4", "能源与可持续发展", ["3.4.1", "3.4.2"]),
    (P, "bx3", "13", "13.1", "磁场 磁感线", ["3.3.1"]),
    (P, "bx3", "13", "13.2", "磁感应强度 磁通量", ["3.3.2"]),
    (P, "bx3", "13", "13.3", "电磁感应现象及应用", ["3.3.3"]),
    (P, "bx3", "13", "13.4", "电磁波的发现及应用", ["3.3.4"]),
    (P, "bx3", "13", "13.5", "能量量子化", ["3.3.5"]),
    (P, "xb1", "1", "1.1", "动量", ["4.1.1"]),
    (P, "xb1", "1", "1.2", "动量定理", ["4.1.2"]),
    (P, "xb1", "1", "1.3", "动量守恒定律", ["4.1.3"]),
    (P, "xb1", "1", "1.4", "实验：验证动量守恒定律", ["4.1.6"]),
    (P, "xb1", "1", "1.5", "弹性碰撞和非弹性碰撞", ["4.1.4"]),
    (P, "xb1", "1", "1.6", "反冲现象 火箭", ["4.1.5"]),
    (P, "xb1", "2", "2.1", "简谐运动", ["4.2.1"]),
    (P, "xb1", "2", "2.2", "简谐运动的描述", ["4.2.1"]),
    (P, "xb1", "2", "2.3", "简谐运动的回复力和能量", ["4.2.2"]),
    (P, "xb1", "2", "2.4", "单摆", ["4.2.3"]),
    (P, "xb1", "2", "2.5", "实验：用单摆测量重力加速度", ["4.2.9"]),
    (P, "xb1", "2", "2.6", "受迫振动 共振", ["4.2.4"]),
    (P, "xb1", "3", "3.1", "波的形成", ["4.2.5"]),
    (P, "xb1", "3", "3.2", "波的描述", ["4.2.6"]),
    (P, "xb1", "3", "3.3", "波的反射、折射和衍射", ["4.2.7"]),
    (P, "xb1", "3", "3.4", "波的干涉", ["4.2.7"]),
    (P, "xb1", "3", "3.5", "多普勒效应", ["4.2.8"]),
    (P, "xb1", "4", "4.1", "光的折射", ["4.3.1", "4.3.8"]),
    (P, "xb1", "4", "4.2", "全反射", ["4.3.2"]),
    (P, "xb1", "4", "4.3", "光的干涉", ["4.3.4", "4.3.3"]),
    (P, "xb1", "4", "4.4", "实验：用双缝干涉测量光的波长", ["4.3.9"]),
    (P, "xb1", "4", "4.5", "光的衍射", ["4.3.5"]),
    (P, "xb1", "4", "4.6", "光的偏振 激光", ["4.3.6", "4.3.7"]),
    (P, "xb2", "1", "1.1", "磁场对通电导线的作用力", ["5.1.1"]),
    (P, "xb2", "1", "1.2", "磁场对运动电荷的作用力", ["5.1.2"]),
    (P, "xb2", "1", "1.3", "带电粒子在匀强磁场中的运动", ["5.1.3"]),
    (P, "xb2", "1", "1.4", "质谱仪与回旋加速器", ["5.1.4"]),
    (P, "xb2", "2", "2.1", "楞次定律", ["5.2.1", "5.2.6"]),
    (P, "xb2", "2", "2.2", "法拉第电磁感应定律", ["5.2.2", "5.2.5"]),
    (P, "xb2", "2", "2.3", "涡流、电磁阻尼和电磁驱动", ["5.2.3"]),
    (P, "xb2", "2", "2.4", "互感和自感", ["5.2.4"]),
    (P, "xb2", "3", "3.1", "交变电流", ["5.3.1"]),
    (P, "xb2", "3", "3.2", "交变电流的描述", ["5.3.2"]),
    (P, "xb2", "3", "3.3", "变压器", ["5.3.3", "5.3.5"]),
    (P, "xb2", "3", "3.4", "电能的输送", ["5.3.4"]),
    (P, "xb2", "4", "4.1", "电磁振荡", ["5.4.1"]),
    (P, "xb2", "4", "4.2", "电磁场与电磁波", ["5.4.2"]),
    (P, "xb2", "4", "4.3", "无线电波的发射和接收", ["5.4.3"]),
    (P, "xb2", "4", "4.4", "电磁波谱", ["5.4.4"]),
    (P, "xb2", "5", "5.1", "认识传感器", ["5.5.1"]),
    (P, "xb2", "5", "5.2", "常见传感器的工作原理及应用", ["5.5.1"]),
    (P, "xb2", "5", "5.3", "利用传感器制作简单的自动控制装置", ["5.5.2"]),
    (P, "xb3", "1", "1.1", "分子动理论的基本内容", ["6.1.1", "6.1.2"]),
    (P, "xb3", "1", "1.2", "实验：用油膜法估测油酸分子的大小", ["6.1.5"]),
    (P, "xb3", "1", "1.3", "分子运动速率分布规律", ["6.1.3"]),
    (P, "xb3", "1", "1.4", "分子动能和分子势能", ["6.1.4"]),
    (P, "xb3", "2", "2.1", "温度和温标", ["6.2.1"]),
    (P, "xb3", "2", "2.2", "气体的等温变化", ["6.2.2", "6.2.6"]),
    (P, "xb3", "2", "2.3", "气体的等压变化和等容变化", ["6.2.3"]),
    (P, "xb3", "2", "2.4", "固体", ["6.2.4"]),
    (P, "xb3", "2", "2.5", "液体", ["6.2.5"]),
    (P, "xb3", "3", "3.1", "功、热和内能的改变", ["6.3.1"]),
    (P, "xb3", "3", "3.2", "热力学第一定律", ["6.3.2"]),
    (P, "xb3", "3", "3.3", "能量守恒定律", ["6.3.3"]),
    (P, "xb3", "3", "3.4", "热力学第二定律", ["6.3.4"]),
    (P, "xb3", "4", "4.1", "普朗克黑体辐射理论", ["6.4.1"]),
    (P, "xb3", "4", "4.2", "光电效应", ["6.4.2"]),
    (P, "xb3", "4", "4.3", "原子的核式结构模型", ["6.4.4", "6.4.5"]),
    (P, "xb3", "4", "4.4", "氢原子光谱和玻尔的原子模型", ["6.4.6"]),
    (P, "xb3", "4", "4.5", "粒子的波动性和量子力学的建立", ["6.4.3"]),
    (P, "xb3", "5", "5.1", "原子核的组成", ["6.5.1"]),
    (P, "xb3", "5", "5.2", "放射性元素的衰变", ["6.5.2"]),
    (P, "xb3", "5", "5.3", "核力与结合能", ["6.5.3"]),
    (P, "xb3", "5", "5.4", "核裂变与核聚变", ["6.5.4"]),
    (P, "xb3", "5", "5.5", "“基本”粒子", ["6.5.5"]),
    # Jiaoke 2019 (chapter numbers restart in every book)
    (J, "bx1", "1", "1.1", "参考系 时间 质点", ["1.1.1", "1.1.2"]),
    (J, "bx1", "1", "1.2", "位置 位移", ["1.1.2"]),
    (J, "bx1", "1", "1.3", "位置变化的快慢与方向——速度", ["1.1.3"]),
    (J, "bx1", "1", "1.4", "实验：用打点计时器测量小车的速度", ["1.1.8", "1.1.3"]),
    (J, "bx1", "1", "1.5", "速度变化的快慢与方向——加速度", ["1.1.4"]),
    (J, "bx1", "2", "2.1", "匀变速直线运动的研究", ["1.1.8"]),
    (J, "bx1", "2", "2.2", "匀变速直线运动速度与时间的关系", ["1.1.5", "1.1.6"]),
    (J, "bx1", "2", "2.3", "匀变速直线运动位移与时间的关系", ["1.1.5", "1.1.6"]),
    (J, "bx1", "2", "2.4", "匀变速直线运动规律的应用", ["1.1.5"]),
    (J, "bx1", "2", "2.5", "自由落体运动", ["1.1.7"]),
    (J, "bx1", "3", "3.1", "力 重力", ["1.2.1"]),
    (J, "bx1", "3", "3.2", "弹力", ["1.2.1", "1.2.11"]),
    (J, "bx1", "3", "3.3", "摩擦力", ["1.2.2"]),
    (J, "bx1", "3", "3.4", "力的合成", ["1.2.3", "1.2.12"]),
    (J, "bx1", "3", "3.5", "力的分解", ["1.2.3"]),
    (J, "bx1", "3", "3.6", "共点力作用下物体的平衡", ["1.2.4"]),
    (J, "bx1", "4", "4.1", "牛顿第一定律", ["1.2.5"]),
    (J, "bx1", "4", "4.2", "探究加速度与力、质量的关系", ["1.2.13"]),
    (J, "bx1", "4", "4.3", "牛顿第二定律", ["1.2.6"]),
    (J, "bx1", "4", "4.4", "力学单位制", ["1.2.10"]),
    (J, "bx1", "4", "4.5", "牛顿第三定律", ["1.2.7"]),
    (J, "bx1", "4", "4.6", "牛顿运动定律的应用", ["1.2.8"]),
    (J, "bx1", "4", "4.7", "超重与失重", ["1.2.9"]),
    (J, "bx2", "1", "1.1", "认识曲线运动", ["2.1.1"]),
    (J, "bx2", "1", "1.2", "运动的合成与分解", ["2.1.2"]),
    (J, "bx2", "1", "1.3", "探究平抛运动的特点", ["2.1.12"]),
    (J, "bx2", "1", "1.4", "研究平抛运动的规律", ["2.1.3"]),
    (J, "bx2", "1", "1.5", "斜抛运动（选学）", ["2.1.4"]),
    (J, "bx2", "2", "2.1", "圆周运动", ["2.1.5"]),
    (J, "bx2", "2", "2.2", "匀速圆周运动的向心力和向心加速度", ["2.1.6", "2.1.13"]),
    (J, "bx2", "2", "2.3", "圆周运动的实例分析", ["2.1.7"]),
    (J, "bx2", "2", "2.4", "圆周运动与人类文明（选学）", ["2.1.7"]),
    (J, "bx2", "3", "3.1", "天体运动", ["2.1.8"]),
    (J, "bx2", "3", "3.2", "万有引力定律", ["2.1.9"]),
    (J, "bx2", "3", "3.3", "预言未知天体 计算天体质量", ["2.1.10"]),
    (J, "bx2", "3", "3.4", "人造卫星 宇宙速度", ["2.1.11"]),
    (J, "bx2", "3", "3.5", "太空探索（选学）", ["2.1.11"]),
    (J, "bx2", "4", "4.1", "功", ["2.2.1"]),
    (J, "bx2", "4", "4.2", "功率", ["2.2.2"]),
    (J, "bx2", "4", "4.3", "动能 动能定理", ["2.2.5"]),
    (J, "bx2", "4", "4.4", "势能", ["2.2.3", "2.2.4"]),
    (J, "bx2", "4", "4.5", "机械能守恒定律", ["2.2.6"]),
    (J, "bx2", "4", "4.6", "实验：验证机械能守恒定律", ["2.2.7"]),
    (J, "bx2", "5", "5.1", "经典力学的成就与局限性", ["2.1.14"]),
    (J, "bx2", "5", "5.2", "相对论时空观简介", ["2.1.14"]),
    (J, "bx2", "5", "5.3", "宇宙的起源和演化", ["2.1.14"]),
    (J, "bx3", "1", "1.1", "电荷 电荷守恒定律", ["3.1.1"]),
    (J, "bx3", "1", "1.2", "库仑定律", ["3.1.2"]),
    (J, "bx3", "1", "1.3", "静电场 电场强度和电场线", ["3.1.3"]),
    (J, "bx3", "1", "1.4", "电场力的功 电势能", ["3.1.5"]),
    (J, "bx3", "1", "1.5", "电势 电势差", ["3.1.5", "3.1.6"]),
    (J, "bx3", "1", "1.6", "电势差与电场强度的关系", ["3.1.7"]),
    (J, "bx3", "1", "1.7", "静电的利用和防护", ["3.1.4"]),
    (J, "bx3", "1", "1.8", "电容器 电容", ["3.1.8", "3.1.10"]),
    (J, "bx3", "1", "1.9", "带电粒子在电场中的运动", ["3.1.9"]),
    (J, "bx3", "2", "2.1", "电流 电压 电阻", ["3.2.1", "3.2.2"]),
    (J, "bx3", "2", "2.2", "实验：练习使用多用电表", ["3.2.8"]),
    (J, "bx3", "2", "2.3", "电阻定律 电阻率", ["3.2.2", "3.2.3"]),
    (J, "bx3", "2", "2.4", "实验：测量金属的电阻率", ["3.2.7", "1.1.9"]),
    (J, "bx3", "2", "2.5", "实验：描绘I-U特性曲线", ["3.2.2"]),
    (J, "bx3", "2", "2.6", "电源的电动势和内阻 闭合电路欧姆定律", ["3.2.6"]),
    (J, "bx3", "2", "2.7", "实验：测量电池的电动势和内阻", ["3.2.9"]),
    (J, "bx3", "2", "2.8", "焦耳定律 电路中的能量转化", ["3.2.5"]),
    (J, "bx3", "2", "2.9", "家庭电路", ["3.2.4", "3.2.5"]),
    (J, "bx3", "3", "3.1", "磁场 磁感线", ["3.3.1"]),
    (J, "bx3", "3", "3.2", "磁感应强度 磁通量", ["3.3.2"]),
    (J, "bx3", "3", "3.3", "电磁感应现象及其应用", ["3.3.3"]),
    (J, "bx3", "3", "3.4", "电磁波的发现及其应用", ["3.3.4"]),
    (J, "bx3", "3", "3.5", "微观世界的量子化", ["3.3.5"]),
    (J, "bx3", "4", "4.1", "能量 能量守恒定律", ["3.4.1"]),
    (J, "bx3", "4", "4.2", "能源", ["3.4.2"]),
    (J, "bx3", "4", "4.3", "环境保护与可持续发展", ["3.4.2"]),
    (J, "xb1", "1", "1.1", "动量", ["4.1.1"]),
    (J, "xb1", "1", "1.2", "动量定理", ["4.1.2"]),
    (J, "xb1", "1", "1.3", "动量守恒定律", ["4.1.3"]),
    (J, "xb1", "1", "1.4", "实验：验证动量守恒定律", ["4.1.6"]),
    (J, "xb1", "1", "1.5", "碰撞", ["4.1.4"]),
    (J, "xb1", "1", "1.6", "反冲", ["4.1.5"]),
    (J, "xb1", "2", "2.1", "简谐运动及其图像", ["4.2.1"]),
    (J, "xb1", "2", "2.2", "简谐运动的回复力及能量", ["4.2.2"]),
    (J, "xb1", "2", "2.3", "单摆", ["4.2.3"]),
    (J, "xb1", "2", "2.4", "实验：用单摆测量重力加速度", ["4.2.9"]),
    (J, "xb1", "2", "2.5", "阻尼振动 受迫振动", ["4.2.4"]),
    (J, "xb1", "3", "3.1", "机械波的形成和传播", ["4.2.5"]),
    (J, "xb1", "3", "3.2", "波速与波长、频率的关系", ["4.2.6"]),
    (J, "xb1", "3", "3.3", "波的图像", ["4.2.6"]),
    (J, "xb1", "3", "3.4", "波的反射与折射", ["4.2.7"]),
    (J, "xb1", "3", "3.5", "波的干涉与衍射", ["4.2.7"]),
    (J, "xb1", "3", "3.6", "多普勒效应", ["4.2.8"]),
    (J, "xb1", "4", "4.1", "光的折射定律", ["4.3.1"]),
    (J, "xb1", "4", "4.2", "实验：测定玻璃的折射率", ["4.3.8"]),
    (J, "xb1", "4", "4.3", "光的全反射", ["4.3.2"]),
    (J, "xb1", "4", "4.4", "光的干涉", ["4.3.4", "4.3.3"]),
    (J, "xb1", "4", "4.5", "实验：用双缝干涉测量光的波长", ["4.3.9"]),
    (J, "xb1", "4", "4.6", "光的衍射与偏振", ["4.3.5", "4.3.6"]),
    (J, "xb1", "4", "4.7", "激光", ["4.3.7"]),
    (J, "xb2", "1", "1.1", "安培力", ["5.1.1"]),
    (J, "xb2", "1", "1.2", "安培力的应用", ["5.1.1", "5.2.5"]),
    (J, "xb2", "1", "1.3", "洛伦兹力", ["5.1.2", "5.1.3"]),
    (J, "xb2", "1", "1.4", "洛伦兹力的应用", ["5.1.4"]),
    (J, "xb2", "2", "2.1", "楞次定律", ["5.2.1", "5.2.6"]),
    (J, "xb2", "2", "2.2", "法拉第电磁感应定律", ["5.2.2", "5.2.5"]),
    (J, "xb2", "2", "2.3", "涡流 电磁阻尼 电磁驱动", ["5.2.3"]),
    (J, "xb2", "2", "2.4", "自感", ["5.2.4"]),
    (J, "xb2", "3", "3.1", "交变电流", ["5.3.1"]),
    (J, "xb2", "3", "3.2", "正弦交变电流的描述", ["5.3.2"]),
    (J, "xb2", "3", "3.3", "变压器", ["5.3.3", "5.3.5"]),
    (J, "xb2", "3", "3.4", "电能的传输", ["5.3.4"]),
    (J, "xb2", "4", "4.1", "电磁振荡", ["5.4.1"]),
    (J, "xb2", "4", "4.2", "电磁波", ["5.4.2"]),
    (J, "xb2", "4", "4.3", "电磁波谱", ["5.4.4"]),
    (J, "xb2", "4", "4.4", "无线电波的发射、传播与接收", ["5.4.3"]),
    (J, "xb2", "4", "4.5", "无线电波与移动互联网", ["5.4.3"]),
    (J, "xb2", "5", "5.1", "认识传感器", ["5.5.1"]),
    (J, "xb2", "5", "5.2", "常见传感器的工作原理", ["5.5.1"]),
    (J, "xb2", "5", "5.3", "传感器的应用举例", ["5.5.1"]),
    (J, "xb2", "5", "5.4", "自制简单的控制电路", ["5.5.2"]),
    (J, "xb3", "1", "1.1", "物体是由大量分子组成的", ["6.1.1", "6.1.2"]),
    (J, "xb3", "1", "1.2", "实验：用油膜法估测油酸分子的大小", ["6.1.5"]),
    (J, "xb3", "1", "1.3", "分子的热运动", ["6.1.1"]),
    (J, "xb3", "1", "1.4", "分子间的相互作用力", ["6.1.4"]),
    (J, "xb3", "1", "1.5", "分子热运动的统计规律", ["6.1.3"]),
    (J, "xb3", "2", "2.1", "固体和固体材料", ["6.2.4"]),
    (J, "xb3", "2", "2.2", "液体", ["6.2.5"]),
    (J, "xb3", "2", "2.3", "温度和温标", ["6.2.1"]),
    (J, "xb3", "2", "2.4", "实验：探究气体等温变化的规律", ["6.2.6", "6.2.2"]),
    (J, "xb3", "2", "2.5", "气体的等容变化和等压变化", ["6.2.3"]),
    (J, "xb3", "3", "3.1", "热力学第一定律", ["6.3.1", "6.3.2"]),
    (J, "xb3", "3", "3.2", "能量守恒定律", ["6.3.3"]),
    (J, "xb3", "3", "3.3", "热力学第二定律", ["6.3.4"]),
    (J, "xb3", "4", "4.1", "电子的发现", ["6.4.4"]),
    (J, "xb3", "4", "4.2", "原子的核式结构模型", ["6.4.5"]),
    (J, "xb3", "4", "4.3", "光谱 氢原子光谱", ["6.4.6"]),
    (J, "xb3", "4", "4.4", "玻尔的原子模型 能级", ["6.4.6"]),
    (J, "xb3", "5", "5.1", "原子核的组成", ["6.5.1"]),
    (J, "xb3", "5", "5.2", "放射性元素的衰变", ["6.5.2"]),
    (J, "xb3", "5", "5.3", "核反应 结合能", ["6.5.3"]),
    (J, "xb3", "5", "5.4", "核裂变 核聚变", ["6.5.4"]),
    (J, "xb3", "5", "5.5", "粒子物理学发展概况", ["6.5.5"]),
    (J, "xb3", "6", "6.1", "量子论初步", ["6.4.1"]),
    (J, "xb3", "6", "6.2", "光电效应", ["6.4.2"]),
    (J, "xb3", "6", "6.3", "波粒二象性", ["6.4.3"]),
]
BOOKS = {"bx1": "compulsory 1", "bx2": "compulsory 2", "bx3": "compulsory 3",
         "xb1": "selective compulsory 1", "xb2": "selective compulsory 2", "xb3": "selective compulsory 3"}
TOC_SRC = {P: "PEP 2019 physics TOC; cross-checked with mmlong818/k12-knowledge-points (pep-cn high-school physics "
              "chapter paths); re-verify against the plan 07 C.2 textbook PDFs",
           J: "Jiaoke (Educational Science Publishing House) 2019 physics publisher TOC (dzkbw.com / renjiaoshe.com / "
              "dzskb.com TOC pages); re-verify against the plan 07 C.2 textbook PDFs"}

# what each syllabus document is and whether it exists (B.3, measured 2026-12-01)
SYLLABI = [
    {"id": "cs-2017-2020", "title": "Curriculum standard for high-school Physics, 2017 ed., 2020 rev. (MOE)",
     "role": "teaching syllabus", "status": "current", "used_for": "tree, level"},
    {"id": "bj-kaoshi-shuoming-2020", "title": "Beijing equal-grade exam explanation (kaoshi shuoming), Physics, 2020 (BEEA)",
     "role": "exam specification", "status": "current (2020 edition, first new-curriculum exam; no later edition found)",
     "used_for": "exam_level, exam_items, paper shape",
     "url": "https://cdn.gaokzx.com/zixunzhan/202403/650bdb95-d127-4389-aa17-be75557632fb.pdf",
     "note": "PDF created 2020-03-06, 2 010 300 bytes (fetched 2026-12-01).  Based on the 2017 curriculum standard; "
             "100 points, 90 min, 20 items: part 1 = 14 single-choice (42 points), part 2 = 6 experiment / "
             "calculation items (58 points).  Five abilities: understanding, reasoning, experiment, application, "
             "inquiry.  Content = the seven old-textbook modules (physics 1, 2, elective 3-1 .. 3-5); table 2 lists "
             "112 items with level I (know, recognise, use directly) or II (exact meaning, links, use in analysis), "
             "21 required experiments (items 91-111) and the unit system (112)."},
    {"id": "gkpj-2019", "title": "China gaokao evaluation system (MOE National Education Examinations Authority, 2019)",
     "role": "exam framework", "status": "current", "used_for": "context"},
    {"id": "moe-dagang", "title": "National gaokao exam syllabus (kaoshi dagang) and its explanation (MOE NEEA)",
     "role": "exam syllabus", "status": "discontinued",
     "note": "NEEA stopped issuing the national exam syllabus from 2020 (2021 gaokao notice no.1); last edition 2019, old curriculum"},
    {"id": "bj-xueye-shishi-2024", "title": "Beijing high-school academic level exam implementation measures (Beijing MEC, 2024-09)",
     "role": "exam regulation", "status": "current",
     "url": "https://www.beijing.gov.cn/zhengce/gfxwj/sj/202412/t20241203_3955799.html",
     "note": "physics is one of the six equal-grade (dengjixing) subjects; the student picks 3 of 6; the measures state "
             "60 min / 100 points per equal-grade subject, while the 2026 Beijing physics paper was still 90 min, so "
             "they apply to a later cohort; no physics content list newer than the 2020 explanation was found -- "
             "re-measure before that cohort's papers are tagged"},
    {"id": "bj-paper-analysis", "title": "BEEA per-year expert analysis of the Beijing physics paper (2020 onward)",
     "role": "exam evidence", "status": "current (published each year)",
     "note": "e.g. 2026 analysis: items 1-12 test core knowledge, 9 items carry experiment contexts; input to E.2 weights"},
]


def build():
    rows, keys = [], {}
    used = set()
    for m, mname, men, units in TREE:
        rows.append({"id": f"physics.K.{m}", "name": mname, "name_en": men, "parent": None, "level": None})
        for u, uname, uen, points in units:
            rows.append({"id": f"physics.K.{m}.{u}", "name": uname, "name_en": uen, "parent": f"physics.K.{m}", "level": None})
            for p, (pname, pen, lv, items) in enumerate(points, 1):
                k = f"{m}.{u}.{p}"
                lvs = {EXPL[i] for i in items}
                used |= set(items)
                ex = EXAM_OVERRIDE.get(k) or ("II" if "II" in lvs else "I" if "I" in lvs else "experiment" if lvs else None)
                r = {"id": f"physics.K.{k}", "name": pname, "name_en": pen, "parent": f"physics.K.{m}.{u}", "level": L[lv],
                     "level_src": STD, "exam_level": ex, "exam_level_src": EXAM_SRC if ex else None, "exam_items": items,
                     "weight": None, "prereq": [f"physics.K.{x}" for x in PREREQ.get(k, [])], "textbook": []}
                rows.append(r); keys[k] = r
    miss = sorted(set(EXPL) - used)
    assert not miss, f"exam explanation items covered by no point: {miss}"
    bad = [f"{k}->{x}" for k, xs in PREREQ.items() for x in [k] + xs if x not in keys]
    assert not bad, f"PREREQ names unknown points: {bad}"
    secs = []
    for ed, book, ch, sec, title, pts in SECTIONS:
        secs.append({"edition": ed, "book": book, "book_en": BOOKS[book], "chapter": ch, "section": sec, "title": title,
                     "knowledge": [f"physics.K.{p}" for p in pts], "toc_src": TOC_SRC[ed]})
        for p in pts:
            keys[p]["textbook"].append({"edition": ed, "book": book, "chapter": ch, "section": sec})
    nosec = [k for k, r in keys.items() if not r["textbook"]]
    assert not nosec, f"points with no textbook section: {nosec}"
    return rows, secs


def main():
    rows, secs = build()
    d = KB / "physics"; d.mkdir(parents=True, exist_ok=True)
    for name, data in (("knowledge.jsonl", rows), ("textbooks.jsonl", secs), ("syllabi.jsonl", SYLLABI)):
        (d / name).write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in data), encoding="utf-8")
    pts = [r for r in rows if r["level"]]
    print(f"physics: {len(rows)} rows ({len(pts)} points), {len(secs)} textbook sections, {len(SYLLABI)} syllabus docs -> {d}")


if __name__ == "__main__":
    main()

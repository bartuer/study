# study architecture -- one exam-prep framework for every subject and item type

Status: v1, 2026-12-29 (cj11_yiqine_6).  This is the base document that later plans cite; each plan names the layer
and the item-type profile it extends.  English per R-STUDY-ENGLISH; quotes from Chinese sources are translated.

Owner request, Feishu 2026-12-29T07:35:00Z (translated from Chinese): "In developing B01, B02 and B03 we already had a
very complete pipeline; the framework structure is sufficient.  Combined with the two books we read closely recently,
there should be one architecture document for the whole framework; we will base later plans on it."

## 1. The one idea: an exam is a benchmark, the student is the agent

| DS climb (B01-B03, cluster / ssg_agent) | exam (book "Take apart every exam", ch. 1-5) | study (this repo) |
|---|---|---|
| benchmark: case selection, reference | setter: fixes knowledge points, sets items, writes the key (ch. 1) | kb items + knowledge weights + official keys; blueprints of each paper position |
| grader calibrated to the reference | marker: standard answer, points split, scoring notes; two markers, average, escalate (ch. 2) | per-type answer template + rubric + grader, measured against official keys (plan 21) |
| agent + harness | candidate: knowledge, output form, score speed (ch. 3) | Erbao on paper; cause_class separates knowledge / answer form / time |
| logit picks the steep band; N -> M -> K; D/G/A; KEEP rule | "rules, knowledge, ladder" (ch. 4); easy-to-gain points first (ch. 5) | sheets from her steep band; RCA -> K cards; ladder chart; answer-order strategy |
| B01 -> B02 34.3 -> 54.0 % (54 cases); B03 70.0 vs 48.5 (120 cases) | | pilot (plan 19) measured the same way |

The learning book ("Minimal learning method") adds three working rules used below: subjective answers are filled
templates whose keywords are the scoring points; high-frequency vocabulary first for fast English gains; jumping to the
subjective items in the exam is allowed (answer-order strategy, fix.archive/106).

## 2. Layers

```
L6 MEASURE     pilot pre/post, Wilson bounds, ladder KEEP rule                  (plans 18 G5, 19)
L5 STRATEGY    answer order, time budget per paper position, timed training      (fix.archive/106)
L4 LOOP        print -> photo -> read -> confirm -> grade -> scorebook -> RCA -> next sheet   (plan 18)
L3 SETTER      paper assembly + new items, framed by L2 templates/rubrics         (plans 13, 14)  GATED by L2
L2 GRADER      per item type: answer template + rubric + grader, measured        (plan 21)
L1 SCREEN      genre/source screens, distractor traps, difficulty, word level    (plans 20, 21; fix.archive 89-104)
L0 DATA        bank, passages, knowledge, blueprints, drift, corpora, books       (plans 06-11, 15-17, 20)
INFRA          lab server + tunnel, Feishu/room pool, models, TTS, private record yqe
```

### L0 data (exists)
- kb/<subject>/items/*.jsonl for chinese, english, math, physics, chemtry, biology: Beijing gaokao (bjgk, 10-15 years)
  + Haidian (hd) and Xicheng (xc) mocks; english/math/sciences also hold other-province items.  Fields: stem, choices,
  answer, answer_src, solutions, knowledge, score, time_s, section, type, passage, year, source.
- kb/<subject>/knowledge.jsonl (points with weight = share of score over 10 Beijing papers), clusters.jsonl,
  blueprints.jsonl (one row per paper position: type, score, parts), drift/ (paper changes over years), passages.jsonl.
- Corpora: data/guwen/lib (classical prose + poets, 37k poems), data/gaokao3500.json (English syllabus words),
  lab/play/kaoshi and lab/play/jijian (the two books).
- Rule R-STUDY-BJDATA: every set is drawn bjgk -> hd/xc -> Chaoyang/Dongcheng (to harvest) -> other provinces last.

### L1 screen (exists for Chinese reading, poetry, English passages)
- Source/genre: bin/passage_src.py (classical, poetry), bin/en_src.py (English), bin/poets.py, bin/top100.py,
  bin/poemprefilter.py + bin/poemscreen.py (exam-likeness, L1-L4).
- Distractors and difficulty: bin/traps.py (trap patterns), bin/trapdiff.py (L1-L4 by two model families).
- Word level: out-of-syllabus words per English passage against gaokao3500 (reading ~28 per passage).
- Output per item type: which real texts look like exam texts, and how hard their traps are.

### L2 grader (in progress: poetry)
- Unit = one item-type profile (about 49 profiles for six subjects, fix.archive/107): answer template + rubric schema
  + grader + Beijing test set + training set.
- Rubric = the marker's model (book ch. 2): points split, keywords / meaning per point, partial-credit notes;
  wrong content does not deduct.  Schema data/grader/rubric.schema.json.
- Tools: bin/rubricgold.py (gold rubrics from official answers), bin/rubricgen.py (rubric from stem + text only),
  bin/rubriceval.py / rubricagree.py / rubricprobe.py (precision), bin/poemgrade.py (per-point grading).
- Choice types: the grader is the key; the profile is screen + template (questions first, elimination) + word list,
  measured by a model student's accuracy and time.
- Gate (plan 21 :gate_0734:): a type's grader passes its G3 thresholds on the Beijing test set before L3 may use it.
  Until then: official-answer items only, scores marked provisional.
- One entry point to come: bin/grade.py <item> <answer> dispatching by profile (plan 21 E.4).

### L3 setter (exists for practice sheets; generation gated)
- bin/paperout.py: marking page + practice PDF; R-STUDY-QFIRST (questions, passage, answers), R-STUDY-QCODE codes,
  bubble card, margin notes, method card (data/methods.zh.json), test mode.
- bin/poempdf.py (poem sets), bin/kb_generate.py + bin/kb_blueprint.py (items by paper position), lesson/card decks.
- Inputs: L2 templates and rubrics (frame), L1 screens (which texts), L4 her estimate (which points).

### L4 loop (exists end to end for Chinese classical prose)
- Print -> photo in Feishu -> bin/handgrade.py (crops, two vision reads) -> lab/confirm.html (she confirms = the
  escalation) -> graded rows -> data/scorebook/YZ.jsonl (cause_class, knowledge, methods) -> marking page + new PDF
  (R-STUDY-PAPER) -> bin/next.py / bin/mastery.py -> next sheet.
- RCA: N (first wrong step quoted) -> M (cause_class x knowledge) -> K (skill card); D/G/A routing (plan 18 G2-G4).
- Records: bin/record.py to private yqe; bin/progress.py ladder chart (lab/play/progress).

### L5 strategy
- Answer order per paper (fix.archive/106): choice items time-boxed, never blank; subjective by template; essay
  always finished.  Time budget per position from blueprints (score) and time_s.
- Timed topic and full-paper training (book ch. 3); one topic at a time (ch. 4); planned give-up of the last ~5 %.

### L6 measure
- Pilot: pre-test, parallel held-out post-test, per-point change with Wilson bounds, paired sign test (plan 19).
- KEEP rule (B03 ladder): a change is kept only on a significant paired gain that also holds on the guard items.

### Infra
- lab/serve.py (systemd study-lab) + devtunnel; Feishu group via chathook; room `study` pool sessions.
- Models: fleet lserver (gpt / claude / embeddings), Aliyun (vision, TTS); R-STUDY-VOICE, R-STUDY-AUDIO.
- Privacy: student answers and grades go to private yqe; the public repo only under alias YZ.

## 3. Build order (owner rulings 2026-12-29)
1. Per type: L1 screen -> L2 template + grader -> train to the gate -> L3 assembly and generation (07:34Z ruling).
2. Type order: classical poetry -> classical prose -> English reading -> English cloze (07:26Z), then by points:
   Chinese essay and literary reading, English writing, math long items, science long items.
3. Data: Beijing first (07:32Z, R-STUDY-BJDATA).
4. Every new tool reuses the layer below; no profile builds its own scorebook, sheet generator or grader core.

## 4. How a plan uses this document
A new plan states: the layer(s) it changes; the item-type profile (subject, section, type, paper positions); its
Beijing train/test sets with source mix; its measured gate numbers; and which existing tools it reuses.

## 5. Gaps (measured 2026-12-29)
- L2: only poetry in progress (known-score probe 95.5 %, model-rubric grading ~60 %); 48 profiles not started.
- L0: Chaoyang and Dongcheng mocks not in kb; Chinese 2025 gaokao parse doubled (two essays).
- L4: loop proven only on classical prose (35 scorebook rows); no English sheet through the loop yet.
- L5/L6: answer-order strategy not yet tried on a timed full paper; pilot (plan 19) not started.

## 6. Selection principle: subjective items first, NMKDGA in every layer, logit picks the climb

Owner Feishu 2026-12-29T07:37:21Z (translated from Chinese): "So subjective items take most of the points, are also
hard, and separate candidates; they are definitely the first priority for raising the score.  We should apply our
NMKDGA system to every part of the framework, and especially when choosing what to improve or climb, use logit."
(The message reads "NLPDJ" and "logic"; taken as NMKDGA and logit, the names used in plan 18.)

Measured basis (fix.archive/108): subjective share of points Chinese 82 %, math 73 %, English 46 %; YZ scoring rate
choice 58 % vs short answer 28 % (classical prose, 35 rows).

### 6.1 Priority
Among item-type profiles and within the loop, subjective profiles rank first.  Choice profiles are worked only as
far as the answer-order strategy needs (fast, never blank) until the subjective profiles of that subject pass L2.

### 6.2 NMKDGA per layer
| layer | N (one failure, first wrong step quoted) | M (aggregate) | K (runnable skill) | D / G / A |
|---|---|---|---|---|
| L1 screen | a text the screen kept that is not exam-like (or dropped that is) | by rule / genre | a screen rule with test cases | D = calibration on real exam texts; A = add rule + re-screen |
| L2 grader | an item where the grader's points differ from the official key | by scoring-point kind (missed keyword, synonym, over-credit) | a rubric fix or profile rule | D = known-score probe; G = human marker (dad for classical); A = rerun with worked gold rubric |
| L3 setter | a generated item the grader or a human rejects | by template slot | a generator constraint | D = grader on the generated key; A = regenerate with a real example |
| L4 loop | a point Erbao lost (her answer quoted) | cause_class x knowledge point | K card with a real Beijing example | D = probe item; G = hand to dad / teacher; A = redo with worked example |
| L5 strategy | a timed paper where a section overran or the essay was unfinished | by section | a time checkpoint rule | D = time log per section; A = timed topic drill |

### 6.3 Logit picks what to climb
- For each candidate (item-type profile for the builders, knowledge point for Erbao) estimate p = probability of
  scoring; the expected gain of working on it = points at stake x p(1-p) (the logit slope).  Work the largest first;
  this favours the steep band p 0.3-0.7 and high-point subjective items.
- Fix the number of rounds and the guard items before a climb; KEEP a change only on a significant paired gain that
  also holds on the guards (B03 ladder rule).
- For graders the same rule applies to rubric changes: a change is kept only if precision on the Beijing test set
  rises and the guard items (known-score probe) do not drop.

## 7. The syllabus is the root: standard -> knowledge points -> item types -> her weak foundations

Owner Feishu 2026-12-29T07:43:31Z (translated from Chinese): "We can simulate the setting committee and do the
'Da Vinci' work because the bank and the model's standard answers reached very high accuracy -- the starting point of
everything.  But by both books an exam always has a syllabus; it is the guiding principle of every plan and all
development and must be studied thoroughly, because the setters layer the knowledge points by the syllabus into
item types.  If, from the syllabus and our bank, we turn the model's solving ability into setting ability, graders,
answer templates and rubrics, can this whole training method let Erbao, while testing and improving, find the basic
knowledge points she holds weakly and go back to the basics and basic methods?  That is the fundamental way to win."

### 7.1 What exists (measured 2026-12-29)
| subject | knowledge points (leaves) | leaves with a standard level (know / understand / master / apply) | leaves never scored on 10 Beijing papers | methods | bank items tagged |
|---|---|---|---|---|---|
| Chinese | 103 (72) | 72 | 25 | 43 | 1,901 (100 %) |
| English | 80 (62) | 62 | 15 | 85 | 7,236 (100 %) |
| math | 140 (109) | 109 | 23 | 170 | 5,557 (100 %) |
| physics | 167 (140) | 140 | 31 | 100 | 3,841 (100 %) |
| chemistry | 96 (78) | 78 | 11 | 65 | 3,858 (100 %) |
| biology | 148 (120) | 120 | 20 | 48 | 3,830 (100 %) |
Source of every tree: the curriculum standard (2017 ed., 2020 rev.) with the Beijing exam explanation 2021 and the
yearly Beijing paper analyses (fix.archive 28, 29, 33, 39, 44, 45); weight = share of score on 10 Beijing papers.

### 7.2 The chain every layer follows
syllabus point (id, standard level, weight) -> the setters' layering into item types (blueprints: paper position,
type, score) -> per type: answer template + rubric (L2), each scoring point tagged with the knowledge point and method
it tests -> her answer graded per scoring point (L4) -> a lost scoring point is attributed to (knowledge point, method)
-> the logit pick (section 6.3) runs over syllabus points, not over item types -> when a point is weak in two or more
item types, she goes back to the basics: the textbook section, the base method card, and lower-level items (know /
understand) for that point, before more exam items.

### 7.3 Rules
1. Every plan names the syllabus points (ids) it serves; a tool or item without knowledge ids is not merged.
2. Every rubric scoring point carries knowledge id + method id (plan 21 schema extension).
3. Her diagnosis is per syllabus point across item types (scorebook rows -> point estimate), so a weak foundation shows
   even when it is spread over several item types.
4. Back-to-basics trigger: point estimate p < 0.5 on >= 2 item types, or a cause_class of "knowledge" twice -> a basics
   sheet (definitions, textbook examples, know/understand-level items) before exam-level items on that point.
5. Zero-weight leaves (never scored in 10 years) are kept for completeness but get no practice time unless the drift
   timeline (plan 15) shows them entering the paper.

### 7.4 Why the newest Beijing exam explanation is 2021 (owner question 2026-12-29T07:51Z)
- State Council guidance June 2019: provinces on the new curriculum no longer write an exam syllabus; NEEA's national
  syllabus ended with the 2019 edition, and from 2020 every paper is set against the curriculum standard (2017 ed.,
  2020 rev.) plus the China gaokao evaluation system (NEEA 2019, "one core, four layers, four wings"), which NEEA states
  is not a syllabus and does not fix the scope.
- Beijing's 2021 exam explanation was a transitional revision (English: single choice -> grammar-in-text fill); no
  later edition has been published.  What BEEA and the Beijing education research institute publish since then:
  (1) yearly paper analyses after each gaokao (2022-2025, e.g. the 2025 Chinese and math analyses), (2) the yearly
  admission rules (2026: Chinese, math, English 150 each; English listening-speaking computer test 50, two sittings),
  (3) statements on content changes (Oct 2024: the 2025 and 2026 Chinese paper content "stays stable, scope unchanged").
- So the syllabus layer = curriculum standard (scope and level) + evaluation system (requirements) + the 2021 Beijing
  explanation (last paper shape) + yearly paper analyses and the 10 real papers themselves (what is actually tested;
  drift timeline, plan 15).  To do: harvest the 2022-2025 Beijing paper analyses for all six subjects into
  kb/<subject>/sources.jsonl and tag each analysis claim to knowledge ids.

### 7.5 Syllabus version tracking (owner Feishu 2026-12-29T07:52:34Z)
Owner (translated from Chinese): "The syllabus is the most important document; we need a system that tracks syllabus
version changes, even the smallest, put them in the repo and diff by key point.  For a knowledge point, remember,
master and apply mean completely different exam difficulty."
- bin/syllabus.py; data/syllabus/sources.json (edition -> MOE url + archive sha256 + per-subject pdf sha256);
  data/syllabus/<edition>/<subject>.txt (normalised full text, one paragraph per line, so plain git diff shows every
  change) and <subject>.points.jsonl (one row per requirement sentence: section path, text, level verbs, level
  know / understand / master / apply, process verbs); data/syllabus/diff/<old>..<new>.<subject>.md (level changed,
  reworded, removed, added).
- Editions in: 2017 (MOE, release of 2018-08-15) and 2017 ed. 2020 rev. (MOE 2020-06), six subjects.
- Measured 2017 -> 2020: requirement points chinese 231, math 916, english 594, physics 634, chemistry 555, biology
  408 -> 407; level changes 0 in all six; reworded sentences 4 / 12 / 5 / 1 / 7 / 4 (wording only, e.g. chinese task
  group 9 widened to "socialist revolution, construction, reform" heroes and model workers; math "inner product (i.e.
  dot product)"; biology adds COVID-19 to the epidemic examples, one experiment list rewritten).  So the 2020
  revision does not change any examined level.
- kb levels vs the standard (bigram match of kb leaf names to requirement sentences, rough): matched leaves agree on
  level math 27/74, chemistry 12/43, biology 13/46, physics 0/77 (kb physics levels come from the Beijing physics
  exam explanation 2020 table 2, roman levels I/II, a different scale); chinese and english mostly unmatched (their
  standards are organised by task groups and themes, not knowledge sentences).  To do: an exact leaf -> requirement
  sentence map (model-assisted, hand-checked), then every kb leaf carries the standard sentence id and its level.
- Next editions to add when published: any new MOE revision; Beijing exam explanations (2021 is the last); yearly
  Beijing paper analyses as "exam-practice" evidence next to the written requirement.

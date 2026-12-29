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

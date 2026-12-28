---
name: poem-screen
description: Screen classical poems for Beijing-gaokao-style poetry sets. Use when choosing poems for practice sheets, when the owner asks whether a poem is "fit for questions" or "fit for hard (L4) questions", or when a candidate list must be expanded. Fits each poem to the answer template, writes the routine question types it supports, and records the poet's biography and the poem's background.
---

# poem-screen

Owner Feishu 2026-12-28T11:20Z (translated from Chinese): "If a poem cannot be asked the routine questions of past
exams that fit the answer template, it is not a qualified poem.  We need a skill to screen and pick poems: only poems
fit for questions, and fit for hard questions, are candidates.  For each chosen poem: a short biography of the poet
plus the concrete background of the poem."

## The template (learning book, part 4 section 3 -- lab/play/jijian/book.md)

A 5-point thought-and-feeling answer is a fill-in:
1. "through describing ___" -- quote the poem's concrete content (1 pt)
2. "expresses the thought of ___" (2 pts)
3. "conveys the feeling of ___" -- one or two of joy, anger, worry, longing, grief, fear, shock, or a synonym (2 pts)

## The routine Beijing question types (bank, Beijing 2016-2025 open poetry items)

image (imagery and what it carries), line (layered meaning of one couplet), compare (with another poem or text),
comment (explain a critic's remark), feeling (thought and feeling), reason (the reasoning in a Song shi).

## Rule

- PASS = all three template slots filled from the poem AND at least 3 of the 6 types can be asked with an answer.
- L4 (rule 2, owner-approved 2026-12-28T19:14Z) = exam-aligned: as the Beijing paper does, a short background
  note (date, place, the poet's situation) is supplied with the poem, and one question becomes answerable in more
  depth with it.  The screener must write that note (`note`); no note -> not L4.  Rule 1 ("cannot be answered
  without the background") rated only 2 of the 10 gaokao poems 2016-2025 L4; rule 2 rates 6 of 10 (all 10 pass).  Against the real papers: 3 of the 4 non-L4 (2016, 2017, 2019) carry no background note in the exam either; rule 2 agrees with the exam on 9 of 10 (miss: 2025 three-poem set).
  Re-run the check with `python3 bin/poemscreen.py calibrate` (calibration set /tmp/bjgk_poems.json on c16wsl).
- Cache entries carry `rule`; `run` re-screens entries whose rule differs from `RULE` in bin/poemscreen.py.
- Candidates = PASS poems; hard-question candidates = PASS and L4.
- Each candidate carries: bio (<= 80 characters), background (date, the poet's situation; "unknown" if unsure, never
  invented), the filled template, the questions with answer points.
- If fewer than 100 poems pass from the current pool, widen the pool (more poems per famous poet, then the full
  Tang shi / Song ci corpus) and screen again.  The anthologies (Tang 300, Song ci 300) are not the exam's source:
  0 of the 10 Beijing gaokao poems 2016-2025 are in them.

## Tools

- `python3 bin/poemscreen.py run [--src data/poetry_top100.json] [--n N]` -> data/poemscreen.json (cached per poem,
  fleet lserver gpt-6.1-sol, prompt in data/poemscreen.zh.json)
- `python3 bin/poemscreen.py report` -> screened / pass / pass_l4 / fail list

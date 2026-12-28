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
- L4 = at least one of those questions needs the poet's life or the poem's occasion to answer well.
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

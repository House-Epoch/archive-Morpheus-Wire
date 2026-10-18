---
id: ENTRY_015
title: Small LLMs rejected; LAYA cast wording sweep; stacked naming loops
date: 2026-10-18
status: open
runs: [run_20261018051739, run_20261018051803]
author: agent
summary: Llama 3.2 1B and Phi-4-mini were worse than LAYA. No zero-shot wording separates cast well. Stacked loops run fast (2,440 calls, 24 s) but pick the wrong words.
---

## What we asked
1. Can a small local generative model (Llama 3.2 1B, Phi-4-mini) name entities in the exact source wording?
2. Which single-question wording makes zero-shot cloud LAYA detect cast presence?
3. Can stacked LAYA loops (flag, pick a word, review "full name?", subtract and pick again) name cast, props and locations, and bound dialogue and action spans?

## What the data shows
- Small LLMs, 20 slices (unregistered, records/.build/slm_naming_*): Llama 3.2 1B had 79 items not found in the slice, 464 format-error lines and 7 runaway generations. Phi-4-mini had 241 of 354 items not found in the slice. Both repeated themselves, made up characters and paraphrased.
- Cast wording sweep (run_20261018051739): 245 slices × 7 wordings, 1,715 calls, 15.3 s, 0 errors. Best separation was n_person at +0.22. n_speaks (−0.42) and both A/B choices (about −0.2) were inverted. The earlier bare A/B (0.70 on 20 keyed slices) is still the best detector.
- Stacked loops (run_20261018051803): 2,440 calls, 24.0 s, 0 errors. Draft-key presence accuracy: cast 7/20, prop 10/21, location 17/20, dialogue 11/20, action 13/21.
- Cap hits: cast 15 at the word cap and 6 at the name cap, prop 12 and 9. Dialogue and action had 1 each.
- Name picks include real cast (EVAN 6, Julie 5, MILO/Milo 4, JUNE 2, Reed's 2) mixed with junk (EXT, INT, LAST, funny, Okay). Spans often come back as a single word ("EVAN", "EVAN V.O").

## Judgment
- [cut] Small local generative models for naming.
- [keep] LAYA throughput: about 100 calls/s at concurrency 16, so stacked loops cost seconds.
- [rethink] The pick step. Choosing from every word in the slice lets scene headers and filler win. Candidate fix: limit the pick list to capitalised tokens or speaker-cue lines (a filter, not a label).
- [rethink] The review step rarely says "yes, full name", which drives the word-cap hits.
- [rethink] Span bounding: the end pick lands on the start word.

## Doubts
- The answer key is a draft and unverified, with about 20 keyed slices per category.
- Loops used the bare A/B flag wording for every category; only the cast wording has been swept.
- One run each.

## Next
- Sweep the pick-list filter and the review wording, cast first.
- Nik verifies tierA_draft.json.

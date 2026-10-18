---
id: ENTRY_016
title: Review sweep — adversarial closes names; the cast flag is the bottleneck
date: 2026-10-18
status: open
runs: [run_20261018052322]
author: agent
summary: Adversarial review halves word-cap hits (15 to 8). Neighbour challenge says yes to almost everything. Cast misses (12 of 19) come from the flag, not the review.
---

## What we asked
Which review wording lets the cast name loop close, and does a "same sentence?" neighbour challenge bound dialogue?

## What the data shows
- 2,814 calls, 28.2 s, 0 errors.
- Cast presence (draft key, 20 slices): 7 hit, 12 miss, 1 false alarm, the same in all three modes, because the flag is shared.
- Word-cap hits: control 15, adversarial 8, neighbour 105. Multi-word names: 34, 18 and 117.
- The neighbour challenge accepts almost every next word ("EXT THE LAST", "Then she looks", "Julie she's ridiculous").
- Dialogue (draft key): 4 hit, 6 miss, 2 false alarm, 8 correct empty. Mean span 6.8 words. 25 spans ran to the slice edge without a "no".
- Slice cores cut mid-word ("Everybod", "ti"), so the last word of a slice can be a fragment.

## Judgment
- [keep] Adversarial review for name closing.
- [cut] Neighbour challenge, as worded, for names. It has a yes-bias.
- [rethink] The cast flag. Misses dominate; lower its threshold, since noise is acceptable and misses are not.
- [rethink] The dialogue "same sentence?" check has the same yes-bias. Flip it adversarially: "Does the sentence end before X?"
- [rethink] Mid-word slice cuts. The warm-up/cool-down overlap should complete the word; check the chunker.

## Doubts
- Draft key is unverified, about 20 slices per category.
- One run.

## Next
- Cast flag threshold sweep (0.5 down to 0.2), measured as misses vs false alarms.
- Adversarial dialogue end check.

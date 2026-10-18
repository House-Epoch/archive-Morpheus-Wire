---
id: ENTRY_014
title: 25-token full-script baseline
date: 2026-10-18
status: open
runs: [run_20261018035135]
author: agent
summary: The whole Julie script is now 245 slices of 25 tokens and detaches 6,122 tokens, but adjustment still accepts 184 pair records to reach 23 canonical entities.
---

## What we asked
What does the full pipeline record when every time point is a 25-token slice and detached tokens are the union of the cores?

## What the data shows
- Pre-graph ran in 46.1 s: 245 time points, bytes 0 through 24,486, 115 provisional entities, 245 LAYA calls at 188 ms average.
- Domain counts on those slices: 176 dialogue, 25 action, 28 cast, 12 location, 4 prop. 98 slices flagged as clues.
- Adjustment ran in 103.6 s: 678 candidate pairs, 184 accepted pair records, 23 canonical entities.
- Detached tokens are 6,122, the same figure as the whole file at 4 characters per token.
- The use stage was not reached.

## Judgment
- [keep] The slice cut covers the file from the first character, and the detach total matches that coverage.
- [rethink] 184 accepted pair records from 115 entities is still a pair count. The net drop is 115 to 23.

## Doubts
- No answer key, so 23 canonical entities is unverified.
- Neighbour overlap is still 200 tokens, and the token size is still 4 characters per token.
- One run. This is the baseline, not a comparison against the v2 spec.

## Next
- Align the slice overfill and the merge path to the v2 spec, one change at a time.
---

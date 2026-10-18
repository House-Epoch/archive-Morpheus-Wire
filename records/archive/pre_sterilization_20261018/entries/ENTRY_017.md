---
id: ENTRY_017
title: Float everything — flag bar 0.2 cuts misses sharply; picks pull character names into every category
date: 2026-10-18
status: open
runs: [run_20261018052925]
author: agent
summary: Dropping the flag bar from 0.5 to 0.2 cuts cast misses from 12 to 3 and dialogue misses from 8 to 1, at modest false-alarm cost. But the word picks for props, locations, dialogue and action mostly return character names.
---

## What we asked
With no name assembly, how many keyed slices does each category catch as the flag bar drops from 0.5 to 0.2?

## What the data shows
- 3,189 calls, 29.5 s, 0 errors, 234 re-picks after "are these all?" said no.
- Misses at bar 0.5 → 0.2 (draft key): cast 12 → 3, prop 9 → 4, location 2 → 1, dialogue 8 → 1, action 6 → 2.
- False alarms at bar 0.5 → 0.2: cast 1 → 1, prop 2 → 7, location 1 → 4, dialogue 1 → 5, action 1 → 5.
- Cast index top: EVAN 32, Evan 14, Julie 9, MILO 6, June 6, JULIE 6, BEN 5, plus noise (LAST 12, INT 10).
- Prop, location, dialogue and action indexes are also topped by EVAN, Evan, JULIE and MILO. Only a few category words appear (bar, NIGHT, opens, laughs).

## Judgment
- [keep] Flag bar at 0.2 for all categories. Misses fall sharply, and noise is acceptable by design.
- [keep] Multi-pick plus "are these all?"; cast now floats nearly every keyed character slice.
- [rethink] The pick wording for non-cast categories ("Which words name the X?"). Capitalised character names win regardless of category. Candidate: exclude words already floated as cast before the category pick (a filter, not a label).
- [doubt] Location has only 3 positive keyed slices, so its numbers mean little.

## Doubts
- The draft key is unverified, with about 20 keyed slices per category.
- One run.

## Next
- Re-run with cast words removed from the non-cast pick lists, and compare the indexes.

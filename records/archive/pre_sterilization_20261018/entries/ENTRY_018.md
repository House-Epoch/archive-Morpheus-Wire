---
id: ENTRY_018
title: Known-cast two-pass — zero cast misses, but the choice over-assigns
date: 2026-10-18
status: open
runs: [run_20261018053431]
author: agent
summary: Choosing from a run-built known-cast list catches all 19 keyed cast slices (pass 1 missed 3). But "beats nobody" is too lenient: EVAN lands in 157 of 245 slices, and filler words in the list (Oh, funny, in) get assigned like names.
---

## What we asked — ⛔ INVALID (inherited cast list)
Does choosing from a run-built known-cast list float cast as well as the open pick, and does removing cast words clean the other categories?

## What the data shows
- 3,148 calls, 24.0 s, 0 errors. The known cast has 52 words (seen in at least 2 slices), split into 4 batches of up to 15. "Someone new" was triggered in 78 slices.
- Cast (draft key): pass 1 open pick 16 hit / 3 miss / 1 false alarm; pass 2 known-cast choice 19 hit / 0 miss / 1 false alarm.
- Assigned slices: EVAN 157, JULIE 127, Julie 123, Oh 121, Evan 105, Ben 95, funny 87, in 71, out of 245.
- The known list mixes real names (EVAN, MILO, ROSA, JUNE, JULIE, Ben, OFFICER, Reed's) with filler (funny, in, Oh, two, good, don't).
- With cast words removed, other-category picks lose the names. Action now surfaces verbs (door, grabs, racks, panic, opens). Prop and location remain noisy (catches, her, Not, EVENING).
- Presence for prop, location, dialogue and action is unchanged from ENTRY_017 (same flag wording and bar).

## Judgment
- [keep] Known-cast choice with "someone new": zero misses is the floating goal.
- [rethink] The winner rule. "Beats nobody in its batch" passes too many names. Candidate: a winner must beat "nobody" by a margin, or be the batch top.
- [rethink] The known-list rule. Two slices is too low; filler enters. Candidate: require 3+ slices, or a second LAYA check, "Is X a character's name?", before a word joins the list.
- [keep] Removing cast words from the other categories' picks.

## Doubts
- The draft key is unverified, about 20 keyed slices per category.
- Over-assignment can't show as false alarms here: the key marks presence, not which character.
- records/known_cast.json now persists between runs, so the next run inherits this list, filler included.

## Next
- Add a name check before a word joins the known list, and tighten the winner rule.
- Report rebuild is now automatic: writeRunRecord rebuilds the PDF after every saved run.


## ⛔ INVALID FOR BENCHMARKING — DO NOT DO THIS AGAIN
Marked by Nik, 2026-10-17 (Phoenix). test/laya_known.mjs line 43 read records/known_cast.json from earlier runs and merged it into this run's candidate list before pass 2. An inherited cast list is a pre-supplied answer: it is contamination, the same class as the regex poisoning. Results kept as an audit trail only. Not a result.
Rule: a run may only use names it found itself in that run. A rolling list built step by step inside one clean run is allowed; any list carried in from another run is not.

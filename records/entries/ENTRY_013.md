---
id: ENTRY_013
title: Full benchmark screenplay, end to end
date: 2026-10-17
status: rethink
runs: [run_full_script_feature_1792289640704]
author: migrated from README (original author: agent)
summary: The whole script runs without crashing, but graph adjustment takes 87 s and two of its counters are not trustworthy.
---

## What we asked
What happens when pre-graph and graph adjustment run across all 20 scenes of the benchmark script?

## What the data shows
- Pre-graph finished in about 4.9 s; graph adjustment took about 86.7 s, so 95% of the time is in adjustment.
- 95 provisional entities collapsed to 9 canonical ones.

## Judgment
- [keep] Pre-graph scales to a full feature without errors.
- [rethink] Adjustment compares 524 candidate pairs one by one; it needs a co-occurrence gate before calling LAYA.
- [rethink] The original write-up said the whole script ran "under 5 seconds". That was pre-graph only. Total was 91.6 s.

## Doubts
- 183 merges from 95 entities is impossible as unique merges; the counter is wrong.
- 14,017 tokens "detached" from a ~6,122-token script means overlapping windows are double-counted.
- A time point here is a whole scene, not a 25-token slice, so this does not yet test the spec's ingest.
- No answer key: 9 canonical entities may or may not be the right 9.

## Next
- Fix both counters, add the co-occurrence gate, and build the answer key (Q004).

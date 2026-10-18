---
id: ENTRY_009
title: Directive injection on the full assembly
date: 2026-10-17
status: rethink
runs: []
author: migrated from README (original author: agent)
summary: Total time dropped from 3.4 s to 2.1 s after adding the directive, but one before-and-after pair can't show that the directive caused it.
---

## What the data shows (legacy record, not validated)
- Pre-graph went from 548 ms to 265 ms, adjustment from 2,850 ms to 1,839 ms, and the total from 3,398 ms to 2,105 ms.

## Judgment
- [keep] Keep the directive. Entry 008 already justifies it on quality.
- [rethink] Drop the claim that the directive halves API latency. Remote latency changes from call to call; it needs repeated runs (at least 5 each way) before any speed claim.

## Doubts
- Adjustment detached 682 tokens and left 546 active, the exact numbers the old exporter used as fake defaults. Check the raw record before trusting them.

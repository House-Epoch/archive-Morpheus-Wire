---
id: ENTRY_001
title: Boundless LAYA endpoint works
date: 2026-10-17
status: keep
runs: []
author: migrated from README (original author: agent)
summary: The LAYA endpoint answers several typed questions in one call in about 400 ms with zero output tokens.
---

## What the data shows (not recorded as a run)
- 200 OK in 401 ms, with 306 input tokens and 0 output tokens.
- choice needs a non-empty dictionary of options, score needs a non-empty list, and noul needs instructions.

## Judgment
- [keep] Batch several questions into one call.

## Doubts
- The README lists the endpoint as api.inference.boundless.network/v1/systemone, but the spec says inference.boundless.network/v1. Confirm which one is live.

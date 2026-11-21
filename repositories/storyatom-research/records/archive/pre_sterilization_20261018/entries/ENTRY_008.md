---
id: ENTRY_008
title: How to give LAYA instructions
date: 2026-10-17
status: keep
runs: []
author: migrated from README (original author: agent)
summary: LAYA ignores a separate system field; a directive written at the top of the state text roughly doubles its sensitivity, so all calls put the directive there.
---

## What the data shows (legacy record benchmark_run_entry008_laya_system_prompt.json)
- Separate system field: 0.0358, the same as no directive at all.
- Plain text: 0.0546. Directive at the top of the state text: 0.1167.

## Judgment
- [keep] Always put the directive at the top of the state text. Never send a separate system field.

## Doubts
- One excerpt. A larger number doesn't automatically mean a better answer, so this needs an answer-key check.
- The README called this Entry 006 while the old PDF called it 008. It's settled as 008 here (see Q007).

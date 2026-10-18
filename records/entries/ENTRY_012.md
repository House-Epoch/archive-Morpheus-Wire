---
id: ENTRY_012
title: Story-neutral directive for LAYA
date: 2026-10-17
status: keep
runs: []
author: migrated from README (original author: agent)
summary: Removing story-specific wording from the LAYA directive still gave sensible scene domains and clue flags, so the neutral directive stays.
---

## What we asked
Does a directive with no story-specific assumptions still let LAYA sort scenes by domain and flag planted clues?

## What the data shows (legacy record, not validated)
- 6 scenes, 34 provisional entities, 6 calls, about 271 ms average.
- Scenes 1–5 came back as dialogue and scene 6 as action. Clue probability was 0.765 and 0.688 on scenes 1–2, and 0.243 on routine dialogue.

## Judgment
- [keep] Keep the neutral directive as the default. It removes the risk of leaking the answer into the prompt.

## Doubts
- Six scenes, and nobody checked them against a hand-made answer, so "correctly identified" was a judgment call, not a measurement.

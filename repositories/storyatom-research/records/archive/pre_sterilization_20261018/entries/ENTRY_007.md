---
id: ENTRY_007
title: Level-by-level category lists for LAYA
date: 2026-10-17
status: rethink
runs: []
author: migrated from README (original author: agent)
summary: Per-level category lists work, but they were written before the level moves agreed in planning, so they need updating to match the spec.
---

## What the data shows (legacy record, not validated)
- L6 dialogue: 262 ms. L5 wardrobe: 154 ms. L3 ambience: 173 ms. All three landed in sensible categories.

## Judgment
- [keep] One category list per level, kept in `src/boundless/laya_taxonomies.js`.
- [rethink] The lists still put wardrobe at L5 and ambience at L3. Both have since been moved to L6, so they must be updated.

## Doubts
- Only 3 excerpts, and no answer key.

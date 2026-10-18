---
id: ENTRY_011
title: What LAYA is good at, and what it is not
date: 2026-10-17
status: keep
runs: []
author: migrated from README (original author: agent)
summary: LAYA handles small choices (3–5 options), yes/no checks and priority scores well; long option lists flatten its confidence, so those go to the LLM.
---

## What the data shows (legacy record, not validated)
- With no directive, a dialogue excerpt was labelled L1 at 0.082 confidence. With the level directive it picked DIALOGUE_LINE, with a yes/no score of 0.945.
- Lists of 10 or more options pushed the winning confidence below 0.05.
- Four questions in one call took about 150 ms.

## Judgment
- [keep] Use short option lists, yes/no checks and scores, always with a directive.
- [cut] Deep category trees in one LAYA call.
- [keep] Hand any fine-grained reading of meaning to the graph-adjustment agent.

## Doubts
- A handful of excerpts. This sets the scope rule, but it isn't a measured accuracy.

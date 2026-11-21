---
permalink: luna-portal/repos/story-atom/docs/legacy-pregraph/retired
title: RETIRED
type: note
---

# RETIRED — legacy pregraph engine (documentation only)

This tree is the legacy Story Atom graph engine (the `pregraph/` build: Time Graph stage,
inverted-collision binding, two-wave micro passes, and the stage skills' run code), preserved
**as documentation** under Phase 3 of the Morpheus Wire Simplification Plan (2026-11-10).

It is **not executed code**. Nothing in the surviving stack imports from here:

- The one graph engine is the hybrid build in `service/sa/hybrid/`, hosted by
  `service/sa/pregraph_runs.mjs` (`startEngineRun`) and dispatched from `service/sa/tools.mjs`.
- The shared schema/ports the engine uses live in `service/sa/shared/`.
- The stage tools (`story_atom_timegraph_start`, `story_atom_graphbinding_start`) are retired;
  a build is one run through `story_atom_pregraph_start`.

Contents: the legacy engine tree (formerly `pregraph/`), the retired stage skills' run code
(`skills-run/<name>/`, formerly `skills/sa-*/run/`), and the legacy-engine tests
(`tests/`, formerly part of `test/sa/`). The measured prompts and runbooks here are the
reference for how the legacy engine behaved; do not resurrect code paths from this tree.
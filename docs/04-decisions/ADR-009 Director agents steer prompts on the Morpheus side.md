---
tags: [type/decision, project/morpheus-wire, status/ratified]
status: ratified
date: 2026-09-03
---
# ADR-009 Director agents steer prompts on the Morpheus side

## Decision

Story Atom authors every prompt. Morpheus may run a **director agent** per
rendered unit that turns the authored leaf plus the media that already exists
into the render instruction actually sent to the provider:

- The first frame of a project renders exactly as authored. From the second
  frame on, `frame_director_agent` reads the authored prompt, the frame that
  just rendered, the scene's `chr_` events, the frame's position in the
  scene's timing and a callsheet of every rendered frame, and returns a
  corrected, more specialized prompt for the next frame, with or without prior
  frames as references.
- `clip_director_agent` reads the previous clip, the opening still and Story
  Atom's motion, acting and event fields, and returns one prompt under the
  provider's character cap.
- Both are Grok 4.3 calls that live in Morpheus. They never write to
  `store.db` or `generation_packages*.json`; the leaf stays the source of
  truth for staleness and re-renders. A mechanical validator accepts a
  director's prompt only if the authored cast, prop and location ids, the shot
  line, every quoted dialogue line and every timing marker survive; otherwise
  the authored prompt ships unchanged.
- Every decision is stamped in `production_state.json` next to the authored
  text and carried on the generation ledger row.
- They are advisory and fail-open under [[ADR-004 Verifiers are advisory]]:
  never a failed job, never a second render, never a regeneration. One
  authored unit, one render, better prompting.

## Context

[[Media Layer]] says handlers do not author story and a wrong prompt is fixed
in Story Atom, never in a handler. That rule exists so nobody patches prose in
`frame_handler`; it was never meant to forbid Morpheus from knowing what it
already rendered. Story Atom emits no continuity leaf, the prior-frame
reference ladder is pinned off in production, and the render loop is already
strictly sequential, so every frame is rendered blind to the one before it.
The owner set the direction on 2026-09-03: cinematic quality and natural
progress from picture to picture come from more specialized prompting between
renders, not from regenerations. Specification: [[WP-10 Director Agents and Callsheet]].

## Consequences

- [[Media Layer]] gains a director layer between the package and the handler;
  the authorship rule is restated as "Story Atom authors, Morpheus directs,
  handlers render", with the leaf untouched.
- Two flags, `MORPHEUSWIRE_FRAME_DIRECTOR` and `MORPHEUSWIRE_CLIP_DIRECTOR`,
  default off until the WP-10 canary prices the calls; with both off the
  submitted prompts are byte-identical to today.
- Director-chosen prior frames use the existing stamped `previous` reference
  bucket through a per-call allowance; `MORPHEUSWIRE_PRIOR_FRAME_REF` stays as
  the global fallback and is not retired.
- The callsheet is a Morpheus report artifact under `reports/`, registered as
  `report_kind="callsheet"`; it is an LLM input and never a provider input.
- Director LLM cost is recorded through the existing token path and reported
  per unit against the render it steered; no new charge slot.
- The Creation Engine vault's handler rule ("Handlers do not author story …")
  needs the same carve-out recorded by its owner; until then this ADR is the
  repo-side statement of it.

Related: [[WP-10 Director Agents and Callsheet]] · [[Media Layer]] · [[ADR-004 Verifiers are advisory]] · [[ADR-001 Story Atom is the only story model]] · [[ADR-012 Comic panel and page direction]]

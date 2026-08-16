---
aliases: [body roster agent, body_roster_agent, extras roster, crowd roster]
tags: [type/agent, project/story-atom, wave/2]
created: 2026-08-15
updated: 2026-08-15
wave: 2
kind: declare
namespace: xtr_, crd_
model: grok-4.3
---
# body_roster_agent

Wave 2, one whole-source read. Declares **source-established non-cast body identity** before Chrono.

## Owns

- `xtr_`: a distinct non-cast body the source can point at;
- `crd_`: a source-established or recurring population/mass.

It does not write `applies[]` because `chr_` does not exist yet. It does not infer generic environmental crowds merely because a location could contain one.

## Reads

Source plus the Wave-1 species/culture/look registries and the already-declared featured `cast_` exclusion set.

## Why it exists before Chrono

Choreography needs all source-established bodies available while it maps physical continuity. Declaring every extra/crowd only after the event index made those bodies causally invisible to the one pre-index lens that needed them.

## Downstream

`choreography_agent` may use these ids before Chrono. After Chrono, `presence_agent` patches each canonical `xtr_`/`crd_` with the `chr_` events it factually occupies. Frame and Panel then receive applicable presence and decide visual manifestation.

Identity is authored once. Presence mapping never remints it.

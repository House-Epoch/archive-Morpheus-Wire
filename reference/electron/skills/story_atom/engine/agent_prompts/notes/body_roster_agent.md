---
aliases: [body roster agent, body_roster_agent, extras roster, crowd roster]
tags: [type/agent, project/story-atom, wave/2.2]
created: 2026-08-15
updated: 2026-08-15
wave: 2.2
kind: declare
namespace: xtr_, crd_
model: grok-4.3
---
# body_roster_agent

Wave 2.2, one whole-source read after `cast_agent` completes. Declares **source-established non-cast body identity** before Dialogue, Choreography and Chrono.

## Owns

- `xtr_`: a distinct non-cast body the source can point at;
- `crd_`: a source-established or recurring population/mass.

It does not write event applicability because `chr_` does not exist yet. It does not infer generic environmental crowds merely because a location could contain one.

## Reads

Source plus Wave-1 species/culture/look registries and the completed featured `cast_` exclusion set. The separate 2.2 stage is a real dependency barrier; table order inside Wave 2 is not treated as sequencing.

## Why it exists before Chrono

Choreography needs all source-established bodies available while it maps physical continuity. Declaring every extra/crowd only after the event index made those bodies causally invisible to the pre-index lens that needed them.

## Downstream

`dialogue_agent` can resolve non-cast speakers. `choreography_agent` may use these ids before Chrono. After Chrono, `presence_agent` maps each canonical `xtr_`/`crd_` to the scoped `chr_` events it factually occupies. Frame and Panel receive applicable presence and decide visual manifestation.

Identity is authored once. Presence mapping never remints it.

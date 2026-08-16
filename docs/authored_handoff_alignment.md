# Authored Handoff Alignment Follow-up

This document is the binding implementation contract for the post-#50 architecture correction.

## Why this PR exists

PRs #44, #45, #47, #48, #49 and #50 established the intended authored pipeline and deterministic handoff boundary. A repository-wide review after #50 exposed several places where the machine implementation still differs from that architecture or from the real production data shapes.

This PR is a correction pass. It must not introduce new creative authority, a replacement pipeline, or a second package system.

## Final authority topology

```text
SOURCE-ESTABLISHED BODY/WORLD CANON
        |
        v
DIALOGUE
        |
        +------------------+
        |                  |
        v                  v
    THEMATIC          CHOREOGRAPHY
 nar/ke/cfl/thm           cho_
        |                  |
        +--------+---------+
                 v
               CHRONO
                 v
                ARC
                 v
             MOVEMENT
           /     |      \
       FRAME    SFX    VIDEO
         |
       PANEL under comic scope
```

Authority rules:

- Choreography answers where bodies are and what minimum physical continuity connects positions before `chr_` exists.
- Chrono alone decides event grain and mints `chr_`.
- Arc owns character continuity over `chr_` ranges.
- Movement owns event-local physical performance for an already-indexed event.
- Movement must not reread raw `cho_` as a second macro-continuity authority.
- Frame/Panel decide picture manifestation.
- Video consumes authored frames, Movement, Arc, exact dialogue/voice, sound and manifested presence. It does not restage raw applicability.
- Deterministic packaging gathers authored truth and never repairs it creatively.
- Morpheuse Wire consumes package instructions + reference bindings and never reconstructs story meaning.

## Correction A: source-established body roster before Chrono

The intended early body model is:

```text
wave 2 body roster
  cast_ = featured principals
  xtr_  = source-established distinct non-cast bodies
  crd_  = source-established/recurring populations
```

Choreography must be able to consume source-established `cast_`, `xtr_`, and `crd_` before Chrono.

Post-Chrono Presence is primarily an applicability/inference layer:

```text
known xtr_/crd_
    + chr_
      -> applies[]
```

If genuinely inferred environmental/background presence is still allowed after Chrono, implement it without violating namespace ownership or causal ordering. Do not solve this by letting two unrelated agents silently mint the same canonical namespace.

The final implementation must have one explicit, testable ownership model for early declaration and later applicability/inference.

## Correction B: Movement must not depend on raw Choreography

The final causal rule is:

```text
Choreography -> Chrono -> Arc -> Movement
```

`movement_action_agent` must not list `cho_` as direct load-bearing input. It receives the indexed event, active Arc, established location/sublocation, participating bodies/presence, props, relations and exact dialogue needed to perform the event.

A missing macro travel fact at Movement time is an upstream graph gap, not permission to reconstruct Choreography.

## Correction C: scheduler/canon metadata agree

Executable scheduler order and canonical namespace metadata must agree, including Arc at wave `3.4`.

No compatibility table may advertise an authored/execution wave that makes a valid current node look illegal.

## Correction D: #50 must consume real production shapes

The package compiler must be tested against the actual Wave 6/Wave 7/State Tracker shapes rather than synthetic flattened fixtures.

Required fixes include:

1. Preserve a scoped store/view when resolving authored clip plans. Scoped package compilation must never unwrap into ambiguous cross-scope lookups.
2. Resolve picture reference bindings from final State Tracker data, including subject age/state, prop mode, and carried relationships.
3. Serialize renderer-facing Blocking and Atmosphere fields from their actual nested patch structures. Do not stringify patch dictionaries or leak provenance such as `inherited_from` into provider prompts.
4. Every unusable package item is explicitly `provider_ready: false` while remaining inspectable.
5. Dialogue-bearing Video packages require exact canonical text, canonical speaker, and a complete canonical voice before they can be provider-ready.
6. Authored inputs that cannot be consumed produce explicit `Gap` records. Do not silently discard malformed dialogue entries, extra extension prompts, orphan panels, or other authored content.
7. Comic pages preserve authored `delivery_order`; missing order is a gap, not permission to sort by cid as a creative/semantic fallback.
8. Package compilation/writing has an independent error boundary. Failure must be visible; `generation_packages*.json` must not silently vanish inside a broad media `except`.
9. Page schema tests use the current `nodes[]` / `cid` / `has_more` envelope.

## Correction E: deterministic entity package checkpoint

Cast package compilation is a deterministic checkpoint after the required entity truth exists, not a semantic wave.

Expose the same package compiler by family/checkpoint so Morpheus can receive cast roots/variants before downstream frame/video production:

```text
entity canon ready
  -> cast_base / age / state package availability

final picture/clip/page truth ready
  -> frame / clip / comic package availability

final aggregation
  -> generation package manifest
```

Do not create a second compiler or an agent for this.

## Completion gate

Do not mark this PR ready until all are true:

- source-established non-cast bodies can exist before Chrono under one explicit ownership model;
- Choreography can consume those early bodies without seeing `chr_`;
- Presence applicability remains post-Chrono and producer-agnostic;
- Movement no longer consumes raw `cho_`;
- scheduler/canon agree on Arc 3.4;
- #50 package code consumes real production state/patch shapes;
- scoped package compilation cannot become ambiguous;
- Frame, Clip and Comic readiness fails closed per item;
- no authored input is silently dropped;
- package artifact failures are observable;
- cast package checkpoint is available before downstream media execution;
- tests cover real emitted shapes and cross-scope behavior;
- no deterministic creative fallback/planner is introduced.

This PR is the final Story Atom handoff-alignment gate before Morpheuse Wire #450 should implement the NarrativeGraphV5 retirement against the package contract.

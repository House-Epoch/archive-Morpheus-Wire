# Authored Handoff Alignment

This is the binding post-#50 correction contract before Morpheuse Wire #450 consumes Story Atom packages.

## Authority topology

```text
SOURCE / WORLD CANON
        ↓
CAST + WORLD ENTITIES (2)
        ↓
BODY ROSTER (2.2)
        ↓
DIALOGUE (2.5)
        ↓
THEMATIC (2.7)      CHOREOGRAPHY (2.7)
        └──────────┬──────────┘
                   ↓
                CHRONO (3)
                   ↓
                 ARC (3.4)
                   ↓
              MOVEMENT (3.5)
              /      |       \
           FRAME    SFX     VIDEO
             \
             PANEL
                   ↓
       DETERMINISTIC PACKAGES
                   ↓
            MORPHEUSE WIRE
```

Semantic/artistic authority belongs to agents. Runtime may enforce structural integrity, exact pointer resolution, ordering, scope isolation and fail-closed readiness. It may not invent story truth.

That boundary applies to the graph and every handoff:

- agents author meaning, emitted fields, node identity, membership, and order;
- graph projection is read-only and mechanical;
- packaging may validate, dereference explicitly named canonical ids, serialize, and hash authored truth, but it may not fill creative fields, choose defaults, rank references, or manufacture identity/order/requiredness.

## Early non-cast identity

`cast_agent` completes featured `cast_` / `age_` at Wave 2. `body_roster_agent` then runs at Wave 2.2 so its `cast_` exclusion set is a real dependency rather than same-wave table order.

`body_roster_agent` owns source-established:

- `xtr_` distinct non-cast bodies;
- `crd_` recurring/source-established populations.

It does not know `chr_` and does not author event applicability.

`choreography_agent` can therefore consume canonical `cast_`, `xtr_`, and `crd_` before Chrono while remaining blind to `chr_`.

## Presence after Chrono

`presence_agent` owns no namespace. It maps existing `xtr_` / `crd_` to factual event presence by returning logical `applies` patches.

Because Chrono is scope-sensitive while body identity is shared, runtime persists these lists as:

```text
xtr_/crd_.applies_by_scope[scope] = [chr_...]
```

The inverse applicability join reads only the current scope's list. This prevents both last-writer-wins and collisions where `chr_0001` exists in more than one medium.

`applies` means factual presence, never picture visibility. Frame/Panel decide visual manifestation. Video inherits that manifestation and never restages raw applicability.

A missing body identity is an upstream graph gap. Presence cannot mint one; it uses the existing incomplete-call (`has_more`) failure channel rather than an unsupported finding/note field.

## Choreography → Chrono → Arc → Movement

Choreography owns macro story-space continuity before the event index.

Chrono alone owns event grain and consumes both Thematic and Choreography.

Arc runs at 3.4 and owns character continuity over indexed ranges.

Movement runs at 3.5 and consumes indexed `chr_`, active Arc, established bodies/places/props/relations/dialogue. It does **not** consume raw `cho_`. Missing macro travel at Movement time is an upstream gap, not permission to reconstruct Choreography.

## Canon/scheduler agreement

Executable scheduling and public protocol metadata agree on:

- body roster: 2.2;
- Arc: 3.4;
- Movement/Presence/States/Viewer: 3.5.

The closed wave vocabulary accepts those values.

## Current appearance/state authority

The retired `state_tracker_agent` is not a production dependency.

Canonical appearance truth is authored by:

```text
states_agent
  → state_ / state_trigger_
  → state_.applies over scoped chr_
```

Deterministic `storyatom.package.surface` resolves those records onto each picture. Multi-event pictures retain all represented `chr_` values; conflicting or missing manifested character surface fails package readiness rather than selecting one silently.

Legacy nested `state` patch data may be read as compatibility input where present, but it is not the canonical current architecture.

Prop visual modes remain `prop_` / `mode_` truth from Wave 2. When Frame names a prop but not its mode, package compilation mechanically dereferences authored upstream `evt_.prop_state`; it does not guess a mode.

## Real package input shapes

Package tests and production compilation use actual authored shapes:

- Wave-6 Frame/Panel records;
- Wave-7 nested Blocking/Atmosphere/SFX patches;
- canonical `state_` / `state_trigger_` plus `package.surface` resolution;
- exact Dialogue speaker/text;
- Video Agent clip plans;
- scoped duplicate ids across media branches.

Package prompts serialize only renderer-facing fields. Nested provenance such as `inherited_from` is not leaked into provider prompts.

## Fail-closed handoff

Every unusable Frame/Clip/Comic item remains inspectable but is `provider_ready: false`.

Video requires:

- valid authored clip structure;
- exact dialogue text;
- canonical speaker;
- complete canonical voice;
- exact consumed Frame bindings.

Malformed/unconsumed authored input becomes a `Gap`, including orphan states/panels, malformed dialogue, unresolved references, missing order, ambiguous surface, or extra extension prompts.

## Deterministic cast checkpoint

There is one compiler. It can be called by family:

```text
compile_packages(..., families={"cast"})
```

This yields cast base/age/state package availability before downstream picture/video execution. The final aggregate call uses the same implementation.

No semantic wave or second compiler exists for this checkpoint.

## Observable service artifact

`storyatom.package.handoff` writes the service-contract artifacts consumed by Morpheuse Wire. Scope values are validated before path construction and JSON is staged then atomically replaced.

The production Wave-8 `write_graph` entrypoint is read-only against the Store and routes through this mandatory handoff after optional graph/media views. Explicit Wave-8 `assemble` is the packaging operation that may mint package leaves; rendering a graph never does so. Handoff compiler/filesystem failure therefore propagates instead of silently disappearing inside an optional-media exception.

## Completion standard

This alignment is complete only while all are true:

1. source-established non-cast identity exists before Choreography/Chrono under one owner;
2. Cast completes before Body Roster;
3. scoped Presence mappings cannot overwrite or collide across media;
4. Movement does not consume raw Choreography;
5. scheduler/canon metadata agree;
6. package binding uses canonical current state/prop/event truth;
7. unresolved/ambiguous package dependencies fail closed and remain visible;
8. cast checkpoint and final manifest use one deterministic compiler;
9. production handoff failure is observable;
10. no deterministic layer gains semantic or creative authority.

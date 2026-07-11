# Canonical Rebuild Architecture

## Core Rule

Morpheus Wire is being rebuilt around direct graph nodes. The graph is not an enrichment scratchpad and prompt assembly is not allowed to construct legacy packet objects.

Required flow:

```text
Phase 1 grok-latest JSON construction blocks
-> deterministic compatibility projection
-> Phase 2 explicit floorplan + camera + entity placement authoring
-> parser and canonical graph nodes
-> content-addressed LocationConstruct + exact per-frame ActFrame
-> prompt nodes
-> Phase 4 reference pack + project cover art
-> frame/video generation
```

Disallowed flow:

```text
FrameNode
-> legacy adapter / packet / inferred wrapper
-> prompt assembly
```

## Canonical Phase 3 Node Set

The active graph shape is the schema described in the redesign document:

- `ProjectNode`
- `WorldContext`
- `VisualDirection`
- `CastNode`
- `CastStateVariant`
- `LocationNode`
- `SubLocationNode`
- `PropNode`
- `PropStateVariant`
- `BeatNode`
- `FrameNode`
- `CastPromptNode`
- `LocationPromptNode`
- `PropPromptNode`
- `BeatPromptNode`
- `FramePromptNode`
- `VideoPromptNode`

The graph also owns the canonical native spatial records
`SpatialArtifactRef`, `LocationConstructRef`, `ActFrameRef`, and
`SpatialWorldState`. `LocationNode` / `SubLocationNode` point to their construct;
each `FrameNode` points to its exact ActFrame and prompt grounding pack.

Anything outside this list is a deletion candidate unless it is runtime state, persistence infrastructure, or a narrow validator/helper around these nodes.

## Phase Boundary Rules

- Phase 2 contract/graph healers and schema auto-coercion are retired from the
  core path. A failed REP/checkpoint blocks instead of silently mutating output.
- Phase 3 owns deterministic parser, native construct/ActFrame compilation,
  prompt assembly, materialization, graph snapshot persistence, and no project
  cover or late graph-enrichment pass. Native compilation and persistence occur
  before prompt materialization; the postcondition blocks if any frame lacks
  validated grounding or native previs.
- Phase 4 owns reference generation, reference-pack reporting, quality gate,
  and project cover art.
- Phase 5 consumes FrameNode/FramePromptNode prompt data directly. It does not
  inject a previous rendered frame through a continuity ladder or lookback.
  `MORPHEUSWIRE_PRIOR_FRAME_REF` defaults to **0**; prior-frame texture is an
  experimental opt-in recorded in provenance, not product continuity.
- Scene construction defaults to **full**, the backend defaults to packaged
  **native3d**, and spatial references are required. There is no service or
  sibling-checkout dependency. Explicit `bypass` and `mock` selections are
  degraded/test-only modes and must be recorded as such. Location coverage
  products remain independent of exact ActFrame geometry. See
  `docs/Architecture/NATIVE_3D_ENGINE.md`.

## Frame Generation Contract

Phase 5 frame generation is driven by `FrameNode`, its validated native
`ActFrame`, and optional `FramePromptNode` reference media. The clean native POV
is the first composition reference; labeled review and top-plan plates are
never model references.

Image prompts use visual fields only:

- `shot_description`
- `lighting`
- `emotion`
- visible cast IDs and frame-visible placement fields
- visible prop IDs and frame-visible placement fields
- location ID and reference media

Image prompts must not use:

- `dialogue`
- `speaker_tag`
- `tone_delivery`
- `text_coordinate`
- `dialogue_environment`
- `sfx_description`
- `atmospheric_sound_description`
- audio or dialogue-derived performance wrappers

`shot_description` leads composition. Cast, prop, and location references supply visual truth; cast biography or appearance prose should not be copied into frame prompts when a media reference exists.

## Cast Identity And State Variants

`CastNode` is permanent cast identity only: species, face, head, eyes, hair,
skin, build, stature, body proportions, age, gender, source name, role, and
story summary. `CastIdentity.species` is authoritative for biology; non-human
tags must resolve to `WorldContext.species_records[]`.

Outfits and appearance states belong to `CastStateVariant`, not `CastNode`.
Every cast must have at least one state variant. If a character only appears in
one outfit, that outfit is still a `base` state variant with full
clothing/appearance details.

Frame rendering must resolve visible cast through
`FrameNode.cast_visible.active_age` plus `FrameNode.cast_visible.state` and the
matching `CastStateVariant` reference. Phase 4 generates a CastIdentity image
for each age first, then derives each CastStateVariant image from that age
identity. The identity image is not the frame-render reference image unless no
state image exists yet.

## Video Generation Contract

Phase 6 video generation is driven by `FrameNode` plus `VideoPromptNode`-compatible runtime state.

Video prompts may use:

- dialogue turns
- speaker and tone fields
- `dialogue_environment`
- `sfx_description`
- `atmospheric_sound_description`
- `rep_video_prompt`
- `shot_description`
- visual continuity fields
- visible cast/prop/location IDs

`VideoPromptNode` remains the complex prompt node because it bundles and reshapes frame data for video generation. Its behavior can be preserved while deleting surrounding legacy scaffolding.

## Deleted Concepts

These are not active architecture:

- `ShotPacket`
- `ShotAudioTurn`
- `ShotAudioBeat`
- `ShotNeighborBeat`
- `ShotMatchGroup`
- storyboard-grid generation structures
- separate shot-intent objects
- nested frame wrapper classes for lighting, atmosphere, environment, background, directing, composition, or cinematic tags
- separate dialogue graph nodes
- frame-prompt packet construction
- storyboard batches as generation drivers

When a caller needs data, query `FrameNode`, the relevant prompt node, or the canonical entity node directly.

## Current Frame Count Rule

The graph frame count is the count of `graph.frame_order` and `graph.frames`. Any UI, manifest, prompt assembly, or generation surface that only sees six frames is reading the wrong surface. Six-frame storyboard batches are not the source of truth.

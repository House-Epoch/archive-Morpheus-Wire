# Canonical Rebuild Architecture

> **Refactor target (2026-07):** See `docs/REFACTOR_INDEX.md` and `docs/stage1_graph_first_redesign.md` §4.6.  
> **Ontology end-state:** `Scene → Beat → Frame(camera)` with deterministic extract then LLM correct; MapCog spatial gates; `act_frame.json` for Phase 5.  
> **Live code may still be beat-as-scene (graph_schema_version 1)** until O1 migrator ships.

## Core Rule

Morpheus Wire is being rebuilt around direct graph nodes. The graph is not an enrichment scratchpad and prompt assembly is not allowed to construct legacy packet objects.

Required flow (target):

```text
Phase 0 onboard
-> Phase 1 deterministic extract + LLM correct -> Scene/Beat/Frame shells
-> Gate A (scene) MapCog draft / Gate B world pin / acts -> act_frame storage
-> Phase 2 contracts on beats (stager/FCW); frames = camera prompts
-> Phase 3 prompt nodes (no legacy packet invent)
-> Phase 4 reference pack + project cover art
-> Phase 5 load act_frame.json + refs -> stills
-> Phase 6–7 video / export
```

Legacy transitional flow (until claim path default):

```text
Phase 1 hermetic/manifest construction
-> projection/parser -> graph nodes
-> Phase 2+ as today
```

Disallowed flow:

```text
FrameNode
-> legacy adapter / packet / inferred wrapper
-> prompt assembly
```

## Canonical node set

### Live (v1)

- `ProjectNode`, `WorldContext`, `VisualDirection`
- `CastNode`, `CastStateVariant`, `LocationNode`, `SubLocationNode`, `PropNode`, `PropStateVariant`
- `BeatNode` (**currently scene-like**), `FrameNode` (mixed)
- Prompt nodes: Cast/Location/Prop/Beat/Frame/Video

### Target (v2 — O1)

- Same entities + `StorySpine`, `NarrativeThread`, tracking helpers
- **`SceneNode`** (promoted from v1 BeatNode role)
- **`BeatNode`** (atomic event; stager maps; dialogue home)
- **`FrameNode`** = **camera / gen instance only** + `act_frame` ref
- Prompt nodes unchanged in spirit; FramePrompt driven by act_frame + contract

Anything outside these lists is a deletion candidate unless it is runtime state, persistence infrastructure, or a narrow validator/helper around these nodes.

## Phase Boundary Rules

- Phase 2 contract/graph healers and schema auto-coercion are retired from the
  core path. A failed REP/checkpoint blocks instead of silently mutating output.
- Phase 3 owns deterministic parser, prompt assembly, materialization, graph
  snapshot persistence, and no project cover or late graph-enrichment pass.
- Phase 4 owns reference generation, reference-pack reporting, quality gate,
  and project cover art.
- Phase 5 consumes FrameNode/FramePromptNode prompt data directly. It does not
  inject a previous rendered frame through a continuity ladder or lookback.

## Frame Generation Contract

Phase 5 frame generation is driven by `FrameNode` plus optional `FramePromptNode` reference media.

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

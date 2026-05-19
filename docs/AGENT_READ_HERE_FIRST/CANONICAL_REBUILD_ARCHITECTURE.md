# Canonical Rebuild Architecture

## Core Rule

Morpheus Wire is being rebuilt around direct graph nodes. The graph is not an enrichment scratchpad and prompt assembly is not allowed to construct legacy packet objects.

Required flow:

```text
Phase 1/2 authored delimiter output
-> parser
-> canonical graph nodes
-> prompt nodes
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

Anything outside this list is a deletion candidate unless it is runtime state, persistence infrastructure, or a narrow validator/helper around these nodes.

## Frame Generation Contract

Phase 5 frame generation is driven by `FrameNode` plus optional `FramePromptNode` reference media.

Image prompts use visual fields only:

- `shot_description`
- `background_visual_description`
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

`CastNode` is permanent cast identity only: face, head, eyes, hair, skin,
build, stature, body proportions, age, gender, source name, role, and story
summary.

Outfits and appearance states belong to `CastStateVariant`, not `CastNode`.
Every cast must have at least one state variant. If a character only appears in
one outfit, that outfit is still a `base` state variant with full
clothing/appearance details.

Frame rendering must resolve visible cast through `FrameNode.cast_visible.state`
and the matching `CastStateVariant` reference. The cast base/identity composite
is an identity lock for generating state variants; it is not the frame-render
reference image.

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
- `StoryboardGrid`
- `ShotIntent`
- nested frame wrapper classes for lighting, atmosphere, environment, background, directing, composition, or cinematic tags
- `DialogueNode` as a separate graph node
- frame-prompt packet construction
- storyboard batches as generation drivers

When a caller needs data, query `FrameNode`, the relevant prompt node, or the canonical entity node directly.

## Current Frame Count Rule

The graph frame count is the count of `graph.frame_order` and `graph.frames`. Any UI, manifest, prompt assembly, or generation surface that only sees six frames is reading the wrong surface. Six-frame storyboard batches are not the source of truth.

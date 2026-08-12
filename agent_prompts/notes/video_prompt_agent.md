---
aliases: [video prompt agent, video_prompt_agent, wave 9]
tags: [type/agent, project/story-atom, plan/v1.5, wave/9, status/as-built]
created: 2026-08-10
updated: 2026-08-12
wave: 9
kind: render
namespace: none — patches video prompt plan fields on video_
model: grok-4.3
---
# video_prompt_agent — design note

> **The prompt itself:** [[prompts/video_prompt_agent|what this lens is actually sent]].

Wave **9**, model **grok-4.3**. After package media assemble. Scope-sensitive; one call per complete wave-4 container.

## Why the contract is per frame

Providers generate or extend one clip at a time. The former scene-level prompt gave every `video_` leaf the same total timeline, while the renderer consumed one frame and one provider duration. Dialogue could therefore outlive a two-second authored clip even though the prompt appeared complete.

Each `video_` leaf now owns:

| Field | Meaning |
|---|---|
| `video_prompt` | Initial image-to-video clip, local timestamps, ≤10s |
| `video_extension_prompts` | Ordered tail-frame continuation clips, each local and ≤10s |
| `video_prompt_plan` | Total duration, per-clip durations, source handoffs |

Whisper decides whether the next continuation is needed after it transcribes the canonical clip. The structured plan supplies the corresponding motion/acting prompt; it does not declare dialogue complete merely because an MP4 exists.

## Context contract

The call receives the complete container, all ordered picture nodes and edges, full `image_`/`video_`/`sound_` leaves, and resolved `mov_`, dialogue, cast, atmosphere, and location/state inputs. No image leaf is omitted for token savings. Neighbour frames ground continuity but remain different shots.

Movement/action output is load-bearing: description, performance, actors/objects, from/to, means, duration, and phases become clip-local `action_t` beats. Exact authored dialogue becomes clip-local `dialogue_t` beats. Dialogue/action beyond ten seconds moves to a new prompt rather than being clamped away.

## Mechanical vs LLM

| Path | When |
|---|---|
| `package.video_prompt.attach_container_video_prompts` | Every package export writes a deterministic baseline |
| This agent (grok-4.3) | Wave 9 may improve prompt language while preserving fields, timing, and grounding |

The response writer validates explicit primary-prompt coverage and never copies the longest response across the other leaves.

## Links

[[package_agent]] · [[Serving Pack Spec]] · [[Agent Roster v1.5]] · [[movement_action_agent]] · [[atmosphere_agent]] · [[sfx_agent]]

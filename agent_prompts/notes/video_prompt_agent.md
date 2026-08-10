---
aliases: [video prompt agent, video_prompt_agent, wave 9]
tags: [type/agent, project/story-atom, plan/v1.5, wave/9, status/as-built]
created: 2026-08-10
updated: 2026-08-10
wave: 9
kind: render
namespace: none — patches `video_prompt` fields on `video_`
model: grok-4.3
---
# video_prompt_agent — design note

> **The prompt itself:** [[prompts/video_prompt_agent|what this lens is actually sent]] — the role prompt verbatim, its scope overlays, its worked example, and which registries reach it in which segment. This note says why; that one says what.

Wave **9**, model **grok-4.3**. After package media assemble. Scope-sensitive; fan-out per wave-4 container.

## Why

Per-frame `video_` leaves are right for single-clip consumers. Generation that **stitches a scene** needs one brief with time stamps, clip lengths, dialogue ids, **continuous groups (≤ 10s)**, and transitions (place from→to, condition from→to). That brief is `video_prompt` on every `video_{frame}` under the container.

## Required inputs

| Input | Source |
|---|---|
| Scene container of frames | wave-4 container + `frame_`/`panel_` in delivery order; `image_` / `video_` leaves |
| Motion & actions | `mov_` from movement_action_agent (description, performance, phases, kind, actors…); frame `motion_phase`; beat `movements[]` / `source_events` join |
| Atmosphere | atmosphere_agent patches on frames → `light` / `weather` (also on `image_` / `video_` leaves) |
| Sound node details | `sound_{picture}` — ambience, perspective, effects, silence, voice_treatment, speakers, dialogue |

`load_bearing` includes `video_`, `media_`, `image_`, `sound_`, pictures, container, `mov_`, dialogue, `aes_`, `cast_`.

## Continuous groups

**Continuous = same camera shot** (`camera_shot=shot|angle|view`), not merely same location. Matching view + compatible shot size packs into `group=N`. Adding the next clip never exceeds `max_group_s=10.00`. Multiple events inside one take keep sub-stamps and `dlg=` ids. **Camera change = cut** (new group); place may shift inside a held shot (`transition=move`).

## Mechanical vs LLM

| Path | When |
|---|---|
| `package.video_prompt.attach_container_video_prompts` | Every `package` write_graph (baseline + groups + mov/atmosphere/sound) |
| This agent (grok-4.3) | Wave 9 — may replace baseline with clearer motion language, keep stamp grammar |

## Links

[[package_agent]] · [[Serving Pack Spec]] · [[Agent Roster v1.5]] · [[Wiki PDF]] · [[movement_action_agent]] · [[atmosphere_agent]] · [[sfx_agent]]

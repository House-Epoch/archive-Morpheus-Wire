---
name: morpheus-video
description: Direct, generate, inspect and link video clips from current Director Boards and story references.
---

# Video clips

Require a current rendered and linked Director Board for each cut block. Read the block, dialogue, shot timing, continuity end-state and linked plates; call `plan_clip` with explicit start condition, end condition, camera motion and performance. Keep the board as the first image input and preserve the returned ingredient order and route. A plan is not a rendered clip.

Use connected provider discovery and exact schemas; prepare a frozen request and obtain the creator's approval of that exact job through the confirmed browser-session flow before dispatch. Do not bypass provider gates or silently retry an ambiguous submission. After response ingestion and persistence, link the clip to the block, inspect it against the plan checks, and permit at most one targeted retake when it fails to follow the board. For requested edits to existing footage, use `plan_clip_edit` with a precise interval and preserve untargeted content and audio. Record continuity from the verified ending for the next clip.

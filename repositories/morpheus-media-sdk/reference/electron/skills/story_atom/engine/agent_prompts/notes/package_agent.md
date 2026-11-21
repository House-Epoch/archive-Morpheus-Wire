---
aliases: [package agent, package_agent, media assemble, wave 8]
tags: [type/agent, project/story-atom, plan/v1.5, wave/8, status/as-built]
created: 2026-08-10
updated: 2026-08-10
wave: 8
kind: render
namespace: media_ image_ sound_ video_ comic_page_
model: grok-4.3
---
# package_agent

> **The prompt itself:** [[prompts/package_agent|what this lens is actually sent]] — the role prompt verbatim, its scope overlays, its worked example, and which registries reach it in which segment. This note says why; that one says what.

Wave **8**, mechanical (never LLM-dispatched). Owns the media package tree minted by `package.media.assemble` after wave 7.

## Namespaces

| Prefix | Role |
|---|---|
| `media_` | hub per picture → image / sound / video cids |
| `image_` | gen-ready still prompt (composition → focus → staging first) |
| `sound_` | ambience, perspective, effects, silence, voice, dialogue, speakers |
| `video_` | per-frame motion leaf; waves 9–11 patch clip / acting / motion plans on the opening mailbox |
| `comic_page_` | one ready comic sheet: page-claimed dialogue delivered onto panel slots + draw `prompt` |

## Links

[[clip_planner_agent]] · [[Serving Pack Spec]] · code `storyatom/package/media.py`

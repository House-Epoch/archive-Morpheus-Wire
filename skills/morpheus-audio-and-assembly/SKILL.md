---
name: morpheus-audio-and-assembly
description: Prepare voiceover, master audio, clip audio and final assembly through the cloud production tools.
---

# Audio and assembly

For a creator-provided song, upload and persist it first, then call `set_master_audio` with the real asset id, duration and tempo so the track is linked as A1 and its bar-aligned blocks are saved. Use `set_clip_audio` only for explicit clip audio changes. For narration, use `plan_voiceover` with the approved script and voice choices; render only through a discovered provider tool, an exact approved job manifest and the normal provider execution flow. Link persisted narration as the VO track.

Before assembly, read project state and verify every required clip is current, linked and in cut order. Complete the assembly stage only after a real final video is ingested and persisted, with the asset id supplied as evidence. Never describe timing metadata, a provider receipt or a plan as a rendered mix.

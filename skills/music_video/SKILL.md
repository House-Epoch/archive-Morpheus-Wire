---
name: morpheus_music_video
description: Produce music videos synchronized to a master audio track (A1), mapping
  sequential time points to musical bars, phrases, and performance/narrative cuts.
permalink: luna-portal/repos/morpheus-media/skills/music-video/skill
---

# Music Video Production (`morpheus_music_video`)

Activate this skill when the creator is producing a music video, lyric/performance visual, or audio-driven montage (`output: "music_video"`). In a music video workspace, the master song (`A1`) is the temporal spine: Story Atom `time_points` remain pure sequential narrative/visual beats in the graph, while the workspace arrangement maps those beats onto musical bars, lyric phrases, and song sections.

## 1. Master Audio Track (`A1`) & Song Structure Intake
- Always establish the master audio track before planning boards or clips:
  - If the creator uploads or provides a song file, import it via `import_audio` (or `reserve_media_upload` -> `finalize_media_upload`) and bind it to the workspace with `set_master_audio` (`project_id`, `workspace_id`, `media_id`, `duration_sec`, `idempotency_key`).
  - Inspect the bound workspace audio state with `get_workspace_audio`.
- Create or update the Story Atom workspace (`story_atom_workspace` with `output: "music_video"` and chosen `aspect_ratio` such as `"16:9"`, `"9:16"`, or `"4:5"`).

## 2. Mapping Sequential Time Points to Musical Phrases
- Whether the story graph was built from lyrics/treatment (Lane B) or authored beat-by-beat with `story_atom_change` (Lane A), organize the workspace `arrangement` (`story_atom_workspace` `action: "arrangement"`) into musical section picks:
  - Assign section roles (`role: "intro"`, `"verse"`, `"pre_chorus"`, `"chorus"`, `"bridge"`, `"solo"`, `"outro"`) and optional `start_sec` / `duration_seconds` aligned to the song's phrasing.
  - When a pick does not specify a custom `start_sec`, Morpheus Wire slices the master song along the running order of the workspace so each board receives its exact audio window (`[Audio1]`).
- Distinguish **on-camera vocal performance** from **narrative/cinematic action** in the `time_point` `action` and `dialogue` fields:
  - When a `time_point`'s action states that a character sings, raps, or performs vocals on camera, Morpheus Wire activates singing lip-sync against the sliced master song window (`maintain_sample_audio: true`).
  - When characters are in a non-singing narrative beat while the song plays, Morpheus Wire applies the `NO_MOUTHING` rule so characters keep natural expressions without phantom mouthing to background lyrics.

## 3. Visual Style, Wardrobe States & Performance Locations
- Lock the `style_ref` image first (`generate_style_reference` -> `link_node_media` `role: "style_ref"`).
- Use `story_atom_states` (`cast_state`, `wardrobe`, `location_state`) to model distinct performance looks vs. story looks (e.g., neon stage outfit for chorus boards vs. street wardrobe for verse narrative boards) while preserving canonical facial identity (`cast_turnaround`).
- Run and review the `references` wave (`request_wave_approval` -> `review_results` -> `submit_review`).

## 4. Storyboards, Audio-Synced Clips & Final Cut Assembly
- Run the `storyboards` wave (`request_wave_approval` with `wave: "storyboards"`), review every frame for framing, lighting rhythm, and wardrobe state accuracy, and record board approval (`approve_storyboard`).
- Run the `output` wave (`wave: "output"`). Each Seedance clip is generated with its corresponding slice of the master song (`A1`) so camera motion, performance energy, and lip-sync lock to the real track.
- Use `set_clip_audio` to control whether individual clips keep ambient sound effects or mute cleanly under the master song, then run `start_assembly` and `read_assembly` (or `plan_timeline_edit` and `render_timeline_edit` for beat-matched cuts, crossfades, and title overlays) to produce the final music video MP4.
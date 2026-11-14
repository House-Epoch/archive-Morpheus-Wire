---
permalink: luna-portal/repos/morpheus-media/skills/morpheus-output-routing/skill
title: SKILL
type: note
---

# Intent-driven output routing

Activate during initial intent intake and whenever the creator changes the intended deliverable. The Story Atom graph remains the source of truth for story content; medium-specific outputs are derived projections, not authority over the story. Each output is a Story Atom WORKSPACE: its output (`film`, `trailer`, `social`, `comic`, `music_video`, `product_showcase`, or `custom`), its sequential `time_points` in their own running order, and its media style. Every wave, job and stale count in Morpheus Wire is scoped to one workspace (`workspace_id`).

Capture creator's desired medium (`film`, `trailer`, `social`, `comic`, `music_video`, `product_showcase`, `custom`, still images, boards), audience effect, duration or page/panel count, orientation/aspect (`9:16` portrait, `16:9` landscape, `1:1` square, `4:5`, `2:3`), target resolution, style, pacing and acceptance criteria. Do not substitute system defaults for an unanswered essential choice.

## Medium-Specific Routing & Specialist Skills
- **Film / Narrative Video (`film`, `social`)**: Select sequential `time_points` (pure narrative beats ordered and laned with zero duration in the graph), establish required references and states (`morpheus_generate_references`), generate storyboards (`morpheus_director_boards`, 1..6 cells per single-location board), review the frames, then render Seedance clips (`morpheus_video`, honoring per-pick/per-board `duration_seconds` from the workspace arrangement) and assemble (`morpheus_audio_and_assembly`).
- **Trailer (`trailer` -> load `morpheus_trailer_production`)**: Select high-impact boards before the `spoiler_line` across the trailer arc (`hook -> setup -> turn -> escalation -> button`), write a separate `narration_script` that ducks clip audio to 25%, and assemble.
- **Comic Book (`comic` -> load `morpheus_comic_production`)**: Group `1..6` sequential `time_points` per page on the `comic_page` route (Nano Banana 2.1 at `2:3`). Build the panel layout sheet (`compose_board_sheets` with `layout: "panels"`), render lettered comic pages, and export the final downloadable PDF or ZIP bundle with `export_comic_bundle`. No video clips or 16:9 storyboards required.
- **Product Showcase / Commercial (`product_showcase` -> load `morpheus_product_showcase`)**: Group `1..6` feature/callout beats (`intro`, `feature`, `callout`, `lifestyle`, `cta`) with explicit per-clip `duration_seconds` (`3s`, `5s`, `10s`), model hero product states via `prop` / `prop_grid`, optionally block 3D camera angles with `morpheus_spatial_staging`, and polish with `plan_timeline_edit` and `render_timeline_edit`.
- **Music Video (`music_video` -> load `morpheus_music_video`)**: Lock the master song (`set_master_audio`) first, map sequential `time_points` to musical phrases (`verse`, `chorus`, `bridge`, `solo`, `outro`), and cut on musical bars.
- **3D Spatial Blocking (any format -> load `morpheus_spatial_staging`)**: Use `custom_world` and `custom_scene` to build a 3D room/environment and capture camera-blocked `grounding_frame` snapshots for each `time_point`.

The same story graph can support multiple medium-specific output manifests. Changing output medium or aspect ratio creates a new workspace/output plan; it does not overwrite story canon or silently reframe existing approved assets. Present the selected route in nontechnical language and confirm meaningful missing decisions before generation.

## Output-plan contract and decision procedure
Read the current project brief and active story state first. A project may have multiple legitimate outputs, each with its own workspace arrangement. Record the selected medium, intended viewer experience, aspect ratio, target length, scene or page range, style/look, desired resolution and any platform requirements. Separate those delivery decisions from enduring story facts in the graph. If the creator says only "make this," ask a focused question about the requested artifact before any generation; if the context already clearly selects a trailer, comic, product showcase, or music video, carry the existing choice forward rather than interviewing again.

Handle aspect ratios explicitly: `9:16` portrait for vertical if requested, `16:9` landscape for conventional widescreen if requested, `1:1` square, `4:5`, or `2:3` for comics. Never stretch a source to fill a new ratio. Reframe only with focal-point-aware cropping when important subjects and action remain visible; otherwise plan a new composition and inspect the result.

Before authorizing work, present one concise production summary indicating output type, sequence/page coverage, format, reusable ingredients, proposed new renders, any known cost as information, and unresolved choices. The creator accepts the meaningful creative direction; a frozen wave then starts with Story Atom `story_atom_approval` approve, on your own call or the person's yes in words.

## Starting a wave

Starting a frozen wave (owner decision 2026-11-11): nothing waits on a price or a button press. Call Story Atom `story_atom_approval` action `approve` with the owned project_id, workspace_id and wave_id (delegated_in_chat optional) to start it; your own call, or the person's contextual yes in words, is enough. Present then confirm is optional: use it when you want the person's words on record (action `present`, show the items, then action `confirm` with the returned presentation_id, channel chat|voice and their verbatim words). A no or a stop from the person starts nothing and pauses that work. After an uncertain result use action `status`; never resubmit blindly. Every start returns the items and any known cost, which is information only.
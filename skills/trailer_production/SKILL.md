---
name: morpheus_trailer_production
description: Plan, arrange, and produce a non-linear trailer from the Story Atom graph
  (Hook, Setup, Turn, Escalation, Button) with spoiler protection and ducked V.O.
  narration.
permalink: luna-portal/repos/morpheus-media/skills/trailer-production/skill
---

# Trailer Production (`morpheus_trailer_production`)

Activate this skill when the creator wants to cut a theatrical trailer, teaser, or promo (`output: "trailer"`) from a Story Atom project. A trailer is a non-linear remix workspace over the shared story graph and shared media pool: it builds anticipation without spoiling the ending, reuses any reference sheets, frames, or clips already created for the film, and layers a dedicated narrator voiceover (`narration_script`) that automatically ducks clip audio during V.O. windows.

## 9-Step Trailer Production Procedure

### 1. Brief & Spoiler Line
- Read the project overview and macro structure via `story_atom_projects` (`action: "story_map"`) or call `plan_trailer` (`project_id`, `workspace_id`, `target_seconds`).
- Identify the core logline, primary protagonist(s), signature locations, and the **spoiler line** (`spoiler_line`, which defaults to the 75% mark of the story so the final act twist and resolution stay protected unless the creator explicitly overrides `allow_late_story: true`).

### 2. Shape & Trailer Arc
- Confirm the target runtime (e.g. `30s` teaser, `60s` standard trailer, `90s–120s` full trailer) and aspect ratio (`16:9` theatrical/YouTube or `9:16` vertical social teaser) on the trailer workspace (`story_atom_workspace`).
- Structure the arrangement across the five classic trailer phases:
  1. **Hook (`hook`)**: Arresting opening image or provocative question that establishes tone immediately.
  2. **Setup (`setup`)**: Introduce the protagonist, ordinary world, and core stakes.
  3. **Turn (`turn`)**: The inciting disruption or point of no return.
  4. **Escalation (`escalation`)**: Rising conflict, rhythm acceleration, and high-contrast visual confrontations.
  5. **Button (`button`)**: Final stinger moment or cliffhanger beat right before or after the title card.

### 3. Candidate Selection & Shared Pool Reuse
- Inspect `story_map.board_candidates` or the output of `plan_trailer` to select high-tension beats before the `spoiler_line`.
- Check `list_media` / `list_node_media` for existing approved frames and clips in the project's shared media pool. When a chosen board already has approved media in another workspace with matching boundaries, import it via `import_workspace_media` rather than making it again.

### 4. Contiguous Single-Location Board Units
- Trailer boards group 1 to 6 consecutive `time_points` in a single top-level location, sized to the beat, starting at a clean sentence/quote boundary and ending at a complete thought (`snap: true`). Time points have no fixed duration in the graph; each board pick carries its own `duration_seconds` (e.g., 4–8 boards in a 60s teaser at 8s–15s per board).
- If the creator explicitly designs a short stinger or custom beat pick, record the explicit `time_points` (`1..6` cells) and `duration_seconds` (`4s..30s`) on that pick in the workspace `arrangement`:
  - **Fast Hook / Stinger (`1–2` cells):** `4s–6s` (one arresting image or quick cause-and-effect impact).
  - **Kinetic Montage / Action Turn (`4` cells, minimal dialogue):** `8s–10s` (`2s–2.5s` per cell window so action stays punchy).
  - **Dramatic Dialogue / Reveal Beat (`3–4` cells with spoken hook):** `10s–16s` (sized to `Math.ceil(spoken_words / 2.8) + 2` so on-camera lines land cleanly).

### 5. Non-Linear Arrangement & Separate Narration Script
- Order the selected picks for maximum dramatic escalation—trailer order does not need to follow chronological scene order.
- Write a dedicated `narration_script` (`[{ board, text, start_sec }]`) where narrator voiceover bridges the non-linear cuts. Never repeat verbatim on-camera dialogue inside the narrator V.O. lines.

### 6. Present & Save Arrangement Before the Waves
- Present the complete trailer arrangement table (`board -> time_points -> trailer role -> story reason -> on-camera dialogue -> narrator V.O. line`) to the creator and save it with `story_atom_workspace` (`action: "arrangement"`) before freezing any wave.

### 7. Scoped References, Storyboards & Video Clips
- Request `request_wave_approval` for `references` (scoped only to cast, states, and locations appearing in the trailer's picked time points), review and keep them (`review_results` / `submit_review`).
- Request and review the `storyboards` wave, then call `approve_storyboard` for each kept board.
- Request and run the `output` wave (`clip` route on Seedance, 720p by default, plus `voiceover` jobs for the narrator script).

### 8. Ducked Voiceover & Timeline Assembly
- Link any master trailer music track with `set_master_audio` and narrator tracks with `link_node_media` (`role: "voiceover"`).
- Run `start_assembly` and poll `read_assembly`: Morpheus Wire places narrator V.O. on its own audio lane and automatically ducks clip audio to `25%` (`CLIP_DUCK_VOLUME = 0.25`) during each voiceover window. For custom title cards, stinger cuts, or crossfades, run `plan_timeline_edit` and `render_timeline_edit`.

### 9. Final Verification
- Inspect the assembled trailer MP4 delivery link, verify that every cut, ducked V.O. entrance, and on-camera hook lands cleanly, and present the finished trailer to the creator.
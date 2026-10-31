---
name: morpheus-director-boards
description: Generate the storyboards of a workspace - one board per four consecutive time points of one location, made in one 16:9 generation from the shot layout sheet, the reference sheets and the STYLE LINE sentence - review each frame, and act on the FRAME REVIEW decisions.
---

# Storyboards

A storyboard is four film frames (a 2×2 grid) for four consecutive time points of the workspace (one time point = one frame = 8
seconds). The person says "storyboard"; never say "director board" to them. Code composes the internal director board
(5040×2160) from the four frames for the video stage; the person only ever sees the four frames.

## Boards (deterministic, code)

- One board per four workspace time points, in the workspace's own running order.
- ONE LOCATION PER BOARD: when the four time points cross a location change, the board is split at the change, so a board
  may hold fewer than four time points. Sublocations do not split a board; they stay on their parent location's board.
- The cast sheet of a board holds only the cast appearing in that board's time points, at most nine, dropping the lowest
  billing first.

Story Atom lists each board that needs making in the workspace's `required_media` (slot `storyboard`). `plan_boards` (code,
free) groups the workspace's time points into boards by these rules; use it, never group by hand.

## Inputs, in order (04 media wiring)

1. The CELL GUIDE / grid input PNG (code-built 2×2, 2016×1134): each cell holds its number, that time point's graph details and its verbatim source text (last).
2. The location sheet (the perspective icon first, then sub-locations; the dollhouse top-down last, cut first when crowded).
3. The cast sheet (billing order; a state at the time point replaces its identity crops).
4. The prop sheet (each prop's cell at the time point).
5. The style reference sheet (the 6-cell project/workspace style reference sheet).
The inputs are, in order: 1 the cell guide (grid input PNG), 2 the location sheet, 3 the cast sheet, 4 the prop sheet, 5 the style reference sheet.
The STYLE LINE sentence is also included in the prompt.

**The service builds the prompt**: the STYLE LINE sentence, then the one-shot scene edit from the board's frames (each
frame's verbatim text and dialogue, one per cell, in order). Send `graph: {style_line}` and the frames in `dissect`; a
prompt sent with `route: "storyboard"` is refused (`preset_route_prompt`). One `nano_banana_2_1` generation at 16:9, resolution 4k, quality high, thinking high
(2016×1134), dissected by code into four frames (1008×567, cut inside the guide lines, upscaled to 1088×612). Reference sheets
are stitched from the TAGGED copies of the references.

## Run

1. `request_wave_approval` with `project_id`, `workspace_id` and `wave: "storyboards"`: one `storyboard` item per board. Show it as
   storyboard FRAMES: each item's `frames` (its time points) × `credits_per_frame`, never as boards; nothing is paid until the person approves the frozen wave (button or contextual chat/voice confirmation), or the agent approves it when the person delegated that in chat.
2. When `read_wave` says `approved`, build each board's inputs with `compose_board_sheets` (code, free): the board node,
   its time points' graph details from Story Atom (location, time of day, cast, props, action) and its verbatim source as `source`, each
   cast member's crops and states, the location's top-down, icon and sub-locations, each prop's cells and states, and
   the STYLE LINE (a sentence, carried in the prompt). It returns `provider_inputs` in the order above: `{media_id, role: "image_references"}` objects
   ready for the provider request. `generation_inputs` remains a media-id list for existing consumers.
3. Prepare each board with `prepare_provider_job` (`route: "storyboard"`, the `wave_id` and `item_key`, `inputs` =
   `provider_inputs`, association `role: "board"` on the board node with `workspace_id`) and `dissect`:
   `{kind: "storyboard", board: {node, time_points: [{time_point, verbatim, dialogue: [{speaker, line}]}], cast: [the sidebar
   crops in billing order], location_topdown}}`. Follow `morpheus_provider_execution`.
4. Collect each board until it is `ingested`. Code then cuts the four frames, links each to its own time point
   (snap-back) and composes the internal director board (linked to the board node, slot `director_board`). Review every frame against its time point's graph details before the
   person sees it (`morpheus_visual_review_and_refinement`); raise a flag with `raise_flag` for anything that contradicts
   the graph.
5. FRAME REVIEW shows the four frames (WebP) as they arrive. Per frame the person chooses:
   - **↻ regenerate**: fires when they press CONFIRM DECISIONS; that press is the approval. The frame's regenerate job
     (`route: "frame_regenerate"`, `inputs` = `provider_inputs` from `compose_board_sheets` with `layout: "single"` and that one time point) is
     approved by the press itself, which reaches Morpheus Wire through Story Atom. When the new frame is stored,
     `compose_director_board` repopulates the board from its current frames.
   - **✎ edit**: the FRAME EDIT conversation follows; the edit is a `frame_edit` job with the frame as image 1.
   - **keep**.
   The decisions are recorded with `frame_flag` (`time_point`, `value`: regenerate, edit or keep) and handed to Story
   Atom. You never approve a regenerate yourself.
6. When every frame is kept, the storyboard is approved and its output generation (video or comic pages) is queued. The internal
   director board is that output's first input; it is never shown, previewed or linked to the person. Redoing a whole scene reruns its grid.

## Never

- Never mix two locations on one board, and never put more than nine cast on a cast sheet.
- Never omit any of the five available reference sheets (1: cell guide / grid input PNG, 2: location sheet, 3: cast sheet, 4: prop sheet, 5: style reference sheet) or the STYLE LINE sentence.
- Never show the person the internal director board, a tagged copy or the layout sheet.
- Never treat a provider receipt as a frame: a frame is stored, linked and reviewed.


## Saved-wave approval options

The person approves a frozen saved wave by default, with the existing APPROVE button or by explicit contextual chat/voice yes/no through Story Atom `story_atom_approval`. Call action `present` with owned project_id/workspace_id/wave_id; show or speak its exact canonical estimate/question, then WAIT for the person’s actual current answer. Call action `confirm` with the exact returned presentation_id, channel chat|voice, verbatim person_quote, and in_reply_to_presented_estimate:true only for that response. A preview, provider connection, blanket permission, silence, unrelated or ambiguous yes never approves. A no declines that presentation and starts nothing; the wave is not cancelled. After explicit reconsideration, freeze a fresh wave and present it; do not erase a prior decision. First decision wins; after uncertainty use action `status` with the same presentation, never retry approval or provider submission blindly. Evidence is authenticated-caller, agent-attested person text, not independently authenticated speech or widget proof. Confirm only the frozen manifest; honor current person-requested scope and explicit pauses/stops. Widget approval remains available; single-job chat confirmation is unsupported—use a properly prepared saved wave where applicable. If the person told you in chat that you may approve on their behalf, you may call action `approve` with delegated_in_chat:true yourself for that frozen wave; nothing about the delegation is stored, and every approval returns the price and items. The person can withdraw this any time in chat; then go back to present and confirm.


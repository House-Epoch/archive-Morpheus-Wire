---
name: morpheus-director-boards
description: Generate the storyboards of a workspace - one board per four consecutive time points of one location, made in one 16:9 generation from the shot layout sheet, the reference sheets and the STYLE LINE sentence - review each frame, and act on the keep-or-redo decisions.
---

# Storyboards

A storyboard is 1 to 4 film frames (up to a 2×2 grid) for 1 to 4 consecutive time points of the workspace in a single top-level location (one time point = one sequential beat/cell, with zero fixed duration in the graph; the board's clip `duration_seconds` is set on its workspace arrangement pick).
The frame grid is the storyboard; show it to the person. Code composes the director board
(5040×2160) from the four kept frames for the video stage; it is the clip's first input and formats the clip's video prompt.
It is visible like any other media (`list_media`, previews, delivery): show the person both the four frames and the director board.

## When 3D worlds are on: one picture per time point

This is the way for every project with worlds on. The wave's items show it: route `board_frame`, one item per time point, instead of one `storyboard` grid.

1. **The place comes first.** Each place has one 3D world, built once and reused by every board there. The service's writer builds it by itself when a picture first needs it.
2. **The scene is staged.** The writer stages the board's moments in that world and checks one snapshot per moment. Each snapshot is linked to its time point (slot `grounding_frame`) with a legend of what is in that frame. People carry name tags; objects carry number tags.
3. **Each time point is painted alone.** One Nano Banana 2.1 edit at 1K, 16:9. Inputs, in order: image 1 the snapshot, then the cast, then the style reference, and the location last. Image 1 sets where everything is; the location sets only materials, architecture and light.
4. **The prompt is the preset.** No one writes a prompt per image: the service fills in the time of day and the frame's legend. Adding detail makes the picture hold its geometry less, not more.
5. **Review and the director board stay the same.** Each frame links to its own time point; keep or redo per frame (a redo is that one frame on `board_frame`). The director board is composed from the kept frames.

Regular runs need nothing from you: this happens in the background when the items are prepared. To stage a board yourself, use `custom_scene` before the wave (see **Custom scene** below).

### Custom scene

`custom_scene` lets an outside agent stage the board in the same loop the service's writer runs. Free to make.

1. Call it with a time point of the board. You get the instructions, the built place, the cast and the moments. It is refused when the board already has a fresh scene, or when its place has no world yet (build that first with `custom_world`).
2. Answer in `reply` with one jsx block holding the whole scene, and send the `session` you were given. You get one tagged snapshot per moment and what is in each. Every answer returns a new session: send the newest one.
3. Fix what would mislead the painter about who is where and what the camera sees, then answer DONE. The snapshots become the board's guide frames, and the wave then paints from them.

A session lapses an hour after its last turn. No lock is held: if another writer finishes first, yours is refused and nothing is overwritten.

To change a finished scene, call it with `edit: true`. You get the stored scene and its snapshots. Send the whole changed scene, then DONE: it replaces the old one, and the frames and clips on its time points go stale, so a `rebuild` wave remakes them (that wave is paid and approved as usual). DONE with no change stores nothing. If the scene changed while you worked, yours is refused: start again from the new version. Editing a world also makes the scenes staged in it out of date: they are staged again when next needed.

## Without worlds: the 4-cell grid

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
5. The style reference (the workspace's ONE style reference picture).
The STYLE LINE sentence is also included in the prompt.

**The service builds the prompt**: the STYLE LINE sentence, then the one-shot scene edit from the board's frames (each
frame's verbatim text and dialogue, one per cell, in order). Send `graph: {style_line}` and the frames in `dissect`; a
prompt sent with `route: "storyboard"` is refused (`preset_route_prompt`). One `nano_banana_2_1` generation at 16:9, resolution 2k, thinking high
(2016×1134 source size), dissected by code into four frames (1008×567, cut inside the guide lines, upscaled to 1088×612). Reference sheets
are stitched from the TAGGED copies of the references.

## Run

1. `request_wave_approval` with `project_id`, `workspace_id` and `wave: "storyboards"`: one `storyboard` item per board. Show it as
   storyboard FRAMES: each item's `frames` (its time points) × `credits_per_frame`, never as boards; nothing is paid until the person approves the frozen wave (in chat: Story Atom `story_atom_approval` present, then confirm), or the agent approves it when the person delegated that in chat.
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
   (snap-back) and composes the director board (linked to the board node, slot `director_board`). Review every frame against its time point's graph details before the
   person sees it (`morpheus_visual_review_and_refinement`); raise a flag with `raise_flag` for anything that contradicts
   the graph.
5. Review in chat. `review_results` lists the four frames inline as they arrive. Per frame the person chooses to keep it or to redo it
   with a reason; `submit_review` records the decision for each frame, and `frame_flag` (`time_point`, `value`: regenerate, edit or keep)
   hands it to Story Atom. A redo is a new storyboard attempt for that board, or a single-frame regenerate (`frame_regenerate`) or edit (`frame_edit`) when that route is active (not in `routes_not_ready`).
   If a route is in `routes_not_ready`, its slots appear in `unrouted` with reason `route_not_ready`, so offer a single-frame regenerate or
   edit only when the route is ready. Spending is approved like any wave (`story_atom_approval`).
6. When every frame is kept, call `approve_storyboard`: it records the approval only (it spends nothing), the director board is composed from the kept frames
   and formats the clip's video prompt, and the output generation (video or comic pages) can start. A clip waits, by design, for kept frames and an approved storyboard.
   The director board is that output's first input and is visible to the person. Redoing a whole scene reruns its grid.

## Never

- Never mix two locations on one board, and never put more than nine cast on a cast sheet.
- Never omit any of the five available reference sheets (1: cell guide / grid input PNG, 2: location sheet, 3: cast sheet, 4: prop sheet, 5: style reference sheet) or the STYLE LINE sentence.
- Never send a tagged copy as the result: generation gets the tagged copy, the person sees the clean copy. Sheets and director boards are visible, not private.
- Never treat a provider receipt as a frame: a frame is stored, linked and reviewed.
- Never write a per-image prompt for `board_frame`, and never put a grid back on a project with worlds on.


## Saved-wave approval options

The person approves a frozen saved wave by explicit contextual chat/voice yes/no through Story Atom `story_atom_approval`. Call action `present` with owned project_id/workspace_id/wave_id; show or speak its exact canonical estimate/question, then WAIT for the person’s actual current answer. Call action `confirm` with the exact returned presentation_id, channel chat|voice, verbatim person_quote, and in_reply_to_presented_estimate:true only for that response. A preview, provider connection, blanket permission, silence, unrelated or ambiguous yes never approves. A no declines that presentation and starts nothing; the wave is not cancelled. After explicit reconsideration, freeze a fresh wave and present it; do not erase a prior decision. First decision wins; after uncertainty use action `status` with the same presentation, never retry approval or provider submission blindly. Evidence is authenticated-caller, agent-attested person text, not independently authenticated speech. Confirm only the frozen manifest; honor current person-requested scope and explicit pauses/stops. Single-job chat confirmation is unsupported; use a properly prepared saved wave where applicable. If the person told you in chat that you may approve on their behalf, you may call action `approve` with delegated_in_chat:true yourself for that frozen wave; nothing about the delegation is stored, and every approval returns the price and items. The person can withdraw this any time in chat; then go back to present and confirm.


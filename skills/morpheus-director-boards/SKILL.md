---
name: morpheus-director-boards
description: Make the storyboards of a workspace - a board of 1 to 6 consecutive time
  points of one location, its frames generated one at a time with each frame carrying
  the kept frame before it - review each frame, act on the keep-or-redo decisions,
  and compose the director board.
permalink: luna-portal/repos/morpheus-media/skills/morpheus-director-boards/skill
---

# Storyboards

A board is the unit a clip is made from: 1 to 6 consecutive time points of the workspace in a single top-level location (one time point = one sequential beat and one frame, with zero fixed duration in the graph; the board's clip `duration_seconds` is set on its workspace arrangement pick).
Its storyboard is its frames, one 16:9 picture per time point, generated one at a time. Show the frames to the person. Code composes the director board
(5040×2160) from the kept frames for the video stage; it is the clip's first input and formats the clip's video prompt.
It is visible like any other media (`list_media`, previews, delivery): show the person both the frames and the director board.

## Boards (deterministic, code)

- A board holds 1 to 6 time points, in the workspace's own running order. `plan_boards` (code, free) groups the time points
  (frames_per_board, default 4); use it or the workspace arrangement, never group by hand. A trailer pick is a board of its own size.
- ONE LOCATION PER BOARD: when the time points cross a location change, the board is split at the change, so a board
  may hold fewer. Sublocations do not split a board; they stay on their parent location's board.
- A frame's cast references hold only the cast that frame shows (its frame manifest), in billing order; the rest ride in one stitched cast sheet.

Story Atom lists each board that needs making in the workspace's `required_media`.

## One frame at a time

The `storyboards` wave holds one `board_frame` item per time point (never one item per board). Each frame is prepared on its own
with `prepare_wave_item` and generated on Nano Banana 2.1 (1K, 16:9, thinking high):

1. **Inputs, at most 14 pictures.** The frame's staged render and its outline when the board was staged in a 3D world
   (image 1 sets where everything is), the style reference, the location sheet, the board's set picture (frame 1, once it is stored),
   the kept previous frame, then one reference per person the frame shows (their state at the time point, else their identity), then
   the props it shows. A frame without a staged render is made from its references and its staging text; a missing render is a missing
   reference, not a refusal.
2. **Continuity.** Frame N+1 is prepared only after frame N is KEPT (`submit_review`), and carries it as its continuity reference;
   preparing it earlier is refused with `previous_frame_not_kept` (nothing is used). Starting the wave prepares frame 1 of each board;
   the result's `preparation.next` says the loop. A person with no cast sheet yet goes in through their linked picture (role reference).
3. **The service builds the prompt** (the preset). No one writes a prompt per frame: the service fills the frame's time of day, staging and legend.
   `prompt_append` adds a note; `prompt_override` replaces it (with a warning). The final prompt is returned before the job runs.

### When 3D worlds are on

1. **The place comes first.** Each place has one 3D world, built once and reused by every board there. The service's writer builds it by itself when a picture first needs it.
2. **The scene is staged.** The writer stages the board's moments in that world and checks one snapshot per moment. Each snapshot is linked to its time point (slot `grounding_frame`) with a legend of what is in that frame. People carry name tags; objects carry number tags.
3. **Each time point is painted alone** over its snapshot, as above. Image 1 sets where everything is; the location sets only materials, architecture and light.

Regular runs need nothing from you: this happens in the background when the items are prepared. To stage a board yourself, use `custom_scene` before the wave (see **Custom scene** below).

### Custom scene

`custom_scene` lets an outside agent stage the board in the same loop the service's writer runs. Free to make.

1. Call it with a time point of the board. You get the instructions, the built place, the cast and the moments. It is refused when the board already has a fresh scene, or when its place has no world yet (build that first with `custom_world`).
2. Answer in `reply` with one jsx block holding the whole scene, and send the `session` you were given. You get one tagged snapshot per moment and what is in each. Every answer returns a new session: send the newest one.
3. Fix what would mislead the painter about who is where and what the camera sees, then answer DONE. The snapshots become the board's guide frames, and the wave then paints from them.

A session lapses an hour after its last turn. No lock is held: if another writer finishes first, yours is refused and nothing is overwritten.

To change a finished scene, call it with `edit: true`. You get the stored scene and its snapshots. Send the whole changed scene, then DONE: it replaces the old one, and the frames and clips on its time points go stale, so a `rebuild` wave remakes them (started like any wave). DONE with no change stores nothing. If the scene changed while you worked, yours is refused: start again from the new version. Editing a world also makes the scenes staged in it out of date: they are staged again when next needed.

## Run

1. `request_wave_approval` with `project_id`, `workspace_id` and `wave: "storyboards"`: one `board_frame` item per time point. Show it as
   storyboard FRAMES, grouped by board. Start it with Story Atom `story_atom_approval` action `approve` (your own call or the person's yes in words).
2. Starting the wave prepares frame 1 of each board. Prepare each later frame with `prepare_wave_item` (`wave_id`, the item key, an
   idempotency key; `provider` only when the person named one) once the frame before it is kept. Follow `morpheus_provider_execution`.
3. Collect each frame until it is `ingested`. It is stored whole and linked to its own time point (slot `storyboard_frame`, snap-back).
   Review every frame against its time point's graph details before the person sees it (`morpheus_visual_review_and_refinement`); put a flag
   in the Story Atom flag bucket (`story_atom_flags`) for anything that contradicts the graph.
4. Review in chat. `review_results` lists the frames inline as they arrive. Per frame the person chooses to keep it or to redo it
   with a reason; `submit_review` records the decision for each frame (Story Atom `story_atom_frame_review` holds the same decisions).
   A redo is that one frame on `board_frame`, or a single-frame regenerate (`frame_regenerate`) or edit (`frame_edit`) when that route is
   active (not in `routes_not_ready`); its slots appear in `unrouted` with reason `route_not_ready` otherwise. A redo wave starts like any wave.
   Then prepare frame N+1 (`prepare_wave_item`, same wave): it carries the kept frame. Repeat to the last frame of the board.
5. When every frame of a board is kept, call `approve_storyboard`: it records the approval only (it spends nothing), the director board is composed from the kept frames
   (`compose_director_board`, 1 to 6 frames) and formats the clip's video prompt, and the output generation (video or comic pages) can start. A clip waits, by design, for kept frames and an approved storyboard.
   The director board is that output's first input and is visible to the person.

## Never

- Never mix two locations on one board, and never put more than 6 frames on a board.
- Never write a per-image prompt for `board_frame`; steer with `prompt_append` when the person asks for a change.
- Never send a tagged copy as the result: generation gets the tagged copy, the person sees the clean copy. Sheets and director boards are visible, not private.
- Never treat a provider receipt as a frame: a frame is stored, linked and reviewed.


## Starting a wave

Starting a frozen wave (owner decision 2026-11-11): nothing waits on a price or a button press. Call Story Atom `story_atom_approval` action `approve` with the owned project_id, workspace_id and wave_id (delegated_in_chat optional) to start it; your own call, or the person's contextual yes in words, is enough. Present then confirm is optional: use it when you want the person's words on record (action `present`, show the items, then action `confirm` with the returned presentation_id, channel chat|voice and their verbatim words). A no or a stop from the person starts nothing and pauses that work. After an uncertain result use action `status`; never resubmit blindly. Every start returns the items and any known cost, which is information only.
---
name: build-storyboard
description: Prepares the storyboard frames for up to four consecutive time points (one frame each, 8 seconds each, a clip of at most 30 seconds (the last time point is trimmed to 6 s)). The person reviews the frames and approves the storyboard before any image, video or final output is made. The composed board is internal and never shown.
type: skill
status: built
tags: [studio, media, storyboard, frames, internal-board, locked]
relatedTo: [make-references, generate-cast-references, generate-location-references, suggest-states]
---

# build-storyboard

## What it does
Turns up to four consecutive time points into storyboard frames: one frame per time point, 8 seconds each. The frames are made in one Nano Banana 2.1 edit of a 2x2 storyboard template, then cut and checked. The person reviews each frame; a rejected frame is re-edited alone, in one batch; an approved storyboard goes on to image, video and final output. The composed director board is an internal input to video and is never shown, previewed, linked, downloaded or named to the person. The entry maps the chosen time points onto the chat `wave` tool, wave `storyboards`, as an approval request, whose card shows the price. The review of the frames is `reviewStoryboard` (descriptor `REVIEW_STORYBOARD`), which calls the chat tool `review`: `results` reads the frames as one list, `submit` keeps or redoes each frame. The storyboard is approved with `approve_storyboard` once every frame of its board is kept: the last `submit` that keeps all frames records the approval on the server (the result carries `storyboard_approved`), and only then can that board's clips start. Clips waiting for kept frames and an approved storyboard is by design.

## When to use it
- The reference pictures the scenes need are done (`make-references`, or the cast and location skills).
- The person asks for the storyboard of a scene, up to four time points at a time.
- Not for a single picture, not for references (`make-references`), and not for the final video itself.

## Inputs
Entry `buildStoryboard({ ctx, project_id, time_points })` in `index.mjs`, descriptor `BUILD_STORYBOARD`:
- `project_id`: string, `^project_[a-z0-9_]{1,160}$`. Required.
- `time_points`: array of time point ids (`time_point_` followed by letters, digits or underscores), 1 to 4, unique, in story order. Required.
- The project shape (aspect ratio) is the project's (16:9 boards); single frames and video follow the project shape.

## Outputs
- The wave card for `storyboards` with `approve`: the frames (`items`), `estimate_credits`, `state`. The person approves the frames, not a board.
- After approval, each frame is stored unmarked and linked to its time point with role `frame`. The composed board is kept inside the service and is not returned by any tool.

## How to run it
```
buildStoryboard({ ctx, project_id: 'project_julie', time_points: ['time_point_0001', 'time_point_0002'] })                // approval card
```
The entry calls the chat tool `wave` with `{ action: 'request_approval', wave: 'storyboards', include: ['time_point_0001:', ...] }`. The item key format for storyboard frames (`<time point>:`) is INFERRED from the reference items; confirm it on the first live card.

## What runs inside
Routes per MEDIA_LOCKED §7 and §8.
1. **Input.** The form (time points, the action of each, the people in them, place and time of day) is filled from the graph. The program builds the input: the 2x2 template at 2016x1134 (four cells of 1008x567, 16:9), the tagged reference pictures, a style sentence and the preset edit prompt.
2. **Approval.** The person sees the frames and the price (frames x price), never a board.
3. **One-shot edit, Nano Banana 2.1.** The four frames are painted in one edit of the template (one scene per cell, in order).
4. **Dissect.** Cut each 1008x567 cell, then upscale it to 1088x612. Each frame is checked: valid file, right ratio, not blank; one retry, then flagged.
5. **Storyboard review.** The person reviews each frame. A rejected frame is re-edited alone in one batch (Nano Banana 2.1).
6. **Internal composition.** The approved frames are composed (the 1088x612 frames) into the internal director board (5040x2160). That composition is the first video input. A clip takes its inputs in this order: director board, location sheet, cast sheet, prop sheet, style reference sheet, the grounding video (only when there is one), then the song slice for a music video. The board is not delivered.
7. **Next.** An approved storyboard goes on to image, video and final output generation.

## Rules it keeps
- The director board is internal only: never shown, previewed, linked, downloadable or returned by UI, API or MCP tool. The chat tools refuse it (`board_internal`), and the chat never names it.
- The person sees storyboard frames only; the approval card shows frames x price.
- At most four frames per storyboard. One time point is one frame; one frame is 8 seconds, so the four frames cover 32 s of story, but a clip is at most 30 seconds (the video limit; the last time point is trimmed to 6 s). A board is never split for this.
- Nothing is made before approval. A rejected frame is redone alone.
- Stored frames carry no tags.

## Errors and what they mean
- `invalid_request`: the entry refused the input before any call: more than four time points, none, a repeat, an id that does not start `time_point_`, or an extra field (for example a `board` flag).
- `project_id_required: open a project or pass project_id`: no project given and none open.
- `invalid_arguments`: the chat tool refused its arguments.
- `board_internal`: a board or a working sheet was asked for directly. The chat does not ask for one; if it is returned, tell the person there is nothing to show yet and show the frames instead.
- `nothing_to_make` (a wave state): the frames already exist.
- `pending_approval`, `approved`, `expired`, `cancelled`: wave states; an expired card is asked for again.
- Morpheus Wire job codes after approval: `route_mismatch`, `preset_route_prompt`, `auto_check_failed` (after one retry; flagged), `needs_check` (over 15 minutes at the provider; never resubmitted), `input_node_required` / `input_node_not_linked`.
- Known gap: `storyboard_not_approved` appears in the locked spec as a refusal for an unapproved storyboard; no code raises it yet. Until it does, the approval gate is the wave's own approval (`request_approval`).

## Proof
pending live proof. No run exists yet. The proof is one scene of up to four time points: frames on the chat card, one rejected frame redone alone, the approved storyboard, and the internal board checked not to appear in any output.

## Conversation-driven operation
For the chat agent. The person hears about frames, never about boards, layouts or models.

**Triggers**
- "Storyboard the bar scene", "Show me the frames for scenes 3 and 4" (up to four time points at a time).
- "Redo frame 2" (after the frames are shown): re-edit that frame alone.
- Not this skill: the references the frames use (make-references), a single picture, or the final video.

**The call**
- Send the approval request: `buildStoryboard({ project_id, time_points })` through the chat `wave` tool. The card shows the frames and the price. The time point ids come from `graph_window`. If the scene has more than four time points, split it into parts of four and say so.
- The frames card then shows on the chat for the person's Approve.

**What to tell the user**
- Request: "The storyboard for the bar scene is four frames, about <estimate_credits> credits. The card is ready for your approval."
- After request: "Approve the frames card to start. Nothing is made until you do."
- Done: "The storyboard frames are ready. Look them over, and tell me which frame to redo."
- Review: read the frames with `reviewStoryboard` `results` and tell the person the list and the total. Record keep or redo per frame with `submit`; only rejected frames are redone, as one wave they approve. When every frame of a board is kept, the storyboard is approved (`approve_storyboard`; the `submit` result shows `storyboard_approved`) and that board's clips can start. While any frame is redone or still unreviewed, the clips wait for kept frames and an approved storyboard; that is by design, not a fault. Never say a frame is kept, redone or approved before the review call returns ok.
- Stopped: "One frame did not pass its checks. I've flagged it for a look."
- Never say "board", "director board", "composition" or "internal".

**Background work stays silent.** The template, the cutting, the checks, the internal composition and the provider's progress are never narrated.

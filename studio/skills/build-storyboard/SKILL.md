---
name: build-storyboard
description: Prepares the storyboard frames for up to six consecutive time points (one frame each, 5 seconds each, a clip of at most 30 seconds). The person reviews the frames and approves the storyboard before any image, video or final output is made. The composed board is internal and never shown.
type: skill
status: built
tags: [studio, media, storyboard, frames, internal-board, locked]
relatedTo: [make-references, generate-cast-references, generate-location-references, suggest-states]
---

# build-storyboard

## What it does
Turns up to six consecutive time points into storyboard frames: one frame per time point, 5 seconds each. The frames are made in one Nano Banana 2.1 edit of a 3x2 storyboard template, then cut and checked. The person reviews each frame; a rejected frame is re-edited alone, in one batch; an approved storyboard goes on to image, video and final output. The composed director board is an internal input to video and is never shown, previewed, linked, downloaded or named to the person. The entry maps the chosen time points onto the chat `wave` tool, wave `storyboards`, as an estimate or an approval request. The review of the frames is `reviewStoryboard` (descriptor `REVIEW_STORYBOARD`), which calls the chat tool `review`: `results` reads the frames as one list, `submit` keeps or redoes each frame, and `approve_storyboard` approves the storyboard once every frame is kept. Its arguments are `workspace_id` and `storyboard` (the storyboard node).

## When to use it
- The reference pictures the scenes need are done (`make-references`, or the cast and location skills).
- The person asks for the storyboard of a scene, up to six time points at a time.
- Not for a single picture (generate_image in the chat), not for references (`make-references`), and not for the final video itself.

## Inputs
Entry `buildStoryboard({ ctx, project_id, time_points, step })` in `index.mjs`, descriptor `BUILD_STORYBOARD`:
- `project_id`: string, `^project_[a-z0-9_]{1,160}$`. Required.
- `time_points`: array of time point ids (`time_point_` followed by letters, digits or underscores), 1 to 6, unique, in story order. Required.
- `step`: `estimate` (default) or `request`.
- The project shape (aspect ratio) is the project's (16:9 boards); single frames and video follow the project shape.

## Outputs
- `estimate`: the wave card for `storyboards`: the frames (`items`), `estimate_credits`, `state`. Writes nothing.
- `request`: the same card with `approve`. The person approves the frames, not a board.
- After approval, each frame is stored unmarked and linked to its time point with role `frame`. The composed board is kept inside the service and is not returned by any tool.

## How to run it
```
buildStoryboard({ ctx, project_id: 'project_julie', time_points: ['time_point_0001', 'time_point_0002'] })                // estimate
buildStoryboard({ ctx, project_id: 'project_julie', time_points: ['time_point_0001', 'time_point_0002'], step: 'request' }) // approval card
```
The entry calls the chat tool `wave` with `{ action: 'estimate' | 'request_approval', wave: 'storyboards', include: ['time_point_0001:', ...] }`. The item key format for storyboard frames (`<time point>:`) is INFERRED from the reference items; confirm it on the first live estimate.

## What runs inside
Routes per MEDIA_LOCKED §7 and §8.
1. **Input.** The form (time points, the action of each, the people in them, place and time of day) is filled from the graph. The program builds the input: the 3x2 template at 3024x1296 (six cells of 1008x648), the tagged reference pictures, a style sentence and the preset edit prompt.
2. **Approval.** The person sees the frames and the price (frames x price), never a board.
3. **One-shot edit, Nano Banana 2.1.** The six frames are painted in one edit of the template (one scene per cell, in order).
4. **Dissect.** Trim 40 and 41 px from the cell edges, giving 1008x567, then scale to 1088x612. Each frame is checked: valid file, right ratio, not blank; one retry, then flagged.
5. **Storyboard review.** The person reviews each frame. A rejected frame is re-edited alone in one batch (Nano Banana 2.1).
6. **Internal composition.** The approved frames are composed into the internal director board (5040x2160). That composition is the video input. It is not delivered.
7. **Next.** An approved storyboard goes on to image, video and final output generation.

## Rules it keeps
- The director board is internal only: never shown, previewed, linked, downloadable or returned by UI, API or MCP tool. The chat tools refuse it (`board_internal`), and the chat never names it.
- The person sees storyboard frames only; the approval card shows frames x price.
- At most six frames per storyboard. One time point is one frame; one frame is 5 seconds.
- Nothing is made before approval. A rejected frame is redone alone.
- Stored frames carry no tags.

## Errors and what they mean
- `invalid_request`: the entry refused the input before any call: more than six time points, none, a repeat, an id that does not start `time_point_`, or an extra field (for example a `board` flag).
- `project_id_required: open a project or pass project_id`: no project given and none open.
- `invalid_arguments`: the chat tool refused its arguments.
- `board_internal`: a board or a working sheet was asked for directly. The chat does not ask for one; if it is returned, tell the person there is nothing to show yet and show the frames instead.
- `nothing_to_make` (a wave state): the frames already exist.
- `pending_approval`, `approved`, `expired`, `cancelled`: wave states; an expired card is asked for again.
- Morpheus Wire job codes after approval: `route_mismatch`, `preset_route_prompt`, `auto_check_failed` (after one retry; flagged), `needs_check` (over 15 minutes at the provider; never resubmitted), `input_node_required` / `input_node_not_linked`.
- Known gap: `storyboard_not_approved` appears in the locked spec as a refusal for an unapproved storyboard; no code raises it yet. Until it does, the approval gate is the wave's own approval (`request_approval`).

## Proof
pending live proof. No run exists yet. The proof is one scene of up to six time points: frames on the chat card, one rejected frame redone alone, the approved storyboard, and the internal board checked not to appear in any output.

## Conversation-driven operation
For the chat agent. The person hears about frames, never about boards, layouts or models.

**Triggers**
- "Storyboard the bar scene", "Show me the frames for scenes 3 and 4" (up to six time points at a time).
- "Redo frame 2" (after the frames are shown): re-edit that frame alone.
- Not this skill: the references the frames use (make-references), a single picture, or the final video.

**The call**
- Estimate first: `buildStoryboard({ project_id, time_points, step: 'estimate' })` through the chat `wave` tool. The time point ids come from `graph_window`. If the scene has more than six time points, split it into parts of six and say so.
- When the person agrees: the same call with `step: 'request'`. The frames card then shows on the chat.

**What to tell the user**
- Estimate: "The storyboard for the bar scene is six frames, about <estimate_credits> credits. Want me to send the frames for your approval?"
- After request: "Approve the frames card to start. Nothing is made until you do."
- Done: "The storyboard frames are ready. Look them over, and tell me which frame to redo."
- Review: read the frames with `reviewStoryboard` `results` and tell the person the list and the total. Record keep or redo per frame with `submit`; only rejected frames are redone, as one wave they approve. When every frame is kept and the person asks, `approve_storyboard` records the approval; video and final output come only after that. Never say a frame is kept, redone or approved before the review call returns ok.
- Stopped: "One frame did not pass its checks. I've flagged it for a look."
- Never say "board", "director board", "composition" or "internal".

**Background work stays silent.** The template, the cutting, the checks, the internal composition and the provider's progress are never narrated.

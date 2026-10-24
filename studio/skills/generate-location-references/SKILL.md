---
name: generate-location-references
description: Makes the reference pictures of chosen locations, a top-down dollhouse (16:9), a perspective icon (1:1) and a final top-down (16:9), each built from the location and everything it contains. Estimate first; the person approves before anything is made.
type: skill
status: built
tags: [studio, media, references, location, dollhouse, locked]
relatedTo: [make-references, generate-cast-references, generate-prop-references, build-storyboard]
---

# generate-location-references

## What it does
Makes the three reference pictures of each chosen location: a top-down dollhouse draft (step 1), a perspective view at eye level that becomes the location's icon (step 2), and a final top-down (step 3). Every step is built from the location's own story slice: its description, sub-locations, props, fixtures and layout. People are stripped from the slice. The entry maps the chosen locations onto the chat `wave` tool, wave `references`, as an estimate or an approval request.

## When to use it
- The graph has locations and the person wants their pictures, alone or inside `make-references`.
- Before `build-storyboard`, which uses location pictures as references.
- Not for cast or props, and not for a time-of-day change (time of day is not a state; the top-down is not regenerated for lighting).

## Inputs
Entry `generateLocationReferences({ ctx, project_id, locations, step })` in `index.mjs`, descriptor `LOCATION_REFERENCES`:
- `project_id`: string, `^project_[a-z0-9_]{1,160}$`. Required.
- `locations`: array of location node ids, 1 to 50, unique. Required. A sub-location id is allowed.
- `step`: `estimate` (default) or `request`.
- The style line and the slice are read from the project and the graph by Morpheus Wire. The `[LIGHTING]` value is not specified in MEDIA_LOCKED (open item: where it comes from).

## Outputs
- `estimate`: the wave card (`wave: "references"`, `state`, `estimate_credits`, `items`). Writes nothing.
- `request`: the same card with `approve`. Nothing is generated before the person presses Approve.
- After approval, each output is stored unmarked and linked to its location with a role: `topdown_draft` (step 1), `icon` (step 2), `topdown` (step 3), each pinned to the parent where it is a sub-location.
- Sub-locations: no top-down of their own. They get their own step 2 perspective (input: the parent's step 1 and the sub-location slice) and are listed in the parent's contents.

## How to run it
```
generateLocationReferences({ ctx, project_id: 'project_julie', locations: ['house'] })                  // estimate
generateLocationReferences({ ctx, project_id: 'project_julie', locations: ['house'], step: 'request' }) // approval card
```
The entry calls the chat tool `wave` with `{ action: 'estimate' | 'request_approval', wave: 'references', include: ['house:'] }`.

## What runs inside
Routes per MEDIA_LOCKED §4 and §8. Each step's prompt is the verbatim text from the Story House location node (168:2299, 168:2304, 168:2309; parameters 422:2381).

1. **Step 1, top-down dollhouse (16:9), Seedream 5 Flash, text only.** No style image. Prompt: the style line, then:

   > Dollhouse cutaway seen from exactly 90 degrees above: [LOCATION NAME], with the roof lifted off, satellite-map style orthographic projection, every wall perfectly straight and parallel to the image edges, the whole building fits inside the frame with margin. Contents: [GRAPH CONTENTS TAGS]. Neutral overcast light, no shadows, no people, plain white surround, no labels.

2. **Step 2, perspective = icon (1:1), Nano Banana 2.1, edit.** Image 1 is step 1; image 2 is the style reference image from the L6 EXPRESSION node. Prompt:

   > The reference image is a top-down floor plan of [LOCATION NAME]. Render a perspective view at eye level inside this exact space, matching the floor plan's layout and object placement. [GRAPH CONTENTS TAGS]. Crisp detail, rich real textures, [LIGHTING], no people, no text.
   > Match the art style, palette and rendering of image 2 exactly.

3. **Step 3, final top-down (16:9), Nano Banana 2.1, edit.** Image 1 is step 2; image 2 is step 1. No style image. The prompt never changes:

   > Edit image 2. Keep the dollhouse cutaway exactly the same: same layout, walls, objects and placement, seen from exactly 90 degrees above. Match quality to image 1: same texture, material detail, clarity and liveliness.

4. **Checks and storage.** Each output: valid file, right ratio, not blank; one retry, then flagged. Stored unmarked. Linked with its role and parent.
5. **No drift analysis.** There is no automatic layout check and no fallback on step 3 (Nik, 2026-10-24). The person reviews step 3. If they reject it, they may keep step 1 as the top-down.

Model route note: the locked spec (MEDIA_LOCKED §8) puts location step 1 on Seedream 5 Flash and steps 2 and 3 on Nano Banana 2.1. The Story House board text 422:2381 still says Nano Banana 2.1 for all three steps; the locked decision wins.

## Rules it keeps
- Nothing is generated before approval.
- The slice is the location node plus everything it contains. People, cast and their actions are removed from it before the prompt is built.
- Time of day is not a state. A state is a physical change only, an edit of the base top-down, pinned to time points.
- Stored originals carry no tags.
- Only chosen locations are included; the entry never widens the scope.

## Errors and what they mean
- `invalid_request`: the entry refused the input before any call (`details.errors`: duplicate ids, an id that is not lowercase snake, an extra field such as a drift flag).
- `project_id_required: open a project or pass project_id`: no project was given and none is open.
- `invalid_arguments`: the chat tool refused its arguments.
- `nothing_to_make` (a wave state): every chosen location already has its pictures.
- `pending_approval`, `approved`, `expired`, `cancelled`: wave states; an expired card is asked for again.
- Morpheus Wire job codes after approval: `route_mismatch`, `preset_route_prompt`, `auto_check_failed` (after one retry; not stored; flagged), `needs_check` (over 15 minutes at the provider; never resubmitted), `input_node_required` / `input_node_not_linked` (a step's input picture is missing).

## Proof
pending live proof. No run exists yet. The proof is one location through the three steps, with its pictures on the Story House board.

## Conversation-driven operation
For the chat agent. The person never sees the steps, the model names or the node ids.

**Triggers**
- "Make the pictures for the house", "I need the locations", "Do the kitchen" (after the story and style are settled).
- Not this skill: characters (generate-cast-references), props (generate-prop-references), or a change in lighting or time of day, which is not a new picture.

**The call**
- Estimate first: `generateLocationReferences({ project_id, locations, step: 'estimate' })` through the chat `wave` tool. The location ids come from `graph_find`.
- After the person agrees to the price: the same call with `step: 'request'`. The card then shows on the chat.

**What to tell the user**
- Estimate: "The pictures for the house would cost about <estimate_credits> credits. Want me to send it for your approval?"
- After request: "Approve the card to start. Nothing is made until you do."
- Done: "The pictures for the house are ready. Check the final top-down, and tell me if you want to keep the first draft instead."
- Stopped: "One picture did not pass its checks. I've flagged it for a look."

**Background work stays silent.** The steps, the retries, the links and the provider's progress are never narrated.

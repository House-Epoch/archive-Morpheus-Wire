---
name: generate-prop-references
description: Makes the reference pictures of chosen props: an isolated 1:1 base from text, and for props with states one state grid cut into equal cells. Lowest priority; cheap and fast. Estimate first; the person approves before anything is made.
type: skill
status: built
tags: [studio, media, references, props, seedream, locked]
relatedTo: [make-references, generate-cast-references, generate-location-references, suggest-states]
---

# generate-prop-references

## What it does
Makes the base picture of each chosen prop: one isolated 1:1 image, made from text only (no template, no style image). For a prop with states it also makes a state grid: one edit of that base, with the state changes listed in cell order, cut by the program into equal cells. The entry maps the chosen props onto the chat `wave` tool, wave `references`, as an estimate or an approval request.

## When to use it
- The graph has props and the person wants their pictures, alone or inside `make-references`.
- After `suggest-states` when a prop has chosen states (the grid carries them).
- Not for characters or locations. Props are the lowest priority of the media work: they are built last and run only when the person asks.

## Inputs
Entry `generatePropReferences({ ctx, project_id, props, step })` in `index.mjs`, descriptor `PROP_REFERENCES`:
- `project_id`: string, `^project_[a-z0-9_]{1,160}$`. Required.
- `props`: array of prop node ids, 1 to 50, unique. Required.
- `step`: `estimate` (default) or `request`.
- The prop slice and the style line are read by Morpheus Wire. The chosen states of each prop come from `suggest-states`.

## Outputs
- `estimate`: the wave card (`wave: "references"`, `state`, `estimate_credits`, `items`). Writes nothing.
- `request`: the same card with `approve`. Nothing is generated before the person presses Approve.
- After approval: the base is stored unmarked and is the prop's icon. A state grid is stored as one picture; the program cuts it into equal cells, cell 1 is the base, and each following cell is one chosen state in order.

## How to run it
```
generatePropReferences({ ctx, project_id: 'project_julie', props: ['letter'] })                  // estimate
generatePropReferences({ ctx, project_id: 'project_julie', props: ['letter'], step: 'request' }) // approval card
```
The entry calls the chat tool `wave` with `{ action: 'estimate' | 'request_approval', wave: 'references', include: ['letter:'] }`.

## What runs inside
Routes per MEDIA_LOCKED §5 and §8.
1. **Base (1:1), Seedream 5 Flash, text only.** Prompt: the style line, the preset prop prompt (isolated, 3/4 view, no labels, plain white surround), then the prop slice. No template, no style image.
   - Preset prop prompt: the verbatim text is on the Story House board, prop section (node 424:2381). It is not yet copied into the repo. Open item. The Morpheus Wire route currently uses its own wording (`propBasePrompt`, `wt-mw-locked/src/core/prompts/presets.js`), marked INFERRED in that file.
2. **State grid, Seedream 5 Flash, one edit.** Image 1 is the base; it is the only image. The prompt lists each state's change in cell order and the rows x columns. Columns = ceil(square root of N), rows = ceil(N / columns), N = states plus the base, equal square cells, spare cells white.
3. **Cut and store.** The program cuts equal cells. Each cell is checked (valid file, right ratio, not blank; one retry, then flagged), stored unmarked and linked with its role.

## Rules it keeps
- Nothing is generated before approval.
- Text-only base: no template and no style image on the base.
- The base is the only image on the grid edit.
- Stored originals carry no tags.
- Only chosen props and chosen states are made.

## Errors and what they mean
- `invalid_request`: the entry refused the input before any call (`details.errors`).
- `project_id_required: open a project or pass project_id`: no project was given and none is open.
- `invalid_arguments`: the chat tool refused its arguments.
- `nothing_to_make` (a wave state): the chosen props already have their pictures.
- `pending_approval`, `approved`, `expired`, `cancelled`: wave states.
- Morpheus Wire job codes after approval: `route_mismatch`, `preset_route_prompt`, `auto_check_failed`, `needs_check`, `input_node_required` / `input_node_not_linked`, as in generate-cast-references.

## Proof
pending live proof. No run exists yet. Props are last in the order of work; the proof is one base and one state grid cut into cells.

## Conversation-driven operation
For the chat agent. The person never sees the grid layout, the routes or the node ids.

**Triggers**
- "Make the pictures for the letter", "I need the props" (after the characters and locations are done).
- "The letter gets torn and folded" (a state for a prop): suggest-states first, then this skill.

**The call**
- Estimate first: `generatePropReferences({ project_id, props, step: 'estimate' })` through the chat `wave` tool. The prop ids come from `graph_find`.
- After the person agrees to the price: the same call with `step: 'request'`.

**What to tell the user**
- Estimate: "The pictures for the letter would cost about <estimate_credits> credits. Want me to send it for your approval?"
- After request: "Approve the card to start. Nothing is made until you do."
- Done: "The pictures for the letter are ready."
- Stopped: "One picture did not pass its checks. I've flagged it for a look."

**Background work stays silent.** The grid cutting, the checks and the links are never narrated.

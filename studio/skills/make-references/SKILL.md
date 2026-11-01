---
name: make-references
description: The orchestrating pipeline for reference pictures. After suggest-states, it confirms the chosen states, prices every missing or changed cast, location and prop reference as one wave, and asks the person to approve that wave once. Rejected pictures are redone alone.
type: skill
status: built
tags: [studio, media, pipeline, references, approval, locked]
relatedTo: [suggest-states, generate-cast-references, generate-location-references, generate-prop-references, build-storyboard]
---

# make-references

## What it does
Runs the reference pipeline in the locked order: confirm the chosen states, count and price what is missing or changed as one wave, and put that wave in front of the person for one approval. Cast, location and prop references are all in the one wave (wave `references`). The entry adds no behaviour of its own: it calls the chat tools `states` and `wave` in turn.

## When to use it
- The story and the style are confirmed, and the person asks for the references ("make the pictures", "do all the references", "redo the Julie sheets").
- After `suggest-states`, with the states the person chose.
- Not for one kind of picture when the person names it (use the cast, location or prop skill); not for storyboard frames (`build-storyboard`).

## Inputs
Entry `makeReferences({ ctx, project_id, scope, nodes, exclude, confirmed_states })` in `index.mjs`, descriptor `MAKE_REFERENCES`:
- `project_id`: string, `^project_[a-z0-9_]{1,160}$`. Required.
- `scope`: `all` (every reference the graph needs) or `chosen` (only `nodes`). Required.
- `nodes`: node ids (cast, location or prop), 1 to 200, unique. Required with `scope: chosen`; refused with `scope: all`.
- `exclude`: item keys to leave out, as the approval card lists them. Only with `scope: chosen`.
- `confirmed_states`: state ids the person chose in `suggest-states`, 1 to 50. Confirmed first when given.
- Kind filters (cast only, location only) are not in the chat wave tool. The chat passes node ids for that.

## Outputs
- `steps`: the states confirm result, when `confirmed_states` was given. Otherwise empty.
- `wave`: the wave card. The card with `approve`: `items`, `estimate_credits`, `state`. The person presses Approve on the chat; nothing is written before that.
- After approval (Morpheus Wire): each item is generated, checked, stored unmarked, dissected where it is a sheet or a grid, linked to its node with its role, and streamed to the graph. The person then walks all results in one list with one total; rejected items are redone alone.

## How to run it
```
makeReferences({ ctx, project_id: 'project_julie', scope: 'all' })                       // approval card for everything missing
makeReferences({ ctx, project_id: 'project_julie', scope: 'chosen', nodes: ['julie'],
                 confirmed_states: ['julie_wet_hair'] })                                  // confirm, then approval card
```
The entry calls `states` (`action: 'confirm'`) when states are given, then `wave` (`action: 'request_approval'`, `wave: 'references'`, with `include` as `<node>:` prefixes when scope is chosen).

The walk of the finished wave is `reviewReferences({ ctx, project_id, wave_id, action, decisions })`, descriptor `REVIEW_REFERENCES`. It calls the chat tool `review`:
```
reviewReferences({ ctx, project_id: 'project_julie', wave_id, action: 'results' })                           // one list, one total
reviewReferences({ ctx, project_id: 'project_julie', wave_id, action: 'submit',
                   decisions: [{ item: 'julie:back', decision: 'redo', note: 'coat' }, { item: 'julie:front', decision: 'keep' }] })
```
`results` takes no decisions. `submit` takes one decision per item, each item once, and returns the redo wave's approval card when anything was redone.

## What runs inside
The steps of MEDIA_LOCKED §2, in order:
1. **Confirm states.** Only the chosen states. (`states` tool, `confirm`.)
2. **Diff.** The wave counts the items that are missing or changed, and skips the current ones.
3. **Dependency tree.** A child waits for its parent's approved picture and its stored original. A state is never made from another state.
4. **Price.** Per item and total, from the route table (Nano Banana 2.1 on Replicate with google_search and image_search on: cast references and storyboards at 2K, everything else at 1K; GPT Image 2.5 only as a fallback).
5. **One approval.** The card. Nothing runs before the person's Approve.
6. **Generate, check, store, dissect, link, stream.** Each item in Morpheus Wire, as described in the four reference skills. One retry on a failed check, then flagged.
7. **Walk all results.** One list, one total. A rejected item is redone alone (MEDIA_LOCKED §2).

Failure rules (MEDIA_LOCKED §2): a provider failure falls back to the route's fallback; a timeout is never resubmitted; a changed base makes its descendants stale and queues them again; an upload or a promoted picture enters at the store step.

## Rules it keeps
- One approval for the whole pass. The chat cannot approve; a chat reply is not approval.
- Only chosen states are made.
- The diff skips items that are current; only missing or changed items are priced and made.
- Stored originals carry no tags.
- The director board is never part of the pipeline's output (see build-storyboard).

## Errors and what they mean
- `invalid_request`: the entry refused the input: `scope: chosen` without `nodes`; `nodes` or `exclude` with `scope: all`; a duplicate; an empty `confirmed_states`; an unknown `scope`.
- `project_id_required: open a project or pass project_id`: no project given and none open.
- `invalid_arguments`: a chat tool refused its arguments. Also what a failing `states` confirm returns; the wave is then not priced.
- `GRAPH_NOT_MATURE`: from `states`, the graph is not complete. Confirm is refused.
- `nothing_to_make` (a wave state): nothing is missing; no approval is needed.
- `pending_approval`, `approved`, `expired`, `cancelled`: wave states. An expired card is asked for again.
- Morpheus Wire codes after approval (as in the four reference skills): `route_mismatch`, `preset_route_prompt`, `auto_check_failed`, `needs_check`, `input_node_required`, `input_node_not_linked`. (`board_internal` is retired; all media is visible.)
- Known gap: the locked rule "after story and style are confirmed" is not enforced by code. No code raises `style_not_confirmed`. The chat must ask before it calls this skill.

## Proof
pending live proof. No run exists yet. The proof is one full pass on a test project: one approval request, the walk of all results, one rejected item redone alone.

## Conversation-driven operation
For the chat agent. The person hears "pictures" and "references", never waves, routes, tiers or ids.

**Triggers**
- "Make the pictures", "Do all the references", "Start the references" (after the story and style are confirmed).
- "Only Julie and the house" (scope chosen), "Redo Julie's sheets" (chosen nodes).
- "Use the wet hair look" after suggest-states (confirmed states).
- Not this skill: a single cast, location or prop (use that skill), storyboard frames (build-storyboard), suggestions (suggest-states).

**The call**
- If the person has chosen states: pass them as `confirmed_states`.
- Send the approval request: `makeReferences({ project_id, scope, nodes?, confirmed_states? })`. The card shows the total; read it out.
- The card shows on the chat for the person's Approve.
- If the story or the style is not confirmed yet, ask first; do not run the pipeline.

**What to tell the user**
- Request: "The references are ready for your approval: <n> pictures, about <estimate_credits> credits."

- After request: "Approve the card to start. Nothing is made until you do."
- Progress: stay quiet until the state changes.
- Done: "The pictures are ready. Walk through them, and tell me which to redo."
- Review: read the wave with `reviewReferences` `results` and tell the person the list and the total, one list and one total. Record their keep or redo with `submit`. Then say: "Only the pictures you rejected will be redone. Approve the card to start." Never say a picture is kept or redone before the review call returns ok.
- Stopped: "Some pictures did not pass their checks. I've flagged them for a look." Offer to redo them.
- Expired: "The approval window closed, so nothing was made. Do you want me to ask again?"

**Background work stays silent.** The diff, the dependency order, the retries, the provider's progress and the links are never narrated.

## Review assist

REVIEW ASSIST (automatic, advisory; do it without being asked)
- As soon as results land, review them yourself before the person asks: storyboard frames first, then cast, place and prop references, the cover, director boards, and clips (by poster frame and prompt). View each image.
- Compare each item with what it should show: the time point's verbatim text (or the node description), the cast, prop and location sheets and their states, the style reference, continuity with neighbouring frames (open/closed, held objects, positions, wardrobe, time of day), and the frozen final_prompt.
- Tell the person, per item, what matches and what contradicts the story, naming concrete flaws (for example: cellar door shown open, but the story has it locked until Theo turns the key), and propose keep, or redo with a short note.
- Advisory only: the person decides; never auto-keep because checks passed; never redo or spend on your own, and never approve on your own. Redo stays per item: submit redo rows, then one redo wave the person approves.

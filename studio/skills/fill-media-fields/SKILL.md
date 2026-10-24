---
name: fill-media-fields
description: Fills the details a character, place or prop needs before its picture. Checks the node for missing details, shows quick example images for options, and writes only the details the person picked, as one correction note through Graph Note.
type: skill
status: active
tags: [studio, fill-media-fields, chat, graph-note, story-atom, media, explore-images]
relatedTo: [graph-note, morpheus-wire-media]
---

# fill-media-fields

## What it does
When a character, place or prop needs a detail before its picture can be made (age, outfit, marks; the look, lighting or inside/outside of a place; the material or details of a prop), the chat asks for it one step at a time. It offers two or three concrete options, shows them as quick example images, and writes only what the person chose. The write is one correction note through Graph Note, so the graph stays the only writer.

## When to use it
- Before a picture (cast sheet, location draft, prop grid) when the check says details are missing.
- The person asks what a character wears, or asks to make a character older, or to change a look.
- Not for a new scene (add-source) or for a fact about the story in general (graph-note, with a note or a correction).

## Inputs
Chat tool `fill_fields` (`studio/chat-tools/fill-fields.mjs`). The project is the open project unless the call says otherwise.
- `action`: `check`, `explore`, `write` or `receipt`.
- `node`: the character, place or prop, by name or id. Required for `check` and `write`.
- `options`: for `explore`, 1 to 4 entries of `{ label, prompt }`, one per option.
- `fields`: for `write`, the chosen details only, as `{ field: text }`. Blank values are ignored; a call with nothing to write is refused.
- `note_id`: for `receipt`, the id returned by `write`.

Field set per type (the Morpheus Wire dry-run names; `FIELDS` in `fill-fields.mjs`):
- cast: `appearance`, `age`, `wardrobe`, `marks`
- location: `description`, `lighting`, `interior_exterior`
- prop: `description`, `material`, `details`

## Outputs
- `check` returns `{ node_name, type, missing, present, steps, tell }`. A field is present when its text is set. Age also counts as present when the appearance text states one ("in her 30s", "34 years old"). The lighting and inside/outside cues are read from the location text the same way.
- `explore` returns `{ explore: [{ id, url, label }], tell }` when images are made. When they are not (limit, unavailable or failed), it returns `{ tell, options }`: the options in words, no image card.
- `write` returns `{ accepted, note_id, tell }`. It writes one correction note (`kind: correction`) in story language, built from the chosen fields:
  - age goes into the appearance text ("Julie is mid-30s.");
  - wardrobe is written as what the character wears ("Julie wears a faded green raincoat.");
  - marks is written as what the character has ("Julie has a small scar over her left eyebrow.");
  - lighting and inside/outside go into the place text ("The light is warm lamplight.", "Kitchen is set inside.");
  - material and details go into the prop text ("Satchel is made of worn leather.").
  The note uses names, not pronouns. Graph Note decides where each sentence lands in the graph.
- `receipt` returns `{ note_id, status, tell }`: `applied` says "Added.", `failed` says the note did not land and asks whether to send it again, anything else says it is still working.

## How to run it
The chat calls the tool; there is no HTTP route of its own.

```
fill_fields { "action": "check", "node": "Julie" }
fill_fields { "action": "explore", "options": [{ "label": "Early 30s", "prompt": "..." }, { "label": "Mid 30s", "prompt": "..." }] }
fill_fields { "action": "write", "node": "Julie", "fields": { "age": "mid-30s", "wardrobe": "a faded green raincoat" } }
fill_fields { "action": "receipt", "note_id": "inbox_4" }
```

The steps the chat follows come back in `check` as `steps` (`FILL_STEPS` in `studio/skills/fill-media-fields/index.mjs`, one source for the text).

## What runs inside
- `check`: one read of the node (`story_atom_node`, the same read as the graph node tool). No model call.
- `explore`: `ctx.explore(options)` in the server (`chatCtx`), which calls OpenAI `gpt-image-2` at quality `low`, size `1024x1024`, one image per option. Limits: at most 4 images per call and 24 per person per day. Each image costs output tokens times 30 per million USD, logged per image. Not Higgsfield. The image is an exploration only: it is never uploaded to Morpheus Wire, never linked to a node, never a reference or a job input.
- `write`: a status read, a start of the Graph Note loop if it is not running, then one note through the same path as the graph note tool. The Graph Note mesh does the rest (its models and effort are in the graph note skill).
- `receipt`: one read of the note's outcome.

## Rules it keeps
- Writes only through Graph Note, as a correction. No direct form write (`story_atom_change` and the other form tools are not used). The person is not told about the postman, the levels or the ripples.
- Writes only what the person chose. A field the person did not pick is not written, and a field the node type does not have is refused.
- Example images are examples. They are never stored as references, never linked, never a job input, and the write sends the chosen words, not the image.
- Tells contain no ids, levels or field names. The check gives plain words ("age", "outfit", "any marks").
- Gates stay as they are. Nothing is approved, paid or dispatched by this skill.

## Errors and what they mean
- `node_required` (check, write): no node was named.
- `fields_required` (write): nothing was chosen to write.
- `invalid_field` (write): a field the node type does not have.
- `not_fillable` (write): the node is not a character, place or prop.
- `options_required` and `invalid_options` (explore): 1 to 4 options, each with a label and a prompt.
- `invalid_id` and `not_found` (receipt): the id is not a note id, or the note is unknown.
- `explore_limit`: the daily example limit is reached. Plain tell, options in words.
- `explore_unavailable`: no image key set. Plain tell, options in words.
- `explore_failed`: the image call failed. Plain tell, options in words.

## Proof
Execution proof: pending live proof. The chain to prove is the one in the spec: check finds the missing details on a real node, explore shows two example images, the person picks one, write lands through Graph Note, the receipt reads applied, and the media dry run for that node no longer reports those details missing.

## Conversation-driven operation
For the chat agent. Read this before you talk about what a character, place or prop looks like or wears, or before you make a picture of it. The person never sees the tool names, the fields or the note ids.

**Triggers**
- A picture is about to be made and the check says details are missing ("What does Julie wear?", "Make her older", a cast or location sheet that is not ready).
- "Make her older", "give him a scar", "she wears a green raincoat", "the kitchen is lit by a lamp".
- Not this skill: a new scene or pages (add_source), or a story fact that is not a picture detail (graph_note).

**The call**
1. `fill_fields` with `action: "check"` and the node's name. Read `missing`, `steps` and `tell`.
2. Follow `steps`: one missing item at a time, two or three options each, with "something else".
3. When the person wants to see the options, `fill_fields` with `action: "explore"` and the options (label and prompt). Show the examples, marked as quick examples.
4. When the person has picked or edited, `fill_fields` with `action: "write"` and the chosen fields only.
5. Later, `fill_fields` with `action: "receipt"` and the note id; say its outcome.
6. `check` again. When nothing is missing, say it is ready for its picture.

**What to tell the user**
- Check: the tell, for example "Julie still needs: age, outfit and any marks. Let's pick them." When nothing is missing: "Julie has everything the picture needs."
- Explore: "Here are quick examples. They are only for choosing, not final pictures." If examples cannot be made: say so in one line and list the options in words.
- Write: "Saved. I'm adding that to the story now."
- Receipt: "Added." When it has not landed: "That didn't land. Do you want me to send it again?"
- Never say a detail is in the story before its receipt says applied.

**Background work stays silent.** Graph Note, its postman, the levels and the ripples are never narrated.

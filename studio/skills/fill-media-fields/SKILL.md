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

A character's details are a checklist the chat asks about, not required columns: identity (fixed at any age), each age as its own state, then the states on top. Image beats text: a character that already has a reference or icon picture is asked only its per-age and state items. For the cover's look, the media style node takes a look line, a genre and a tone.

## When to use it
- Before a picture (cast sheet, location draft, prop grid) when the check says details are missing.
- The person asks what a character wears, or asks to make a character older, or to change a look.
- Not for a new scene (add-source) or for a fact about the story in general (graph-note, with a note or a correction).

## Inputs
Chat tool `fill_fields` (`studio/chat-tools/fill-fields.mjs`). The project is the open project unless the call says otherwise.
- `action`: `check`, `explore`, `write` or `receipt`.
- `node`: the character, place or prop, by name or id. A name matches one node exactly (a leading a, an or the and a possessive are ignored), or else one node whose name contains it as whole words. Required for `check` and `write`.
- `options`: for `explore`, 1 to 4 entries of `{ label, prompt }`, one per option.
- `fields`: for `write`, the chosen details only, as `{ field: text }`. Blank values are ignored; a call with nothing to write is refused.
- `note_id`: for `receipt`, the id returned by `write`.

Field set per type (the Morpheus Wire dry-run names; `FIELDS` in `fill-fields.mjs`):
- cast: `appearance`, `age`, `wardrobe`, `marks`
- location: `description`, `lighting`, `interior_exterior`
- prop: `description`, `material`, `details`
- style (the L6 media style node, Story Atom kind `media_style`, `config/level_dag.json`): `style_line`, `genre`, `tone`

Free-text fields for `write` only (not listed in `missing`): cast `identity` (species, skin, hair colour, eyes, notable mark, fixed at any age) and `ages` (one entry per age: `8: small, gap teeth, bob cut; 30: tall, lean, short hair`).

## Outputs
- `check` returns `{ node_name, type, missing, present, found, steps, tell }`. A field is present when its text is set. Age counts as present when the appearance text states one, in digits or words ("in her 30s", "34 years old", "early thirties", "in his fifties"). Outfit counts as present when the appearance or description names a clothing item (coat, jacket, tee, trousers and so on), or a linked wardrobe node exists. `found` holds the age and outfit the story already states, so the chat can name them when the person asks to change them. The lighting and inside/outside cues are read from the location text the same way. For a character, `checklist` is a list of groups (`identity`, `per_age`, `states`), each with its `missing` items in plain labels (species, skin, hair colour, eyes, notable mark; age, height, build, hairstyle and length; clothing, face extras, condition), found by simple word cues. `has_image` is true when the read shows a reference or icon picture; then the identity group is left out. When the read has no media list, `has_image` is absent and all groups are asked. Check reads only; `missing` is unchanged.
- `explore` returns `{ explore: [{ id, label }], tell }` when images are made. The card builds the image address from the id; the chat never writes links, addresses or ids. When they are not (limit, unavailable or failed), it returns `{ tell, options }`: the options in words, no image card.
- `write` returns `{ accepted, note_id, tell }`, or `{ accepted: false, already: true, tell: "That is already in the story." }` when every chosen value is already there (then nothing is sent). It writes one correction note (`kind: correction`). The note starts with "Correction from the person, this replaces what the story says:" and carries the node's full new text, not a list of extra sentences:
  - a character: `<Name>'s appearance is now: "<full appearance text>".` The outfit replaces the clothing clause the story states, or is added as "wearing <outfit>"; the age replaces the stated age, or is added as "aged <age>"; a mark the text does not name is added as its own sentence ("<Name> has a small scar.");
  - a place or prop: `<Name>'s description is now: "<full description>".` Lighting, inside or outside, material and details are folded into it.
  - a character with `identity` or `ages`: the identity text comes first in the appearance text; each `ages` entry becomes its own sentence, `At <age>: <text>.`, one per age, even when there is one age. Every age entry must start with its age (`invalid_ages` otherwise).
  - a media style node: `The story's look and style is now: "<style_line>". Genre: <genre>. Tone: <tone>.` with only the parts given.
- While a build is running for this project (its status is awaiting approval or running), `write` sends nothing and returns `{ accepted: false, building: true, tell: null, note }`: the detail waits for the build (the cover hold).
  Values are compared after normalising ("early 30s" equals "early thirties"; case, apostrophes and articles ignored); an equal value is not written. Graph Note decides where each sentence lands in the graph. The write remembers what it sent, keyed by the note id, for the receipt.
- `receipt` returns `{ note_id, status, landed, not_landed, tell }`. Only when `status` is `applied` does it re-read the node and check each chosen value: its key words must appear in the story, and the value it replaces must be gone. The tell is built only from those lists ("Saved: thin scar on her chin. Not in the story yet: age early 30s and the outfit (dark green driver's coat worn open). Want me to send those again?"). `failed` says the note did not land and asks whether to send it again; anything else says it is still working. If the write is not in memory (the process restarted), the receipt says so and claims nothing.

## How to run it
The chat calls the tool; there is no HTTP route of its own.

```
fill_fields { "action": "check", "node": "Julie" }
fill_fields { "action": "explore", "options": [{ "label": "Early 30s", "prompt": "..." }, { "label": "Mid 30s", "prompt": "..." }] }
fill_fields { "action": "write", "node": "Julie", "fields": { "age": "mid-30s", "wardrobe": "a faded green raincoat" } }
fill_fields { "action": "receipt", "note_id": "inbox_4" }
fill_fields { "action": "write", "node": "Julie", "fields": { "identity": "human, pale skin, dark hair, green eyes", "ages": "8: small, gap teeth, bob cut; 30: tall, lean, short hair" } }
fill_fields { "action": "write", "node": "Wet Neon", "fields": { "style_line": "night, wet neon, cyan and magenta", "genre": "thriller", "tone": "tense" } }
```

The steps the chat follows come back in `check` as `steps` (`FILL_STEPS` in `studio/skills/fill-media-fields/index.mjs`, one source for the text).

## What runs inside
- `check`: one read of the node (`story_atom_node`, the same read as the graph node tool). No model call.
- `explore`: `ctx.explore(options)` in the server (`chatCtx`), which makes the sketches on Replicate (Z-Image Turbo when there is no input image; Nano Banana 2.1 at 1K when there is one; `studio/explore-images.mjs`), one image per option. Limits: at most 4 images per call and 24 per person per day. Each image's cost is logged. The image is an exploration only: it is never uploaded to Morpheus Wire, never linked to a node, never a reference or a job input.
- `write`: a status read, a start of the Graph Note loop if it is not running, then one note through the same path as the graph note tool. The Graph Note mesh does the rest (its models and effort are in the graph note skill).
- `receipt`: one read of the note's outcome.

## Rules it keeps
- Writes only through Graph Note, as a correction. No direct form write (`story_atom_change` and the other form tools are not used). The person is not told about the postman, the levels or the ripples.
- Writes only what the person chose. A field the person did not pick is not written, and a field the node type does not have is refused.
- Image beats text: a character with a reference or icon picture is asked its per-age and state items only. Text stays loose: the checklist is a prompt the chat asks about, never a required column.
- Separate ages: every distinct age gets its own age state, even when only one age appears (`At <age>:` sentences).
- One build at a time: nothing is written while the project's build is awaiting approval or running; the detail waits for it.
- Example images are examples. They are never stored as references, never linked, never a job input, and the write sends the chosen words, not the image.
- Tells contain no ids, levels or field names. The check gives plain words ("age", "outfit", "any marks").
- Gates stay as they are. Nothing is approved, paid or dispatched by this skill.

## Errors and what they mean
- `node_required` (check, write): no node was named.
- `node_not_found` (check, write): the node could not be read by the given name or id, and no node has that exact name.
- `node_ambiguous` (check, write): more than one node has that exact name.
- `fields_required` (write): nothing was chosen to write.
- `invalid_field` (write): a field the node type does not have.
- `not_fillable` (write): the node is not a character, place or prop.
- `invalid_ages` (write): an `ages` entry has no age in front (`small, gap teeth`). Write each as `<age>: <details>`.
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
- "She is 8 as a kid and 30 now", "the look is noir, a thriller, tense": ages each get their own entry; a look and genre and tone go to the media style node.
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
- Write: "Saved. I'm adding that to the story now." When write says building, say nothing new about the detail: it waits for the build.
- Receipt: "Added." When it has not landed: "That didn't land. Do you want me to send it again?"
- Never say a detail is in the story before its receipt says applied.

**Background work stays silent.** Graph Note, its postman, the levels and the ripples are never narrated.

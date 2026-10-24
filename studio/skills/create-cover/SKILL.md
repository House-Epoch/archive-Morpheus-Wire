---
name: create-cover
description: Puts a cover on a story. Gathers the look (style line and style reference), genre and tone, the main characters, and the props and places the cover needs, then links the approved cover picture. Works through the cover tool and fill_fields.
type: skill
status: active
tags: [studio, create-cover, chat, cover, style-reference, fill-media-fields, held-notes]
relatedTo: [fill-media-fields, graph-note, pre-graph]
---

# create-cover

## What it does
Turns "let us put a cover on it" into the facts the media skills need: the look of the story (style line and style reference on the L6 media style node (Story Atom kind media_style)), its genre and tone, the main characters (age, build, face, hair, wardrobe, notable mark), and the notable props and places. Answers are written as they are confirmed, or held while the graph is building and matched to the graph when the build is done. The cover picture is made only after the person approves it, then linked to the story.

## When to use it
- The person says "let us put a cover on it", or asks for a cover, a poster or a key picture for the story.
- Right after a graph is built from a script or an idea, as the first move before the cast looks.
- Not for one character's details alone (fill-media-fields) and not for a story fact (graph-note).

## Inputs
Chat tool `cover` (`studio/chat-tools/create-cover.mjs`). The project is the open project. Each call names one `action`:
- `plan`: no other input.
- `hold`: `name` (the name as said or as in the script), `fields` (fill_fields field names: character `appearance`, `age`, `wardrobe`, `marks`, `identity`, `ages`; place `description`, `lighting`, `interior_exterior`; prop `description`, `material`, `details`; the story's look `style_line`, `genre`, `tone`). One hold per character, place or prop. The story's look is held with only `style_line`, `genre`, `tone` and no name (it is matched to the media style node), `text` (the person's words).
- `held`: no other input.
- `progress`: no other input (only while a build runs).
- `match`: `choices` (optional): `{ <held id>: '<node name the person picked>' }`.
- `set`: `media_id` (the approved picture, `media_` plus 32 hex characters).

## Outputs
- `plan` returns `{ building, needs, main_cast, tell }`. `needs` are plain labels (style, genre and tone, each main character's missing details, props and places). `main_cast` is the top three characters by time points (or the first three when the search has no count) with their missing details. While a build runs it returns `{ building: true, needs, tell: null }` and reads nothing from the graph.
- `hold` returns `{ held: true, id, count, tell: null }`. When a graph exists and no build runs it returns `{ held: false, write_now: true, tell: null }`: write with fill_fields instead.
- `held` returns `{ notes: [{ id, name, fields }], tell: null }`.
- `progress` returns `{ building, new, seen_count, unheard, tell: null }`. `new` lists the character, place and prop names now in the graph that were not reported before for this project. `unheard` lists held names not yet in the graph.
- `match` returns `{ written, ask, missing, failed, refused, waiting, tell }`. `written` are the held answers now in the graph (one fill_fields write each). `ask` are names with more than one candidate, or none. `missing` are names given a choice that matches no node. `failed` are answers that did not land and stay held. `refused` are choices sent before the person answered (`ask_first`). `waiting` is the story's look while the graph has no media style node: it stays held. `tell` asks one question per reply.
- `set` returns `{ linked, roles, tell }` when the picture is linked to the style node, or `{ linked: false, tell: null, note: 'no style node yet' }`.

## How to run it
The chat calls the tool; there is no HTTP route of its own. Minimal example for a finished graph:

```
cover { "action": "plan" }
fill_fields { "action": "write", "node": "Julie", "fields": { "age": "early 30s" } }
cover { "action": "set", "media_id": "media_0123456789abcdef0123456789abcdef" }
```

During a build:

```
cover { "action": "hold", "name": "Julie", "fields": { "age": "early 30s" }, "text": "She is in her early thirties." }
cover { "action": "progress" }
```

After the build:

```
cover { "action": "match" }
cover { "action": "match", "choices": { "held_2": "Aunt Mary" } }
```

The steps the chat follows are in `COVER_STEPS` (`studio/skills/create-cover/index.mjs`, one source for the text). Field writes go through `fill_fields` (fill-media-fields), which writes one correction through Graph Note.

## What runs inside
- `plan`: one read of the project overview, one search for the characters (main three), and one `fill_fields` check per main character. No model call.
- `hold`: one overview read when no build runs, then one write of the held list for the person and project.
- `held` and `progress`: reads of the held list and of the graph names. `progress` keeps the names it has reported, per project, in memory (bounded).
- `match`: one search per kind (characters, locations, props), then one `fill_fields` write per matched held answer. Each write is one Graph Note correction; the Graph Note loop does the rest.
- `set`: one search for the style node, then two `link_node_media` calls (roles `cover` and `style_ref`), the same call the media tool makes.
- Image making (generate_image) is separate: it runs only after the person presses Approve on the card.

## Rules it keeps
- Hold only while a build runs or before any graph exists. Never write while a build runs; never start a second build of the same source.
- `match` runs only when no build runs for the project. A held answer is written only when exactly one node fits its name. Ambiguous or unknown names are asked, never guessed ("Mary" with "Aunt Mary" in the graph is asked). Held answers reach the graph only through `match`: never send them with graph_note or fill_fields yourself, and never decide an asked name for the person.
- Each write is confirmed by the person before it is held or written. A correction overwrites only after the person confirms it.
- At most 100 held notes per project. A held note leaves the list only when its write has been made.
- Reference images are identity references: an image the person gives is the identity; nothing more is asked about identity.
- Plain tells: no ids, tool names, levels, file names or field names reach the person.
- Gates stay as they are. Nothing is approved, paid or sent by this skill; the picture spend is approved on its card.

## Errors and what they mean
- `invalid_action`: the action is not one of plan, hold, held, progress, match, set.
- `name_required` (hold): no name given.
- `invalid_field` (hold): a field is not a fill_fields field.
- `nothing_to_hold` (hold): no fields and no text.
- `held_limit` (hold): 100 held notes already exist for the project.
- `media_id_required` (set): no valid media id.
- `node_not_found` and `node_ambiguous` come from fill_fields when a node cannot be read by its id (the match uses ids, so these are rare).
- `status: building` (match): a build runs for the project; match again when it is done.

## Proof
Pending: lead live proof, round chat-interview. Tests use fakes only (`studio/chat-tools/create-cover.test.mjs`); no live run is claimed here.

## Conversation-driven operation

### Triggers
- "Let's put a cover on it", "make a cover", "a poster for this", "what does the story look like".
- Right after a graph is built or while it is building: the first move is the cover.
- Pasted or spoken answers about a character's age, outfit, look or marks while a build runs.

### The call
1. `cover { "action": "plan" }` first. Say what it needs in plain words.
2. Each answer the person confirms: `fill_fields write` (graph is built) or `cover hold` (build running).
3. While a build runs: `cover progress` after each few answers; ask one question about a new name.
4. After the build: `cover match`. Ask about each `ask` item one at a time, then `cover match` with `choices`.
5. The cover picture: `generate_image` on the agreed prompt, the person presses Approve, then `cover set` with its media id.
6. Ask first: a name with candidates is written only after the person answers the ask in a new message. A choice in the same turn as the ask is refused (`ask_first`): ask, then match again with their answer.
7. The story's look waits for its node: the media style node grows after the build, so until it exists the look stays held (`waiting`) and is never reported as saved.

### What to tell the user
- One question per reply: every reply ends with exactly one specific question, never two and never a dead end. Take each answer (write it, or hold it while the graph builds), then ask the next gap: style, genre and tone first, then the main cast looks, then places.
- Start: "Let's put a cover on it." Then one or two lines on what the story is about and its feel, and the first question.
- Look first: two or three options for rendering, palette, light and era.
- Each character: one question per reply, using the checklist the fill-media-fields skill gives.
- After a match: say what was saved, in plain words, then ask the one question the `tell` gives.
- Done: "The cover is set. Next, the looks of the cast." Only when the exit conditions hold: cover approved, style line and style reference set, main cast described.

### Background work stays silent
Holds, progress checks, graph notes, the build, the Graph Note loop and the receipts are never narrated. The person hears only the `tell` text and the questions.

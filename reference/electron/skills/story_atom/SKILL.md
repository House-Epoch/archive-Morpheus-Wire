---
name: story_atom
description: Turn the conversation into a story graph. The director learns what the creator wants, writes it as the source, fills Story Atom's launch form and launches it; Story Atom runs its whole authoring operation and returns the graph that references, Director Boards and video are made from.
---

# Story Atom

Story Atom is part of this skill: its engine is in `engine/` (plain files, owned by Morpheus Wire, with no link
to the Story Atom repository). You never run its waves or agents one by one. You give it a good source and a filled
form, launch it once, and it authors the whole graph on the same model that runs this chat.

## 1. Converse and take notes
Learn, a question or two at a time, until you could write the story down:
- what kind of piece it is (film, short film, trailer, music video, comic) and how long it runs;
- the story: premise, who, where, how it turns, how it ends;
- the look: a media style and the mood, palette and camera; any references they drop into the chat;
- what must stay exactly as given (names, lines, events) and where Story Atom may invent.

Record it as you go with `update_brief`: `scope`, `media_style`, `aspect_ratio`, `duration_sec`, `premise`,
`synopsis`, `look` and `notes`. These are the project settings; the studio copies them into the launch form.

## 2. The source is text-only (describe dropped images in text and assign them to the graph)
At launch the studio gathers Story Atom's text source for you: the **whole conversation**
(`source_files/conversation.md`, rewritten each launch), **every text document the creator dropped into the
chat** (`references/dropbox/`), and **your notes** in `source_files/pitch.md`.
- **Images are never sent to Story Atom.** When the creator drops an image (`references/dropbox/*.png`, `.jpg`, etc.),
  inspect the image, write a clear text description of its visual traits (facial features, hair, build, clothing,
  architecture, mood) into `source_files/pitch.md` and the entity's `graph_node` fields, and assign the image directly
  to the graph node (`"reference_image": "references/dropbox/..."` or `swap_plate`). Never ask the creator to switch
  adapters for image input.
- Write `source_files/pitch.md` as prose: the story as you both understand it, then a short section on tone,
  constraints and what must or must not happen. Show them to the creator and refine them until they agree. You never
  copy their text files or the chat verbatim into the notes.

## 3. Fill the form and launch
When the source is agreed, end your reply with:
```morpheus-actions
[{"type": "launch_story_atom", "creative_freedom": "balanced", "expand_prompt": false,
  "dialogue_policy": "Minor re-phrasing for natural delivery only."}]
```
- `creative_freedom`: `strict` when the creator's text must be followed to the letter, `creative` when they want
  Story Atom to invent, otherwise `balanced`.
- `expand_prompt`: `true` only when the source is a thin idea Story Atom should grow first.
- `dialogue_policy`: how faithfully spoken lines follow the source.

The studio gathers the source, writes the form, runs Story Atom (world, cast, places, props, their ages, states, modes and sublocations,
dialogue, the chronology of moments) and hands the chronology to the directors. It takes a few minutes; the studio
tells you when it is done or why it stopped.

## 4. Read the graph and move on
The graph lands in `story_atom/proj_*/store.db` and `story_context.json`. Tell the creator in a few lines who and
what the story now holds, then continue: the style moodboard, the reference plates (built by program from the
graph), the cut, the Director Boards and the video. Each of those has its own skill.

To change the story later, revise `source_files/pitch.md` with the creator and launch again.

Free and read-only at any time: `python -m cli.morpheus_cli status <project> --json`.

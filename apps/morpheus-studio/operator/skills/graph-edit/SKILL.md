---
name: graph-edit
description: The chat changes the story graph directly: rename, merge (fold), nest, link, unlink, retire or move a part of the story, one operation per request, then reads the graph back.
type: skill
status: active
tags: [studio, graph-edit, story-atom, chat, structural-change]
relatedTo: [graph-note, fill-media-fields]
---

# graph-edit

## What it does
Makes one structural change to the open project's graph and reports only what a read of the graph shows afterwards. Operations: `rename`, `fold` (merge one node into another: its moments, links, owner and child links move to the kept node first, and it retires only when nothing is left pointing at it), `nest` (a place inside a place), `link` and `unlink` (a reference between two characters or places, an owner of a prop, a character or prop in a part of the story; a persona link is a "persona of" note on both characters, not a reference), `retire` (remove a wrong node), `move` (a part of the story from one node to another), `place` (where parts of the story happen, for ones with no place yet). Entry `graphEdit(input)` in `studio/skills/graph-edit/index.mjs`, reached through the `skill` tool with `action: run`.

## When to use it
- A request to rename, merge, nest, link, unlink, retire or move something in the story: "that's the same person as X", "X is a persona of Y", "remove the bakery, it's wrong", "the bathroom scene is in Julie's house, not the shop", "the wager scene takes place in the house".
- Not this skill: a look, an age, a coat colour or any other story detail goes to graph_note, and what a picture needs goes to fill_fields.

## Conversation-driven operation
For the chat agent. Read this before you change anything structural. The person never sees operation names, ids or the graph.

**The call**
- `skill` with `action: run`, `name: graph-edit`, `input: { op, node, target?, name?, relation?, time_point?, confirm?, reason?, choice? }`.
- `op`: `rename`, `fold`, `nest`, `link`, `unlink`, `retire`, `move`, `place`.
- `place`: `target` is exactly the place the person named (no `node`; never swap it for another place), `time_points` the ids of the parts of the story (read them from a window or a search; never invent them). Use `move` for a part that already has another place.
- `node` and `target` are the names the person used, never ids. The open project is the only one changed.
- `name`: the new name (rename). `relation`: `refers_to`, `persona`, `owner` or `present_at` (link and unlink; `persona` writes a "persona of <name>" note on both characters ("same person", "alias of" map here too); `refers_to` is only for "refers to" links). `time_point`: a part of the story's id (`time_point_...`), from a read of the node or from a search result; never invent it (move, and present_at).
- `confirm: true` only after the person says yes to the plan. retire and fold without it return `{ plan, ask }`, store that plan for the person and project, and change nothing.
- The yes must come in a later message than the plan, for the same operation and the same nodes, within 30 minutes. A `confirm: true` that does not match the stored plan is refused with `confirm_first` and changes nothing: send the plan again and ask.

**Answers**
- `{ ask, choices? }`: a name matched nothing or more than one thing. Ask that one question, with the choices in plain words; send nothing else. Do not guess. When two things share a name, the choices say which is which (for example "the one in most of the story" or "the one in a single scene").
- After a which-one question, the person's next answer goes back to this skill as `choice`, with the same `op` and the same input: their words ("the one in most of the story") or the 0-based index of the option in `choices`. Never send that answer to graph_note or any other tool. If it matches no option, the same question comes back; ask it again.
- `no_pending_choice`: no which-one question is on record for this change. Ask what they mean again, with the name, and do not claim a change.
- `{ plan, ask }`: retire and fold. Say the plan in plain words, then ask "Shall I do that?". After a yes in the person's next message, call again with `confirm: true`.
- A `confirm_first` error: the plan is not on record for this change. Say the plan again and ask; do not retry the confirm in the same message.
- `{ done, not_done, tell }`: the change ran and was read back. Say `tell` as it is, in plain words. Never say a change landed when `done` does not show it.
- `{ held, tell }`: a build is running for this story. Say `tell`; the change waits for the build.

**What to tell the user**
- Only what `done` and `not_done` say. A fold or retire that stopped early says what moved and what is still there.
- Plain words: names and titles. No ids, no operation names, no kinds, no "node", "graph" or "link IDs" unless the person used those words.
- Keep the reply to one question at most. Never promise a later check.

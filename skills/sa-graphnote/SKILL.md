---
name: sa-graphnote
description: Story Atom graph notes. Story details and corrections on a built graph,
  sent by the calling agent (Studio chat, morpheus-media) through Story Atom's own
  tools, on one of two paths the caller chooses. Includes the investigator, an LLM
  check the watcher launches for flagged nodes.
owner: story-atom
plan: PLAN-009 B2 (Rule-Clear-Authority detail 5)
permalink: luna-portal/repos/story-atom/skills/sa-graphnote/skill
---

# sa-graphnote

Graph notes are owned by Story Atom. Callers meet them only through these MCP tools; no caller imports this folder.

## Two paths, chosen by the calling agent

The calling agent decides which path a request takes. Code never chooses for it and never re-routes.

| Path | Tool | Use it for |
|---|---|---|
| (a) direct write | `story_atom_graph_note_write {project_id, note, forms?, origin}` | A small, simple note the caller can already express, ideally as Story Atom forms. |
| (b) inbox handoff | `story_atom_graph_note_inbox {project_id, item, origin}` | A moderate, larger or complex request. Postman splits it per level; each level specialist writes its part. |

### The note schema (version 1, `run/schema.mjs`)

```
note / item: {
  text:        string, required   the person's words, unchanged
  kind:        "note" | "correction", required   correction when the person says the graph is wrong
  about:       [node id], optional   existing nodes it is about (story_atom_find / story_atom_graph)
  time_points: [time point id], optional
  hint_level:  1..6, optional (inbox)   a hint for Postman, not a route
}
origin: {
  surface:    string, required   studio_chat | morpheus_media | another named caller
  agent:      string, optional
  request_id: string, optional   echoed on the receipt
}
forms (direct write only, optional): {<form kind>: [entries]}   same shape as story_atom_change
```

### What comes back

- **Direct write** answers at once: `{path: "direct", schema_version, project_id, request_id, written, rejected, rejected_kinds, changed}`. The forms are written exactly as given (`story_atom_change`); the note is kept as a `graph_note (<kind>, <surface> <request_id>): <text>` notes line on every node in `about`. With no forms and no `about`, Story Atom keeps the note as a loose node.
- **Inbox handoff** answers at once: `{path: "inbox", schema_version, project_id, inbox_id, run, status: "queued", done: false, request_id, poll}`. Poll `story_atom_run {run}`: `completion_scope: "graph_note"`, and when `done`, `result` is the receipt `{path, item_id, request_id, origin, deliveries: [{item, level, fragment, about, why}], none: [{item, why}], levels: [{level, written, rejected, receipts, bounce, notes, bounce_of?}], written, changed}`.
- Say a change is made only when `changed` is true.

Graph-note runs never block the main loop: `story_atom_next` ignores them.

## Execution (`run/`)

- `run/schema.mjs`: the tool input schemas and the strict answer forms of the three model calls.
- `run/graphnote.mjs`: the paths and the model calls.
- `run/prompts/`: `postman.md`, `specialist.md` (`{{LEVEL}}`, `{{LEVEL_NAME}}`), `investigator.md`. Every model call is Tier 1 (schema block from Story Atom's definitions + the prompt + the answer form), Tier 2 (the existing-node roster), Tier 3 (the JSON body).

Inbox flow: Postman (`graph_note_postman`) -> one specialist call per delivered level (`graph_note_L<n>`) -> the answer is moved into Story Atom forms entry for entry and written through `story_atom_change`. A bounce goes once to the levels the specialist named. Ripples (change reports between levels) are not wired yet.

## Investigator (an LLM check, launched by the watcher)

`story_atom_graph_note_investigate {project_id, node}` runs one `investigator` call for a flagged node (an unresolved mention, a background extra, a node Story Atom flagged): it reads the widened source windows and the related nodes and decides `attach` or `open`. An attach is posted to the inbox as a `correction` (origin surface `sa_graphnote_investigator`), so the owning level's specialist writes it. The investigator never writes the graph itself. It is not a deterministic validator; the watcher only decides when to launch it.

## Rules

- Rule-No-Code-Checks: nothing here checks, filters, ranks or corrects a model answer; it lands as given. Fix wrong results in the prompts.
- Rule-Clear-Authority: graph notes live in Story Atom. The Studio and morpheus-media only call these tools.
---
name: morpheus-story-atom
description: Graph the story as a six-level note vault while the conversation happens - time, genre and theme first, then foundations, world, entities, development and expression - each level written, shown, validated and passed in order, then one approval of the whole graph before any media.
---

# Story Atom: the six-level vault

The vault is the project's only source of story facts. Every plate, board, clip and line is planned from it, so what is
not in the vault does not exist for production, and what is wrong in it is wrong everywhere. The six level prompts that
follow this procedure are the canonical definitions of every kind; use them exactly.

## Live graphing: every turn

The graph grows while you talk, not after. On every turn where the person names or refines something:

1. **Classify it** against all six levels. A request, arrival, departure or next day is a point (level 1). A rule of the
   world is principles (level 2). A people's way of living is culture (level 3). A person the story needs is a character
   (level 4); their outfit is wardrobe (level 5); their words are dialogue (level 6). One sentence often yields several
   notes at different levels.
2. **Write it now** with `write_story_node` (one note) or `run_graph_batch` (several, one transaction). A note may be
   written before its level is passed. A note with no time binding is stored as unresolved: nothing may depend on it until
   it is bound `at` a point or `during` a span, so bind it as soon as the story places it.
3. **Keep what is extracted, inferred and open apart.** Write what the source says as said. Mark an inference as one in
   the body ("inferred from…"). Leave a genuinely open choice open and offer the person options; never fill it silently.
4. **Show the graph** as the working surface: on the inline workspace the graph tab updates; elsewhere show the
   returned graph and say in one line what was added.

Ask questions only when a missing answer would change the graph, a few at a time, each with your best default.

## The note envelope

Every note is `{ id, level, kind, title, body, at?, during?, depends_on?, relates_to?, fields? }`:

- `id` is `{kind}_{slug}`: `character_ren`, `point_0004`, `wardrobe_ren_oilskin`. Points use ordinal ids in time order.
- `title` is a short name; `body` is the note itself in prose. Both are required.
- `at` lists point ids where the note is true; `during` lists span ids it lasts through. Only genre and theme are
  timeless; a point is `during` exactly one span.
- `depends_on` names notes at the same or an earlier level (level 6: earlier only), never an unresolved note, never a
  cycle. `relates_to` links notes that share time without depending on each other.
- Facts that belong inside another note are fields, never their own notes: ages (`character.fields.ages[]`), places
  within a place (`location.fields.places[]`), prop modes (`prop.fields.modes[]`), conditions
  (`wardrobe.fields.conditions[]`), crowds and extras (`point.fields.crowd`, `point.fields.extras[]`), choreography
  (`movement.fields.choreography`), the speech tag (`dialogue.fields.speech_tag`), the synopsis (the root span's body).
  Writing `age`, `subloc`, `mode`, `cast` or `loc` as a kind is refused with `KIND_NOT_IN_VAULT` and the field it belongs in.

## Passing the levels, in order

For a new vault, pass levels 1 through 6 in order. For each level:

1. `vault_pack` with `level`. It returns that level's prompt and emit contract, its allowed kinds, the stored notes it
   may depend on and the current graph. Read the prompt; it overrides any habit.
2. Write the level's grounded notes with `run_graph_batch` (`notes`: one level's envelopes together, so the whole level is
   checked at once). Use the person's words; add only what the level needs to hold the story together.
3. Fix what the service rejects. `VAULT_RULE` names the note and the rule (`details.reason`): an `at` that is not a point,
   a `during` that is not a span, a second root span, a missing title, a dependency on an unresolved or later note.
   Correct that note and write again; do not drop it.
4. Show the level on the graph and fold in the person's corrections.
5. `complete_level` with `level`. Level 1 needs the root span (`fields.root: true`, `fields.clock: "world"`, its body the
   synopsis) and at least one point; every other level needs at least one note of that level bound to time. The service
   checks it; no separate approval is asked per level.

When new information arrives after a level is passed, write it at its own level anyway; the passes stay recorded and
staleness flows along `depends_on`.

### Protected and exact

- **Principles** (level 2) are protected: revising a stored principles note needs the person's explicit yes, sent as
  `approved_by_user: true`.
- **Dialogue** is exact. Record what the source gives word for word, attribute it (`fields.speaker` = the character id),
  bind it `at` its point and set `fields.speech_tag`. Write new lines only when the project's creative freedom allows it
  (never under `strict`) and say which lines you wrote.
- **Media style** (level 6): one `media_style` note `during` the root span with `fields.style_id` sets the project's style
  for every image and clip.

### Concurrency

Writes carry `expected_version` when you edit a stored note. On `REVISION_CONFLICT`, read the note again
(`vault_node`), show the person what changed and confirm before writing.

## Reading the vault

- `vault_search`: notes by words, kind, level, point or span.
- `vault_node`: one note with all its links and plates. `vault_neighbors`, `vault_path`, `vault_subgraph`: around a note.
- `vault_at_time`: everything true at a point (and its dependency chain), or a span's points and narratives.
- `get_time_window`: ten points of the timeline at a time, with their notes and media.
- `vault_export`: an Obsidian vault (one Markdown note per node, wikilinks for dependencies) or the desktop graph.

## The story-to-media gate

After level 6 passes:

1. Present the complete graph: the root span's synopsis, the points in order, the characters, places and props, and the
   dialogue count. Name anything still unresolved or open.
2. Ask one question: is this the story to make? This is the only approval in the story stage.
3. On a yes: `complete_stage` with `stage: "story"`, `approved_by_user: true` and `expected_stage_version` from
   `get_project_state`. Media planning is refused until then.
4. Then route to `morpheus_moodboard`. Story approval is not spending approval: every paid job is still approved on
   its own.

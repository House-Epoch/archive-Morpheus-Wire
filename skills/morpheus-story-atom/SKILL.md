---
name: morpheus-story-atom
description: Graph the story as a six-level note vault while the conversation happens - time, genre and theme first, then foundations, world, entities, development and expression - each level written, shown, validated and passed in order, then one approval of the whole graph before any media.
---

# Story Atom: the six-level vault

The vault is the project's only source of story facts. Every plate, board, clip and line is planned from it, so what is
not in the vault does not exist for production, and what is wrong in it is wrong everywhere. The six level prompts that
follow this procedure are the canonical definitions of every kind; use them exactly.

## Whole-source graph plan before persistence

When a creator provides a complete screenplay, novel, script, or other substantial source, **read and analyze the complete source first**. Assemble one coherent in-memory working plan spanning Levels 1 through 6, with a unified time spine, global identifiers, precise source provenance, story facts, character ownership, temporal states, dialogue, and relationships. The plan is one creative interpretation of the entire work, not six independent attempts to rediscover it.

Distinguish planning from committing. Before writes, reconcile names, duplicate notes, references, dependencies and overlapping states across all levels, identify ambiguities without inventing facts, and map every time-bound note to a point or span. The plan must survive partial persistence failures in the conversation or in a project document when an authorized write is available. Never claim a plan is persisted until the server confirms it.

**Persist in dependency order**, Level 1 through Level 6, using `run_graph_batch` for one-level transactions as the server requires. A level is a commit boundary, not a reasoning boundary. Reuse stable IDs derived from the unified plan; do not regenerate or rewrite previous levels just because the next write fails. After each successful transaction, read the server receipt and verify the workspace. Record which notes were confirmed and which remain planned; obtain level confirmations only when appropriate. After Level 6, reconcile the persisted complete graph with the source and obtain the creator's whole-story approval before media.

## Level 1 Time: full archive chronology, lightweight execution

When authoring Level 1, follow `prompts/levels/1.md`'s **Chronology lens inherited from archived Story Atom** in full. Chronology is now **Time**, not a seventh level or a separate production timeline. For a large source, perform one whole-source extraction plan that separates source order, world-time order, and optional audience delivery order, with exact citation coordinates where the source provides them. Do not turn gestures or decor into incidents, do not cap the point roster, and audit coverage from actual extents rather than model declarations.

Persist the point's supported chronology metadata under `fields.chronology`, preserving unresolved locators honestly. Keep one canonical point per distinct incident; a later reveal is another incident linked to its earlier fact. Stage later character/location/prop participation links until the corresponding canonical Level-4 nodes exist; the graph never guesses missing identities. Preserve the user's preferred **Chat Write-style operation economy**: a single `run_graph_batch` for the validated Level-1 note set rather than a new roster of cloud subagents. Continue to use the established level pass, optimistic revision checks, and story-to-media approval.

The Level-1 pass is not complete merely because the minimum root span and one point pass the server gate. Also report chronology coverage gaps, non-event source stretches, unresolved evidence coordinates, ambiguous event grain, and any missing reverse links awaiting later levels. Treat these reports as analysis until existing server contracts can enforce them. Never claim that instructions alone implement database indexing, storage guarantees, or tests.

## Foundation-depth policy for Level 2 and later levels

The archive's role prompts are a source of **reasoning depth and evidence discipline**, not a mandate to resurrect all 35 agents. Each of the current six Level prompts owns its own categories. When graphing, ask what a source fact means, why it is warranted, what observable consequences it has, what it explicitly excludes, and how it connects to Time and existing entities. Do not settle for labels or generic summaries where the source supports concrete descriptive detail.

For Level 2 specifically, apply the complete archive-informed questions now defined in `prompts/levels/2.md` to Setting, Era, Principles and Tone. Read creator-provided images as source evidence, keep the distinction between world facts and medium-specific production choices, and carry `fields.evidence[]` as traceable coordinates when available. Distinguish source-stated facts, interpretation, and unapproved invention. Do not duplicate Culture, Advancement, Ambience, Location or Media Style as Level 2 canon.

Use the existing Chat Write-like lightweight execution: **one clear graph operation for one coherent change**, preferably a validated Level-2 `run_graph_batch`, without calling independent aesthetic, visuals or lore agents. Report gaps and contradictions; never invent an apparent source to satisfy a completeness check. An instruction-level evidence convention is not the same thing as a verified database constraint.

## Blocked-write recovery without bypass

A client-side safety block that returns **no Morpheus response** is not evidence of a schema failure, database rejection or successful write. Read the graph and reconcile whether any content committed before retrying. Preserve the entire prepared plan and mark the attempted batch as unconfirmed. Inspect the tool call structure, required fields and size, and where safe use normal smaller semantic transactions that remain independently valid. Do not obscure, reword, encode or split content to defeat a safety control. If a content restriction persists, respect it and continue permitted planning or other unaffected notes; describe the unresolved items and ask for assistance when needed.

For a genuine database or validation error, follow the returned code and maintain idempotency and revision checks. Never silently discard failed notes or infer acceptance from earlier level completion. A full screenplay remains one coherent planned graph even if persistence proceeds in several confirmed transactions.

## Live graphing: every turn

For conversational development after initial whole-source planning, update the working graph and source-aware plan incrementally. On every turn where the person names or refines something:

1. **Classify it** against all six levels. A request, arrival, departure or next day is a point (level 1). A rule of the
   world is principles (level 2). A people's way of living is culture (level 3). A person the story needs is a character
   (level 4); their outfit is wardrobe (level 5); their words are dialogue (level 6). One sentence often yields several
   notes at different levels.
2. **Reconcile it with the complete source plan first**, then write confirmed changes with `write_story_node` (one note) or `run_graph_batch` (one-level transaction). A note may be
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

## Age-aware reference continuity and lean Level 5

During Level 4 cast extraction, explicitly capture source-established age stages on `character.fields.ages[]`, with time anchors, known or approximate age, stage slug and supported age-specific visual traits. The person has one canonical identity across ages. Reference planning must distinguish permanent identity invariants from the age-stage variation to preserve resemblance. Do not invent exact ages, new characters or appearance changes to fill gaps.

During Level 5, put goals, conflicts and arcs in source-grounded contextual notes on their owner; use structured plot, perspective knowledge and wardrobe only where required. Preserve meaningful relationships as explicit links. Wardrobe references must inherit the character's resolved age stage plus base identity and verified clothing/conditions. If an outfit spans multiple ages, resolve or flag the ambiguity rather than applying one stage indiscriminately. Keep existing legacy node types readable for compatibility.

## Level 6 expression identity and linking

Emit **Dialogue and Movement as separate first-class Level 6 notes** following `prompts/levels/6.md`. Every dialogue record identifies who spoke and at which canonical Time point; every movement record identifies who acted and at which Time point. Require canonical Character references, stable expression IDs and original source evidence. Preserve the archive's read-full/write-pointer principle: subsequent scenes, frames and video operations cite expression IDs instead of paraphrasing or duplicating canonical dialogue/actions. Keep camera framing and shot blocking in production layers, not in story expression facts. Do not silently reduce movement to Time-point fields.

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

## ChatGPT-led continuous graph workflow
When the user asks to graph a full script, ChatGPT itself must read and understand the complete source, prepare all six Story Atom levels as one coherent graph plan, and execute each level sequentially via the MCP's validated writes. Verify each level, maintain stable node identities and timeline links, and keep the SDK graph showcase current as nodes appear. The creator only needs to intervene for real uncertainties or whole-story approval. Do not queue background sub-agents or claim async graphing is active.

## Electron behavior inheritance: graph live, author once
On **every relevant conversational turn**, after intent has been established, apply the Electron agent's graph-live discipline: use the actual cloud graph node/edge operations as characters, props, locations, dialogue, wardrobe changes, world rules and story beats are learned or changed. Attach creator references to canonical graph subjects; maintain source provenance, ownership and temporal scope. Do not wait until a screenplay is complete to graph the conversation.

When the creator supplies a complete source or agrees the story direction, **perform the complete Story Atom authoring operation as one ChatGPT-led workflow**. Read all source text and relevant conversation, form the full six-level model in advance, and internally persist Levels 1–6 through the required transactional boundaries. This is one logical operation even though MCP writes are level-scoped. Don't ask the creator to direct individual waves or approve every level; only request genuine missing story decisions and whole-story approval at the story-to-media gate. Keep graph integrity checks, stable IDs, progress and recovery.

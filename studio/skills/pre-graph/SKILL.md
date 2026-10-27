---
name: pre-graph
description: Builds a project's minimum viable graph (MVG) through Story Atom - Time Graph, then Graph Binding Round 1 (one parallel wave) and Round 2 (one pass).
type: skill
status: active
tags: [studio, pregraph, story-atom, mvg]
relatedTo: [graph-note, add-source]
---

# pre-graph

## What it does
Turns a project's source text into its minimum viable graph (MVG). Step one is Time Graph (time points, characters, locations, props). Step two is Graph Binding: one Round 1 wave that groups the nodes and resolves mentions and location parents, then one Round 2 pass for dialogue, action and wardrobe. The migration candidate supports an opt-in Story Atom-owned build through `story_atom_pregraph_start` and `story_atom_run`; the legacy local `runPregraph` path remains available while the adapter is reviewed. There is no second pipeline.

## When to use it
- A new project has source text and needs its first complete graph.
- An existing project has time points but no MVG yet.
- Do not use it to add a scene to a graph that already has an MVG. Use `add-source` for that, and `graph-note` for notes and corrections.
- Chat wiring (current): the chat tool `build_graph` (`studio/tools.mjs:228`) calls `ctx.startPregraph` (`tools.mjs:240`), which is `chatCtx` at `studio/server.mjs:468-469` with `approved: false`. The run waits for the person's Approve press (`POST /studio-api/pregraph/:id/approve`, `server.mjs:378`) and does not start before it.
- Story Atom-owned adapter: set `STUDIO_GRAPH_ENGINE_OWNER=story_atom` to route the approved run through Story Atom's owner-scoped start tool and read its durable run status. This path makes no local engine call. Leave the setting unset to use the existing runner until the API fixture round trip and migration review are accepted. Studio cancellation is not available for a running Story Atom-owned run yet; its delete route refuses rather than reporting a false cancellation.

## Inputs
- Entry descriptor `PRE_GRAPH` (`studio/skills/pre-graph/index.mjs:5`). Exactly one of:
  - `project_id`: string, pattern `^project_[a-z0-9_]{1,160}$`, an existing Story Atom project.
  - `name` and `text`: a new project. `name` is 1 to 160 characters, `text` is at least 1 character.
  - `additionalProperties: false`.
- Operator HTTP route (`POST /studio-api/pregraph`, `studio/server.mjs:351`) also takes `stage1_only` and `sample` (a local sample name, only when `STUDIO_SAMPLES_DIR` is set). These are not in the chat descriptor.
- `preGraph()` (`index.mjs:28`) also takes `client` (Story Atom MCP client acting as the person, required), `report`, `record`, `signal`, `config`, `stage1Only` and `run` (a test seam). `source` is passed through but ignored: the run always reads time-point text from Story Atom (`pregraph.mjs:496`).

## Outputs
- What changes in the graph: Time Graph writes time points, characters, locations and props through Story Atom. Binding writes:
  - identity links: `born_from` for characters, `same_as` for other kinds;
  - time-scoped `refers_to` links for resolved mentions, with an evidence line on the mention node;
  - location parents (`parent`, one per place);
  - owners `spoken_by`, `done_by`, `involves`, `worn_by`;
  - time-of-day readings.
- What the caller gets back: `preGraph()` resolves to `{ project, mvg, done, status, result }` (`index.mjs:34`).
  - `mvg` is true when a report event of type `mvg` was seen (`index.mjs:32`).
  - `status` (`index.mjs:22`) is one of `done`, `needs_repair`, `stage1_done`, `blocked`, `stopped`.
  - The route adds `failed` (a thrown error, `server.mjs:341-342`), `running`, `awaiting_approval`, `declined` and `expired`.
- Records written through `record`: `model` (one per model call), `stage1_summary`, `stage1_submit`, `prevalidate`, `binding_write`, `binding_error`, `binding_loop` (rows R0, R1, R2), `binding_loops_done`, `mvg`.

## How to run it
One entry call: `preGraph({ client, project })` in `studio/skills/pre-graph/index.mjs`. Binding is the default. For the HTTP route the call is:

```
POST /studio-api/pregraph
{ "project_id": "project_example" }
```

The route starts the run at once (`server.mjs:351-354`, `startPregraph` default `approved = true`, `server.mjs:265`). Poll `GET /studio-api/pregraph/:id` (`server.mjs:375`) for status and the last events. The chat path calls `startPregraph` with `approved: false` (`server.mjs:469`). It waits for `POST /studio-api/pregraph/:id/approve` (`server.mjs:378`), and an unapproved run lapses after 30 minutes (`server.mjs:251`). `DELETE /studio-api/pregraph/:id` (`server.mjs:386`) aborts a run.

## Conversation-driven operation
For the chat agent. The person never sees the route, the run or the level names. You run this skill from what they say.

**Triggers**
- "Here's my script", or a script pasted or attached for a new project.
- "Story first": an idea, a title, a mood, a song or audio, or a few sentences with no story yet. The chat agent writes the treatment with the person first (`studio/chat-skills/story-first.md`): feedback, revision, then approval ("yes build it", "approved"). Only then `build_graph` with the approved treatment as `text` and its title as `name`.
- "Build the graph" or "start the graph" for an existing project that has no MVG yet.
- Not this skill: a new scene added to a project that already has an MVG (add-source), and any note or correction about a built graph (graph note).

**The call**
- Chat tool `build_graph` (`studio/chat-tools/pre-graph.mjs`) is the only chat tool that starts this skill. It takes these fields from the conversation:
  - Script attached in this chat: `attached: true`. `name` is optional; the attachment's name is used when it is missing.
  - Pasted script or approved treatment for a new project: `name` (1 to 160 characters) and `text` (as pasted or approved), required together. Missing one fails with `name_and_text_required`.
  - `text` under 150 words (an idea, not a story) is never built: the call returns `status: needs_treatment`, `tell: null` and starts no run. Write the treatment with the person first.
  - Existing project: `project_id` only, or nothing when a project is open.
- The chat starts the run unapproved (`ctx.startPregraph` with `approved: false`, `server.mjs:579-580`). `build_graph` returns `run_id`, `project_id`, `status: awaiting_approval` and `tell`. Nothing runs until the person presses Approve on the card (`POST /studio-api/pregraph/:id/approve`, `server.mjs:389`). An unapproved run expires after 30 minutes (`server.mjs:261`). The model has no approve field and cannot press it.
- Progress: `build_graph_status` with that `run_id` returns `status`, `counts` (only what the run carries) and `tell`. Its `status` is the run status described under Outputs.

**What to tell the user** (use the `tell` text the tool returns; plain words; no run ids, project ids, levels or file names)
- Start (`awaiting_approval`): "Your story is ready. Press Approve on the card to build the graph for <name>."
- Running: "The graph for <name> is being built. Meanwhile, let's work on the details." Then keep interviewing from the script (create-cover, answers held); never narrate steps.
- Done (`done`): "The graph for <name> is ready." When `counts` is present, add "It has N scenes, M characters, K places." Offer to look up characters or places with `graph_find`.
- Decision needed (`stopped`, `blocked`, `needs_repair`, `stage1_done`, `failed`): "The build stopped before it finished. Do you want me to try again?" A retry is `build_graph` with `project_id`, and it needs a new Approve.
- Expired: "The approval window closed, so nothing was built. Do you want me to ask again?"
- Declined (`declined`): "The build was declined, so nothing was built."
- Too short (`needs_treatment`, `tell` is null): say nothing about a build. Write the treatment with the person (`story-first`), then build only after their approval.

**Background work stays silent.** The Investigator, ripples, binding rounds and the graph note autostart after the MVG (`server.mjs:348-349`) are never narrated to the person. Tell them only the statuses above.

## What runs inside
Each step below names the model and reasoning effort it uses.

0. **Story Atom reads.** Cursor walk with `story_atom_next`, time-point count from `story_atom_projects`, texts from `story_atom_source` in batches of 96 (`pregraph.mjs`, Stage 1 block).

1. **Time Graph (Stage 1).** Model `gpt-6-luna` (`CONFIG.stage1Model`, `pregraph.mjs:26`), reasoning effort `low` (`CONFIG.stage1Effort`, `pregraph.mjs:29`, env `PREGRAPH_STAGE1_EFFORT`), verbosity `low`, max tokens 700 per time point (`pregraph.mjs:39`, `stage1MaxTokens x points`, `pregraph.mjs:438-439`). Batches of 2 time points per call (`pregraph.mjs:36`). Every call runs in one wave (`parallel` 0, `pregraph.mjs:34`). A failed call gets at most 2 attempts (`stage1Call`, `pregraph.mjs:424`). Prompt `time_graph.md` when the Story Atom definitions load; otherwise the inline fallback. Presence and owners are then written by `writePresence` and `writeOwners` in `time-graph-owners.mjs` (`pregraph.mjs:636-637`), with no model call.

2. **Binding Round 1 (`runRound1`, `studio/skill/binding.mjs:1329`).** One `Promise.all` wave. Every call runs at reasoning effort `high` (`binding.mjs:475`) on model `gpt-6-luna` (`CONFIG.repairModel`).
   - **Names first** (`codeMerges`, `binding.mjs`; rules in `merge-rules.mjs`): name families, short forms, surnames and named place fragments are merged in code, then ONE merge check call per kind (characters, locations) may split a member out. Merged members leave the list. Prompt `binding_mergecheck.md`.
   - **Characters, locations** (`runChunkedRow` with `resolveOnce`): ONE call holds the whole list; the model reads the source through `read_slices` (characters up to 8 rounds, places 2: the places call already carries each place's evidence, `listEvidence`). Prompts `binding_characters.md`, `binding_locations.md`.
   - **Props** are not bound: they keep the Time Graph's nodes and links.
   - **Time of day** (`todRow`): one call; each change holds until the next.
   - **Mentions** (`mentionRow`, `mentions.mjs`): chunks of 12 (`MENTION_CHUNK`), one call per chunk. Each mention gets a source window of 150 words (`WINDOW`, `mentions.mjs:30`). A mention is a pronoun or a vague description (`mentionClass`, `mentions.mjs:38`). Prompts `binding_mentions_characters.md` and `binding_mentions_locations.md`.
   - **Writes after the wave**, in this order: character groups (`writeCharacterGroups`, `binding.mjs:767`), location same-as facts, time-of-day readings, mention writes (`writeMentions`, `mentions.mjs:163`), location parents (`writeLocationParents`, `binding.mjs:1260`), then `markUnresolved` (`mentions.mjs:242`).
   - Row `R1` is emitted after the writes.

   **Location pyramid (v4b), all in the same Round 1 calls:**
   - *Name cleanup in code, no model call.* `canonicalKey` (`binding.mjs:1022`) case-folds the name, removes an `INT.`/`EXT.` prefix and a `- NIGHT`-style time-of-day suffix, and trims punctuation. Non-slash names with the same key form one family (`nameFamilies`, `binding.mjs:1049`). The fullest name is canonical; the others are written as same_as. A slash name `A / B` makes B a child of candidate parent A.
   - *Slash and possessive name evidence.* `nameEvidenceOf` (`binding.mjs:916`) matches the parent part of a slash name or a possessive name to existing places. A slash-named place is never a container.
   - *Node-chain evidence.* A possessive parent such as "JULIE'S BATHROOM" in "Julie's House" counts only with a node chain, built in code (`chainFor`, `binding.mjs:932`).
   - *Context window.* `locationEvidence` (`binding.mjs:1001`) gives each location its `context` (`contextAt`, `binding.mjs:969`) and a `wide` window. `NARROW` is 150 words, about 200 tokens (`binding.mjs:851`). `WIDE` is 300 words, about 400 tokens (`binding.mjs:852`). It is used only where the narrow window names no other place. Mention calls get the same window (`locationWindow`, `mentions.mjs:103`).
   - *Sub-places are children.* `splitSubPlaces` (`binding.mjs:1084`) with `isSubPlace` (`binding.mjs:1038`) and `SUB_PLACE_WORDS` (`binding.mjs:1030`) moves a same_as proposal into a `part_of` parent candidate when one place is a part of the other (booth, kitchen, stairs and similar). The sub-place is never merged as same_as.
   - *Exactly one parent.* `planPyramid` (`binding.mjs:1112`) ranks candidates per place by votes, then evidence words. The first candidate with verbatim evidence, a resolvable parent and no cycle wins. The rest are kept as text on the node. A place that already has a parent keeps it. No self-parent or cycle (`planPyramid`, `binding.mjs:1168`). A new parent place is created only when its name is in the time-point text (`parentEnv`, `binding.mjs:1194`).

3. **Binding Round 2 (`runRound2`, `binding.mjs:1578`).** One pass, also at effort `high`:
   - *Dialogue and action* (`stretchRow`, `binding.mjs:1451`): stretches of 40 time points (`STRETCH`), one call each. Prompts `binding_dialogue.md` and `binding_action.md`.
   - *Wardrobe* (`runChunkedRow`, round 2): chunks of 60, one call each, one reconcile call when there is more than one chunk. Prompts `binding_wardrobe.md`, `binding_reconcile.md`.
   - Writes: `worn_by` levels first, then the semantic facts (`spoken_by`, `done_by`, `involves`, `worn_by`) from a fresh read.
   - Row `R2` is emitted.

4. **MVG marker.** `binding_loops_done` is recorded, then `mvg` with `ms_round1`, `ms_round2` and `ms_total` (`binding.mjs:1642-1646`).

5. **Closeout.** Empty submits walk Story Atom's cursor with no model call (`pregraph.mjs:647-656`). Story Atom's remaining jobs (cleanup, l5_pass, living stage) then run one `gpt-6-luna` call each at effort `repairEffort` = `high`, max 32768 tokens (`pregraph.mjs:662-666`, `CONFIG.repairMaxTokens` at `pregraph.mjs:40`). These run after the MVG and are not part of it.

Binding has no loops. There is one Round 1 and one Round 2. The only retry inside binding is a call that does not parse, retried up to 3 times (`ATTEMPTS`, `binding.mjs:22`). Binding never sends a retire, delete, remove, rename or split form (`FORBIDDEN`, `binding.mjs:380`).

### Mentions (pronouns and vague descriptions)
- A mention is resolved only when `refers_to` names a named node of the same kind, the evidence is non-empty and `status` is not `unresolved` (`writeMentions`, `mentions.mjs:163`).
- A resolved mention gets a time-scoped `refers_to` link and an evidence notes line. A mention node whose every time point refers to one identity is absorbed: `born_from` for characters, `same_as` for other kinds.
- A mention still open after Round 1 is not given a field. It gets a notes line instead (`markUnresolved`, `mentions.mjs:242-250`):
  - `unresolved: true (time points: ...)` for every kind;
  - for characters also `role: extra (background character at ...; the text does not show who this is)`. The field is `role` and the value is `extra`. Only the value `extra` is used; a character that is not proven is never marked as a main character.

## Rules it keeps
- **Evidence only.** A link needs a verbatim quote in the cited moment or a neighbour (`planPyramid` calls the `evidenceIn` check, `binding.mjs:1157`). A quote window must name the child (`namesIn` check, `binding.mjs:1159`).
- **One writer per project.** One active run per person (`pregraphActive`, `server.mjs:246`; a second start gets 409 `pregraph_already_running`, `server.mjs:271`). Story Atom is the single graph store, and the run writes through its forms only.
- **No invented nodes.** A parent place is created only when its name is in the time-point text (`binding.mjs:1194`). Mentions with no evidence become text, never links.
- **Extras tagged `role: extra`.** Open character mentions are marked as above; they are not removed.
- **Nothing dropped.** Nothing is deleted, renamed or split (`FORBIDDEN`, `binding.mjs:380`). Anything that does not fit a field lands as notes text on the node. Losing parent candidates stay as text.

## Errors and what they mean
Coded errors from this skill and its route:
- `invalid_request` (`index.mjs:29-30`): no `client`, or an empty `project`. The caller marks the run failed.
- 403 `pregraph_not_allowed` (`server.mjs:270`): the person is not in `STUDIO_PREGRAPH_USERS`.
- 409 `pregraph_already_running` (`server.mjs:271`): the person has an active run.
- 413 `source_too_long` (`server.mjs:281`, `server.mjs:288`): the source is over `STUDIO_PREGRAPH_MAX_WORDS` (default 60000) or `STUDIO_PREGRAPH_MAX_CHARS` (default 600000). An existing project is estimated at 25 words per time point.
- Status `failed` (`server.mjs:341-342`): a thrown error that was not guarded. The first `readGraph` in Round 1 is an example.
- Status `blocked` (`pregraph.mjs:553`, `:570`, `:595`): a Stage 1 job names unknown time points, or a submit is refused.
- Status `expired`: an unapproved run lapsed after 30 minutes (`server.mjs:251`).
- `binding_error` (record, `binding.mjs:512-514`): a binding step threw. The step is logged and the run continues with an empty result.
- `graph_note_autostart_failed` (`server.mjs:338`): the Graph Note autostart failed after `mvg`.

**Known caveat.** `mvg` still fires after a guarded failure (`binding.mjs:1644-1645`). `mvg` means both rounds ran to the end, not that every write landed. Before treating the MVG as complete, check that there are zero `binding_error` rows.

**Resume.** A `project_id` run continues from Story Atom's current job. If the project is already past Stage 1, Stage 1 is skipped and binding runs again over the current graph. Re-running binding on a bound project is not verified: notes lines are de-duplicated, but re-added `refers_to` and semantic links have not been checked.

## Proof
Execution proof: pending (Loop Lead chain proof)

Project name, time points, characters, locations placed, extras, and wall time are filled in by the Loop Lead after the fresh Julie run through `preGraph` / `POST /studio-api/pregraph`.

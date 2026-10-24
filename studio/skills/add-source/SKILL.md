---
name: add-source
description: Adds new source to an existing project. Story Atom appends the new text as time points, the pre-graph (Time Graph, then Graph Binding) runs on those new time points only, and the result goes to the Graph Note inbox as a source so the postman sorts it to the levels.
type: skill
status: active
tags: [studio, add-source, pre-graph, graph-note, story-atom, directive-62]
relatedTo: [pre-graph, graph-note]
---

# add-source

## Purpose
A user adds more source to a project that already has its minimum viable graph (MVG). The new part must get its time points built, with cast, location and time of day filled, without touching what exists. This skill runs the proven pre-graph on the new part only, then hands the result to the Graph Note mesh (directive 62). It is the third Studio skill, after `pre-graph` and `graph-note`.

## Entry point
- Module: `studio/skills/add-source/index.mjs`. Exports `ADD_SOURCE` (descriptor, chat-facing contract) and `addSource` (function).
- Signature: `addSource({ client, project, text, name, loop, report, record, signal, poll, pregraphConfig, run })`.
  - `client.call(name, args)` is required: the Story Atom MCP client, acting as the person. Missing client, empty `project` or empty `text` throws `invalid_request`.
  - `loop` is the project's Graph Note mesh (`GraphNoteMesh`). Optional: without it nothing is posted and `inbox` is `null`.
  - `poll` = `{ tries, pollMs }` (default 60 and 2000 ms): how long to wait for the new time points to show in Story Atom's graph read.
  - `pregraphConfig` and `run` pass through to `preGraph` (`run` is a test seam).
- Descriptor `ADD_SOURCE`: `input_schema` takes `project_id` (pattern `^project_[a-z0-9_]{1,160}$`), `text` (required) and an optional `name`. `additionalProperties: false`.
- Operator HTTP routes (`studio/server.mjs`):
  - `POST /studio-api/add-source/:project` with `{text, name?}`: starts the run in the background and answers `{project, id, status: 'running'}`. Same allowlist as the pre-graph (`STUDIO_PREGRAPH_USERS`), same word and character caps, same project ownership check. One active run per person, shared with the pre-graph in both directions. The word cap counts the project's current size (25 words per time point) plus the new text. Refused with `409 graph_note_running` while the Graph Note mesh is running.
  - `GET /studio-api/add-source/:project`: the run's state (`status`, `result`, the latest `events`), owner only.
  - `DELETE /studio-api/add-source/:project`: cancels the run (owner only). The pre-graph stops at its next call and the source is not posted to the inbox.

## Inputs
- `project_id`: an existing Story Atom project that has its MVG.
- `text`: the added part only. Story Atom cuts it into time points.
- `name` (optional): a name for the added source, carried to the inbox item.
- Environment: the same provider settings as the pre-graph (`PREGRAPH_PROVIDER`, `PREGRAPH_STAGE1_MODEL`, `PREGRAPH_REPAIR_MODEL`, effort and token settings, see `pre-graph/SKILL.md`). Binding runs at `PREGRAPH_STAGE2_MODE` default `binding`.

## Outputs
- `addSource` resolves to `{ project, new_time_points, status, done, mvg, inbox }`.
  - `new_time_points`: the ids Story Atom appended for this text, in order. They continue the sequence after the last existing id.
  - `status`, `done`, `mvg`: the pre-graph outcome (`status` is `done`, `needs_repair`, `stage1_done`, `blocked` or `stopped`).
  - `inbox`: the Graph Note inbox id (`inbox_N`) of the posted source, or `null` when no loop was given.
- Mesh inbox item: `{kind: 'source', text, name?, time_points: [new ids]}`. The postman reads the `time_points` as pointers and does not re-add the source. Each level receives only its pieces (directive 55h).
- Events (`report`): `add_source_time_points` (the new ids), then the pre-graph's own events (`stage1`, `progress`, `binding_loop`, `mvg`, `done`).

## Phases
1. Read the project's time points (`story_atom_graph`) and remember their ids.
2. `story_atom_add_source {project_id, text}`. A refused call throws `add_source_failed`.
3. Poll the graph read until new time points appear (`tries` x `pollMs`). None appear: throws `add_source_no_time_points`, and nothing is posted.
4. Pre-graph on the new part only: `preGraph` with `scope` = the new ids and `stage2Mode: 'binding'`.
   - Time Graph (Stage 1) follows Story Atom's cursor. The cursor serves the new time points, and Stage 1 reads texts from the job's first time point onward. Existing time points get no call.
   - Binding (`runBinding`, `scope` set) works on the scope. Mentions, time of day readings, dialogue and action stretches and wardrobe owners outside the scope are not written. Groups are written only when they touch the scope. Existing characters and locations stay as candidates and identities, so a new mention can link to them by id.
   - Story Atom's remaining jobs (cleanup, L5 pass, living stage) run after Binding, as in a normal pre-graph. Those are Story Atom's own jobs and are not scoped by this skill (see the caveat below).
5. Post the source to the mesh inbox with the new ids. The postman sorts it to the levels; the Investigator handles any flags.

## How to run
1. Tests: `node --test studio/skills/add-source/index.test.mjs` (fake Story Atom, fake mesh, fake pre-graph runner).
2. HTTP: `POST /studio-api/add-source/:project` with `{"text": "..."}`. Poll `GET /studio-api/add-source/:project` until `status` is `done`.
3. Direct: `addSource({ client, project, text, loop })`.

## How to verify
- Only the new text reaches Story Atom: the single `story_atom_add_source` call carries exactly that text.
- Ids continue: `new_time_points` all sort after the last existing id.
- Old time points unchanged: their id, text and order before and after are equal (hash compare on the proof).
- Cast, location and time of day on the new time points: read the new time points' nodes (`story_atom_graph`, `presence`/`location`/`time_of_day` fields and `spoken_by`, `involves`, `positioned_at` links).
- Binding rows: the `binding_loop` rows carry the scope's counts; `binding_error` rows must be absent.
- Mesh: the inbox receipt shows the `source` with its `time_points`; the postman's `deliveries` show one fragment per level.

## Known caveats
- Story Atom's remaining jobs after Binding (cleanup, L5 pass, living stage) are Story Atom's own whole-project jobs. This skill does not scope them. The proof checks that old time points are untouched; any change they make to old nodes will show in that check.
- `mvg` still means "both rounds ran", not "every write landed" (see `pre-graph/SKILL.md`). Check `binding_error` rows.
- The Graph Note mesh must not be running while add-source runs (directive 55b: Binding and the specialists never run together). The route refuses with `409` instead of queuing.
- `story_atom_add_source` on a project that is not yet done is Story Atom's own rule; the skill does not work around it.

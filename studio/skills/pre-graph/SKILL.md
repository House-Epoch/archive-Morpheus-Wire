---
name: pre-graph
description: Builds a project's minimum viable graph (MVG) through Story Atom - Time Graph, then Graph Binding Round 1 (one parallel wave) and Round 2 (one pass).
type: skill
status: active
tags: [studio, pregraph, story-atom, mvg]
relatedTo: [graph-note]
---

# pre-graph

## Purpose
Turns a project's source into the minimum viable graph (MVG). A thin wrapper over `runPregraph` (`studio/pregraph.mjs:498`) in binding mode. There is no second pipeline. Binding lives in `studio/skill/binding.mjs` (`runBinding`, :1102); the Round 1 mention calls live in `studio/skill/mentions.mjs`.

## Entry point
- Module: `studio/skills/pre-graph/index.mjs`. Exports exactly `PRE_GRAPH` (descriptor, :6) and `preGraph` (function, :28).
- Signature: `preGraph({ client, project, source, report, record, signal, config, stage1Only, stage2Mode = 'binding', run })`.
  - `client.call(name, args)` is required: the Story Atom MCP client, acting as the person. Missing client or empty `project` throws `invalid_request` (:29-30).
  - `source` is accepted and passed through, but ignored: runPregraph always reads the time-point text from Story Atom (`pregraph.mjs:496`).
  - `report(event)` and `record(entry)` default to no-ops. `signal` is an AbortSignal. `config` defaults to `CONFIG` (`pregraph.mjs:22`). `stage1Only` stops after Stage 1 (`pregraph.mjs:638`). `stage2Mode` defaults to `'binding'` (:28). `run` is a test seam.
- Descriptor `PRE_GRAPH` (`index.mjs:5`, chat-facing contract): `input_schema` takes `project_id` (pattern `^project_[a-z0-9_]{1,160}$`) or `{name, text}`, with `additionalProperties: false`. It does not include `stage2_mode`, `stage1_only` or `sample`. Those exist only on the HTTP route (see Inputs).
- Operator HTTP routes (`studio/server.mjs`): `POST /studio-api/pregraph` (:351), `GET /studio-api/pregraph/:id` (:375), `POST /studio-api/pregraph/:id/approve` (:378), `DELETE /studio-api/pregraph/:id` (:386). `POST /studio-api/pregraph/sample` is a Stage 1 measurement and is not part of this skill.

## Inputs
- Project: `project_id` (existing project) OR `{name, text}` (new project; the route calls Story Atom `story_atom_start` first, `server.mjs` startPregraph).
- Route body extras: `stage2_mode` (must be in `STAGE2_MODES`, `server.mjs:267`), `stage1_only`, `sample` (a local sample name, only when `STUDIO_SAMPLES_DIR` is set).
- Route limits: person must be in `STUDIO_PREGRAPH_USERS`; one active run per person; new source capped by `STUDIO_PREGRAPH_MAX_WORDS` (default 60000) and `STUDIO_PREGRAPH_MAX_CHARS` (default 600000); an existing project is held to the same word cap, estimated at 25 words per time point (`server.mjs` startPregraph).
- Env (`studio/pregraph.mjs:22-44`):
  - Provider: `PREGRAPH_PROVIDER` (`replicate` default, or `openai`); key `REPLICATE_API_TOKEN` or `OPENAI_API_KEY`; `OPENAI_BASE_URL`.
  - Models: `PREGRAPH_STAGE1_MODEL` and `PREGRAPH_REPAIR_MODEL`, both default `gpt-6-luna`.
  - Effort and sizes: `PREGRAPH_STAGE1_EFFORT` (default `low`), `PREGRAPH_REPAIR_EFFORT` (default `high`), `PREGRAPH_STAGE1_BATCH` (default 2 time points per call), `PREGRAPH_PARALLEL` (default 0 = all calls at once), `PREGRAPH_STAGE1_MAX_TOKENS` (default 700 per time point), `PREGRAPH_REPAIR_MAX_TOKENS` (default 32768).
  - Mode: `PREGRAPH_STAGE2_MODE`, default `binding` (`pregraph.mjs:32`; the fallback in `runPregraph` is also `binding`, `pregraph.mjs:640`). Other values: `cloud`, `cloud-parallel`, `proposed4` (`STAGE2_MODES`, `stage2-modes.mjs:11`). The route and chat runs take this default unless the route body sets `stage2_mode` (`server.mjs:296`, `CONFIG.stage2Mode` fallback).
  - `GRAPH_NOTE_AUTOSTART=0` turns off the Graph Note autostart.
  - Binding effort: `config.bindingEffort ?? 'high'` (`binding.mjs:465`). No env var sets it, and `CONFIG` has no such key, so every binding call runs at `high` (VERIFIED by grep of the repo).

## Outputs
- `preGraph` resolves to `{ project, mvg, done, status, result }` (`index.mjs:34`).
  - `mvg` is true when a report event of type `mvg` was seen (`index.mjs:32`).
  - `status` (`index.mjs:22`): `done`, `needs_repair`, `stage1_done`, `blocked` or `stopped`.
- Route run status (`server.mjs:335`): the same five, plus `failed` (a thrown error, :342), `running`, `awaiting_approval`, `declined` (DELETE while awaiting, :390) and `expired` (unapproved for 30 minutes, :251).
- MVG marker: the `mvg` report event and record, emitted by `runBinding` after Round 2 (`binding.mjs:1123-1124`). It is preceded by `binding_loops_done` (`binding.mjs:1120-1121`). Its fields are `ms_round1`, `ms_round2` and `ms_total`.
- Records written through `record`: `model` (one per model call), `stage1_summary`, `stage1_submit`, `stage2_mode_done`, `stage2_closeout`, `prevalidate` (`binding.mjs:401`), `binding_write` (`binding.mjs:442-452`), `binding_error` (`binding.mjs:502-505`), `binding_loop`, `binding_loops_done`, `mvg`.

## Phases
0. Story Atom reads: `story_atom_next` loop, `story_atom_projects` (time-point count), `story_atom_source` (texts in batches of 96) (`pregraph.mjs` runPregraph, Stage 1 block).
1. Time Graph (Stage 1). `stage1Call` (`pregraph.mjs:424`), batches of `stage1Batch` (2) time points (`pregraph.mjs:470`), all calls in one wave (`parallel` 0). Model `gpt-6-luna`, effort `low`, `maxTokens` = 700 x points, verbosity low. Prompt: `time_graph.md` through `timeGraphTier1` when the Story Atom definitions load (`pregraph.mjs:430`). If they do not, the legacy inline `STAGE1_PROMPT` is used (`pregraph.mjs:54`). Then `writePresence` and `writeOwners` (`time-graph-owners.mjs`) write through Story Atom; that file makes no model call (VERIFIED by grep).
2. Binding Round 1 (`binding.mjs:816`). One `Promise.all` wave:
   - characters, locations, props: `runChunkedRow` (`binding.mjs:562`). Chunks of 60 nodes (`CHUNK`, :13). Each chunk is doubled, two identical calls compared (`resolveDoubled`, :515-525). A tie-break call runs on disputed nodes (:548). More than one chunk gets one reconcile call, not doubled (:590). Prompts: `binding_characters.md`, `binding_locations.md`, `binding_props.md`; tie-break `binding_tiebreak.md`; reconcile `binding_reconcile.md`.
   - time_of_day (`todRow`, `binding.mjs:612`): doubled (:621), then a tie-break on disputed time points (:640). Prompts: `binding_time_of_day.md`, `binding_tiebreak.md`.
   - Mentions, characters and locations (`mentionRow`, `mentions.mjs:114`): chunks of 12 mentions (`MENTION_CHUNK`, :28), one call per chunk, not doubled. Each mention gets a source window of about 150 words (`WINDOW`, :29) and the named nodes present in it. Prompts: `binding_mentions_characters.md`, `binding_mentions_locations.md`. A mention is a pronoun or a vague description (`mentionClass`, :37).
   - Writes after the wave, in this order: character groups (`writeCharacterGroups`), location and prop same-as facts, time_of_day readings, mention writes (`writeMentions`, `mentions.mjs:128`), location parents (`writeLocationParents`, `binding.mjs:978`, called at `binding.mjs:1096`), then `markUnresolved` (`mentions.mjs:207`).
   - Mention rule: resolved only when `refers_to` names a named node of that kind, the evidence is non-empty and `status` is not `unresolved` (`mentions.mjs:142-144`). Resolved mentions get time-scoped `refers_to` links plus an evidence notes line. A mention node whose every time point refers to one identity is absorbed: `born_from` for characters (:190), `same_as` for other kinds (:195).
   - Location parents (directive 59, the pyramid): the Round 1 location grouping, tie-break and location mention answers return `parents` (node, parent, evidence, time point; `PARENT_DESC`, `binding.mjs:44`; grouping answer form `answerFormat`, `binding.mjs:86`; mention `parent` fields for locations only). Their candidates are collected at `binding.mjs:1067` (mention candidates from `mentionParentCands`, `mentions.mjs:128`). No extra calls.
   - Directive 64 evidence (every place, same Round 1 call, no extra rounds, `locationEvidence`, `binding.mjs`): each location carries `name_evidence` (slash and possessive name parts matched to existing places by `nameEvidenceOf` / `nameMatches`; slash-named places are never containers), `context` (`contextAt`: the places and characters present at its moments and at +/-2, plus their notes; `pickIdx` keeps at most three moments) and `wide` (`WIDE` window, about 600 tokens, only where the narrow window of the moment names no other place; `windowAt`, `NARROW` is about 200 tokens). Mention calls get the same `context` and `wide` (`locationWindow`, `mentions.mjs`). A parent that is one of the name matches is evidenced by that name part (`nameEvidence` in `parentEnv`).
  - Directive 65 name cleanup in code, no model call: `canonicalKey` (case-fold, INT./EXT./INT/EXT. prefix and `- NIGHT`-style time-of-day suffix removed, punctuation trimmed). Non-slash location names with the same key are one family (`nameFamilies`): the fullest name is canonical, the other members are left out of the model row and written as same_as. `familyStats` reports the families before (literal names) and after (key). A slash name 'A / B' is child B with parent candidate A (name evidence).
  - Sub-places are children, not copies (`splitSubPlaces`, `isSubPlace`, called in `runRound1`): a same_as proposal between places whose keys differ, where one is a part of the other (its name is named in the other's slash or possessive name, or its head word is a part word in `SUB_PLACE_WORDS`: booth, kitchen, stairs, sidewalk, ...), is written as a parent candidate `part_of` the bigger place with the group's evidence, and removed from the same_as group. The prompt says the same (`binding_locations.md`, DO NOT MERGE line).
  - Pyramid rules (`planPyramid`, `binding.mjs:844`): one parent per place (`planPyramid` keeps the candidate with most votes, then most evidence words; losers are text on their node). No cycles and no self-parent (`binding.mjs:895-896`). A place that already has a parent keeps it. A claim from a node merged into another place (`same_as`) is text, never that place's parent. No evidence, or a quote that is not verbatim in the cited moment or a neighbour, stays top level (`evidenceIn`, `binding.mjs:947`). The quote window must also name the child: its name or a name merged into it, at least half its significant words (`namesIn`, `binding.mjs:934`; refusal text 'the quote window does not name the place' at `binding.mjs:889`). A new parent place is created only when its name is in the time point text (`parentEnv.resolve`, `binding.mjs:922`), one node per name, with `born_from` from the child's allowed parents. Each winner is one `parent` value written through `story_atom_change` (`writeLocationParents`, `binding.mjs:978`), with the evidence line on the node; the write row is `binding_write` stage `binding_1_parents`.
   - Still-open mentions get notes text, not fields: `unresolved: true (time points: ...)`, and for characters also `role: extra (background character at ...)` (`mentions.mjs:214-215`).
   - Row `R1` is emitted after the writes (`binding.mjs:1110`).
3. Binding Round 2 (`runRound2`, `binding.mjs:1056`). One pass:
   - dialogue and action: `stretchRow` with stretches of 40 time points (`STRETCH`, :14), each doubled and tie-broken (:944). Prompts: `binding_dialogue.md`, `binding_action.md`.
   - wardrobe: `runChunkedRow` with round 2, doubled (`binding.mjs:1023-1034`). Prompt: `binding_wardrobe.md`.
   - Writes: wardrobe `worn_by` levels first, then semantic facts (`spoken_by`, `done_by`, `involves`, `worn_by`) from a fresh read.
   - Row `R2` is emitted (`binding.mjs:1114`).
4. MVG: `binding_loops_done`, then `mvg` (`binding.mjs:1120-1123`).
5. After the binding stage (`pregraph.mjs` closeout): empty submits walk Story Atom's cursor, with no model calls (`pregraph.mjs:647-656`). Then Story Atom's remaining jobs (cleanup, l5_pass, living_stage) run one `gpt-6-luna` call each at effort `high`, max 32768 tokens (`pregraph.mjs:658` onward). These come after the MVG and are not part of it.

No loops: one Round 1 and one Round 2 (OVERRIDE 8 = directive 58; `binding.mjs:1097`). A call that does not parse is retried up to 3 times (`ATTEMPTS`, `binding.mjs:20`, :469). That is the only retry in binding.

## Failure and resume
- Every binding step runs under `guard` (`binding.mjs:502`). A thrown step is logged as `binding_error` and the run continues with an empty result.
- KNOWN CAVEAT (VERIFIED, lead-accepted): `mvg` still fires after a guarded failure (`binding.mjs:1123`), so `mvg` means both rounds ran to the end, not that every write landed. A run can report `mvg` and `done` with `binding_error` rows present. Check the `binding_error` and `binding_write` rows before treating the MVG as complete. Callers that need a clean MVG must gate on zero `binding_error` rows.
- Errors that are not guarded propagate. Examples: the first `readGraph` in Round 1 (`binding.mjs:817`) and `runStage2Mode` itself. The route then reports `failed` (`server.mjs:341`).
- Stage 1: a job that names unknown time points, or a refused submit, stops the run as `blocked` (`pregraph.mjs` runPregraph). A failed Stage 1 call makes at most 2 attempts (`stage1Call` loop, `pregraph.mjs:433`) and then records an empty answer for its time points.
- Submit `INTERNAL_ERROR` or a lost answer: watch the cursor for 90 s, or 900 s for a lost answer, then resubmit once (`pregraph.mjs`, `submit`).
- Auth errors: wait for a fresh session for up to `STUDIO_SESSION_WAIT_MS` (default 6 hours) before failing (`server.mjs` callWithSession).
- Abort: DELETE on a running run aborts it and the run ends `stopped`.
- Resume: a `project_id` run continues from Story Atom's current job. If the project is already past Stage 1, Stage 1 is skipped and binding runs again over the current graph (`pregraph.mjs`, `job.stage === 'extract'` check).
- INFERRED, not tested: re-running binding on a bound project is safe. Notes lines are de-duplicated (`hasNote`, `mentions.mjs` markUnresolved), but re-added `refers_to` and semantic links were not checked.
- Graph Note autostart: after a run with `stage2_mode === 'binding'` (the default) reports `mvg` (`server.mjs:337`). A failure is reported as `graph_note_autostart_failed` (:338).

## How to run
1. Tests: `node --test studio/skills/pre-graph/index.test.mjs`.
2. Direct: `preGraph({ client, project })`. Binding is the default here.
3. HTTP: `POST /studio-api/pregraph` with `{project_id}` or `{name, text}`. No `stage2_mode` is needed: the run uses binding by default (`PREGRAPH_STAGE2_MODE` unset, `server.mjs:296`). The route starts the run at once (`server.mjs:351-354`). Poll `GET /studio-api/pregraph/:id` for status and the last 8 events.
4. Chat path: `startPregraph` with `approved: false` (`server.mjs:467-468`) gives status `awaiting_approval`; the chat forwards no `stage2_mode`, so the run is binding by default. Only `POST /:id/approve` launches it (`server.mjs:378-385`). An unapproved run lapses after 30 minutes (`server.mjs:251`).

## How to verify
- There is no "health row" in the code. `/studio-api/health` (`server.mjs:168`) reports provider and model status only. Verify with the record stream instead.
- A clean binding run has: `binding_loop` rows R0, R1, R2 in that order; a `binding_loops_done` record; an `mvg` record with `ms_round1`, `ms_round2`, `ms_total`; and no `binding_error` rows.
- `binding_loop` columns (`mentions.mjs:266-278`, `loopCounts` :236): `project`, `loop`, `round`, `label`, `character_nodes`, `location_nodes`, `character_identities`, `location_identities`, `pronoun_nodes_total`, `pronoun_nodes_open`, `vague_nodes_total`, `vague_nodes_open`, `mentions_total`, `mentions_open`, `links` (`refers_to`, `same_as`, `born_from`, `parent`), `merges` (per link type), `merges_total`, `changed`, `owners` (`dialogue`, `action`, `wardrobe`, each `with`/`total`/`pct`), `unresolved_extras`, `unresolved_locations`, `wall_ms`, `at`. R1 also has `mentions`.
- `binding_write` columns (`binding.mjs:442-452`): `stage`, `round`, `written`, `rejected`, `rejected_sample`, `errors`, `skipped`, `identity`, `prevalidate_skipped`, `notes_written`, `reasons`, `unresolved`, `decision`.
- `binding_loops_done` (`binding.mjs:1120`): `r1_loops`, `r2_loops`, `marked`, `unresolved_extras`, `unresolved_locations`.
- Stage 1: `stage1_summary` (`pregraph.mjs`), and one `model` row per call with `stage: 'stage1'`.
- The table tool `_loop/tools/loops-table.mjs` named in earlier notes is not in this repo (`git ls-files` finds nothing). Do not depend on it.

## Writes policy
Nothing is dropped and no write is refused. Anything that does not fit a field lands as text in the node's notes. Nothing is deleted, renamed or split (`binding.mjs:370`, FORBIDDEN). Identities are linked (`born_from` for characters, `same_as` for other kinds). Owners are `spoken_by`, `done_by`, `involves` and `worn_by`. Mentions are time-scoped `refers_to`.

## Prompts
Single source of truth, `studio/skill/prompts/`:
- Time Graph: `time_graph.md`.
- Binding base: `binding_characters.md`, `binding_locations.md`, `binding_props.md`, `binding_time_of_day.md`, `binding_dialogue.md`, `binding_action.md`, `binding_wardrobe.md`.
- Binding variants: `binding_tiebreak.md`, `binding_reconcile.md`.
- Round 1 mentions: `binding_mentions_characters.md`, `binding_mentions_locations.md`.
Loaded through `loadPrompt` (`schema.mjs:321`) and `tier1For` (`binding.mjs:101-110`).

## Graph Note autostart
Binding is the default for both the route and chat, so after a run reports `mvg` the server starts the Graph Note loop for the project unless `GRAPH_NOTE_AUTOSTART=0` (`server.mjs:337`). Because `mvg` can fire after a guarded failure, check for `binding_error` rows first (see Failure and resume). A failure is reported as `graph_note_autostart_failed`.

## How Chat Lead wires it
- A chat tool calls `startPregraph` through `chatCtx`. It must start the run with `approved: false` (status `awaiting_approval`). Only the person's `POST /:id/approve` launches it, and an unapproved run lapses after 30 minutes.
- Default, verified: `chatCtx` forwards only `project_id`, or `name` and `text` (`server.mjs:467-468`). `state.stage2_mode` is then `undefined ?? CONFIG.stage2Mode` (`server.mjs:296`), which is `binding`. The chat therefore runs binding with no change to `server.mjs`. Pass `stage2_mode` only to choose another mode.
- Direct callers of `preGraph()` get `binding` by default (`index.mjs:28`).

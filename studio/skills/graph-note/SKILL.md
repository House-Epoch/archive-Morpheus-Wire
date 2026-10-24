---
name: graph-note
description: Grows a project graph after the MVG with a postman and six parallel level specialists (L1-L6, medium effort); accepts notes, added sources and corrections, and returns a receipt for each.
type: skill
status: active
tags: [studio, graph-note, story-atom, postman, level-specialists, directive-55, directive-57]
relatedTo: [pre-graph]
---

# graph-note

## Purpose
After the minimum viable graph (MVG) exists, the graph grows level by level through the six levels (`LEVEL_NAMES`, `studio/skill/graph-note.mjs:14`): L1 Root Atoms, L2 Story Foundations, L3 World and Events, L4 Entities and Narratives, L5 Narrative Development, L6 Expression. User notes, added sources and corrections can arrive at any time; each gets a receipt.

The skill is a thin wrapper:
- `studio/skills/graph-note/index.mjs`: the entry (descriptor and `graphNote()`).
- `studio/skill/graph-note-mesh.mjs` (`GraphNoteMesh`, directive 55): the default engine, a postman plus six specialists.
- `studio/skill/graph-note.mjs` (`GraphNoteLoop`, sequential): the older engine, selected by `GRAPH_NOTE_MODE=sequential`. Shared Story Atom access and model ask live in `GraphNoteBase` (`graph-note.mjs:337`).

## Entry points
- Module `studio/skills/graph-note/index.mjs`. Exports exactly `GRAPH_NOTE` (descriptor, `index.mjs:4`) and `graphNote` (function, `index.mjs:30`).
- Signature: `graphNote(loop, { action, text, name, id })`. `loop` is a `GraphNoteMesh` or `GraphNoteLoop`. A missing loop or an action outside the list throws Error code `invalid_request` (`index.mjs:27`, `:31`).
- Actions (`index.mjs:26`):
  - `start` and `resume`: return `loop.start()` (`index.mjs:32`). The mesh's `start()` is idempotent (`graph-note-mesh.mjs:174`).
  - `status`: awaits `loop.ready`, returns `loop.status()` (`index.mjs:33`).
  - `note`, `source`, `correction`: need a non-blank `text`, else `invalid_request` (`index.mjs:42`). A `correction` on a loop without `receipt()` (the sequential loop) throws Error code `unsupported_kind`, HTTP status 400 (`index.mjs:44`). Otherwise calls `loop.inbox({kind, text, name?})` and returns `{ id }` (`index.mjs:45`). `name` is forwarded only when it is a string.
  - `receipt`: `id` must match `/^inbox_\d+$/` (`index.mjs:35`). Awaits `loop.ready`. A loop without `receipt()` gives `invalid_request` (`index.mjs:37`). An unknown id gives Error code `not_found` (`index.mjs:39`).
- Descriptor `GRAPH_NOTE` (`index.mjs:4`): `input_schema` with `project_id` (pattern `^project_[a-z0-9_]{1,160}$`), `action` (enum of the seven actions), `text` (minLength 1), `name` (maxLength 200), `id` (pattern `^inbox_\d+$`); `required: [project_id, action]`; `additionalProperties: false`. Its `output` string (`index.mjs:20-24`) lists the status, receipt, pointer, unplaced and ripple shapes and the error codes.
- `GraphNoteLoop.inbox` itself (`graph-note.mjs:516-518`) still refuses a correction with a plain Error (`invalid_inbox_item`); the coded refusal is in `index.mjs:44`, which runs before it.

### HTTP routes (`studio/server.mjs`)
All four go through `graphNoteFor(person, project)` (`server.mjs:402`), which checks in order:
1. A held loop for the project belongs to the same person, else 404 `not_found` (`:404`).
2. The person's email is in `STUDIO_PREGRAPH_USERS`, else 403 `pregraph_not_allowed` (`:405`).
3. The provider key is set (`providerReady`), else 503 (`:406-407`).
4. Story Atom opens the project, else 404 (`:408-409`).
5. Time points times 25 words must not exceed `STUDIO_PREGRAPH_MAX_WORDS` (default 60000), else 413 `source_too_long` (`:410`).

| Method | Path | Body | Success response (status 200) |
|---|---|---|---|
| POST | `/studio-api/graph-note/:project/start` | none | status view (below), after `graphNote(loop, {action:'start'})` (`server.mjs:427-432`) |
| GET | `/studio-api/graph-note/:project` | none | status view; runs `status` only, it does not start (`server.mjs:433-438`) |
| POST | `/studio-api/graph-note/:project/inbox` | `{kind: 'note'\|'source'\|'correction', text, name?}` | `{ id }` (`server.mjs:439-447`) |
| GET | `/studio-api/graph-note/:project/receipt/:id` | none | the receipt object (`server.mjs:448-454`) |

- Inbox body checks: `kind` must be `note`, `source` or `correction` (`server.mjs:442`); `text` a non-blank string, else 400 `invalid_request` (`:442`). A `correction` in sequential mode is 400 `unsupported_kind` (`server.mjs:443`). `text.length` above `STUDIO_PREGRAPH_MAX_CHARS` (default 600000) is 413 `source_too_long` (`server.mjs:444`).
- Receipt id not matching `inbox_N` gives 400 (`server.mjs:450`). Unknown id gives 404 (`server.mjs:453`).
- Status view = the status object plus `events`, the last 30 events in mesh mode (`server.mjs:426`; events kept up to 400, `:413`).
- Errors: the route sends `{ error: message }` with `error.status` or 500 (`server.mjs:163-165`). So a full inbox arrives as HTTP 429 with `error: 'inbox_full'`, because the mesh error carries `status: 429` (`graph-note-mesh.mjs:204`). The route wrapper reads `error.status` only; the code is not sent.

## Inputs
- `project_id` (`^project_[a-z0-9_]{1,160}$`), validated by `projectParam` (`server.mjs:484`).
- `action`: start | resume | status | note | source | correction | receipt.
- `text`: required for note, source, correction. Max `STUDIO_PREGRAPH_MAX_CHARS` on the route.
- `name`: optional, for a source; kept to 200 characters (`graph-note-mesh.mjs:206`).
- `id`: `inbox_N`, required for receipt.
- Source items are read by Story Atom: the postman batch calls `story_atom_add_source` for a source without time points (`graph-note-mesh.mjs:436-438`, `graph-note.mjs:440-460`). The run is polled up to 60 times, 2 s apart (`graph-note.mjs:444`); it fails with `add_source produced no new time points` if none appear. A failed source is recorded as `source_failed` and its text is sent instead (`graph-note-mesh.mjs:437`).

## Outputs
### Status (mesh) — `GraphNoteMesh.status()`, `graph-note-mesh.mjs:216-228`
`{ project, mode: 'mesh', started, running, settled, running_levels[], max_parallel, postman: {running, items[]}, postbox: [{id, type}], inboxes: {L1..L6: [{item, type, depth, delivery?}]}, completed: [{level, at, items, added, updated, links, converted, bounced, notes_written}], failed: [{level|'postman', at, error, items: [item ids]}], receipts: [...], runs, last_error }`
- `running` = at least one task is in flight (`_tasks.size > 0`, `:220`).
- `settled` = no task in flight AND the postbox and all six inboxes are empty (`:220`, `_hasWork` at `:170`). The postman being idle follows from no task being in flight.
- `inboxes[L][].delivery` is the delivery id `dl_N` (`:218`).

### Receipt — `GraphNoteMesh.receipt(id)`, `graph-note-mesh.mjs:214`
`{ id, kind, seq, at, status, deliveries: [...], ripples: [...], applied_at, receipt: <text>, unplaced?: [...] }`
- `status`: `queued` (on creation, `:207`) -> `routed` (first delivery, `:337`) -> `applied_rippling` (every delivery settled, a ripple or change report still in flight; not final) -> `applied` (every delivery and every ripple applied or capped; final). `failed` (final) is set as soon as the deliveries settle when a delivery or ripple has failed. The transitions are in `_checkReceipts` (`:349-368`). `failed` is also set when the postman gives up on a batch (`:412`).
- A delivery (`deliveries[]`): `{ id: 'dl_N', level, fragment, status, applied, at, pointer, via? }` (`:336`).
- A ripple (`ripples[]`): `{ id, level, from_level, fragment, status, applied, at, depth, pointer }` (`:322`). `id` is `null` when the ripple is capped (`:315`).
- Delivery status values in code: `queued` (`:336`), `running` (`:547`), `applied` (`:575`), `failed` (`:583`), `bounced` (`:626`). Ripple status values: `queued`, `running`, `applied`, `failed`, `capped` (`:315`).
- `pointer` for a direct item: `{ item, part, of, spans }` (`:328`). `spans[k]` is `[start, end]` of fragment line k in the item text, or `null` if the line is not verbatim (`spansOf`, `:34-46`). For a ripple: `{ item, from_level }` (`:309`).
- `unplaced: [{from_level, level, text}]` is set when an item was forwarded more than `hopsMax` times (`:599`).
- `receipt` text is rebuilt on every change to `applied_rippling`, `applied` or `failed` (`:291`, `:292-301`). A rippling receipt reads "Deliveries applied. Ripples still in flight: L5 running. Not applied yet." (or "changes not yet routed"); the others end "Applied at <time>." or "Failed at <time>.": "<Kind> inbox_N (seq, at) was routed to L.. . L<n> <status>: <applied text>. Ripples: .... Applied|Failed at <time>."

### note / source / correction
`{ id }`, e.g. `inbox_3` (`graph-note-mesh.mjs:205-211`). Ids are per project (`user_seq`).

### Errors (coded)
- `invalid_request` (400): bad input, from `index.mjs:27` and `server.mjs:442`.
- `unsupported_kind` (400): a correction on the sequential loop, `index.mjs:44`, `server.mjs:443`.
- `inbox_full` (429): the open receipts (queued, routed or applied_rippling) reach `inboxMax`; `graph-note-mesh.mjs:203-204`. The mesh's own error; it reaches HTTP as 429 through `error.status`.
- `not_found` (404): unknown receipt id, `index.mjs:39`, `server.mjs:453`.

### Events
Reported through `report({type: 'graph_note', event, ...})` (`graph-note.mjs:338`). Mesh events (all grep-verified):
- Intake: `inbox_added {item, kind}` (`graph-note-mesh.mjs:209`).
- Postman: `postman_start {items}` (`:435`); `postman_answer {run, call, deliveries, none}` (`:462`); `postman_failed {items, error}` (`:466`, `:472`); `postman_fallback {item, levels}` (`:478`); `postman_retry` or `postman_capped {items, tries, error}` (`:415`); `postman_done {items, deliveries}` (`:490`); `source_failed {item, error}` (`:437`); `change_settled {item, level}` (`:485`).
- Routing: `delivered {item, level, depth, type}` (`:323`, `:339`); `capped {item, level, depth, origin_notes}` (`:316`); `bounced {item, level, to}` with `to` = `postman` or `L4_information` (`:630`, `:633`); `converted {level, to_level, kind, origin_notes}` (`:607`); `unplaced {level, to_level, origin_notes, text}` (`:600`).
- Specialists: `specialist_start {level, items, running_levels}` (`:551`); `specialist_done {level, items, running_levels, added, updated, links}` (`:589`); `specialist_failed {level, error}` (`:584`); `change_report {level, changed, origin_notes}` (`:571`).
- Receipts and settle: `receipt_applied {id, status}` (`:366`), `receipt_rippling {id, status}` when the status becomes `applied_rippling` (`:366`); `settled {}` (`:255`); `task_failed {task, error}` (`:250`).
- The sequential loop uses different names (`level_start`, `level_done`, `inbox_failed`, `inbox_requeued`, `graph-note.mjs:619-755`).

## Design (mesh, the default)
- Flow: postbox -> postman (`graph_note_postman`) -> six level inboxes -> specialists `graph_note_L1` .. `graph_note_L6`, running in parallel (`graph-note-mesh.mjs:1-9`, `_pump` at `:238-244`).
- Postbox: user notes, sources and corrections, plus change reports and bounces from specialists (`_post`, `:273-278`).
- Postman batch: the whole postbox is taken as one batch after a window of `postmanWindowMs` = 1500 ms (`:18`, `:386-387`). Each item is split per level and each fragment goes to each level it belongs to (`:481-486`, `_deliver` `:306-341`).
- Postman re-send: an item with no delivery (change reports excepted) is re-sent once with `must_deliver` (`:467-474`). Still none: the item is delivered to every candidate level, `_fallbackLevels` (`:379-383`, `:475-479`). A hinted level (`hint_level`) is used alone.
- Bounce: a specialist can bounce an item that is not its own (`:622-636`). The first bounce goes back to the postman. A second bounce becomes a correction for L4 information (`hint_level: 4`, `:632`). Full-pass and ripple items are not bounced (`:624`). In the postman's routing, a bounced item is never sent back to the bouncing level when another level exists (`:483`).
- Write ownership: a specialist writes only nodes of its own level's kinds (`:639-643`, `:645-646`). Content it does not own is forwarded as a correction for the owning level (`_forward`, `:593-608`).
- Ripples: after a specialist writes, it posts a `change_report` (`:569-572`). The postman delivers it to dependent levels as ripples (`_deliver`, `:308-324`). Caps: `rippleCap` = 2 per origin note per level (`:18`, `:311`); `rippleDepth` = 3 (`:312`). A full pass counts as one origin with cap 1 (`:311`). A ripple over the cap is recorded as `capped` on the receipt (`:314-318`).
- Full pass: `start()` queues one `full_pass` item in each of the six inboxes (`:178-181`). For a level with more than `PART_SIZE` (120) nodes of one kind, the level is cut into parts of 120 per kind, one model call per part (`:513-527`, `graph-note.mjs:16`).
- Latest note wins: `set_description` and `set_fields` replace the value (`graph-note-mesh.mjs:74-75`). `resolveReplacements` keeps the highest `seq` per field (`:108-123`). The node holds only the current value; no "Earlier version" line is written (`:686-691`; test `graph-note-mesh.test.mjs:386`). Earlier values stay in Story Atom's node versions (directive 57): INFERRED, the code does not read node versions.
- Concurrency: model calls run in parallel. Specialist writes are serialized by one write lock, `_locked` (`:168`, used in `:565`). The postman's `add_source` runs outside that lock (`:436-438`).
- Receipts: a receipt is `applied` only when no direct item carrying its id is pending, every delivery is settled, no item carrying its id is still in the postbox, the postman, an inbox or a running batch (a change report, ripple or correction counts too), and every ripple is applied or capped (capped counts as final). While a ripple or change report is still in flight it is `applied_rippling`. A failed delivery or ripple makes it `failed` once the deliveries settle (`_checkReceipts`, `:349-368`).

## Limits and knobs
Defaults are `MESH_DEFAULTS` (`graph-note-mesh.mjs:18`); `config` can override each key.

| Knob | Default | Where |
|---|---|---|
| `postmanWindowMs` (batch window) | 1500 ms | `:18`, `:386-387` |
| `rippleCap` (per origin note per level) | 2 | `:18`, `:311` |
| `rippleDepth` | 3 | `:18`, `:312` |
| `postmanTries` (postman retry cap; then `failed`, receipt `failed`) | 3 | `:18`, `:402-414` |
| `hopsMax` (forwards before `unplaced`) | 3 | `:18`, `:598` |
| `inboxMax` (open receipts queued, routed or applied_rippling; then throws `inbox_full`, 429) | 50 | `:18`, `:203-204` |
| `timePointsPerNode` / `timePointsMax` (time points cited to a specialist) | 12 / 80 | `:18`, `:520` |
| `graphNotePartSize` (nodes per kind per full-pass part) | 120 (`PART_SIZE`) | `graph-note.mjs:16`, `graph-note-mesh.mjs:527` |
| `effort` | `medium` | `:18`, `:264` |
| `config.graphNoteEffort` (wins over `effort`) | server: env `GRAPH_NOTE_EFFORT`, default `medium` | `server.mjs:420` |
| `GRAPH_NOTE_MODE` | `mesh`; `sequential` selects `GraphNoteLoop` | `server.mjs:399` |
| `GRAPH_NOTE_AUTOSTART` | on; `0` turns off the autostart after an `mvg` report | `server.mjs:337-338` |
| `addSourceTries` / `addSourcePollMs` | 60 / 2000 ms | `graph-note.mjs:444` |

Retries on a model call (`_askModel`, `graph-note.mjs:395-410`): one retry on a transport error. If reasoning uses the whole output budget with no answer, one more call at double `maxTokens`. So one ask can make up to three model calls. A postman batch makes at most two asks (`:451-461`).

## Model and effort per call
- Provider: `CONFIG.provider` (`pregraph.mjs:23`, env `PREGRAPH_PROVIDER`, default `replicate`). The caller is `callModel` from `pregraph.mjs:162` (`server.mjs:22`, `:420`).
- Model: `config.repairModel` = env `PREGRAPH_REPAIR_MODEL`, default `gpt-6-luna` (`pregraph.mjs:27`). Used by every mesh call (`graph-note.mjs:399`).
- Effort: `medium` by default in mesh (`server.mjs:420`). Each call sends it as `reasoning_effort` (`pregraph.mjs:168`, `:209`). The sequential loop defaults to `xhigh` (`server.mjs:418`, `graph-note.mjs:564`).
- Max output tokens: `repairMaxTokens` = env `PREGRAPH_REPAIR_MAX_TOKENS`, default 32768 (`pregraph.mjs:40`).

| Call (stage) | Prompt (Tier 1) | Caller | Scope |
|---|---|---|---|
| `graph_note_postman` | `studio/skill/prompts/graph_note_postman.md` + level map | `_postmanBatch`, `:442-465` | once per batch, plus one re-send for missing deliveries |
| `graph_note_L1` .. `graph_note_L6` | `studio/skill/prompts/graph_note_specialist.md` with `{{LEVEL}}` and `{{LEVEL_NAME}}` filled (`graph-note-mesh.mjs:86`) | `_runSpecialist`, `:560-564` | one call per body: one for an item batch, one per part for a full pass |

- Each specialist and postman call is a tiered call with Tier 1 static per call type (`meshTier1s`, `:91-95`), Tier 2 the roster (`meshRoster`, `:97-100`), Tier 3 the batch view (`_itemsView` `:495-505`, `_affectedBody` `:507-524`, `_fullBodies` `:526-540`).
- Legacy prompts `graph_note_level.md` and `graph_note_inbox.md` are used by the sequential loop only (`graph-note.mjs:133`, `:138`).
- The Tier 1 texts are loaded by `loadPrompt` (`skill/schema.mjs:321`).

## Persistence, restart and resume
- State file: `<root>/<FILE_DIR or .data>/graph-note/<project>.mesh.json` (`server.mjs:46`, `:416`, `:421`), where `<root>` is the folder that contains `studio/`. The sequential loop writes `<project>.json` in the same folder (`server.mjs:419`).
- Writes: `fileStateStore` writes a temp file and renames it (`graph-note.mjs:320-327`). Saves are queued in order (`_save`, `graph-note-mesh.mjs:163-167`).
- On load (`_load`, `:148-162`): a level batch that was running goes back to the front of its inbox; the postman's batch goes back to the postbox; receipts' `running` deliveries become `queued`.
- Resume on its own (added): after the restore, `_load` pumps the restored work when any is pending (`if (this._hasWork()) this._pump()`, `graph-note-mesh.mjs:161`). Pending work means the postbox or a level inbox (ripples are inbox items). A state with nothing pending is not pumped. The first-time full pass and the retry of failed batches still need `start()`.
- Where the resume happens: the mesh object is built on the first route call for that project (`server.mjs:402-421`). So after a process restart, the work resumes on the first request for that project (any of the four routes). There is no boot-time scan, because building the mesh needs the person's Story Atom session (`server.mjs:408`, `:415`). A boot-time sweep would need a stored session, which the code does not keep. This is a limit, reported to the lead.
- `start()` after the first time: failed batches are requeued once each (`retried` flag, `:183-190`); failed postman batches are restored with fresh try counts (`_restorePostmanItems`, `:424-431`). `start()` ends with `_pump()` (`:192`).
- `settled` is emitted once the queue empties (`:255`).

## How to verify
- Settled: `status().settled === true`, which means no task in flight, postbox length 0 and all six inboxes length 0 (`graph-note-mesh.mjs:220`). Also check `running_levels` is empty and `postman.running` is false.
- Applied: `receipt(id).status === 'applied'`; every delivery is `applied` or `bounced`; every ripple is `applied` or `capped`; `applied_at` is set; `receipt` text ends "Applied at ..." (`:291`, `:292-301`). A receipt in `applied_rippling` is not done yet: wait for `settled`, or for `receipt_applied` for that id. A `failed` receipt lists the failing deliveries; see `failed[]` in the status.
- Events to watch: `receipt_applied`, `receipt_rippling`, `settled`, `specialist_failed`, `postman_capped`, `task_failed`.
- Tests (no live model needed): `node --test "studio/skills/**/*.test.mjs"`, `node --test "studio/skill/*.test.mjs"` and `node --test "studio/*.test.mjs"`, with `STAGE2_SA_ROOT` set. Mesh behaviour is covered by `studio/skill/graph-note-mesh.test.mjs` (29 tests, e.g. settle at line 92, latest note wins at 186, restart at 304, postman retry cap at 532, resume-on-load and `inbox_full` after line 556). Entry contract: `studio/skills/graph-note/index.test.mjs` (17 tests, including `unsupported_kind`, the descriptor output and `applied_rippling`). Receipt status tests: `graph-note-mesh.test.mjs` (the two receipt tests at the end of the file: rippling while a ripple runs, applied once it is done; a capped ripple is final).
- Not covered by a test: the HTTP status mapping through `server.mjs` (429, 400). It is by code reading only (`server.mjs:163-165`, `:443`); the server was not started.
- Live proof of a real run (model calls, Story Atom writes, receipts) is not included in this skill; it needs the running app and was not run here.

## How the chat wires it
- Today no chat tool calls this skill: `studio/tools.mjs` has no graph-note entry, and only `server.mjs` imports `graphNote` (`server.mjs:24`, uses at `:430`, `:436`, `:446`, `:452`). The Chat Lead must add the wiring. This is an open gap, not fixed here.
- Intended flow: start or check the mesh with `start` / `status`; post the person's remarks, pasted sources and corrections with `note` / `source` / `correction`; keep the returned `inbox_N`; read the receipt to tell where the item landed and whether it was applied.
- Autostart: after pre-graph reports `mvg` in binding mode, the server calls `start()` on the mesh unless `GRAPH_NOTE_AUTOSTART=0` (`server.mjs:337-338`).
- After a restart, the first route call for the project resumes pending work (see Persistence). The Chat Lead may still call `start` or `resume` to retry failed batches.

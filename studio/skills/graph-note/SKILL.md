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
- Module `studio/skills/graph-note/index.mjs`. Exports exactly `GRAPH_NOTE` (descriptor, `index.mjs:4`) and `graphNote` (function, `index.mjs:28`).
- Signature: `graphNote(loop, { action, text, name, id })`. `loop` is a `GraphNoteMesh` or `GraphNoteLoop`. A missing loop or an action outside the list throws Error code `invalid_request` (`index.mjs:25`, `:29`).
- Actions (`index.mjs:24`):
  - `start` and `resume`: return `loop.start()` (`index.mjs:30`). The mesh's `start()` is idempotent (`graph-note-mesh.mjs:172`).
  - `status`: awaits `loop.ready`, returns `loop.status()` (`index.mjs:31`).
  - `note`, `source`, `correction`: need a non-blank `text`, else `invalid_request` (`index.mjs:40`). Calls `loop.inbox({kind, text, name?})` and returns `{ id }` (`index.mjs:41`). `name` is forwarded only when it is a string.
  - `receipt`: `id` must match `/^inbox_\d+$/` (`index.mjs:33`). Awaits `loop.ready`. A loop without `receipt()` gives `invalid_request` (`index.mjs:35`). An unknown id gives Error code `not_found` (`index.mjs:37`).
- Descriptor `GRAPH_NOTE` (`index.mjs:4`): `input_schema` with `project_id` (pattern `^project_[a-z0-9_]{1,160}$`), `action` (enum of the seven actions), `text` (minLength 1), `name` (maxLength 200), `id` (pattern `^inbox_\d+$`); `required: [project_id, action]`; `additionalProperties: false`.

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
| POST | `/studio-api/graph-note/:project/inbox` | `{kind: 'note'\|'source'\|'correction', text, name?}` | `{ id }` (`server.mjs:439-446`) |
| GET | `/studio-api/graph-note/:project/receipt/:id` | none | the receipt object (`server.mjs:447-453`) |

- Inbox body checks (`server.mjs:442-443`): `kind` must be `note`, `source` or `correction` in mesh mode (`note` or `source` in sequential mode); `text` a non-blank string, else 400 `invalid_request`; `text.length` above `STUDIO_PREGRAPH_MAX_CHARS` (default 600000), else 413 `source_too_long`.
- Receipt id not matching `inbox_N` gives 400 (`server.mjs:449`). Unknown id gives 404 (`server.mjs:452`).
- Status view = the status object plus `events`, the last 30 events in mesh mode (`server.mjs:426`; events kept up to 400, `:413`).
- Errors: the route sends `{ error: message }` with `error.status` or 500 (`server.mjs:163-165`).

## Inputs
- `project_id` (`^project_[a-z0-9_]{1,160}$`), validated by `projectParam` (`server.mjs:483`).
- `action`: start | resume | status | note | source | correction | receipt.
- `text`: required for note, source, correction. Max `STUDIO_PREGRAPH_MAX_CHARS` on the route.
- `name`: optional, for a source; kept to 200 characters (`graph-note-mesh.mjs:203`).
- `id`: `inbox_N`, required for receipt.
- Source items are read by Story Atom: the postman batch calls `story_atom_add_source` for a source without time points (`graph-note-mesh.mjs:420-422`, `graph-note.mjs:440-460`). The run is polled up to 60 times, 2 s apart (`graph-note.mjs:444`); it fails with `add_source produced no new time points` if none appear. A failed source is recorded as `source_failed` and its text is sent instead (`graph-note-mesh.mjs:421`).

## Outputs
### Status (mesh) — `GraphNoteMesh.status()`, `graph-note-mesh.mjs:213-225`
`{ project, mode: 'mesh', started, running, settled, running_levels[], max_parallel, postman: {running, items[]}, postbox: [{id, type}], inboxes: {L1..L6: [{item, type, depth, delivery?}]}, completed: [{level, at, items, added, updated, links, converted, bounced, notes_written}], failed: [{level|'postman', at, error, items: [item ids]}], receipts: [...], runs, last_error }`
- `running` = at least one task is in flight (`_tasks.size > 0`, `:217`).
- `settled` = no task in flight AND the postbox and all six inboxes are empty (`:217`, `_hasWork` at `:168`). The postman being idle follows from no task being in flight.
- `inboxes[L][].delivery` is the delivery id `dl_N` (`:215`).

### Receipt — `GraphNoteMesh.receipt(id)`, `graph-note-mesh.mjs:211`
`{ id, kind, seq, at, status, deliveries: [...], ripples: [...], applied_at, receipt: <text>, unplaced?: [...] }`
- `status`: `queued` (on creation, `:204`) -> `routed` (first delivery, `:331`) -> `applied` or `failed` (`_checkReceipts`, `:347`). Also `failed` when the postman gives up on a batch (`:396`).
- A delivery (`deliveries[]`): `{ id: 'dl_N', level, fragment, status, applied, at, pointer, via? }` (`:330`).
- A ripple (`ripples[]`): `{ id, level, from_level, fragment, status, applied, at, depth, pointer }` (`:316`). `id` is `null` when the ripple is capped (`:309`).
- Delivery status values in code: `queued` (`:330`), `running` (`:531`), `applied` (`:559`), `failed` (`:567`), `bounced` (`:610`). Ripple status values: `queued`, `running`, `applied`, `failed`, `capped` (`:309`).
- `pointer` for a direct item: `{ item, part, of, spans }` (`:322`). `spans[k]` is `[start, end]` of fragment line k in the item text, or `null` if the line is not verbatim (`spansOf`, `:34-46`). For a ripple: `{ item, from_level }` (`:303`).
- `unplaced: [{from_level, level, text}]` is set when an item was forwarded more than `hopsMax` times (`:583`).
- `receipt` text is rebuilt once the receipt is applied or failed (`:288`, `:289-295`): "<Kind> inbox_N (seq, at) was routed to L.. . L<n> <status>: <applied text>. Ripples: .... Applied|Failed at <time>."

### note / source / correction
`{ id }`, e.g. `inbox_3` (`graph-note-mesh.mjs:202-208`). Ids are per project (`user_seq`).

### Events
Reported through `report({type: 'graph_note', event, ...})` (`graph-note.mjs:338`). Mesh events (all grep-verified):
- Intake: `inbox_added {item, kind}` (`graph-note-mesh.mjs:206`).
- Postman: `postman_start {items}` (`:419`); `postman_answer {run, call, deliveries, none}` (`:446`); `postman_failed {items, error}` (`:450`, `:456`); `postman_fallback {item, levels}` (`:462`); `postman_retry` or `postman_capped {items, tries, error}` (`:399`); `postman_done {items, deliveries}` (`:474`); `source_failed {item, error}` (`:421`); `change_settled {item, level}` (`:469`).
- Routing: `delivered {item, level, depth, type}` (`:317`, `:333`); `capped {item, level, depth, origin_notes}` (`:310`); `bounced {item, level, to}` with `to` = `postman` or `L4_information` (`:614`, `:617`); `converted {level, to_level, kind, origin_notes}` (`:591`); `unplaced {level, to_level, origin_notes, text}` (`:584`).
- Specialists: `specialist_start {level, items, running_levels}` (`:535`); `specialist_done {level, items, running_levels, added, updated, links}` (`:573`); `specialist_failed {level, error}` (`:568`); `change_report {level, changed, origin_notes}` (`:555`).
- Receipts and settle: `receipt_applied {id, status}` (`:350`); `settled {}` (`:252`); `task_failed {task, error}` (`:247`).
- The sequential loop uses different names (`level_start`, `level_done`, `inbox_failed`, `inbox_requeued`, `graph_note.mjs:619-755`).

## Design (mesh, the default)
- Flow: postbox -> postman (`graph_note_postman`) -> six level inboxes -> specialists `graph_note_L1` .. `graph_note_L6`, running in parallel (`graph-note-mesh.mjs:1-9`, `_pump` at `:235-241`).
- Postbox: user notes, sources and corrections, plus change reports and bounces from specialists (`_post`, `:270-275`).
- Postman batch: the whole postbox is taken as one batch after a window of `postmanWindowMs` = 1500 ms (`:18`, `:370-371`). Each item is split per level and each fragment goes to each level it belongs to (`:465-470`, `_deliver` `:300-335`).
- Postman re-send: an item with no delivery (change reports excepted) is re-sent once with `must_deliver` (`:451-458`). Still none: the item is delivered to every candidate level, `_fallbackLevels` (`:363-367`, `:459-463`). A hinted level (`hint_level`) is used alone.
- Bounce: a specialist can bounce an item that is not its own (`:606-620`). The first bounce goes back to the postman. A second bounce becomes a correction for L4 information (`hint_level: 4`, `:616`). Full-pass and ripple items are not bounced (`:608`). In the postman's routing, a bounced item is never sent back to the bouncing level when another level exists (`:467`).
- Write ownership: a specialist writes only nodes of its own level's kinds (`:623-627`, `:629-630`). Content it does not own is forwarded as a correction for the owning level (`_forward`, `:577-592`).
- Ripples: after a specialist writes, it posts a `change_report` (`:553-556`). The postman delivers it to dependent levels as ripples (`_deliver`, `:302-318`). Caps: `rippleCap` = 2 per origin note per level (`:18`, `:305-306`); `rippleDepth` = 3 (`:306`). A full pass counts as one origin with cap 1 (`:305`). A ripple over the cap is recorded as `capped` on the receipt (`:308-312`).
- Full pass: `start()` queues one `full_pass` item in each of the six inboxes (`:176-179`). For a level with more than `PART_SIZE` (120) nodes of one kind, the level is cut into parts of 120 per kind, one model call per part (`:510-523`, `graph-note.mjs:16`).
- Latest note wins: `set_description` and `set_fields` replace the value (`graph-note-mesh.mjs:74-75`). `resolveReplacements` keeps the highest `seq` per field (`:108-123`). The node holds only the current value; no "Earlier version" line is written (`:670-675`; test `graph-note-mesh.test.mjs:386`). Earlier values stay in Story Atom's node versions (directive 57): INFERRED, the code does not read node versions.
- Concurrency: model calls run in parallel. Specialist writes are serialized by one write lock, `_locked` (`:166`, used in `:549`). The postman's `add_source` runs outside that lock (`:420-422`).
- Receipts: a receipt is applied when every direct delivery is done and no item carrying its id is still in the postbox, the postman, an inbox or a running batch (`_checkReceipts`, `:337-352`).

## Limits and knobs
Defaults are `MESH_DEFAULTS` (`graph-note-mesh.mjs:18`); `config` can override each key.

| Knob | Default | Where |
|---|---|---|
| `postmanWindowMs` (batch window) | 1500 ms | `:18`, `:370-371` |
| `rippleCap` (per origin note per level) | 2 | `:18`, `:305` |
| `rippleDepth` | 3 | `:18`, `:306` |
| `postmanTries` (postman retry cap; then `failed`, receipt `failed`) | 3 | `:18`, `:386-398` |
| `hopsMax` (forwards before `unplaced`) | 3 | `:18`, `:582` |
| `inboxMax` (open receipts queued or routed; then throws `inbox_full`) | 50 | `:18`, `:201` |
| `timePointsPerNode` / `timePointsMax` (time points cited to a specialist) | 12 / 80 | `:18`, `:504` |
| `graphNotePartSize` (nodes per kind per full-pass part) | 120 (`PART_SIZE`) | `graph-note.mjs:16`, `graph-note-mesh.mjs:511` |
| `effort` | `medium` | `:18`, `:261` |
| `config.graphNoteEffort` (wins over `effort`) | server: env `GRAPH_NOTE_EFFORT`, default `medium` | `server.mjs:420` |
| `GRAPH_NOTE_MODE` | `mesh`; `sequential` selects `GraphNoteLoop` | `server.mjs:399` |
| `GRAPH_NOTE_AUTOSTART` | on; `0` turns off the autostart after an `mvg` report | `server.mjs:337-338` |
| `addSourceTries` / `addSourcePollMs` | 60 / 2000 ms | `graph-note.mjs:444` |

Retries on a model call (`_askModel`, `graph-note.mjs:395-410`): one retry on a transport error. If reasoning uses the whole output budget with no answer, one more call at double `maxTokens`. So one ask can make up to three model calls. A postman batch makes at most two asks (`:449-458`).

## Model and effort per call
- Provider: `CONFIG.provider` (`pregraph.mjs:23`, env `PREGRAPH_PROVIDER`, default `replicate`). The caller is `callModel` from `pregraph.mjs:162` (`server.mjs:22`, `:420`).
- Model: `config.repairModel` = env `PREGRAPH_REPAIR_MODEL`, default `gpt-6-luna` (`pregraph.mjs:27`). Used by every mesh call (`graph-note.mjs:399`).
- Effort: `medium` by default in mesh (`server.mjs:420`). Each call sends it as `reasoning_effort` (`pregraph.mjs:168`, `:209`). The sequential loop defaults to `xhigh` (`server.mjs:418`, `graph-note.mjs:564`).
- Max output tokens: `repairMaxTokens` = env `PREGRAPH_REPAIR_MAX_TOKENS`, default 32768 (`pregraph.mjs:40`).

| Call (stage) | Prompt (Tier 1) | Caller | Scope |
|---|---|---|---|
| `graph_note_postman` | `studio/skill/prompts/graph_note_postman.md` + level map | `_postmanBatch`, `:426-449` | once per batch, plus one re-send for missing deliveries |
| `graph_note_L1` .. `graph_note_L6` | `studio/skill/prompts/graph_note_specialist.md` with `{{LEVEL}}` and `{{LEVEL_NAME}}` filled (`graph-note-mesh.mjs:86`) | `_runSpecialist`, `:544-548` | one call per body: one for an item batch, one per part for a full pass |

- Each specialist and postman call is a tiered call with Tier 1 static per call type (`meshTier1s`, `:91-95`), Tier 2 the roster (`meshRoster`, `:97-100`), Tier 3 the batch view (`_itemsView` `:479-489`, `_affectedBody` `:491-508`, `_fullBodies` `:510-524`).
- Legacy prompts `graph_note_level.md` and `graph_note_inbox.md` are used by the sequential loop only (`graph-note.mjs:133`, `:138`).
- The Tier 1 texts are loaded by `loadPrompt` (`schema.mjs:321`).

## Persistence, restart and resume
- State file: `<root>/<FILE_DIR or .data>/graph-note/<project>.mesh.json` (`server.mjs:46`, `:416`, `:421`), where `<root>` is the folder that contains `studio/`. The sequential loop writes `<project>.json` in the same folder (`server.mjs:419`).
- Writes: `fileStateStore` writes a temp file and renames it (`graph-note.mjs:320-327`). Saves are queued in order (`_save`, `graph-note-mesh.mjs:161-165`).
- On load (`_load`, `:148-160`): a level batch that was running goes back to the front of its inbox; the postman's batch goes back to the postbox; receipts' `running` deliveries become `queued`.
- The constructor does not start work: `_load` does not call `_pump` (`:144`, `:148-160`). Queued work runs after `start()` (`:172-190`, which calls `_pump`) or after a new `inbox()` (`:207`). A GET status does not resume.
- `start()` after the first time: failed batches are requeued once each (`retried` flag, `:181-188`); failed postman batches are restored with fresh try counts (`_restorePostmanItems`, `:408-415`).
- `settled` is emitted once the queue empties (`:252`).

## How to verify
- Settled: `status().settled === true`, which means no task in flight, postbox length 0 and all six inboxes length 0 (`graph-note-mesh.mjs:217`). Also check `running_levels` is empty and `postman.running` is false.
- Applied: `receipt(id).status === 'applied'`; every delivery is `applied` or `bounced`; `applied_at` is set; `receipt` text ends "Applied at ..." (`:288`, `:294`). A `failed` receipt lists the failing deliveries; see `failed[]` in the status.
- Events to watch: `receipt_applied`, `settled`, `specialist_failed`, `postman_capped`, `task_failed`.
- Tests (no live model needed): `node --test "studio/skills/**/*.test.mjs"` and `node --test "studio/skill/*.test.mjs"`, with `STAGE2_SA_ROOT` set. Mesh behaviour is covered by `studio/skill/graph-note-mesh.test.mjs` (24 tests, e.g. settle at line 92, latest note wins at 186, restart at 304, postman retry cap at 532).
- Live proof of a real run (model calls, Story Atom writes, receipts) is not included in this skill; it needs the running app and was not run here.

## How the chat wires it
- Today no chat tool calls this skill: `studio/tools.mjs` has no graph-note entry, and only `server.mjs` imports `graphNote` (`server.mjs:24`, uses at `:430`, `:436`, `:445`, `:451`). The Chat Lead must add the wiring.
- Intended flow: start or check the mesh with `start` / `status`; post the person's remarks, pasted sources and corrections with `note` / `source` / `correction`; keep the returned `inbox_N`; read the receipt to tell where the item landed and whether it was applied.
- Autostart: after pre-graph reports `mvg` in binding mode, the server calls `start()` on the mesh unless `GRAPH_NOTE_AUTOSTART=0` (`server.mjs:337-338`). A restart does not resume on its own (see above), so the Chat Lead should call `start` or `resume` after a restart.

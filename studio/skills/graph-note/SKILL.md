---
name: graph-note
description: Grows a project graph after the MVG with a postman and six parallel level specialists (L1-L6, medium effort); accepts notes, added sources and corrections, and returns a receipt for each.
type: skill
status: active
tags: [studio, graph-note, story-atom, postman, level-specialists, directive-55, directive-57]
relatedTo: [pre-graph, add-source]
---

# graph-note

## What it does
After the minimum viable graph (MVG) exists, the graph grows level by level through six levels (`LEVEL_NAMES`, `studio/skill/graph-note.mjs:14`): L1 Root Atoms, L2 Story Foundations, L3 World and Events, L4 Entities and Narratives, L5 Narrative Development, L6 Expression. A postman sorts each incoming note and routes it to the right level. Each level has its own specialist that writes only its own kinds of node. Every note, source or correction gets a receipt that says where it landed and whether it was applied.

## When to use it
- Right after pre-graph reports `mvg` (the server starts it automatically; see Rules and How to run).
- When the person sends a note, a pasted source or a correction for a project that already has an MVG.
- To read the status of the mesh or the receipt of an earlier item.
- No chat tool calls this skill yet (studio/tools.mjs has no graph-note entry); the Chat Lead wires it.

## Inputs
- Entry descriptor `GRAPH_NOTE` (`studio/skills/graph-note/index.mjs:4`), `additionalProperties: false`:
  - `project_id`: pattern `^project_[a-z0-9_]{1,160}$`. Required.
  - `action`: one of `start`, `resume`, `status`, `note`, `source`, `correction`, `receipt`. Required.
  - `text`: minLength 1. Required for `note`, `source` and `correction`.
  - `name`: maxLength 200, optional, for a source (kept to 200 characters, `graph-note-mesh.mjs:206`).
  - `id`: pattern `^inbox_\d+$`. Required for `receipt`.
- Entry signature `graphNote(loop, { action, text, name, id })` (`index.mjs:30`). `loop` is a `GraphNoteMesh` (default) or a sequential `GraphNoteLoop`.
- Source items: for a `source` with no time points, the postman calls `story_atom_add_source` (`graph-note-mesh.mjs:436-438`). The run is polled up to 60 times, 2 seconds apart (`graph-note.mjs:444`). If no new time points appear, the source is recorded as `source_failed` and its text is sent instead (`graph-note-mesh.mjs:437`).

## Outputs
- **Graph changes.** Level specialists add, update and link nodes of their own level through Story Atom. Ripples (changes to other levels that follow from a write) only link or update existing nodes.
- **`start`, `resume`, `status`** return the mesh status: `{ project, mode: 'mesh', started, running, settled, running_levels, max_parallel, postman: {running, items}, postbox, inboxes: {L1..L6}, completed, failed, receipts, runs, last_error }` (`GraphNoteMesh.status()`, `graph-note-mesh.mjs:216-228`).
  - `running` means at least one task is in flight (`graph-note-mesh.mjs:220`).
  - `settled` means no task in flight, an empty postbox and empty inboxes (`:220`, `_hasWork` at `:170`).
- **`note`, `source`, `correction`** return `{ id }`, for example `inbox_3`. Ids are per project (`graph-note-mesh.mjs:205-211`).
- **`receipt`** returns `{ id, kind, seq, at, status, deliveries, ripples, applied_at, receipt, held?, unplaced? }` (`GraphNoteMesh.receipt(id)`, `graph-note-mesh.mjs:214`).
  - `status`: `queued` -> `routed` -> `applied_rippling` -> `applied` (final), or `failed` (final). The transitions are in `_checkReceipts` (`graph-note-mesh.mjs:350-368`).
  - `deliveries[]`: `{ id: 'dl_N', level, fragment, status, applied, at, pointer, via? }`. Status values: `queued`, `running`, `applied`, `failed`, `bounced`.
  - `ripples[]`: `{ id, level, from_level, fragment, status, applied, at, depth, pointer }`. Status values: `queued`, `running`, `applied`, `failed`, `capped`. A capped ripple has `id: null`.
  - `pointer`: for a direct item `{ item, part, of, spans }`, where `spans[k]` is `[start, end]` of fragment line k in the item text, or null if not verbatim (`spansOf`, `graph-note-mesh.mjs:34-46`). For a ripple `{ item, from_level }`.
  - `unplaced: [{from_level, level, text}]` is set when an item has been forwarded more than `hopsMax` times (`graph-note-mesh.mjs:599`).
  - `held`: ripple content that was not written (see Rules).

## How to run it
One entry call: `graphNote(loop, { action, text, name, id })` in `studio/skills/graph-note/index.mjs`. Over HTTP (`studio/server.mjs`):

```
POST /studio-api/graph-note/project_example/start
POST /studio-api/graph-note/project_example/inbox   { "kind": "note", "text": "..." }
GET  /studio-api/graph-note/project_example/receipt/inbox_3
```

- `POST /studio-api/graph-note/:project/start` (`server.mjs:427`), `GET /studio-api/graph-note/:project` (`server.mjs:433`, status only, does not start), `POST /studio-api/graph-note/:project/inbox` (`server.mjs:439`), `GET /studio-api/graph-note/:project/receipt/:id` (`server.mjs:448`).
- The status view is the status object plus the last 30 events in mesh mode (`server.mjs:426`).
- `start` and `resume` are idempotent (`graph-note-mesh.mjs:174`).

## Conversation-driven operation
For the chat agent. Read this before you answer any note, correction or detail about the story. The person never sees the route, the mesh or the levels.

**Triggers**
- A detail the person adds, such as "Rosa is Julie's cousin".
- A correction, such as "That's wrong, the bathroom is in Julie's house".
- Any other correction or detail about the story, characters, places, relationships or tone, for a project that already has an MVG.
- Not this skill: a new scene or new pages for an existing graph (add-source, the third Story Atom skill).

**The call (wired: chat tool `graph_note`)**
- `graph_note` with `action: "note"`, `text` (the person's words, unchanged) and `kind`: `correction` when the person says the graph is wrong ("that's wrong ...", "no, X is not Y"); `note` (the default) for a new detail. The result gives `accepted` and `note_id`.
- `graph_note` with `action: "receipt"` and `id` (the `note_id` from the note): the outcome of that one note.
- `graph_note` with `action: "status"`: how many of the person's notes are waiting, applied or failed. `action: "start"` begins the loop. `project_id` defaults to the open project.
- A new scene or new pages are not a note: use `add_source`. Never use `add_source` to record a note.

**What to tell the user**
- After a note is accepted: say "Noted.", then call `graph_find` for the same name in the same turn. Tell only what that read shows: changed, or "I couldn't change that yet." Never promise a later check. End the reply with one question.
- A correction about what a node is ("that is not a character, it is Mr. Grant"): send it with `kind: "correction"` and the person's words unchanged, nothing else. After its receipt, call `graph_find` for that name and tell only what the graph shows: renamed, or still there. If it is still there, say plainly that it could not be changed yet.
- When the person asks, or on a later turn, call `receipt` (`changed` says whether the story changed): applied with a write, "Added."; applied with no write, "That note did not change the story. Do you want me to try saying it another way?"; held or unplaced parts add "Part of it needs a closer look."; queued, routed or applied_rippling, "Still working on that."; failed, "That didn't land. Do you want me to send it again?"
- Never say a change is made, sent or in the story unless a tool result in this turn says so; "Added." only when `changed` is true.
- Questions: this skill never ends a reply without a question. The chat asks exactly one specific question per reply, on the same thread or the next gap in the story.

**Background work stays silent.** The Investigator (background repair watcher inside this skill), ripples, the postman and the level specialists are never narrated. The person hears only the receipt outcomes above.

## What runs inside
- **Postbox and postman.** Notes, sources, corrections, change reports and bounces go into the postbox (`_post`, `graph-note-mesh.mjs:273-278`). The postman takes the whole postbox as one batch after a 1500 ms window (`postmanWindowMs`, `graph-note-mesh.mjs:18`, `:386-387`). Each item is split per level and each fragment goes to each level it belongs to (`_deliver`, `graph-note-mesh.mjs:307`).
  - Model: `gpt-6-luna` (`config.repairModel` = env `PREGRAPH_REPAIR_MODEL`, default `gpt-6-luna`, `pregraph.mjs:27`; used by every mesh call through `graph-note.mjs:399`).
  - Reasoning effort: `medium` (`MESH_DEFAULTS.effort`, `graph-note-mesh.mjs:18`; the server sets `graphNoteEffort` from env `GRAPH_NOTE_EFFORT`, default `medium`, `server.mjs:420`).
  - Prompt: `graph_note_postman.md` with the level map (`graph-note-mesh.mjs:83`).
  - An item with no delivery is re-sent once with `must_deliver` (`graph-note-mesh.mjs:467-474`). If it still has none, it goes to every candidate level (`_fallbackLevels`, `graph-note-mesh.mjs:380`).
- **Six level specialists** `graph_note_L1` .. `graph_note_L6`, running in parallel (`_pump`, `graph-note-mesh.mjs:238-244`; `_runSpecialist`, `:543`).
  - Model and effort as the postman. Prompt `graph_note_specialist.md` with `{{LEVEL}}` and `{{LEVEL_NAME}}` filled (`graph-note-mesh.mjs:86`).
  - One call per item batch. A full pass is cut into parts of 120 nodes per kind (`PART_SIZE`, `graph-note.mjs:16`; `_fullBodies`, `graph-note-mesh.mjs:526`).
  - Specialists write under one write lock (`_locked`, `graph-note-mesh.mjs:168`). Model calls run in parallel.
- **Bounce and forward.** A specialist can bounce an item that is not its own (`graph-note-mesh.mjs:622-636`). The first bounce goes back to the postman. A second bounce becomes a correction for L4 information (`hint_level: 4`, `:632`). Content a level does not own is forwarded as a correction for the owning level (`_forward`, `graph-note-mesh.mjs:594`).
- **Change reports and ripples.** After a write, a specialist posts a `change_report` (`graph-note-mesh.mjs:571`). The postman turns it into ripples for dependent levels (`_deliver`, `:308-324`).
- **Receipts.** A receipt is `applied` only when every delivery is settled, nothing carrying its id is still pending, and every ripple is applied or capped. While a ripple is still in flight it is `applied_rippling`. A failed delivery or ripple makes it `failed` once the deliveries settle (`_checkReceipts`, `graph-note-mesh.mjs:350-368`). Receipts are applied after the ripples.
- **Full pass.** `start()` queues one `full_pass` item in each of the six inboxes on the first run (`graph-note-mesh.mjs:180`).
- **Retries on a model call** (`_askModel`, `graph-note.mjs:395-410`): one retry on a transport error. If reasoning uses the whole output budget with no answer, one more call at double `maxTokens`. A postman batch makes at most two asks (`graph-note.mjs:451-461`).

## Rules it keeps
- **Evidence only.** A specialist writes what the note and the time-point text support. Ripples never invent: a ripple may only link or update existing nodes. Its creates, and any write marked inferred, are held and never written (`graph-note-mesh.mjs:621-629`, `:664`). A held item is listed on the receipt as `held` (`:627`).
- **One writer per level.** A specialist writes only nodes of its own level's kinds (`graph-note-mesh.mjs:639-646`). Other content is forwarded to its owner (`_forward`, `:594-608`).
- **Latest note wins.** A replaced description or field value overwrites the node's value (`set_description` and `set_fields`, `graph-note-mesh.mjs:74-75`). `resolveReplacements` keeps the highest `seq` per field (`graph-note-mesh.mjs:108`). No "Earlier version" line is written (`graph-note-mesh.mjs:10`). Earlier values stay in Story Atom's node versions (directive 57). That is inferred: this code does not read node versions.
- **Extras tagged `role: extra`.** This skill does not add extras. Pre-graph's `role: extra` markings on background characters are kept as they are.
- **No invented nodes.** See the ripple rule above.
- **Nothing dropped.** Every item gets a receipt. Capped ripples are recorded as `capped` (`graph-note-mesh.mjs:314-318`). Items forwarded more than `hopsMax` (3) times are recorded as `unplaced` on the receipt (`graph-note-mesh.mjs:599`). Inbox capacity is `inboxMax` (50): above it a new item is refused with `inbox_full`, not dropped silently.
- **One active mesh per project.** The route holds one mesh per project and rejects a different person's access (`graphNoteFor`, `server.mjs:402-405`).
- **Autostart.** After pre-graph reports `mvg` in binding mode, the server starts the mesh unless `GRAPH_NOTE_AUTOSTART=0` (`server.mjs:337-338`).
## Investigator (background repair, inside graph note)

**What it does.** Looks at every open unresolved mention or extra (a vague name or a pronoun that the Binding pass could not resolve) and tries to resolve it from the wider source. Each flag gets one investigation and then closes. The graph changes only through the owning level's specialist.

**When it runs.** It starts with the mesh: the graph note entry (`graphNote()` `start` or `resume`, which the server's start route also calls) starts it after the mesh starts. It is one object per project, so a second start does not start a second one. It has its own watcher and its own flag list, separate from the postman and the six level inboxes. It polls the graph every 3 seconds and again on each mesh change (`specialist_done`, `settled`). When its list is empty it idles; when a new flag appears it fires again.

**Inputs (the flags it admits).** A node carrying `unresolved: true` and not `investigated: true`, when the node is a character or a location. A Story Atom flag of kind `review_finding` or `state_evidence` on such a node also enters. Every other Story Atom flag (for example `empty_optional_field`) is counted by kind and filtered out before any call is made. A node enters once.

**Outputs.** One correction per flag, routed through the postman to the owning level (the level of the node's kind):
- attach: `refers_to`, `part_of` or `absorb` to one related node, with the evidence chain (verbatim quotes with their time point ids);
- open: no link; the reason and the steps looked at;
- both: `investigated: true` on the node; a character closed as open gets `role: extra (background character at <time points>; the text does not show who this is)`; a character that attaches loses its `role: extra` line; locations are never tagged.
The owning level's specialist writes these in its own write, with its other changes.

**What runs inside.** One model call per flag, all in parallel, at most 8 in flight. Model `repairModel`, reasoning effort medium, no retries. The evidence for each call: the flag's time-point windows, widened by at least 200 tokens on each side (measured); the related characters and locations (on the same and the neighbouring time points, named in the widened text, or on a location's part_of chain), at most 40, nearest first; earlier versions of up to 4 nodes from Story Atom; the user's notes that name the flag. Prompt: `studio/skill/prompts/investigator.md`, schema first, answer form `{decision, relation, target_id, evidence_chain, reason}`.

**Rules.** Evidence only. Code keeps an attach only when the target is one of the related nodes and at least one quote is verbatim in the windows; otherwise it becomes open. One pass: every flag closes; no retries, no re-queue. One writer per level: the investigator never writes a node. Pure background: no chat lines, no UI, no receipts. Nothing is dropped: a flag that does not resolve leaves its node as it was, plus the investigated line.

**Errors.** A failed model call or a failed correction closes the flag as `error` with no correction. The node is left as it was, not marked investigated, so it stays unresolved and is reported as an error in the status. A failed Story Atom flag read is logged once and the scan goes on. A failed poll is logged as `poll_failed`. After a restart, a flag whose call was running goes back to the queue.

**Status and log.** `GET /studio-api/investigator/:project` is read only, for proof, and answers only the project's owner (404 otherwise). It returns `running`, `settled`, `queued`, `in_flight`, `counts`, `sa_flags` (seen and filtered by kind, entering), `flags[]` and `timeline`. The JSONL log is `FILE_DIR/investigator/<project>.jsonl` (rows `flag_in`, `call_start`, `call_end` with the input counts and the parsed answer, `correction`, `closed`). The state is `FILE_DIR/investigator/<project>.state.json`.

**Proof** (project `project_repair_lead_investigator_extras_tagged_run_4`, a fresh Julie copy, run 4). 21 flags in (14 characters, 7 locations). 131 Story Atom flags seen, all `empty_optional_field`, all filtered, no call spent on them. 21 calls, 21 closed (closed == in). 1 attach (`a table` part_of `the last light bar`, written as the location's `parent`), 20 open. Unresolved lines went from 21 to 1 resolved by link and 20 investigated-open. The 14 open characters carry `role: extra`; the locations carry none. The investigator window was 55 s. The note was sent during the run and applied after the investigator's last close, with 7 mesh events inside that window. Mesh start to settled: 292 s.

## Prompts
`studio/skill/prompts/graph_note_postman.md`, `studio/skill/prompts/graph_note_specialist.md` (`{{LEVEL}}` and `{{LEVEL_NAME}}` filled per level). Legacy for sequential mode: `graph_note_level.md`, `graph_note_inbox.md`.


## Errors and what they mean
- `invalid_request` (400): a bad action, a blank `text`, a bad `id`, or a missing loop. From `index.mjs:27`, `server.mjs:442`.
- `unsupported_kind` (400): a `correction` sent to the sequential loop, which has no receipts. `index.mjs:44`, `server.mjs:443`.
- `inbox_full` (429): open receipts (queued, routed or applied_rippling) reached `inboxMax` (50). `graph-note-mesh.mjs:203-204`. The route sends `error.status`, so the client gets HTTP 429 with `error: 'inbox_full'`.
- `not_found` (404): an unknown receipt id. `index.mjs:39`, `server.mjs:453`.
- `pregraph_not_allowed` (403): the person is not in `STUDIO_PREGRAPH_USERS` (`server.mjs:405`).
- `source_too_long` (413): the project's time points times 25 words exceed `STUDIO_PREGRAPH_MAX_WORDS` (`server.mjs:410`), or the text is over `STUDIO_PREGRAPH_MAX_CHARS` (`server.mjs:444`).
- Event `task_failed` (`graph-note-mesh.mjs:250`), `specialist_failed` and `postman_capped` (`:416`): a batch failed or was capped. A receipt that depends on it becomes `failed`.

## Proof
Execution proof: pending (Loop Lead chain proof)

The proof for this skill is one multi-part note on the pre-graph result: routed, applied, receipt applied after ripples, settled, with the Investigator running alongside and closing its flags. The Loop Lead fills in the project name and numbers.

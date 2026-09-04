---
aliases: [WP-11, Morpheus assistant, project managing assistant, media assistant]
tags: [type/workpackage, area/agent, area/media, project/morpheus-wire, status/planned]
updated: 2026-09-03
depends_on: "[[Sidecar Retirement]] step 4 (chat on the gateway), [[WP-7 Economy Consolidation]] for the credit quote, [[WP-10 Director Agents and Callsheet]] for the vision seat"
implements: "[[ADR-010 Morpheus edits Story Atom through the store]]"
---
# WP-11 Morpheus Assistant

## Goal

Morpheus is the full-access project manager for one title. A user talks to it
in the Studio and it can, on its own authority once the user says yes:

1. **Answer and inspect** — read the graph, the media register, the jobs, and
   *look at pictures* (vision) to say what is wrong with a frame.
2. **Edit the story before it is rendered** — outline, scenes, cast, wardrobe,
   props, locations — so the downstream Story Atom waves build from the
   user's version, not the first draft.
3. **Fix a picture** — a direct edit prompt on one frame, or a regeneration
   with the frame lane, with the presets the Studio already offers
   (replace entity, textual difference, extend borders).
4. **Swap an entity** in every frame it appears in — "edit image, swap only
   the entity" — using a new reference image the user uploaded, or the
   corrected plate, with an agent-written description that pins *which* figure
   in the frame is being replaced.
5. **Trickle-down recast** — when a cast plate itself changes, regenerate the
   affected media in order: ages → states → frames (by swap, not redraw) →
   clips (re-rendered from the new first frame).
6. **Commit form on upload** — a new reference upload produces a "do you
   commit?" form with the estimated credit cost for every frame the entity
   touches, before anything is attached or spent.
7. **Uploaded props behave like uploaded cast** — the upload *is* the base
   plate; mode variants edit it and frames reference it.

Every paid step is quoted first, runs as a worker job, and leaves evidence
(production state stamp, asset row, charge row) the Studio can show.

## Where it stands today

Evaluated 2026-09-03 on `main @ 19304998`. The agent is real code, not a
stub, but the operations the user needs are either unwired, blocked by
design, or land in the wrong place. The table names the capability, the
state, and the file that proves it.

| Capability | State | Evidence |
|---|---|---|
| Chat turn runs in the per-project sidecar child, proxied by the gateway | **fragile** — cold spawn, 503/504, pod-local state | `web/sidecar_app.py:6038` wires `create_chat_router`; `web/routes/chat.py:68`; [[Sidecar Retirement]] step 4 still open |
| Approval loop: turn 1 plan card, turn 2 "yes" executes | works | `apps/morpheus-studio/src/components/AgentChat.tsx:100` (`wireMode = 'suggest'`), `pipeline/llm/morpheus_agent.py:370` (`run`), `MorpheusAgreementForm.tsx` |
| Read tools (graph, frames, inventory, missing media, phase state) | works | `pipeline/llm/project_tools.py:166` `READ_TOOLS` |
| Graph edits (`update_graph_node`, `plan_commit`) | **land on the projection, not the store** | `pipeline/storyatom/graph_edit.py:184` `set_node_fields` → `apply_graph_edit` rewrites `graph/project_graph.json`; Story Atom authors from `store.db` (`pipeline/storyatom/adapter.py:1426`: the JSON "is a read projection and cannot resume waves"); after every stage `engine.package` re-exports the JSON from the store (`adapter.py:1430`, vendor `storyatom/package/render.py:98`). An outline edit made in chat before Script runs is overwritten. |
| Story Atom's own edit surface | exists, unused by Morpheus | `vendors/story_atom/storyatom/assistant/sdk.py:542` `edit`, `:598` `propose`, `:648` `apply` — writes patch rows, **locks** the field so a re-run of the wave keeps it, marks dependents stale. No caller in `pipeline/` or `web/`. |
| Media edit skills (`edit_frame`, `regenerate_frame`, `run_mass_edit`) | **bound to the sidecar process** | `pipeline/agent/skills/media_tools/edit_media.py` POSTs `/internal/edit-image` at `core.service_ports.sidecar_url`; bridge routes do the same (`web/routes/media_tools.py:140`, `:979`); `run_mass_edit` runs synchronously inside the chat thread (`pipeline/agent/operations/mass_edit/operation.py`). No worker job exists for any of them. |
| Cast swap (edit-only entity replacement, three images by position) | **built and tested, wired to nothing** | `pipeline/media/cast_swap.py` (`SWAP_PROMPT`, `snapshot_cast_references`, `swap_targets`, `run_cast_swap`), `pipeline/handlers/image_edit.py`, `tests/test_cast_swap.py`. No route, no tool, no job calls it. |
| Trickle-down recast (ages → states → frames → clips) | **refused by the tool; happens only by staleness + re-approved gates, and redraws frames instead of swapping** | `update_entity_reference_and_propagate` "reports impact and can apply graph fields only" (`project_tools.py:198`); staleness rules `pipeline/storyatom/packages/planner.py:655-720`; gate re-approval re-renders frames from prose. |
| Cost estimate | **flat USD constants, not the credit ledger** | `project_tools.py:106-108` (`_IMAGE_USD`, `_CLIP_USD`, `_PAGE_USD`); `core/financials.py` is the source of truth ([[WP-7 Economy Consolidation]]). |
| Upload commit form | **none** — an upload attaches immediately, cancels downstream jobs and invalidates gates | `web/routes/entities.py:498`, `web/workspace_graph.py:327` `attach_entity_image` → `mark_pipeline_invalidation` |
| Uploaded prop as base | **partial** — the upload becomes the parent of the *mode grid*, the grid is redrawn by the model, frames bind the grid cell | `pipeline/storyatom/packages/execute.py:640-690` (`prop_state_grid_path` via `cast_image` with `base_image=parent`); `pipeline/storyatom/packages/resolver.py:134` `_prop_artifact_pointer` tries mode ids before the base |
| Image review (vision) | **none in chat** | the only vision call is `pipeline/agent/evaluators/visual_consistency_chunk.py` inside mass edit; chat attachments are references, not inspected pixels (`morpheus_agent.py:174` `extract_visual_references`) |
| Edit presets | exist and render | `pipeline/ensemble/edit_presets.py` (`replace_entity`, `edit_textual_difference`, `reframe_outpaint`, `age_change`, `outfit_change`); the Studio modal offers them (`EditMediaModal.tsx:66`); the agent does not use them |
| Offline proof harness | partial | `tests/test_morpheus_agent_tools.py` (permission request, approval replay), `tests/test_wp8_morpheus_project_tools.py` (read tools on the shared fixture, plan commit, receipt), `tests/test_agent_local.py` |

Two of these are the reason the assistant "often fails": the sidecar-bound
chat and media skills (every failure mode in [[Sidecar Retirement]] applies to
a chat turn), and the projection-only graph edit, which makes a successful
edit disappear at the next stage.

## Design decisions

**D1 — Morpheus edits Story Atom through the store.** A story edit is a patch
set: proposed on the gateway (against the hydrated projection, using the
vendor `AssistantSDK.propose` shape), shown to the user, and *applied by the
worker* to `store.db` with `AssistantSDK.apply` (lock + stale), then
re-exported. The gateway also applies the same field patch to
`graph/project_graph.json` so the Studio shows it at once, marked
`pending_store_apply`. **Every stage job drains pending patch sets before it
runs a wave.** Ratified as [[ADR-010 Morpheus edits Story Atom through the store]].

**D2 — Anything paid is a job.** Frame edit, regeneration, swap, recast,
reference re-render and clip re-render enqueue `morpheuswire_pipeline_jobs`
rows the worker executes with the existing spend lease. Chat returns the job
id; the Studio polls `/bridge/projects/{id}/operations/{job_id}` (exists).
No chat turn waits on a provider.

**D3 — Swap, don't redraw.** When an entity's look changes, frames that show
it are edited with `ImageEditHandler` and three images by position
(`cast_swap.SWAP_PROMPT`); when there is no previous plate (a fresh upload
replaces an entity the pipeline never drew), the `replace_entity` preset is
used with an agent-written `prior_description` that identifies the figure by
its position and wardrobe in that frame's blocking. Clips whose first frame
changed are re-rendered from the new still.

**D4 — One quote.** `pipeline/media/estimate.py` prices any set of
(references, frames, pages, clips) in credits through `core/financials`
and `core/charge_rates`; `estimate_edit_cost`, `plan_preview` and the upload
commit form all call it. The flat USD constants go.

**D5 — Uploads are proposals.** An upload lands as a pending reference,
the commit form shows the quote for the frames the entity touches, and only
"yes" attaches it and enqueues the recast chain. "No" discards the file.

**D6 — The agent can look.** A read-only `review_picture` tool sends the
frame (and the plates it was rendered from) to the vision seat from
[[WP-10 Director Agents and Callsheet]] and returns structured findings plus
a suggested edit prompt. It never spends media.

**D7 — Chat is a gateway request.** [[Sidecar Retirement]] step 4: one
`MorpheusAgent` turn on a thread pool with a 60 s budget and a per-project
lock in Postgres, tools = `project_tools` with job enqueue for paid work.

## Operations catalogue

Each operation is a contract: name, what the user says, inputs, what it
writes, what it costs, and how it is proved. Tool names are the agent's;
routes are the Studio's.

| # | Operation | Tool / route | Writes | Cost | Proof |
|---|---|---|---|---|---|
| O1 | Inspect | existing `READ_TOOLS` | none | LLM | fixture test reads every tool (`test_wp8_morpheus_project_tools.py`) |
| O2 | Review a picture | `review_picture(frame_id, question?)` | none | LLM (vision) | fixture with a rendered frame and plates; findings name the entity ids present; live: a Strangers frame answers "who is in this shot" |
| O3 | Edit the story | `propose_story_edit(request, field?, value?)` → patch set; `apply_story_edit(patchset_id)` after "yes"; job `story_patch_apply` | `asks/ask_NNNN.json` (durable), projection patch, store patch + lock + stale on the worker | free | store row locked; a re-run of the owning wave keeps the value; projection re-export shows it; test on a sandbox `store.db` |
| O4 | Edit a frame | `edit_frame(frame_id, prompt, preset?, reference_ids?)` → job `media_edit` | new revision, production state stamp, asset row, charge | 1 image | job completes, revision list grows, charge row equals quote |
| O5 | Regenerate a frame | `regenerate_frame(frame_id, prompt_override?)` → job `frame_generation` with `only=[frame]` | as O4 | 1 image | as O4; director runs (WP-10) |
| O6 | Swap an entity in frames | `swap_entity(entity_id, new_reference_id, frame_ids?)` → job `entity_swap` | `frames/pre_swap/` copies, edited frames, stamps | N frames × 1 image | every target frame has a pre-swap copy and a new stamp; skipped frames are named with a reason |
| O7 | Replace a reference by upload | `POST /api/projects/{id}/entities/{eid}/upload?commit=false` → pending + quote; `POST …/commit` | pending file → attached plate; enqueues O9 | quote shown before attach | the form lists frames and credits; decline leaves no attachment |
| O8 | Recast lineage | `recast_entity(entity_id)` → jobs `reference_build(only=entity)` → `entity_swap` → `video_generation(only=clips)` | plates, frames, clips | quoted total | each job's charge rows sum to the quote; clip first frames match the swapped stills |
| O9 | Supplied prop as base | no tool; contract change in the reference build | the upload is the canonical prop plate; mode grid edits it; frames bind it | 1 grid | a supplied prop's frame pack carries the upload's bytes (sha in `reference_packing`) |
| O10 | Gates and status | `approve`, `phase_state`, `job_status` (exist) | approval rows, jobs | none | existing tests |

## Steps for a cold developer

Work top-down; every step is its own PR with its own tests and a canary
note under `05-reports/`. Line numbers are from `main @ 19304998`.

### S1 — Chat on the gateway

1. Create `web/routes/gateway_chat.py` exposing the same paths as
   `web/routes/chat.py` (`GET/POST /api/projects/{id}/chat`, focus,
   conversations) built from `SidecarChatRuntime` (`web/sidecar_chat_runtime.py:72`)
   with `project_dir` from `resolve_authorized_project_dir` and history from
   the conversation store the sidecar uses (`deps.load_conversation_history`).
2. Run the turn with `asyncio.wait_for(asyncio.to_thread(...), 60)`; on
   timeout return the partial `MorpheusResult` with `action="timeout"`.
3. Replace `_agent_lock` (thread lock, pod-local) with a Postgres advisory
   lock keyed on the project id, taken for the turn.
4. Register the router in `web/gateway_app.py` ahead of the sidecar proxy
   so `/api/projects/{id}/chat` never reaches `RuntimeManager`.
5. Delete the sidecar chat wiring (`web/sidecar_app.py:6038`) once the canary
   passes.

Proof: `tests/test_gateway_chat_route.py` (turn runs without a child
process; timeout returns a result; lock serializes two turns); canary: a
chat turn on a cold project returns in under 10 s with no `runtime_spawn`
log line.

### S2 — Story edits through the store

> **Status 2026-09-03:** built and proved offline — `pipeline/storyatom/story_patch.py`,
> `StoryAtomEngine.apply_patchset` / `drain_story_asks`, `update_graph_node`
> writes the ask; evidence in [[2026-09-03 WP-11 S2 Story Patch Proof]].
> Live canary pending. The dedicated `story_patch_apply` job (step 2 below)
> is not built: the drain-before-wave hook is the guarantee; the job is an
> optimisation so the store catches up before any stage is due.

1. Add `pipeline/storyatom/story_patch.py`:
   - `propose(project_dir, request, *, field, value) -> PatchSet` using the
     projection for name resolution (`pipeline/storyatom/agent_edit.find_nodes`)
     and `AssistantSDK.propose` semantics (one field per patch, `before`,
     blast radius from `edit_impact`).
   - `write_ask(project_dir, patch_set) -> ask_id` into
     `story_atom/<sandbox>/asks/ask_NNNN.json` — the vendor's own location
     (`storyatom/cli.py:1298` `_write_ask`), so `python -m storyatom apply`
     also works on it.
   - `apply_to_projection(project_dir, patch_set)` — the existing
     `set_node_fields` (`graph_edit.py:184`) plus a
     `pending_store_apply: ask_id` marker on the node.
   - `apply_to_store(sandbox_dir, ask_id, approved_by)` —
     `AssistantSDK(store).apply(patch_set, approved_by=...)` then
     `engine.package` re-export (`adapter.py:1430`) and
     `refresh_project_graph_if_store_ahead` (`v15_graph.py:310`).
2. Worker: new job key `story_patch_apply` in
   `workers/supabase_pipeline_worker.py` (dispatch beside
   `reference_build`); payload `{ask_id}`; runs `apply_to_store`, syncs
   `story_atom/` and `graph/`.
3. **Drain rule**: in `pipeline/storyatom/adapter.py` before any
   `["run", ...]` invocation (`adapter.py:995`), apply every ask whose marker
   is still pending. This is what makes an outline edit survive Script.
4. Tools: replace `update_graph_node`/`update_graph_nodes`/`plan_commit`
   graph operations in `pipeline/llm/project_tools.py` with
   `propose_story_edit` (returns the patch set for the approval card, no
   write) and `apply_story_edit(ask_id)` (projection patch + enqueue). Keep
   the receipt shape (`node re-read after the write`) the tests expect.
5. Prompt: `pipeline/llm/prompts/m_core.md` — "a story edit is proposed,
   shown, then applied; the value is the user's to say" (the vendor's rule).

Proof: `tests/test_story_patch_store.py` runs against a copied sandbox
`store.db` (`vendors/story_atom/sandboxes/orchid-handoff-smoke-final-20260818/store.db`):
propose → apply → the store's patch row exists, the field is locked, the
dependents are stale, and the re-exported projection carries the value.
Canary: edit a scene title in chat before Script, run Script, the title is
still the edited one in the Outline tab.

### S3 — One credit quote

> **Status 2026-09-03:** built — `pipeline/media/estimate.py` (`quote_units`,
> `quote_impact`, `STAGE_PRICING` from `core.financials.MODEL_COSTS`,
> credits via `core.charge_rates`); `estimate_edit_cost`, `plan_preview` and
> `preview_entity_swap` read it; the USD constants are gone.
> `tests/test_media_estimate.py`.

1. `pipeline/media/estimate.py::quote(project_dir, *, references, frames,
   pages, clips) -> Quote` using `core/financials` (credit ratio, model
   costs) and `core/charge_rates.CHARGE_SLOTS`; `Quote.credits`,
   `Quote.usd`, `Quote.lines[]` (`label, count, unit_credits`),
   `Quote.display`.
2. `estimate_edit_cost`, `_plan_preview` (`project_tools.py:657`, `:1084`)
   and the upload commit form (S6) call it; delete `_IMAGE_USD`,
   `_CLIP_USD`, `_PAGE_USD`.
3. The approval card's `form.charges` is filled from `Quote` so
   `MorpheusAgreementForm` shows credits, never `~media`.

Proof: `tests/test_media_estimate.py` pins the credit ratio to
`core/financials` and the line shape; a plan preview on the fixture shows
credits.

### S4 — Media jobs on the worker

1. Job key `media_edit` with payload
   `{kind: edit|regenerate|swap|revert, frame_id, prompt, preset_id?, preset_values?, reference_rel_paths?, revision?}`.
2. Worker runner `pipeline/media/edit_jobs.py::run_media_edit(project_dir, payload, grant)`:
   - `edit`: `ImageEditHandler` (`pipeline/handlers/image_edit.py`) with
     `[head, *references]` by position; commit via
     `pipeline/agent/operations/mass_edit/commit.commit_chunk_edits`;
     record revision (`pipeline/agent/operations/media_tools/revisions.py`).
   - `regenerate`: the frame lane with `only=[frame_id]` through
     `pipeline/storyatom/packages/execute.py` so the director (WP-10) and
     the reference pack apply.
   - `swap`: S5.
   - Charges through `route_incremental` per unit, as clips do.
3. Bridge routes `web/routes/media_tools.py:979` (`edit`) and `:1047`
   (`regenerate`) enqueue instead of calling the sidecar; return the job id.
4. Agent tools `edit_frame`, `regenerate_frame`, `run_mass_edit` in
   `pipeline/llm/media_tools_agent.py` enqueue and return the job id;
   delete the `/internal/*` POST path from `edit_media.py` and
   `regenerate_media.py`.

Proof: `tests/test_media_edit_job.py` (fake handler; commit + revision +
stamp); canary: an edit from the Studio modal completes as a job and the
revision list shows two entries.

### S5 — Swap

> **Status 2026-09-03:** built and proved offline — `pipeline/media/entity_swap.py`
> (`plan_entity_swap`: three-image swap when a previous plate is kept, else a
> two-image `replace_entity` edit with a `prior_description` from the frame's
> blocking marks; `run_entity_swap`: pre-swap copy, restamp with the new bytes'
> hash so the clip goes stale; `run_entity_swap_lane`: priced and reserved as
> `frames` items). Wired end to end: `image_edit` handler registered,
> `pipeline.media.cli --render swap --only <entity>`, bridge operation
> `entity_swap` → `Native_media_render_swap`, worker passes `--only`,
> `paid_stages_for_job("entity_swap") == ("frames",)`, agent tools
> `preview_entity_swap` (read, quotes) and `swap_entity` (writes
> `reports/swaps/<entity>.json`, enqueues via `_spawn_pipeline_phase_job`).
> `tests/test_entity_swap.py` (12) + bridge test. **Proved live on a scratch copy**
> (three real Replicate edits, see [[2026-09-03 WP-11 S5 Entity Swap Proof]]):
> the edit keeps the frame's aspect (explicit `aspect_ratio`), the prompt
> carries the person's written physiology beside the plate, and each edit is
> verified by the vision reviewer and retried once from the pre-swap original
> when identity does not land (`swap_attempts`/`swap_verified` on the stamp).
> Worker-hosted canary (one frame on a production title, ~1 credit) pending deploy. Props use the same paths; a
> prop's previous plate is read from `props/previous/`.

1. `pipeline/media/entity_swap.py::plan_swap(sa, entity_id, new_reference_rel, frame_ids?) -> SwapPlan`
   — for cast, `cast_swap.swap_targets` with `previous` from
   `snapshot_cast_references`; for props, the same shape over
   `frame_reference_ids(picture)["props"]` and the prop plate; for frames
   with no previous plate, a `replace_entity` target with
   `prior_description` written by the agent from the frame's blocking
   (`get_frame_context` → position marks) and passed in the payload.
2. `run_swap(sa, plan, handler)` = `cast_swap.run_cast_swap` generalized:
   images `[frame, previous, current]` with `SWAP_PROMPT`, or `[frame, new]`
   with the rendered `replace_entity` preset; pre-swap copy; stamp with the
   edited story's `unit_input_hash`; mark the clip stale
   (`sa.stamp_video` cleared) so the video stage re-renders it.
3. Tool `swap_entity(entity_id, new_reference_id, frame_ids?)` → quote →
   approval → job `media_edit{kind: swap}`.

Proof: extend `tests/test_cast_swap.py` for props and for the
no-previous-plate path; canary on Strangers: swap Bowen's plate in
`frame_scene_0003_0001`, the pre-swap copy exists, the clip is re-rendered.

### S6 — Upload commit form

1. `POST /api/projects/{id}/entities/{eid}/upload` gains `commit=false`
   (default for the Studio): the file is stored under
   `uploads/pending/<eid>/<uuid>.png`, a `pending_reference` row is written
   to production state, and the response carries `Quote` for
   `edit_impact(sa, eid)` (references + frames + clips) plus the frame list.
2. `POST …/upload/{pending_id}/commit` attaches (`attach_entity_image`,
   existing behaviour) and enqueues O8; `DELETE …/upload/{pending_id}`
   discards.
3. Studio: `MorpheusAgreementForm` reused with the upload quote; the cast,
   prop and location cards open it after a drop.
4. Agent: `upload_request` (exists) explains the form; after the user
   commits, the chat shows the job chain.

Proof: route tests for pending → commit → discard; canary: drop a new
plate on a cast, see the form with N frames and credits, decline, nothing
changed; accept, jobs run.

### S7 — Supplied prop as base

> **Status 2026-09-03:** step 1 built — `resolver._prop_artifact_pointer`
> returns the uploaded plate before any mode cell when the prop's base row
> was operator-supplied; generated props are unchanged. The pointer shape is
> untouched because it feeds the binding digest: an extra key marked every
> frame stale in the frozen smoke trace even where the path did not move.
> `tests/test_supplied_prop_is_base.py`. Step 2 (the mode grid as an edit of
> the supplied plate) not built; the grid already renders with the plate as
> `base_image`.

1. `pipeline/storyatom/packages/resolver.py:134` `_prop_artifact_pointer`:
   when the prop's base row is `user_uploaded`, resolve the **base** plate
   first for frames (the upload is the object), and the mode cell only when
   the mode is not the base look.
2. `execute.py:640-690`: the mode grid is an *edit* of the supplied plate
   (`ImageEditHandler` with the outfit-change style preset "keep this exact
   object, change only …") rather than a `cast_image` generation with the
   plate as a loose reference.
3. Media Layer note: props follow the cast rule ("uploaded base still is
   identity truth; states edit the base plate").

Proof: `tests/test_supplied_prop_is_base.py`: a supplied prop's frame
binding resolves to the upload; canary: upload a prop, render one frame,
the pack's `reference_packing` carries the upload's sha.

### S8 — Review a picture

> **Status 2026-09-03:** built — `pipeline/llm/vision_review.py`
> (`review_picture`: frame first, then the plates it was drawn from, each
> named; `REVIEW_SCHEMA` with verdict, entities seen, issues incl.
> `duplicate_identity`, suggested edit prompt) and the read tool
> `review_picture`. `tests/test_vision_review.py`. Live proof with the real
> seat on a Strangers frame: [[2026-09-03 WP-11 S8 Vision Review Proof]].
> The reviewer reads the **full story slice** the frame was built from
> (`pipeline/storyatom/context_slice.py`: cast colouring, age physiology,
> state wardrobe, blocking marks, location, scene, event, dialogue — also on
> `get_frame_context` as `context`) and works in two passes: observe the
> pixels with no expectations, then judge against the slice and the plates.
> With that it correctly flagged the right-hand man in the dressing-room
> frame as not Jimmy Bowen and wrote the edit for that figure only.

1. `pipeline/llm/vision_review.py::review_picture(project_dir, frame_id, question) -> Review`
   using `xai_client.generate_json_with_images` (WP-10 seat) with the frame
   and the plates it bound; returns `{entities_seen, mismatches[], suggested_edit_prompt, confidence}`.
2. Tool `review_picture` in `project_tools.py` `READ_TOOLS`; the chat
   attaches the frame (`{{frame:id}}`) beside the findings.

Proof: fixture test with a stubbed vision client; canary: ask "who is in
frame_scene_0003_0003" on Strangers and the answer names two Sinatras.

### S9 — Presets in chat

`edit_frame` accepts `preset_id` + values and renders through
`pipeline/ensemble/edit_presets.render_preset`; the agent's prompt lists the
five presets and when to use each.

### S10 — Prompt and tool surface

> **Status 2026-09-03:** built and proved live — `m_core.md` rewritten around
> LEARN → LOOK → QUOTE → APPROVE → EXECUTE → VERIFY with the learn-a-target
> procedure and the cost of each kind of change; the chat-mode hint matches;
> dead tool names pruned from the execute tier. Two mechanics carry what
> prose did not: `auto_quote_from_research` prices the ids the model named
> when it skipped the quote, and `reconcile_quote_with_review` re-quotes a
> swap for the person the reviewer found missing (the model quoted the
> wrongly drawn face). The corrected call is pinned as `quoted_operation` and
> the execute tier runs it verbatim.
>
> **Mechanical investigation** (`pipeline/llm/morpheus_dossier.py`): before
> any model reasoning, `investigate()` identifies the targets (ids, focus,
> project names in the sentence), collects each picture's context slice and
> each entity's contact tree, looks at the pictures with `review_picture`
> when the request is about how they look, classifies the change and quotes
> it with the right tool — then hands the model a numbered findings sheet and
> seeds the approval card. A change the investigation found goes straight to
> the approval path without an LLM classifier. Proof: [[2026-09-03 WP-11 S10 Chat Proof]].

Rewrite `pipeline/llm/prompts/m_core.md` to the operations catalogue above;
withhold `update_entity_reference_and_propagate` and the legacy
`regenerate_*` tools (delete them); keep the "quote before you spend" and
"verify against the graph, never against the reply" rules.

### S11 — Proof harness

1. `tests/harness/morpheus_turns.py`: run a two-turn conversation
   (request → approval) against the shared Story Atom fixture with a stub
   LLM whose tool calls are scripted, asserting the *effects* (graph, jobs,
   stamps) not the prose — the pattern `tests/test_morpheus_agent_tools.py:66`
   starts.
2. One canary script per operation under `scripts/canary/morpheus_*.py`
   that drives the live gateway with the owner's session and records the
   evidence file under `05-reports/`.

## Acceptance

WP-11 is done when, on a production canary title:

- every operation in the catalogue has a passing offline proof and a recorded
  live proof;
- a story edit made in chat before Script survives Script;
- an upload shows the commit form with credits before anything is attached,
  and "no" leaves the project unchanged;
- a recast of one cast member regenerates plates, swaps every frame that
  shows them (pre-swap copies kept), and re-renders their clips, with charge
  rows summing to the quote;
- no chat turn spawns a child process or waits on a provider.

## Sequencing

S1 → S2 → S3 → S4 → S5 → S6 → S7 → S8 → S9 → S10, S11 alongside each.
S2 and S3 can run in parallel with S1; S7 is independent and small. Never
mix a money change (S3, S4, S6) with a cleanup in one PR
([[Execution Plan]] sequencing rule).

## Open decisions for the owner

1. **Who applies a story patch when no worker is running?** D1 queues it;
   the alternative (gateway writes `store.db`) races the worker. Recommend
   D1.
2. **Swap prompt wording.** `SWAP_PROMPT` is reproduced verbatim from the
   operator's words (`cast_swap.py:53`); S5 adds the `replace_entity`
   preset only where no previous plate exists.
3. **Regeneration default.** When a user says "fix this frame", default to
   edit (O4); regenerate (O5) only when they say redraw.

Related: [[Media Layer]] · [[Gateway]] · [[Reliability Contract]] · [[Definition of Done]]

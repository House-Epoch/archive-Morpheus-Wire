# Media-Tools — Working-Tree Plan

Spec for the `Media-Tools` branch. Describes the directory layout and file
responsibilities for in-place media editing on the studio's video tab and the
Morpheus agent's skill bindings. This first commit is plan-only; subsequent
commits land each section below.

## Goal

Give the video tab a timeline toolbar that switches the cursor between two
mechanical modes — **select-tool** (click clips/frames) and **gap-tool**
(snap between frames) — each opening a contextual menu of single-letter
actions:

| Mode        | Menu actions                                          |
| ----------- | ----------------------------------------------------- |
| select-tool | `e` edit · `g` regenerate                             |
| gap-tool    | `e` extend · `f` add frame · `t` transition clips     |

The edit action opens a modal with the selected media's preview thumbnail and
a prompt box; the prompt is run through an LLM enrichment pass before being
dispatched to the corresponding skill. Each edited or regenerated media keeps
a **3-deep revert stack** so the prior version can be restored. Letter
shortcuts are scoped to menu-open state only — pressing `e` outside a menu
does nothing.

The same mechanical actions are exposed to the Morpheus agent as skills, and
later grouped into named **operations** (skill bundles, defined in a
follow-up).

## Skill design principle — schema-first, mechanical execution

All skills introduced here are **new** (or, where an old skill is the closest
fit, **renamed and refactored** to a current schema). Existing skill modules
under `pipeline/agent/skills/` (e.g. `sw_edit_image.py`, `sw_extend_video.py`)
are treated as having out-of-date schemas and are **not reused as-is**.

Each skill follows the same shape:

1. **Schema-first input contract** — a pydantic model (or equivalent) defines
   every field the skill accepts. The schema is the public surface.
2. **LLM job = form-fill or trigger** — the agent either populates the schema
   from chat context or triggers it by name with defaults. No LLM reasoning
   happens inside the skill body.
3. **Mechanical execution** — skill body validates the schema, calls one
   deterministic backend bridge route (no branching on LLM output, no
   nested LLM calls inside the skill), returns a typed result.
4. **One skill → one mechanical action.** Multi-step flows belong in
   `operations/`, not inside a skill.
5. **Surface-level, never manifest-level.** Skills produce typed artifacts
   with stable IDs; the manifest is updated one layer up by the orchestrator
   (bridge route + persistence layer). Skills never reach into project graph
   state.

**Hard import rule** for `pipeline/agent/skills/media_tools/`:

- May import: pydantic, stdlib, `media/`, `persistence/assets/`, the bridge
  HTTP client
- May **not** import: `pipeline/orchestrator.py`, `pipeline/manifest_*`,
  `pipeline/phase3_*`, anything from `pipeline/agent/context/` (read layer
  stays separate too), or any module that mutates project graph state

Enforced by a unit test (`tests/test_skills_media_tools_imports.py`) that
AST-scans the subpackage for forbidden imports. Promoted to a pre-commit
lint rule in a follow-up branch.

## Read vs write separation

Skills mutate (write). Reasoning needs reads — and the agent **must** be
able to query the manifest and creative documents (briefs, concept docs,
blueprints) to ground its decisions. That access lives in a dedicated
**read-only context-query layer**, kept strictly separate from skills:

| Layer                | Subpackage                       | Direction       | Touches manifest? |
| -------------------- | -------------------------------- | --------------- | ----------------- |
| Skills               | `pipeline/agent/skills/...`      | write           | no                |
| Context-query tools  | `pipeline/agent/context/`        | read            | yes (read only)   |
| Evaluators           | `pipeline/agent/evaluators/`     | LLM-read        | no                |
| Operations           | `pipeline/agent/operations/`     | both            | via orchestrator  |

The agent's loop is: **context tools → evaluators (optional) → reason → skills
→ orchestrator files artifacts and commits manifest**. Skills never read the
manifest inside their own body — if a skill needs project state, that state
arrives in the context packet from the operation/orchestrator that already
read it. Evaluators receive context snapshots as input; they never fetch.

## Existing anchors (reuse, do not duplicate)

- Morpheus agent: `pipeline/llm/morpheus_agent.py` (`MorpheusResult`, `MorpheusIntent`)
- Agent runner: `pipeline/agent/runner.py`
- Skills directory: `pipeline/agent/skills/` — already contains
  `sw_edit_image.py`, `sw_extend_video.py`, `graph_generate_assets.py`, +10 more
- Tool registry: `pipeline/llm/project_tools.py:218` (`build_project_tools`),
  `:928` (`make_project_tool_executor`)
- Backend edit/extend endpoints:
  `web/routes/internal.py:177-195` (`POST /internal/edit-image`,
  `POST /internal/extend-video`)
- Frontend bridge pattern:
  `apps/morpheus-studio/src/services/bridge.ts:59` (`bridgeFetch`);
  example call `regenerateProjectCover` at `:211-238`
- Timeline component: `apps/morpheus-studio/src/components/TimelineBar.tsx:295`
- Studio container: `apps/morpheus-studio/src/components/ProjectWorkspace.tsx`
- Detail panel: `apps/morpheus-studio/src/components/DetailPanel.tsx`
- Persistence layer: `persistence/pipeline_jobs.py`, `persistence/assets/core.py`

## Proposed working tree

### Frontend — `apps/morpheus-studio/src/`

```
components/
  timeline/
    TimelineBar.tsx                  (modify — add tool-mode prop, route cursor behavior)
    TimelineToolbar.tsx              (new — toolbar under playback; select-tool / gap-tool buttons)
    cursors/
      SelectCursor.tsx               (new — clip/frame click → ClipContextMenu)
      GapCursor.tsx                  (new — snapping vertical line between frames → GapContextMenu)
    menus/
      ClipContextMenu.tsx            (new — select-tool menu: e=edit, g=regenerate)
      GapContextMenu.tsx             (new — gap-tool menu: e=extend, f=add frame, t=transition)
      useMenuShortcuts.ts            (new — keypress handler scoped to menu-open state only)
    modals/
      EditMediaModal.tsx             (new — preview thumbnail + prompt box; image/video aware)
      RevertHistoryMenu.tsx          (new — show last ≤3 prior versions for selected media)
hooks/
  useTimelineToolMode.ts             (new — 'select' | 'gap' state; persisted per-project)
  useMediaRevertStack.ts             (new — client mirror of server revert stack, max 3)
services/
  mediaTools.ts                      (new — wraps bridgeFetch for edit/regen/extend/add-frame/transition/revert)
```

Touch points in existing files:

- `ProjectWorkspace.tsx` — render `<TimelineToolbar>` above `<TimelineBar>`;
  pipe tool mode through context
- `DetailPanel.tsx` — surface "Revert" affordance when selected media has history
- `services/bridge.ts` — no changes; `mediaTools.ts` consumes `bridgeFetch`

### Backend — `web/routes/`

```
web/routes/
  media_tools.py                     (new — bridge routes mirroring the frontend service)
    POST /bridge/projects/{project_id}/media/{media_id}/edit
    POST /bridge/projects/{project_id}/media/{media_id}/regenerate
    POST /bridge/projects/{project_id}/timeline/extend
    POST /bridge/projects/{project_id}/timeline/add-frame
    POST /bridge/projects/{project_id}/timeline/transition
    POST /bridge/projects/{project_id}/media/{media_id}/revert
    GET  /bridge/projects/{project_id}/media/{media_id}/history
  internal.py                        (modify — extract shared edit/extend logic into helpers reused by media_tools.py; do not break existing /internal/* surface)
```

### Long-running operation pattern — `web/routes/media_tools.py` + `persistence/pipeline_jobs.py`

Operations like `mass_edit` run for minutes (one vision LLM call per chunk + N image-edit calls per chunk). Existing bridge routes are sync; **no precedent for job-dispatch on bridge routes**. This branch introduces the pattern minimally:

- `POST /bridge/projects/{project_id}/operations/{operation_name}`
  - Validates request body against the operation's input schema
  - Creates a pipeline_jobs row via `update_pipeline_job(..., status="queued", payload=<input>)`
  - Dispatches the operation runner as an `asyncio.create_task` background task
  - Returns `{job_id}` immediately (HTTP 202)
- `GET /bridge/projects/{project_id}/operations/{job_id}`
  - Returns current job state (status, progress, partial result, error)
- Background task updates job progress per chunk via `update_pipeline_job(..., status="running", progress=N, result=<partial>)`
- Terminal states: `complete` (full result attached) or `error` (failure_reason attached)
- Client picks one of:
  - Poll the GET endpoint every ~2s (required for v1)
  - Listen on existing `/ws/projects/{project_id}` WebSocket for `operation_progress` events (additive; v2)

Reuses `persistence/pipeline_jobs.py` API as-is — no schema changes to the jobs table.

### xAI vision client extension — `pipeline/llm/xai_client.py`

The existing `generate_json_with_image(image_path, schema, ...)` at line 671 accepts a single image. The `mass_edit` evaluator must inline up to 8 frame thumbnails in **one** call (the "single call forms up to 8 frames" requirement). Add a sibling method:

```
generate_json_with_images(
    image_paths: list[str],     # 1..8 file paths (or signed URLs)
    schema: dict,               # JSON schema for response_format.json_schema
    prompt: str,
    system_prompt: str | None = None,
    schema_name: str = "...",
) -> dict
```

Implementation mirrors `generate_json_with_image` but builds a content list of N `{"type": "image_url", "image_url": {"url": ...}}` blocks followed by the text prompt. Same `response_format.json_schema.strict=true` mode, same `_parse_json_response()` recovery path, same xAI base URL, same model. Single-image method stays for non-mass callers.

### Prompt enrichment — `pipeline/llm/`

```
pipeline/llm/
  prompt_enrichment.py               (new — enrich_edit_prompt(media_kind, user_prompt, context) → enriched prompt; called from media_tools.py before dispatching to skills)
```

No enrichment layer exists today. Lives next to `xai_client.py`.

### Media revert / history — `persistence/`

```
persistence/
  media_revisions.py                 (new — append-version-on-edit, cap at 3 prior per media_id, prune older; revert = swap pointer + push current to top of stack)
supabase/migrations/
  YYYYMMDDHHMM_media_revisions.sql   (new — table: media_id, project_id, version_idx, storage_object_path, prompt, created_at; index (media_id, version_idx))
```

### Skills — `pipeline/agent/skills/media_tools/`

All media-tool skills are **new modules** under a dedicated subpackage so the
fresh schemas are isolated from legacy skill files. One skill per mechanical
action; each defines a pydantic input schema, validates it, and calls exactly
one backend bridge route.

```
pipeline/agent/skills/media_tools/
  __init__.py                        (new — exports MEDIA_TOOL_SKILLS list for the registry)
  _schema.py                         (new — shared types: MediaRef, ProjectRef, TimelineIndex, RevertCursor)
  edit_media.py                      (new — schema: media_ref + user_prompt + enrichment_context + optional reference_media_refs[]; calls POST /bridge/.../edit. Slice E-8 wired reference forwarding end-to-end: `EditImageRequest.reference_images` carries absolute paths, the sidecar uploads each to Replicate and appends to `image_input` alongside the source.)
  regenerate_media.py                (new — schema: media_ref + reuse_seed flag; calls POST /bridge/.../regenerate)
  extend_clip.py                     (new — schema: clip_ref + extend_seconds + direction; calls POST /bridge/.../timeline/extend)
  add_frame.py                       (new — schema: timeline_index + source_frame_ref; calls POST /bridge/.../timeline/add-frame)
  transition_clips.py                (new — schema: from_clip + to_clip + transition_kind + duration_ms; calls POST /bridge/.../timeline/transition)
  revert_media.py                    (new — schema: media_ref + steps_back (1..3); calls POST /bridge/.../revert)
```

Legacy skill handling:

- `sw_edit_image.py` and `sw_extend_video.py` are **not deleted in this
  branch** to avoid breaking unrelated callers. They are marked as deprecated
  in their module docstrings and excluded from the new media-tool registry.
  A follow-up branch handles removal once call-site migration is verified
  (audit via grep of `from pipeline.agent.skills.sw_edit_image` and
  `from pipeline.agent.skills.sw_extend_video`).
- If audit shows zero non-test callers at implementation time, drop them in
  the same branch instead.

### Agent context-query layer — `pipeline/agent/context/` (read-only)

Read-only tools the agent uses to ground reasoning **before** invoking
skills. These are not skills — they never mutate. They surface the manifest
and creative documents as typed snapshots. Kept in their own subpackage so
read vs write stays auditable.

```
pipeline/agent/context/
  __init__.py                        (new — exports CONTEXT_QUERY_TOOLS list; registered alongside skills but in a distinct group)
  _envelope.py                       (new — ContextSnapshot envelope: kind, project_id, scope, body, snapshot_ts)
  read_manifest.py                   (new — manifest snapshot; optional scope: frames | clips | entities | all; bounded depth)
  read_timeline_state.py             (new — current frame/clip ordering + per-slot media refs + head version ids)
  read_creative_brief.py             (new — brand/concept/blueprint docs from persistence; one doc per call)
  read_media_metadata.py             (new — single media_id → kind, dimensions, current version, revert depth, last_prompt)
  read_edit_history.py               (new — last N edits across project; bounded by N + max_age)
```

Rules:

- All return `ContextSnapshot` envelopes (immutable, timestamped) — never
  raw mutable references to project state
- Snapshots are by-value copies; the agent cannot use a snapshot to reach
  back into live state
- Skill bodies **may not import** from `pipeline/agent/context/` — context
  flows in through operation/orchestrator context packets, not skill-internal
  reads (re-stated; enforced by the same AST import test)
- Tool registry exposes context tools as a distinct group from skills so
  the agent's reasoning stays legible (read group vs write group)

### Operations (skill bundles) — `pipeline/agent/operations/`

Operation design is **user-driven** — the user crafts the operation process
in chat, then we transcribe each finalized operation into this directory.
No operations are pre-designed in this plan; only the scaffold + contract.

```
pipeline/agent/operations/
  __init__.py                        (new — registry; populated as operations are defined)
  README.md                          (new — operation contract spec, written from user-provided process)
  _envelope.py                       (new — OperationContext: context_snapshot refs + ordered skill_results trace + manifest_commit boundary)
```

Operation contract (placeholder for the README):

1. An operation receives an `OperationContext` containing pre-fetched
   `ContextSnapshot`s — never queries context itself
2. An operation calls one or more skills (and optionally one or more
   evaluators) in a fixed or chunk-iterated sequence
3. Each skill / evaluator result is appended to the trace as a typed
   artifact ref
4. The operation requests **one or more atomic manifest commits** from the
   orchestrator. Single-commit operations request one at the end (full
   rollback on failure). Chunk-iterated operations request one per chunk
   (per-chunk rollback unit; halt-on-failure preserves earlier chunks).
   Each commit is its own rollback boundary.
5. Operations never call other operations (no nesting in v1)

### Evaluators — `pipeline/agent/evaluators/`

Read-only, LLM-driven, schema-out. An evaluator takes N typed
`ContextSnapshot` inputs, runs one LLM call (often vision) whose output
must form-fill a strict pydantic schema, and returns a typed
`EvaluatorResult`. Never mutates anything. Distinct from context-query
tools because evaluators **do call the LLM**; context tools don't.
Distinct from skills because evaluators **never mutate**.

```
pipeline/agent/evaluators/
  __init__.py                        (new — exports EVALUATORS list; distinct registry group)
  _envelope.py                       (new — EvaluatorResult envelope: kind, inputs_ref, schema_version, body, evaluator_call_id, ts)
  visual_consistency_chunk.py        (new — first evaluator; used by mass_edit operation)
```

**Hard import rule** for `pipeline/agent/evaluators/` (AST-enforced):

- May import: pydantic, stdlib, vision LLM client (`pipeline/llm/xai_client.py`),
  `pipeline/agent/context/_envelope.py` (typed input only)
- May **not** import: skills, operations, orchestrator, manifest,
  `pipeline/agent/context/read_*` (must receive snapshots, not fetch),
  `persistence/*` writes
- Output is **always** a pydantic-validated `EvaluatorResult`; no free text

### Operation invocation surface

Operations are surfaced two ways:

**1. UI toolbar trigger.** Each operation that's user-runnable gets a button in the studio's `TimelineToolbar` (or contextually appropriate toolbar). The button is enabled when the operation's scope precondition is met (e.g. `mass_edit` requires ≥1 frame selected). On click, the frontend POSTs to the operation's bridge route with the current selection, gets a `job_id` back, and tracks progress via the polling / WebSocket pattern.

**2. Agent tool call.** The same operation is registered in the agent tool registry (`build_project_tools`). The Morpheus chat agent can invoke it as a typed tool call, with the same input schema the bridge route accepts. This is the path for natural-language driven runs ("edit all selected frames for consistency").

In v1, **both surfaces go through the same mechanical operation runner** — a pure Python invocation that loops the operation body deterministically (no LLM reasoning inside the runner). The chat agent's role is to *trigger* and *report*, not to interleave reasoning with operation execution. Routing operations through the chat agent's LLM loop for in-flight recovery / skip / replan is deferred to Slice D once the mechanical path is stable.

For `mass_edit` specifically:

- Toolbar button: "Mass edit" in `TimelineToolbar`; enabled when ≥1 frame selected
- Multi-frame selection: new `useTimelineSelection` hook + Shift/Cmd-click handlers on `TimelineBar` (no rubber-band yet — that's a follow-up)
- Frontend service: `mediaTools.runMassEdit(projectId, frameIds, chunkSize?)` → `{job_id}`
- Bridge route: `POST /bridge/projects/{project_id}/operations/mass_edit` body `{frame_ids: [...], chunk_size?: int}` returns `{job_id}` immediately (HTTP 202)

### Operation #1 — `mass_edit` — `pipeline/agent/operations/mass_edit/`

Walks the project timeline in **sequential chunks of up to 8 frames**.
One evaluation LLM call per chunk fills a per-frame edit form block; each
flagged frame is then edited via the `edit_media` skill with optional
intra-chunk reference frames. One atomic manifest commit per chunk.
Halt-on-commit-failure preserves all earlier chunks.

```
pipeline/agent/operations/mass_edit/
  __init__.py                        (new — exports MASS_EDIT_OPERATION)
  README.md                          (new — process description verbatim + per-chunk flow diagram)
  schema.py                          (new — MassEditInput, FrameEditDirective, ChunkEvaluationForm, ChunkResult, MassEditResult)
  operation.py                       (new — chunk loop + per-chunk: evaluator call → skill fan-in → commit)
```

**Schemas** (`schema.py`):

| Type                  | Fields |
| --------------------- | ------ |
| `MassEditInput`       | `project_id`, `scope` (`"all_frames"` or `{frame_ids: [...]}`), `chunk_size: int = 8` (1..8) |
| `FrameEditDirective`  | `frame_id`, `needs_edit: bool`, `issues: list[{kind, description}]`, `edit_prompt: str?`, `reference_frame_ids: list[FrameRef]` |
| `ChunkEvaluationForm` | `chunk_index`, `frame_ids` (1..8), `directives` (same length / order) |
| `ChunkResult`         | `chunk_index`, `evaluation`, `skill_results`, `manifest_commit_id?`, `status: "committed"\|"failed"\|"skipped_no_edits"`, `failure_reason?` |
| `MassEditResult`      | `project_id`, `chunks: list[ChunkResult]`, `total_frames_edited`, `halted_at_chunk_index?` |

Issue `kind` values: `missing_structure`, `stale_composition`,
`visual_mismatch`, `detail_error`.

**Operation body** (`operation.py`) — sequence per chunk:

1. Slice next ≤8 frame_ids from scope (in timeline order)
2. Pull pre-fetched `ContextSnapshot`s from `OperationContext`:
   `read_timeline_state` (once at op start), `read_media_metadata` per
   chunk frame, `read_creative_brief` (once at op start)
3. Call `visual_consistency_chunk` evaluator → `ChunkEvaluationForm`
4. For each directive with `needs_edit=true`, call `edit_media` skill
   with: `media_ref` = frame head media, `user_prompt` =
   `directive.edit_prompt`, `enrichment_context` = `directive.issues`
   (passed through `prompt_enrichment`), `reference_media_refs` =
   resolved from `directive.reference_frame_ids`
5. Edits within a chunk may run in parallel (independent skills)
6. After all chunk edits resolve, request one orchestrator commit for
   this chunk's edits
7. On commit success: record `ChunkResult`, advance to next chunk
8. On commit failure: record failed `ChunkResult`, **halt the operation**,
   return `MassEditResult` with `halted_at_chunk_index` set

The `visual_consistency_chunk` evaluator inlines all chunk thumbnails into
one vision-LLM call along with the brief and the `ChunkEvaluationForm`
JSON schema. The LLM form-fills the schema; pydantic validation runs
before return; no retries inside the evaluator (surfaces to the operation,
which records `status="failed"` for that chunk and halts).

### MCP packaging: out of scope

Per a direction call after slice D shipped, MCP packaging is **not
planned** for this branch or any follow-up. The chat agent reaches
the media tools directly via `build_project_tools` (slice D); the
studio reaches them via the bridge routes. There is no in-flight
need for an external (non-agent, non-studio) caller, so the MCP
boundary stays unbuilt.

### Morpheus agent integration — `pipeline/llm/`

```
pipeline/llm/morpheus_agent.py       (modify — surface MEDIA_TOOL_SKILLS, CONTEXT_QUERY_TOOLS, and EVALUATORS through existing tool registry as distinct groups; no new abstraction)
pipeline/llm/project_tools.py        (modify — build_project_tools registers each skill/context-tool/evaluator's pydantic schema as the LLM-facing tool definition; executor calls the body)
```

The LLM-facing tool definitions are generated **directly from the skill
schemas** — no hand-written tool specs that can drift from the pydantic
models. This is the form-fill surface: the agent fills the schema, the
executor runs the mechanical body.

### Tests — `tests/`

```
tests/
  test_media_tools_routes.py         (new — POST endpoints: auth, payload shape, revert cap)
  test_prompt_enrichment.py          (new — enrichment idempotence, media-kind branching)
  test_media_revisions.py            (new — 3-deep cap, revert ordering)
  test_skills_media_tools.py         (new — schema validation + mechanical dispatch for each media-tool skill; rejects malformed LLM form-fill payloads)
  test_skills_media_tools_schemas.py (new — every skill schema round-trips through project_tools.build_project_tools; no hand-edited tool specs)
  test_skills_media_tools_imports.py (new — AST-scans pipeline/agent/skills/media_tools/ for forbidden imports: orchestrator, manifest_*, phase3_*, agent/context/)
  test_context_query_tools.py        (new — ContextSnapshot envelopes are immutable + by-value; read tools never return live refs)
  test_context_query_no_writes.py    (new — AST-scans pipeline/agent/context/ for any persistence write call or manifest mutation)
  test_evaluators_envelope.py        (new — EvaluatorResult immutability + schema_version validation)
  test_evaluators_no_writes.py       (new — AST-scans pipeline/agent/evaluators/ for forbidden imports: skills, operations, persistence writes, manifest, context/read_*)
  test_visual_consistency_chunk.py   (new — mocks vision LLM; verifies form-fill validation + reject-on-malformed-output)
  test_mass_edit_operation.py        (new — chunked iteration, per-chunk commit boundary, halt-on-failure preserves prior chunks, skipped_no_edits path)
  test_mass_edit_schemas.py          (new — MassEditInput / FrameEditDirective / ChunkEvaluationForm round-trip through project_tools registry)
apps/morpheus-studio/src/components/timeline/__tests__/
  TimelineToolbar.test.tsx           (new — tool-mode toggling)
  GapContextMenu.test.tsx            (new — letter-press only when menu open; e/f/t routing)
  ClipContextMenu.test.tsx           (new — e/g routing)
```

## Implementation slice plan

Working tree above is the destination. This section is the order we land it. Each slice ends with a verifiable observation, not just "code compiles."

### Slice A — Frontend selection + toolbar button (stubbed backend)

- `useTimelineSelection` hook + Shift/Cmd-click on `TimelineBar`
- `TimelineToolbar` with the "Mass edit" button (enabled when ≥1 frame selected)
- `mediaTools.ts` service: `runMassEdit(projectId, frameIds, chunkSize?)` → POSTs to backend
- Progress UI placeholder (chunk N of M, status badges)
- Backend at this stage is a stub: accepts POST, returns fake `job_id`, doesn't run
- Verified with REP-Box `/repbox-analyze` per the institutional rule

Pure UX iteration. Locks the data contract for Slice B to fulfill.

### Slice B — Backend `mass_edit` end-to-end, live, no mocks (**chosen first**, in flight)

Live xAI vision + live Replicate edit + real project data. **No mocks anywhere in the production code path.** Tests come after live verification.

Files in the first commit of Slice B:

| Path | Purpose |
|---|---|
| `pipeline/llm/xai_client.py` | add `generate_json_with_images` (sibling to `generate_json_with_image`) |
| `pipeline/agent/skills/media_tools/__init__.py` | exports `MEDIA_TOOL_SKILLS` (starts with `edit_media` only) |
| `pipeline/agent/skills/media_tools/_schema.py` | shared types: `MediaRef`, `ProjectRef`, `FrameRef`, `EditMediaResult` |
| `pipeline/agent/skills/media_tools/edit_media.py` | skill body; calls `/internal/edit-image`; `reference_media_refs` accepted/logged but no-op |
| `pipeline/agent/context/__init__.py` | exports `CONTEXT_QUERY_TOOLS` |
| `pipeline/agent/context/_envelope.py` | `ContextSnapshot` |
| `pipeline/agent/context/read_timeline_state.py` | real read of timeline ordering + per-slot media refs |
| `pipeline/agent/context/read_media_metadata.py` | real read via `Assets.get_asset_by_rel_path` |
| `pipeline/agent/context/read_creative_brief.py` | real read of brief / concept / blueprint docs |
| `pipeline/agent/evaluators/__init__.py` | exports `EVALUATORS` |
| `pipeline/agent/evaluators/_envelope.py` | `EvaluatorResult` |
| `pipeline/agent/evaluators/visual_consistency_chunk.py` | calls `generate_json_with_images`; pydantic-validates output |
| `pipeline/agent/operations/__init__.py` | exports `OPERATIONS` |
| `pipeline/agent/operations/_envelope.py` | `OperationContext` |
| `pipeline/agent/operations/mass_edit/__init__.py` | exports `MASS_EDIT_OPERATION` |
| `pipeline/agent/operations/mass_edit/schema.py` | 5 pydantic types |
| `pipeline/agent/operations/mass_edit/operation.py` | sequential chunk loop, per-chunk commit |
| `pipeline/agent/operations/mass_edit/runner.py` | background task entrypoint; drives operation against `pipeline_jobs` |
| `web/routes/media_tools.py` | `POST /bridge/projects/{project_id}/operations/mass_edit` (creates job + dispatches background task) + `GET /bridge/projects/{project_id}/operations/{job_id}` (status) |
| `web/sidecar_app.py` (or wherever routers register) | mount the new router |

**Not in this commit (deferred to later slice B subcommits or follow-ups):**

- `prompt_enrichment.py` module — for v1, `mass_edit` passes `directive.issues` directly into `edit_media`'s `enrichment_context` dict
- Other skills (`regenerate`, `extend`, `add_frame`, `transition`, `revert`)
- Revert history persistence + Supabase migration
- Frontend (that's Slice A / C)
- Tests (live verification first; tests follow once behavior is confirmed)

**Slice B verification (live, local):** `curl POST /bridge/projects/{project_id}/operations/mass_edit` with a real project's `frame_ids` → poll `GET /bridge/projects/{project_id}/operations/{job_id}` → see status advance from `queued` → `running` → `complete` → confirm edited frames appear in storage and the manifest reflects them.

### Slice C — Frontend wire-up

- Replace stubbed backend in Slice A with the real route from Slice B
- Real progress UI driven by the GET endpoint poll
- REP-Box verification end-to-end

### Slice D — Agent chat integration

- Register `mass_edit` (and context/evaluator tools) in `build_project_tools`
- Synthesize natural-language framing so the chat agent can trigger `mass_edit` and report back
- (Optional later) allow LLM-driven mid-operation recovery / replan

### Slice E — Remaining skills + revert history + remaining frontend

Landed in sub-slices E-1 through E-8:

- **E-1** — `regenerate_media` + `revert_media` skills + per-frame
  sync bridge routes (`POST /bridge/projects/{p}/frames/{f}/edit`,
  `/regenerate`, `/revert`)
- **E-2** — `ClipContextMenu` (E/G/R) + `EditMediaModal` + select-tool
  right-click wiring
- **E-3** — `timelineToolMode` ('select' | 'gap') in store, Sel/Gap
  icon-only tool pills (cursor + I-beam), `GapContextMenu` (E/F/T),
  half-thumb gap detection in select-tool-mode handler, col-resize
  cursor in gap mode
- **E-4** — `extend_clip` skill + `POST /bridge/projects/{p}/clips/{f}/extend`
  against existing `/internal/extend-video` + `ExtendClipModal`
- **E-5** — `add_frame` skill + `POST /bridge/projects/{p}/frames/add`
  + `AddFrameModal`. **v2 now splices into the manifest**: derives
  the next free `f_NNN` id, generates the image at the conventional
  `frames/composed/{new}_gen.png`, then atomically rewrites
  `project_manifest.json` — finds the insertion index from the
  after / before anchors, bumps subsequent `sequenceIndex` by +1,
  inherits `beatId`/`sceneId`/`locationId`/`castIds`/`propIds` from
  the neighbor, writes the user prompt into `narrativeBeat`, and
  invalidates the workspace-snapshot cache so the timeline shows
  the new frame on the next refresh. Scene-pack graph nodes / cast
  bible updates / prompt-sheet generation stay out of scope — those
  are pipeline-phase concerns that re-populate on the next run.
- **E-6** — `transition_clips` skill + `POST /bridge/projects/{p}/clips/transition`
  + `TransitionClipsModal`. **v2 now dispatches Replicate
  `bytedance/seedance-2.0-fast`** instead of running a local ffmpeg
  xfade. The skill ffmpeg-extracts the last frame of the left clip
  and first frame of the right clip as anchor stills, uploads both
  via `/internal/upload-to-replicate`, and POSTs to seedance with
  `image` = first anchor, `last_frame_image` = last anchor,
  `duration` = caller's seconds (or `-1` for "let model choose"),
  and a baked-in HIDDEN_PROMPT instructing organic flow + natural
  motion + lighting/color/camera match across the seam. Optional
  user direction is appended as "Additional direction: …". Output
  lands at `video/transitions/{left}_to_{right}_{ts}.mp4`. In-
  timeline splicing of the result (replacing both source clips with
  the merged take) is a follow-up.
- **E-7** — `restore_revision_at_index` primitive (rotation, not
  swap) + `GET /bridge/projects/{p}/frames/{f}/revisions` (returns
  base64 data URLs for ≤3 thumbnails) + `POST /bridge/projects/{p}/frames/{f}/revisions/{index}/restore`
  + `RevertHistoryMenu` modal with 3-up thumbnail grid, wired as
  `H` in `ClipContextMenu`.
- **E-8** — `reference_media_refs` forwarding: `EditImageRequest`
  gains `reference_images: list[str]`, sidecar `edit_image`
  uploads each to Replicate and appends to `image_input`, skill
  body replaces the no-op log with real forwarding. `mass_edit`'s
  evaluator-emitted `reference_frame_ids` now actually reach the
  edit model.

## Out of scope for this branch (deferred to follow-up PRs)

- ~~**`add_frame` scene-pack / graph integration**~~ — **DONE**.
  After the manifest splice, add_frame now also creates a
  `FrameNode` in the project graph via `GraphStore.load()` →
  `graph.frames[new_id]` → `save_graph_projection(...)`. The new
  node inherits `scene_id` / `parent_beat_id` / `cast_visible` /
  `cast_ids` / `prop_visible` / `prop_ids` / `location_id` /
  `time_of_day` from the after_frame neighbor (or before_frame
  fallback). `sequence_index` on every existing frame at or after
  the insertion point is bumped by +1 to mirror the manifest. The
  new node's `composed_image_path` points at the freshly written
  PNG and status is set to `image_composed`. Live-verified against
  the demo project graph: f_011 lands at seq=3 with the right
  scene_id and cast_ids; downstream seqs all shift correctly.
- ~~**`transition_clips` in-timeline integration**~~ — **DONE**.
  After seedance generates the in-between clip, the skill now
  splits the output at its midpoint and concats each half into its
  neighbor (left clip gains the first half as a tail, right clip
  gains the second half as a head). Both source clips become
  versioned heads via `commit_chunk_edits` so the prior clips ride
  the revert stack just like any other edit. Net effect: the
  transition material "sits in between" the two clips in the
  timeline — playing them back-to-back shows the seedance fade
  exactly once. ffmpeg trim + concat re-encodes through libx264
  for codec safety. The raw seedance clip is preserved at
  `video/transitions/` for audit. Bridge route returns
  `{transition_rel_path, new_left_rel_path, new_right_rel_path,
  manifest_commit_id}` and logs one audit row per displaced clip.
- ~~**Slice D — agent chat integration**~~ — **DONE**. New module
  `pipeline/llm/media_tools_agent.py` exports
  `build_media_tools_agent_tools()` (12 OpenAI-style tool specs) and
  `make_media_tools_agent_handlers(project_root=...)` (sync handlers
  that wrap the async skill/operation entrypoints via `asyncio.run`).
  Wired into `pipeline/llm/project_tools.py:build_project_tools` and
  `make_project_tool_executor`. `_MUTATING_PROJECT_TOOLS` extended
  with the 8 mutating media tools (edit_frame, regenerate_frame,
  extend_clip, revert_frame, restore_frame_revision, transition_clips,
  add_frame, run_mass_edit) so the existing `allow_mutations=False`
  read-only mode correctly drops them and keeps only the 4 read
  tools (read_timeline_state, read_creative_brief, read_frame_media,
  list_frame_revisions). Owner derived from `project_root.parent.name`.
  Live-verified: 12/12 tools register, 4/4 in read-only mode, three
  read tools (timeline / brief / revisions) fire end-to-end through
  the executor with proper morpheus_tool_call telemetry.
- ~~**MCP packaging**~~ — explicitly dropped from scope (no planned
  non-agent / non-studio caller). The chat agent talks to the tools
  via `build_project_tools` and the studio via the bridge routes;
  that's the complete invocation surface.
- **Cloud `media_revisions` audit table** — v1 revision stack is
  file-only at `frames/composed/.revisions/{frame_id}/`. A Supabase
  table mirroring the stack for cross-device durability + audit
  trail is a follow-up.
- **Tests** — every slice was verified live (real LLM, real Replicate
  edit, REP-Box browser) per the "no mocks" contract. Unit tests
  with HTTP-boundary mocks are a follow-up, including the
  AST-enforced import rule tests called out in the spec.
- **Workspace cache invalidation** — `build_workspace_snapshot` has
  a per-project cache; mutating routes currently rely on the next
  natural rehydrate. Explicit invalidation after mutating routes
  is a small follow-up.
- ~~**Server-side media-format transforms**~~ — **DONE**. New
  `media/format_transforms.py` exports six pure ffmpeg/ffprobe
  helpers: `convert_aspect_ratio` (pad/crop/stretch to a target
  ratio), `convert_video_codec` (h264/h265/vp9/prores re-encode),
  `convert_image_format` (png/jpg/webp with quality), `extract_thumbnail`
  (still pull at a timestamp with optional width), `strip_audio`, and
  `extract_audio` (mp3/wav/aac/opus). The `transform_media` skill
  wraps these in a single schema-first surface, the bridge route
  `POST /bridge/projects/{p}/media/transform` exposes them with auth
  + project sandboxing, the studio service has `transformMedia()`,
  and the chat agent gets a 13th tool. Round-trip verified live with
  ffmpeg-generated test inputs across all six transforms (9 tests).
- Multi-user collaborative edit conflict resolution (not planned).

## Verification

**Branch state at plan completion (PR #99):**

- 5 plan commits + 17 code commits across 5 backend slices (B-1a/b/c, B-2, B-3) and 8 frontend+follow-up slices (C, E-1..E-8)
- All slices live-verified against real Supabase + real xAI vision + real Replicate edit + REP-Box browser sandbox per the "no mocks" contract
- 10 media-tools bridge routes mounted: `POST` for mass_edit dispatch, `GET` for mass_edit status, per-frame `edit/regenerate/revert`, per-clip `extend`, project-level `clips/transition` + `frames/add`, revisions `list + restore`
- Studio timeline header row: `[↖SEL] [I-beam GAP] [Mass edit] [IMAGE] [PROMPT] [VIDEO] [DISPLAY DIALOGUE]`
- Select-tool: right-click frame → `E` Edit · `G` Regenerate · `R` Revert · `H` History
- Gap-tool: click between frames → `E` Extend left · `F` Add frame · `T` Transition

**Plan consolidation status (earlier commit):**

1. `git log --oneline Media-Tools ^dev` showed five commits — working-tree plan → schema-first refactor → read/write split + context layer → mass_edit + evaluators → this consolidation
2. `git diff --stat dev..Media-Tools` showed only `docs/build_specs/media_tools_plan.md` changed across all five commits (plan-only branch state)
3. The spec doc now covers everything previously held only in chat:
   - Toolbar trigger + multi-frame selection + agent-driven invocation UX (Operation invocation surface section)
   - xAI vision client extension (`generate_json_with_images`)
   - Long-running operation pattern (job dispatch + polling, no SSE)
   - `edit_media` v1 limitation note (`reference_media_refs` accepted but not yet forwarded)
   - Implementation slice plan (A through E, with Slice B as the chosen first code commit)
4. No code, migrations, or CI changes shipped yet

**Slice B verification (next phase, live, local):** see the Implementation slice plan section.

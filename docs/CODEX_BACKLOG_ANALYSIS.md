# CODEX Backlog Analysis

## Executive summary
- Phase 2 is not serial in the obvious sense: Step 2b runs up to 20 frame-enricher subprocess workers in parallel via `ThreadPoolExecutor`, and Step 2b.5 runs up to 10 async Grok tagging calls in parallel via `asyncio.Semaphore`; the only intentional serialization is stage-to-stage, because tagging starts after all enrichment finishes. `run_pipeline.py:1918-1958`, `run_pipeline.py:3279-3344`, `graph/grok_tagger.py:1165-1239`
- The highest-confidence Phase 2 bug is not the semaphore, but the cache header wiring: both the frame enricher and Grok tagger reuse one batch-wide `cache_key`, and the async xAI client sends that value as `x-grok-conv-id`. If xAI treats that header as conversation affinity, parallel requests can be unintentionally serialized or throttled inside one shared conversation. This is an inference from code; I cannot verify xAI server behavior in-repo. `graph/frame_enricher.py:423-426`, `graph/frame_enricher.py:695-705`, `graph/grok_tagger.py:75-76`, `graph/grok_tagger.py:1139-1152`, `llm/xai_client.py:180-190`, `llm/xai_client.py:212-230`
- Team Console super-admin features are mostly missing backend, not just missing UI. `public.access_grants`, `public.contact_requests`, and `public.beta_signups` all exist in schema, but `web_gateway.py` only exposes read-only auth bootstrap/lookup flows and has no admin list/create/update endpoints for any of those tables. The current React console is static copy only. `supabase/schema.sql:27-41`, `supabase/schema.sql:68-87`, `web_gateway.py:237-303`, `web_gateway.py:919-969`, `apps/morpheus-studio/src/components/TeamConsoleWorkspace.tsx:255-345`
- The continuity validator save failure has a concrete in-repo root cause: validator auto-fix edges are created without `edge_id`, and `GraphStore.save()` revalidates every edge against the canonical contract before writing. One auto-added edge can therefore yield the observed single validation error. `graph/continuity_validator.py:648-655`, `graph/continuity_validator.py:850-861`, `graph/store.py:85-100`, `graph/schema.py:1329-1350`
- I did not find a Phase 3 file write that directly marks Phase 2 dirty. A second automatic `preproduction_build` can only come from `_ensure_pipeline_catchup()` seeing phases `0..3` still incomplete in the manifest or a surviving `pipelineInvalidations.phase_3`; the timestamp-preserving invalidation clear path is the main in-repo mechanism that can leave stale dirtiness behind. `server.py:1444-1477`, `server.py:1804-1845`, `server.py:2345-2354`, `workspace_api.py:575-607`, `workspace_api.py:610-636`
- Cover-art generation is effectively silent during the long wait. Phase 3g shells out to `sw_fresh_generation`, which blocks on `/internal/fresh-generation`; the backend only logs Replicate polling under the generic `VideoGateway` tag every 5 seconds and does not emit a `FreshGen` progress marker or ETA. `run_pipeline.py:934-998`, `skills/sw_fresh_generation:64-82`, `server.py:3779-3845`, `server.py:4912-4924`
- Frontend workspace refresh is duplicated and expensive. `ProjectWorkspace` polls `/api/projects/{id}/workspace` every 2s during generation, while the websocket also pushes a full `workspace_update` snapshot on connect, on every asset revision, and every 5s heartbeat. That means each active tab does redundant 50KB-class snapshot fetches plus websocket full pushes. `apps/morpheus-studio/src/components/ProjectWorkspace.tsx:17-23`, `apps/morpheus-studio/src/components/ProjectWorkspace.tsx:84-95`, `server.py:3276-3303`, `workspace_api.py:1926-1979`

## 1. Graph enrichment parallelism
The actual Phase 2 concurrency model is:

- Frame enrichment is parallelized at the pipeline layer, not inside `graph/frame_enricher.py`. `phase_2_morpheus()` builds one input per frame, then submits each frame to `_run_frame_enricher_cli_worker()` on a `ThreadPoolExecutor(max_workers=min(max_concurrent, len(inputs)))`, with `max_concurrent=20`. `run_pipeline.py:3294-3308`, `run_pipeline.py:1918-1958`
- Each frame-enricher worker is its own local agent subprocess via `run_agent(...)`, so up to 20 separate Grok-backed subprocess calls can be in flight at once. `run_pipeline.py:1869-1910`, `run_pipeline.py:1247-1371`
- Grok tagging is a separate stage that starts only after Step 2b has fully applied and saved enrichment results. That stage-level sequencing is intentional. `run_pipeline.py:3310-3338`
- Inside `tag_all_frames()`, the tagger creates all frame tasks eagerly with `asyncio.gather(*[_tag_one(fid) for fid in frame_ids])` and gates only the network section with `asyncio.Semaphore(concurrency)`, defaulting to `10`. There is no per-frame `await` loop that would make it one-by-one. `graph/grok_tagger.py:1165-1239`

What is actually “sequential” vs “parallel”:

- Step 2b and Step 2b.5 are sequential relative to each other. If the user is timing all of “phase 2”, that is expected. `run_pipeline.py:3279-3344`
- Within Step 2b.5 itself, the code is parallel-batched, not serial. For 30 frames at concurrency 10, the expected shape is roughly 3 waves. If a single Grok call takes 20-50s, a fully parallel batch should land closer to 60-150s total, not 600-1500s. I cannot verify real timings from code alone. `graph/grok_tagger.py:1169-1239`

False-serialization / throughput risks I do see:

- Both the frame enricher and tagger reuse one constant batch-wide cache key for every request. The xAI client maps that to `extra_headers={"x-grok-conv-id": cache_key}`. The header name implies conversation identity, not a pure prompt-cache namespace. If xAI serializes or rate-limits by conversation, this can make “parallel” requests queue behind one shared conversation id. This is the strongest code-level explanation for “feels sequential.” `graph/frame_enricher.py:423-426`, `graph/frame_enricher.py:695-705`, `graph/grok_tagger.py:75-76`, `graph/grok_tagger.py:1139-1152`, `llm/xai_client.py:180-190`, `llm/xai_client.py:212-230`
- `run_pipeline.py` hardcodes tagger concurrency by calling `tag_all_frames(PROJECT_DIR, api_key=xai_key)` and never overrides the default `concurrency=10`, even though the tagger CLI supports a `--concurrency` knob. `run_pipeline.py:3334-3338`, `graph/grok_tagger.py:1165-1170`, `graph/grok_tagger.py:1272-1304`
- Tagging saves once at the end of the entire batch, so a long tail frame delays all persistence and all batch-level completion logging. That is not network serialization, but it does make the batch look more stalled than it is. `graph/grok_tagger.py:1237-1246`

Safe parallelism increases:

- First fix the shared `x-grok-conv-id` behavior before increasing raw concurrency. Minimum change: stop sending the shared cache key as `x-grok-conv-id` for fan-out batch requests, or suffix it with `frame_id` so each request has isolated conversation affinity while preserving deterministic prompt-cache names elsewhere. Primary change site: `llm/xai_client.py`, with callers in `graph/grok_tagger.py` and `graph/frame_enricher.py`. `llm/xai_client.py:180-190`, `llm/xai_client.py:212-230`
- After that, expose tagger concurrency through env/config and test `10 -> 15` before `20`. The caller site is small. `run_pipeline.py:3334-3338`, `graph/grok_tagger.py:1168-1170`
- Add per-request status logging around tagger start and completion so you can distinguish “10 in flight, waiting on Grok” from “requests are not being dispatched.” Right now the tagger logs only batch start and per-frame completion/failure, not in-flight counts. `graph/grok_tagger.py:1198-1235`
- The frame-enricher path already logs batch progress with ETA after each worker completion; the tagger has no equivalent progress math. Reusing `_progress_eta_suffix()` style output from `run_pipeline.py` would make upstream throttling visible without changing behavior. `run_pipeline.py:220-240`, `run_pipeline.py:1948-1958`

## 2. Team Console super-admin features
What exists today:

- `public.access_grants` exists and is the canonical whitelist table. `supabase/schema.sql:27-41`
- `public.contact_requests` exists and matches the “pending waitlist/request” concept. `supabase/schema.sql:68-77`
- `public.beta_signups` also exists and is another plausible waitlist-ish source, but the user specifically asked for `contact_requests` “if it exists, or similar.” Both exist in schema. `supabase/schema.sql:79-87`
- The gateway already has generic Supabase read/write helpers (`supabase_rest_select`, `supabase_rest_write`) and viewer capability resolution, so the backend can add admin endpoints without a new data layer. `web_gateway.py:175-234`, `web_gateway.py:133-156`
- The current Team Console UI is static explanatory content only; there is no data fetch, form state, table rendering, or mutation path. `apps/morpheus-studio/src/components/TeamConsoleWorkspace.tsx:255-345`

What does not exist:

- No `web_gateway.py` route lists all grants, inserts a whitelist grant, revokes a grant, lists `contact_requests`, or updates request status. A repo-wide search only finds auth bootstrap/lookup plus the table helpers. `web_gateway.py:237-303`, `web_gateway.py:919-969`
- No frontend auth helper wraps such endpoints today. Existing auth client code only fetches `/auth/config`, `/auth/lookup`, and `/auth/bootstrap`. `apps/morpheus-studio/src/lib/auth.ts:16-31`

Minimum implementation path:

- This is both backend and frontend, but backend is the heavier missing piece because there are zero admin endpoints today.
- Suggested backend endpoints in `web_gateway.py`:
  - `GET /auth/admin/access-grants`
  - `POST /auth/admin/access-grants`
  - `PATCH /auth/admin/access-grants/{grant_id}` for revoke/expire/note updates
  - `GET /auth/admin/contact-requests`
  - Optional: `PATCH /auth/admin/contact-requests/{request_id}` for status changes
- Every route should require authenticated user + `viewer.isSuperAdmin` or at least the relevant capability from `resolve_viewer_from_email()`. Existing auth bootstrap code already resolves those booleans. `web_gateway.py:272-303`, `web_gateway.py:946-969`

Concrete plan with file paths and rough line counts:

- `web_gateway.py`: ~140-190 lines
  - Add request/response models for grants and requests.
  - Add `require_admin_viewer(request, capability)` helper near the auth helpers.
  - Implement the 4-5 endpoints using `supabase_rest_select` / `supabase_rest_write`.
- `apps/morpheus-studio/src/types/auth.ts`: ~25-40 lines
  - Add `AccessGrantRow`, `ContactRequestRow`, and payload types.
- `apps/morpheus-studio/src/lib/auth.ts`: ~35-60 lines
  - Add fetch helpers for the admin endpoints, reusing bearer token session handling already used for bootstrap.
- `apps/morpheus-studio/src/components/TeamConsoleWorkspace.tsx`: ~160-240 lines
  - Fetch grants/requests on the `members` / `requests` tabs.
  - Add grant-create form (email, role, optional expiry/note).
  - Render two simple tables with optimistic refresh.

Recommendation:

- Ship whitelist add + read-only requests list first. That is the minimum admin value.
- Defer request status mutation unless the operator workflow is already defined, because the schema has only `status text` and no reviewer metadata yet. `supabase/schema.sql:68-77`

## 3. Continuity validator pydantic error
Root cause:

- `validate_continuity(..., fix=True, project_dir=...)` always calls `_apply_fixes(graph, issues)` and then immediately persists the graph with `store.save(graph)`. `graph/continuity_validator.py:850-861`
- `GraphStore.save()` does not trust the in-memory model; it reconstructs raw data and runs `NarrativeGraph.model_validate(...)` before writing. `graph/store.py:85-100`
- `NarrativeGraph` rejects any edge missing a canonical `edge_id`. It explicitly errors when `edge.edge_id` is missing or mismatched. `graph/schema.py:1329-1350`
- Validator auto-fix edges are created by `_make_edge()` with only `source_id`, `target_id`, `edge_type`, and evidence. It does not set `edge_id`. `graph/continuity_validator.py:648-655`
- Therefore any auto-fix path that appends even one edge can trigger the exact failure on save. If only one edge was auto-added, one validation error is exactly what I would expect. `graph/continuity_validator.py:698-781`, `graph/schema.py:1331-1339`

Why this is a better fit than relaxing the model:

- The schema contract is correct: persisted edges should have stable canonical ids. `graph/schema.py:1136-1153`, `graph/schema.py:1329-1350`
- The bug is localized to validator-generated data cleanup, not to parser or enricher field permissiveness.
- I did not find evidence that CC parser edges have the same issue; parser edge creation explicitly sets canonical ids and provenance. `graph/cc_parser.py:1486-1495`

Minimum fix:

- Fix `_make_edge()` in `graph/continuity_validator.py` to populate:
  - `edge_id=canonical_edge_id(source_id, edge_type, target_id)`
  - a non-empty provenance payload, ideally `source_prose_chunk="auto_fixed_by_validator"` and `generated_by="continuity_validator"`
- Do not relax `NarrativeGraph` validation. That would hide malformed graph writes from future callers.

Secondary validation risk:

- `NarrativeGraph` also enforces non-empty `provenance.source_prose_chunk` on all node registries, but not on edges. The current continuity failure is edge-id specific, not a node provenance issue. `graph/schema.py:1297-1315`

## 4. Pipeline cold-start rc=1 retrospective
What `_ensure_pipeline_catchup()` actually does:

- It will respawn `preproduction_build` only if phases through 3 are not all `complete`, or if `pipelineInvalidations` still contains `phase_3`. `server.py:1449-1459`, `server.py:1804-1845`
- It does not inspect “Phase 3 wrote artifacts” directly. The decision is manifest status plus invalidation state. `server.py:1435-1477`
- When a preproduction job succeeds, the server clears invalidations for phases 1/2/3, but only if their `dirtyAt` is `<= started_at` for that run. Newer invalidations survive on purpose. `server.py:2345-2354`, `workspace_api.py:610-636`

What I could verify in-repo:

- Phase 3 itself marks `phase_3` complete and `phase_4` ready via `advance_phase(3, 4, dry_run)` after its work finishes. `run_pipeline.py:4117-4154`, `run_pipeline.py:509-536`
- I did not find any Phase 3 code path that calls `mark_pipeline_invalidation(..., start_phase=2 or 3)` or `rewind_manifest_phases(..., start_phase=2 or 3)`. The file-change invalidation helper only marks graph/reference/prompt/frame outputs dirty from phases 4 or 5, and reports/cover files are not tracked there at all. `workspace_api.py:675-778`
- Because of that, I do not see evidence that “Phase 3 writes” themselves re-mark Phase 2 dirty.

Most plausible in-repo explanations for the second `preproduction_build`:

- A stale `phase_3` invalidation survived completion because it was written after the job’s `started_at`, so `clear_pipeline_invalidations(..., not_after=started_at)` intentionally preserved it. `server.py:2345-2354`, `workspace_api.py:623-633`
- One of phases `0..3` was still not `complete` in `project_manifest.json`, so `_phases_complete_through(manifest, 3)` stayed false. `server.py:1435-1451`
- I cannot verify from code alone which of those happened in the reported run, because the repo does not include the failing project’s manifest and `ui_workspace_state.json`.

Recommended debug marker:

- When `_ensure_pipeline_catchup()` chooses `preproduction_build`, log the exact decision basis: phase completeness for `0..3`, current invalidations payload, and artifact progress. Today it only spawns. `server.py:1804-1845`

## 5. Cover art logging gap
What the code does now:

- Phase 3g calls `_generate_project_cover_art()`, which shells out to `skills/sw_fresh_generation` with a 240s timeout. `run_pipeline.py:4117-4121`, `run_pipeline.py:964-986`
- `sw_fresh_generation` performs one blocking `POST /internal/fresh-generation` and prints nothing until the HTTP call returns or fails. `skills/sw_fresh_generation:64-82`
- The backend does log request receipt under `FreshGen`, but Replicate polling logs are emitted by `_poll_replicate_prediction()` under the unrelated `VideoGateway` tag every 5 seconds. `server.py:3786-3794`, `server.py:4912-4924`

So yes: from the Phase 3g caller’s perspective, the loop is effectively silent until completion.

Minimum logging change:

- Add a log line immediately after Replicate returns a non-terminal prediction id inside `_generate_with_fallback()`, e.g. `FreshGen: prediction={id} entered polling for {output.name}`. Primary site: `server.py` right after `prediction_id = pred_data.get("id", "")` and before `_poll_replicate_prediction(...)`. `server.py:3501-3503`, `server.py:3530-3532`
- Rename or duplicate the poll log tag from `VideoGateway` to something shared like `ReplicatePoll` or caller-specific `FreshGen` when invoked from fresh generation, so cover-art progress is searchable. `server.py:4919-4922`

ETA to UI:

- Cheap server-side: include `prediction_id`, `started_at`, and last polled `status` in a lightweight worker/job payload so the existing websocket can show “queued / starting / processing” text. That is low complexity and mostly plumbing. `server.py:2216-2230`, `server.py:3276-3303`
- Real ETA is expensive/unreliable unless Replicate exposes duration estimates per prediction; the current code only has elapsed time, not upstream ETA metadata. I cannot verify ETA fields in-repo because the response shape is not modeled here.

## 6. Frontend polling cost
Yes:

- `ProjectWorkspace` sets `refreshIntervalMs = 2000` whenever workers are running or project status is one of `generating_assets`, `generating_frames`, `generating_video`. `apps/morpheus-studio/src/components/ProjectWorkspace.tsx:18-23`
- That interval calls `API.workspace.get(projectId)` every tick. `apps/morpheus-studio/src/components/ProjectWorkspace.tsx:24-37`, `apps/morpheus-studio/src/components/ProjectWorkspace.tsx:84-95`
- `WorkspaceAPI.get()` fetches the full workspace snapshot and normalizes full entities, storyboard frames, timeline frames, messages, and reports. `apps/morpheus-studio/src/services/api.ts:298-357`
- In parallel, the websocket sends a full `workspace_update` snapshot on connect, on every asset revision, and every 5 seconds even with no changes. `server.py:3275-3303`

Quick fix sketch:

- Stop interval polling while websocket is connected and healthy; keep polling only as a reconnect fallback.
- If you keep polling, switch active-generation polling from 2s to 10-15s and fetch a lighter endpoint such as `/api/projects/{id}` or `/api/workers` instead of `/workspace`.
- Longer-term, split `/workspace` into a light project/workflow summary and lazy-load heavy collections (`entities`, `timelineFrames`, `dialogueBlocks`) by tab.

Smallest code path:

- Frontend-only first pass in `ProjectWorkspace.tsx`: gate the interval behind websocket connection state and remove `refreshWorkspace()` on `worker_update`/`project_update` because the socket already pushes full snapshots. `apps/morpheus-studio/src/components/ProjectWorkspace.tsx:39-95`
- Backend follow-up: stop sending unconditional full websocket pushes every 5s; send worker heartbeat separately and reserve `workspace_update` for revision changes. `server.py:3280-3303`

## Backlog ordered by unblocking impact
1. Fix continuity auto-fix edge creation so validator saves stop failing: populate canonical `edge_id` and validator provenance in `graph/continuity_validator.py`. `graph/continuity_validator.py:648-655`, `graph/store.py:97-100`, `graph/schema.py:1329-1350`
2. Decouple parallel Grok requests from the shared `x-grok-conv-id` header and then expose tagger concurrency as a config knob. This is the most plausible code-level cause of Phase 2 “feels sequential.” `graph/frame_enricher.py:423-426`, `graph/grok_tagger.py:75-76`, `llm/xai_client.py:180-190`
3. Add catch-up decision logging in `_ensure_pipeline_catchup()` so the next unexpected `preproduction_build` shows whether the trigger was incomplete manifest state or a surviving invalidation. `server.py:1804-1845`, `workspace_api.py:610-636`
4. Implement backend admin endpoints for `access_grants` and `contact_requests`, then wire `TeamConsoleWorkspace` to them. Without backend routes, the super-admin UI cannot do real work. `supabase/schema.sql:27-41`, `supabase/schema.sql:68-87`, `web_gateway.py:175-234`, `apps/morpheus-studio/src/components/TeamConsoleWorkspace.tsx:255-345`
5. Add explicit cover-art polling markers around Replicate prediction creation/polling so long Phase 3g waits are visible in Railway logs and job status. `run_pipeline.py:981-988`, `server.py:3501-3503`, `server.py:4912-4924`
6. Remove redundant active-generation `/workspace` polling and rely on websocket snapshots or a lighter summary endpoint. This is the fastest frontend perf win with minimal product risk. `apps/morpheus-studio/src/components/ProjectWorkspace.tsx:18-23`, `apps/morpheus-studio/src/components/ProjectWorkspace.tsx:84-95`, `server.py:3275-3303`

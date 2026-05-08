# Remember

> **Priority 0 — Agents read this FIRST.**
>
> Persistent project-level notes that every agent should be aware of.
> These are lessons learned, gotchas, critical context, and decisions
> that affect how work should be done on this project.

---

## ARCHITECTURAL DECISION: 8-Phase Pipeline + REP Prose Coordination (2026-04-28)

**Status:** APPROVED — Implementation ACTIVE. Consolidated plan:
`docs/pipeline_redesign.md`. REP protocol spec:
`build_specs/rep_prose_coordination_spec.md`.

**Decision:** Split the old narrative phase into two first-class phases and
renumber the pipeline to `0-7`:

```
0 Onboard
1 Creative Outline
2 Creative Writer Parallel (REP)
3 Graphing
4 Reference Image Populate
5 Frame Generation
6 Video Generation
7 Video Export
```

Phase 1 now uses the Stage 1 Grok 4.2 reasoning model
(`grok-4.20-reasoning`) for the scene mapper and Creative Coordinator outline
pass, then produces `creative_output/outline_skeleton.md`, deterministic Bible
artifacts under `bible/`, and per-scene Scene Packs under `scene_packs/`.
Phase 2 writes scene drafts through a prose REP loop using
`grok-4-1-fast-reasoning` workers and assembles `creative_output/creative_output.md`.
Phase 2 also runs the graph-rule/schema counterwave against the assembled text
and re-runs affected writers until frame contracts, canonical IDs, controlled
enums, and visible-cast contract bundles are resolved. Phase 3 is the
deterministic graph projection from that already-parsable text: parser,
deterministic token/tag passes, validators, prompt assembly, and materialization.

**Morpheus Agent rule:** the graph is a derived artifact. The existing
MorpheusAgent QA tier is `intent == "chat"` and the Action tier is
`intent == "execute"`. Action tools edit Phase 2 text documents
(`outline_skeleton.md`, `creative_output/scenes/scene_NN_draft.md`,
`creative_output.md`), reassemble if needed, and call dirty marking so Phase 3+
rehydrates. Do not edit `graph/narrative_graph.json` directly for creative or
narrative changes.

**Position blocks:** deterministic graph projection emits
`position_block_token` fields from writer-provided cast, prop, and location
frame states. Prompt assembly includes those tokens so image/video prompts
receive stable blocking anchors.

**Database note:** phase columns were already unconstrained integers. Migration
`20260428000000_pipeline_8_phases.sql` adds the Phase 1 creative-outline
approval timestamp and the `rep_coordination_stall` alert kind.

---

## ARCHITECTURAL DECISION: CC-First Deterministic Graph Construction (2026-04-11)

**Status:** APPROVED — superseded by the 2026-04-28 Phase 2 REP counterwave
where it previously assigned LLM frame enrichment to graphing. Full spec at
`build_specs/cc_first_deterministic_spec.md`.

**Decision:** Eliminate LLM-based entity seeding, frame parsing, dialogue
wiring, and graph-time composition. Phase 2 writers now author the frame
contract fields directly; Phase 3 deterministically parses and validates them.

### Architecture
```
CC (Grok reasoning) → outline_skeleton.md  (///CAST, ///LOCATION, ///PROP, ///SCENE, ///SCENE_STAGING, ///DLG)
REP prose writers   → creative_output.md   (/// frame markers + ///FRAME_CONTRACT + ///CONTRACT + ///SENSITIVITY)
                 ↓
Step 3a: Python parser (graph/cc_parser.py) — deterministic, <5 seconds
  → CastNodes, LocationNodes, PropNodes, SceneNodes (with staging_plan)
  → FrameNodes with sequence linking + base cast states
  → DialogueNodes via ///DLG excerpt pointers (verbatim source text, never copied)
  → All edges (FOLLOWS, APPEARS_IN, AT_LOCATION, DIALOGUE_SPANS, etc.)
                 ↓
Step 3b: Apply writer frame contracts + deterministic position tokens
  → CastFrameState, PropFrameState, LocationFrameState from Phase 2 text
  → FrameComposition, FrameEnvironment, FrameDirecting from ///FRAME_CONTRACT
  → Optional legacy frame enricher only when MORPHEUSWIRE_FRAME_ENRICHER_ENABLE=1
                 ↓
Step 3b.5: Deterministic cinematic tag assignment (graph/frame_enricher.py) — per-frame tag assignment
  → Reads complete frame node data (cast states, composition, environment, directing)
  → Selects a stable D/E/R/A/C tag family from graph state without a model call
  → Assigns a single deterministic tag per frame (e.g. D01.det, E01.det, R01.det)
  → Tag DEFINITION text injected into generation prompts (replaces old F01-F18 shot descriptions)
                 ↓
Step 3c: Continuity validator (graph/continuity_validator.py) — audit-only
  → Spatial consistency, staging plan compliance, cast state deltas, dialogue coverage
                 ↓
Step 3d: Prompt assembly + materialization (existing code, unchanged)
```

### Key Design Decisions
- **Entity rosters** use schema-ready `///CAST`, `///LOCATION`, `///LOCATION_DIR`, `///PROP` tags mapping directly to schema fields
- **Dialogue** uses `///DLG` excerpt pointers (src_start/src_end/src_lines) — parser extracts verbatim from creative_output.md, CC never copies text
- **Scene staging** uses `///SCENE_STAGING` with start/mid/end beats defining `screen_position`, `looking_at`, `facing_direction`, and `eye_direction` per character. Body facing is torso orientation, looking_at is the semantic attention target, and eye_direction is the rendered gaze relative to the face.
- **Frame markers** are lean: `cast`, `cam`, `dlg`, `cast_states`, `looking_at`, `facing_towards`, `eye_direction` — NO tag, shot, angle, movement, or duration. `looking_at`, `facing_towards`, and `eye_direction` are REQUIRED whenever cast are visible.
- **Cinematic tags** assigned by deterministic graph logic, not by a separate LLM tagger agent. Tag definitions are textual composition directives injected into prompts
- **visible_description REMOVED** from legacy frame-enricher output — redundant with location.directions[camera_facing] (api.py fallback handles it)
- **Duration** computed downstream by prompt_assembler from tag characteristics + dialogue timing
- **FormulaTag enum (F01-F18) REPLACED** by CinematicTag model with full taxonomy fields

### What's Eliminated
| Old | New | Cost Impact |
|-----|-----|-------------|
| Agent 1 (Entity Seeder) | Python parser | $0 |
| Agent 2 (Frame Parser) | Python parser | $0 |
| Agent 3 (Dialogue Wirer) | Python parser | $0 |
| Agent 4 (Compositor) | Phase 2 writer frame contracts + schema counterwave | normal path $0 after writing |
| Agent 5 (Continuity) | Python validator | $0 |
| F01-F18 formula tags | Deterministic cinematic tag assignment | $0 |

### Implementation Order
1. `graph/schema.py` — Add StagingBeat, CinematicTag; replace FormulaTag enum
2. `graph/cc_parser.py` — Python parser (new)
3. `graph/prose_schema_counterwave.py` — Phase 2 schema repair signals
4. `graph/frame_enricher.py` — deterministic contract application, position blocks, and cinematic tag assignment
5. `graph/continuity_validator.py` — Rule-based validation (new)
6. `graph/prompt_assembler.py` — Replace FORMULA_SHOT/FORMULA_VIDEO with CinematicTag.ai_prompt_language
7. `agent_prompts/creative_coordinator.md` — Add ///TAG format spec, remove dur/tag/shot fields
8. `run_pipeline.py` — Graphing runs as Steps 3a → 3b → 3b.5 → 3c → 3d
9. Archive Morpheus Agent 1-4 prompts

---

## Handler Layer (2026-04-11)

- **`handlers/` directory** is the media generation abstraction layer. All 5 handlers share `BaseHandler` (base.py) for Replicate API calls, retry, polling, fallback chains, and error classification.
- **p-image ALWAYS outputs JPG** — there is no `output_format` param. The upscaler (`p-image-upscale`) converts to PNG when `output_format="png"` is set. Non-upscaled cast images are raw JPG saved with `.png` extension.
- **nano-banana-2 vs nano-banana-pro** have different input schemas. `_adapt_input_for_model()` in base.py strips unsupported params per model. Do NOT pass `safety_filter_level` to nano-banana-2 or `google_search` to nano-banana-pro.
- **4K capacity rescue** in the frame handler downgrades to 2K + `allow_fallback_model=true` on nano-banana-pro. The `downshifted` flag in `FrameOutput` signals this happened.
- **Grok video duration** is clamped 2-15s (pipeline constraint). Model supports 1-15s but <2s is unreliable.
- **Location grid handler** has NO fallback chain — it goes direct to nano-banana-pro per design spec.
- **Storyboard cell extraction** assumes the model generates a uniform grid. The layout string (e.g. "2x2") MUST match the prompt's grid instructions or cells will be mis-cropped.

## Batch Concurrency (2026-04-11)

- **`BaseHandler.generate_batch(inputs, max_concurrent=10)`** runs up to 10 `generate()` calls concurrently via `asyncio.Semaphore(10) + asyncio.gather()`. Returns a `BatchResult` with per-item results + total/succeeded/failed counters.
- **Individual failures are graceful** — each handler overrides `_make_error_output(inp, exc)` to return a typed error output (preserves ID fields like cast_id, frame_id, etc.). One failure does NOT kill the batch.
- **5 batch endpoints** added to server.py: `POST /internal/batch-generate-{image,frame,video,location-grid,storyboard}`. Each accepts `{"items": [...], "max_concurrent": 1-10}` and returns `{"results": [...], "total": N, "succeeded": N, "failed": N}`.
- **Shared http_client** — all concurrent requests in a batch share the same `http_client` instance from the handler constructor. The handler is created once, runs the batch, then closed.
- **max_concurrent is clamped 1-10** by Pydantic `Field(ge=1, le=10)` on the batch request models.

## Handler Wiring (2026-04-11)

- **3 endpoints rewritten** to delegate to handlers: `/internal/generate-image` → `cast_image`, `/internal/generate-frame` → `frame`, `/internal/generate-video` → `video_clip`. All pass `http_client` and `REPLICATE_API_TOKEN` from server globals.
- **2 new endpoints added**: `/internal/generate-location-grid` (LocationGridHandler), `/internal/generate-storyboard` (StoryboardHandler).
- **Handler output paths differ from endpoint output paths** — every rewritten endpoint uses `shutil.move()` to relocate the handler's output to the caller's requested `output_path`. The handler writes to its own directory structure (e.g. `frames/composed/`), then the endpoint moves the file.
- **Shared helpers NOT deleted**: `_generate_with_fallback`, `_upload_to_replicate`, `_replicate_predict`, `_poll_replicate_prediction`, `_download_file`, `_classify_replicate_error`, `_log_composition`, `_build_prediction_error` are all still in server.py — used by `/internal/edit-image` and `/internal/fresh-generation`.
- **grid_generate.py** delegates to `StoryboardHandler.generate()` for model chain + API + cell extraction. `split_grid()` has been removed — `StoryboardHandler._extract_cells()` is the sole cell-splitting path. The grid guide PNG is passed as the first reference image to the handler.
- **Backward compat**: All new request model fields (cast_id, media_style, frame_id, dialogue_text) are Optional with defaults. Existing callers need no changes.
- **generate-video now requires image_path** — the VideoClipHandler needs a frame image. Prompt-only video generation is no longer supported via this endpoint (was never used in practice).

## Location Type Threading (2026-04-11)

- **`LocationNode.location_type`** controls which 2×2 grid template the location grid handler uses. Valid values: `"interior"`, `"exterior"` (default `"exterior"`).
- **The CC parser** sets `location_type` on every `LocationNode` based on INT/EXT from scene headings. Interior rooms/enclosed spaces → `"interior"`. Open areas/streets/gardens → `"exterior"`.
- **Prompt assembler** (`assemble_location_prompt`) maps `loc.location_type` → `template_type` in the output dict. Falls back to `"exterior"` if value is None or unrecognized.
- **Asset generator** (`graph_generate_assets`) reads `template_type` from the prompt JSON and passes it to `/internal/generate-location-grid`.
- **Full thread**: graph schema → entity seeder → prompt assembler → prompt JSON → asset generator → server endpoint → handler.

---

## Scene Mapper Pre-Pass (Phase 1.5) (2026-04-20)

**File:** `graph/scene_mapper.py`. Runs in `run_pipeline.phase_1_narrative` BEFORE the creative_coordinator agent.

- Direct xAI call (not an agent — no tool belt) over the concatenated source text.
- Produces `source_files/scene_map.json` with an ordered list of scenes (title, line range, cast/location hints, arc position, summary).
- Cache key: `build_prompt_cache_key("scene-mapper", project_id, sha256(source)[:16])`.
- The CC's prompt now opens with a "Scene Map Contract" — the agent reads this map to pre-allocate frameBudget across the entire arc instead of front-loading the opening.
- Scene-coverage gate in `quality_gate_phase_1`: counts `///SCENE:` blocks in `creative_output.md` vs `scene_map.scenes.length`. <80% fails the gate. Prevents the "story stops mid-arc because the budget was eaten by the opening" failure.
- Skipped on resume or when `XAI_API_KEY` isn't set.

## Hydration Debounce (per-project) (2026-04-20)

**File:** `web_gateway.py`, `_hydrate_project_assets_for_replica`.

- 30s TTL via module-level `_hydrate_last_run: dict[str, float]`.
- Every `/runtime/*` HTTP call, `/workers` poll, and WS reconnect previously re-hydrated `screenwire_project_assets`. For mid-pipeline projects with 200+ asset rows, the sidecar's event loop saturated → 45-50s response times → uploads queued behind the backlog.
- Use `force_hydrate=True` only when first-render correctness depends on it (e.g., `bridge_select`). All other callers piggyback on the cache.
- Use explicit `None` sentinel on the cache lookup so a fresh-process `monotonic()` value (small at startup) doesn't accidentally short-circuit the first hydrate.

## Inline Image Tagging on Upload (2026-04-20)

**File:** `server.py::upload_entity_image`, `image_tagger.py::tag_image`.

- Uploaded entity images get the overlay label IN-LINE before `_sync_project_asset_if_needed`. The Sentinel watcher is too racy (watchdog fires on a background thread after a 0.5s debounce) — if sync wins the race, the remote Supabase copy goes up untagged and the worker pulls a label-less reference. nano-banana-pro then has no visual cue to associate the upload with the cast name in the prompt.
- Label source: `entity["name"]` from the workspace snapshot — same string the UI card renders. NOT `resolve_label`'s filename inference, which can drift from the display name.
- `tag_image` now accepts `force: bool = False`. When True, drops the stale manifest entry so re-uploads at the same canonical path get re-tagged. Required because the manifest's "already tagged" check otherwise short-circuits.
- Filenames stay stable at `{entity_id}_ref{ext}` — that's the path `reference_collector` resolves via `graph.cast[cast_id].composite_path`. The overlay carries the human name, the filename carries the stable id.

## Prop Blocking + Cast↔Prop Relations (2026-04-20)

**Schema:** `graph/schema.py`.

- New `PropRelation` enum: 26 verbs covering manual contact (holding, grasping, placing, passing), body contact (sitting_on, leaning_on, wearing), and visual/implied (looking_at, examining, behind, near). Lowercase snake_case so prompt_assembler can drop them into sentence fragments.
- `PropFrameState` gained `screen_position` (same 5-step ladder as cast: frame_left … frame_right), `size_hint`, and `interacting_cast: dict[cast_id, PropRelation.value]`.
- `CastFrameState` gained `prop_relations: dict[prop_id, PropRelation.value]` — mirror of `PropFrameState.interacting_cast`.
- `StagingBeat` gained `prop_positions` and `prop_cast_relations` so the CC parser can pin scene-level prop blocking.

**Mirror invariant** (`graph/frame_enricher.apply_frame_enrichment`):
- `CastFrameState.prop_relations[prop_id] == PropFrameState.interacting_cast[cast_id]` for every (cast, prop) pair.
- The enricher emits both sides; the loader fills in whichever side the model omitted so a reader pulling from either entity gets the same answer. Don't read one side without the other being kept in sync.

**Enricher input** (`graph/frame_enricher._build_inputs`): `props_in_scene` now carries `previous_frame_state` per prop so the model can propagate "Lyra holding needle" forward instead of reinventing the relation each frame.

**Prompt assembler** (`graph/api._build_blocking_lines`): renders cast lines with verb-grouped relations (`"holding needle | leaning on workbench"`) AND emits per-prop blocking lines (`"needle | at frame_center | held by Lyra, looked at by Kael"`). `_PROP_VERB_PASSIVE` flips active verbs to passive voice for the prop-anchored render.

## Dialogue Is a Single Speaker Frame (2026-04-26)

**File:** `graph/cc_parser.py`.

The mental model: one spoken speaker turn consumes one primary `dlg` frame in the frame budget. Estimated speaking time is still tracked at ~2.5 words/sec, but long lines do not spill into adjacent reaction/listener frames. If a line needs more runtime than the primary clip can cover, Phase 5 records and uses video-extension metadata for that same frame.

- **Frame budget rule**: `N` speaker turns ⇒ `N` dialogue frames. Do not add reaction frames solely to host overflow captions.
- **Extension decision**: `_estimate_dialogue_duration_sec` decides whether `DialogueNode.video_extension_required` is needed. Overflow uses `xai/grok-imagine-video-extension` seeded from the last 3 seconds of the primary frame's generated clip; Phase 5 trims the returned overlap and stitches only the new continuation after the original clip.
- **Legacy splitter**: `_split_dialogue_line_across_frames` remains for older graph snapshots, but new `///DLG` parsing leaves `frame_segments=[]` and keeps `start_frame == end_frame == primary_visual_frame`.
- **`_estimate_dialogue_duration_sec`** uses `_DIALOGUE_WORDS_PER_SECOND = 2.5`.

**UI invariant** (`TimelineBar`, `MainStage`, `MobileTimelineTray`, `TimelinePanel`): new dialogue blocks should link to the primary frame only. The sequence-range check (`startFrame ≤ frame.sequence ≤ endFrame`) is a last-resort fallback for legacy snapshots only.

**Caption invariant**: captions render on the primary dialogue frame. Reaction/listener frames are not dialogue overflow targets in new parses.

## Server-Exposed `dialogueIds` (Plural) Per Frame (2026-04-20)

**File:** `workspace_api.py` timeline frame builder.

- Frames now carry `dialogueIds: string[]` (every linked DLG), not just the legacy single `dialogueId` (first DLG only).
- `TimelineFrame.dialogueIds?: string[]` in `apps/morpheus-studio/src/types/index.ts`.
- The legacy `dialogueId` stays for back-compat; UI filters check both, but `dialogueIds` is authoritative.

## Preview / Export / Clip Surface Separation (2026-04-20)

Three distinct UI surfaces that were previously confusingly overlapping:

1. **`MainStage.FullVideoPreview`** (rendered for status `complete` / `generating_video`) — plays the FULL assembled program via `<video src={reports.finalExport}>` with native controls. Selecting a frame in the timeline seeks the playhead to that clip's start (`selectedFrameOffset = Σ frame[0..N-1].duration`). Pending seeks are queued on `pendingSeekRef` and drained on `loadedmetadata` so seeks land even when the user clicks before the video has loaded. Has its own "Export final video" CTA.
2. **`VideoExportWizard`** — full video only. The clip option was removed entirely (and its `selectedFrame` plumbing). Empty state explicitly says the final assembled video isn't ready yet.
3. **`TimelineBar` clip modal** (`activeClipFrame` + `createPortal`) — the ONLY surface that previews a single clip. Click a clip → portal pop-up autoplays its `videoUrl` with prev/next chrome.

## `mediaStylePrefix` Sync Invariant (2026-04-20)

**File:** `server.py::set_project_concept`.

When `payload["mediaStyle"]` (the slug) changes, `onboarding["mediaStylePrefix"]` MUST be refreshed from `graph.prompt_assembler.MEDIA_STYLE_PREFIX[slug]`. Otherwise the prefix string handed to image generation drifts from the slug — the prefix is what nano-banana-pro actually reads, the slug is just a key.

`MEDIA_STYLE_PREFIX` is duplicated between `create_project.py` and `graph/prompt_assembler.py`. Source of truth is `graph/prompt_assembler.py` — `server.py` imports from there.

## Cache-Key Helper (2026-04-20)

**File:** `llm/xai_client.py::build_prompt_cache_key(namespace, *parts) -> str`.

All Grok calls that benefit from prompt cache reuse (scene mapper, frame enricher, project tools) share this helper for `x-grok-conv-id` header generation. Conventions:

- First arg is a stable namespace string (`"scene-mapper"`, `"frame-enricher"`, `"project-tools"`).
- Subsequent args are stable inputs (project_id, content hash, taxonomy text). The output is `sha256(namespace + parts).hexdigest()[:32]`.
- Same inputs ⇒ same cache key ⇒ Grok prompt cache hit. Use sparingly for per-frame variants (the cache key should bucket calls that genuinely share long prompt prefixes).

## Phase 2C Hard Halt Policy (2026-04-23)

Pipeline exits 87 on any unresolved ERROR-severity validation issue in Phase 2C. This is NOT a soft warning—it blocks Phase 3+ until the graph is fixed. **Never set `MORPHEUSWIRE_CONTINUITY_HALT_ON_ERROR=soft` in production.** Soft mode exists only for legacy tests and degraded-data recovery runs. Operator runbook: `docs/runbooks/observability_debugging.md` (section: Phase 2C Continuity Halt).

## Observability & Operator Debugging (2026-04-23)

**Canonical reference:** `docs/runbooks/observability_debugging.md` — comprehensive operator guide for live incident debugging.

**New OTel-based workflow (Wave 2):**
- **Server-owned correlation IDs** — no longer trust `x-correlation-id` client headers. Gateway mints a fresh UUID4 at request entry.
- **W3C traceparent propagation** — trace IDs and span IDs flow across the web → worker boundary via environment variables and job payloads.
- **Worker Overlay UI badge** — every failure card's `correlation_id` badge is a deep-link to Grafana/Datadog, auto-filtering by `correlation_id + trace_id`.
- **Distributed trace view** — click "View Trace" to jump to Jaeger/Tempo and see the full span chain across services.
- **Target time-to-root-cause: 15 seconds** (down from 60 with the old grep drill).

**Deprecated (as of 2026-04-23):**
- **SSH + `railway logs | grep <cid>`** is no longer canonical for normal pipeline errors. Only use the grep drill for boot-stage failures (container crash loops, import errors during startup). When the structured sink is online, use the OTel workflow and UI badge.

**Six failure scenarios in the runbook:**
1. Replicate 429 rate limit — handler retry + backoff, check Replicate quota
2. xAI timeout — circuit breaker trip, auto-recover in 30s, check xAI status page
3. Phase 2C continuity halt (exit 87) — design validation failure, fix the input, don't retry
4. Preflight score block (exit 88) — input quality gate, escalate if threshold is wrong
5. FFmpeg concat failure — frame codec/duration mismatch, check individual frame generation
6. Supabase upload stall — network/rate limit, increase timeout or reduce concurrency

**On-call operators:** Read the runbook before your shift and complete the three tabletop exercises (5 min each) to practice the workflow.

## Phase-3 Loop, Partial Checkpoints, and Clear-Failure Workflow (2026-04-24)

**Context:** On 2026-04-24 multiple projects (`interknotted_*`, `e2e_test_*`, `test_spa*`) entered an infinite dead-letter → re-queue → dead-letter loop on Phase 3. Root cause was three independent bugs reinforcing each other across the queue, worker, and runtime layers. The Phase-3 loop guardrails bundle ships a canonical fix:

- **New manifest status value: `'blocked'`.** Phase partial-checkpoints a state that is terminal (pipeline does NOT auto-advance) but NOT complete (catch-up does NOT re-queue). Used today for Phase 3's reference-asset gate and pattern-ready for any future phase that needs "pause, operator, fix this, then `/clear-failure` + `/retry`" semantics. Do NOT treat `status='blocked'` like `status='error'` — it is a structured checkpoint, not a crash.
- **Dead-letter rows are terminal without `POST /clear-failure`.** The old flow where `/retry` silently flipped `status='error'` → `'queued'` on a dead-lettered row is now a **409**. Always: (1) inspect `payload.failure_cause`, (2) heal the underlying condition, (3) `POST /clear-failure` to reset `attempt_count=0` + wipe `dead_lettered`, (4) `POST /retry`. The claim-RPC migration `20260424093054_phase3_claim_rpc_dead_lettered_guard.sql` enforces this at the database so a buggy client cannot bypass it.
- **Phase 2 completion requires enrichment, not just frames.** `workspace_api.phase_completion_state()` now requires every frame in `narrative_graph.json` to carry a non-empty `cinematic_tag.tag`. Previously the phase flipped complete as soon as the parser wrote frames, before Phase 2d enrichment — causing UI/worker to leap to Phase 3 against unenriched frames.
- **Pre-flight hydrate asserts required scaffolds.** `supabase_persistence.hydrate_project_tree` now asserts `project_manifest.json` + `source_files/onboarding_config.json` landed, retries any missing file by `logical_path`, and emits `worker_hydrate_incomplete` if still absent. The worker pre-flight raises a classified `failure_cause='worker_hydrate_incomplete'` error before the subprocess launches — no more "Phase 3 dying at a downstream step from a silently-missing config".
- **Use `bin/local-dev.sh` to reproduce queue/claim bugs locally.** Running `python3 server.py` alone does NOT exercise the worker's claim-RPC / reclaim / dead-letter surface. The script mirrors Railway's 3-role split (sidecar + worker + gateway) so local testing gives the same coverage as the deployed environment.
- **Local/non-hosted workers are passive unless explicitly allowed.** Set `SCREENWIRE_LOCAL_ALLOW_QUEUE_CLAIMS=1` for `bin/local-dev.sh` or `SCREENWIRE_ALLOW_QUEUE_CLAIMS=1` for a direct non-hosted worker only when intentionally consuming Supabase queue rows from localhost; otherwise the process publishes health but does not claim jobs.

**Operator recovery playbook:** `AGENT_READ_HERE_FIRST/README.md` §"Phase-3 Loop & Dead-letter Recovery". SQL + event vocabulary: `AGENT_READ_HERE_FIRST/OBSERVABILITY.md` §1.2. Roadmap cross-reference: `CONCURRENCY_ROADMAP.md` `OBJ-022`.

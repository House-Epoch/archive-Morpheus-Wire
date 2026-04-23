# Graph State Persistence — Diagnostic Inspection

**Date:** 2026-04-23
**Inspector:** graph-stall-diag (read-only)
**Scope:** narrative-graph (`preproduction_build`, target_phase=3) build pipeline, end-to-end.
**Trigger:** User report — "graph never saves state, always rebuilds, gets stuck at a frozen percentage." Pillar 2.4 of `docs/operational_symmetry_and_observability_plan.md` — Interknotted-2 `interknotted2_1776969776999`, stderr_signature `a1238c293e5143e7`.

---

## Section 1 — Executive Summary

Three independent defects compound to produce the observed user symptoms. State *is* persisted to Supabase mid-flight (so the user's claim of "no state saved" is partially incorrect at the storage layer), but the **resume path destroys it on restart**, the **progress UI never consults job status**, and **pydantic validation errors inside the build subprocess fall into the worker's generic exit-code handler with no dedicated classification**, so failures look identical to "still running."

| Symptom (user-visible) | Root cause | Confidence |
|---|---|---|
| "Always rebuilds from scratch" | **M1.** Phase 2a parser unconditionally overwrites the persisted graph with a fresh parser-only output (`run_pipeline.py:3623`) before resume can consult the prior enrichment on disk. The `_rehydrate_phase_2_from_manifest` fallback (`run_pipeline.py:3651`) only finds data once Phase 2d (materialization) has *previously completed at least once* — which by definition has not happened on a first-time stall. | **HIGH** |
| "Stuck at 44%" / "Building the narrative graph 44%" | **M2.** Workspace progress is computed deterministically from on-disk artifacts (`workspace_api.py:1148`, `workspace_api.py:1321-1362`). It never consults `pipeline_jobs.status`. After a worker crash, the manifest/graph state on disk stops changing, so the UI keeps reporting the same percent + same "Building..." string forever — even after `pipeline_jobs.status` has moved to `error`. | **HIGH** |
| "Process gets stuck" (no advancement, no error visible to user) | **M3.** Worker subprocess `pydantic.ValidationError` (signature `a1238c293e5143e7`) exits with `returncode=1` and is bucketed into the generic "Pipeline job failed with exit 1" handler (`workers/supabase_pipeline_worker.py:1125`). No `failure_cause` classification, no UI badge, no alert. The 5-minute reclaim window in `claim_screenwire_pipeline_job` (`supabase/migrations/20260415180000_screenwire_persistence.sql:135`) re-issues the same job until the circuit breaker quarantines it after 3 same-signature failures (`workers/supabase_pipeline_worker.py:470,625-668`). Quarantine writes `status="error"` but the UI still doesn't surface it (see M2). | **HIGH** |
| "State is not persisting" (user perception) | **M4 (partial-truth correction).** State *is* persisted: every 30s, `_run_claimed_job_body` calls `sync_project_tree` (`workers/supabase_pipeline_worker.py:996-1028`) which uploads `graph/narrative_graph.json` as a `graph_artifact` AND upserts to `screenwire_project_graph_snapshots` (`supabase_persistence.py:927-957`). What the user actually observes is **lost work, not lost data** — the persisted state is overwritten on resume per M1. | **HIGH** |

**Severity:** all four are **HIGH** for user trust and Wave 2 scope. M1 + M2 individually replicate the report; M3 explains why the failure goes unannounced; M4 is the architectural surprise (persistence works, but the consumer of persistence is wrong).

The fix order (Section 5) leads with **M2 — make the UI honor `pipeline_jobs.status`** because it unblocks both visibility and alerting (Pillar 2.4B) without touching the build pipeline.

---

## Section 2 — How It Should Work (observed from code)

The intended happy-path for `preproduction_build` (target_phase=3):

1. **Trigger.** A web-side action — workspace open, manifest ready, gate=skeleton — calls `_spawn_pipeline_phase_job("preproduction_build", 3, …)` (`server.py:3253`, `server.py:3930`, `server.py:3950`). With queue execution enabled this enqueues a `screenwire_pipeline_jobs` row with `job_key="preproduction_build"`, `status="queued"`, `target_phase=3`.
2. **Catch-up gate.** `_ensure_pipeline_catchup` (`server.py:2897-2944`) is the idempotency surface. It calls `_next_pipeline_target` (`server.py:2229-2268`); if `_phases_complete_through(manifest, 3)` returns False, the job is (re-)spawned. Active-jobs check at `server.py:2927-2929` short-circuits if anything is already running for the project.
3. **Worker claim.** A worker pod calls `claim_pipeline_job(WORKER_NAME)` → `claim_screenwire_pipeline_job` Postgres RPC (`supabase/migrations/20260415180000_screenwire_persistence.sql:119-161`). The RPC selects with `for update skip locked` so no two workers ever claim the same row, and updates the row to `status='running'`, `claimed_by=WORKER_NAME`, `started_at=now()`.
4. **Tree hydrate.** Worker calls `persistence.hydrate_project_tree(project_id, PROJECTS_DIR)` (`workers/supabase_pipeline_worker.py:704`). This downloads scaffold + media assets from Supabase Storage into the local container's `/data/projects/<project_id>/` (`supabase_persistence.py:1002-1137`). A per-project `asyncio.Lock` deduplicates concurrent hydrates.
5. **Sidecar wait.** Worker probes `SW_SERVER_URL/health` for up to ~40s (`workers/supabase_pipeline_worker.py:529-568, 763`). On success, job advances; on failure, job exits with a crisp "Replicate bridge unavailable" status.
6. **Subprocess spawn.** `run_pipeline.py --project <id> --resume --through-phase 3 --live` is exec'd as a subprocess with the worker container's env (`workers/supabase_pipeline_worker.py:243-250, 797-803`).
7. **Phase 2 build (the "narrative graph" the user sees in the UI).** Inside `phase_2_morpheus` (`run_pipeline.py:3545-3960`):
   * 2a — `parse_cc_output(PROJECT_DIR, project_node)` builds an in-memory `NarrativeGraph` from CC outputs and `store.save(graph)` writes `graph/narrative_graph.json` (`run_pipeline.py:3621-3623`).
   * 2b — frame enrichment: `frame_enricher_batch_enrich` runs N concurrent xAI calls, results applied in-memory, then `store.save(graph)` (`run_pipeline.py:3732`).
   * 2b.5 — Grok cinematic tagging (`run_pipeline.py:3751`).
   * 2c — self-recovering continuity validator with `MAX_FIX_PASSES=2` (`run_pipeline.py:3784-3873`); each pass calls `_store_cv.save(graph_cv)`.
   * 2d — `_run_phase_2_postprocessing` runs `graph_assemble_prompts`, `graph_validate_dialogue`, `prompt_pair_validator`, `graph_materialize`, `graph_validate_video_direction --fix` as separate subprocesses (`run_pipeline.py:1228-1268`). Materialization is what writes enrichment fields (`actionSummary`, `videoOptimizedPromptBlock`, `cinematicTag`, …) into `project_manifest.json`.
   * Final — `advance_phase(2, 3, dry_run)` flips `manifest.phases.phase_2.status="complete"` (`run_pipeline.py:3960`).
8. **Phase 3 (entity ref generation).** `phase_3_assets` runs cast/location/prop image generation, validations, storyboard grids, project-cover poster (`run_pipeline.py:4487-4615`), then `advance_phase(3, 4, …)` somewhere downstream. (Out of inspection scope.)
9. **Persistence loop, every 2s while subprocess runs** (`workers/supabase_pipeline_worker.py:838-1028`):
   * Read `WorkerStatus` markers (`[SUBSTAGE]`, `[ACTIVITY]`, `[CHECKPOINT]`) off subprocess stdout into `JobProgressState` (`workers/supabase_pipeline_worker.py:296-402`).
   * `update_pipeline_job(status="running", progress=…, message=…, payload=…)` — bumps `updated_at` so the 5-min reclaim doesn't fire.
   * Every 30s (`MID_PHASE_SYNC_INTERVAL_SECONDS`): `sync_project_tree(project_dir)` walks every file under `PROJECT_DIR` and uploads anything matching `should_persist_rel_path`. Crucially, when the walker hits `graph/narrative_graph.json` it calls `upsert_graph_snapshot(project_dir, reason="tree_sync")` (`supabase_persistence.py:956-957`). So the canonical Postgres copy of the graph IS being refreshed mid-run.
10. **On `proc.returncode == 0`** (`workers/supabase_pipeline_worker.py:1033-1085`): `upsert_graph_snapshot(reason="worker_complete")` then `sync_project_tree(unlink_uploaded=True)` then `update_pipeline_job(status="complete", progress=100)`.
11. **On `proc.returncode != 0`** (`workers/supabase_pipeline_worker.py:1086-1153`): `sync_project_tree(unlink_uploaded=False)` (preserves partial output), compute `stderr_signature` over the last 40 stderr lines, write `update_pipeline_job(status="error", payload={"circuit_breaker": …})`. Subsequent claims of the same job_key check the breaker (`workers/supabase_pipeline_worker.py:621-668`) and quarantine after 3 same-sig failures, 10 total failures, or 5 distinct sigs.
12. **UI read.** The Studio frontend polls a workspace-state endpoint that ends up in `_active_phase_detail` (`workspace_api.py:1320-1409`). For phase 2 with no enriched frames yet, it returns `_phase_progress_value(2, 0.12)` and the literal string `"Building narrative graph..."`. **It never reads `pipeline_jobs.status`** to gate this string.

That is what *should* happen end-to-end. The breakage points are all in the resume path, the UI gate, and the failure-classification path.

---

## Section 3 — Where It Breaks

### M1 — Phase 2a parser overwrites the persisted graph on every resume

* **Evidence.**
  * `run_pipeline.py:3621-3623` — Phase 2a *unconditionally* runs `graph = parse_cc_output(PROJECT_DIR, project_node)` and immediately `store.save(graph)` regardless of any pre-existing `narrative_graph.json` on disk. There is no `if graph_path.exists(): load and skip` guard around 2a like there is around `graph_init` at `run_pipeline.py:3565-3572`.
  * `run_pipeline.py:3651` — *After* the overwrite, `_rehydrate_phase_2_from_manifest` is called to backfill enrichment from `project_manifest.json`.
  * `run_pipeline.py:1718-1735` — rehydrate reads `manifest.frames[].actionSummary`, `videoOptimizedPromptBlock`, `cinematicTag`, etc. **Those fields are populated by `graph_materialize`**, which runs in **Phase 2d** (`run_pipeline.py:1263-1268`). Until Phase 2d has completed *at least once for this project*, the manifest carries no enrichment, so `_rehydrate_phase_2_from_manifest` returns 0 and every frame is re-enriched from zero on resume.
  * `graph/store.py:103-139` — `save()` is atomic (temp+rename), and `save()` re-validates the graph against the `NarrativeGraph` Pydantic contract before writing (`graph/store.py:117`). So the on-disk graph is always schema-clean — but it is **also always the latest write**, which is the parser-only output if 2a has run since the last 2d.
* **Symptom linkage.** "Always rebuilds from scratch" — exact match. The graph file in Supabase Storage and in `screenwire_project_graph_snapshots` *is* the prior partial state, but as soon as the worker re-spawns, Phase 2a clobbers it locally (overwriting both the local file and, on the next 30s sync, the persisted copy too).
* **Confidence.** HIGH. Code path is direct and the rehydrate's manifest dependency is explicit.
* **Reproduction hint.** Queue a `preproduction_build` for any project where Phase 2 has not previously succeeded. Kill the worker container during the 2b enrichment step (after some frames are enriched in-memory but before `store.save` at `run_pipeline.py:3732`). Wait 5 minutes for reclaim. Observe: re-claimed worker re-runs full 2b enrichment instead of resuming with the previously-saved graph. (Even cleaner repro: kill *after* 2b's `store.save` — the saved file IS schema-clean, but Phase 2a runs again and overwrites it.)

### M2 — UI progress is decoupled from `pipeline_jobs.status`

* **Evidence.**
  * `workspace_api.py:1148-1153` — `_phase_progress_value(phase_number, subprogress)` is a pure function of `(phase_number, subprogress)`.
  * `workspace_api.py:1321-1362` — for `active_phase==2`, `subprogress` is derived from `len(graph_data["frames"])` and `sum(_frame_has_core_enrichment(...))`. No reference to `pipeline_jobs`. When the worker dies, `frame_count` and `enriched_count` are frozen at whatever they were at last sync; the percent is recomputed identically on every poll.
  * `workspace_api.py:1362` — the literal `"Building narrative graph..."` string is returned whenever phase 2 is active and `frame_count == 0`. There is no per-job liveness check — the string and percent will be served forever as long as the manifest is in `phase_1_complete`/`phase_2_ready` state and the graph file has zero frames.
  * The user-visible "44%" maps to `_phase_progress_value(1, ~0.95)` — i.e. the UI is actually parked at the *very end of Phase 1's band* (24-45%) when the failed Phase 2 job leaves the manifest pre-Phase-2-complete. With phase 1 complete and no Phase 2 frames yet, the message would read "Building narrative graph..." while the bar reads ~45%/47%; the operator-reported "44%" is consistent with that within rounding.
  * No call site of `_active_phase_detail` consults `screenwire_pipeline_jobs.status`. (Cross-checked by grepping `pipeline_jobs` in `workspace_api.py` — only `pipeline_runtime_progress` is exported, and none of its callers gate on status.)
* **Symptom linkage.** "Stuck at frozen percentage" + "Building the narrative graph 44%" — exact match.
* **Confidence.** HIGH.
* **Reproduction hint.** Manually `UPDATE screenwire_pipeline_jobs SET status='error' WHERE project_id='X' AND job_key='preproduction_build';` while the project is mid-Phase-2. The workspace bar continues to read the same percent and the same "Building..." message until something else mutates the manifest or graph file.

### M3 — `pydantic.ValidationError` is bucketed into the generic exit-code handler

* **Evidence.**
  * `workers/supabase_pipeline_worker.py:1086-1153` — failure path. The error message is templated as `f"Pipeline job failed with exit {proc.returncode}"`. Stderr is fingerprinted (`_compute_stderr_signature`, `workers/supabase_pipeline_worker.py:502-526`) and stored in `payload.circuit_breaker.signature` as a 16-hex hash, but no semantic classification (no `failure_cause`, no `error_type`, no extracted Pydantic field path).
  * `graph/store.py:99-101` — `load()` calls `NarrativeGraph.model_validate(raw)`, which raises `pydantic.ValidationError` if the on-disk JSON drifts from the schema.
  * `graph/store.py:117` — `save()` re-validates before writing, raising `ValueError` (the schema's `_validate_contracts` post-validator at `graph/schema.py:1431-1491` raises bare `ValueError`, which Pydantic 2 wraps into `ValidationError` when called via `model_validate` but not when raised directly).
  * `graph/schema.py:1431-1491` — the post-validator enforces: provenance.source_prose_chunk on every node, key-shape on `cast_frame_states`/`prop_frame_states`/`location_frame_states`, edge_id present + canonical + unique. Any violation raises `ValueError` from inside `_validate_contracts`. Note: the historical bug where `_make_edge` forgot `edge_id` is **already fixed** in `graph/continuity_validator.py:757-773` (canonical_edge_id is set explicitly, with a comment referencing the prior incident).
  * **Plausible source of `a1238c293e5143e7` today**: the post-validator's `provenance.source_prose_chunk missing` and `cast_frame_state key mismatch` rules. These fire if any in-pipeline mutation (continuity validator auto-fix, frame enricher response, manifest rehydrate) creates a node without `provenance` or with a key that doesn't match `f"{state.cast_id}@{state.frame_id}"`. **Cannot positively identify the exact field** without the actual stderr — confidence on the *category* is HIGH, on the *specific field* is MEDIUM.
  * `_run_phase_2_postprocessing` (`run_pipeline.py:1228-1268`) raises `RuntimeError("Phase 2 prompt assembly failed.")` and similar — these terminate the subprocess with a Python traceback whose final frame is a `RuntimeError`, but the underlying assemble/materialize subprocesses can themselves die on `pydantic.ValidationError` and the worker only sees `returncode=1`.
* **Symptom linkage.** Explains why no operator was paged + why the failure is invisible in the UI even after `pipeline_jobs.status='error'` is written. Pillar 2.4D in the plan is the proposed remediation.
* **Confidence.** HIGH on the bucketing defect; MEDIUM on the exact pydantic field that produces signature `a1238c293e5143e7` (would require the actual stderr from Interknotted-2; not reproduced from source alone).
* **Reproduction hint.** In a test project, load the saved `graph/narrative_graph.json`, manually edit one `cast_frame_states` key from `"lyron@f_002"` to `"lyron_at_f_002"`, push it to `screenwire_project_assets`, then re-queue `preproduction_build`. The worker subprocess will hit `model_validate` failure on `_validate_contracts` and exit 1 with the expected stderr shape.

### M4 — Mid-phase persistence works; the resume path simply ignores it

* **Evidence.**
  * `workers/supabase_pipeline_worker.py:996-1028` — every 30s, `sync_project_tree(project_dir)` is called. `MID_PHASE_SYNC_INTERVAL_SECONDS` env var is settable.
  * `supabase_persistence.py:927-989` — `sync_project_tree` walks every file in the project dir, calls `ensure_asset_synced` for each, and explicitly `await self.upsert_graph_snapshot(project_dir, reason="tree_sync")` when it sees `graph/narrative_graph.json`.
  * `supabase_persistence.py:430-452` — `upsert_graph_snapshot` writes a complete row to `screenwire_project_graph_snapshots` keyed `(project_id, snapshot_kind)='current'`. It is full-overwrite, not diff/append, but since the graph file itself is atomically written by `GraphStore.save`, the snapshot is always a coherent moment-in-time.
  * `supabase_persistence.py:1560-1604` — `sync_graph_snapshot_to_local` is the inverse: pull the snapshot back to the local file system. It exists, is feature-flagged via `prefer_remote_graph_source()`, and uses TTL caching.
  * `workers/supabase_pipeline_worker.py:704` — when a *different* worker pod claims the reclaimed job, it calls `hydrate_project_tree`, which downloads `graph_artifact` rows from `screenwire_project_assets`. **This means the prior partial graph IS hydrated to the new container's local disk before the subprocess starts.**
  * **The break:** the next thing the subprocess does (Phase 2a, `run_pipeline.py:3621-3623`) is overwrite that hydrated file. Mid-phase persistence is therefore architecturally sound but functionally moot.
* **Symptom linkage.** "State is not saving" — corrected to "state IS saving but is wiped by the parser on next run." This is the architectural surprise.
* **Confidence.** HIGH.
* **Reproduction hint.** Inspect `screenwire_project_graph_snapshots.graph` for any project that's been mid-Phase-2 for >30s. The JSON will contain partial enrichment. After a worker restart and Phase 2a re-run, the same row's `graph` field will *regress* to the parser-only snapshot.

### M5 — 5-minute reclaim window has no cap on retry count for the same row

* **Evidence.**
  * `supabase/migrations/20260415180000_screenwire_persistence.sql:127-141` — `claim_screenwire_pipeline_job` selects rows where `status='queued' OR (status='running' AND updated_at < now() - interval '5 minutes')`. There is no `attempt_count` column or guard.
  * The application-side circuit breaker (`workers/supabase_pipeline_worker.py:470-499, 621-668`) is the only thing that prevents perpetual retries: 3 same-sig failures, 10 total, or 5 distinct sigs.
  * If the worker dies *before* writing `status='error'` (e.g. SIGKILL from container OOM), the breaker never increments because the failure write is what advances `same_count`. The job sits in `status='running'` for 5 minutes, then is reclaimed, runs, may die the same way, never trips the breaker. This is a separate failure mode from M3 but compounds the user-visible "stuck" symptom.
* **Symptom linkage.** Explains the "stuck for hours" tail behavior even when the breaker is in place.
* **Confidence.** MEDIUM-HIGH. (Not directly observed in Interknotted-2, but the code path is real.)
* **Reproduction hint.** Send SIGKILL to the worker process mid-Phase-2 (skips Python's exception path). Watch `screenwire_pipeline_jobs.updated_at` stop advancing, then 5 minutes later see `claimed_by` change without any error event in `screenwire_pipeline_events`.

### M6 — Stalled-job sweep does not exist

* **Evidence.** Grepped `web_gateway.py`, `server.py`, `supabase_persistence.py`, `workers/` for terms like `stalled`, `sweep`, `last_event_age`, `BUILDING_*`. The only periodic sweep on the queue layer is `requeue_stale_job_queue` in `supabase/migrations/20260414113000_queue_rate_limits_and_delivery.sql:125-145`, which targets a different table (`public.job_queue`, not `screenwire_pipeline_jobs`). No sweep watches for "project in `BUILDING_*` whose last `pipeline_events` row is ERROR + older than 10 min."
* **Symptom linkage.** Pillar 2.4C of the plan — alert on stalled projects. Currently no signal reaches the team.
* **Confidence.** HIGH (absence verified).

---

## Section 4 — Interknotted-2 Case Study

**Project:** `interknotted2_1776969776999`
**Symptom (per Pillar 2.4 evidence):** workspace renders "Building the narrative graph 44%"; Railway stdout shows a `worker_job_failed` with `return_code=1`, `stderr_signature=a1238c293e5143e7`. No UI badge, no team alert.

**Reconstructed timeline (chain-of-custody, with file:line markers for each step):**

1. User triggered `preproduction_build` (one of the three call sites in `server.py:3253`, `:3930`, `:3950`). A row landed in `screenwire_pipeline_jobs` with `job_key='preproduction_build'`, `target_phase=3`, `status='queued'`.
2. Worker pod claimed it via `claim_screenwire_pipeline_job` RPC. `started_at` stamped, `status='running'`.
3. `hydrate_project_tree` (`workers/supabase_pipeline_worker.py:704`) pulled the project scaffold from Supabase Storage. Sidecar health check passed.
4. `run_pipeline.py --resume --through-phase 3 --live` was exec'd. `detect_resume_phase` (`run_pipeline.py:2774-2790`) found phase 0 and phase 1 complete in the manifest, returned 2.
5. `phase_2_morpheus` started. Phase 2a parser ran successfully and saved a fresh `graph/narrative_graph.json` (`run_pipeline.py:3623`). At this point `JobProgressState` emits `[SUBSTAGE] phase=2 stage=2 label="Building the narrative graph"` (`run_pipeline.py:3557`), the worker writes `update_pipeline_job(progress=…, message="Building narrative graph…")` once, and the UI captures that snapshot.
6. Somewhere in 2b (frame enrichment) → 2c (continuity validator) → 2d (`_run_phase_2_postprocessing`), a `pydantic.ValidationError` was raised. Most likely candidates, in order of probability:
   * **(MEDIUM-HIGH)** `_validate_contracts` in `graph/schema.py:1431-1491` failing on `provenance.source_prose_chunk missing` for an auto-fixed continuity-validator edge or an enricher-injected node. A continuity-validator auto-fix that creates a `cast_frame_states` entry with the wrong key (not `f"{cast_id}@{frame_id}"`) would also trigger this path.
   * **(MEDIUM)** `_rehydrate_phase_2_from_manifest` (`run_pipeline.py:1718-1818+`) calling `EmotionalArc(emotional_arc)`, `CinematicTag(...)`, `Posture(...)`, etc. on a manifest field whose enum/value drifted from current schema. Note line 1771-1773 catches `ValueError` for `EmotionalArc` only; other constructors would propagate `ValidationError`.
   * **(LOW-MEDIUM)** `_run_phase_2_postprocessing`'s subprocesses (`graph_assemble_prompts`, `graph_materialize`, `graph_validate_dialogue`, `graph_validate_video_direction`) each load the graph via `GraphStore.load()` (`graph/store.py:99-101`), which calls `NarrativeGraph.model_validate`. If 2c's auto-fix introduced a contract violation that survived 2c's own re-validation (because save would have failed earlier — but `save()` post-validates, so this is unlikely if `save()` was reached), one of these subprocesses crashes here.
7. The subprocess died with `returncode=1`. Last 40 stderr lines were hashed by `_compute_stderr_signature` (`workers/supabase_pipeline_worker.py:502-526`) into `a1238c293e5143e7`.
8. Worker took the `proc.returncode != 0` branch (`workers/supabase_pipeline_worker.py:1086-1153`):
   * `sync_project_tree(unlink_uploaded=False)` — pushed whatever was on disk up to Supabase. The graph file at this point is whatever `GraphStore.save` last persisted (probably the parser-only output from 2a, possibly with partial 2b enrichment).
   * `update_pipeline_job(status='error', progress=100, message='Pipeline job failed with exit 1', payload={"circuit_breaker": {"signature": "a1238c293e5143e7", "same_count": 1, …}})`.
   * `log_event(LOGGER, ERROR, "worker_job_failed", …)` — this is the line that shows up in Railway stdout.
9. **No `screenwire_pipeline_events` ERROR row was written** because `runtime_logging.log_event` only goes to Supabase events when the `install_pipeline_event_sink` filter promotes it — and `worker_job_failed` is not currently emitted via the structured event-append path. (Verified: `append_pipeline_event` is called from sites in `server.py`/`web_gateway.py`/handlers, but not from the worker's terminal failure handler. Pillar 2.4A is the explicit remediation.)
10. UI polled the workspace endpoint. `_active_phase_detail` (`workspace_api.py:1321-1362`) read manifest (still `phase_1_complete`/`phase_2_ready` because Phase 2 never reached `advance_phase(2,3)` at `run_pipeline.py:3960`) and graph file (parser-only output — no enriched frames yet). For phase 2 with `frame_count > 0` but `enriched_count == 0`, the path returns `_phase_progress_value(2, 0.2 + 0.65*0)` = `_phase_progress_value(2, 0.2)` ≈ `45 + 13*0.2` ≈ 48% with message `"Enriching narrative frames (0/N)..."`. With `frame_count == 0` (parser produced no frames or the file regressed), the path returns `_phase_progress_value(2, 0.12)` ≈ 47% with `"Building narrative graph..."`. The user's reported "44%" is at the *Phase 1 → Phase 2 boundary* — consistent with the manifest still showing `phase_1_complete` and a graph file that regressed to zero frames between sync ticks. Either way, the message + percent are **stable forever** because nothing further mutates the inputs.
11. After 5 minutes, `claim_screenwire_pipeline_job` re-issued the row (M5). The worker retried, hit the same pydantic error, signature matched → `same_count=2`. Five more minutes → `same_count=3` → quarantine path at `workers/supabase_pipeline_worker.py:625-668` flips `status='error'` with message `"Circuit breaker tripped — 3 consecutive same-signature failures (last signature a1238c29…). Fix the underlying error and re-queue."`. **The UI still shows "Building the narrative graph 44%"** because nothing about the workspace state machine has changed.
12. No alert fired (Pillar 2.2B is unbuilt — verified by grepping `web_gateway.py`/`workers/` for Slack/Discord webhook URLs; only Railway-email is configured).

So: the failure was loud in Railway, silent in Supabase events, invisible in the UI, and unannounced to the team. Exactly the dangerous pattern Pillar 2.4 calls out.

---

## Section 5 — Recommended Fixes, Ranked by Leverage

### **★ TOP PRIORITY — Fix 1: UI must respect `pipeline_jobs.status` (M2)**

* **Description.** In `workspace_api._active_phase_detail` (and any equivalent in `pipeline_runtime_progress`), look up the current `screenwire_pipeline_jobs` row for the project and `phase`. If `status='error'`, return a failure tuple `(progress, message="Graph build failed — <classified_cause>", sub=None)` with a sentinel that the frontend renders as a red badge + "Retry" CTA instead of the progress bar. If `status='running'` but `updated_at` is older than `2 * MID_PHASE_SYNC_INTERVAL_SECONDS` (~60s), render a "Stalled — investigating" amber state.
* **Files.** `workspace_api.py` (primary, ~50 LOC change to thread the job-status lookup through `_active_phase_detail` and its callers); minor frontend touch in `apps/morpheus-studio/src/components/SegmentedPhaseBar.tsx`/`WorkerNavStrip.tsx` to render the new sentinel.
* **Severity.** HIGH.
* **Effort.** ~1 day.
* **Dependency.** Standalone; does not require Wave 2 plan items to be done first. Unblocks the *user-visible* portion of Pillar 2.4B.

### **Fix 2: Phase 2a parser must NOT overwrite an existing graph if the manifest says we're resuming (M1)**

* **Description.** In `run_pipeline.py:phase_2_morpheus`, before `parse_cc_output`, check `if graph_path.exists() and resume_mode and detect_resume_phase() <= 2`. If the graph file exists and is valid (`GraphStore.load()` succeeds), use it; otherwise fall back to running the parser. Optionally, write a separate `narrative_graph.parser_seed.json` file once after the first 2a so we can always recover the canonical parser output without re-running CC parsing.
* **Files.** `run_pipeline.py` (~30 LOC change at lines 3583-3636); add a `--no-rebuild-graph` flag respected by 2a.
* **Severity.** HIGH.
* **Effort.** ~1 day + integration tests for "kill mid-2b, resume, verify enrichment is preserved."
* **Dependency.** Independent of Fix 1, but the two together remove both halves of the user complaint.

### **Fix 3: Pydantic validation error hardening (M3 / Pillar 2.4D)**

* **Description.** Wrap each `model_validate` / `GraphStore.load` / `GraphStore.save` call site in `try / except pydantic.ValidationError as exc` and emit a structured `worker_pydantic_validation_error` event via `append_pipeline_event` with `error_type="pydantic_validation"`, `details={"errors": exc.errors()[:20], "schema_class": cls.__name__}`. In `_run_claimed_job_body`, classify subprocess exit reasons by stderr-tail pattern (`pydantic.ValidationError` keyword → `failure_cause="pydantic_validation"`, `replicate.exceptions.ReplicateError` → `failure_cause="replicate_api"`, `MemoryError` / OOM-killed → `failure_cause="oom"`, etc.). Stamp `failure_cause` into the `pipeline_jobs.payload` so Fix 1's UI gate can render a specific message.
* **Files.** `workers/supabase_pipeline_worker.py` (failure path classification, ~40 LOC), `graph/store.py` (catch + structured emit, ~15 LOC), `graph/api.py` and `graph/continuity_validator.py` (similar wrapping at the in-process model_validate sites).
* **Severity.** HIGH.
* **Effort.** ~1.5 days.
* **Dependency.** Pillar 2.4A (worker failure → pipeline_events row) needs to land first or co-merge — currently `worker_job_failed` doesn't reach the events table at all.

### **Fix 4: Worker writes `worker_job_failed` to `screenwire_pipeline_events` (Pillar 2.4A)**

* **Description.** At `workers/supabase_pipeline_worker.py:1144` and at the supervisor's exception path at `:1233-1278`, call `persistence.append_pipeline_event(level="error", event="worker_job_failed", project_id=…, job_key=…, error_type=…, details={"return_code", "stderr_signature", "failure_cause", "circuit_breaker_state"})`. Without this, no UI/event-stream consumer ever learns the job failed.
* **Files.** `workers/supabase_pipeline_worker.py`.
* **Severity.** HIGH.
* **Effort.** ~30 min.
* **Dependency.** Foundational for Fix 1's classified-message UX and Fix 5's stalled-project sweep.

### **Fix 5: Periodic stalled-project sweep (Pillar 2.4C)**

* **Description.** Add a 5-min cron task in `web_gateway.py` (or a new `workers/stalled_sweep.py`) that selects projects in `BUILDING_*` status whose newest `screenwire_pipeline_events` row is `level='error'` and older than 10 minutes. For each match, fire an application-level webhook (Slack/Discord) and write a `stalled_project_alerted` event so we don't spam.
* **Files.** New `workers/stalled_sweep.py` (~80 LOC), `.env.example` for `MORPHEUS_STALLED_ALERT_WEBHOOK_URL`.
* **Severity.** MEDIUM (defense-in-depth; Fix 1 already surfaces the failure to the user, this surfaces it to the team).
* **Effort.** ~1 day.
* **Dependency.** Fix 4 must land first.

### **Fix 6: Add `attempt_count` and exponential backoff to `claim_screenwire_pipeline_job` (M5)**

* **Description.** Migration: add `attempt_count int default 0`, `next_eligible_at timestamptz` to `screenwire_pipeline_jobs`. RPC: increment `attempt_count` on each claim; gate the `status='running' AND updated_at < now() - 5min` reclaim by `attempt_count < 5 AND next_eligible_at <= now()`. Compute `next_eligible_at = now() + interval '1 minute' * pow(2, attempt_count)` on each claim. After 5 attempts, fail-stop with an `attempts_exhausted` failure_cause.
* **Files.** New migration `supabase/migrations/20260424XXXXXX_pipeline_job_attempts.sql`; update `claim_screenwire_pipeline_job` RPC; small worker-side cleanup for the new field.
* **Severity.** MEDIUM (the in-process circuit breaker covers most cases; this hardens against SIGKILL/OOM where the breaker never increments).
* **Effort.** ~1.5 days.
* **Dependency.** Independent; nice to land alongside Fix 4.

### **Fix 7: Make `screenwire_project_graph_snapshots` the canonical source of truth on resume (M4)**

* **Description.** On worker claim, before `hydrate_project_tree` completes, call `sync_graph_snapshot_to_local(project_dir, force=True)` so the local `graph/narrative_graph.json` is always the freshest persisted snapshot — not whatever the asset-row download happened to give us. Then have Fix 2's "skip parser if graph exists" logic use this file. This eliminates the race between the asset-table sync and the snapshot table.
* **Files.** `workers/supabase_pipeline_worker.py` (~5 LOC after `hydrate_project_tree`); already has the helper at `supabase_persistence.py:1560`.
* **Severity.** LOW-MEDIUM (Fix 2 alone gets us most of the way; this is the polish).
* **Effort.** ~30 min.
* **Dependency.** Best done in the same PR as Fix 2.

---

## Section 6 — Follow-up Agent Missions (drafted prompts)

### Mission A — Implement Fix 1 (UI honors job status)

> You are the **graph-stall-fix-ui** agent. Your job is to make the workspace progress UI surface failed/stalled `preproduction_build` jobs instead of pretending the build is still in progress.
>
> **Read the diagnostic at `docs/inspections/graph_state_persistence_2026-04-23.md` first**, especially Section 3 — M2 and Section 5 — Fix 1.
>
> **Files you will touch:**
> - `workspace_api.py` — modify `_active_phase_detail` (and its caller `pipeline_runtime_progress`) so it accepts an optional `pipeline_job_status: dict | None` parameter shaped like `{"status": str, "updated_at": str, "message": str, "payload": {"failure_cause": str | None, "circuit_breaker": {...}}}`.
>   - When `status == "error"`: return `(_phase_progress_value(active_phase, 1.0), payload.get("failure_cause") or "Build failed", {"kind": "failure", "retryable": True, "lastFailureMessage": message})`.
>   - When `status == "running"` and the row's `updated_at` is older than 60 seconds: return `(progress, "Build appears stalled — investigating...", {"kind": "stalled", "stalledForSeconds": int(...)})`.
>   - Otherwise: existing behavior.
> - The web-side caller (`server.py` workspace endpoints — find them by grepping `_active_phase_detail(`) must look up `screenwire_pipeline_jobs` for `(project_id, job_key)` matching the active phase and pass it in. Cache the lookup for the duration of one workspace snapshot — don't issue one Supabase call per phase.
> - Frontend: `apps/morpheus-studio/src/components/SegmentedPhaseBar.tsx` and `WorkerNavStrip.tsx` need to render the new `kind: "failure" | "stalled"` shape. Red badge + "Retry" CTA for failure, amber pulsing + "Investigating" for stalled.
>
> **Tests:** add unit tests in `tests/test_workspace_api.py` covering: (a) running job → existing progress; (b) error job → failure tuple; (c) running job with stale updated_at → stalled tuple. No new integration test — the e2e path is the next mission.
>
> **Out of scope:** do not touch the worker, the build pipeline, or `graph/`. Do not change any pydantic schema. If you find yourself editing `run_pipeline.py`, stop and ask.
>
> **Done when:** the new tests pass; manually setting a project's `pipeline_jobs.status='error'` causes its workspace bar to render the red failure badge within one poll cycle (~5s) without any other changes.

### Mission B — Implement Fix 2 (parser preserves existing graph on resume)

> You are the **graph-stall-fix-resume** agent. Your job is to stop Phase 2a from clobbering the persisted narrative graph on resume runs.
>
> **Read the diagnostic at `docs/inspections/graph_state_persistence_2026-04-23.md` first**, especially Section 3 — M1 and Section 5 — Fix 2 + Fix 7.
>
> **The defect is at `run_pipeline.py:3583-3636`** — Phase 2a runs `parse_cc_output` and `store.save(graph)` regardless of whether a previously-saved `graph/narrative_graph.json` exists.
>
> **Required changes:**
> 1. Before invoking the parser at `run_pipeline.py:3621`, check: does `graph/narrative_graph.json` exist AND can `GraphStore(PROJECT_DIR).load()` parse it without raising? If yes, set `graph = store.load()` and skip the parser entirely. Log a `phase_2a_resumed_from_disk` event with frame/cast/edge counts.
> 2. If the parser DOES run (file missing or load failed), keep current behavior but additionally write a sibling `graph/narrative_graph.parser_seed.json` so future debug can diff parser-output vs. enriched-output.
> 3. Add a CLI flag `--rebuild-graph` to `run_pipeline.py` that forces the parser to overwrite the existing file (escape hatch for ops; opt-in, not default). The current always-overwrite behavior must NOT be the default after this PR.
> 4. (Polish — Fix 7) At the worker layer in `workers/supabase_pipeline_worker.py:704`, after `hydrate_project_tree`, call `sync_graph_snapshot_to_local(project_dir, force=True)` so the local file always reflects the latest snapshot from `screenwire_project_graph_snapshots` rather than whatever the asset-row download happened to fetch.
>
> **Tests:**
> - Add `tests/test_phase_2_resume.py`: synthesize a project dir with a parser-only graph + a partially-enriched graph; verify Phase 2a uses the enriched one. Verify `--rebuild-graph` overrides.
> - `tests/test_run_pipeline_resume.py` (or extend an existing one): assert that a resumed run does NOT re-emit `[ACTIVITY] kind=cc_parser` markers if the graph file already exists.
>
> **Out of scope:** do not modify the pydantic schema, the continuity validator, or the worker subprocess management. Do not change which fields the manifest captures during materialization (Phase 2d). If you find a bug in `_rehydrate_phase_2_from_manifest`, log it but don't fix it in this PR — file a follow-up.
>
> **Done when:** killing the worker pod during Phase 2b enrichment and waiting 5 minutes for reclaim results in a resumed run that re-uses the previously-enriched frames (verifiable by `[CHECKPOINT] kind=frame_enricher status=skipped` markers for the already-done frames). Existing test suite still passes.

### Mission C — Implement Fixes 3 + 4 (pydantic classification + events row)

> You are the **graph-stall-fix-failuremode** agent. Your job is to make worker subprocess failures (especially `pydantic.ValidationError`) loud in Supabase and on the UI instead of dying silently in Railway stdout.
>
> **Read the diagnostic at `docs/inspections/graph_state_persistence_2026-04-23.md` first**, especially Section 3 — M3 and Section 5 — Fix 3 + Fix 4. Pillar 2.4A and 2.4D in `docs/operational_symmetry_and_observability_plan.md` are the spec.
>
> **Required changes:**
>
> 1. **Stderr classification (Fix 3 part A).** In `workers/supabase_pipeline_worker.py`, add `_classify_failure_cause(stderr_tail: list[str], return_code: int) -> str` that returns one of `pydantic_validation` | `replicate_api` | `xai_api` | `oom` | `disk_full` | `supabase_timeout` | `unknown`. Use case-insensitive substring + line-pattern matching on the last 40 stderr lines. The mapping table:
>    - `pydantic.ValidationError`, `pydantic_core._pydantic_core.ValidationError`, `Graph contract validation failed` → `pydantic_validation`
>    - `replicate.exceptions.ReplicateError`, `Replicate prediction failed`, `prediction.error` → `replicate_api`
>    - `xai`, `openai.APIError` (via xai client) → `xai_api`
>    - `MemoryError`, `Killed` (signal 9 with no other context) → `oom`
>    - `OSError: [Errno 28]`, `No space left on device` → `disk_full`
>    - `httpx.ReadTimeout` to a `*.supabase.co` URL → `supabase_timeout`
>
> 2. **Pydantic ValidationError fingerprinting (Fix 3 part B).** When `failure_cause == "pydantic_validation"`, also extract the FIRST validation error's field path from stderr (regex something like `r"\d+ validation error[s]? for (\w+)\n([^\n]+)\n  ([^\n]+)"`). Stash that as `payload.failure_detail = {"schema_class": ..., "field_path": ..., "error_msg": ...}`.
>
> 3. **Worker emits structured event (Fix 4).** At the existing `worker_job_failed` log site (`workers/supabase_pipeline_worker.py:1144`) AND at the supervisor exception path (`workers/supabase_pipeline_worker.py:1233-1278`), call `await persistence.append_pipeline_event(project_id=…, event="worker_job_failed", level="error", job_key=…, error_type=failure_cause, message=f"...", details={"return_code", "stderr_signature", "failure_cause", "failure_detail", "circuit_breaker": {...}})`.
>
> 4. **Wrap in-process model_validate calls (Fix 3 part C).** In `graph/store.py:99-101` (`load()`) and `graph/store.py:117` (`save()`), catch `pydantic.ValidationError` explicitly and re-raise as `GraphSchemaDriftError` (new exception class) with the same diagnostic info. Same for `graph/api.py` and `graph/continuity_validator.py` model_validate sites — search them out with `grep -n model_validate graph/`.
>
> **Tests:**
> - Unit-test `_classify_failure_cause` with synthetic stderr fixtures for each cause.
> - Integration test: trigger a deliberate pydantic.ValidationError in a test pipeline run; assert (a) `screenwire_pipeline_jobs.payload.failure_cause == "pydantic_validation"`, (b) a `screenwire_pipeline_events` row at `level='error'`, `event='worker_job_failed'` with the full classification.
>
> **Out of scope:** do NOT modify the schema definitions in `graph/schema.py` to "loosen" validation — schema drift detection is a feature, not a bug. Do NOT change the circuit breaker thresholds. Do NOT add Slack/Discord webhooks (that's the next mission, after this lands).
>
> **Done when:** Interknotted-2's `a1238c293e5143e7` failure (or any synthesized equivalent) produces a classified `failure_cause` in `pipeline_jobs.payload`, an `error`-level row in `pipeline_events`, and (combined with Mission A's UI work, if landed) a red failure badge on the workspace.

---

*End of report. Total findings: 6 failure modes (M1-M6), 7 ranked fixes (Fix 1-7), 3 follow-up missions (A/B/C). Top recommendation: ★ Fix 1 (UI honors job status) — smallest blast radius, highest visibility win, unblocks the user complaint immediately even before the build pipeline is re-architected.*

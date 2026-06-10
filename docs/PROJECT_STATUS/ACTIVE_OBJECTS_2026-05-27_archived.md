# Active Project Objects

> Open work items being tracked. When an item is completed, it is
> recorded with a commit reference and removed from this list.

Last refreshed: 2026-05-27.

## OBJ-OPS-2026-05-27 — Admin Console operations panel, Redis metrics, and live observability

Full checklist: `docs/PROJECT_STATUS/OPS_PANEL_REDIS_METRICS_CHECKLIST.md`.

| Phase | Focus | Status |
|---|---|---|
| 0 | Admin Console ops baseline, diagnostic contracts, health cards, feature flags, and test uplift | IN PROGRESS |
| 1 | Optional Redis control plane for cache, rate limits, leases, gauges, and pub/sub | OPEN |
| 2 | Supabase Realtime live status adoption and polling reduction | OPEN |
| 3 | Durable deep metrics, frame runs, cost velocity, failure rollups, and dashboards | OPEN |
| 4 | Performance tuning, multi-replica validation, SLOs, rollback docs, and architecture refresh | OPEN |

Naming guardrail: new work uses Admin Console for UI/API/docs, `morpheuswire_*` for runtime data, and `adminconsole_*` only for Admin Console-owned projections or control-plane tables. Compatibility routes stay compatibility-only.

## OBJ-AUDIT-2026-05-02 — fine-tuning fixes from yesterday's project audit

Full audit memo: `docs/AGENT_READ_HERE_FIRST/AUDIT_2026_05_02.md`. Three projects
inspected (flower-courtesan, transferpoint, orchid-gambit) — 15 documented
misfit patterns. Top 5 highest-leverage fixes ranked below; implementing
in numbered order on `dev` branch.

| Sub-id | Pattern | Status |
|---|---|---|
| AUDIT-1 | Wardrobe single source of truth — deprecate `identity.clothing` legacy field; `wardrobe_description` becomes canonical | OPEN |
| AUDIT-2 | World-lock propagation validator — assert every cast/location/prop carries `era == manifest.worldGrounding.era`; hard-gate Phase 5 | OPEN |
| AUDIT-3 | `scene.lock` struct — `time_of_day` / `color_temp` / `lighting_quality` / `camera_anchor_direction` set at scene start; frames must justify deviation | OPEN |
| AUDIT-4 | Reference-list unification — ~~video JSON consumes `frame.refs_used`~~ | WON'T FIX — see note below |
| AUDIT-5 | State-variant semantics — require non-empty `description`; add `state_phase: pre|during|post` enum | OPEN |

**AUDIT-4 closed as by-design.** The audit observed `frame.refs_used` (4 items) ≠ video JSON `reference_images` (2 items) in transfer f_001–f_008. Re-reading commit `acd9d75` (graph/reference_collector.py:get_video_reference_list trimmed to cast-only for r2v E9243 prevention), this drift is the *intentional* outcome of that fix — frame composer wants cast+location+props; video r2v rejects payloads that include location+props (the composed frame already shows them, the prompt sheet PNG encodes them as text). The two lists serve different stages and SHOULD differ. The audit captured data from both pre- and post-fix runs which made it look like inconsistency. Documented and closing.

Bonus findings flagged for follow-up:
- Dialogue hallucination: `dialogue.json:dlg_001` inserts a line into flower scene_01 even though outline says no dialogue
- Phase-6 opacity: no `manifest.video_failures[]` trail to surface which frame failed first
- `cinematic_tag` under-utilized (4 of 15 flower frames flatly E01.det even on dramatic beats)
- `composition.{rule,blocking,grouping,placement,transition}` fields are null on every flower frame — `///BEAT_STAGING` block is parsed only as `position_block_tokens` strings, never structured

## Recently shipped (2026-04-22 site-ready batch)

Worked through `~/.claude/plans/swift-orbiting-spindle.md`. Each item below is
on `main` and verified live via Chrome MCP against `app.morpheuswire.io`.

| Plan id | Commit | What landed |
|---|---|---|
| A1 | `0696b91` | Orchids Gambit phase-4 loop fix in `server.py::_next_pipeline_target` (drop `frames_incomplete` from re-queue OR). Supersedes OBJ-012. |
| A2 | `0696b91` | Idempotency-Key middleware reimplemented as pure ASGI (`IdempotencyASGIMiddleware`); GETs pass through with zero wrapping; eligible mutations cache + replay. Re-enabled in `web_gateway.py`. |
| A3 | `0696b91` | New migration `20260422040000_pipeline_owner_attribution.sql` adds `owner_user_id` / `owner_email` columns to `morpheuswire_pipeline_jobs` + `morpheuswire_pipeline_events`; `update_pipeline_job` + `append_pipeline_event` accept the fields; `_cancel_queue_job` stamps them via `current_request_user(request)`. |
| B1 | `70841e5` | Cache-Control on Supabase Storage uploads — content-addressed kinds (frames/clips/cast/locations/props) get `public, max-age=31536000, immutable`; mutable kinds keep 1h. Both `upload_media_file` and `_storage_upload_raw` paths covered. |
| B2 | `70841e5` | Per-surface image transform sizes — `MEDIA_THUMBNAIL_TRANSFORM` 320x180 (16:9), new `MEDIA_ENTITY_*_TRANSFORM` 320/640 square for cast/location/prop, `MEDIA_PREVIEW_TRANSFORM` 960x540. |
| A4 | `70841e5` | Sidecar scaffold-only boot in `server.py::_ensure_project_dir_async` — first-access workspace GET no longer pulls every frame composite + clip from Supabase Storage. Cold-start dropped from 38s to 22s and 3-6s warm. |
| A5 | `13c91db` | Stale-bundle autoreload boot script in `apps/morpheus-studio/index.html`. Polls index.html every 60s + on visibilitychange; reload-once if hashed bundle URL drifts. |
| E3 | `ad68580` | `GET /version` + Vite `__APP_COMMIT__` define + tiny `data-app-commit` footer in App.tsx. |
| D3 | `7bec8a8` | CircuitBreaker around Replicate (`pipeline/handlers/base.py::_replicate_predict`) and xAI (`pipeline/llm/xai_client.py::XAIClient._chat_create`) — 10 fails / 60s opens for 30s, then half-open probe. Tenacity retries still wrap the breaker call so transient blips heal. |
| C3 | `ef4a846` | `useInViewport` hook + `MediaImage` defers `<img>` mount until card crosses 200px viewport margin. HomeScreen featured cover marked `eager`. |
| C2 | (already in place) | `<video poster preload="metadata" playsInline>` confirmed across TimelineBar + MainStage. |
| E1 + E2 | `2d759ec` | OBSERVABILITY.md gains a deploy-fail Slack/Discord routing recipe (section 7) + pipeline error-event coverage notes (section 8). Cheat sheet picks up "which build is live", "who triggered this job", "did Replicate/xAI break". |

## Deferred from the same plan (not blocking site-ready)

- **B3 TanStack Query migration** — single biggest polish lever (collapses dedup / stale-while-revalidate / focus-refetch / optimistic mutations into one library). 2-day scope, too risky for a single batch with live traffic. Queue as own focused work session.
- **B4 retire polling** — depends on B3.
- **C1 thumbhash placeholders** — schema migration + worker change + frontend render. Shimmer overlay (already shipped) covers the "looks broken / lost" complaint without the worker complexity. Revisit if user feedback says shimmer alone isn't enough.
- **D1 Gunicorn + multi-worker** — needs a `project_runtime_registry` Supabase table + sticky routing or shared sidecar dict before N workers can coexist safely. Current single-worker prod is OK for the active user count.
- **D2 writer lease** — multi-user safety. Only matters once we let two team members open the same project; single-author flow today doesn't hit the corruption window.

---

---

## OBJ-010: CC parser `///PROP_RELATION` directive
- **Status:** SUPERSEDED — do not implement on the legacy sidecar schema
- **Priority:** Medium
- **Context:** `StagingBeat.prop_positions` and `StagingBeat.prop_cast_relations`
  fields still exist in `graph/schema.py`, but the redesign plan deletes
  `StagingBeat`, per-entity frame-state sidecars, and the legacy enrichment
  path. Do not add new directives to the old shape; relation prose should land
  directly on `FrameNode.interaction_document` during the Phase 3 collapse.
- **Work:** No standalone work. Fold any surviving relation coverage into the
  canonical FrameNode migration.

## OBJ-011: Prop-relation propagation across frames
- **Status:** SUPERSEDED — covered by canonical FrameNode migration
- **Priority:** Medium
- **Context:** The old propagation target was the per-entity frame-state
  sidecar set. Those sidecars are scheduled for deletion; relation continuity
  should be preserved as direct frame prose in `FrameNode.interaction_document`
  and validated there.
- **Work:** No standalone propagation pass against sidecar classes.
  (see REMEMBER.md → "Prop Blocking + Cast↔Prop Relations").

## OBJ-012: "Second loop" symptom audit
- **Status:** OPEN — user reported residual loop after commit `2d3118b`
- **Priority:** Medium
- **Context:** Commit `2d3118b` ("Fix pipeline loop: mark skipped phase
  complete in manifest") closed the most obvious infinite-skip path, but
  the user reports they still occasionally see the pipeline re-entering a
  completed phase. No specific project ID captured yet.
- **Work:**
  1. Ask the user for a project ID + symptom description next time it
     reproduces, with timestamps so we can pull the right `events.jsonl`
     window.
  2. Trace `events.jsonl` for back-to-back `phase_started` events on the
     same phase number; cross-reference with `manifest.json` advance-phase
     calls.
  3. Suspects to rule out: phase 4 frame-budget retry, phase 2c validator
     re-entry on staging_anchor mismatch, asset hydration causing a
     workspace re-snapshot that re-fires `_ensure_pipeline_catchup`.

## OBJ-014: Gunicorn + multi-worker uvicorn on Railway
- **Status:** OPEN — not started
- **Priority:** High
- **Tracked in:** [docs/AGENT_READ_HERE_FIRST/CONCURRENCY_ROADMAP.md](../AGENT_READ_HERE_FIRST/CONCURRENCY_ROADMAP.md)
- **Context:** `web_gateway.py:2474` runs single-process uvicorn. One slow
  request blocks every concurrent user on the event loop. Railway's
  1-CPU instance can host 2 workers cheaply.
- **Work:**
  1. Switch start command to `gunicorn web_gateway:app -k uvicorn.workers.UvicornWorker -w 2 --timeout 120 --graceful-timeout 30`.
  2. Make `RuntimeManager.backends` process-aware — simplest first step
     is sticky routing by consistent hash on `project_id`.
  3. Ensure `/healthz` exists for Railway rolling deploys.
- **Acceptance:** Two `POST /runtime/.../frame_regen` on different
  projects do not serialize; deploy log shows 2 workers booted; a given
  project sticks to one worker across requests.
- **Effort:** ~1 day.

## OBJ-015: Disable-submit-during-pending sweep
- **Status:** OPEN — not started
- **Priority:** High (cheapest win)
- **Tracked in:** [docs/AGENT_READ_HERE_FIRST/CONCURRENCY_ROADMAP.md](../AGENT_READ_HERE_FIRST/CONCURRENCY_ROADMAP.md)
- **Context:** `isSending` / `isSubmitting` state is set in handlers but
  the corresponding button has no `disabled` binding. User can
  double-click Send, Create Project, Approve Gate, Regenerate Frame.
- **Work:** Audit and wire `disabled={busy || isPending}` on every
  mutation button in `AgentChat.tsx`, `DetailPanel.tsx`, `Navigation.tsx`,
  `OnboardingWizard.tsx`, `HomeScreen.tsx`, `AccessPortal.tsx`.
- **Acceptance:** Double-click within 50ms fires exactly one network
  request.
- **Effort:** ~2 hrs.

## OBJ-016: BroadcastChannel for cross-tab sync
- **Status:** OPEN — not started
- **Priority:** High
- **Tracked in:** [docs/AGENT_READ_HERE_FIRST/CONCURRENCY_ROADMAP.md](../AGENT_READ_HERE_FIRST/CONCURRENCY_ROADMAP.md)
- **Context:** Tab-switch auth reload root cause was fixed in commit
  `a9e55eb`, but two tabs are still independent islands — duplicate WS,
  duplicate polling, sign-out in one tab doesn't propagate.
- **Work:**
  1. New `apps/morpheus-studio/src/lib/tabSync.ts` with
     `getTabChannel()` returning a singleton `BroadcastChannel`.
  2. Events: `auth:signed_out`, `project:selected`, `workspace:updated`.
  3. `resetAccessFlow()` posts `auth:signed_out`; App.tsx listener
     clears session + routes to lookup.
  4. WS `workspace_update` handler posts `workspace:updated` so other
     tabs hydrate without an independent poll.
- **Acceptance:** Sign out in tab A → tab B routes to lookup within 2s
  without reload. Two tabs of same project converge to one backend
  poll cycle.
- **Effort:** ~4 hrs.

## OBJ-017: TanStack Query migration
- **Status:** OPEN — not started
- **Priority:** Critical (biggest single lever)
- **Tracked in:** [docs/AGENT_READ_HERE_FIRST/CONCURRENCY_ROADMAP.md](../AGENT_READ_HERE_FIRST/CONCURRENCY_ROADMAP.md)
- **Context:** Raw `fetchApi()` + `useEffect` dance hand-rolls dedup,
  SWR, retry, focus refetch, optimistic mutations — all badly.
  TanStack Query collapses six other items on this list.
- **Work:**
  1. Add `@tanstack/react-query` + devtools; wrap `<App />` in
     `QueryClientProvider` with `staleTime: 30s`,
     `refetchOnWindowFocus: true`, `retry: 2 exponential`.
  2. Port workspace + workers fetch in `ProjectWorkspace.tsx` to
     `useQuery`. Delete the retry-with-backoff state machine.
  3. Port `HomeScreen.tsx` project list.
  4. Port `AgentChat.tsx` send → `useMutation` with `onMutate` optimism
     + `onError` rollback.
  5. Port `DetailPanel.tsx` entity updates.
  6. Delete the 2s/15s `setInterval` polling; WS events call
     `queryClient.invalidateQueries`.
- **Acceptance:** Network tab shows one fetch per query key regardless
  of subscribers. Tab-switch return shows cached data + background
  revalidate with no loader.
- **Effort:** ~2 days.

## OBJ-018: Idempotency-Key middleware on /runtime/* mutations
- **Status:** OPEN — not started
- **Priority:** High
- **Tracked in:** [docs/AGENT_READ_HERE_FIRST/CONCURRENCY_ROADMAP.md](../AGENT_READ_HERE_FIRST/CONCURRENCY_ROADMAP.md)
- **Context:** Retry-on-timeout currently spawns duplicate frames /
  messages / Replicate spend. Only the jobs table has a composite
  dedup; sidecar-scoped mutations are unprotected.
- **Work:**
  1. FastAPI middleware in `web_gateway.py` intercepting mutating
     routes; reads `Idempotency-Key` header, hashes
     `(user_id, route, key)`, caches response 24h.
  2. Client UUIDv4 per mutation in
     `apps/morpheus-studio/src/services/api.ts`; re-used on retry.
  3. Storage: Redis (Railway add-on) or interim Supabase table
     `idempotency_cache(key, response_json, expires_at)`.
- **Acceptance:** Replayed mutation returns byte-identical response
  without side effects; 10× concurrent identical POST creates one
  resource.
- **Effort:** ~1 day.

## OBJ-019: Session-bound sidecar write lock
- **Status:** OPEN — not started
- **Priority:** Medium (Critical if we enable multi-editor)
- **Tracked in:** [docs/AGENT_READ_HERE_FIRST/CONCURRENCY_ROADMAP.md](../AGENT_READ_HERE_FIRST/CONCURRENCY_ROADMAP.md)
- **Context:** Two sessions on the same project share one sidecar with
  no concurrency control. Concurrent graph mutations can corrupt
  `workspace_state.json` (non-atomic writes).
- **Work:**
  1. `writer_lease` owned by first session; 60s TTL, auto-renew on
     mutation.
  2. Non-holders get `X-Writer-Lease` header + 423 Locked on mutations.
  3. Frontend shows "Read-only — {owner} is editing" banner and
     disables mutation affordances.
  4. `POST /runtime/{project}/lease/claim` forces transfer (audited).
  5. Option A: lease in sidecar memory. Option B: lease in Supabase
     `project_write_lease` table (survives restarts).
- **Acceptance:** Two users, same project → second sees banner. First
  releases → banner clears within lease TTL.
- **Effort:** ~1-1.5 days.

## OBJ-020: WS-primary + focus-refetch, retire polling
- **Status:** OPEN — blocked on OBJ-017
- **Priority:** Medium
- **Tracked in:** [docs/AGENT_READ_HERE_FIRST/CONCURRENCY_ROADMAP.md](../AGENT_READ_HERE_FIRST/CONCURRENCY_ROADMAP.md)
- **Context:** WS `workspace_update` plus 2s/15s `setInterval` polling
  both hit the sidecar. Wasted bandwidth; polling can overwrite a fresh
  WS update with a stale snapshot.
- **Work:**
  1. Delete `setInterval` in `ProjectWorkspace.tsx:194`.
  2. WS events call `queryClient.invalidateQueries`; TanStack handles
     focus + reconnect refetch.
  3. Fallback: re-enable 10s polling if WS is disconnected > 15s;
     auto-stop on reconnect.
  4. Server adds content hash to `workspace_update` payload so clients
     skip the refetch if unchanged.
- **Acceptance:** Backend logs show <1 poll-driven `GET /workspace`
  per minute per project at steady state.
- **Effort:** ~4 hrs (after OBJ-017).

## OBJ-021: Circuit breakers + per-job worker timeout
- **Status:** SHIPPED — implemented on branch `fix/wave-1-incidents`
- **Priority:** Medium
- **Commit:** (pending merge)
- **Context:** When xAI/Replicate is degraded, tenacity retries
  amplify the outage. No per-job deadline means a wedged subprocess
  blocks a worker forever.
- **Shipped:**
  1. Per-job timeout: `JOB_TIMEOUT_SECONDS` (default 30 min) in
     `workers/supabase_pipeline_worker.py`; on timeout, SIGTERM + mark
     job `error` with reason `"worker_timeout"`.
  2. Enhanced circuit breaker: added `total_count` and
     `distinct_signatures` thresholds alongside the existing `same_count`.
     Jobs that churn with different error signatures (e.g.
     MISSING_APPEARS_IN with different cast×frame combos) now quarantine
     after `CIRCUIT_BREAKER_MAX_TOTAL_FAILURES` (10) total failures or
     `CIRCUIT_BREAKER_MAX_DISTINCT_SIGNATURES` (5) distinct signatures.
  3. Mid-phase sync exponential backoff so transient Supabase failures
     don't spam the sync loop.
  4. Marker scraping fix: ANSI codes + `[label]` prefixes are stripped
     from subprocess stdout before `[SUBSTAGE|ACTIVITY|CHECKPOINT]`
     parsing, restoring progress visibility in phases 3/4/5 UI.
- **Acceptance:** Forced xAI outage doesn't drive worker CPU to 100%;
  wedged job killed at 30 min instead of stuck forever.
- **Effort:** ~1 day.

## OBJ-013: User-uploaded refs into the cast bible
- **Status:** OPEN — not yet investigated
- **Priority:** Low
- **Context:** When the user uploads a cast composite via
  `upload_entity_image`, the file is tagged + stored + reflected in
  `graph.cast[cast_id].composite_path`. But the cast bible
  (`build_cast_bible` in `graph/reference_collector.py`) builds appearance
  notes from `CastIdentity` fields, not from the uploaded image. If the
  upload depicts a different wardrobe / hair / age than the identity says,
  the bible's textual prompt and the visual ref drift apart.
- **Work:** Decide policy — either (a) re-derive identity from the upload
  via a Grok vision pass and rewrite `CastIdentity`, or (b) add an
  `appearance_overrides` block on `CastNode` populated from upload metadata
  that the prompt assembler prepends to the identity description. (b) is
  less invasive; (a) is more accurate but expensive.

---

## Recently shipped (2026-04-20 sprint)

Tracked here as a pointer for agents reviewing recent context. Full
architectural notes live in `docs/AGENT_READ_HERE_FIRST/REMEMBER.md`.

| Object | Commit | Summary |
|---|---|---|
| Scene mapper pre-pass | `cf0fe0f` | `pipeline/graph/scene_map/mapper.py` — direct xAI call producing `source_files/scene_map.json`; CC reads it as authoring spine; ≥80% scene-coverage gate. |
| `mediaStylePrefix` sync | `6abc051` | `set_project_concept` refreshes prefix from `MEDIA_STYLE_PREFIX` whenever slug changes. |
| Hydration debounce + inline upload tagging | `24abf7b`, `4de8f66` | Per-project 30s TTL on `_hydrate_project_assets_for_replica`; uploads tagged inline before Supabase sync; label sourced from `entity["name"]`; `tag_image(force=True)` for re-uploads. |
| Prop blocking + cast↔prop relations | `0617272`, `e7afc9a`, `bef61bd` | Schema additions (`PropRelation`, `PropFrameState.screen_position`, `CastFrameState.prop_relations`, `StagingBeat.prop_*`); enricher emits `prop_states` + bidirectional mirror; prompt assembler renders verb-grouped phrases + per-prop blocking lines. |
| Timeline dialogue overlay readability | `6db626d` | Drops `-webkit-line-clamp`, raises min font 9 → 12, exposes `dialogueIds[]` per frame. |
| Preview / Export / Clip surface separation | `ba587d0`, `aca163e` | `MainStage.FullVideoPreview` plays full video with seek-on-frame-select; `VideoExportWizard` drops clip option; `TimelineBar` clip modal stays the single-clip surface. |
| Dialogue as time-block | `bcf2581` | Duration-based spill decision (~2.5 wps) + duration-weighted word distribution; UI filters use authoritative linkage exclusively; reaction frames silent. |
| Docs catch-up | `08c0bab` | `docs/AGENT_READ_HERE_FIRST/{README,REMEMBER}.md` updated for everything above. |

---

## Archived

### OBJ-001: CC-First Deterministic Graph Construction
- **Status:** SHIPPED — fully implemented and live in production
- **Spec:** `docs/build_specs/cc_first_deterministic_spec.md` (1072 lines)
- **Note:** All 10 implementation steps complete historically. The legacy
  frame-enrichment step has since been removed by the redesign cleanup; current
  Phase 3 runs parser → writer contract application → validators →
  prompt_assembler/materializer.
  Refer to `REMEMBER.md` "ARCHITECTURAL DECISION: CC-First" for the
  current architecture overview.

### OBJ-002 / OBJ-003: Corrective fixes / NAC test run
- **Status:** Superseded by months of subsequent work; no longer relevant
  trackers for current development.

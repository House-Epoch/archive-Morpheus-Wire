# Concurrency & Multi-User UX Roadmap

> **Audit date:** 2026-04-21
> **Scope:** How Morpheus Wire handles concurrent requests between users and
> how that compares to industry-standard SaaS patterns (Linear, Figma,
> Notion, Vercel, Stripe).
> **Tracked in:** `docs/PROJECT_STATUS/ACTIVE_OBJECTS.md` as `OBJ-014`..`OBJ-021`.

This document is the single source of truth for the concurrency-hardening
plan. Each initiative is a self-contained work item with its own `OBJ-###`
id, target file paths, and acceptance criteria. Pick one up, implement it,
and move its `OBJ` entry to "Recently shipped" when it lands.

Read the **Audit** section for context before starting, then jump to the
initiative you are working on.

---

## Audit: current state vs industry standard

### Backend (FastAPI `web_gateway.py` + per-project `server.py` sidecars)

| Concern | Today | Industry standard | Severity |
|---|---|---|---|
| HTTP worker count | Single uvicorn process, no `--workers` ([web_gateway.py:2474](../web_gateway.py)) | Gunicorn + 2-4 uvicorn workers per CPU | HIGH |
| DB connection pool | httpx → Supabase REST, `timeout=10`, no pool sizing | Supabase Pooler port 6543 or asyncpg pool (min=5/max=20) | HIGH |
| Idempotency keys | None; only job table has `(project_id, job_key)` composite | Stripe-style `Idempotency-Key` header, 24h Redis window | HIGH |
| Rate limiting | `core.quotas` on job *initiation* only; no per-endpoint / per-IP limits | `slowapi` token bucket per user + Cloudflare edge | HIGH |
| Sidecar single-writer | Two sessions on same project share one sidecar with no locking ([web_gateway.py:932](../web_gateway.py)) | Session-bound writer lease; others read-only with "someone else is editing" banner | CRITICAL if multi-user |
| Job queue | Supabase table polled every 2s by workers ([workers/supabase_pipeline_worker.py:33](../workers/supabase_pipeline_worker.py)) | Redis-backed BullMQ/ARQ with visibility timeout, DLQ, checkpoints | MEDIUM |
| Worker job timeout | None; runaway subprocess blocks worker forever | Hard deadline (30 min) + heartbeat zombie kill | MEDIUM |
| Circuit breakers | None (tenacity retries only) | `aiobreaker` half-open on xAI/Replicate outages | MEDIUM |
| Response caching | None (no Redis) | Redis + ETag + `stale-while-revalidate` edge headers | MEDIUM |

### Frontend (`apps/morpheus-studio/` — React 19 + Vite + Zustand)

| Concern | Today | Industry standard | Severity |
|---|---|---|---|
| Data-fetching library | Raw `fetchApi()` wrappers ([apps/morpheus-studio/src/services/api.ts](../apps/morpheus-studio/src/services/api.ts)) | TanStack Query / SWR — auto dedup, SWR, retry, focus refetch | CRITICAL (biggest lever) |
| In-flight dedup | Manual, media URLs only ([services/api.ts:68](../apps/morpheus-studio/src/services/api.ts)) | TanStack Query keys dedup all in-flight fetches | HIGH |
| Stale-while-revalidate | None; hydrate overwrites wholesale | TanStack `staleTime` + `gcTime` | HIGH |
| AbortController coverage | Initial workspace load only ([ProjectWorkspace.tsx:62](../apps/morpheus-studio/src/components/ProjectWorkspace.tsx)) | `signal` on every fetch, cancel on unmount/route | HIGH |
| Optimistic updates | Eager state mutation, no rollback | `onMutate`/`onError` rollback (TanStack) | HIGH |
| Double-submit | `isSending` flag exists but doesn't disable button ([AgentChat.tsx:95](../apps/morpheus-studio/src/components/AgentChat.tsx)) | `<button disabled={mutation.isPending}>` | HIGH (easy fix) |
| Polling + WS | Both run concurrently, 2s/15s polling plus WS ([ProjectWorkspace.tsx:194](../apps/morpheus-studio/src/components/ProjectWorkspace.tsx)) | WS primary, polling only as focus fallback | MEDIUM |
| Cross-tab sync | None; two tabs run independent polling + WS; no sign-out propagation | `BroadcastChannel` or shared WS | HIGH (related to tab-switch reload pain) |
| Debounce / throttle | None (`API.chat.setFocus` fires every keystroke [AgentChat.tsx:57](../apps/morpheus-studio/src/components/AgentChat.tsx)) | `useDebouncedCallback` 250-500ms | MEDIUM |
| CRDT / live collab | None | Liveblocks (managed) or Yjs | Only if multi-editor becomes a goal |
| Supabase Realtime | Not used; all pushes through custom `/ws/:projectId` | `postgres_changes` subscription | MEDIUM |
| Offline detection | None | `navigator.onLine` + retry queue | LOW for our use |

---

## Initiatives

Eight initiatives, ordered by impact × effort. Each one is also an
`OBJ-###` entry in `docs/PROJECT_STATUS/ACTIVE_OBJECTS.md`.

### OBJ-014 — Gunicorn + multi-worker uvicorn on Railway
**Why:** Single-process uvicorn means one slow request blocks every user.
`2× CPU + 1` workers is the FastAPI docs default; Railway 1-CPU instance
gets us to 2 workers cheaply.

**Target:**
- `Procfile` (or `railway.json` start command) runs
  `gunicorn web_gateway:app -k uvicorn.workers.UvicornWorker -w 2 --timeout 120 --graceful-timeout 30`.
- `RuntimeManager.backends` dict moves to a process-shared structure
  (Redis key or per-worker sticky routing) because each worker now has
  its own dict. Simplest first step: sticky routing via consistent hash
  on `project_id` so the same project always lands on the same worker.
- Add `/healthz` endpoint if not present (Railway requires one for
  rolling deploys).

**Acceptance:** Two simultaneous `POST /runtime/.../frame_regen` on
different projects don't serialize. Deploy logs show 2 `uvicorn` workers
booted. No regression in sidecar spawn (a project sticks to one worker).

**Effort:** ~1 day (the sticky-routing piece is the subtle part).

---

### OBJ-015 — Disable-submit-during-pending sweep
**Why:** `isSending` / `isSubmitting` state exists in several places but
the corresponding button has no `disabled={...}` binding. User can
double-click Send, Create Project, Approve Gate, Regenerate Frame, etc.
Cheapest win in the entire roadmap.

**Target files (grep surface):**
- `apps/morpheus-studio/src/components/AgentChat.tsx` — send button
- `apps/morpheus-studio/src/components/DetailPanel.tsx` — save buttons
- `apps/morpheus-studio/src/components/Navigation.tsx` — Continue/Export
  (already partially covered via `continueDisabled`, audit the rest)
- `apps/morpheus-studio/src/components/OnboardingWizard.tsx` — Next /
  Submit buttons
- `apps/morpheus-studio/src/components/HomeScreen.tsx` — Create project,
  project-click (already has `selectProject` guard)
- `apps/morpheus-studio/src/components/AccessPortal.tsx` — Sign In,
  Sign Up, Forgot Password, Reset

**Acceptance:** Every mutation button has `disabled={busy || isPending}`.
Playwright test (if we add one) clicks button twice within 50ms and
observes exactly one network request.

**Effort:** ~2 hrs.

---

### OBJ-016 — BroadcastChannel for cross-tab auth + sign-out
**Why:** The ongoing "tab switch reloads the page" pain is partly fixed by
gating bootstrap re-hydrate on user ID (commit `a9e55eb`), but a second
tab is still its own island. Sign-out in tab A doesn't propagate to
tab B; two tabs run duplicate WebSockets and polling loops; two tabs
of the same project can emit concurrent mutations.

**Target:**
- New file `apps/morpheus-studio/src/lib/tabSync.ts` exporting
  `getTabChannel()` → `BroadcastChannel('morpheus:app')`.
- Events:
  - `auth:signed_out` — sent by `resetAccessFlow()`, received by all
    other tabs to clear session + route to `/lookup`.
  - `project:selected` — when a tab opens a project, others (optionally)
    show a "also open in another tab" banner.
  - `workspace:updated` — on WS `workspace_update` in one tab, others
    refresh their Zustand store without independently polling.
- Zustand persist already shares localStorage across tabs; BroadcastChannel
  gives us the push signal that's missing.

**Acceptance:** Open two tabs, sign out in one, the other immediately
routes to the lookup screen (no wait for token expiry). Open the same
project in two tabs — both show the same state after a mutation, with
only one backend poll cycle running.

**Effort:** ~4 hrs.

---

### OBJ-017 — TanStack Query migration
**Why:** This is the biggest single lever. It collapses six other items
on this list (dedup, SWR, retry, focus refetch, optimistic mutations
with rollback, cache invalidation) into one library choice. Also kills
most of the hand-rolled `useEffect`-fetch-setState race conditions.

**Target:**
- Add `@tanstack/react-query` + `@tanstack/react-query-devtools`.
- Wrap `<App />` in a `QueryClientProvider` with config:
  - `defaultOptions.queries.staleTime: 30_000`
  - `refetchOnWindowFocus: true`
  - `refetchOnReconnect: true`
  - `retry: 2 with exponential backoff`
- Port the following in order, one file per commit so we can roll back
  cleanly:
  1. `ProjectWorkspace.tsx` workspace + workers fetch → `useQuery(['workspace', projectId])` + `useQuery(['workers', projectId])`. Delete the retry-with-backoff state machine; TanStack handles it.
  2. `HomeScreen.tsx` project list → `useQuery(['projects'])`.
  3. `AgentChat.tsx` send message → `useMutation({ onMutate: optimisticAdd, onError: rollback, onSuccess: invalidate('workspace') })`.
  4. `DetailPanel.tsx` entity updates → same mutation pattern.
  5. Delete the 2s / 15s `setInterval` polling entirely — WS events call
     `queryClient.invalidateQueries(['workspace', projectId])` which
     TanStack resolves using dedup + SWR.

**Acceptance:** Network tab shows single in-flight fetch per query key
regardless of how many components subscribe. Tab-switch return shows
cached data immediately and re-validates in the background (no loader).
`setInterval` references in workspace-lifecycle code drop to zero.

**Effort:** ~2 days (porting is the time sink; mechanical but tedious).

---

### OBJ-018 — Idempotency-Key middleware on `/runtime/*` mutations
**Why:** Right now a client retry on timeout creates duplicate frames,
duplicate messages, duplicate Replicate spend. The only dedup we have is
the `(project_id, job_key)` composite on the jobs table — which doesn't
cover sidecar-scoped mutations.

**Target:**
- New FastAPI middleware in `web_gateway.py` that intercepts
  `POST|PUT|PATCH|DELETE /runtime/**` and `/bridge/**` (mutating routes):
  - Reads `Idempotency-Key` request header.
  - Hashes `(user_id, route, key)` → Redis key `idempotency:{hash}`.
  - If cache hit with completed response → return cached response.
  - If cache hit with "in progress" sentinel → return `409 Conflict`
    with `Retry-After`.
  - Otherwise set sentinel, run handler, write response body + status
    to cache with 24h TTL.
- Client-side: `apps/morpheus-studio/src/services/api.ts` generates a
  UUIDv4 key per mutation call, re-uses it on retry.
- Redis: add to the stack (Railway Redis add-on). If we defer Redis,
  interim version uses Supabase table `idempotency_cache(key, response_json, expires_at)`.

**Acceptance:** Same mutation replayed within 24h returns byte-identical
response without side effects. Load test of 10× concurrent identical
POST creates 1 resource.

**Effort:** ~1 day (Redis provisioning is the unknown).

---

### OBJ-019 — Session-bound sidecar write lock
**Why:** Two users opening the same project today share one sidecar with
no concurrency control. Concurrent `create_graph_node` / `patch_graph_node`
calls interleave on the same `workspace_state.json`; file writes aren't
atomic, so the graph can corrupt. The Team Console product direction
makes multi-user access more likely (team members collaborating on one
project), so this stops being theoretical.

**Target:**
- Introduce a `writer_lease` on the sidecar: first session to open the
  project gets the lease; others get read-only responses with header
  `X-Writer-Lease: <owner_user_id>`.
- Lease TTL: 60s, auto-renewed on any mutation from the holder.
- Frontend: on receiving `X-Writer-Lease` not-owned, show "Read-only —
  `{owner}` is editing" banner; all mutation buttons disabled.
- Takeover: `POST /runtime/{project}/lease/claim` forces transfer with
  an audit log row.
- Implementation option A (simpler): lease stored in sidecar memory (one
  sidecar = one lease). Works because one project = one sidecar already.
- Implementation option B (robust): lease in Supabase `project_write_lease`
  table so it survives sidecar restarts.

**Acceptance:** Two users open the same project. The second sees a
banner. First user closes / times out → second gets `writer_lease`
notification and banner disappears. Concurrent writes from the same
session still work (no self-lockout).

**Effort:** ~1 day (option A) or 1.5 days (option B).

---

### OBJ-020 — WS-primary + focus-refetch, retire polling
**Why:** Today WebSocket `workspace_update` plus 2s/15s polling *both*
hit the sidecar. Wasted bandwidth, duplicated Zustand hydrates, and
timing races where polling overwrites a fresh WS update with a stale
snapshot. Becomes trivial after OBJ-017 lands.

**Target:**
- Delete the `setInterval` in [ProjectWorkspace.tsx:194](../apps/morpheus-studio/src/components/ProjectWorkspace.tsx).
- Rely on:
  - WS `workspace_update` → `queryClient.invalidateQueries`.
  - TanStack `refetchOnWindowFocus` → fresh data when user returns.
  - TanStack `refetchOnReconnect` → fresh data after flaky network.
- Fallback: if WS has been disconnected > 15s, re-enable a 10s polling
  loop that auto-stops on WS reconnect.
- Server side: WS `workspace_update` carries a content hash so the
  client skips the refetch if the hash matches the last seen state.

**Acceptance:** Backend logs show `<1` poll-driven `GET /workspace`
per minute per project under steady-state. Active generation still
streams updates at near-real-time because WS is the happy path.

**Effort:** ~4 hrs (blocked by OBJ-017).

---

### OBJ-021 — Circuit breakers + per-job worker timeout
**Why:** When xAI or Replicate is having a bad day, tenacity retries
currently amplify the outage — every worker hammers the failing service
in lockstep. A circuit breaker opens the circuit after N failures in
window, fails fast for M seconds, then half-opens to probe.

**Target:**
- Add `aiobreaker` (or equivalent) around:
  - `server.py` xAI calls (wrap `_gateway_retry` compositions in a
    breaker first, retries second).
  - `server.py` Replicate prediction creation.
  - `web_gateway.py` Supabase REST bulk list fetches.
- Config: 10 failures in 60s → open for 30s → half-open 1 probe.
- Per-job timeout on `run_claimed_job` (workers/supabase_pipeline_worker.py):
  - Wrap the subprocess in `asyncio.wait_for(..., timeout=1800)` (30 min).
  - On timeout: `cancel_requested=true`, sigterm, mark job as `error`
    with reason `"worker_timeout"`.
- Telemetry: emit `breaker_opened` / `breaker_closed` events to
  `pipeline_events` so OBSERVABILITY.md has a trace.

**Acceptance:** Forced xAI outage (point to invalid endpoint for 2 min)
does not drive worker CPU to 100% with retries. Job that genuinely hangs
gets killed at 30 min instead of blocking the worker forever.

**Effort:** ~1 day.

---

### OBJ-022 — Phase-3 loop guardrails (shipped 2026-04-24)
**Why:** On 2026-04-24, three live projects (`interknotted_*`,
`e2e_test_*`, `test_spa*`) entered an infinite dead-letter / re-queue
loop on Phase 3. Root cause was three reinforcing bugs across the
queue, worker, and runtime layers — not a concurrency issue per se,
but the failure mode lived in the same claim-RPC + reclaim-policy
surface `OBJ-014`..`OBJ-017` hardened.

**Shipped (follow-on to M5 Reclaim Hardening, migration
`20260424014518_pipeline_job_reclaim_hardening.sql`):**

- **Fix A** — `server._spawn_pipeline_phase_job` now (i) refuses to
  re-queue rows where `payload.dead_lettered=true` with a 409 pointing
  operators at `POST /clear-failure`, and (ii) resets
  `attempt_count=0` + `next_eligible_at=null` on every fresh enqueue.
  New `POST /api/projects/{id}/workers/{worker_id}/clear-failure`
  endpoint is the required path back to runnable.
- **Fix B** — `run_pipeline.block_phase()` writes a partial checkpoint
  (`manifest.phases.phase_N.status='blocked'` + `blockedReason` +
  `blockedDetails`) instead of raising `RuntimeError`. Pipeline exits
  42 → worker classifies as `failure_cause='phase_3_references_blocked'`.
  `server._next_pipeline_target()` treats blocked phases as terminal so
  catch-up does not re-queue.
- **Fix C** — Phase 2 completion heuristic in `workspace_api` now
  requires every frame to carry a non-empty `cinematic_tag.tag` (was
  previously "any graph content"). Prevents premature Phase-3 spawn
  against unenriched frames.
- **Fix D** — `persistence.assets.Assets.hydrate_project_tree` asserts
  required scaffolds and retries via logical_path before emitting
  `worker_hydrate_incomplete`. Worker pre-flight surfaces
  `failure_cause='worker_hydrate_incomplete'` on the `status='error'`
  payload so the dead-letter path is deterministic.
- **Fix E** — `bin/local-dev.sh` mirrors Railway's 3-role split
  (sidecar + worker + gateway) so developers exercise the queue/claim
  code paths locally. Previously `python3 -m web.sidecar_app` alone ran
  `worker_role=web` and never hit the surface this loop lived in.
- **Migration** — `20260424093054_phase3_claim_rpc_dead_lettered_guard.sql`
  hardens the claim RPC to skip rows where
  `payload->>'dead_lettered' = 'true'` and enforces the attempt-count
  cap on `status='queued'` rows (not just the reclaim branch).

**Docs:** `docs/AGENT_READ_HERE_FIRST/README.md` §"Phase-3 Loop & Dead-letter
Recovery" + `OBSERVABILITY.md` §1.2.

---

## Implementation sequence

Suggested order to maximize incremental value:

1. **OBJ-014** (workers, 1 day) — infra resilience, no user-facing risk.
2. **OBJ-015** (submit-disable sweep, 2 hrs) — immediate UX wins.
3. **OBJ-016** (BroadcastChannel, 4 hrs) — kills the tab-switch pain class.
4. **OBJ-017** (TanStack Query, 2 days) — unlocks 020 + 021's frontend
   halves and makes the rest of the frontend work cheap.
5. **OBJ-018** (Idempotency-Key, 1 day) — safety against retry storms
   and double-charge incidents.
6. **OBJ-019** (writer lease, 1-1.5 days) — only urgent if we turn on
   true multi-editor; OK to defer.
7. **OBJ-020** (retire polling, 4 hrs post-017) — cleanup after 017.
8. **OBJ-021** (circuit breakers + job timeout, 1 day) — resilience
   against provider outages.

Total: ~7.5 engineer-days for the full set. Items 1-4 (3.5 days) cover
80% of the user-visible smoothness gap with Linear/Figma-class SaaS.

## Verifying a change

Run the concurrency smoke test before calling any of the above "done":

1. Open the same project in two browser tabs.
2. Sign out in one — the other should route to `/lookup` within 2s
   without reload. (OBJ-016)
3. Click "Send" on the chat 5× in rapid succession — exactly one
   request in network tab. (OBJ-015, OBJ-017, OBJ-018)
4. Switch to another tab for 30s, return — data is current, no
   `AccessLoadingScreen` flash. (already shipped in `a9e55eb`, OBJ-017
   reinforces)
5. Force offline for 10s, come back online — workspace refreshes
   without manual reload. (OBJ-017)
6. Start a frame generation, kill the worker process — job moves to
   `error` state within 60s, not stuck in `running` forever. (OBJ-021)

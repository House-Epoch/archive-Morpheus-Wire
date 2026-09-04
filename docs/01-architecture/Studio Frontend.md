---
aliases: [studio, SPA, frontend, morpheus-studio]
tags: [type/concept, area/web, project/morpheus-wire]
updated: 2026-09-04
source: apps/morpheus-studio · web/routes/gateway_static.py
---
# Studio Frontend

`apps/morpheus-studio` is the only front end: **Vite 7 + React 19 +
TypeScript 5.9**, Tailwind 3.4 with shadcn/Radix primitives, zustand for state,
`@supabase/supabase-js` for **auth only**, Stripe for checkout. It is built
into the Python image and served by the gateway ([[Gateway]] → static route).

> [!important] Design is frozen — [[ADR-005 Studio design is frozen]]
> Visual design, layout, copy and component structure stay as they are.
> Permitted changes are behavioural: data flow, error handling, dead-code
> removal, bundle and cache performance.

## Layout

| Path | Files | Purpose |
|---|---|---|
| `src/App.tsx` (1 852 lines) | 1 | shell, auth gate, lazy-loaded surfaces (13 route-level chunks) |
| `src/App.css` (~25 700 lines, 587 KB) | 1 | the whole stylesheet; unsplit |
| `src/components/` | 177 | product components; `ui/` 11 shadcn primitives; `admin-console/` 23 |
| `src/services/api.ts` (3 016 lines) | | the API client, signed-URL batcher, WebSocket service |
| `src/store/index.ts` | | zustand store, navigation persistence, recovery hydration |
| `src/hooks/` | 14 | `useAdaptivePolling`, `useCheckpointActions`, `useStaffPipelineStream`, … |
| `e2e/` | 6 specs | Playwright; 33 tests, 2 run in CI |

## Data flow

The Studio talks to one origin. Requests fall into three families:

| Prefix | Served by | Notes |
|---|---|---|
| `/auth/*`, `/bridge/*`, `/api/economy/*`, `/api/profile`, `/api/account/*` | gateway directly | Postgres + Storage reads/writes, job enqueue |
| `/api/projects/{id}/*`, `/runtime/{id}/*`, `WS /runtime/{id}/ws/…` | gateway **proxy → per-project sidecar** | chat, uploads, frame/clip tools, gate approvals. Target: gateway-native ([[Sidecar Retirement]]) |
| `/{path}` | gateway static | SPA shell and hashed assets |

**Workspace refresh** is the heartbeat of the Studio. `ProjectWorkspace.tsx`
polls the workspace with an action-dependent cadence (`useAdaptivePolling.ts`):

| State | Interval |
|---|---|
| user action burst | 1.5 s |
| generating frames | 3 s |
| generating assets / script | 4 s |
| generating references | 5 s |
| generating video / export | 6 s |
| idle | 15 s |
| review | 30 s |
| tab hidden | 60 s |

A WebSocket (`wsService`, subprotocol `morpheuswire-bearer.<jwt>`) delivers
`workspace_update`, `worker_snapshot`, `project_update`, `worker_update`,
`entity_image_generated`, `frame_generated`. Server-side the socket is itself
a poll-and-push loop (worker poll 2 s, snapshot poll 5/30 s). Polling is the
safety net; the socket is an accelerator. Under the redesign the socket is fed
by Postgres change notifications on the jobs and assets tables, and polling
drops to the idle cadence whenever the socket is healthy ([[Sidecar Retirement]]).

Media never flows through the backend: the client batches object keys into
`POST /bridge/projects/{id}/media/signed-urls` (16 ms debounce, 80 per batch)
and loads from Supabase's CDN — [[Storage and CDN]].

## User-visible failure states and where they come from

The target replacement for this whole table is one `PipelineState` object rendered verbatim — see [[Gate Flow Contract]].

| Surface | Trigger today | Design intent |
|---|---|---|
| Full-screen "Couldn't open {project}" + Retry (`PageLoader` error variant) | workspace hydrate threw or exceeded 75 s | Workspace is a Postgres read; p95 under 800 ms; the card appears only on a real 5xx |
| Progress button `retry` / `blocked` / `waiting` (`ProgressButton.tsx`) | `executionState` from the snapshot: `replanning > failed > generating > queued > blocked > paused > awaiting_user_gate` | Same vocabulary; `blocked` only for `needs_input` causes with a named action ([[Reliability Contract]] rule 3) |
| "Pipeline failed" / "Investigating — project appears stalled" strip (`WorkerActivity.tsx`) | error job row or feed stalled | Stalls cannot happen once status derives from jobs + assets; the strip shows the classified cause and one action |
| 503 `Retry-After: 2` on any request | GoTrue user lookup blip (`auth_middleware.py`) | Verify JWTs locally against the project JWKS; GoTrue only on cache miss |
| 502/503/504 "Runtime is starting / busy / restarted" | per-project sidecar lifecycle (`proxy.py`) | Gone with the sidecar |
| Boot overlay in `index.html` and "taking longer than expected" banner | app failed to render in 4.5 s / 8 s | Keep as last resort; should not trigger once the shell is served from cache |
| Marketing landing page with "Sign in" while `?surface=studio` is in the URL | Supabase emitted SIGNED_OUT mid-session (global-scope sign-out from another client, revoked session) — `App.tsx` `onAuthStateChange` | An explicit "You were signed out" state that keeps the studio surface and offers Sign in; sign-out uses the local scope ([[WP-12 Production Readiness]] Part A) |
| Sign-in form whose Continue does nothing | `/auth/config` failed (abort, 503, timeout) and `authEnabled` is false | "Sign-in service unreachable" with Retry; `config_failed` telemetry (Part A) |

> [!todo] Behavioural gaps from [[2026-09-04 Production Audit]] § Studio front end (fix: [[WP-12 Production Readiness]] Part I)
> Only the auth wrapper has a fetch timeout (F-3); pollers never back off
> and four ignore tab visibility (F-4); a failed refresh after 401 keeps
> polling with a dead token (F-5); forty user actions swallow errors to the
> console (F-6); the access token rides in `?access_token=` on cover URLs
> (A-2); recharts, Stripe and sonner sit in the initial vendor chunk (F-1);
> the workspace poll re-resolves every signed URL per tick (F-2).

## Bundle and cache (as built)

- `index.html` → `Cache-Control: no-cache`; `assets/*` → `public, max-age=31536000, immutable`; others → `public, max-age=3600, stale-while-revalidate=86400`.
- Manual vendor chunks: tour, supabase, radix, motion, icons, state.
- Two heavy lazy chunks: `AdminConsoleWorkspace` 280 KB, `ProjectWorkspace` 268 KB; entry 204 KB.
- **CSS is one 508 KB file.** Splitting `App.css` by surface is the one build
  change with a measurable first-paint win and zero visual change (WP-6).
- `public/` ships ~2.8 MB of demo JPEGs and media-style previews served with
  the 1 h rule; they should move to Storage or gain hashed names (WP-6).

## Removed on 2026-09-03 ([[Deletion Ledger]])

Zero-importer components: `MainStage`, `IdeaContextReview`, `StagingBlockMap`
(+ utils), `WorkflowDiagnostics`, `WorkerOverlay`, `TimelinePanel`,
`DiagnosticLinkModal`, `OutlineSectionBlocks`, `CustomCursor`, `BrandBackdrop`,
`hooks/useTime`, `lib/scriptFormatter`, `config.ts`, the unmounted second data
layer `hooks/useBackend.ts` + `hooks/index.ts`, 42 unused shadcn primitives
and 31 unused npm dependencies, and the "sealed v5 snapshot" takeover banner
(a state that can no longer occur). One lint error in `TimelineBar.tsx` was
fixed without behaviour change. Rendered output is unchanged.

## Clip playback (2026-09-03, [[ADR-008 Timeline player is an editor transport]])

The Video tab and the timeline's clip player share one preference in the
store: `videoPlaybackMode` (`single` | `playthrough`) and `videoRepeat`. Both
render `PlaybackModeToggle` (the camera that extends into two cameras joined
by an arrow) and `RepeatToggle`. The timeline player is an editor transport:
previous / play-pause / next, a clock, a sequence scrubber of duration-weighted
clip blocks with the playhead inside the active block, and keyboard control
(Space or K, arrows, R, Escape). `lib/clipPlayback.ts` decides what happens
when a clip ends (repeat, advance, wait for a rendering clip, stop) and is unit
tested; `DualClipPlayer` reports a blocked autoplay as the paused state instead
of logging an error, and resumes a paused clip from where it stopped.

## Tests

- Unit: Vitest (`npm test` → `vitest run src`), 68 colocated files; jsdom is
  opted into per file with `@vitest-environment jsdom`. Run from PowerShell on Windows.
- E2E: Playwright, chromium, `e2e/`; CI runs the unauthenticated smoke, the
  frozen Story Atom package walkthrough (`package-smoke.spec.ts`), the workspace
  rendering spec and the timeline clip player spec (`timeline-player.spec.ts`,
  mounted by `e2e/fixtures/timeline-player.html` with three two-second webm
  fixtures; no backend, no session).
- CI gate: `eslint .` → `tsc -b` → `vitest` → `vite build`.

Related: [[Gateway]] · [[Storage and CDN]] · [[Project Status Derivation]]

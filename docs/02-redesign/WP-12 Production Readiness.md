---
aliases: [WP-12, production readiness, audit fixes]
tags: [type/workpackage, area/web, area/auth, area/economy, area/pipeline, area/ops, project/morpheus-wire, status/active]
updated: 2026-09-04
---
# WP-12 Production Readiness

The fixes for [[2026-09-04 Production Audit]], ordered by risk retired per
hour. Finding ids (`S-1`, `M-2`, `D-16`, …) refer to that report. Each part
is one PR against `main` with its own tests; a part is done when its
acceptance line is a fact on `main` and, where it touches a request path,
the [[Deploy]] § Post-deploy probe passes afterwards.

Parts that overlap an existing package cite it and do only the slice the
audit needs; the package keeps the rest.

## Part A — stop the silent logout (S-1, S-5, S-6, O-1, O-2)

Files: `apps/morpheus-studio/src/App.tsx`, `LandingPage.tsx`,
`web/gateway_app.py` (request-log middleware), `web/gateway.py`,
`media/mirror.py` or wherever `media_signed_url_db_pending` is logged,
`apps/morpheus-studio/e2e/smoke.spec.ts`.

- `supabaseClient.auth.signOut({ scope: 'local' })` everywhere; the
  cross-tab broadcast keeps the other tabs coherent.
- A SIGNED_OUT event while a workspace is open renders an explicit "You were
  signed out" state with Sign in, never the marketing page; the URL keeps
  `?surface=studio`.
- `/auth/config` failure renders "Sign-in service unreachable" with Retry and
  posts `config_failed` to `/auth/telemetry`; a 5xx `/auth/bootstrap` keeps
  the session and shows "couldn't load your account" with the correlation id.
- Gateway request log: one structured line per request with method, route
  template, status, duration ms, correlation id, user id (when authenticated),
  Story Atom opens and open ms. Health and static routes excluded.
- `media_signed_url_db_pending` becomes DEBUG, or one aggregated INFO line
  per request.
- Smoke and probes use a dedicated test account, documented in [[Deploy]].

Acceptance: a Playwright test that revokes the session mid-open lands on the
signed-out state with the studio surface preserved; `railway logs` shows one
`gateway_request` line for `/bridge/projects/{id}/workspace`; the signed-URL
event no longer appears at INFO.

## Part B — the three verified data-integrity bugs (D-1, D-2, D-5)

Files: `persistence/runtime.py`, `web/routes/gateway_privacy.py`,
`tests/test_gateway_privacy_routes.py`, `persistence/economy.py`.

- Delete the dead background-loop path; `_fire_and_forget` schedules with
  `create_task` when a loop is running and `asyncio.run` otherwise, keeps a
  reference, logs a failure at WARNING with the traceback.
- Privacy maps renamed to `morpheuswire_*`; any non-404 failure aborts
  before `delete_auth_user` with 503; response carries `deleted: false`
  whenever `warnings` is non-empty.
- `cancel_subscription` is an `update_rows` with id and active-status
  filters and raises when zero rows match.

Acceptance: a test calls `_fire_and_forget` unstubbed and asserts the row
write; the privacy test asserts the `morpheuswire_*` names and the abort;
the cancel test asserts a PATCH, not an upsert.

## Part C — protect job payloads and approvals (D-3, D-4, D-6, D-8, D-21, D-22)

Files: `persistence/pipeline_jobs.py`, `persistence/teams.py`,
`web/sidecar_approval_gates.py`, `web/sidecar_app.py`,
`workers/supabase_pipeline_worker.py`.

- Heartbeat: when the existing payload cannot be read, omit `payload` from
  the PATCH (touch `updated_at` only). Never write a payload built without
  the preserve pass.
- Legacy transition branch goes through `update_rows` with status and
  worker filters and returns `bool(rows)`.
- Gate approval: the durable write raises 503 on failure; the job is spawned
  only after the row is confirmed.
- `create_team`: insert, surface the unique violation as 409.
- Worker: `suppress(asyncio.CancelledError)` around the cancel-watch await
  and the stop task awaited before the run body returns; hold settlement
  moves inside the fence before the terminal transition, with
  `payload.settlement_pending` stamped on failure and a repair sweep; the
  wedged-cancel sweeper reads `economy_hold_id` and settles; the test-report
  `subprocess.run` moves to `asyncio.to_thread`.

Acceptance: heartbeat test with a failing read asserts `payload` absent from
the PATCH; approval test with a failing durable write asserts no spawn; a
worker test asserts a Stop settles the hold before the row is terminal.

## Part D — correct the money (M-1 … M-8, D-25) — with [[WP-7 Economy Consolidation]]

Files: `pipeline/llm/task_routes.py`, `xai_client.py`, `morpheus_agent.py`,
`core/usage_tracking.py`, `core/financials.py`, `core/cost_router.py`,
`pipeline/storyatom/observability.py`, `pipeline/handlers/base.py`,
`video_clip.py`, `web/sidecar_chat_runtime.py`, a new migration for the
rate card and tier seeds, `tests/test_financials.py`, a new
`tests/test_rate_card_matches_code.py`. Story Atom's calculator and
`pricing.py` are a vendor PR ([[Vendor Pin Bump]]).

- Pin the default text model to an explicit id; add grok-4.6 and
  gpt-5.6-sol rows to `FALLBACK_PRICING`, `MODEL_COSTS` and the migration;
  `LLM_COST_PER_1M` derives from the pinned row.
- Story Atom rows with `pricing_note` or 0.0 and no provider figure are
  recorded with `estimated_cost_usd=None` so Morpheus prices them;
  `cost_router._coerce` treats 0.0 with no provider cost as unpriced.
- Assistant turns open a usage job per turn and settle through
  `route_incremental`; the agreement form quotes what will be debited.
- Video input-image charge recorded per reference image.
- One migration regenerated from `FALLBACK_PRICING` and `financials.py`
  tier constants; a test diffs the latest-effective rows against code.
- Transcription rate corrected; page estimate uses the routed model.
- Settlement with lagging usage rows settles at the routed cost of the rows
  present and marks `usage_pending`; a reconciliation pass charges the
  remainder when rows land; `settle()` refuses above `max_cost_usd`.

Acceptance: `tests/test_rate_card_matches_code.py` green; a live canary
turn in the assistant produces a settled usage job; a clip with references
records the input charge.

## Part E — one graph open per request (L-1, L-2, L-6, L-7) — with [[Sidecar Retirement]]

Files: `web/routes/gateway_bridge_projects.py`,
`web/workspace_progress_storyatom.py`, `web/gateway_project_summary.py`,
`core/economy.py`, a new migration for the six indexes.

- Workspace handler body runs under one `story_atom_graph_read_scope()` in
  one `to_thread`; `derive_storyatom_status` and
  `reconcile_storyatom_production` receive the opened handle.
- Directory card `_build` wrapped in one scope; summary cache keyed on the
  stamp with no TTL.
- Workspace poll reads one project row; card PATCHes batched; terminal job
  lists limited; economy sums paginate past 1,000 rows.
- Indexes from the audit's index-gap list.

Acceptance: the request log shows `story_atom_opens=1` for a workspace read
and for each card; probe p95 for the workspace route under 3 s on the test
project.

## Part F — truthful readiness and real alerts (S-4, S-7, O-3, O-5, O-6)

Files: `web/routes/gateway_health.py`, `workers/supabase_pipeline_worker.py`
(health server), `core/loop_watchdog.py`, `core/gateway_metrics.py`,
`.github/workflows/ci.yml` (new `post-deploy` job).

- `/ready` probes GoTrue `/auth/v1/settings` with the anon key.
- Worker `/ready` gates on loop tick age and breaker state.
- Watchdog calls `dispatch_alert` from its thread with a synchronous 3 s
  POST; `gateway_loop_stalls_total` exported; quarantine, dead-letter and
  Supabase-loss call the same sink.
- `scripts/post_deploy_probe.py` runs as a required job with the Railway
  token and the test account; fails the run.

Acceptance: a deploy with a wrong anon key fails the healthcheck; the CI
run for a merge to `main` shows the probe job green.

## Part G — remaining on-loop work and the guard (S-2, S-3, S-9, L-5, D-22)

Files: `persistence/assets/core.py`, `core/file_lock.py`, `media/mirror.py`,
`web/routes/media_tools.py`, `web/gateway_app.py`, `web/admin_console/*`,
`scripts/loop_lint.py` (rule MW002, its own script rather than a `morpheus_lint.py` plugin so it can carry an allowlist), a new `tests/test_loop_lag.py`.

Run the guard locally with:

```
python scripts/loop_lint.py
python scripts/loop_lint.py --write-allowlist   # only after removing a violation
```

Acceptance: MW002 green with the allowlist empty for `web/routes/`; the
loop-lag test asserts zero stalls across config, lookup, list, workspace,
select, edit-presets and reference-assets.

## Part H — pipeline money safety (D-16 … D-20, D-23, D-24, D-26)

Files: `pipeline/storyatom/packages/execute.py`, `pipeline/handlers/*.py`,
`pipeline/media/billing.py`, `pipeline/storyatom/adapter.py`,
`pipeline/ensemble/spend.py`, `pipeline/agent/skills/media_tools/*.py`,
`observability/agent_telemetry.py`.

- `provider_completed` flag in the executor; post-provider failures settle
  with `delivered_with_warnings`, never release; `CancelledError` excluded.
- Overflow-window failure annotates instead of raising.
- Handler outputs carry `provider_url` and `prediction_id`; download
  failures retry the download, never the render; artifact copies are atomic
  and validated before billing treats them as durable.
- Idempotency key on Replicate create; re-attach on transport error.
- `exit_class` on `StoryAtomRunResult`; `needs_input` for 400/401/402/403/
  422 and safety filters; 124 and signalled children classified.
- add_frame validates anchors before paying and never deletes a paid
  render; transition clips persist the prediction id first; agent-run error
  text redacted.

Acceptance: an executor test that raises after `generate()` asserts the
stamp kept and the hold settled; a handler test with a 403 download asserts
no second render; the Reliability Contract rule 3 test passes for every
class.

## Part I — front-end resilience (A-2, F-1 … F-7) — with [[WP-6 Edge - Auth, CDN, CSS]] Part C

Files: `apps/morpheus-studio/src/services/*.ts`, `lib/*.ts`,
`components/*.tsx`, `vite.config.ts`, `index.html`, `main.tsx`,
`web/auth_middleware.py`.

Shared `fetchWithTimeout`; exponential backoff and visibility gating in
every poller; sign out once and stop pollers when refresh fails; the forty
swallowed actions routed through `showFullErrorToast`; `vendor-charts` and
`vendor-stripe` chunks; CSS split; covers served without the query token and
the gateway stops reading `access_token` from the query string;
`?package-smoke=1` gated to non-production.

Acceptance: initial payload under 200 KB gzip; a test with a stalled fetch
asserts the timeout error; no `access_token=` in any request URL in the
smoke run.

## Part J — observability floor (O-4, O-7, A-3, A-4)

Build sha and user id on every client error report; hidden sourcemaps;
`X-Request-Id` from the client; correlation id shown in error toasts;
retention jobs for client errors and pipeline events; `/auth/lookup`
rate-limited, one RPC, same shape for known and unknown; `/docs` and
`/metrics` gated in production; `/ready` trimmed.

## Part K — cleanup (C) — with [[WP-2 Configuration and Schema Hygiene]]

Delete Tier 1 from [[Deletion Ledger]] § "Audit 2026-09-04"; consolidate
Tier 2 one family per PR; decide Tier 3 in ADRs. Acceptance: zero modules
under production packages with no non-test importer (a lint-as-test).

## Tracking

| Part | PR | Status |
|---|---|---|
| Docs (this note, the report, vault updates) | [#636](https://github.com/houseepoch/morpheuse-wire/pull/636) | merged 2026-09-04 |
| A — silent logout, request log | [#638](https://github.com/houseepoch/morpheuse-wire/pull/638) | merged and **proved live** 2026-09-04 (below) |
| B — verified data-integrity bugs | [#637](https://github.com/houseepoch/morpheuse-wire/pull/637) | merged 2026-09-04 |
| C — job payloads, approvals, team slugs, user Stops | [#639](https://github.com/houseepoch/morpheuse-wire/pull/639) | merged 2026-09-04; the smoke passed on its build |
| D — pricing truth | [#640](https://github.com/houseepoch/morpheuse-wire/pull/640) | merged 2026-09-04: pinned model, rate-card rows and sync migration, harvested rows re-priced, video input charge, execute turns settled; tier seeds left as a decision; migration `20260904120000_rate_card_sync_2026_09_04.sql` to apply |
| E — one graph open per request | [#641](https://github.com/houseepoch/morpheuse-wire/pull/641), [#642](https://github.com/houseepoch/morpheuse-wire/pull/642), E.3 [#644](https://github.com/houseepoch/morpheuse-wire/pull/644) | merged 2026-09-04. Live after #641: workspace reads open the graph **once** (was 2–3). #642 added per-phase `spans` to the request log, which showed `read_model` at 3.3–5.8 s while the open itself took 50–95 ms; profiling the uncached snapshot on the frozen Orchid fixture found 93 of 100 s in `StoryAtomGraph.pictures()` (238 calls per build, each rescanning every dialogue row per picture). E.3 memoises pictures, leaf lookups, node lookups and a dialogue-link index per handle: uncached build 27.4 s → under 5 s locally. Hot-path indexes in `20260904130000_hot_path_indexes.sql` (to apply). L-6 (owner-rows read) and L-7 (>1,000-row usage sums) remain |
| F — truthful readiness, alerts, probe in CI | [#643](https://github.com/houseepoch/morpheuse-wire/pull/643) | merged 2026-09-04: `/ready` probes GoTrue with the anon key; worker `/ready` follows the claim loop; stalls, quarantine, dead-letter and Supabase loss alert; `gateway_loop_stalls_total` on `/metrics`; `post-deploy-probe.yml` needs `RAILWAY_TOKEN`, `TEST_ACCOUNT_USER`, `TEST_ACCOUNT_PASSWORD` secrets and `MORPHEUSWIRE_ALERTS_WEBHOOK_URL` on both services |
| G — remaining on-loop work and the guard | [#646](https://github.com/houseepoch/morpheuse-wire/pull/646) | S-3 frame reference graph reads, reference-folder walks and edit presets run in `asyncio.to_thread` under one read scope; S-9 gateway REST bodies ≥ 128 KB decode in a thread; S-2 the hydrate merge under the advisory lock runs in a thread; L-5 admin PostgREST helpers share one pooled client per loop. Guard: `scripts/loop_lint.py` (MW002) walks every `async def` under `web/`, `persistence/`, `media/`, `core/` for blocking calls not handed to a thread; `tests/test_loop_lint.py` fails on any key missing from `scripts/loop_lint_allowlist.txt` (126 known entries at merge; burn down, never grow). Not done: the allowlist is not yet empty for `web/routes/` (mostly small `load_json`/`write_text` on onboarding files and `request.json()`), and `tests/test_loop_lag.py` is still to write |
| H — pipeline money safety | [#645](https://github.com/houseepoch/morpheuse-wire/pull/645) (first slice) | D-17 overflow-window failure annotates (`complete_with_provider_overflow_warning`) instead of dropping the delivered clip; D-19 canonical artifact copies are atomic; D-23 add-frame keeps a paid render it could not splice; agent-run error text redacted. Second slice ([#650](https://github.com/houseepoch/morpheuse-wire/pull/650) row, [#651](https://github.com/houseepoch/morpheuse-wire/pull/651) code): D-16 a Stop (`CancelledError`) no longer releases the media reservation; the worker's cancel settlement bills what landed and releases the rest. D-18 is covered: `download_output` already retries the GET with backoff and writes atomically, and the render is never repeated for a download failure. Still open: D-20 (a read timeout on the `Prefer: wait` create is neither retried nor recorded as a possible orphan charge), D-24 (failure classes), D-25/D-26 |
| I — front-end resilience | [#647](https://github.com/houseepoch/morpheuse-wire/pull/647) (first slice) | F-3 one `fetchWithTimeout` (30 s JSON, 180 s uploads) behind `fetchApi`, `bridgeFetch`, the economy, profile and admin-console clients; F-5 a 401 that a refresh cannot cure raises `morpheus:session-lost`, and the shell signs this browser out once and shows the signed-out state instead of polling with a dead token; F-4 the admin overview, project debug and spend-tracker pollers skip hidden tabs; F-1 `vendor-charts` (recharts, d3) and `vendor-stripe` chunks leave the shared vendor bundle; F-7 `?package-smoke=1` only mounts on a local hostname; A-2 the gateway reads `?access_token=` only on GET/HEAD of cover, file, thumbnail, archive and share paths (the ones the Studio stamps), never on a mutation or a JSON route. Still open: F-2 (re-normalising the snapshot per poll), poller backoff on repeated failure, the CSS split, F-6 (the remaining swallowed catches), F-8 |
| J — observability floor | [#648](https://github.com/houseepoch/morpheuse-wire/pull/648) | O-4 every Studio request carries an `x-correlation-id` claim (the gateway logs it as `client_cid_claim` beside its own id); server-fault messages end in `(ref <8 chars>)` so a user can quote the request; client error reports carry `user_id` and the build commit; retention `morpheuswire_prune_telemetry()` (client errors 30 d, pipeline events 90 d) scheduled nightly by pg_cron in `20260904140000_retention_client_errors_pipeline_events.sql` (to apply); A-3 `/auth/lookup` asks GoTrue for one filtered page instead of walking every user, decodes off the loop, and is limited per address (`MORPHEUSWIRE_AUTH_LOOKUP_RATE_LIMIT`, default 30/min, 429 + Retry-After); A-4 `/docs`, `/redoc` and `/openapi.json` are off unless `MORPHEUSWIRE_EXPOSE_API_DOCS=1`; `/metrics` requires `MORPHEUSWIRE_METRICS_TOKEN` when set; `/ready` no longer names the active project; L-7 token-usage sums page past PostgREST's 1,000-row cap. Not done: hidden sourcemaps (nothing consumes them yet), O-7 dead code (Part K), the same shape for known and unknown lookups (the sign-in form branches on `hasAccount`) |
| K — cleanup | [#649](https://github.com/houseepoch/morpheuse-wire/pull/649) (Tier 1, first pass) | 37 files gone: eleven importer-free Python modules with the ten tests that existed only for them, Studio `FrameAtomDetails`, three unused hooks, `lib/utils.ts`, ten shadcn leftovers and `components.json`, ten npm packages (43 removed from the lockfile), `aiofiles`/`xai-sdk`/`cairosvg` from `requirements.txt`; `CONTRIBUTING.md` no longer describes the retired engine. Each deletion was checked against a text scan of every tracked file (`[[Deletion Ledger]]` § Audit 2026-09-04 records the kept-after-all cases). Not done: Tier 2 consolidation, Tier 3 decisions, the orphan-module lint-as-test |

## Live proof 2026-09-04

After #636, #637, #638 and #639 were on `main` (`bd3e1243`, built 05:33–05:45Z):

- `railway logs --service web`: 176 `gateway_request` lines in the last 389,
  zero `media_signed_url_db_pending`, zero `web-gateway` `event_loop_stall`.
- `python scripts/post_deploy_probe.py` (full, with the Playwright smoke,
  run from the checkout that holds the test account): latency p95 within
  budget on all four routes; 28 `runtime` (sidecar) stalls, all
  `blocking_call_on_loop` in Story Atom graph opens — Part G / [[Sidecar Retirement]];
  smoke signed in (38.5 s), opened the first workspace (35.0 s), found the
  agent panel (31.0 s), signed out. **PASS.**
After #644 and #645 were on `main` (`d87d0af7`, built 06:28Z), probe run from
PowerShell (the Git Bash temp dir is not writable for Playwright):

- latency p95 within budget on all four routes; 1 `runtime` stall
  (`find_story_atom_sandbox`), 0 gateway stalls; smoke signed in (19.0 s),
  opened the workspace (21.4 s), found the agent panel (24.2 s). **PASS.**
- `/ready` now carries `authStatus: ok`; `/metrics` serves
  `gateway_loop_stalls_total 0`.
- Workspace opens on the Strangers project: `story_atom_opens=1`,
  `read_model` 2.4–2.9 s (was 3.3–5.8 s before E.3); on the small
  login-recovery project 1.2 s. One open showed `workspace_ready` at 4.1 s,
  which is the hydrate-on-first-touch path — the next latency target after
  L-6/L-7.

After #646 (G), #647 (I) and #648 (J) each reached `main` (`ca52ee74`,
`244a9df5`, `4f288666`), the probe passed on every build (latency within
budget, 0 gateway stalls, smoke sign-in → workspace → agent panel):

- Part I: covers answer 307/204 on the query token; the only 401 in 600
  request lines was a runtime chat route on an expired bearer, not a
  media path. No `?access_token=` reaches a JSON route.
- Part J: `/openapi.json` and `/docs` now serve the SPA shell (the API
  document is gone); `/ready` no longer carries `activeProjectId`;
  `/auth/lookup` answers within the limit; `/metrics` stays public until
  `MORPHEUSWIRE_METRICS_TOKEN` is set.

Migrations, 2026-09-04 07:20Z: `supabase db push --linked` applied the six
pending files (the three from 09-02/09-03 the owner had not run, the rate
card sync, the hot-path indexes, the retention function) and then
`20260904150000_enable_pg_cron_schedule_prune.sql`, which enabled `pg_cron`
and scheduled `morpheuswire_prune_telemetry` nightly (`cron.job` has the row;
102 pricing rows; both retention indexes and the function exist). The CLI
is linked and authenticated on the owner's machine, so migrations are no
longer an owner-by-hand step.

- Part B's `cancel_subscription`, privacy maps and background syncs, and
  Part C's heartbeat, approval and team paths are proven by their unit tests;
  a live canary of a user Stop and of a gate approval under a failing
  durable write is still to run.

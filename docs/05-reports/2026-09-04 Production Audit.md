---
aliases: [production audit 2026-09-04, audit 2026-09-04, readiness audit]
tags: [type/report, area/web, area/auth, area/economy, area/pipeline, area/ops, project/morpheus-wire, status/active]
updated: 2026-09-04
---
# 2026-09-04 Production Audit

Full website review and codebase audit of `main` at `e677a398` (deployed
04:44Z, Story Atom pin `7753085` matching). Seven parallel read-only audits
over the checkout (sign-in path, pricing, exception handling across web,
persistence, worker and pipeline, latency, observability, front end,
cleanup), cross-checked against the live site in a signed-in browser, the
repo's own [[Deploy]] § Post-deploy probe, and Railway logs. Nothing was
edited, no pipeline was run, no live data was written.

The fixes are tracked as [[WP-12 Production Readiness]]. Each finding below
carries an id (`A-1`, `M-3`, …) that the work package and the PRs cite.

> [!abstract] Verdict
> Not shippable as production until WP-12 tier 1 lands. The site is up,
> sign-in works, the probe passes and security headers are correct. But
> opening a project on the live site silently dropped the signed-in owner to
> the marketing page and the gateway keeps no request log that could explain
> it; the pricing ladder under-bills the default text model by roughly half,
> records OpenAI calls at zero and never charges assistant turns; account
> deletion deletes the login but leaves the data; and a helper every graph
> edit relies on to reach Supabase has raised `NameError` since a refactor.

## Live site review

Measured from the Browser pane signed in as the owner. The probe passed:
p95 561–728 ms on the four no-work routes, zero `web-gateway`
`event_loop_stall` lines in the scanned window.

| Request | Duration | Note |
|---|---|---|
| `/auth/bootstrap` | 1,189 ms | six serialized Supabase and economy calls per app load |
| `/bridge/projects?limit=16&sort=created` | 1,148 · 1,718 · 1,932 ms | same query issued three times on one home-screen load |
| 16 × `/bridge/projects/{id}/cover` | 820–2,785 ms each | cached images, zero bytes transferred, still 1–3 s each |
| `POST …/select` | 5,639 ms | spawns the sidecar and hydrates the tree |
| `GET …/workspace` | aborted at 11,182 ms | aborted by the browser; see incident |

### Incident reproduced: workspace open ends on the signed-out landing page (A-1)

1. T+0 click "Open project" on Strangers in the Night; loader shows.
2. T+5.6 s `/select` 200; gateway logs `backend_spawned`, `backend_ready`,
   project WebSocket accepted.
3. T+9.6 s `/runtime/…/events` 200; the runtime logged a 1.4 s stall
   (`gil_held_by_thread`, `digest_text`).
4. T+11.2 s `/workspace` aborted (`net::ERR_ABORTED`); the
   `sb-*-auth-token` key is gone from localStorage; no `supabase.co` request
   was made; no console error, no toast, nothing posted to `/auth/telemetry`
   or `/api/client-errors`.
5. T+12 s the marketing landing page renders, URL still `?surface=studio`.
6. T+27 s and T+60 s the gateway spawns runtimes for
   `canary_0903_clean_cutover` and `login_recovery_browser_check`: another
   client was driving the owner account concurrently.

The only client path that clears the session without rewriting the URL is
the `onAuthStateChange` SIGNED_OUT handler (`App.tsx`). Sign-out calls
`supabaseClient.auth.signOut()` with the default scope, which in supabase-js
is **global**: every session of that user on every device is revoked. The
Playwright smoke and the live probes sign in and click Sign out. The gateway
runs uvicorn with `access_log=False` and has no request-log middleware, so
neither `/workspace` nor `/auth/bootstrap` appears in the logs; 432
`media_signed_url_db_pending` lines in three minutes mean `railway logs
--lines 3000` covers about six minutes.

> [!todo] Not proven
> Whether the session was revoked server-side, and whether
> `TEST_ACCOUNT_USER` is the owner account. Confirm from Supabase's auth
> audit log (logout at 04:48Z) and `.env.local`.

### Other live observations

| Id | Sev | Finding | Where |
|---|---|---|---|
| A-2 | P1 | Full access token appended as `?access_token=` to every cover and thumbnail URL (history, proxy and CDN logs, Referer) | `services/bridge.ts:74`, `services/api.ts:260`, `web/auth_middleware.py:133` |
| A-3 | P1 | `/auth/lookup?email=` is unauthenticated, returns `hasAccount` for any address, and pages the whole GoTrue user list 1,000 at a time on the event loop | `web/auth_middleware.py:202-258` |
| A-4 | P2 | `/docs`, `/openapi.json` (157 KB), `/metrics` and `/ready` (with `activeProjectId`) are public | `web/routes/gateway_health.py:156-192` |
| A-5 | P2 | Landing fetches `/api/demo/featured` and its manifest three times; home fetches the list three times | `FeaturedDemoPreview`, `HomeScreen.tsx` |
| — | ok | CSP, HSTS, X-Frame-Options DENY, nosniff, referrer and permissions policies on GET; mobile viewport clean | `web/security_headers.py` |

## Sign-in and database connectivity (S)

The web pod is one uvicorn process on one loop. The browser gets its
Supabase URL and anon key at runtime from `/auth/config`, so a stalled
gateway prevents constructing the Supabase client while Supabase is healthy
([[Gateway]] § Auth details). #621/#622/#624/#634 moved graph opens,
directory summaries, volume stats and large JSON decodes off the loop. What
remains:

| Id | Sev | Finding | Where |
|---|---|---|---|
| S-1 | P0 | Global-scope sign-out plus the silent landing fallback | `App.tsx:914, 1288`, `e2e/smoke.spec.ts:80-88` |
| S-2 | P1 | Hydrate and mirror do sync disk I/O, SHA-256 of multi-MB files, JSON merges and a `time.sleep(0.05)` lock poll on the gateway loop, reached from `/select`, the list and workspace open | `persistence/assets/core.py:1511-1829, 2433-2575`, `core/file_lock.py:67`, `media/mirror.py:790` |
| S-3 | P1 | Media-tools routes open the Story Atom graph and `rglob` on the loop per frame panel load (rule 7 of `AGENTS.md`) | `web/routes/media_tools.py:363, 405, 422, 469, 742` |
| S-4 | P1 | Nothing alerts on a stall: watchdog only logs, `/metrics` has no stall counter, the probe is not in CI | `core/loop_watchdog.py:171`, `.github/workflows/ci.yml` |
| S-5 | P1 | `/auth/config` failure renders a form whose Continue silently does nothing; no telemetry | `App.tsx:978-981, 1112-1123, 1325`, `LandingPage.tsx:451` |
| S-6 | P1 | A 5xx from `/auth/bootstrap` routes a validly signed-in user to the landing page | `App.tsx:1168-1185`, `gateway_auth.py:262-330` |
| S-7 | P2 | `/ready` probes PostgREST only; a rotated anon key passes startup and stays 200 | `web/routes/gateway_health.py:80-106` |
| S-8 | P2 | Token validation worst case ~30 s vs 12 s browser abort; no token cache ([[WP-6 Edge - Auth, CDN, CSS]] Part A) | `web/auth_middleware.py:158-199` |
| S-9 | P2 | Startup awaits an unbounded Storage bucket check inside the 30 s health window; the gateway REST helper decodes any size on the loop | `web/gateway_app.py:517, 2469, 2509` |

Env vars that gate sign-in: `SUPABASE_URL` (wrong value: `/ready` 503, CSP
loses the origin), `SUPABASE_ANON_KEY` (wrong value is **silent**: `/ready`
200, every sign-in fails), `SUPABASE_SERVICE_ROLE_KEY` (`/ready` 503,
bootstrap 502), `MORPHEUSWIRE_ALLOW_UNCONFIGURED_SUPABASE` (must be rejected
when any `RAILWAY_*` marker is present), `MORPHEUSWIRE_LOOP_WATCHDOG=0`
(removes the probe's stall evidence). See [[Environment Variables]].

Regression guard (WP-12 G): an AST lint rule forbidding unwrapped blocking
calls inside `async def` under web/, persistence/, media/, core/; a loop-lag
test over the real app with a 0.2 s watchdog; contract tests for `/ready`,
startup with Storage hung, single-call `/auth/lookup`; front-end tests for
config failure and 5xx bootstrap; the probe as a required post-deploy job.

## Pricing and cost tracking (M)

`core/financials.py` declares itself the source of truth, but at runtime
`FALLBACK_PRICING` in `core/usage_tracking.py` is the authority, the
`morpheuswire_model_pricing` table is read only by a trigger and the admin
console, and Story Atom carries its own table. See
[[Financial Reconciliation]] § Cost truth precedence.

| Id | Sev | Finding | Where |
|---|---|---|---|
| M-1 | P0 | Default text model is `grok-latest`, priced as grok-4.3 ($1.25/$2.50); xAI aliases `-latest` to grok-4.6 ($2.00/$0.50/$6.00). Every default call and assistant turn is estimated at 62% of input and 42% of output cost | `task_routes.py:57`, `xai_client.py:556`, `morpheus_agent.py:25`, `usage_tracking.py:146` |
| M-2 | P0 | Story Atom OpenAI calls (`gpt-5.6-sol`) recorded at $0 with "no rate table"; Morpheus treats 0.0 as priced, so the unpriced warning never fires | `vendors/story_atom/…/calculator.py:270-292`, `pipeline/storyatom/observability.py:735`, `usage_tracking.py:852`, `cost_router.py` |
| M-3 | P0 | Story Atom prices every Grok call at the env-configured model's rate; its grok-4.6 chrono fallback bills at 4.3 | `vendors/story_atom/…/calculator.py:420-427`, `pricing.py:71-74, 214` |
| M-4 | P0 | Assistant LLM usage recorded with null usage job; no settlement path selects those rows; the agreement form quotes credits never debited | `web/sidecar_chat_runtime.py`, `economy_settlement.py:403-419`, `agreement_form.py:20-33` |
| M-5 | P1 | Video reference-image charge ($0.01/image, up to seven) defined, never recorded | `pipeline/handlers/base.py:195-218`, `video_clip.py:1092` |
| M-6 | P1 | DB rate card disagrees with code (lite 0.039 vs 0.034; grok-4.5 cached 0.50 vs 0.30) and lacks seedance-2.5, nano-banana-pro-4k, grok-4.6, gpt-5.6-sol | migrations `20260725210000`, `20260711200000:142`, `usage_tracking.py:148, 204` |
| M-7 | P1 | Tier seeds ($24.99/$44.99/$69.99, trial 5, markups 0.50/0.35/0.25) differ from `financials.py` ($29/$59/$99, trial 75, 1.63/1.50/1.44); the API serves the DB rows | migration `20260703000000:347-351`, `core/financials.py:65-76`, `web/economy_api.py:68` |
| M-8 | P1 | Transcription over-billed ~6× ($0.0062 vs ~$0.001 per call) on every dialogue clip | `usage_tracking.py:233` |
| M-9 | P1 | Invoice reconciliation has one commit (2026-07-30) and no schedule; `invoice_reconciled_cost_usd` is always null | `scripts/reconcile_provider_billing.py`, `core/provider_billing.py` |
| M-10 | P2 | Page re-render quotes use nano-banana-pro ($0.15) while the route runs gpt-image-2 ($0.25); Seedance 2.5 has no resolution multiplier; 23 dead rate-card rows | `pipeline/media/estimate.py:29`, `handlers/base.py:182-189` |

Models actually invoked, repo price vs current list: grok-latest→4.6 under
40–60%; grok-4.3, deepseek-v4-flash, grok-imagine-image-pro,
grok-imagine-video(-1.5) at 480p match; grok-4.6 and gpt-5.6-sol unpriced;
nano-banana-2 / -pro unverified on Replicate (Google list $0.067 / $0.134
vs repo $0.039 / $0.15); whisper 6× over. Front end: tier prices, packs and
$/credit come from the API; four prose literals ("65% PAYG to 59% Pro",
"$9.99 minimum" twice, charge-rate defaults) will drift; the 75-credit trial
is shown nowhere.

## Silent errors and data loss (D)

Scan: 982 broad `except Exception`, 155 `except: pass`, 232 excepts
returning a default, 64 `contextlib.suppress`, 51 `create_task` with 9
done-callbacks, 43 JSON writes of which 9 are atomic. These lose money,
durable state or user work.

| Id | Sev | Finding | Where |
|---|---|---|---|
| D-1 | P0 | **Verified.** `persistence/runtime.py` fire-and-forget helpers use `_bg_threading`, `_background_loop`, `_shutting_down`, `_inflight_lock`, deleted by cb8b7452; every call raises `NameError`, every caller swallows it; graph/checkpoint/manifest sync from async contexts never runs; tests stub it | `persistence/runtime.py:342-425`, `web/workspace_graph.py:496`, `production_state.py:165` |
| D-2 | P0 | **Verified.** Account delete/export target fourteen `screenwire_*` tables renamed by `20260527110000`; 404s appended to `warnings`, auth user deleted anyway, `ok: true`; tests assert the stale names | `web/routes/gateway_privacy.py:71-115, 570-605` |
| D-3 | P0 | 2 s heartbeat replaces the payload wholesale; one failed read of the existing payload skips the preserve pass and strips `economy_hold_id`, `circuit_breaker`, attempt and retry counts, spend bindings | `persistence/pipeline_jobs.py:535-547, 772-784` |
| D-4 | P0 | Gate approval written locally first; durable write failure logged at WARNING; paid job spawned anyway | `web/sidecar_approval_gates.py:166-178`, `sidecar_app.py:3884-3886` |
| D-5 | P0 | **Verified.** `cancel_subscription` upserts without NOT NULL columns → always 23502; renewals keep charging | `persistence/economy.py:709-718` |
| D-6 | P0 | `create_team` upserts on the global unique `slug`: cross-tenant team hijack | `persistence/teams.py:78-94` |
| D-7 | P0 | Sidecar SIGTERM handler `sys.exit(0)` bypasses lifespan; in-flight rows stay `running`, exit code says clean | `web/sidecar_app.py:991-997` |
| D-8 | P0 | Legacy branch of `transition_pipeline_job_if_owned` is an unconditional overwrite returning True | `persistence/pipeline_jobs.py:847-867` |
| D-9 | P1 | Project delete returns 202; cascade is fire-and-forget with no durable marker; storage purge counts partial success | `gateway_bridge_projects.py:2388-2425, 2565-2660` |
| D-10 | P1 | Terminal job-state sync from the sidecar is fire-and-forget with no retry | `web/sidecar_job_sync.py:79-89` |
| D-11 | P1 | Outbox publisher head-of-line blocks on one poison row forever | `persistence/outbox_publisher.py:15-53` |
| D-12 | P1 | `ensure_project` upserts status/name from the pod's local manifest; production-state hydrate merge never converges byte-wise | `persistence/projects.py:30-82`, `assets/core.py:298, 2553-2588` |
| D-13 | P1 | Fail-open reads with no log: `team_id_for_project`, owner fallback cached 300 s, report upserts, `open_story_atom_graph(...).ready`, consent status | `teams.py:187`, `pipeline_jobs.py:991`, `pipeline_reports.py:85`, `routes/workers.py:397`, `gateway_privacy.py:404` |
| D-14 | P1 | Cache invalidation only in the gateway raw REST writer; grant revokes and project PATCHes serve stale rows for the TTL | `persistence/supabase_cache.py:81` |
| D-15 | P1 | Worker: traceparent import names a nonexistent function; heartbeat upsert failure not counted as a Supabase failure; stderr excerpt omitted for soft causes; `cause=unknown` reachable | `workers/supabase_pipeline_worker.py:6412, 8864, 11603` |

### Money safety in the worker and pipeline ([[Media Layer]] § Money safety)

| Id | Sev | Finding | Where |
|---|---|---|---|
| D-16 | P0 | Package executor releases the hold and pops the stamp on any post-provider failure including `CancelledError`; the healer re-renders. The reference and restyle workflows track `provider_completed`; this path does not | `pipeline/storyatom/packages/execute.py:2525-2560` |
| D-17 | P0 | Overflow-window transport failure raises after the primary clip was written and its cost row recorded | `execute.py:2302-2305` |
| D-18 | P0 | Handlers download the paid artifact unguarded after the cost row; a 403/404 marks the item failed with no provider URL kept | `handlers/video_clip.py:1108`, `cast_image.py:305`, `frame.py:571`, `location_grid.py:2498` |
| D-19 | P0 | Canonical artifact copy is a plain `write_bytes`; billing treats any non-empty file as durable | `execute.py:1035, 2329`, `pipeline/media/billing.py:83-87, 527-541` |
| D-20 | P0 | Read timeout on the Replicate `Prefer: wait` create or xAI video submit is not retried, cancelled or recorded | `handlers/base.py:865-870, 1362-1391`, `video_clip.py:515-530` |
| D-21 | P0 | Worker: a Stop noticed by the cancel watcher is cut off mid-settlement; `suppress(Exception)` misses `CancelledError`; the wedged-cancel sweeper finalizes without settling; hold settlement after success/failure is fire-and-forget | `workers/supabase_pipeline_worker.py:1349-1390, 9382-9399, 10290-10312, 11264-11278, 11351-11354` |
| D-22 | P0 | Worker: blocking `subprocess.run(timeout=300)` on the loop freezes every slot's heartbeat; the claim RPC reclaims after 5 min | `workers/supabase_pipeline_worker.py:10210-10218` |
| D-23 | P0 | Assistant add-frame deletes the paid render on splice failure; transition clips keep the paid prediction nowhere durable; agent-run rows store raw exception text unredacted | `agent/skills/media_tools/add_frame.py:287-292`, `transition_clips.py:299-314`, `observability/agent_telemetry.py:227-230` |
| D-24 | P1 | Two failure classes only; `needs_input` does not exist (402/401/safety filed retryable); Story Atom exit 2/75 unclassed; exit 124 and status 241 fall to `unknown` ([[Reliability Contract]] rules 3–4) | `execute.py:175-186`, `storyatom/adapter.py:1007`, worker `6287, 6405, 10324` |
| D-25 | P1 | Settlement bills the reserved ceiling when usage rows lag (rows are fire-and-forget), then `already_settled` forever; extensions can settle above the ceiling | `pipeline/media/billing.py:339-358`, `handlers/xai_image.py:386-394`, `core/cost_tracking.py:89-108` |
| D-26 | P1 | Voucher revision check skipped when the revision lookup is swallowed; resolver cache keyed on a directory mtime that never changes | `ensemble/spend.py:733, 1283`, `execute.py:1157-1167` |
| D-27 | P1 | Admin audit trail has zero callers; ledger and member totals read as $0 on read failure; health score defaults failed sources to healthy | `observability/audit_log.py:32, 106`, `admin_console/ledger.py:86-92`, `admin_console_api.py:2607-2658` |
| D-28 | P1 | Media-tools render routes hold the request up to 15 min and return 200 before the revision row; mass-edit job row stays `running` on redeploy | `web/routes/media_tools.py:1024-1030, 1470, 1592`, `mass_edit/runner.py:77-86` |

## Latency (L)

`story_atom_graph_read_scope()` is per call; nothing caches a decoded graph
across requests. Each open reads SQLite, parses ~2 MB graph JSON and ~3 MB
production state, globs two directories. `to_thread` moves that off the loop
but not off the GIL (`gil_held_by_thread`).

| Id | Sev | Finding | Where |
|---|---|---|---|
| L-1 | P0 | Workspace read builds the snapshot in one cached scope, then opens the graph two to four more times uncached and serialized (checkpoint overlay, recovery targets twice, worker revisions); polled every 5/15/30 s | `gateway_bridge_projects.py:2072-2161`, `workspace_progress_storyatom.py:82` |
| L-2 | P0 | Each directory card opens the graph three times; summary cache TTL 20 s equals the home poll, so every poll is a cold rebuild | `gateway_bridge_projects.py:753, 862-869, 1188`, `gateway_project_summary.py:293-425` |
| L-3 | P0 | Every authenticated request pays a GoTrue round trip; no token cache | `web/auth_middleware.py:139-198` |
| L-4 | P1 | Every workspace open pays a cold sidecar (WS opens right after the GET); up to eight sidecars run 2 s / 5 s feeds on the pod; 124 runtime vs 17 gateway stalls on 2026-09-04 ([[Sidecar Retirement]]) | `web/ws.py:104`, `gateway_app.py:1529-1596`, `project_ws.py:33-37` |
| L-5 | P1 | Admin console: new httpx client per query; cost overview walks every project tree and opens every graph on the loop | `admin_console/postgrest.py:73-164`, `admin_console_mechanics.py:389-452` |
| L-6 | P1 | Workspace poll fetches all owner rows to find one (PostgREST caps at 1,000); serial PATCHes in the card loop; persistence read timeout 120 s > 75 s client budget | `gateway_bridge_projects.py:1685-1701, 2078`, `persistence/client.py:179-185` |
| L-7 | P1 | Economy sums usage rows with no limit: runs with >1,000 rows silently under-billed | `core/economy.py:869, 890, 916, 1183` |
| L-8 | P2 | Two `BaseHTTPMiddleware` layers; `load_production_state` writes on a read path; percentile sorts the window per `/metrics`; pipeline-events trigger runs `OFFSET 2000` delete per row | `gateway_metrics.py:86, 265`, `production_state.py:151`, migration `20260418060000:48-70` |

Index gaps: `morpheuswire_project_assets (project_id, logical_path)`;
`morpheuswire_pipeline_jobs (status, created_at)` and `(status, updated_at)`;
partial `morpheuswire_outbox_events (created_at) WHERE published_at IS NULL`;
`worker_health_signals (service_name, updated_at desc)`;
`morpheuswire_usage_jobs (project_id, run_id, created_at)`; partial
`morpheuswire_payment_orders (updated_at) WHERE status IN (pending, processing)`.

## Observability (O)

| Failure mode | Detected by | Notified |
|---|---|---|
| Sign-in fails for everyone | nothing; `/ready` stays 200 on a bad anon key | no |
| Gateway loop stall | watchdog WARNING; not on `/metrics`; probe only by hand | no |
| Worker wedged / Supabase unreachable | breaker opens in a table the worker cannot write; `/ready` checks env presence | no |
| Job quarantined | job row, one ERROR, one event | operator must look |
| Credits charged, no output | no detector | no |
| Provider spend spike | anomaly scan only on admin tab load, baseline is the same minute | no |
| Supabase errors spike | every admin fetch fails open to empty: "0 errors, healthy" | no |
| Stalled project | 5-min sweep → webhook if configured; always `failure_cause=unknown` | webhook |
| Client crash | `/api/client-errors`: unauthenticated, unthrottled, no user id, no build sha, no sourcemaps, retention is a SQL comment | admin tab |

| Id | Sev | Gap |
|---|---|---|
| O-1 | P0 | No request log (uvicorn `access_log=False`, no middleware) |
| O-2 | P1 | `media_signed_url_db_pending` at INFO floods the buffer |
| O-3 | P1 | `core.alerts` never called from the worker |
| O-4 | P1 | Correlation loop open at both ends: no client trace header, `correlation_id` parsed but never shown; subprocess never binds the cid |
| O-5 | P1 | Metrics are process-local gauges; Prometheus `rate()` wrong; health score and diagnostics disagree |
| O-6 | P1 | Live Playwright smoke has zero CI coverage (`PLAYWRIGHT_BASE_URL` never set) |
| O-7 | P2 | Dead: `otel_setup` exporter, `gate_reminders` sweep, `infra_cost_tracker` on the worker, third `reportClientError` |

## Studio front end (F)

Typecheck, lint (one warning) and 453 tests pass; production build clean.

| Id | Sev | Finding | Where |
|---|---|---|---|
| F-1 | P0 | ~403 KB gzip before sign-in paints: recharts, Stripe, sonner in the shared vendor chunk; 590 KB `App.css` render-blocking for every route ([[WP-6 Edge - Auth, CDN, CSS]] Part C) | `vite.config.ts:136-147`, `App.css` |
| F-2 | P0 | Workspace polling re-normalizes the full snapshot and re-resolves every signed URL per poll, then precaches every thumbnail | `ProjectWorkspace.tsx:27-28, 669-770`, `api.ts:590-700, 1527-1585` |
| F-3 | P1 | Only the auth wrapper has a timeout | `api.ts:903`, `bridge.ts:84`, `economyApi.ts:68` |
| F-4 | P1 | Pollers never back off; four ignore tab visibility; bundle check every 60 s per tab | `CreditsBadge.tsx:43`, `TimelineToolbar.tsx:17`, `index.html:217` |
| F-5 | P1 | Refresh failure after 401 keeps polling with a dead token | `api.ts:987-999`, `bridge.ts:111-145` |
| F-6 | P1 | Forty catch blocks log and drop user-initiated actions | `HomeScreen.tsx:316, 368, 635`, `DetailPanel.tsx:1013`, `TimelineBar.tsx:1712, 1823` |
| F-7 | P1 | `VITE_API_URL` read at runtime in three places; `?package-smoke=1` mounts the smoke studio for anyone | `api.ts:43`, `errorToast.ts:36`, `main.tsx:51` |
| F-8 | P2 | Six font families, 39 unlazy images, no virtualization, 75 console calls, duplicate animate packages | `index.html:23-27`, `TimelineBar.tsx` |

## Cleanup (C)

Recorded in [[Deletion Ledger]] § "Audit 2026-09-04" with the full lists.
Tier 1 (safe delete): six modules with no importer (1,513 lines), fifteen
imported only by their tests (5,384 lines, 14 test files), three Studio
components plus ten shadcn leftovers (2,260 lines, nine deps),
`requirements.txt` entries `aiofiles`, `cairosvg`, `reportlab`, `xai-sdk`
(missing: `playwright`, `matplotlib`, `json_repair`), stale
`CONTRIBUTING.md`. Tier 2 (consolidate): 204 delegation shims, three phase
vocabularies, 27 `_utc_now`, 23 JSON readers, 6 atomic writers, 8 env
parsers, six pricing tables, three economy models, four Supabase clients.
Tier 3 (decision): the legacy narrative-graph writer in
`persistence/assets/core.py:1966-1975, 2188-2196` (rule 1 of `AGENTS.md`
forbids it), `pipeline/ensemble/` and `phase6_*` under retired names, the
shadow workflow ledger, `pipeline/contracts/`, ten Dockerfile ENV lines and
four CI lines for retired lanes, 21.7 MB of fixtures, tracked editor state.
Env vars: 152 read but undocumented, several set but unread,
`MORPHEUSWIRE_SERVICE_ROLE` defaults to `web` in four modules and `worker`
in the sidecar.

## What was verified and what was not

Verified: deployed commit and pin; probe; browser timings, the incident,
localStorage, console, network, mobile, headers; Railway logs; code for
D-1, D-2, D-5 read directly; front-end typecheck, lint, tests, build.
Not verified: server-side revocation of the owner session; smoke account
identity; Replicate list prices; live rate-card and tier table values;
`vendors/story_atom` beyond pricing and the chrono fallback.

The published report with the same content and the action plan:
Morpheus Wire Production Audit (Claude artifact, 2026-09-04).

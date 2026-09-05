---
aliases: [deploy, release, railway deploy]
tags: [type/runbook, area/ops, project/morpheus-wire]
updated: 2026-09-04
---
# Deploy

## Before merging

1. CI green on the PR: `backend` (pytest on Python 3.12, frozen package smoke,
   pip-audit), `frontend` (eslint, tsc, vitest, vite build), `e2e` (smoke +
   package walkthrough). Compare failing test *sets* against `main`, never counts.
2. Any new migration in `supabase/migrations/` reviewed for idempotency and
   RLS; note which code depends on it.
3. If the Story Atom pin moved: [[Vendor Pin Bump]] checklist complete.
4. Front-end change is behavioural only ([[ADR-005 Studio design is frozen]]).

## Release order

1. **Apply migrations first**, from a checkout of the commit being deployed:
   ```bash
   supabase db push
   ```
   Migrations are additive. Never edit a shipped one; add a new file.
2. **Merge to `main`.** Railway builds `web` and `worker` from the same sha.
   The image restores Story Atom from the pin and fails the build on a
   compile error or pin mismatch.
3. **Watch the worker boot**: `worker_main_spawn` in its logs within 30 s, then
   a fresh row in `worker_health_signals` with the new `version`.
4. **Check the web**: `GET /ready` 200, `GET /version` shows the sha and
   `storyAtomPinMatches: true`.
5. **Queued jobs from the previous deploy** are claimed by the new worker once
   no worker of the old revision has heartbeated for 3 minutes (claim RPC
   rescue); nothing is lost on a rolling deploy.

## Required variables (both services)

`SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `SUPABASE_ANON_KEY`,
`MORPHEUSWIRE_INTERNAL_SHARED_SECRET` (identical on both),
`REPLICATE_API_TOKEN`, `XAI_API_KEY`, `OPENAI_API`, `MORPHEUSWIRE_ECONOMY_ENABLED=true`,
`MORPHEUSWIRE_LOG_JSON=1`, `MORPHEUSWIRE_LOG_LEVEL=INFO`, `GITHUB_TOKEN`
(build time). Web only: `SUPER_ADMIN_EMAILS`, `MORPHEUSWIRE_ALLOWED_ORIGINS`,
`MORPHEUSWIRE_ALERTS_WEBHOOK_URL`, Stripe keys. Worker only:
`MORPHEUSWIRE_SERVICE_ROLE=worker`, `PORT=8080`. Web, optional (WP-12 Part J):
`MORPHEUSWIRE_METRICS_TOKEN` (when set, `/metrics` needs `Authorization: Bearer`),
`MORPHEUSWIRE_EXPOSE_API_DOCS=1` (serves `/docs` and `/openapi.json`; off by default),
`MORPHEUSWIRE_AUTH_LOOKUP_RATE_LIMIT` (per-address `/auth/lookup` calls per minute, default 30). Full reference:
[[Environment Variables]]. `STORY_ATOM_REF` must **not** be set on Railway.

## Migrations

From the repo root on a machine where the CLI is linked (`supabase/.temp/`
present):

```
supabase migration list --linked      # blank REMOTE column = not applied
supabase db push --linked --dry-run   # shows exactly what would run
supabase db push --linked
```

Migrations are forward-only. `db push` runs every unapplied file in
`supabase/migrations/` in timestamp order and stops at the first error;
a `NOTICE` (as when `pg_cron` was absent on 2026-09-04) does not stop it, so
read the output. Product email needs `RESEND_API_KEY` on both Railway
services (`core/email_notifications.py` no-ops without it) and, for auth
mail through Resend, `supabase config push` with the same key in the shell
(`[auth.email.smtp]` in `supabase/config.toml`) or the `send-email` hook
from `supabase/AUTH_EMAIL_ROLLOUT.md`. Every email family renders through
the branded shell in `core/email_shell.py` (icon PNG served from the Studio
at `/email/logo-icon.png`, plain-text twin always sent); the auth templates
under `supabase/templates/` are generated from it with
`python scripts/generate_auth_email_templates.py` and must not be edited by hand.
Gate-ready mail: the worker stamps `morpheuswire_projects.gate_waiting_since`
when a job lands, sends the review email, and every
`MORPHEUSWIRE_GATE_REMINDER_SWEEP_SECONDS` (default 1800) re-nudges projects
that have waited five days (`core/gate_reminders.py`); approving the gate or
starting a job clears the stamps.

## Rollback

Application: redeploy the previous Railway deployment for both services
together (a revision split strands queued jobs). Schema: forward-only; disable
the new code path by configuration and ship a corrective migration. Never run a
destructive global cleanup as a rollback.

## Post-deploy probe (required, before anything else is called done)

Run from the repo root once both services show `SUCCESS`:

```
python scripts/post_deploy_probe.py
```

It fails closed on any of three facts, and writes `output/post_deploy_probe.json`:

1. **Gateway latency** — `/ready`, `/version`, `/auth/config`, `/auth/lookup`
   sampled five times each; p95 must be under 1500 ms and every answer 200.
   These routes do no work, so slowness here is a blocked or starved event
   loop, which Studio shows as "We couldn't reach the sign-in service" or a
   workspace that times out after 75 s.
2. **Event-loop stalls** — `railway logs --service web` scanned for
   `event_loop_stall`, grouped by service and diagnosis, top blocking frames
   printed. Zero `web-gateway` stalls allowed; `runtime` (sidecar) stalls are
   reported and must be explained in the deploy note.
3. **Live sign-in and workspace open** — the repo's Playwright smoke
   (`apps/morpheus-studio/e2e/smoke.spec.ts`, live-stack tests) against the
   deployed URL with the test account from `.env.local`
   (`TEST_ACCOUNT_USER` / `TEST_ACCOUNT_PASSWORD`, passed to the browser
   process through its environment, never printed). Signs in, lists projects,
   opens the first workspace inside the Studio's own 75 s budget, finds the
   agent panel, signs out.

   Set `TEST_WORKSPACE_PROJECT_ID` to a known existing workspace when the test
   account also owns incomplete onboarding projects. The smoke selects that
   project from the real directory and fails if it is unavailable. A skipped
   workspace check does not count as a passing deployment probe; all three
   required live checks must execute and pass.

> [!danger] The test account must not be the owner account
> The Studio's Sign out calls `supabaseClient.auth.signOut()` with the
> default **global** scope, which revokes every session of that user on
> every device. A smoke or probe run that signs in as the owner and signs
> out logs the owner out of every open tab; on 2026-09-04 a workspace open
> ended on the marketing page this way ([[2026-09-04 Production Audit]]
> A-1). Use a dedicated `TEST_ACCOUNT_USER`; [[WP-12 Production Readiness]]
> Part A moves sign-out to the local scope.

Why this exists: on 2026-09-02 and again on 2026-09-04 both Railway services
were `SUCCESS`, `/ready` was 200, and the site was unusable — sign-in
"failed to fetch", workspace open timed out — because request paths opened
Story Atom graphs on or beside the gateway loop. The probe turns that into a
red exit code instead of a user report. See [[Incident Playbook]].

## Canary after deploy

Create a labelled test project (short film, small frame budget) as a staff
account, run outline → references → script → frames → video → export, and
confirm: every job attempt 1, zero `error` rows, ledger debits equal credits,
export downloadable. The 2026-09-01 proof took 31 minutes and 191 credits.

## Driving the live Studio after a deploy

`apps/morpheus-studio/e2e/live/driver.mjs` holds a persistent Chromium profile
signed in with the same `TEST_ACCOUNT_USER` / `TEST_USER_PASSWORD` the smoke
uses (read from the environment; the probe's `check_smoke` shows the handoff
from `.env.local`). It never prints credentials. From `apps/morpheus-studio`:

```bash
node e2e/live/driver.mjs login                       # sign in once, keep the profile
node e2e/live/driver.mjs shot out.png "/?surface=studio&project=<id>"
node e2e/live/driver.mjs task ./some-task.mjs        # default export: async ({page, expect, helpers}) => result
```

`helpers.openProject(page, id)` waits for the workspace shell the way the
smoke does; a task returns JSON on stdout. Use it to retry a failed stage,
approve a gate, or create a project through the real wizard when proving a
fix on production, instead of hand-editing job rows.

## Pre-commit and lint

`.pre-commit-config.yaml` runs `scripts/morpheus_lint.py` (no silent
exception swallowing in worker paths) and flake8. The rules it enforces are the
ones in [[Reliability Contract]].

Related: [[Topology and Deployment]] · [[Incident Playbook]]

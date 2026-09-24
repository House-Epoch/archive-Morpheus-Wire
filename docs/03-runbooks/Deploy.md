---
aliases: [deploy, release, railway deploy]
tags: [type/runbook, area/ops, project/morpheus-wire]
updated: 2026-09-10
---
# Deploy

## Release status (2026-09-10)

Architecture is canary-ready. **Public release is a NO-GO** until this runbook
is true of the SHA on Railway, not merely of a local tree.

Required promotion path:

```
PR → CI green (all four jobs) → vendor pin check → merge to main
  → Railway deploy of that SHA → post-deploy probe green
  → canary (source → export + restart) → then consider public
```

Railway `SUCCESS` and `GET /ready` 200 prove the container started. They do
not prove Studio login, Story Atom read, worker revision match, or a
production operation. The post-deploy workflow must actually run
`scripts/post_deploy_probe.py`; a failure at "Require the probe secrets"
is not a probe.

> [!danger] Do not promote a SHA whose GitHub CI never executed backend tests
> `STORY_ATOM_READ_TOKEN` missing skips Story Atom checkout, pytest, pin
> verification, frozen-package checks, and pip-audit. That SHA must not
> become production.

### GitHub Actions secrets (repository, not Railway)

Set under GitHub → Settings → Secrets and variables → Actions. Without these,
CI and the probe fail *before* they test the product:

| Secret | Used by | Purpose |
|---|---|---|
| `STORY_ATOM_READ_TOKEN` | CI `backend` | PAT or fine-grained token with **read** on private `House-Epoch/story-atom`. Check out the pin SHA into `vendors/story_atom`. |
| `RAILWAY_TOKEN` | Post-deploy probe | Project token so the probe can read `railway logs --service web` for `event_loop_stall`. |
| `TEST_ACCOUNT_USER` | Post-deploy probe | Dedicated Studio account. **Never** the owner (global `signOut`). |
| `TEST_ACCOUNT_PASSWORD` | Post-deploy probe | That account's password. |

Optional repository **variable**: `LIVE_BASE_URL` (default `https://app.morpheuswire.io`).

### Required status checks (must be on)

`main` must require these GitHub check names before merge, with
**Do not allow bypassing the above settings** (enforce admins):

- `Backend (Python 3.12)`
- `Frontend (Node 22)`
- `E2E Smoke Tests (Playwright)`
- `Production budget SQL contracts`

Post-deploy is a **promotion** gate after merge, not a PR check: the live
probe job name is `Live probe against https://app.morpheuswire.io` (or the
`LIVE_BASE_URL` value). Do not treat Railway deploy success as the probe.

As of 2026-09-10, required-status-check enforcement was still off, which is
how `b7390196` reached production with a red backend job.

### Frame / Video Director version for the first public release

Current production prompt releases are Frame Director **1.1.x** and Video
Director **2.0.0**. Open PR #760 (`ms.directors/2.0.0`) changes Frame
creative authority. Before public release, either merge and pin that version
or close #760 and document 1.1.x as the supported release. Do not ship with
an open PR whose purpose is that the shipped Director has the wrong authority.

v1 **video** scope unless #692 / #708 land and are live-proven: owner-reviewed
clip production. Automatic audiovisual accept is post-release work.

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

If `migration list` shows the same SQL under two version stamps (CLI file vs
dashboard/MCP apply), mark the missing git versions `applied` with
`supabase migration repair --status applied --yes <version>…` and keep both
files in `supabase/migrations/`. Do not re-run the SQL. Then `db push` only
the next additive file.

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
3. **Live sign-in, workspace open and film executor** — the repo's Playwright smoke
   (`apps/morpheus-studio/e2e/smoke.spec.ts`, live-stack tests) against the
   deployed URL with the test account from `.env.local`
   (`TEST_ACCOUNT_USER` / `TEST_ACCOUNT_PASSWORD`, passed to the browser
   process through its environment, never printed). Signs in, lists projects,
   opens the first workspace inside the Studio's own 75 s budget, finds the
   agent panel, signs out. It also requests the film production bootstrap for
   an owned operator test project and requires `available=true`. A registry
   release containing video profiles excluded by the installed adapter or the
   480p product limit now fails the deployment gate before a user reaches
   script review.

   Set `TEST_WORKSPACE_PROJECT_ID` to a known existing workspace when the test
   account also owns incomplete onboarding projects. The smoke selects that
   project from the real directory and fails if it is unavailable. A skipped
   workspace check does not count as a passing deployment probe; all three
   required live checks must execute and pass.

   Set `TEST_EXECUTOR_PROJECT_ID` to a durable, owned film test project whose
   Studio workspace opens. `TEST_WORKSPACE_PROJECT_ID` is used if the executor
   ID is omitted. The probe fails when neither is configured.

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

A labelled staff project on the SHA that just passed the probe. One coherent
run, not a collage of old proofs:

SOURCE → Story Atom complete → `chr_` validation → coverage → FrameIntent →
Frame Director → image → observe → accept → next frame uses that accepted
frame → scene complete → ClipIntent → Video Director → video → AV observe →
accept → export → wallet settlement → worker restart → same durable state.

Pass only if: temporal grounding faults = 0, unfinished authoring = 0,
rejected takes never become continuity, duplicate paid calls = 0, wallet
discrepancy = 0, export artifact verified. Isolated component proofs (billing,
fencing, recovery) do not substitute.

Until that run exists, treat the SHA as internal canary only. The 2026-09-01
proof took 31 minutes and 191 credits and is historical, not this pipeline.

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

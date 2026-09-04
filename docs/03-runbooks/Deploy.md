---
aliases: [deploy, release, railway deploy]
tags: [type/runbook, area/ops, project/morpheus-wire]
updated: 2026-09-03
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
`MORPHEUSWIRE_SERVICE_ROLE=worker`, `PORT=8080`. Full reference:
[[Environment Variables]]. `STORY_ATOM_REF` must **not** be set on Railway.

## Rollback

Application: redeploy the previous Railway deployment for both services
together (a revision split strands queued jobs). Schema: forward-only; disable
the new code path by configuration and ship a corrective migration. Never run a
destructive global cleanup as a rollback.

## Canary after deploy

Create a labelled test project (short film, small frame budget) as a staff
account, run outline → references → script → frames → video → export, and
confirm: every job attempt 1, zero `error` rows, ledger debits equal credits,
export downloadable. The 2026-09-01 proof took 31 minutes and 191 credits.

## Pre-commit and lint

`.pre-commit-config.yaml` runs `scripts/morpheus_lint.py` (no silent
exception swallowing in worker paths) and flake8. The rules it enforces are the
ones in [[Reliability Contract]].

Related: [[Topology and Deployment]] · [[Incident Playbook]]

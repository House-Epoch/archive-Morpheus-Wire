---
aliases: [topology, deployment, railway services]
tags: [type/concept, area/ops, project/morpheus-wire]
updated: 2026-09-03
source: Dockerfile · railway.json · bin/start-service.sh · scripts/restore_story_atom.sh
---
# Topology and Deployment

One Docker image, two Railway services, one Supabase project. Nothing durable
lives on a pod.

```text
                     ┌──────────────────────────────────────────────┐
  browser ──HTTPS──▶ │  web  (MORPHEUSWIRE_SERVICE_ROLE=web, :8000) │
                     │  FastAPI gateway · serves SPA · signs URLs    │
                     │  enqueues jobs · reads Postgres + Storage     │
                     └───────────────┬──────────────────────────────┘
                                     │ Postgres (PostgREST) · Storage · Auth
                     ┌───────────────▼──────────────────────────────┐
                     │  Supabase  (the only durable state)          │
                     │  user_projects · morpheuswire_pipeline_jobs  │
                     │  morpheuswire_project_assets · wallets · …   │
                     │  buckets: project-assets · project-exports   │
                     └───────────────▲──────────────────────────────┘
                                     │ claim RPC · heartbeat · asset upsert
                     ┌───────────────┴──────────────────────────────┐
                     │  worker (MORPHEUSWIRE_SERVICE_ROLE=worker,   │
                     │  health :8080) claims jobs · runs Story Atom  │
                     │  subprocess · renders media · uploads assets  │
                     └──────────────────────────────────────────────┘
```

## Railway facts (verified 2026-09-03 via `railway status`)

| Item | Value |
|---|---|
| Project / environment | `morpheuse-wire` / `production` |
| Services | `web`, `worker` — 1 replica each, both built from `Dockerfile` on branch `main` |
| Health check | `GET /ready`, 30 s timeout, restart `ON_FAILURE` up to 25 times |
| Volumes | `web-volume` and `redis-volume-nfFe` exist but are **unattached**. `/data` is ephemeral container disk. Keep it that way. |
| Public origin | `https://app.morpheuswire.io` (also `web-production-8fa2c.up.railway.app`) |

## The image

`Dockerfile` is two stages:

1. `node:22-bookworm-slim` — `npm ci && npm run build:web` in `apps/morpheus-studio`. `RAILWAY_GIT_COMMIT_SHA` is forwarded so the footer shows the build.
2. `python:3.12-slim` — installs `ffmpeg curl git` fonts and `libcairo2`, `pip install -r requirements.txt`, copies the repo and the built `dist/`, then **restores Story Atom** with `scripts/restore_story_atom.sh` (Railway does not populate submodules; the script clones the sha in `vendors/STORY_ATOM_REF` using `GITHUB_TOKEN` and runs `compileall` with the image's own interpreter so a syntax-incompatible vendor fails the build, not every job).

Interpreter parity is a rule: worker, gateway, Story Atom subprocess and the
test suite all run CPython 3.12 (see [[Reliability Contract]] rule 7).

## Boot — `bin/start-service.sh`

```text
ROLE=web     → exec python -m web.gateway            (binds $PORT, default 8000)
ROLE=worker  → python -m uvicorn web.sidecar_app on 127.0.0.1:<loopback>
               python workers/supabase_pipeline_worker.py   (health on $PORT=8080)
```

Both roles refuse to start when the installed Story Atom stamp differs from
`vendors/STORY_ATOM_REF` (vendor pin preflight). The worker's co-located
sidecar exists only to serve the worker's own `/internal/*` generation calls;
under the redesign it becomes an in-process module — see [[Sidecar Retirement]].

> [!todo] The web role still spawns **per-project sidecar processes** for
> `/runtime/*` and `/api/projects/*` requests (chat, mutations, uploads). That
> is the single largest source of 502/503/504 "retry" responses and of
> pod-local state. Its removal is work package WP-3 in [[Execution Plan]].

## Scaling rules

- `web` is stateless once the sidecar is gone: scale horizontally freely.
- `worker` scales horizontally today: the claim RPC hands each job to exactly
  one worker and the heartbeat fences ownership. Concurrency per worker is one
  job. Two replicas double throughput without code changes.
- Nothing may depend on two requests landing on the same pod. Any cache on
  disk is a per-request convenience that must be rebuildable from Supabase.

## Deploy pipeline

Push to `main` → GitHub Actions ([[Deploy]] lists the jobs) → Railway builds
both services from the same commit. Story Atom pin bumps follow
[[Vendor Pin Bump]]. Rollback is "redeploy previous Railway deployment"; there
is no schema rollback, migrations are forward-only ([[Data Model]]).

Related: [[Gateway]] · [[Worker and Job Lifecycle]] · [[Environment Variables]]

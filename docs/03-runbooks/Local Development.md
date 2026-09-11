---
aliases: [local dev, dev harness, run locally, local parity]
tags: [type/runbook, area/dev, project/morpheus-wire]
updated: 2026-09-10
---
# Local Development

Local is the same application as production ([[ADR-011 One runtime architecture]]).
The launcher binds loopback, stamps `MORPHEUSWIRE_WORKER_ORIGIN=local-dev`, and
uses scratch dirs. Durable state is Supabase. Disk is cache.

Both launchers set `MORPHEUSWIRE_BUILD_REVISION` from the checkout's Git SHA
after reading dotenv configuration. The worker, gateway and sidecar must share
that revision: `dev` is not eligible for automatic production continuation.
The Windows launcher rejects an already-running worker or gateway with a
different revision. Restart the stack after changing commits; do not clear a
queue revision to work around a stale process.

```
localhost Studio → localhost gateway → real auth → Supabase → queue →
local worker (local-dev origin) → Story Atom pin → Directors → providers →
cloud artifacts → observe → accept
```

Do not treat Playwright against `:5173` without `PLAYWRIGHT_BASE_URL`, or
`MORPHEUSWIRE_ENABLE_PACKAGE_SMOKE`, as production-parity proof. Those are
fixtures. Operation proof is the live gateway + worker + cloud path.

## One-time setup

```bash
python -m venv .venv && . .venv/Scripts/activate      # Windows: .venv\Scripts\Activate.ps1
pip install -r requirements.txt -r requirements-dev.txt
git submodule update --init vendors/story_atom
cd apps/morpheus-studio && npm ci && cd ../..
cp .env.example .env.local
```

Fill `.env.local` with a **staging/test** Supabase project (same migrations and
RLS as production), plus `XAI_API_KEY` and `REPLICATE_API_TOKEN`. Python **3.12**.
Node 22.

> [!danger] Do not point ordinary local work at the live production Supabase
> The local gateway runs the same global maintenance as production. The local
> worker claims `local-dev` origin jobs with real providers and real billing.
> A laptop pointed at production can still mutate staging-shaped local jobs on
> that project and run sweeps. Use a dedicated project.

## Environment traps (all real incidents)

- **Log and projects dirs**: the image defaults `/data/...`. Locally export
  `MORPHEUSWIRE_LOG_DIR`, `MORPHEUSWIRE_PROJECTS_ROOT` and `TMPDIR` to writable
  paths before starting anything, or the first import dies with
  `PermissionError`. The launcher sets these under `~/.morpheuswire-local-data`.
- **Worker origin**: leave `MORPHEUSWIRE_WORKER_ORIGIN=local-dev`. That is what
  stops a laptop from claiming `railway-prod` jobs. Live 2026-09-02 two
  laptop workers joined the production lane because the default was hosted.
  Do not set origin to `railway-prod` on a laptop.
- **`.env.local` literals**: a `$VAR` left unexpanded makes every authenticated
  route 503 (`auth_backend_transient`).
- **Never run the built pipeline outside pytest**; conftest strips credentials
  so tests cannot write to the shared Supabase.
- **`VITE_API_URL`** is local only; production resolves the API from the origin.
  Studio must go through the gateway, not the sidecar.
- **`MORPHEUSWIRE_LOCAL_DEV`** is not a workflow switch. Do not set it. Do not
  set `MORPHEUSWIRE_LOCAL_DEV_AUTH` unless you are deliberately faking login on
  loopback (not the default).
- **`MORPHEUSWIRE_DENY_QUEUE_CLAIMS=1`** is an emergency stop, not a local mode.

## Start

```bash
bin/local-dev.sh        # or bin/local-dev.ps1 / bin/dev.bat on Windows
```

It starts the worker's sidecar, the worker, the gateway on `:3000` and the
studio on `:5173`. `curl http://localhost:3000/healthz` should return 200.
Generation, queue claims (for `local-dev` jobs), catch-up, and gateway
maintenance use the production paths.

Give each recovery instance a new `MORPHEUSWIRE_PROJECTS_ROOT` and temporary
directory. Never copy the prior instance's project scratch into the
replacement: reopen the browser project and prove its source/checkpoints
hydrate from Supabase.

## Tests

```bash
python -m pytest tests -q -p no:cacheprovider          # ~18 min full, 5.1k tests
cd apps/morpheus-studio && npm test                    # vitest (run from PowerShell on Windows)
cd apps/morpheus-studio && npx eslint . && npx tsc -b && npm run build
```

Windows: run vitest from PowerShell; Git Bash's `TMPDIR` is unwritable for it.
A worktree needs a `node_modules` junction from the main checkout.

Unit tests may mock providers and use temp dirs. Persistence/recovery tests
must still discard scratch and rehydrate from Supabase ([AGENTS.md](../../AGENTS.md) cloud
contract).

## Import health check

```bash
python -c "import web.gateway_app, web.sidecar_app, workers.supabase_pipeline_worker, pipeline.ensemble.worker_bridge, pipeline.media.cli, pipeline.storyatom.cli"
```

## Applying migrations without the CLI

Use the Supabase Management API with a personal access token, or the SQL
editor, pasting the migration file verbatim. Record the applied timestamp.

Related: [[Environment Variables]] · [[Deploy]] · [[Supabase Read-only Queries]] · [[ADR-011 One runtime architecture]]

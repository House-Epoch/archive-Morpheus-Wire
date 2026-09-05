---
aliases: [local dev, dev harness, run locally]
tags: [type/runbook, area/dev, project/morpheus-wire]
updated: 2026-09-03
---
# Local Development

The local harness mirrors production: a gateway, a worker (with its internal
generation server), and the Vite studio, all against Supabase. Local disk is
a cache, exactly as in production.

## One-time setup

```bash
python -m venv .venv && . .venv/Scripts/activate      # Windows: .venv\Scripts\Activate.ps1
pip install -r requirements.txt -r requirements-dev.txt
git submodule update --init vendors/story_atom
cd apps/morpheus-studio && npm ci && cd ../..
cp .env.example .env.local   # fill SUPABASE_*, XAI_API_KEY, REPLICATE_API_TOKEN
```

Python must be **3.12** (the image, CI and Story Atom agree). Node 22.

## Environment traps (all real incidents)

- **Log and projects dirs**: the image defaults `/data/...`. Locally export
  `MORPHEUSWIRE_LOG_DIR`, `MORPHEUSWIRE_PROJECTS_ROOT` and `TMPDIR` to writable
  paths before starting anything, or the first import dies with
  `PermissionError`.
- **Worker origin**: set `MORPHEUSWIRE_LOCAL_DEV=1` and
  `MORPHEUSWIRE_WORKER_ORIGIN=local-dev` on **every** local process; a local
  worker claims hosted jobs only with `MORPHEUSWIRE_LOCAL_ALLOW_QUEUE_CLAIMS=1`.
  Two laptop workers once executed fifteen of the last forty production jobs.
- **`.env.local` literals**: a `$VAR` left unexpanded makes every authenticated
  route 503 (`auth_backend_transient`).
- **Never run the built pipeline outside pytest**; conftest strips credentials
  so tests cannot write to the shared Supabase.
- **`VITE_API_URL`** is local only; production resolves the API from the origin.

## Start

For cloud storage/UI verification without paid work, keep
`MORPHEUSWIRE_LOCAL_DEV=1`, `MORPHEUSWIRE_LOCAL_ALLOW_QUEUE_CLAIMS=0` and
`MORPHEUSWIRE_LOCAL_ALLOW_GENERATION=0`. The gateway skips global bucket
provisioning, payment reconciliation, pruning, alert sweeps and outbox draining
in local mode. Existing cloud buckets and real Supabase authentication are still
required. Request-scoped project operations use the normal durable cloud path.
Generation submission returns `local_generation_disabled` before prelaunch,
spending or job creation; polling does not auto-dispatch work. Hosted behavior
is unchanged. Enable local generation only with a configured execution target
and authorized budget; this flag does not replace normal spend authorization.

Run only gateway + Studio for unpaid checks (gateway dynamically starts the
project runtime when a mutation needs it). Give each recovery instance a new
`MORPHEUSWIRE_PROJECTS_ROOT` and temporary directory. Never copy the prior
instance's project scratch into the replacement: reopen the browser project
and prove its source/checkpoints hydrate from Supabase. The Studio reloads saved
draft source from the concept API, including when no description was generated.

```bash
bin/local-dev.sh        # or bin/local-dev.ps1 / bin/dev.bat on Windows
```

It starts the worker's sidecar, the worker, the gateway on `:3000` and the
studio on `:5173`. `curl http://localhost:3000/healthz` should return 200.

## Tests

```bash
python -m pytest tests -q -p no:cacheprovider          # ~18 min full, 5.1k tests
cd apps/morpheus-studio && npm test                    # vitest (run from PowerShell on Windows)
cd apps/morpheus-studio && npx eslint . && npx tsc -b && npm run build
```

Windows: run vitest from PowerShell; Git Bash's `TMPDIR` is unwritable for it.
A worktree needs a `node_modules` junction from the main checkout.

## Import health check

```bash
python -c "import web.gateway_app, web.sidecar_app, workers.supabase_pipeline_worker, pipeline.ensemble.worker_bridge, pipeline.media.cli, pipeline.storyatom.cli"
```

## Applying migrations without the CLI

Use the Supabase Management API with a personal access token, or the SQL
editor, pasting the migration file verbatim. Record the applied timestamp.

Related: [[Environment Variables]] · [[Deploy]] · [[Supabase Read-only Queries]]

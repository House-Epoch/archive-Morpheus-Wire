# Morpheus Wire

Morpheus Wire is a Railway-deployed web studio and generation pipeline for
turning source material into frame imagery, video clips, and final MP4 exports.
The product surface is Supabase-backed and access-gated; the generation stack
runs through a Python sidecar, gateway, and worker split.

## Stack

- React + Vite studio in `apps/morpheus-studio/`
- FastAPI gateway exposed through `web.gateway` with the app in `web.gateway_app`
- FastAPI sidecar in `web.sidecar_app` for internal generation bridge routes
- Supabase Auth, Postgres, Storage, job queue rows, and signed asset delivery
- Python worker in `workers/supabase_pipeline_worker.py`
- Docker/Railway deploy target for separate web and worker services

## Documentation

- Team workflow: `CONTRIBUTING.md`
- Architecture entrypoint: `docs/Architectural_Report.md`
- Architecture workflow: `docs/Architecture/README.md`
- Agent onboarding: `docs/AGENT_READ_HERE_FIRST/README.md`
- Current work tracking: `docs/PROJECT_STATUS/ACTIVE_OBJECTS.md`
- Agent output contracts: `docs/Architecture/AGENT_OUTPUT_CONTRACTS.md`
- Historical documents: `docs/archive/`

After substantial code or architecture changes, refresh the architecture snapshot:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\Update-ArchitecturalReport.ps1
```

```bash
bash docs/Architecture/run_architecture_reports.sh
```

## Environment

Copy `.env.example` to `.env` and fill in the required values:

- `VITE_SUPABASE_URL`
- `VITE_SUPABASE_ANON_KEY`
- `SUPABASE_URL`
- `SUPABASE_ANON_KEY`
- `SUPABASE_SERVICE_ROLE_KEY`
- `TEST_ACCOUNT_USER` or `MORPHEUSWIRE_DEV_USER_EMAIL`
- `TEST_USER_PASSWORD` or `MORPHEUSWIRE_DEV_USER_PASSWORD`
- `SUPABASE_PROJECT_ASSET_BUCKET`
- `SUPER_ADMIN_EMAILS`
- `RESEND_API_KEY` when pushing Supabase SMTP config from `supabase/config.toml`

Recommended production values:

- `MORPHEUSWIRE_SERVICE_ROLE=web` on the web service
- `MORPHEUSWIRE_SERVICE_ROLE=worker` on the worker service
- `MORPHEUSWIRE_LOG_JSON=1`
- `MORPHEUSWIRE_LOG_LEVEL=INFO`
- `SUPABASE_SIGNED_URL_TTL_SECONDS=3600`
- `MORPHEUSWIRE_ECONOMY_ENABLED=true` + `MORPHEUSWIRE_ECONOMY_AUDIT_MODE=false` — credit charging (see docs/Architecture/CREDIT_ECONOMY.md)
- `STRIPE_SECRET_KEY`, `STRIPE_PUBLISHABLE_KEY`, and
  `STRIPE_WEBHOOK_SECRET` on the production web service when live purchases
  are enabled

## Local Deployment-Parity Harness

Local usage is supported as a deployment-parity harness, not as a separate
product runtime. Use it to exercise the same gateway, sidecar, queue, and worker
behavior that Railway runs.

Local harness scripts load the repo root `.env` and then `.env.local`.
`TEST_ACCOUNT_USER` / `TEST_USER_PASSWORD` are the canonical Supabase Auth test
account variables; when unset, they default from
`MORPHEUSWIRE_DEV_USER_EMAIL` / `MORPHEUSWIRE_DEV_USER_PASSWORD`.

```bash
cd apps/morpheus-studio
npm install
cd ../..

pip install -r requirements.txt
bin/local-dev.sh
```

On Windows, run the ordered launcher from the repository root:

```bat
bin\local-dev.bat
```

In VS Code, `Ctrl+Shift+B` runs the default **Morpheus Wire: Open local
studio** task. It starts the sidecar, gateway, and Studio, waits for each
service to become ready, and then opens the Studio in your browser. This safe
UI loop does not start a queue worker. Use the full-stack task when you also
need the worker; live queue claims remain opt-in. The Windows launcher uses
sidecar port `8002` by default so REP-Web can keep its standard port `8000`;
override it with `-SidecarPort` or `SW_PORT` when needed.

The full-stack shell/batch launcher starts the Supabase-backed sidecar, live
queue worker, gateway, and Studio in order. Existing listeners are reused, and
process logs are mirrored to the Central-Docs project log directory.

`bin/local-dev.sh` starts:

- studio Vite dev server: `http://127.0.0.1:5173`
- gateway: `http://127.0.0.1:3000`
- sidecar API: `http://127.0.0.1:8000`
- worker health: `http://127.0.0.1:8001`

The studio must point at the gateway (`VITE_API_URL=http://localhost:3000`) so
local requests hit Supabase-backed authenticated routes instead of the sidecar.

Other modes:

- `bin/local-dev.sh web` - sidecar only
- `bin/local-dev.sh worker` - worker only
- `bin/local-dev.sh gateway` - gateway only
- `bin/local-dev.sh studio` - studio Vite server only
- `bin\local-dev.bat -Mode ui -OpenBrowser` - Windows UI stack, readiness checks, and browser open
- `MORPHEUSWIRE_LOCAL_SKIP_STUDIO=1 bin/local-dev.sh` - Python-only harness

Local workers do not claim Supabase queue jobs by default. Set
`MORPHEUSWIRE_LOCAL_ALLOW_QUEUE_CLAIMS=1` only for intentional live queue-claim
testing.

## Supabase Setup

1. Create a Supabase project.
2. Enable email + password auth with email confirmations.
3. Configure SMTP or the send-email hook documented in
   `supabase/AUTH_EMAIL_ROLLOUT.md`.
4. Set the site URL to the Railway domain and add exact redirect URLs for
   `/auth/confirm` and `/update-password`.
5. Run the SQL in `supabase/schema.sql` and the pending migrations.
6. Create the `project-assets` storage bucket if a migration has not already
   done it.

## Railway Deploy

1. Create a `web` service from this repo with `MORPHEUSWIRE_SERVICE_ROLE=web`.
2. Create a `worker` service from this repo with
   `MORPHEUSWIRE_SERVICE_ROLE=worker` and `PORT=8080`.
3. Share Supabase and access-control variables across both services.
4. Point Supabase Auth redirects at the Railway web domain.
5. Run pending Supabase migrations before or during first deploy.

When debugging production incidents, temporarily raise
`MORPHEUSWIRE_LOG_LEVEL=DEBUG`, reproduce once, then inspect structured logs for
queue, Supabase, Replicate, xAI, worker, and local pipeline events.

## Access Model

- `super_admin`: can create or revoke admins, members, and trial users
- `admin`: can hold project, request, member, front-house, and trial permissions
- `beta_user`: gets one additional demo token with heavy rate limiting
- `basic`: has persistent directory access
- `premium`: has persistent directory access
- `trial`: access automatically expires after 24 hours

Users without an active grant see a locked directory screen and can submit an
access request to `info@houseepoch.com`.

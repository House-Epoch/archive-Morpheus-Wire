# Morpheuse Wire

Morpheuse Wire is a Railway-ready ScreenWire web host that uses Supabase for:

- whitelist-gated email and password auth
- global whitelist grants
- admin and super-admin privilege tiers
- 24-hour trial access
- project metadata and cover assets
- locked-state contact requests

## Stack

- React + Vite frontend
- Express API for privileged access decisions
- Supabase Auth, Postgres, and Storage
- Supabase-backed job queue and rate limiting
- Docker deploy target for Railway web and worker services

## Environment

Copy `.env.example` to `.env` and fill in the values.

Required values:

- `VITE_SUPABASE_URL`
- `VITE_SUPABASE_ANON_KEY`
- `SUPABASE_URL`
- `SUPABASE_SERVICE_ROLE_KEY`
- `SUPABASE_PROJECT_ASSET_BUCKET`
- `SUPER_ADMIN_EMAILS`
- `RESEND_API_KEY` when pushing Supabase SMTP config from `supabase/config.toml`

Recommended production values:

- `SCREENWIRE_SERVICE_ROLE=web` on the web service
- `SCREENWIRE_SERVICE_ROLE=worker` on the worker service
- `ENABLE_INLINE_WORKER=false` when you run a dedicated worker
- `SCREENWIRE_EXECUTION_MODE=queue` on web and worker services so the web service enqueues pipeline jobs instead of running long subprocesses inline. `bin/start-service.sh` defaults to this, but setting it explicitly in Railway makes the deployment contract visible.
- `SCREENWIRE_LOG_JSON=1` so Railway captures structured logs
- `SCREENWIRE_LOG_LEVEL=INFO` normally, then raise to `DEBUG` while investigating Replicate, queue, or storage failures
- `SUPABASE_ASSET_PUBLIC_URLS=false` unless you explicitly want public CDN asset URLs
- `SUPABASE_ASSET_SIGNED_URL_TTL_SECONDS=3600`

Legacy compatibility:

- `SERVICE_MODE` is still accepted as a fallback by `bin/start-service.sh`, but `SCREENWIRE_SERVICE_ROLE` is the canonical env var for the Python deployment.

## Local deployment-parity harness

Local usage is deprecated as a product runtime. The only supported local path is a deployment-parity harness for debugging the same web/queue/worker behavior that runs on Railway.

The production web UI lives in `apps/morpheus-studio/` (this is what the Dockerfile builds and what `web_gateway.py` serves from `apps/morpheus-studio/dist`). The top-level `src/` tree is a separate, legacy whitelist/admin shell that is **not** built into the Docker image.

To run the active stack locally:

```bash
# 1. Install studio dependencies (one-time)
cd apps/morpheus-studio
npm install
cd ../..

# 2. Install Python deps and start the production-parity local stack
pip install -r requirements.txt
bin/local-dev.sh
```

`bin/local-dev.sh` (no args) brings up the full dev loop in one terminal:

- studio Vite dev server with HMR: `http://127.0.0.1:5173` (override with `STUDIO_PORT`) — **the URL to open in your browser**
- gateway + served prebuilt frontend: `http://127.0.0.1:3000` (override with `WEB_PORT`)
- sidecar API: `http://127.0.0.1:8000` (override with `SW_PORT`)
- worker health: `http://127.0.0.1:8001`

The studio's Vite proxy forwards `/auth/*`, `/bridge/*`, `/api/*`, `/runtime/*`, `/team-console/*`, and `/ws` from `:5173` → the gateway on `:${WEB_PORT}`. `VITE_API_URL` defaults to `http://localhost:${WEB_PORT}` inside the launcher so the proxy points at the gateway out of the box; the sidecar on `:${SW_PORT}` carries only the internal pipeline API and would 404 on `/auth` and `/bridge`.

The script auto-sources `.env` then `.env.local` (mirroring the Python loader), so `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY` flow in from `.env` without manual exports. Other modes:

- `bin/local-dev.sh web` — sidecar only (debugging without Supabase: works only because the require-Supabase check still fires; export `SCREENWIRE_LOCAL_DATA_DIR` to bypass `/data` if needed)
- `bin/local-dev.sh worker` — worker only (assumes the sidecar is reachable on `${SW_SERVER_URL}`)
- `bin/local-dev.sh gateway` — `web_gateway.py` only
- `bin/local-dev.sh studio` — studio Vite dev server only (skips the Supabase env check; useful when pointing at a remote gateway via `VITE_API_URL`)
- `SCREENWIRE_LOCAL_SKIP_STUDIO=1 bin/local-dev.sh` — Python-only deploy-parity harness, no frontend dev server
- Local development starts in queue mode and claims live Supabase queue jobs by default for deploy-parity comparison. Local claims are stamped with `SCREENWIRE_WORKER_NAME=local-...` and `SCREENWIRE_WORKER_ORIGIN=local-dev` so Supabase rows/logs show which service consumed the job. Set `SCREENWIRE_LOCAL_ALLOW_QUEUE_CLAIMS=0 bin/local-dev.sh` for observe-only mode.
- Local tests are isolated from developer dotenv files by default. Set `MORPHEUSWIRE_TEST_ALLOW_DOTENV=1` only for an explicit external-service integration run.
- `SCREENWIRE_EXECUTION_MODE=local` is a legacy/debug escape hatch only; default runtime behavior is queue/web deployment behavior.
- `MORPHEUSWIRE_ALLOW_LEGACY_LOCAL_PROJECTS=1` is required to read old flat `PROJECTS_ROOT/{project_id}` directories. Leave it unset for deployment-parity testing.

The root-level `npm run dev` wires up `web_gateway.py` plus a Vite server that serves the legacy `src/` directory. It is retained for historical reference and currently requires adding `@supabase/supabase-js` to `package.json` before it will build.

## Supabase setup

1. Create a Supabase project.
2. Enable email + password auth with email confirmations.
3. Configure custom SMTP with Resend or deploy the send-email hook documented in [supabase/AUTH_EMAIL_ROLLOUT.md](./supabase/AUTH_EMAIL_ROLLOUT.md).
4. Set the site URL to your Railway domain and add exact redirect URLs for `/auth/confirm` and `/update-password`.
5. Run the SQL in [supabase/schema.sql](./supabase/schema.sql).
6. Create the `project-assets` storage bucket if you do not want the SQL migration to do it for you.

## Railway deploy

1. Add the repository to Railway from GitHub.
2. Create a `web` service from this repo and keep:
   - `SCREENWIRE_SERVICE_ROLE=web`
   - `ENABLE_INLINE_WORKER=false`
3. Create a second `worker` service from the same repo and set:
   - `SCREENWIRE_SERVICE_ROLE=worker`
   - `PORT=8080`
4. Share the Supabase and access-control variables across both services.
5. If you only want a single service temporarily, set `ENABLE_INLINE_WORKER=true` on the web service and skip the dedicated worker.
6. Point your Supabase Auth redirect URL at the Railway domain.
7. Run the pending Supabase migrations before or during first deploy.
8. When debugging production pipeline incidents, set `SCREENWIRE_LOG_LEVEL=DEBUG` on both the web and worker services, redeploy, reproduce once, then inspect the structured Railway logs for:
   - `queue_enqueue_failed`
   - `supabase_request_failed`
   - `replicate_prediction_create_failed`
   - `replicate_prediction_poll_failed`
   - `local_pipeline_job_failed`
   - `worker_job_exception`

Production behaviors now included:

- DB-backed fixed-window rate limiting for contact, beta signup, project creation, and cover uploads
- durable help/background job queue with retries
- queue-mode web handoff fails closed if Supabase enqueue fails; it does not fall back to local pipeline subprocess execution
- worker health endpoint at `/api/health`
- worker health endpoint at `/health` for Railway service checks
- paginated admin APIs:
  - `GET /api/admin/grants`
  - `GET /api/admin/contact-requests`
  - `GET /api/admin/beta-signups`
  - `GET /api/admin/jobs`
- paginated public project API:
  - `GET /api/projects?page=1&pageSize=25`
- CDN-friendly asset delivery:
  - signed Supabase URLs by default
  - optional public/CDN asset URLs when `SUPABASE_ASSET_PUBLIC_URLS=true`
  - upload cache control via `SUPABASE_ASSET_CACHE_CONTROL`

## Access model

- `super_admin`
  - can create or revoke admins, members, and trial users
- `admin`
  - can hold project, request, member, front-house, and trial permissions
- `beta_user`
  - gets one additional demo token with heavy rate limiting
- `basic`
  - has persistent directory access
- `premium`
  - has persistent directory access
- `trial`
  - access automatically expires after 24 hours

Users without an active grant see a locked directory screen and can submit an access request to `info@houseepoch.com`.

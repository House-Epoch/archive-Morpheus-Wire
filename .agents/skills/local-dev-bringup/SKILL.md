# Local Dev Bring-up (sidecar + gateway + studio)

## When to use
You need to run Morpheus Wire against prod Supabase on a Devin-style VM so you can drive the studio UI or test pipeline changes against a real project.

## Devin Secrets Needed
- `SUPABASE_URL`
- `SUPABASE_SERVICE_ROLE_KEY`
- `VITE_SUPABASE_ANON_KEY`
- `XAI_API_KEY` / `GROK_API_KEY` (for any phase that actually calls LLMs)
- `REPLICATE_API_TOKEN` (Phase 3/4)
- `MORPHEUSWIRE_TEST_EMAIL` / `MORPHEUSWIRE_TEST_PASSWORD` (the studio test user)

## Steps

1. Write `.env.local` from your environment — do NOT hardcode secrets in the repo. From `repos/morpheuse-wire`:
   ```bash
   cat > .env.local <<EOF
   SUPABASE_URL=$SUPABASE_URL
   SUPABASE_SERVICE_ROLE_KEY=$SUPABASE_SERVICE_ROLE_KEY
   VITE_SUPABASE_ANON_KEY=$VITE_SUPABASE_ANON_KEY
   XAI_API_KEY=$XAI_API_KEY
   GROK_API_KEY=$GROK_API_KEY
   REPLICATE_API_TOKEN=$REPLICATE_API_TOKEN
   EOF
   ```

2. **Override the log dir before starting anything.** The default `bin/local-dev.sh` tries to write to `${SCREENWIRE_LOG_DIR}` which is root-owned on fresh Devin VMs and causes `PermissionError: [Errno 13] Permission denied: '/data'` on the very first `import`. Always export:
   ```bash
   export SCREENWIRE_LOG_DIR=/home/ubuntu/.morpheuse-local-data/logs
   export SCREENWIRE_PROJECTS_ROOT=/home/ubuntu/.morpheuse-local-data/projects
   export TMPDIR=/home/ubuntu/.morpheuse-local-data/tmp
   mkdir -p $SCREENWIRE_LOG_DIR $SCREENWIRE_PROJECTS_ROOT $TMPDIR
   ```

3. **Set the worker-origin env on ALL THREE roles (sidecar, gateway, worker).** PR #32 (claim RPC `worker_origin` filter) requires each process to stamp its origin so Railway prod workers don't drain the local-dev ${SCREENWIRE_EXECUTION_MODE}. The gateway is the easy one to forget — it spawns per-project child sidecars via `subprocess.Popen`, and children inherit the gateway's env. If the gateway is missing these, `_resolve_worker_origin()` defaults to `"deploy"` and prod claims your jobs.
   ```bash
   export SCREENWIRE_LOCAL_DEV=1
   export SCREENWIRE_WORKER_ORIGIN=local-dev
   export SCREENWIRE_LOCAL_ALLOW_QUEUE_CLAIMS=1   # worker only — permits the local worker to claim ${SCREENWIRE_EXECUTION_MODE} rows
   ```
   Verify with:
   ```bash
   cat /proc/<gateway_pid>/environ | tr '\0' '\n' | grep SCREENWIRE_LOCAL_DEV
   ```

4. Build the studio bundle once so the gateway can serve it:
   ```bash
   cd apps/morpheus-studio && npm ci && npm run build && cd -
   ```

5. Start sidecar (port 8000) and gateway (port 3000) as foreground processes in separate shells (easier to see logs than backgrounded):
   ```bash
   source venv/bin/activate && source .env.local && python server.py            # sidecar
   source venv/bin/activate && source .env.local && python web_gateway.py       # gateway
   ```

6. Sanity-check health:
   ```bash
   curl -s http://localhost:3000/api/health
   curl -s http://localhost:8000/health
   ```

## Gotchas

- **Do not run `bin/local-dev.sh` without the env overrides above.** The `${SCREENWIRE_LOG_DIR}` failure surfaces as a hard-to-debug `ImportError` inside `supabase_persistence.py` because `configure_logging` runs at import time.
- **Queue contention between local-dev and Railway prod.** Symptoms: your ${SCREENWIRE_EXECUTION_MODE}d row's `worker_name` flips to `worker` (Railway's default name) and the pipeline subprocess exits immediately with empty stderr because it can't see the project_dir on Railway's filesystem. Root cause: the gateway was started without `SCREENWIRE_LOCAL_DEV=1`, so child sidecars inherit no flag and stamp `payload.worker_origin="deploy"`. Fix by relaunching the gateway with the env from step 3. Verify `payload.workerOrigin="local-dev"` on new rows in `screenwire_pipeline_jobs` via REST.
- If you need user/project IDs, the Supabase tables are `user_projects` (cols: `id`, `owner_user_id`, `status`, `updated_at`) and `screenwire_project_graph_snapshots` (cols: `project_id`, `created_at`, `graph`). Use REST with the service-role key:
  ```bash
  curl -s -H "apikey: $SUPABASE_SERVICE_ROLE_KEY" -H "Authorization: Bearer $SUPABASE_SERVICE_ROLE_KEY" \
    "$SUPABASE_URL/rest/v1/user_projects?owner_user_id=eq.<uid>&select=id,status,updated_at&order=updated_at.desc"
  ```
- Studio login page is gated behind `/` → click "Request access" → AccessPortal credentials form. If the username/password field loses focus mid-type, click directly at the input area (around y=420 for password) rather than tabbing, and consider using `xdotool type --delay 30 -- "$PASSWORD"` for reliable entry.
- `pipeline_events.phase` may be `None` on older projects. Don't rely on that column to prove a specific phase ran; sidecar logs or graph-snapshot diffs are the authoritative signal.

## Known UI pitfall

Empty timeline frame placeholders in the studio ("Click to upload") trigger a native Open-File dialog. On headless/remote desktops this dialog can become "sticky" — it re-appears after being dismissed and intercepts every subsequent click, including the Chrome DevTools console bridge. If this happens, `xdotool search --name "Open File" | head -1 | xargs -I {} xdotool windowkill {}` usually clears it. Prefer shift-clicking scene outline items or using direct graph-snapshot inspection (see the `parser-and-graph-validation` skill) when this blocks you.

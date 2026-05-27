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
- `SUPABASE_PERSONAL_ACCESS_TOKEN` (only needed to apply migrations via Management API)

## Steps

1. Write `.env.local` from your environment — do NOT hardcode secrets in the repo. **Use an unquoted heredoc** (`<<EOF` not `<<'EOF'`) so shell variables resolve:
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
   **Gotcha:** If `.env.local` contains literal `$VARIABLE` strings (from a single-quoted heredoc `<<'EOF'`), the gateway's auth middleware will fail with 503 `auth_backend_transient` on all authenticated endpoints.

2. **Override the log dir before starting anything.** The default `bin/local-dev.sh` tries to write to `${SCREENWIRE_LOG_DIR}` which is root-owned on fresh Devin VMs and causes `PermissionError: [Errno 13] Permission denied: '/data'` on the very first `import`. Always export:
   ```bash
   export SCREENWIRE_LOG_DIR=/home/ubuntu/.morpheuswire-local-data/logs
   export SCREENWIRE_PROJECTS_ROOT=/home/ubuntu/.morpheuswire-local-data/projects
   export TMPDIR=/home/ubuntu/.morpheuswire-local-data/tmp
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

5. Start sidecar (port 8000) and gateway (also port 8000 by default) as foreground processes in separate shells:
   ```bash
   source venv/bin/activate && source .env.local && python server.py            # sidecar
   source venv/bin/activate && source .env.local && python web_gateway.py       # gateway (port 8000)
   ```
   Note: The gateway binds to port 8000 by default (uvicorn default), not port 3000.

6. Sanity-check health:
   ```bash
   curl -s http://localhost:8000/api/health
   ```

## Applying Supabase Migrations Without CLI

If the `supabase` CLI is not installed, migrations can be applied via the Supabase Management API:
```bash
# Extract project ref from SUPABASE_URL
PROJECT_REF=$(echo "$SUPABASE_URL" | sed 's|https://||' | sed 's|.supabase.co||')

# Apply migration SQL
curl -s -X POST \
  "https://api.supabase.com/v1/projects/${PROJECT_REF}/database/query" \
  -H "Authorization: Bearer ${SUPABASE_PERSONAL_ACCESS_TOKEN}" \
  -H "Content-Type: application/json" \
  -d "{\"query\": $(cat supabase/migrations/<migration>.sql | jq -Rs .)}"
```

## Testing Infra Cost Tracker

To test `infra_cost_tracker.py` against live Supabase:
```bash
cd /home/ubuntu/repos/morpheuswire
source venv/bin/activate
export SCREENWIRE_LOG_DIR=/home/ubuntu/.morpheuswire-local-data/logs
export SUPABASE_URL="$SUPABASE_URL"
export SUPABASE_SERVICE_ROLE_KEY="$SUPABASE_SERVICE_ROLE_KEY"
python -c "
import asyncio
from infra_cost_tracker import get_infra_tracker, install_infra_tracker
async def test():
    install_infra_tracker()
    tracker = get_infra_tracker()
    handle = await tracker.start_session(service_kind='runtime_sidecar', instance_id='test-session')
    await asyncio.sleep(2)
    await tracker.end_session(handle, network_egress_mb=10.0)
    await asyncio.sleep(2)
    print(f'Session {handle.id} recorded')
asyncio.run(test())
"
```
Verify with REST:
```bash
curl -s -H "apikey: $SUPABASE_SERVICE_ROLE_KEY" -H "Authorization: Bearer $SUPABASE_SERVICE_ROLE_KEY" \
  "$SUPABASE_URL/rest/v1/screenwire_infra_costs?instance_id=eq.test-session&select=id,total_cost_usd" | python3 -m json.tool
```

## Admin Console API Endpoints

After the gateway is running, test infra cost API endpoints:
```bash
# Get JWT via Supabase auth
JWT=$(curl -s -X POST "$SUPABASE_URL/auth/v1/token?grant_type=password" \
  -H "apikey: $VITE_SUPABASE_ANON_KEY" -H "Content-Type: application/json" \
  -d "{\"email\": \"$MORPHEUSWIRE_TEST_EMAIL\", \"password\": \"$MORPHEUSWIRE_TEST_PASSWORD\"}" | python3 -c "import sys,json; print(json.load(sys.stdin)['access_token'])")

TEAM_ID="0d07738b-82fa-4e4a-83c1-073e027a694d"  # morpheuswire-dev
curl -s -H "Authorization: Bearer $JWT" "http://localhost:8000/api/team/$TEAM_ID/infra-costs/mtd" | python3 -m json.tool
curl -s -H "Authorization: Bearer $JWT" "http://localhost:8000/api/team/$TEAM_ID/infra-pricing" | python3 -m json.tool
```

## Gotchas

- **Do not run `bin/local-dev.sh` without the env overrides above.** The `${SCREENWIRE_LOG_DIR}` failure surfaces as a hard-to-debug `ImportError` inside `persistence/assets/core.py` (the historical `supabase_persistence.py` was split into the `persistence/` package) because `configure_logging` runs at import time.
- **Queue contention between local-dev and Railway prod.** Symptoms: your ${SCREENWIRE_EXECUTION_MODE}d row's `worker_name` flips to `worker` (Railway's default name) and the pipeline subprocess exits immediately with empty stderr because it can't see the project_dir on Railway's filesystem. Root cause: the gateway was started without `SCREENWIRE_LOCAL_DEV=1`, so child sidecars inherit no flag and stamp `payload.worker_origin="deploy"`. Fix by relaunching the gateway with the env from step 3. Verify `payload.workerOrigin="local-dev"` on new rows in `screenwire_pipeline_jobs` via REST.
- If you need user/project IDs, the Supabase tables are `user_projects` (cols: `id`, `owner_user_id`, `status`, `updated_at`) and `screenwire_project_graph_snapshots` (cols: `project_id`, `created_at`, `graph`). Use REST with the service-role key:
  ```bash
  curl -s -H "apikey: $SUPABASE_SERVICE_ROLE_KEY" -H "Authorization: Bearer $SUPABASE_SERVICE_ROLE_KEY" \
    "$SUPABASE_URL/rest/v1/user_projects?owner_user_id=eq.<uid>&select=id,status,updated_at&order=updated_at.desc"
  ```
- Studio login page is gated behind `/` → click "Request access" → AccessPortal credentials form. If the username/password field loses focus mid-type, click directly at the input area (around y=420 for password) rather than tabbing, and consider using `xdotool type --delay 30 -- "$PASSWORD"` for reliable entry.
- `pipeline_events.phase` may be `None` on older projects. Don't rely on that column to prove a specific phase ran; sidecar logs or graph-snapshot diffs are the authoritative signal.
- **Polling with WebSocket connected:** When WS is active, `ProjectWorkspace` uses a 30s safety-net poll regardless of the action-dependent `DEFAULT_POLLING_STRATEGY`. The strategy-based intervals (e.g. 3s for frame gen, 30s for review) only activate when WS is disconnected.

## Known UI pitfall
The studio side panel can sometimes overlap the outline/script tabs on narrow viewports. If buttons don't respond, check if another element is covering them.

---
name: testing-observability-hub
description: Test the Observability Hub feature in Team Console end-to-end. Use when verifying observability UI or API changes.
---

# Testing the Observability Hub

The Observability Hub is an admin-only tab in Team Console with 5 sub-sections:
Command Center, Log Explorer, Anomalies, Cost Insights, and Client Errors.

## Prerequisites

### Devin Secrets Needed

- `MORPHEUSWIRE_TEST_EMAIL` — test account email (must be in SUPER_ADMIN_EMAILS)
- `MORPHEUSWIRE_TEST_PASSWORD` — test account password
- `SUPABASE_URL` — Supabase project URL
- `SUPABASE_SERVICE_ROLE_KEY` — service role key for DB access
- `VITE_SUPABASE_ANON_KEY` — anon key for auth
- `VITE_SUPABASE_URL` — Supabase URL for frontend

### Supabase Migration

The Observability Hub requires two tables: `screenwire_admin_audit_log` and
`screenwire_client_errors`. If not already applied, run the migration:

```bash
PROJECT_REF=$(echo "$SUPABASE_URL" | sed 's|https://||' | sed 's|.supabase.co||')
curl -s -X POST \
  "https://api.supabase.com/v1/projects/${PROJECT_REF}/database/query" \
  -H "Authorization: Bearer ${SUPABASE_PERSONAL_ACCESS_TOKEN}" \
  -H "Content-Type: application/json" \
  -d "{\"query\": $(cat supabase/migrations/20260508130000_admin_observability.sql | jq -Rs .)}"
```

## Local Dev Setup

Follow the `local-dev-bringup` skill to start the gateway. Key steps:

1. Write `.env.local` with all secrets (use unquoted heredoc `<<EOF`)
2. Override log directories:
   ```bash
   export SCREENWIRE_LOG_DIR=/home/ubuntu/.morpheuse-local-data/logs
   export SCREENWIRE_PROJECTS_ROOT=/home/ubuntu/.morpheuse-local-data/projects
   export TMPDIR=/home/ubuntu/.morpheuse-local-data/tmp
   mkdir -p $SCREENWIRE_LOG_DIR $SCREENWIRE_PROJECTS_ROOT $TMPDIR
   ```
3. Build studio: `cd apps/morpheus-studio && npm run build && cd -`
4. Start gateway:
   ```bash
   source venv/bin/activate && source .env.local
   export SCREENWIRE_LOCAL_DEV=1 SCREENWIRE_WORKER_ORIGIN=local-dev
   export SCREENWIRE_WEB_DIST_DIR=$(pwd)/apps/morpheus-studio/dist
   python web_gateway.py
   ```
5. Gateway runs on **port 8000** (not 3000)

## Seed Test Data

Before testing Client Errors tab, ingest a test error:

```bash
curl -s -X POST "http://localhost:8000/api/client-errors" \
  -H "Content-Type: application/json" \
  -d '{"error_message":"Test error","error_stack":"Error: test\n  at App.tsx:42","url":"http://localhost:8000","user_agent":"TestBot/1.0"}'
```

## Verify API Endpoints (Optional)

Get a JWT and test endpoints directly:

```bash
JWT=$(curl -s -X POST "$SUPABASE_URL/auth/v1/token?grant_type=password" \
  -H "apikey: $VITE_SUPABASE_ANON_KEY" -H "Content-Type: application/json" \
  -d "{\"email\": \"$MORPHEUSWIRE_TEST_EMAIL\", \"password\": \"$MORPHEUSWIRE_TEST_PASSWORD\"}" \
  | python3 -c "import sys,json; print(json.load(sys.stdin)['access_token'])")

TEAM_ID="0d07738b-82fa-4e4a-83c1-073e027a694d"
curl -s -H "Authorization: Bearer $JWT" "http://localhost:8000/api/team/$TEAM_ID/observability/health-score" | python3 -m json.tool
curl -s -H "Authorization: Bearer $JWT" "http://localhost:8000/api/team/$TEAM_ID/observability/log-explorer?hours=24" | python3 -m json.tool
curl -s -H "Authorization: Bearer $JWT" "http://localhost:8000/api/team/$TEAM_ID/observability/anomalies" | python3 -m json.tool
curl -s -H "Authorization: Bearer $JWT" "http://localhost:8000/api/team/$TEAM_ID/observability/client-errors?hours=24" | python3 -m json.tool
curl -s -H "Authorization: Bearer $JWT" "http://localhost:8000/api/team/$TEAM_ID/observability/diagnostics" | python3 -m json.tool
```

## UI Testing Steps

### Login & Navigate

1. Open `http://localhost:8000` in browser
2. Click "Request access" → enter test email → Continue → enter password → Sign in
3. Once in studio, click profile icon (top-right) → "Team Console"
4. Alternatively, navigate directly to `http://localhost:8000/?surface=team-console`

### Gotcha: Login Input Focus

The password field might lose focus mid-type. Click directly on the input area
rather than tabbing. For reliable entry, use `xdotool type --delay 30 -- "$PASSWORD"`.

### Test the 5 Tabs

1. **Observability tab** should appear in the Team Console sidebar (admin-only)
2. **Command Center**: Health score gauge (0–100), grade (A–F), 6 signal breakdowns
   (gateway_latency, error_rate, supabase, workers, alerts, circuit_breakers),
   Diagnostic Snapshot with Errors/Alerts/Workers stats
3. **Log Explorer**: Real log entries with colored level badges (warning=orange,
   error=red), timestamps, event names. Level dropdown and time range selector functional.
4. **Anomalies**: If no anomalies detected, shows green checkmark with
   "No anomalies detected" message. If anomalies exist, shows severity-coded cards.
5. **Cost Insights**: Shows cost recommendations with savings estimates, or
   empty state with green checkmark if none found.
6. **Client Errors**: "Top error messages (24h)" aggregation + error list with
   red XCircle icons, timestamps, URLs. Expandable "Stack trace" details toggle.

### Admin Visibility Check

The Observability tab should NOT appear for non-admin users. The visibility is
controlled by `canSeeAdminPanel` in the frontend and `_require_admin_viewer()`
in the backend API. The test account must be listed in `SUPER_ADMIN_EMAILS`
environment variable to have access.

## Known Behaviors

- Health score might fluctuate between API calls due to real-time gateway latency measurement
- Anomalies tab will show empty state unless there are statistical outliers in recent data
- Cost Insights analyzes recent pipeline sessions; results depend on actual usage patterns
- Client Errors only shows errors from the last 24h by default
- The audit-log endpoint is API-only (super_admin), not exposed as a UI tab

---
aliases: [supabase queries, postgrest, read-only audit]
tags: [type/runbook, area/ops, project/morpheus-wire]
updated: 2026-09-03
---
# Supabase Read-only Queries

There is no `psql` and the CLI has no query subcommand on the dev machine.
Read production through PostgREST with the service key taken from Railway.
**Read-only. Never point a local gateway or worker at production.**

```bash
railway variables --json > /tmp/rw.json      # contains secrets; delete after use
```

```python
import json, urllib.request, urllib.parse
v = json.load(open("/tmp/rw.json"))
URL, KEY = v["SUPABASE_URL"], v["SUPABASE_SERVICE_ROLE_KEY"]

def get(table, **params):
    q = urllib.parse.urlencode(params, safe=",.*()")
    req = urllib.request.Request(f"{URL}/rest/v1/{table}?{q}",
        headers={"apikey": KEY, "Authorization": f"Bearer {KEY}", "Prefer": "count=exact"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r), r.headers.get("Content-Range")
```

## Useful reads

| Question | Call |
|---|---|
| Jobs for a project | `get("morpheuswire_pipeline_jobs", select="job_key,status,attempt_count,updated_at,payload", project_id=f"eq.{pid}", order="created_at.desc")` |
| Non-terminal jobs anywhere | `get("morpheuswire_pipeline_jobs", select="project_id,job_key,status,updated_at", status="in.(queued,running,cancel_requested)")` |
| Failure classes last 21 days | select `status,payload` with `created_at=gte.<iso>`; count `payload.failure_cause` in Python |
| Live workers | `get("worker_health_signals", select="worker_name,version,updated_at,breaker_state", order="updated_at.desc")` |
| Project status census | `get("user_projects", select="id,status,current_gate,owner_email,updated_at")` |
| Stuck labels | projects with `status like generating_%` minus projects with a non-terminal job |
| Assets of a project | `get("morpheuswire_project_assets", select="logical_path,asset_kind,byte_size", project_id=f"eq.{pid}")` |
| Ledger of a project | `get("morpheuswire_credit_transactions", select="kind,credits,balance_after,created_at", project_id=f"eq.{pid}")` |
| Events with errors | `get("morpheuswire_pipeline_events", select="event,level,job_key,details,created_at", project_id=f"eq.{pid}", level="eq.error")` |

`failure_cause` is inside `payload`, not a column. `attempt_count` under-reports
because retries re-enqueue new rows; count rows per `(project_id, job_key)`.

## Storage

Signed reads only: `POST {URL}/storage/v1/object/sign/{bucket}/{key}` with the
service key returns a time-limited URL. Never make a bucket public.

Related: [[Incident Playbook]] · [[Data Model]] · [[2026-09-03 Live Census]]

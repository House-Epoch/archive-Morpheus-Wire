# Observability — where to read live errors & usage

Priority 0 reference for any agent debugging a live (Railway) incident.
Three independent log surfaces exist. Pick the right one first; don't
chase a tail in `railway logs` when the answer is already in Supabase.

---

## 0. Framing: web and worker share one observability surface

This doc covers logs, health, and usage for **one system**, not two.
The same "one rule, two contexts" discipline that governs storage (see
[`MEDIA_DELIVERY.md §0`](MEDIA_DELIVERY.md) and
[`docs/Architecture/00_architecture_summary.md`](../docs/Architecture/00_architecture_summary.md))
applies to observability.

### Restaurant analogy, extended

- **Web (Front of House)** emits gateway events: auth, bridge/API
  requests, circuit-breaker trips, CDN proxy errors.
- **Worker (Back of House)** emits kitchen events: `worker_job_claimed`,
  `worker_pipeline_stdout`, handler-level Replicate/xAI errors, per-phase
  composition progress.
- **Shared cleanup protocol = one pantry for logs, same as assets.**
  Both services drain WARNING+ events through
  `install_pipeline_event_sink` (`supabase_persistence.py:904`) into the
  **same Supabase table** — `screenwire_pipeline_events`. The UI polls
  one table; on-call reads one table; SQL queries hit one table.

### Side-by-side observability comparison

| Dimension | Web Service (Front of House) | Worker Service (Back of House) |
|---|---|---|
| **Role** | Gateway: auth, API, user-facing delivery | Heavy-lifter: pipeline runs, video generation |
| **Primary emitter** | `server.py`, `web_gateway.py`, `workspace_api.py` | `workers/supabase_pipeline_worker.py`, `run_pipeline.py`, `handlers/*` |
| **Boot-stage logs** | Railway stdout (`web` service) | Railway stdout (`worker` service) — `bin/start-service.sh` emits `worker_sidecar_spawn` / `worker_main_spawn` markers |
| **Structured sink** | `screenwire_pipeline_events` (shared) | `screenwire_pipeline_events` (shared) |
| **Pre-sink fallback** | `events.jsonl` on local disk until sink online | `events.jsonl` on local disk until sink online |
| **Health endpoint** | `GET /health` on `web` | sidecar `GET /health` on `worker` |

### Shared engineering philosophy (observability edition)

> **One rule applied in two different contexts.**
>
> *Every WARNING+ event, from either service, lands in the same
> Supabase table with the same schema.* That's the whole observability
> contract. Operators don't ask "is this a web problem or a worker
> problem?" — they query one table, filter by `project_id`, and let the
> rows tell them which side of the house tripped.
>
> This mirrors the storage model: different service, same sink.

Everything below is the mechanics of that contract — how to query the
shared sink, where to escape to raw logs when the sink isn't online
(boot failures, crash loops), and how to correlate across services.

---

## Decision tree

1. **"Did a specific project phase fail?"** → Supabase `screenwire_pipeline_events` (filter by `project_id` + `level`).
2. **"Did a worker crash / did the container fail to boot?"** → Railway stdout (the sink isn't online yet if the crash is during import).
3. **"Why is this team's billing / quota blocked?"** → Supabase `screenwire_usage_alerts` + `screenwire_team_usage_mtd` RPC.
4. **"What did this frame actually produce on disk?"** → `/data/projects/{project_id}/logs/...` on the Railway volume (shell in only when the SQL rows don't have the file path you need).

---

## 1. Supabase `screenwire_pipeline_events` — primary error surface

Structured append-only log. Populated by `runtime_logging.log_event` /
`log_exception` at **WARNING+** from `server.py`, `web_gateway.py`,
`handlers/*`, and `workers/supabase_pipeline_worker.py`. The drain is
installed by `install_pipeline_event_sink` in
`supabase_persistence.py:904` at each service's startup.

### Quick SQL (Supabase SQL editor)

```sql
-- Last 100 warnings/errors across all projects
select created_at, project_id, event, level, message, error_type, details
from screenwire_pipeline_events
where level in ('warning', 'error', 'critical')
order by created_at desc
limit 100;

-- Recent failures for one project
select created_at, event, level, message, details
from screenwire_pipeline_events
where project_id = '<project_id>'
  and level in ('error', 'critical')
order by created_at desc
limit 50;

-- Frequency of a specific failure event
select event, level, count(*) as hits, max(created_at) as last_seen
from screenwire_pipeline_events
where created_at >= now() - interval '24 hours'
group by event, level
order by hits desc;
```

### REST (gateway-authenticated)

```
GET /api/projects/{project_id}/events?level=error&limit=50
```

Implemented in `server.py:4024` (`list_pipeline_events`).

### UI surface

`apps/morpheus-studio/src/components/WorkerOverlay.tsx:30` polls
`/api/projects/{id}/events?level=warning` and renders "Recent Failures"
inside the project workspace. Operators usually check that first.

### Retention

Table is bounded to **2000 rows per project** by the
`trim_screenwire_pipeline_events` trigger (migration
`20260418060000_screenwire_pipeline_events.sql:48`). Older rows are
discarded on insert — don't assume a week-old error is still queryable.

### Gotchas

- `level` must be one of `debug | info | warning | error | critical`; a
  table-check constraint rejects typos.
- `details` is JSONB capped at **4000 chars** in the writer
  (`supabase_persistence.py:_PIPELINE_EVENTS_MAX_DETAILS_LEN`).
  Truncated entries show `_truncated: true`.
- If the migration hasn't run yet the sink cools down for 5 minutes per
  `_PIPELINE_EVENTS_DISABLED_UNTIL`; you'll see `events.jsonl` on the
  volume but nothing in SQL. Self-heals after the migration lands.

---

## 1.3 Cross-Service Tracing Protocol (Pillar 1.3)

> **The database row is an index card, not the full novel.** Every
> truncated 4000-char JSONB entry must be usable as a jump-off point
> into raw Railway stdout. The mechanism: a single `correlation_id`
> (UUID4 hex) threads from the browser request, through the gateway,
> into the pipeline_events table, across the web→worker boundary, and
> into every worker stdout line prefixed with `[cid=<id>]`.

### Why the limits exist — and why they don't matter if you have the ID

| Limit | Where | Why it exists |
|---|---|---|
| **2000 rows per project** | `trim_screenwire_pipeline_events` trigger (migration `20260418060000_screenwire_pipeline_events.sql:48`) | UI polling (`WorkerOverlay` queries the last N events on a 2s cadence). An unbounded table turns the polling query into a full scan and the UI into a stuttering mess. 2000 rows is ~1 week of WARNING+ traffic on an active project, which the UI can page in one SELECT. |
| **4000-char `details` JSONB cap** | `_PIPELINE_EVENTS_MAX_DETAILS_LEN` in `supabase_persistence.py` | Prevents a single runaway stack trace (pydantic ValidationError over a 500-frame project, Replicate error payloads, full tracebacks with 80-frame stack) from bloating the row to hundreds of KB. One bad row could push the table past its partition size budget and starve the trim trigger. 4000 chars is enough for a summary + the correlation_id — the full story lives in Railway stdout, which has no such cap. |

**Consequence:** the database row cannot and will not tell the whole
story. You must be able to pivot from a truncated row into the raw
logs without a search party. That pivot is the correlation_id.

### The mandatory trace bundle

Every pipeline_events row written after 2026-04-23 carries these three
keys inside the JSONB `details` column:

| Key | Source | Example |
|---|---|---|
| `correlation_id` | UUID4 hex, minted at request entry in `server.py::ui_route_audit_middleware` or adopted from the `x-correlation-id` / `x-screenwire-correlation-id` header | `a1b2c3d4e5f6...` |
| `service_origin` | `"web"` when the row is emitted by `server.py` / `web_gateway.py`; `"worker"` when emitted by `workers/supabase_pipeline_worker.py` or downstream `run_pipeline.py` subprocess | `"web"` or `"worker"` |
| `timestamp_utc` | `datetime.now(timezone.utc).isoformat()` at the moment the log event was built (NOT the DB insert time — rows may be buffered by the sink) | `"2026-04-23T18:05:22.874913+00:00"` |

These are injected automatically:

- **Web side** — `server.py::_inject_trace_fields` wraps `log_event` /
  `log_exception` and `log()` / `log_exception_with_context()` to stamp
  every call. Caller-supplied values win.
- **Worker side** — `workers/supabase_pipeline_worker.py::_inject_worker_trace_fields`
  shadows the imported `log_event` / `log_exception` symbols with the
  same idempotent injection, reading the ContextVar bound inside
  `run_claimed_job()` when the worker picks up a job.
- **ContextVar infrastructure** — `graph/api.py` defines
  `correlation_id_var`, `service_origin_var`, `bind_correlation_id()`,
  `reset_correlation_id()`, `current_correlation_id()`, `trace_fields()`,
  and `CorrelationLogFilter`. Both services import from here so the
  vocabulary is single-sourced. No migration was required — the
  `details` JSONB column is append-friendly.

### The web→worker boundary

When `server.py` queues a job it stamps the correlation_id into the
job's `payload` JSONB:

```python
payload={
    "phaseNumbers": phases,
    "cancelRequested": False,
    "correlation_id": current_correlation_id(),   # <-- the handoff
}
```

When the worker claims the job (`run_claimed_job()` in
`workers/supabase_pipeline_worker.py`) it reads the ID back off
`job["payload"]["correlation_id"]` and calls `bind_correlation_id(...)`
so every subsequent log line emitted from that async task inherits the
same ID. The subprocess that runs the actual pipeline
(`run_pipeline.py`) receives the ID via the `SCREENWIRE_CORRELATION_ID`
environment variable so its stdout carries the same `[cid=...]` prefix.

```
browser ──(x-correlation-id header)──▶ gateway
gateway ──(bind_correlation_id / ContextVar)──▶ server.py
server.py ──(payload.correlation_id)──▶ screenwire_pipeline_jobs
screenwire_pipeline_jobs ──(claim_pipeline_job)──▶ worker
worker ──(bind_correlation_id / ContextVar)──▶ log_event → pipeline_events.details.correlation_id
worker ──(SCREENWIRE_CORRELATION_ID env)──▶ run_pipeline.py subprocess ──▶ stdout [cid=...]
```

### Operator navigation guide — 4000-char row → Railway stdout in 60s

You just pulled a `pipeline_events` row in the UI (or in the SQL editor)
and the `details` JSONB shows `_truncated: true`. You need the full
stack trace. Here is the drill:

1. **Pull the `correlation_id` from the row's `details`.**
   ```sql
   select created_at, event, level, error_type, message,
          details->>'correlation_id' as cid,
          details->>'service_origin'  as origin,
          details->>'timestamp_utc'   as when_utc
     from screenwire_pipeline_events
    where project_id = '<project_id>'
      and level in ('error','critical')
    order by created_at desc
    limit 5;
   ```
   Grab the `cid` value from the row you care about.
2. **Pick the Railway service by `origin`.** `web` → the `web` service's
   stdout. `worker` → the `worker` service's stdout.
3. **Grep the raw logs.** The structured stdout formatter emits JSON per
   line, and every line emitted during a bound request carries
   `[cid=<id>]` in the `message` field plus a top-level
   `correlation_id`. Any of these work:
   ```bash
   # Dashboard: Railway → service → Deployments → View Logs → search box
   <paste the cid>

   # CLI (if you have the Railway CLI installed):
   railway logs -s web    | grep <cid>
   railway logs -s worker | grep <cid>

   # Need more context? Pull a chunk and pipe through jq to read the
   # message/event/exception cleanly:
   railway logs -s worker -n 5000 | grep <cid> | \
     jq -r '[.ts,.level,.event,.message] | @tsv'
   ```
4. **Cross-service correlation.** If the `origin` was `web` but the
   failure signature points at the worker (job stalled, subprocess
   return code non-zero), grep both services with the same ID —
   that's the whole point of making it cross-service. No messy
   timestamp alignment, no guessing which service touched the job
   first.
5. **Narrow to the exception line.** The traceback lives in the
   `exception` field of the JSON record emitted by
   `runtime_logging.StructuredFormatter`:
   ```bash
   railway logs -s worker -n 5000 | grep <cid> | \
     jq -r 'select(.exception) | .exception'
   ```

**Target time budget:** 60 seconds from "I see a failure card in the
UI" to "I'm reading the exact line of Python that raised it." If the
drill takes longer, the row is missing its `correlation_id` — open an
issue, that's a bug in the injection wrapper.

### Retry hygiene — keep the trace intact

When the frontend retries a failed request, it should echo the
`x-correlation-id` header from the original response so the retry,
the original failure, and any worker job that was already dispatched
all share the same ID. The middleware already writes the ID to
`response.headers["x-correlation-id"]` on every request; clients
should cache it per user action and forward it on retry.

### Verification checklist

- [ ] A fresh WARNING+ `pipeline_events` row's `details` JSONB contains
      `correlation_id`, `service_origin`, and `timestamp_utc`.
- [ ] Same row's `correlation_id` appears at least once in Railway
      stdout for the matching service (`grep <id>` returns ≥ 1 line).
- [ ] A failed job queued via `server.py` produces events from both
      `service_origin: "web"` and `service_origin: "worker"` — all
      sharing one `correlation_id` value.
- [ ] Worker stdout lines during an active job are prefixed with
      `[cid=<id>] …`; lines during idle poll are NOT (ContextVar is
      empty between jobs — that's deliberate, not a bug).

---

## 2. Railway stdout — raw process logs

Use when the structured sink isn't online yet (boot crash, hook failure,
segfault) or when you need subprocess stdout from `run_pipeline.py`
running under the worker.

### Dashboard

1. Railway project → pick the service (`web` or `worker`).
2. **Deployments** tab → latest active deploy → **View Logs**.
3. Time range selector in the top-right; `railway.app` keeps logs for
   the retention window of your plan (typically 30 days).

### CLI

```bash
railway logs -s web          # gateway + sidecar
railway logs -s worker       # pipeline worker + its server sidecar
railway logs -s web --tail   # follow
railway logs -s worker -n 500
```

### What each service prints

| Service | Command | Typical events |
|---|---|---|
| `web` | `python3 web_gateway.py` (or inline with worker via `ENABLE_INLINE_WORKER=1`) | `gateway_*`, auth, `/api/projects/*`, CORS errors |
| `worker` | `bin/start-service.sh` → spawns `server.py` sidecar + `workers/supabase_pipeline_worker.py` | `worker_job_claimed`, `worker_pipeline_stdout`, `handler_replicate_prediction_created`, pipeline subprocess output |

`bin/start-service.sh` emits one-line JSON markers (`start-service` event)
during boot so you can grep for boot order: `worker_sidecar_spawn`,
`worker_main_spawn`.

---

## 3. Railway `/data` volume — per-project JSONL

Persistent volume mounted at `/data` inside both services. Only reachable
via `railway ssh` / `railway run bash`. Most answers live in Supabase —
reach for the volume only when you need a file the SQL row references.

| Path | Contents |
|---|---|
| `/data/projects/{project_id}/logs/telemetry/events.jsonl` | Full (INFO-level included) `emit_event` stream for that project (`telemetry.py:117`) |
| `/data/projects/{project_id}/logs/pipeline/ui_events.jsonl` | UI-side worker events (`workspace_api.py:542`) |
| `/data/projects/{project_id}/logs/{agent_id}/events.jsonl` | Per-phase agent events (`run_pipeline.py:1498`) |
| `/data/projects/{project_id}/logs/production_coordinator/composition_ledger.jsonl` | Phase 4 frame composition ledger (`server.py:5600`) |
| `/data/logs/` | Service-level `runtime_logging` output (`runtime_logging.py:134`) |
| `/data/tmp/` | ffmpeg scratch + Replicate download staging |

None of these files auto-rotate. The `/bridge/projects/cleanup-orphans`
endpoint (`web_gateway.py:2108`) is the manual reclaim hook.

---

## 4. Team Console — usage / quota / cost alerts

Added in migration `20260421220000_team_console_usage.sql`.

| Table | Purpose |
|---|---|
| `screenwire_usage_jobs` | One row per billable pipeline phase / generate_* call |
| `screenwire_token_usage` | One row per LLM call with provider/model/input/output/reasoning/cached breakdown and cost |
| `screenwire_usage_alerts` | Open quota / cost-spike alerts (fired by `tier_guard.check_team_quota`) |
| `screenwire_project_usage_daily` | Rollup powering the dashboard trends chart |
| `screenwire_model_pricing` | Time-versioned rate card; trigger `compute_screenwire_token_cost` uses it to reprice on insert |

### Dashboards

- **Frontend**: Team Console → "Usage & cost" tab (`TeamConsoleWorkspace.tsx`
  → `components/team-console/UsageHub.tsx`).
- **REST**: `/api/team/{team_id}/overview | jobs | tokens | trends |
  quota | alerts | pricing | export.csv` (`team_console_api.py`).
- **RPC**: `screenwire_team_usage_mtd(target_team_id)` for MTD snapshot.

### Common SQL

```sql
-- Most expensive projects in the last 30 days
select project_id, sum(total_cost_usd) as cost_usd, sum(jobs_count) as jobs
from screenwire_project_usage_daily
where day >= current_date - interval '30 days'
group by project_id
order by cost_usd desc
limit 20;

-- Where money went by model
select provider, model, count(*) as calls,
       sum(estimated_cost_usd)::numeric(12,4) as cost_usd
from screenwire_token_usage
where created_at >= now() - interval '7 days'
group by provider, model
order by cost_usd desc;

-- Open alerts
select team_id, alert_kind, severity, percent_used, message, created_at
from screenwire_usage_alerts
where acknowledged_at is null
order by created_at desc;
```

---

## 5. Health endpoints (pre-log triage)

Before digging into logs, cheap readiness checks:

| URL | Returns |
|---|---|
| `GET /health` | Gateway liveness (`railway.json` healthcheckPath) |
| `GET /api/projects/{id}/workers` | Current queue state for a project (includes in-flight phase + last error message without hitting the events table) |
| `POST /api/projects/{id}/workers/cancel` | Kill a runaway job — always try this before restarting the worker service |

---

## 6. Cheat sheet

| Symptom | First stop |
|---|---|
| "My frame just failed with X error" | `/api/projects/{id}/events?level=error` (UI: Recent Failures strip) |
| "The whole pipeline seems stuck" | `/api/projects/{id}/workers` — check `cancel_requested` + `updated_at` |
| "Cost in Team Console looks off" | `screenwire_token_usage` filtered by `project_id` + `created_at` |
| "Worker service keeps restarting" | Railway logs for `worker` (boot-stage errors don't reach the sink) |
| "Auth fails before anything renders" | Railway logs for `web` (`auth_*` events) + `/auth/telemetry` table |
| "Quota blocking new runs" | `screenwire_usage_alerts` + `resolve_screenwire_team_quota` RPC |
| "Which build is live right now?" | `GET https://app.morpheuswire.io/version` (returns `{commit, builtAt}`); the frontend also stamps `data-app-commit` on a hidden footer `<div>`. |
| "Which user triggered this job/cancel?" | `screenwire_pipeline_jobs.owner_email` (added in migration `20260422040000_pipeline_owner_attribution.sql`). Null = worker-initiated, non-null = sidecar request from that user. |
| "Did Replicate or xAI just break?" | Search recent `pipeline_events` for `error_type` containing `CircuitBreakerOpenError` — means the breaker tripped 10 failures in 60s and is failing fast. Auto-recovers via half-open probe at 30s. |

---

## 7. Deploy-fail email routing (E2 of CONCURRENCY_ROADMAP)

Railway sends a "Build failed for {service}" email to the project owner
on every red build. Today this lands silently in one Gmail inbox; the
fix is to fan it to a Slack/Discord channel so the team sees it without
the owner being online.

### Recommended setup (Slack)

1. Slack: **Apps → Email → Add to Slack**. Slack issues a unique
   `slack-...@inbound.slack.com` address pinned to a channel
   (e.g. `#morpheus-deploys`).
2. Gmail (the inbox that owns the Railway project): **Settings →
   Filters and Blocked Addresses → Create new filter**:
   - From: `notify@railway.app` OR `team@railway.com`
   - Subject contains: `Build failed for morpheuse-wire`
3. Filter action: **Forward it to** the Slack channel address from step 1
   (Gmail will require you to verify the destination address once via
   the standard confirmation flow Slack handles).
4. Optional: also tick **Mark as read / Apply label "deploy-fail"** so
   the owner's inbox doesn't accumulate them.

### Recommended setup (Discord) — faster if you don't have Slack

1. Discord channel → **Edit channel → Integrations → Webhooks → New
   webhook**. Copy the URL.
2. Pipe Gmail → webhook via a free relay (e.g. zapier.com free tier:
   "New email matching search" → "Discord webhook"). Search query:
   `from:notify@railway.app subject:"Build failed"`.

### Verification
Force a build failure (intentionally break a TS type), wait for
Railway's email, confirm the Slack/Discord channel pings within 60s.

### Why not a Railway webhook directly?
Railway doesn't expose a deploy-status webhook on the team plan as
of this writing. Email + Gmail filter is the lowest-friction path.

---

## 8. Pipeline error event coverage (E1 follow-up audit)

`install_pipeline_event_sink` in `supabase_persistence.py:904` already
routes every WARNING+ `runtime_logging.log_event` call to
`screenwire_pipeline_events`. Spot-check guidance for new code:

- **Always pair `except Exception`** with either `log_exception(...)` or
  `log_event(LOGGER, logging.ERROR, "<event>", ...)` so the sink picks
  it up. A bare `except: pass` (or just `print(...)`) doesn't.
- The 80+ `except Exception` blocks across `run_pipeline.py` /
  `handlers/*.py` / `graph/*.py` were spot-checked — phase entry /
  exit / critical asset writes all log via `log_exception`. The
  remaining bare-`pass` swallows are intentional (defensive cleanup
  after a primary error has already been logged).
- New checks: `git grep -n "except Exception:" -A 3` and ensure either
  `log_exception` or `log_event` appears in the next 3 lines, OR a
  comment justifies the silent swallow.

---

*Update this doc when a new observability surface lands (new table,
new dashboard tab, new log sink). Agents read this to decide where to
look before they touch production.*

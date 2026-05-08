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
| **Pre-sink fallback** | `events.jsonl` in the runtime artifact mirror until sink online | `events.jsonl` in the runtime artifact mirror until sink online |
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
4. **"What did this frame actually produce in the runtime artifact mirror?"** → `/data/projects/{project_id}/logs/...` on the Railway volume (shell in only when the SQL rows don't have the file path you need).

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

## 1.2 Phase-3 loop + dead-letter recovery vocabulary (2026-04-24)

Dedicated failure-cause + event vocabulary was added to close the
infinite-loop class of bug observed on `interknotted_*` between 08:59
and 09:11 UTC on 2026-04-24. When triaging a "Phase 3 stuck / restart
loop" ticket, grep these events first:

| Event | Emitted by | Meaning |
|---|---|---|
| `worker_job_dead_lettered` | `supabase_pipeline_worker._enforce_reclaim_policy_on_claim` | Worker's reclaim cap fired (`attempt_count >= WORKER_MAX_ATTEMPTS=5`). The job row now carries `payload.dead_lettered=true` and `payload.failure_cause='attempts_exhausted'`. |
| `worker_repeated_failure_detected` | `supabase_pipeline_worker._run_claimed_job_body` | The same stderr/stdout signature repeated before the breaker cap. Treat this as an early warning that the next retry is likely to quarantine or dead-letter unless the underlying traceback is fixed. |
| `worker_stale_revision_claim_released` | `supabase_pipeline_worker._release_stale_revision_claim` | A worker claimed a row dispatched by a different build revision and immediately requeued it. This protects live jobs from stale local/rolling-deploy workers; inspect `details.worker_revision` vs `details.dispatch_revision`. |
| `worker_phase_blocked` (via `details.failure_cause='phase_3_references_blocked'`) | `run_pipeline.block_phase` → worker classifier | Phase 3's reference-asset gate partial-checkpointed the run. `manifest.phases.phase_3.status='blocked'` with a `blockedReason` + `blockedDetails.reference_ready`/`reference_expected`. **UI must not auto-retry.** |
| `worker_hydrate_incomplete` | `supabase_persistence.hydrate_project_tree` + `supabase_pipeline_worker` pre-flight | Required scaffold (`project_manifest.json`, `source_files/onboarding_config.json`) failed to download, survived a logical-path retry, and was surfaced before the subprocess launched. The job is marked `status='error'` with `payload.failure_cause='worker_hydrate_incomplete'`. |
| `worker_job_failure_cleared` | `server.clear_worker_failure` endpoint | Operator called `POST /clear-failure`. Row now has `attempt_count=0`, `payload.dead_lettered` removed, and `payload.prior_failure_cause` stamped for audit. `/retry` is unblocked. |

### Failure-cause vocabulary — closed set

`payload.failure_cause` is a classified, closed vocabulary (see
`workers/supabase_pipeline_worker._classify_failure_cause`). Anything
outside this set should be treated as a bug:

- `attempts_exhausted` — reclaim-cap dead-letter (baseline).
- `phase_3_references_blocked` — Phase-3 partial checkpoint (exit 42).
- `worker_hydrate_incomplete` — pre-subprocess scaffold hydrate failed.
- `worker_exception` — supervisor-level crash (fallback bucket).
- `replicate_api`, `xai_api`, `pydantic_validation`, `subprocess_timeout`, `unknown` — pre-existing subprocess classifiers.

### Quick SQL for a Phase-3 loop incident

```sql
-- All Phase-3-loop-related events for a project, last 24h
select created_at, event, level, details->>'failure_cause' as failure_cause, message
from screenwire_pipeline_events
where project_id = '<project_id>'
  and created_at >= now() - interval '24 hours'
  and (
    event in ('worker_job_dead_lettered', 'worker_hydrate_incomplete', 'worker_job_failure_cleared')
    or (details->>'failure_cause') in (
      'phase_3_references_blocked',
      'worker_hydrate_incomplete',
      'attempts_exhausted'
    )
  )
order by created_at asc;

-- Is this project currently blocked (needs /clear-failure)?
select job_key, status, attempt_count,
       payload->>'dead_lettered' as dead_lettered,
       payload->>'failure_cause' as failure_cause,
       payload->>'dead_lettered_at' as dead_lettered_at
from screenwire_pipeline_jobs
where project_id = '<project_id>'
order by updated_at desc;
```

### Operator recovery path

See `AGENT_READ_HERE_FIRST/README.md` §"Phase-3 Loop & Dead-letter
Recovery" for the inspect → `POST /clear-failure` → `POST /retry`
sequence. The claim-RPC migration
`supabase/migrations/20260424093054_phase3_claim_rpc_dead_lettered_guard.sql`
enforces the `payload.dead_lettered=true` guard at the database so a
buggy client cannot re-claim a dead-lettered row by flipping status
alone.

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

### One-click debugging workflow — 15 seconds to root cause

Wave 2 shipped server-owned correlation IDs, W3C traceparent
propagation, and the Worker Overlay deep-link. The new drill:

1. **Click the failure card in the Worker Overlay UI.** Recent Failures
   strip (`WorkerOverlay.tsx`) shows live pipeline_events rows. Each row
   has a `correlation_id` badge with a deep-link to Grafana or Datadog.
   No manual ID hunting — click the badge.

2. **Auto-filtered dashboard opens (correlation_id + trace_id).** The
   badge link is a scoped Grafana/Datadog dashboard query that filters
   logs to your specific correlation_id (server-owned) AND the active
   OTel trace_id (from `CorrelationLogFilter`). Both services' events
   appear in one view with unified timestamps.

3. **For cross-service trace, click "View Trace".** If the `service_origin`
   is `web` but the failure signature (job hung, subprocess return code
   non-zero) points at the worker, the dashboard highlights the traced
   span chain. Click "View Trace" → Jaeger/Tempo jumps to the full
   distributed trace using the `traceparent` (W3C propagation):
   ```
   web [correlation_id X, trace_id A, span_id A1]
     ↓ payload.correlation_id + OTEL_TRACE_PARENT
   worker [correlation_id X, trace_id A, span_id A2]
   ```
   All three spans linked by the same trace_id. No timestamp guessing.

4. **If the trace is missing (pre-OTel job), fallback to SQL.** Some jobs
   were queued before the OTel wiring landed. The dashboard falls back
   to a Supabase query keyed on `correlation_id` alone:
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
   The `cid` value is now server-owned and stable across the entire
   session lifecycle (browser → gateway → job payload → worker → subprocess env).

**Target time budget:** 15 seconds from "I see a failure card in the UI"
to "I'm reading the exact line of Python that raised it" via the trace
visualization. The trace walks the exact call stack across services.

### DEPRECATED-2026-04-23: Manual grep operator guide (replaced by OTel workflow)

The pre-Wave-2 five-step grep drill is archived below for historical
reference. **SSH + grep is no longer the canonical path** — use the
one-click workflow and Grafana/Datadog dashboard instead. The old
method still works for boot-stage failures where the trace sink isn't
online yet, but for normal pipeline errors the OTel trace is faster and
more reliable.

**Old drill (60-second target, now obsolete):**

1. Pull the `correlation_id` from the SQL query (same as step 4 above).
2. Pick the Railway service by `origin` (`web` or `worker`).
3. Grep the raw logs using the CID:
   ```bash
   railway logs -s web    | grep <cid>
   railway logs -s worker | grep <cid>
   ```
4. Cross-service correlation: grep both services with the same ID.
5. Narrow to the exception line:
   ```bash
   railway logs -s worker -n 5000 | grep <cid> | \
     jq -r 'select(.exception) | .exception'
   ```

**When to still use this:** Boot-stage failures, container crash loops,
pre-sink import errors. The structured sink isn't online yet, so raw
Railway logs are the only source. The trace sink comes up after imports
complete; if your error happens during `import observability`, the
correlation_id is stamped into the JSON but OTel isn't initialized yet.
SSH + grep for those edge cases; everywhere else, use the UI badge link.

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

## 1.3.1 Server-owned trace IDs (Pillar 3.1)

> **Trust boundary, formalised.** Before 2026-04-24 a non-empty client
> `X-Correlation-ID` header was used verbatim as the authoritative trace
> ID. That made the header a trust boundary — a buggy or malicious
> client could collide IDs with a privileged session, smuggle arbitrary
> strings into the JSONB `details` column, or poison logs. The new
> contract: **the gateway owns the trace ID; the client header is a
> claim, never the source of truth.**

### What changed

| Surface | Before | After (Pillar 3.1) |
|---|---|---|
| `bind_correlation_id(client_value, "gateway")` | Used `client_value` verbatim if non-empty | Always mints a fresh server-side UUID4. Client value is recorded in `client_cid_claim_var` for debugging only. |
| `web_gateway.py` middleware | Read `x-correlation-id` header → bound it as authoritative cid | Reads header → passes as CLAIM to `bind_correlation_id`; the helper mints a server-owned UUID4 and ignores the claim. |
| `trace_fields()` | 3 keys: `correlation_id`, `service_origin`, `timestamp_utc` | Adds `traceparent` (W3C) and `client_cid_claim` (the original header value, never used as authoritative). |
| `CorrelationLogFilter` | Stamped `record.correlation_id` only | Also stamps `record.trace_id` and `record.span_id` from the active OpenTelemetry span. |
| Worker re-bind from job payload | `bind_correlation_id(payload_cid, "worker")` (would now be rejected!) | `bind_correlation_id(payload_cid, "worker", trusted=True)` — the kwarg is the server-internal escape hatch documenting that the value originated from a trusted Supabase write. |
| Subprocess env propagation | `SCREENWIRE_CORRELATION_ID` only | Also forwards `OTEL_TRACE_PARENT` so `run_pipeline.py` can rejoin the OTel trace tree. |

### OpenTelemetry plumbing

- `observability/otel_setup.py` exposes `configure_otel(service_name,
  service_version)` and `get_traceparent()`. Both are import-safe even
  when the optional `opentelemetry-*` packages are missing — the
  configure call returns `False` and the rest of the codebase keeps
  working with empty traceparent values.
- `web_gateway.py` calls `configure_otel("morpheuswire-gateway",
  RAILWAY_GIT_COMMIT_SHA or "dev")` immediately after `configure_logging`
  and before `install_correlation_log_filter`, so log records emitted
  during the very first request already carry trace_id / span_id.
- The FastAPI app is wrapped via `FastAPIInstrumentor.instrument_app(app)`
  so every route inherits an OTel span for the duration of the request.
- The exporter target follows the standard env var
  `OTEL_EXPORTER_OTLP_ENDPOINT`. When unset we still install the
  TracerProvider so the in-process trace context exists for log
  stamping; spans simply don't ship anywhere.

### Legacy-test escape hatch

Set `MORPHEUSWIRE_TRUST_CLIENT_CORRELATION_ID=1` in the environment to
re-enable the pre-3.1 "trust the client header" behaviour. This is for
end-to-end test fixtures only; it must NEVER be set in production.
The constant `graph.api.TRUST_CLIENT_CORRELATION_ID` reflects the env
flag at module import time.

### Propagation chain (server-owned)

```
browser ──(x-correlation-id header = CLAIM only)──▶ gateway
gateway ──(bind_correlation_id) mints UUID4 ──▶ correlation_id_var
                                            ─▶ client_cid_claim_var (for logging)
gateway ──(FastAPIInstrumentor span)──▶ active OTel span ──▶ traceparent
gateway ──(payload.correlation_id = server-owned)──▶ screenwire_pipeline_jobs
worker  ──(bind_correlation_id(..., trusted=True))──▶ ContextVar re-bound
worker  ──(SCREENWIRE_CORRELATION_ID + OTEL_TRACE_PARENT env)──▶ run_pipeline.py subprocess
```

### Phase-1 session-trace cache

`runtime/trace_cache.py` ships a tiny SQLite-backed cache
(`session_id → trace_id, traceparent`) at `runtime/trace_cache.db`.
Public API: `record_session_trace`, `lookup_session_trace`,
`purge_session`, `purge_expired`. **Best-effort only** — never gate a
critical path on a hit. Session-scoped TTL defaults to 1 hour.

### Phase-2 Redis upgrade path

The session-trace cache and the OTel span exporter both have shared-state
ambitions that SQLite cannot serve once we run multiple gateway replicas.
The follow-up infra ticket will:

1. Provision Redis (Railway add-on or external) and expose
   `MORPHEUSWIRE_REDIS_URL`.
2. Swap `runtime/trace_cache.py`'s SQLite implementation for a
   `redis-py` client. The public API
   (`record_session_trace` / `lookup_session_trace` / etc.) stays
   identical so callers don't change.
3. Stand up an OTel collector that the gateway and worker both export
   to via `OTEL_EXPORTER_OTLP_ENDPOINT`. Once it's live, the existing
   exporter wiring in `observability.otel_setup` will start shipping
   spans automatically — no code change required.

Until that ticket lands, in-process spans + the local SQLite cache are
sufficient for single-instance Railway deployments and for the operator
drill described in §1.3.

---

## 1.4 Application-level webhook alerts (Pillar 2.2B)

Critical events reach the team within seconds by posting directly from
the Python runtime to a Slack/Discord/PagerDuty webhook — no email
digest, no Railway dashboard poll, no Gmail filter delay. The alert
pipeline is a **parallel** signal to the structured `pipeline_events`
sink: every alert-firing site still writes its normal event row (for
SQL post-mortems), and **additionally** posts a one-line Slack-style
message so on-call sees the incident in real time.

### The dispatcher — `alerts.dispatch_alert`

```python
from alerts import dispatch_alert

await dispatch_alert(
    "ERROR",                       # level: CRITICAL / ERROR / WARNING / INFO
    "circuit_breaker_open",        # alert_type — stable machine identifier
    service_origin="web",          # or "worker"
    breaker_name="xai.chat",
    message="xAI returning 5xx at 12 req/min",
    dedupe_key="circuit_breaker_open:xai.chat",
)
```

**Fail-open at every layer** (mirrors `bin/start-service.sh`):

| Failure mode | Behaviour |
|---|---|
| `MORPHEUSWIRE_ALERTS_WEBHOOK_URL` unset | silent skip, DEBUG log |
| DNS failure / TCP reset | WARNING log, swallowed |
| 5s timeout | WARNING log, swallowed |
| Non-2xx response | WARNING log with status + body prefix |
| Generic exception in format / dedupe | WARNING log, swallowed |

A broken alert path **MUST NEVER** break the code path that fired it.
Every caller (circuit breaker listener, tierguard, stalled-project
sweep, worker failure hook) can `await dispatch_alert(...)` without a
`try/except` and trust the contract.

### Auto-stamped fields on every alert

| Field | Source |
|---|---|
| `correlation_id` | `graph.api.current_correlation_id()` — the active ContextVar |
| `service_origin` | kwarg, default `"web"` |
| `timestamp_utc` | ISO 8601 UTC at dispatch time |
| `host` | `socket.gethostname()` — which Railway replica fired |
| `level` / `alert_type` | caller args |

Operators jumping from a Slack ping back to the full trace follow the
§1.3 drill: grep Railway stdout for the `correlation_id` value shown
in the alert.

### Dedupe contract

`(alert_type, dedupe_key)` is cached in-process with a TTL of
`MORPHEUSWIRE_ALERTS_DEDUPE_TTL_SEC` (default **900s / 15 minutes**).
Within that window, a second call with the same key is suppressed; a
new key (different team, different project, different breaker) always
fires. Pass `dedupe_key=None` to skip dedupe entirely (used by
`worker_job_failed` where every distinct failure should be visible).

Cross-replica: dedupe is **per-process**. Two Railway workers firing
the same alert within the same window will both post. That's
intentional — a split-brain dedupe needs shared storage and the cost
isn't worth the noise reduction for this signal.

### Env knobs

```bash
MORPHEUSWIRE_ALERTS_WEBHOOK_URL=https://hooks.slack.com/services/T.../B.../...
MORPHEUSWIRE_ALERTS_DEDUPE_TTL_SEC=900
MORPHEUSWIRE_ALERTS_STALLED_SWEEP_INTERVAL_SEC=300
MORPHEUSWIRE_ALERTS_STALLED_THRESHOLD_MIN=10
SCREENWIRE_WORKER_STALE_RUNNING_REQUEUE_SECONDS=600
SCREENWIRE_WORKER_STUCK_PROGRESS_REQUEUE_SECONDS=600
SCREENWIRE_WORKER_STUCK_PROGRESS_PHASES=4,5,6
```

Hot-swap: the URL is re-read on every `dispatch_alert` call, so a
deploy-time env change takes effect without a restart.

### Integration sites

| Site | File | Alert type | Level |
|---|---|---|---|
| Gateway circuit-breaker `on_open` | `web_gateway.py` startup hook attaches `register_circuit_breaker_alerts` to every breaker in the process-wide registry | `circuit_breaker_open` | ERROR |
| Tierguard quota block | `tier_guard.py:check_team_quota` — when `allowed=False` | `tierguard_trip` | ERROR |
| Tierguard threshold crossing | `tier_guard.py:_maybe_emit_threshold_alert` — when usage ≥ `alert_threshold_percent` | `tierguard_threshold_crossed` | WARNING / ERROR |
| Stalled-project sweep | `web_gateway.py:_run_stalled_project_sweep_once` — running jobs > threshold_min with latest event level=error | `stalled_project` | ERROR |
| Worker job failed (wave 4) | `workers/supabase_pipeline_worker.py` — same event shape as the pipeline_events emit | `worker_job_failed` | ERROR |

### Pillar 2.4C — stalled-project sweep (Fix 5)

Background task launched from `web_gateway.py` startup. Every
`MORPHEUSWIRE_ALERTS_STALLED_SWEEP_INTERVAL_SEC` seconds (default 300):

1. Query `screenwire_pipeline_jobs` for rows with
   `status='running'` and `updated_at` older than
   `MORPHEUSWIRE_ALERTS_STALLED_THRESHOLD_MIN` (default 10 min).
2. For each, read the latest `screenwire_pipeline_events` row for the
   project. If `level='error'`, the pipeline is stuck after failing
   and will not self-recover → fire `stalled_project` alert.
3. Dedupe by `stalled:{project_id}:{job_key}` with the default 15-min
   TTL so the same stuck project does not alert every sweep.

Failure modes are all fail-open: Supabase unreachable → WARNING log,
next pass proceeds on cadence. The loop lives until the FastAPI
shutdown hook cancels `app.state.stalled_sweep_task`.

Worker recovery is separate from alerting. The queue worker requeues
orphaned `running` rows after
`SCREENWIRE_WORKER_STALE_RUNNING_REQUEUE_SECONDS` when the claiming
worker heartbeat is gone. It also watches semantic progress for phases in
`SCREENWIRE_WORKER_STUCK_PROGRESS_PHASES`; if progress, message, current
activity, and checkpoint counters are unchanged for
`SCREENWIRE_WORKER_STUCK_PROGRESS_REQUEUE_SECONDS`, the owning worker
terminates the child subprocess, syncs checkpoints, and requeues the job
so the next claim can hydrate and resume missing work.

### Verification checklist

- [ ] With `MORPHEUSWIRE_ALERTS_WEBHOOK_URL` unset, a forced circuit
      breaker open produces no webhook call and no exception.
- [ ] With the URL pointed at Slack, a forced breaker open posts a
      `circuit_breaker_open` message within 5 seconds.
- [ ] Two tierguard trips for the same `(team_id, reason)` within 15
      minutes produce one Slack post, not two.
- [ ] A stalled job (status=running, updated_at > 10 min ago, last
      event level=error) produces exactly one `stalled_project` alert
      per 15 minutes until it resolves.
- [ ] The alert's `correlation_id` field matches a value present in
      Railway stdout for the same time window.

### Adding a new alert site

1. `from alerts import dispatch_alert` at module top.
2. At the trip site, `await dispatch_alert(level, alert_type, ...)` —
   **do not** wrap in `try/except`; the dispatcher is fail-open by
   contract.
3. Pick a stable `alert_type` string (machine-readable, snake_case).
4. Pick a `dedupe_key` that identifies the specific incident (team id,
   project id, breaker name — not the timestamp).
5. Add the site to the **Integration sites** table above.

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

---

## 9. Centralized log aggregation (Task 3.2 — Pillar 3.2)

> **SSH + `grep` is now DEPRECATED for correlation-ID pivots.**  The
> deep-link badge in the Worker Overlay (see §9.3) takes operators
> directly to the right log line in under 5 seconds.  Use the badge
> first; fall back to `railway logs | grep <cid>` only when the
> aggregator is not yet configured.

### 9.1 MORPHEUSWIRE_LOG_AGGREGATOR env var

Set this in Railway (or locally in `.env`) to route structured JSON log
records to an external aggregator alongside the Railway stdout stream.
Supported values:

| Value | Behaviour |
|---|---|
| `stdout` (default / unset) | No-op passthrough.  Records reach Railway stdout via the existing `StreamHandler`; nothing additional is shipped. |
| `loki` | Batch-ships JSON log lines (every 2 s, up to 100 per batch) to the Loki HTTP push endpoint.  Reads `LOKI_PUSH_URL`; falls back to `OTEL_EXPORTER_OTLP_ENDPOINT` when unset. |
| `datadog` | Batch-ships JSON log objects to `DATADOG_INGEST_URL` with `DD-API-KEY` header from `DD_API_KEY`. |

Implementation: `observability/log_shipper.py` — `configure_log_shipping()`.
Wired into `runtime_logging.configure_logging()` automatically when the env
var is set; no other call sites needed.

**Fail-open guarantee**: If the aggregator endpoint is unreachable, times
out, or returns an error, the batch is discarded silently.  The worker
**never crashes** due to a shipper failure.  Railway stdout already holds
a copy of every record.

### 9.2 Correlation ID promotion in StructuredFormatter

`runtime_logging.StructuredFormatter` (Task 3.2) now promotes three
attributes stamped by `CorrelationLogFilter` (`graph/api.py`) to **top-level
JSON keys** in every log line:

| Key | Source | Example |
|---|---|---|
| `correlation_id` | `record.correlation_id` (set by `CorrelationLogFilter`) | `"a1b2c3d4…"` |
| `trace_id` | `record.trace_id` (OTel span, set by `CorrelationLogFilter`) | `"0a1b2c…"` |
| `span_id` | `record.span_id` (OTel span, set by `CorrelationLogFilter`) | `"f0e1d2…"` |

These keys are **NOT** inside the `fields` dict.  Log aggregators (Loki
label matchers, Datadog facets, Grafana Explore) can index them directly
without JSON path queries.

To verify from Railway stdout:
```bash
railway logs -s worker -n 1000 | grep '"correlation_id"' | head -5 | jq '.correlation_id'
```

### 9.3 Worker Overlay deep-link badge

Every failure row in the **Recent Failures** panel
(`WorkerOverlay.tsx:RecentFailuresPanel`) now renders:

- **CID badge** — clickable `cid:<first-8-chars>` link.  Opens a new tab
  to the configured log aggregator URL with `{cid}` substituted by the
  full `correlation_id`.
- **trace pill** — non-clickable `trace:<first-8-chars>` label shown when
  `trace_id` is present.

The deep-link URL template is set at build time via the Vite define:

```bash
MORPHEUSWIRE_LOG_DEEPLINK_TEMPLATE='https://grafana.internal/explore?cid={cid}'
```

Set this in Railway build env (not runtime env — it is stamped at build
time).  Default fallback: `https://grafana.internal/explore?cid={cid}`.

The server also promotes `correlation_id` and `trace_id` to **top-level
fields** in the `/api/projects/{id}/events` response (pulled from
`details` JSONB) so the UI can render the badge without parsing nested JSON.

### 9.4 getEventDetail API

`WorkersAPI.getEventDetail(projectId, eventId)` in `services/api.ts` fetches
`GET /api/projects/{project_id}/events/{event_id}` — returns the full event
row including the untruncated `details` JSONB.  Use this when the failure
card summary is insufficient and you need the complete trace bundle.

### 9.5 What SSH + grep still covers (edge cases)

- Boot-stage crashes before the structured sink is online.
- Raw `run_pipeline.py` subprocess stdout that predates OTel instrumentation.
- Situations where the aggregator is not yet configured.

In all other cases, the CID badge + Grafana Explore is faster.

---

*Update this doc when a new observability surface lands (new table,
new dashboard tab, new log sink). Agents read this to decide where to
look before they touch production.*

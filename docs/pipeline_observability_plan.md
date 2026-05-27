# Pipeline Observability Plan

> Where we are, where the blind spots are, and what to instrument next.
>
> Last updated: 2026-04-23

---

## 1. Current state

### What works today

| Surface | Coverage | How to access |
|---|---|---|
| `screenwire_pipeline_events` | WARNING+ from gateway, server, worker, handlers | Supabase SQL, `/api/projects/{id}/events`, UI "Recent Failures" strip |
| `screenwire_pipeline_jobs` | Queue state, progress %, status, cancel_requested, circuit_breaker JSON | `/api/projects/{id}/workers`, UI WorkerOverlay |
| Railway stdout | Boot crashes, subprocess stdout, worker claims | `railway logs -s {web\|worker}` |
| `/data/.../events.jsonl` | Per-project INFO+ telemetry (volume-only) | `railway ssh` |
| Admin Console | Usage, cost, quota alerts, token-level pricing | UI UsageHub, REST `/api/team/...` |
| `GET /version` | Live commit hash | Browser or curl |

### What we just shipped (Wave 1)

- **Marker scraping fix** — ANSI + label-prefix stripping restores progress counts in phases 3/4/5 UI.
- **Circuit breaker enhancement** — `total_count` + `distinct_signatures` thresholds quarantine churning failures (e.g. `MISSING_APPEARS_IN` with different cast×frame combos every retry).
- **Per-job timeout** — 30 min hard cap kills wedged subprocesses.
- **Mid-phase sync backoff** — Exponential backoff prevents sync-loop spam on transient Supabase failures.
- **Delete-before-cancel fix** — `_cascade_delete_project_state` now cancels jobs + stops backend before `rm -rf`.

---

## 2. Blind spots & pain points

### 2.1 Worker slot utilization is invisible

- The worker caps at 4 concurrent jobs (`SCREENWIRE_WORKER_MAX_CONCURRENT_JOBS`).
- There is **no metric** for: slots free, slots held by backoff, average queue depth, average wait time.
- A user sees "Queued" in the UI but cannot tell if the delay is 10 seconds or 10 minutes.

**Evidence:** In the 5-day window before Wave 1, 52.9 worker-hours were lost to failed `preproduction_build` retries. We only knew this because the Railway bill was high — not because an alert fired.

### 2.2 Frame-level progress is opaque

- Phase 3 (frame generation) and Phase 4 (video generation) emit `[CHECKPOINT]` markers per frame.
- The UI shows a progress bar, but if 3 of 24 frames fail, the operator must grep `events.jsonl` or Railway logs to find which ones.
- There is **no structured per-frame status table**.

### 2.3 Circuit breaker trips are quiet

- When the breaker quarantines a job, the user sees "error" in the UI with a generic message.
- There is **no `breaker_opened` event** emitted to `pipeline_events` (noted in OBJ-021 but not yet implemented).
- Operators cannot distinguish "xAI is down" from "my prompt is broken" without reading the job message.

### 2.4 Retry storms lack early warning

- `MISSING_APPEARS_IN` was retrying 42 times across 6 projects because `dialogue[].frame_id = null` blocked edge derivation.
- The cost burn ($10.43 of $10.63 = 98%) happened gradually — no alert fired at 50% or 80%.
- There is **no cost-velocity alert** ("you're spending 3× your normal daily rate").

### 2.5 Sidecar health is binary

- The gateway probes `/api/project/current` to decide if a backend is "ready".
- There is **no readiness metric** for: memory pressure, event-loop lag, graph mutation queue depth, last sync timestamp.
- A backend can be "running" but wedged (e.g. stuck in a `sync_project_tree` call) and the gateway won't reap it until the idle TTL fires.

### 2.6 Data quality issues are discovered reactively

- `dialogue[].frame_id = null` (42 rows) was found during a manual audit.
- `prop_frame_states` missing `screen_position` is common but unmeasured.
- There is **no data-quality dashboard** or periodic health check.

---

## 3. Proposed instrumentation

### Phase A — "What's happening right now?" (1-2 days)

#### A1. Worker slot gauge

Emit a heartbeat event from `supabase_pipeline_worker.py` every 30 seconds:

```json
{
  "event": "worker_heartbeat",
  "slots_total": 4,
  "slots_active": 2,
  "slots_backoff": 1,
  "slots_free": 1,
  "queue_depth": 7,
  "jobs_claimed_total": 124,
  "jobs_failed_total": 18
}
```

**Destination:** `screenwire_pipeline_events` + a lightweight in-memory gauge endpoint `GET /health/worker`.

**Value:** Immediate answer to "Why is my job queued?"

#### A2. Frame-level checkpoint table

New table `screenwire_frame_runs`:

| Column | Type | Notes |
|---|---|---|
| `frame_id` | text | FK to graph conceptually |
| `project_id` | text | |
| `job_key` | text | FK to `screenwire_pipeline_jobs` |
| `phase` | text | `frame_gen` / `video_gen` / `composite` |
| `status` | text | `pending` / `running` / `completed` / `failed` / `skipped` |
| `attempt` | int | Retry count |
| `provider` | text | `replicate` / `grok` / `xai` |
| `cost_usd` | numeric | Populated from `screenwire_token_usage` join |
| `started_at` | timestamptz | |
| `finished_at` | timestamptz | |
| `error_type` | text | Normalized error classifier |
| `payload` | jsonb | `{prompt_hash, seed, output_url}` |

**Writer:** `run_pipeline.py` checkpoint handler + worker marker parser.

**Value:** Click a frame in the UI → see its full retry history, cost, and error.

#### A3. Circuit breaker event

When a job is quarantined, emit:

```json
{
  "event": "circuit_breaker_quarantined",
  "project_id": "...",
  "job_key": "...",
  "reason": "10 total failures",
  "signature": "MISSING_APPEARS_IN...",
  "distinct_signatures": 5
}
```

**Value:** Operators can search `pipeline_events` for `circuit_breaker_quarantined` and immediately know it's a systemic issue, not a user error.

---

### Phase B — "Why did that happen?" (2-3 days)

#### B1. Cost-velocity alert

New RPC `screenwire_cost_velocity(team_id, window_hours)`:

```sql
SELECT
  sum(estimated_cost_usd) as cost_usd,
  count(DISTINCT project_id) as projects,
  count(*) as jobs
FROM screenwire_token_usage
WHERE created_at >= now() - interval '6 hours'
  AND team_id = $1;
```

**Alert rule:** If 6h cost > 2× the trailing 7-day average for that 6h window, insert a `screenwire_usage_alerts` row with `alert_kind = 'cost_velocity_spike'`.

**Value:** Catches retry storms before they burn the monthly budget.

#### B2. Job trace correlation

Every pipeline job should carry a `trace_id` (UUIDv4) that propagates through:
- `screenwire_pipeline_jobs.trace_id`
- `screenwire_pipeline_events.trace_id`
- `screenwire_token_usage.trace_id`
- `screenwire_frame_runs.trace_id`

**Value:** One query joins all surfaces for a single job's complete lifecycle.

#### B3. Worker failure signature rollup

New materialized view `screenwire_failure_signatures_24h`:

```sql
SELECT
  error_type,
  substring(signature from 1 for 32) as signature_prefix,
  count(*) as hits,
  count(DISTINCT project_id) as projects_affected,
  max(created_at) as last_seen
FROM screenwire_pipeline_events
WHERE level = 'error'
  AND created_at >= now() - interval '24 hours'
GROUP BY error_type, signature_prefix;
```

**Value:** Daily stand-up can read one table to see "MISSING_APPEARS_IN hit 18 projects yesterday — we need a parser fix."

---

### Phase C — "How healthy is the system?" (3-5 days)

#### C1. Sidecar health probe

Extend `GET /api/project/current` (or add `/healthz`) to return:

```json
{
  "status": "healthy",
  "last_workspace_sync_at": "2026-04-23T18:42:00Z",
  "graph_mutation_queue_depth": 0,
  "event_loop_lag_ms": 12,
  "memory_mb": 234,
  "uptime_seconds": 1842
}
```

**Gateway action:** If `last_workspace_sync_at` is > 60s stale, reap the backend early (don't wait for 15-min idle TTL).

#### C2. Data quality health check

Periodic task (every 6 hours or on-demand via `/bridge/health/data-quality`):

```sql
-- Dialogue nodes missing primary_visual_frame
SELECT project_id, count(*) as null_count
FROM screenwire_project_graph_snapshots
WHERE snapshot->'dialogue' @? '$.* ? (@.primary_visual_frame == null)'
GROUP BY project_id;

-- Props missing screen_position
SELECT project_id, count(*) as null_count
FROM screenwire_project_graph_snapshots
WHERE snapshot->'prop_frame_states' @? '$.* ? (@.screen_position == null)'
GROUP BY project_id;
```

**Output:** JSON report with `projects_affected`, `total_issues`, `issue_kind`.

**Value:** Find systemic data-quality regressions before they trigger retry storms.

#### C3. Queue position ETA

Enhance the queue-position computation in `server.py` to also return:

```json
{
  "position": 3,
  "estimated_wait_seconds": 180,
  "reason": "2 jobs running, 1 slot held by backoff cooldown"
}
```

**Calculation:** `estimated_wait_seconds = position * avg_job_duration_for_phase(phase)`. Fallback to `position * 300` if no historical data.

---

## 4. Alerting matrix

| Condition | Severity | Channel | Who acts |
|---|---|---|---|
| Circuit breaker quarantines a job | Warning | UI toast + `#morpheus-ops` Slack | Engineer investigates root cause |
| Cost velocity > 2× trailing average | Critical | UI banner + PagerDuty (off-hours) | On-call stops the runaway project |
| Worker heartbeat > 120s overdue | Critical | PagerDuty | On-call checks Railway worker service |
| Sidecar `last_workspace_sync_at` > 60s stale | Warning | UI toast | User refreshes; engineer if persistent |
| Data quality check finds > 10 null `primary_visual_frame` | Warning | `#morpheus-ops` Slack | Engineer runs backfill |
| Frame run failure rate > 30% in a project | Warning | UI banner on project | User checks prompt; engineer if widespread |
| Deploy failure (Railway email) | Info | `#morpheus-deploys` Slack | Engineer fixes build |

---

## 5. Dashboard wireframes

### Pipeline Ops Dashboard (new route `/ops` or standalone)

```
┌─────────────────────────────────────────────────────────────┐
│  MORPHEUS WIRE — Pipeline Ops          [refresh] [export]   │
├─────────────────────────────────────────────────────────────┤
│  WORKER          │  QUEUE           │  COST (24h)           │
│  ████░░░░ 2/4    │  7 queued        │  $12.40  ↑ 1.2×       │
│  1 backoff       │  avg wait 4m     │  vs $10.20 avg        │
├─────────────────────────────────────────────────────────────┤
│  ACTIVE JOBS                                                      │
│  Project    Phase        Progress  Runtime  Worker    Status      │
│  orchids    frame_gen    14/24    8m        worker-1  running     │
│  gambit     video_gen    3/8     12m       worker-2  running     │
│  sentinel   preprod      --      2m        worker-3  backoff     │
├─────────────────────────────────────────────────────────────┤
│  TOP FAILURE SIGNATURES (24h)                                 │
│  MISSING_APPEARS_IN  ━━━━━━━━━━━━━━━━  18 hits, 6 projects    │
│  SAFETY_FILTER       ━━━━━━            7 hits, 2 projects     │
│  REPLICATE_TIMEOUT   ━━━               5 hits, 3 projects     │
├─────────────────────────────────────────────────────────────┤
│  DATA QUALITY                                                 │
│  dialogue.frame_id=null  42 rows  6 projects  [backfill]      │
│  prop.screen_position=null  11 rows  2 projects  [backfill]   │
└─────────────────────────────────────────────────────────────┘
```

### Project-level Pipeline Trace (enhance existing UI)

Click a job in the WorkerOverlay → expand to show:

```
Job: preproduction_build (orchids)
Trace: a1b2c3d4-e5f6-7890-abcd-ef1234567890
├─ 18:00:00  claimed by worker-1
├─ 18:00:05  phase_2_started
├─ 18:02:14  ⚠️  MISSING_APPEARS_IN (frame f_003, cast_nova)
├─ 18:02:15  ⚠️  MISSING_APPEARS_IN (frame f_004, cast_nova)  ← distinct signature
├─ 18:04:30  ⚠️  MISSING_APPEARS_IN (frame f_007, cast_lyra)   ← distinct signature
├─ 18:04:31  🚫  CIRCUIT_BREAKER_QUARANTINED (5 distinct signatures)
└─ 18:04:32  job status: error

COST: $0.42  (xAI: 3 calls, Replicate: 0 calls)
```

---

## 6. Implementation order

| Priority | Item | Effort | Depends on |
|---|---|---|---|
| P0 | A1 Worker heartbeat + slot gauge | 2 hrs | None |
| P0 | A3 Circuit breaker event emission | 30 min | None (OBJ-021 follow-up) |
| P1 | A2 `screenwire_frame_runs` table + writer | 4 hrs | Schema migration |
| P1 | B1 Cost-velocity alert RPC + trigger | 3 hrs | `screenwire_token_usage` exists |
| P2 | B2 Trace ID propagation | 2 hrs | None |
| P2 | B3 Failure signature rollup view | 1 hr | None |
| P2 | C3 Queue ETA | 2 hrs | A1 (avg duration data) |
| P3 | C1 Sidecar health probe | 4 hrs | Gateway reaper logic |
| P3 | C2 Data quality health check | 3 hrs | JSONB path queries |
| P3 | Ops Dashboard frontend | 1-2 days | All P0-P2 backend items |

---

## 7. Acceptance criteria

1. An operator can open the Ops Dashboard and answer "Why is my job queued?" in < 5 seconds.
2. A cost-velocity spike triggers a Slack alert within 10 minutes of the threshold crossing.
3. A circuit breaker quarantine shows `circuit_breaker_quarantined` in the project's event stream with the reason (same-signature vs total-failures vs distinct-signatures).
4. Clicking a frame in the UI shows its full run history (attempts, costs, errors, output URLs).
5. The data quality health check runs every 6 hours and reports projects with > 10 null `primary_visual_frame` values.

---

*Update this plan when an item ships. Move shipped items to a "Shipped" section with commit references.*

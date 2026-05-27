# Admin Console v2 — Internal Operations Platform Spec

## 1. Vision

The current Admin Console is a read-only dashboard with static cards. It shows counts and lists but does not **detect**, **track**, **route**, or **resolve** problems. Admin Console v2 becomes the single pane of glass for the Morpheus Wire operations team — the place where bugs are found before users report them, where errors become tickets with owners, and where every project health metric is visible in one view.

## 2. Guiding Principles

1. **Detection > Display** — Don't just show data; surface anomalies, correlate failures, and auto-open tickets.
2. **Action > Awareness** — Every alert must have a resolution path: retry, heal, assign, or escalate.
3. **Full Stack > Frontend Only** — Track the database, workers, Replicate API, Supabase Storage, and Railway infra as first-class citizens.
4. **Historical > Snapshot** — Move from "what is happening now" to "what happened, why, and when will it happen again."

## 3. Module Redesign

### 3.1 Command Center (replaces Overview)

A unified health dashboard that rolls up:

- **Platform Pulse** — Active projects, jobs in flight, open tickets, unacknowledged alerts (existing, but enriched)
- **Anomaly Stream** — Real-time feed of detected anomalies with auto-grouping by root cause
- **Incident Banner** — Active incidents (manually declared or auto-detected from correlated errors)
- **On-Call Status** — Who is assigned to current open tickets

### 3.2 Projects Hub (enhanced)

Per-project deep dive:

- **Project Health Score** — A composite grade (A-F) based on: recent error rate, stuck job count, last successful phase, cost velocity, and user-reported issues
- **Phase Timeline** — Visual timeline of every phase transition with duration, errors, and retries
- **Live Job Inspector** — Real-time view into running jobs: current activity, worker host, last log line, ETA
- **Resource Map** — Links to all project artifacts: frames, clips, logs, graph snapshots, manifest versions

### 3.3 Error Ticketing Hub (new)

A full lightweight ticketing system built on `screenwire_pipeline_events`:

- **Auto-Ticket Creation** — Every `level=error` or `level=critical` pipeline event auto-creates a ticket if one does not already exist for the same `(project_id, error_signature)` pair
- **Ticket States** — `open` → `acknowledged` → `in_progress` → `resolved` → `verified_closed`
- **Assignment** — Tickets can be assigned to team members; unassigned tickets appear in a triage queue
- **Correlation** — Tickets link related events, previous occurrences, and affected projects
- **Resolution Playbooks** — Predefined resolution paths per error signature (e.g., "Retry job," "Heal project assets," "Escalate to engineering")

### 3.4 Observability Hub (enhanced)

- **Log Explorer** — Full-text search across pipeline stdout/stderr tails stored in `screenwire_pipeline_events`
- **Trace View** — Per-request distributed tracing across gateway → sidecar → worker → Replicate
- **Metrics Dashboards** — Time-series charts for: job duration by phase, Replicate success/fail rate, cost per project, worker CPU/memory, Supabase API latency
- **Client Error Ingestion** — Frontend Sentry-style error capture routed here

### 3.5 Worker & Infrastructure Hub (new)

- **Worker Fleet Map** — All active workers, their current job, health heartbeat, version, and host
- **Railway Metrics** — CPU, memory, disk, network for web and worker services (via Railway API)
- **Replicate API Health** — Model availability, queue depth, average prediction time, error rate by model
- **Supabase Health** — DB connection pool, Storage API latency, auth success rate

### 3.6 Cost & Usage Hub (existing, enhanced)

- Add **anomaly-driven cost alerts** — e.g., "Project X spend is 3× its 7-day average"
- Add **budget burn-down** — Projected monthly spend vs. budget

## 4. Backend Architecture

### 4.1 New Tables

```sql
-- Error tickets
CREATE TABLE screenwire_error_tickets (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  project_id text REFERENCES user_projects(id) ON DELETE SET NULL,
  team_id uuid REFERENCES teams(id) ON DELETE CASCADE,
  signature text NOT NULL,               -- circuit_breaker.signature or hash(error_type + message)
  title text NOT NULL,
  description text,
  level text NOT NULL CHECK (level IN ('warning', 'error', 'critical')),
  status text NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'acknowledged', 'in_progress', 'resolved', 'verified_closed')),
  assigned_to uuid REFERENCES auth.users(id) ON DELETE SET NULL,
  opened_by text NOT NULL DEFAULT 'system',
  opened_at timestamptz NOT NULL DEFAULT now(),
  acknowledged_at timestamptz,
  resolved_at timestamptz,
  resolution_note text,
  playbook_id text,
  related_event_ids uuid[],
  occurrence_count int NOT NULL DEFAULT 1,
  last_occurred_at timestamptz NOT NULL DEFAULT now(),
  metadata jsonb DEFAULT '{}',
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);

-- Ticket-event linkage
CREATE TABLE screenwire_error_ticket_events (
  ticket_id uuid REFERENCES screenwire_error_tickets(id) ON DELETE CASCADE,
  event_id uuid REFERENCES screenwire_pipeline_events(id) ON DELETE CASCADE,
  linked_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (ticket_id, event_id)
);

-- Worker fleet heartbeat
CREATE TABLE screenwire_worker_heartbeats (
  worker_name text PRIMARY KEY,
  host text,
  pid int,
  version text,
  current_job_id uuid,
  current_project_id text,
  current_phase int,
  current_activity text,
  last_heartbeat_at timestamptz NOT NULL DEFAULT now(),
  started_at timestamptz NOT NULL DEFAULT now(),
  metadata jsonb DEFAULT '{}'
);

-- Infrastructure metrics snapshots
CREATE TABLE screenwire_infra_snapshots (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  source text NOT NULL,                  -- 'railway', 'replicate', 'supabase'
  metric_name text NOT NULL,
  metric_value double precision NOT NULL,
  unit text,
  labels jsonb DEFAULT '{}',
  recorded_at timestamptz NOT NULL DEFAULT now()
);

-- Project health scores
CREATE TABLE screenwire_project_health_scores (
  project_id text PRIMARY KEY REFERENCES user_projects(id) ON DELETE CASCADE,
  overall_grade text NOT NULL CHECK (overall_grade IN ('A', 'B', 'C', 'D', 'F')),
  score_breakdown jsonb NOT NULL DEFAULT '{}',
  last_evaluation_at timestamptz NOT NULL DEFAULT now(),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);

-- Anomalies (persisted, not just in-memory)
CREATE TABLE screenwire_anomalies (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  anomaly_type text NOT NULL,
  severity text NOT NULL CHECK (severity IN ('info', 'warning', 'critical')),
  title text NOT NULL,
  description text,
  metric_name text,
  current_value double precision,
  expected_value double precision,
  deviation_sigma double precision,
  detected_at timestamptz NOT NULL DEFAULT now(),
  resolved_at timestamptz,
  ticket_id uuid REFERENCES screenwire_error_tickets(id) ON DELETE SET NULL,
  context jsonb DEFAULT '{}'
);
```

### 4.2 New API Endpoints

| Method | Path | Purpose |
|--------|------|---------|
| GET | `/api/team/{team_id}/command-center` | Unified platform health + incidents + anomaly stream |
| GET | `/api/team/{team_id}/tickets` | Paginated ticket list with filters |
| POST | `/api/team/{team_id}/tickets` | Manually create a ticket |
| GET | `/api/team/{team_id}/tickets/{ticket_id}` | Ticket detail with linked events |
| PATCH | `/api/team/{team_id}/tickets/{ticket_id}` | Update status, assignee, resolution note |
| POST | `/api/team/{team_id}/tickets/{ticket_id}/resolve` | Resolve with playbook action |
| GET | `/api/team/{team_id}/workers` | Worker fleet map |
| GET | `/api/team/{team_id}/workers/{worker_name}/logs` | Real-time log tail for a worker |
| GET | `/api/team/{team_id}/projects/{project_id}/health` | Project health score + breakdown |
| GET | `/api/team/{team_id}/projects/{project_id}/timeline` | Phase transition timeline |
| GET | `/api/team/{team_id}/projects/{project_id}/live-job` | Live inspector for current job |
| GET | `/api/team/{team_id}/infra/metrics` | Infrastructure metrics time series |
| GET | `/api/team/{team_id}/anomalies` | Detected anomalies |
| POST | `/api/team/{team_id}/anomalies/{id}/ack` | Acknowledge anomaly |
| POST | `/api/team/{team_id}/incidents` | Declare a manual incident |
| GET | `/api/team/{team_id}/incidents` | List incidents |

### 4.3 Auto-Ticket Engine

A background job (inline or worker) runs every 60 seconds:

1. Query `screenwire_pipeline_events` for `level IN ('error', 'critical')` created in the last 60s where no ticket exists for the `(project_id, signature)` pair.
2. Compute `signature` = `COALESCE(details->>'stderr_signature', details->>'failure_cause', MD5(error_type || ':' || message))`
3. If a ticket exists for the same `(project_id, signature)` and status is not `verified_closed`, increment `occurrence_count` and update `last_occurred_at`.
4. If no ticket exists, create one with:
   - `title` = `message` (truncated)
   - `description` = `details->>'stdout_tail_summary'` + `details->>'stderr_tail_summary'`
   - `playbook_id` = mapped from `failure_cause` (see playbook registry)
   - `related_event_ids` = `[event.id]`
5. Emit a notification (webhook or in-app) to on-call.

### 4.4 Playbook Registry

A JSON config (or small table) mapping `failure_cause` / `error_signature` to resolution actions:

```json
{
  "phase_6_video_generation_blocked": {
    "title": "Video generation produced 0 clips",
    "steps": [
      "Check worker logs for NameError or ValueError in run_pipeline.py",
      "If project_relative_path error: restart worker with latest revision",
      "If clips exist but graph rejected: run heal on video_clips dir",
      "Retry job from studio"
    ],
    "auto_action": "notify_engineering",
    "escalation_after_minutes": 30
  },
  "worker_hydrate_incomplete": {
    "title": "Project scaffold missing on worker",
    "steps": [
      "Trigger runtime backend spawn to rehydrate from cloud",
      "Verify project-assets bucket contains manifest and graph",
      "Retry job"
    ],
    "auto_action": "rehydrate_project"
  },
  "xai_api": {
    "title": "XAI / Replicate API failure",
    "steps": [
      "Check Replicate status page",
      "Verify API key quota",
      "Retry with exponential backoff"
    ],
    "auto_action": null,
    "escalation_after_minutes": 15
  }
}
```

### 4.5 Anomaly Detection Pipeline

Enhance `observability/anomaly_detector.py` to:

1. Run as a scheduled task every 5 minutes (inline worker or cron).
2. Query recent `screenwire_pipeline_jobs`, `screenwire_pipeline_events`, `screenwire_infra_snapshots`.
3. Detect:
   - **Job duration spike** — p95 duration per phase exceeds 2σ
   - **Zero-progress job** — `running` job with same `progress` for >10 min
   - **Error burst** — >3 errors with same signature in 15 min
   - **Cost velocity** — project spend >2× 7-day daily average
   - **Worker silence** — worker heartbeat >2 min stale
   - **Replicate queue depth** — average prediction wait time >5 min
4. Persist anomalies to `screenwire_anomalies`.
5. Auto-create ticket for `critical` anomalies.

### 4.6 Worker Heartbeat

Modify `workers/supabase_pipeline_worker.py` to:

1. Write a heartbeat row to `screenwire_worker_heartbeats` every 30 seconds.
2. Include: worker_name, host, current_job_id, current_phase, current_activity, version.
3. The gateway's `/api/team/{team_id}/workers` endpoint reads this table.

## 5. Frontend Changes

### 5.1 New Hubs

- **CommandCenterHub.tsx** — Replaces Overview with incident banners, anomaly stream, and on-call status
- **ErrorTicketingHub.tsx** — New: ticket list, detail view, assignment, resolution flow
- **WorkerFleetHub.tsx** — New: worker map, log tail, kill/restart actions
- **InfraMetricsHub.tsx** — New: Railway, Replicate, Supabase metric charts

### 5.2 Enhanced Hubs

- **OperationsHub.tsx** — Add live job inspector, project timeline, and direct ticket creation from events
- **ProjectsHub.tsx** — Add health score badge, last error tooltip, one-click ticket view
- **ObservabilityHub.tsx** — Add trace view, historical anomaly browser, metric charting

### 5.3 Shared Components

- `<TicketCard />` — Compact ticket summary with status, assignee, severity
- `<AnomalyBadge />` — Color-coded anomaly pill with sigma deviation
- `<LiveJobInspector />` — Real-time job status with current activity, last log line, ETA
- `<PhaseTimeline />` — Gantt-style phase transition chart per project
- `<HealthScoreRing />` — A-F grade with radial progress

## 6. Implementation Phases

### Phase 1 — Foundation (Week 1)
- Create new tables: `screenwire_error_tickets`, `screenwire_error_ticket_events`, `screenwire_worker_heartbeats`, `screenwire_anomalies`
- Build auto-ticket engine background task
- Add `/api/team/{team_id}/tickets*` endpoints
- Add worker heartbeat to `supabase_pipeline_worker.py`

### Phase 2 — Detection (Week 2)
- Enhance `anomaly_detector.py` with scheduled execution
- Add zero-progress job detection
- Add error-burst detection
- Add `/api/team/{team_id}/anomalies*` and `/api/team/{team_id}/command-center`

### Phase 3 — Visibility (Week 3)
- Build ErrorTicketingHub frontend
- Build CommandCenterHub frontend
- Wire live job inspector into OperationsHub
- Add project health score computation and display

### Phase 4 — Infrastructure (Week 4)
- Build WorkerFleetHub with heartbeat reading
- Build InfraMetricsHub with Railway/Replicate/Supabase data ingestion
- Add trace correlation across gateway → sidecar → worker
- Add playbook registry and resolution flow

## 7. Success Metrics

- **Mean Time to Detection (MTTD)** — Target: <5 minutes from error occurrence to ticket creation
- **Mean Time to Acknowledge (MTTA)** — Target: <30 minutes for critical tickets
- **Auto-ticket Coverage** — Target: 90% of `error`/`critical` pipeline events auto-ticketed
- **False Positive Rate** — Target: <10% of tickets are non-actionable
- **Console Usage** — Target: 100% of internal ops team uses Admin Console v2 as primary incident response tool

## 8. Risks & Mitigations

| Risk | Mitigation |
|------|------------|
| Auto-ticket noise | Deduplicate by `(project_id, signature)`; require 2+ occurrences before `critical` |
| Heartbeat table bloat | TTL old heartbeats (>24h) via scheduled cleanup |
| Performance on large event tables | Add partial indexes on `(project_id, level, created_at)`; paginate aggressively |
| Railway API rate limits | Cache infra metrics for 60s; use backoff |
| Replicate API quota | Metric polling is read-only; no predictions triggered |

---

*Spec version: 1.0*
*Author: Agent (Kimi Code CLI)*
*Date: 2026-05-09*

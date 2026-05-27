# Admin Console v2 — Focused Operations Spec

## Scope

Strip all dashboard fluff. The console exists for one reason: **operators need to see what is broken, who is working on what, and what it costs.**

---

## 1. System Health (real, not decorative)

### What it shows
- **Service status board**: Gateway web, worker fleet, Replicate API, Supabase DB, Supabase Storage — each green/yellow/red with last checked timestamp
- **Worker fleet**: hostname, version, current project, current phase, last heartbeat age. Stale workers (>2 min) turn red.
- **Queue depth**: Running jobs, queued jobs, stuck jobs (running but no progress heartbeat for >10 min)
- **Error rate**: Errors per hour in the last 24h, by phase
- **Infrastructure**: Railway CPU/memory for web and worker services (cached 60s)

### Backend
- `screenwire_worker_heartbeats` table — written every 30s by `supabase_pipeline_worker.py`
- `/api/team/{team_id}/system-health` endpoint — reads heartbeats + pipeline_jobs + Railway API
- No charts. No sparklines. Just current state and trend arrows (↑ ↓ →).

---

## 2. Project Visibility

### Project list
A dense table, not cards:

| Project | Creator | Status | Progress | Assets | Last Activity | Actions |
|---|---|---|---|---|---|---|
| Gambit | thrivingnik@gmail.com | generating_video | 75% | 62 frames, 0 clips | 2m ago | View · Logs · Stop |
| Interknotted | thrivingnik@gmail.com | error | 86% | 38 clips, 0 bundles | 4h ago | View · Retry · Ticket |

- **Status** derives from `user_projects.status` + `screenwire_pipeline_jobs.status`
- **Progress** is the active job's `progress` or the project's `progress`
- **Last Activity** is `updated_at` of the most recent job or event
- **Actions** are contextual: Stop for running, Retry for error, View for all

### Project detail drill-down
Clicking a project opens a single-page view:

- **Header**: Project name, creator email, created date, current phase
- **Phase strip**: Visual indicator of phases 1-7 with current phase highlighted
- **Asset gallery**: Thumbnail grid of all generated assets from `screenwire_project_assets`
  - Cast composites, frame PNGs, video clips, props
  - Filterable by `asset_kind`
  - Click to open full-size in a lightbox
- **Job log**: Reverse-chronological list of all jobs for this project with status, message, worker, duration
- **Event log**: Reverse-chronological list of all pipeline events (errors, warnings, stuck detects)
- **Raw logs**: Expandable stdout/stderr tail from the most recent failed job (read from `screenwire_pipeline_events.details->>'stdout_tail_summary'`)

### Backend
- `/api/team/{team_id}/projects` — list with creator + progress + asset counts
- `/api/team/{team_id}/projects/{project_id}` — full detail with assets, jobs, events
- `/api/team/{team_id}/projects/{project_id}/assets` — paginated asset gallery

---

## 3. Member Management & Permissions

### What it shows
- **Internal team members** table: email, role, permissions checklist, granted by, expires at
- **Permission editor**: Toggle permissions per member (`view_directory`, `view_beta_news`, `manage_members`, `front_house`, `manage_projects`, `review_requests`)
- **Grant / revoke / extend**: Simple forms to add a member, change role, set expiry
- **Audit trail**: Who changed what permission and when

### What it does NOT show
- Beta signups (unless operator explicitly switches to "Requests" view)
- Trial invites
- External user directories

### Backend
- Existing `/api/team/{team_id}/members*` endpoints are sufficient
- Add `/api/team/{team_id}/members/{grant_id}/permissions` PATCH for granular toggles
- Add `screenwire_permission_audit_log` table if it does not exist:
  ```sql
  CREATE TABLE screenwire_permission_audit_log (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    team_id uuid REFERENCES teams(id) ON DELETE CASCADE,
    actor_email text NOT NULL,
    target_email text NOT NULL,
    action text NOT NULL, -- 'grant', 'revoke', 'role_change', 'permission_change'
    old_value jsonb,
    new_value jsonb,
    created_at timestamptz NOT NULL DEFAULT now()
  );
  ```

---

## 4. Cost Tracking

### What it shows
- **Project-level spend table**: per-project MTD cost, model breakdown, frame count, clip count
- **Team rollup**: total MTD, projected month-end, budget remaining (if set)
- **Model cost breakdown**: per-model spend (Replicate, xAI, ElevenLabs)
- **Infra cost**: Railway compute cost for web + worker services

### What it does NOT show
- Pretty charts. Just tables with sortable columns.
- Per-request latency distributions.

### Backend
- Existing `/api/team/{team_id}/infra-costs*` endpoints
- Enhance `/api/team/{team_id}/jobs` to include `cost_estimate` per job (if available in payload)
- New `/api/team/{team_id}/costs/projects` — aggregated from job payloads + infra-costs

---

## 5. News & More — Post Management

### What it shows
- **Post list**: title, author, publish status, publish date, last edited
- **Editor**: Full markdown editor with live preview for creating/editing posts
- **Scheduling**: Draft → Schedule → Published → Archived workflow
- **Preview**: Render post exactly as a member sees it
- **Categories**: Release notes, access updates, project help, system status

### What it replaces
- The current static "News & More" page that requires code changes to update.

### Backend
- Existing `screenwire_news_more_posts` table (or create if missing):
  ```sql
  CREATE TABLE screenwire_news_more_posts (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    team_id uuid REFERENCES teams(id) ON DELETE CASCADE,
    title text NOT NULL,
    slug text NOT NULL,
    author_email text NOT NULL,
    body text NOT NULL,
    category text NOT NULL DEFAULT 'general',
    status text NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'scheduled', 'published', 'archived')),
    scheduled_at timestamptz,
    published_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
  );
  ```
- CRUD endpoints under `/api/team/{team_id}/news-more-posts*`

---

## 6. IT Support Level Operations & Logging

### Operations log
A single, dense, filterable log view — the place an IT person lives:

- **All pipeline events** for all projects: timestamp, project, event type, level, message, worker
- **All job state changes**: queued → running → complete/error with timestamps
- **All worker heartbeats**: worker comes online, goes stale, recovers
- **All system alerts**: Replicate downtime, Supabase latency spikes, Railway OOM kills
- **All user actions**: project created, job stopped, member granted access

### Filters
- Project (multi-select)
- Level (error, warning, info)
- Event type (job, worker, system, user)
- Time range (last hour, 24h, 7d, custom)
- Worker name
- Full-text search on message

### No aggregation
- Show raw events. Let the operator scroll and search.
- Export to CSV/JSON for external analysis.

### Backend
- Unified read from `screenwire_pipeline_events` + `screenwire_worker_heartbeats` + `screenwire_permission_audit_log`
- `/api/team/{team_id}/operations-log` endpoint with heavy pagination (limit 500)
- Add composite index: `(team_id, created_at DESC, level)`

---

## UI Structure (single sidebar, no nesting)

```
Admin Console
├── System Health
├── Projects
├── Members
├── Costs
├── News & Posts
└── Operations Log
```

Each page is a single dense table or form. No overview dashboard. No summary cards. No charts. Click into a project from any page and see the same project detail view everywhere.

---

## Database Changes (minimal)

```sql
-- Worker heartbeats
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
  started_at timestamptz NOT NULL DEFAULT now()
);

-- Permission audit
CREATE TABLE screenwire_permission_audit_log (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  team_id uuid REFERENCES teams(id) ON DELETE CASCADE,
  actor_email text NOT NULL,
  target_email text NOT NULL,
  action text NOT NULL,
  old_value jsonb,
  new_value jsonb,
  created_at timestamptz NOT NULL DEFAULT now()
);

-- News posts (if missing)
CREATE TABLE IF NOT EXISTS screenwire_news_more_posts (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  team_id uuid REFERENCES teams(id) ON DELETE CASCADE,
  title text NOT NULL,
  slug text NOT NULL,
  author_email text NOT NULL,
  body text NOT NULL,
  category text NOT NULL DEFAULT 'general',
  status text NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'scheduled', 'published', 'archived')),
  scheduled_at timestamptz,
  published_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);
```

---

## Implementation Order

1. **Worker heartbeats** — add to `supabase_pipeline_worker.py`, create table
2. **Operations Log** — unified endpoint, frontend table with filters
3. **Project visibility** — enhanced project list + detail view + asset gallery
4. **System Health** — worker fleet + service status board
5. **Member management** — permission audit log + granular toggles
6. **Cost tracking** — project-level aggregation table
7. **News & Posts** — CRUD + editor + preview

---

*Spec version: 1.0 — focused*
*Date: 2026-05-09*

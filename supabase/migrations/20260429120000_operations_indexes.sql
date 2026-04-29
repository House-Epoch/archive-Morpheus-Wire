-- Operations Center indexes
-- Lightweight composite indexes for the batched /operations/snapshot endpoint.
-- These keep the single round-trip fast even as project/job/event volumes grow.

-- Fast job-stats aggregation per project (total/running/queued/error counts)
CREATE INDEX IF NOT EXISTS idx_pipeline_jobs_project_status_updated
  ON screenwire_pipeline_jobs (project_id, status, updated_at DESC);

-- Fast recent-error queries per project
CREATE INDEX IF NOT EXISTS idx_pipeline_events_project_level_created
  ON screenwire_pipeline_events (project_id, level, created_at DESC);

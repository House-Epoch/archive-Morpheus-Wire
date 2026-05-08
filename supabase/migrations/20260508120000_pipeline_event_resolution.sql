-- Resolution + dedup columns on screenwire_pipeline_events.
--
-- Resolution lets the staff Team Console mark an error as fixed (with the
-- staff email + a free-form note) or reopen one whose root cause came back.
-- Without these the errors panel could only display rows; admins had to
-- track resolution state in a separate doc, which drifts.
--
-- Dedup columns (repeat_count / last_seen_at / dedup_key) are populated by
-- the runtime_logging dedup sink, which collapses N identical warning+
-- emissions inside a sliding window into a single row + counter. Same
-- read shape, much less noise — and the partial index on dedup_key keeps
-- "find the existing aggregate for this signature" cheap on insert.

alter table public.screenwire_pipeline_events
    add column if not exists resolved_at      timestamptz,
    add column if not exists resolved_by      text,
    add column if not exists resolution_note  text,
    add column if not exists repeat_count     integer not null default 1,
    add column if not exists last_seen_at     timestamptz,
    add column if not exists dedup_key        text;

-- Backfill last_seen_at so historical rows show up in "last seen" UI.
update public.screenwire_pipeline_events
   set last_seen_at = created_at
 where last_seen_at is null;

-- Unresolved-error fast path: the Team Console hits this constantly when
-- it asks "open errors in the last 24h".
create index if not exists idx_screenwire_pipeline_events_unresolved
    on public.screenwire_pipeline_events (project_id, created_at desc)
    where resolved_at is null
      and level in ('error', 'critical');

-- Dedup lookup: the sink does a "find recent open aggregate with this key"
-- before deciding to insert vs. increment. Bound by created_at desc and
-- the partial filter so it stays small even on hot projects.
create index if not exists idx_screenwire_pipeline_events_dedup
    on public.screenwire_pipeline_events (dedup_key, created_at desc)
    where dedup_key is not null;

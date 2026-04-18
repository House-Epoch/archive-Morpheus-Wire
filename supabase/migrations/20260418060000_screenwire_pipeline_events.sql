-- Append-only observability log for every structured pipeline / worker /
-- handler event. This is the SQL-queryable counterpart to the per-project
-- logs/telemetry/events.jsonl file — one row per event so the UI and ops
-- can ask "last 50 errors across all projects" or "why did this project
-- fail in Phase 2" without grepping Railway stdout or curl'ing Supabase
-- Storage one project at a time.
--
-- The Python write-through in runtime_logging + the worker's JobProgressState
-- + pipeline emit_event all feed this table. Bounded by a per-project row
-- cap (see purge trigger) so a hot project can't blow out the table.
create table if not exists public.screenwire_pipeline_events (
    id           uuid primary key default gen_random_uuid(),
    project_id   text not null,
    job_key      text,
    run_id       text,
    phase        text,
    stage        text,
    event        text not null,
    level        text not null default 'info',
    kind         text,
    item_id      text,
    message      text,
    error_type   text,
    details      jsonb not null default '{}'::jsonb,
    created_at   timestamptz not null default now()
);

create index if not exists idx_screenwire_pipeline_events_project_created
    on public.screenwire_pipeline_events (project_id, created_at desc);
create index if not exists idx_screenwire_pipeline_events_level_created
    on public.screenwire_pipeline_events (level, created_at desc)
    where level in ('warning', 'error', 'critical');
create index if not exists idx_screenwire_pipeline_events_event_created
    on public.screenwire_pipeline_events (event, created_at desc);
create index if not exists idx_screenwire_pipeline_events_run_created
    on public.screenwire_pipeline_events (run_id, created_at desc)
    where run_id is not null;

-- Level check so typos don't slip through and poison the filter index.
alter table public.screenwire_pipeline_events drop constraint if exists screenwire_pipeline_events_level_check;
alter table public.screenwire_pipeline_events add constraint screenwire_pipeline_events_level_check
    check (level in ('debug', 'info', 'warning', 'error', 'critical'));

-- Bounded retention per project. 2000 rows covers ~5 deep pipeline runs
-- with per-asset checkpointing; older rows are discarded on insert. This
-- keeps the table linear in "active projects" rather than "total lifetime
-- pipeline runs" and avoids the need for a cron vacuum job.
create or replace function public.trim_screenwire_pipeline_events()
returns trigger
language plpgsql
security definer
as $$
declare
    row_cap constant integer := 2000;
begin
    delete from public.screenwire_pipeline_events
    where id in (
        select id from public.screenwire_pipeline_events
        where project_id = new.project_id
        order by created_at desc
        offset row_cap
    );
    return new;
end;
$$;

drop trigger if exists trim_screenwire_pipeline_events_trigger on public.screenwire_pipeline_events;
create trigger trim_screenwire_pipeline_events_trigger
    after insert on public.screenwire_pipeline_events
    for each row execute function public.trim_screenwire_pipeline_events();

-- RLS: service role writes + reads everything (workers, web gateway).
-- Authenticated users can read only events for projects they own. The
-- user_projects membership check is identical to what screenwire_pipeline_jobs
-- uses so the UI gets the same scoping.
alter table public.screenwire_pipeline_events enable row level security;

drop policy if exists screenwire_pipeline_events_service_role_all on public.screenwire_pipeline_events;
create policy screenwire_pipeline_events_service_role_all
    on public.screenwire_pipeline_events
    for all
    to service_role
    using (true)
    with check (true);

drop policy if exists screenwire_pipeline_events_owner_read on public.screenwire_pipeline_events;
create policy screenwire_pipeline_events_owner_read
    on public.screenwire_pipeline_events
    for select
    to authenticated
    using (
        exists (
            select 1
            from public.user_projects up
            where up.id = screenwire_pipeline_events.project_id
              and up.owner_user_id = auth.uid()
        )
    );

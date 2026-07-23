-- Staff-only private Broadcast invalidations for the operations console.
-- Browser clients receive minimal invalidations and then re-fetch through the
-- authenticated Admin API. Raw Postgres Changes replication is not enabled.

drop policy if exists mw_staff_pipeline_broadcast_read on realtime.messages;
create policy mw_staff_pipeline_broadcast_read
  on realtime.messages
  for select
  to authenticated
  using (
    realtime.topic() = 'staff:pipeline'
    and public.current_app_role() in ('super_admin', 'admin', 'promoter')
  );

create or replace function public.broadcast_mw_pipeline_job_invalidation()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
begin
  perform realtime.send(
    jsonb_build_object(
      'kind', 'job',
      'operation', tg_op,
      'projectId', new.project_id,
      'jobKey', new.job_key,
      'status', new.status,
      'activePhase', new.active_phase,
      'progress', new.progress,
      'updatedAt', new.updated_at
    ),
    'pipeline_job_changed',
    'staff:pipeline',
    true
  );
  return new;
end;
$$;

create or replace function public.broadcast_mw_pipeline_event_invalidation()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
begin
  perform realtime.send(
    jsonb_build_object(
      'kind', 'event',
      'projectId', new.project_id,
      'eventId', new.id,
      'event', new.event,
      'level', new.level,
      'stage', new.stage,
      'createdAt', new.created_at
    ),
    'pipeline_event_created',
    'staff:pipeline',
    true
  );
  return new;
end;
$$;

revoke all on function public.broadcast_mw_pipeline_job_invalidation() from public;
revoke all on function public.broadcast_mw_pipeline_event_invalidation() from public;

drop trigger if exists mw_broadcast_pipeline_job_invalidation
  on public.morpheuswire_pipeline_jobs;
create trigger mw_broadcast_pipeline_job_invalidation
  after insert or update of status, active_phase, progress, message, updated_at
  on public.morpheuswire_pipeline_jobs
  for each row execute function public.broadcast_mw_pipeline_job_invalidation();

drop trigger if exists mw_broadcast_pipeline_event_invalidation
  on public.morpheuswire_pipeline_events;
create trigger mw_broadcast_pipeline_event_invalidation
  after insert on public.morpheuswire_pipeline_events
  for each row execute function public.broadcast_mw_pipeline_event_invalidation();

create or replace function public.morpheuswire_publish_staff_outbox_event(p_event_id uuid)
returns boolean
language plpgsql
security definer
set search_path = ''
as $$
declare
  queued public.morpheuswire_outbox_events%rowtype;
begin
  select * into queued
  from public.morpheuswire_outbox_events
  where id = p_event_id and published_at is null
  for update skip locked;
  if not found then
    return false;
  end if;

  perform realtime.send(
    jsonb_build_object(
      'kind', 'outbox',
      'outboxEventId', queued.id,
      'runId', queued.run_id,
      'stageKey', queued.stage_key,
      'eventType', queued.event_type,
      'createdAt', queued.created_at
    ),
    'pipeline_outbox_published',
    'staff:pipeline',
    true
  );
  update public.morpheuswire_outbox_events
  set published_at = timezone('utc', now())
  where id = queued.id;
  return true;
end;
$$;

revoke all on function public.morpheuswire_publish_staff_outbox_event(uuid) from public;
grant execute on function public.morpheuswire_publish_staff_outbox_event(uuid) to service_role;

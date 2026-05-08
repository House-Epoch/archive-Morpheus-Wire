-- Preserve queue dispatch metadata when older workers replace the progress
-- payload wholesale. Revision/target routing must survive every non-queued
-- update so stale-claim guards and operator-scoped rebuilds stay intact.

create or replace function public.screenwire_preserve_pipeline_job_payload_metadata()
returns trigger
language plpgsql
as $$
declare
  payload_key text;
  preserved jsonb := '{}'::jsonb;
begin
  if tg_op <> 'UPDATE' then
    return new;
  end if;

  if coalesce(new.status, '') = 'queued' then
    return new;
  end if;

  if old.payload is null or new.payload is null then
    return new;
  end if;

  foreach payload_key in array array[
    'correlation_id',
    'correlationId',
    'dispatch_revision',
    'dispatchRevision',
    'required_worker_revision',
    'requiredWorkerRevision',
    'worker_origin',
    'workerOrigin',
    'target_frames',
    'targetFrames',
    'operator_patch',
    'operatorPatch',
    'rebuild_source',
    'rebuildSource'
  ]
  loop
    if old.payload ? payload_key and not new.payload ? payload_key then
      preserved := jsonb_set(preserved, array[payload_key], old.payload -> payload_key, true);
    end if;
  end loop;

  if preserved <> '{}'::jsonb then
    new.payload := preserved || new.payload;
  end if;

  return new;
end;
$$;

drop trigger if exists preserve_pipeline_job_payload_metadata on public.screenwire_pipeline_jobs;

create trigger preserve_pipeline_job_payload_metadata
before update of payload, status on public.screenwire_pipeline_jobs
for each row
execute function public.screenwire_preserve_pipeline_job_payload_metadata();

begin;

-- A paused job can still hold an admitted command outside the queued/running
-- scope of the preceding identity guard. An active job's primary key was also
-- outside that guard: changing it would orphan the admitted outbox receipt.
create function public.morpheuswire_guard_paused_admitted_identity()
returns trigger language plpgsql security definer set search_path=public,pg_temp as $$
begin
  if old.status='paused' then
    if new.id is not distinct from old.id
      and new.project_id is not distinct from old.project_id
      and new.owner_user_id is not distinct from old.owner_user_id
      and new.job_key is not distinct from old.job_key
      and new.payload->'approval_authority' is not distinct from
        old.payload->'approval_authority' then
      return new;
    end if;
  elsif old.status in ('queued','running') then
    if new.id is not distinct from old.id then return new; end if;
  else
    return new;
  end if;
  -- The job row is already locked. Use the same nonwaiting project advisory
  -- namespace as admission and withdrawal before reading its old intent.
  if not pg_try_advisory_xact_lock(hashtextextended(old.project_id,0)) then
    raise exception 'approval_authority_busy' using errcode='40001';
  end if;
  perform 1 from public.morpheuswire_checkpoint_dispatch_outbox outbox
    where outbox.project_id=old.project_id and outbox.job_id=old.id
      and outbox.state='admitted' for share;
  if found then
    if old.status='paused' then
      raise exception 'approval_paused_admission_identity_immutable' using errcode='23514';
    end if;
    raise exception 'approval_admitted_job_id_immutable' using errcode='23514';
  end if;
  return new;
end; $$;
revoke all on function public.morpheuswire_guard_paused_admitted_identity()
  from public,anon,authenticated,service_role;
create trigger aaa_approval_admitted_paused_identity_guard
  before update on public.morpheuswire_pipeline_jobs
  for each row execute function public.morpheuswire_guard_paused_admitted_identity();

commit;

begin;

-- Narrow predecessor checks for the existing canonical admission and paid
-- submission guards. The earlier authority migration remains immutable.
create function public.morpheuswire_approval_revision_is_bigint(p_authority jsonb)
returns boolean language plpgsql immutable set search_path=public,pg_temp as $$
declare revision_text text;
begin
  revision_text:=p_authority->>'revision';
  if revision_text is null or revision_text !~ '^[0-9]+$' then return false; end if;
  if length(revision_text)>19 then return false; end if;
  return revision_text::numeric<=9223372036854775807::numeric;
end; $$;
revoke all on function public.morpheuswire_approval_revision_is_bigint(jsonb)
  from public,anon,authenticated,service_role;

create function public.morpheuswire_guard_approval_job_identity_revision()
returns trigger language plpgsql security definer set search_path=public,pg_temp as $$
declare project_owner uuid; gate_consuming boolean; admission_event boolean;
  owner_mutation boolean:=false; authority_mutation boolean:=false;
  key_mutation boolean:=false; project_mutation boolean:=false;
begin
  if tg_op='INSERT' and new.job_key in ('production_stop','stop','cancel','atom_outline') then
    return new;
  end if;
  if tg_op='UPDATE' and new.job_key in ('production_stop','stop','cancel','atom_outline')
    and old.job_key in ('production_stop','stop','cancel','atom_outline') then
    return new;
  end if;
  gate_consuming:=new.job_key in ('preproduction_build','reference_build',
    'script_generation','frame_generation','production_prepare','page_generation',
    'video_generation','export') or new.payload ? 'approval_authority';
  if tg_op='UPDATE' then
    gate_consuming:=gate_consuming or old.job_key in ('preproduction_build','reference_build',
      'script_generation','frame_generation','production_prepare','page_generation',
      'video_generation','export') or old.payload ? 'approval_authority';
    admission_event:=new.status in ('queued','running') and (
      old.status is distinct from new.status or
      (old.status='queued' and old.cancel_requested and new.status='queued'
        and not new.cancel_requested));
    owner_mutation:=old.status in ('queued','running')
      and new.owner_user_id is distinct from old.owner_user_id;
    key_mutation:=old.status in ('queued','running')
      and new.job_key is distinct from old.job_key;
    project_mutation:=old.status in ('queued','running')
      and new.project_id is distinct from old.project_id;
    authority_mutation:=new.status in ('queued','running')
      and old.status in ('queued','running')
      and old.payload->'approval_authority' is distinct from new.payload->'approval_authority';
  else
    admission_event:=new.status in ('queued','running');
  end if;
  if not gate_consuming or not (admission_event or owner_mutation or authority_mutation
    or key_mutation or project_mutation) then
    return new;
  end if;
  -- Existing claim/transition writers hold the job row first. A nonwaiting
  -- advisory acquisition preserves withdrawal precedence without inversion.
  if not pg_try_advisory_xact_lock(hashtextextended(new.project_id,0)) then
    raise exception 'approval_authority_busy' using errcode='40001';
  end if;
  select owner_user_id into project_owner from public.user_projects
    where id=new.project_id for share;
  if not found or new.owner_user_id is distinct from project_owner then
    raise exception 'approval_job_owner_mismatch' using errcode='42501';
  end if;
  if owner_mutation then
    raise exception 'approval_job_owner_immutable' using errcode='23514';
  end if;
  if key_mutation then
    raise exception 'approval_job_key_immutable' using errcode='23514';
  end if;
  if project_mutation then
    raise exception 'approval_job_project_immutable' using errcode='23514';
  end if;
  if (admission_event or authority_mutation) and not
    public.morpheuswire_approval_revision_is_bigint(new.payload->'approval_authority') then
    raise exception 'approval_authority_revision_invalid' using errcode='23514';
  end if;
  return new;
end; $$;
revoke all on function public.morpheuswire_guard_approval_job_identity_revision()
  from public,anon,authenticated,service_role;
create trigger aaa_approval_job_identity_revision_guard
  before insert or update on public.morpheuswire_pipeline_jobs
  for each row execute function public.morpheuswire_guard_approval_job_identity_revision();

-- Old active rows may predate the admission guard. Paid submission must still
-- check ownership and the numeric bound before the frozen guard casts it.
create function public.morpheuswire_guard_approval_paid_identity_revision()
returns trigger language plpgsql security definer set search_path=public,pg_temp as $$
declare job public.morpheuswire_pipeline_jobs%rowtype; project_owner uuid;
begin
  if old.status<>'reserved' or new.status<>'submitting' then return new; end if;
  if new.job_id is null then return new; end if;
  select * into job from public.morpheuswire_pipeline_jobs where id=new.job_id for share nowait;
  if not found then return new; end if;
  if not pg_try_advisory_xact_lock(hashtextextended(job.project_id,0)) then
    raise exception 'approval_authority_busy' using errcode='40001';
  end if;
  select owner_user_id into project_owner from public.user_projects
    where id=job.project_id for share;
  if not found or job.owner_user_id is distinct from project_owner then
    raise exception 'approval_paid_job_owner_mismatch' using errcode='42501';
  end if;
  if not public.morpheuswire_approval_revision_is_bigint(job.payload->'approval_authority') then
    raise exception 'approval_paid_revision_invalid' using errcode='23514';
  end if;
  return new;
end; $$;
revoke all on function public.morpheuswire_guard_approval_paid_identity_revision()
  from public,anon,authenticated,service_role;
create trigger aaa_approval_paid_identity_revision_guard
  before update of status on public.morpheuswire_production_attempts
  for each row execute function public.morpheuswire_guard_approval_paid_identity_revision();

-- The frozen projection guard's marker is caller-settable. An invoker trigger
-- additionally requires execution inside the canonical definer's owner role;
-- a service-role PATCH cannot gain that role by setting the marker itself.
create function public.morpheuswire_guard_approval_projection_caller()
returns trigger language plpgsql security invoker set search_path=public,pg_temp as $$
declare command_owner name;
begin
  if row(new.approval_revision,new.approval_withdrawal_revision,
    new.skeleton_approved_at,new.pre_assets_approved_at,new.references_approved_at,
    new.script_approved_at,new.timeline_approved_at,new.video_approved_at)
    is not distinct from
    row(old.approval_revision,old.approval_withdrawal_revision,
    old.skeleton_approved_at,old.pre_assets_approved_at,old.references_approved_at,
    old.script_approved_at,old.timeline_approved_at,old.video_approved_at)
    and (old.approval_revision=0 or new.current_gate is not distinct from old.current_gate) then
    return new;
  end if;
  select r.rolname into command_owner from pg_catalog.pg_proc p
    join pg_catalog.pg_roles r on r.oid=p.proowner
    where p.oid='public.morpheuswire_checkpoint_command(text,uuid,uuid,text,text,bigint,jsonb)'::regprocedure;
  if current_user is distinct from command_owner
    or current_setting('morpheuswire.approval_command',true) is distinct from 'on' then
    raise exception 'approval_command_required' using errcode='42501';
  end if;
  return new;
end; $$;
revoke all on function public.morpheuswire_guard_approval_projection_caller()
  from public,anon,authenticated,service_role;
create trigger aaa_approval_projection_caller_guard
  before update on public.user_projects
  for each row execute function public.morpheuswire_guard_approval_projection_caller();

commit;

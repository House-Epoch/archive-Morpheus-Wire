-- Forward contract: Story Atom chronology is context; only a Frame Director
-- decision creates a durable production moment. No authored frame slot is
-- required to exist before this append.
begin;

create table if not exists public.morpheuswire_production_director_moments (
  id uuid primary key,
  run_id uuid not null references public.morpheuswire_production_budgets(id) on delete restrict,
  position bigint not null check (position > 0),
  chronology_context jsonb not null check (jsonb_typeof(chronology_context) = 'object'),
  decision_reference jsonb not null check (jsonb_typeof(decision_reference) = 'object'),
  generated_media_id uuid references public.morpheuswire_production_generated_media(id) on delete restrict,
  created_at timestamptz not null default now(),
  unique (run_id, position),
  unique (run_id, decision_reference)
);

alter table public.morpheuswire_production_director_moments enable row level security;
drop policy if exists director_moments_owner_read on public.morpheuswire_production_director_moments;
create policy director_moments_owner_read on public.morpheuswire_production_director_moments
  for select to authenticated using (exists (
    select 1 from public.morpheuswire_production_budgets b
    where b.id = run_id and b.owner_user_id = auth.uid()));

create or replace function public.morpheuswire_append_director_moment(
  p_run_id uuid, p_owner_user_id uuid, p_revision_stamp jsonb,
  p_position bigint, p_chronology_context jsonb, p_decision_reference jsonb,
  p_job_id uuid, p_fence_token uuid, p_fence_version bigint
) returns jsonb language plpgsql security invoker set search_path=public,pg_temp as $$
declare budget public.morpheuswire_production_budgets%rowtype; row public.morpheuswire_production_director_moments%rowtype;
begin
  if p_position is null or p_position < 1 or jsonb_typeof(p_chronology_context) is distinct from 'object'
     or jsonb_typeof(p_decision_reference) is distinct from 'object'
     or coalesce(p_decision_reference->>'decision_id','') = '' then
    raise exception 'director_moment_invalid';
  end if;
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id for update;
  if not found or budget.owner_user_id is distinct from p_owner_user_id then raise exception 'production_run_forbidden'; end if;
  if budget.state <> 'authorized' or budget.revision_stamp is distinct from p_revision_stamp then raise exception 'production_revision_or_state_conflict'; end if;
  perform 1 from public.morpheuswire_project_execution_fences
    where project_id=budget.project_id and status='held' and lease_token=p_fence_token
      and fence_version=p_fence_version and owner_job_id=p_job_id and expires_at>clock_timestamp() for share;
  if not found then raise exception 'production_stale_fence'; end if;
  insert into public.morpheuswire_production_director_moments
    (id,run_id,position,chronology_context,decision_reference)
    values (extensions.uuid_generate_v4(),p_run_id,p_position,p_chronology_context,p_decision_reference)
    on conflict (run_id,position) do update set position=excluded.position
    returning * into row;
  if row.id is null then
    select * into row from public.morpheuswire_production_director_moments
      where run_id=p_run_id and position=p_position;
  end if;
  return jsonb_build_object('id',row.id,'run_id',row.run_id,'position',row.position,
    'chronology_context',row.chronology_context,'decision_reference',row.decision_reference,
    'generated_media_id',row.generated_media_id);
end; $$;

revoke all on function public.morpheuswire_append_director_moment(uuid,uuid,jsonb,bigint,jsonb,jsonb,uuid,uuid,bigint) from public,anon,authenticated;
grant execute on function public.morpheuswire_append_director_moment(uuid,uuid,jsonb,bigint,jsonb,jsonb,uuid,uuid,bigint) to service_role;
commit;

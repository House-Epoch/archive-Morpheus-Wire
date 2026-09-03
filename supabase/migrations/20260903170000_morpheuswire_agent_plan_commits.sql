-- Durable Morpheus plan previews and atomic idempotency claims.

create table if not exists public.morpheuswire_agent_plans (
  preview_id text primary key,
  project_id text not null,
  owner_user_id text,
  request text not null default '',
  operations jsonb not null default '[]'::jsonb,
  impact jsonb not null default '{}'::jsonb,
  cost jsonb not null default '{}'::jsonb,
  status text not null default 'pending'
    check (status in ('pending', 'committing', 'complete')),
  idempotency_key text,
  result jsonb,
  created_at timestamptz not null default timezone('utc', now()),
  updated_at timestamptz not null default timezone('utc', now()),
  unique (project_id, idempotency_key)
);

create index if not exists morpheuswire_agent_plans_project_created_idx
  on public.morpheuswire_agent_plans (project_id, created_at desc);

alter table public.morpheuswire_agent_plans enable row level security;

drop policy if exists morpheuswire_agent_plans_service_role_all
  on public.morpheuswire_agent_plans;
create policy morpheuswire_agent_plans_service_role_all
  on public.morpheuswire_agent_plans
  for all
  using (auth.role() = 'service_role')
  with check (auth.role() = 'service_role');

create or replace function public.morpheuswire_claim_agent_plan_commit(
  p_preview_id text,
  p_project_id text,
  p_owner_user_id text,
  p_idempotency_key text
) returns jsonb
language plpgsql
security definer
set search_path = public
as $$
declare
  plan_row public.morpheuswire_agent_plans%rowtype;
begin
  if nullif(btrim(p_idempotency_key), '') is null
     or length(p_idempotency_key) > 200 then
    return jsonb_build_object('status', 'invalid_idempotency_key');
  end if;

  select * into plan_row
  from public.morpheuswire_agent_plans
  where preview_id = p_preview_id and project_id = p_project_id
  for update;

  if not found then
    return jsonb_build_object('status', 'missing');
  end if;
  if coalesce(plan_row.owner_user_id, '') <> coalesce(p_owner_user_id, '') then
    return jsonb_build_object('status', 'forbidden');
  end if;
  if plan_row.status = 'complete'
     and plan_row.idempotency_key = p_idempotency_key then
    return jsonb_build_object('status', 'replay', 'result', plan_row.result);
  end if;
  if plan_row.status = 'committing'
     and plan_row.idempotency_key = p_idempotency_key then
    return jsonb_build_object('status', 'in_progress');
  end if;
  if plan_row.status <> 'pending' then
    return jsonb_build_object('status', 'conflict');
  end if;

  update public.morpheuswire_agent_plans
  set status = 'committing',
      idempotency_key = p_idempotency_key,
      updated_at = timezone('utc', now())
  where preview_id = p_preview_id;
  return jsonb_build_object('status', 'claimed');
exception
  when unique_violation then
    return jsonb_build_object('status', 'conflict');
end;
$$;

revoke all on function public.morpheuswire_claim_agent_plan_commit(text, text, text, text)
  from public, anon, authenticated;
grant execute on function public.morpheuswire_claim_agent_plan_commit(text, text, text, text)
  to service_role;

comment on table public.morpheuswire_agent_plans is
  'Morpheus plan previews and commit results. Supabase is authoritative across requests and pods.';

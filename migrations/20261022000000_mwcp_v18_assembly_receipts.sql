begin;
-- Private, owner-scoped receipts for deterministic rendering. No provider approval or dispatch.
create table public.mwcp_assemblies (
 owner_user_id text not null,
 project_id text not null,
 workspace_id text not null,
 idempotency_key text not null check (length(idempotency_key) between 8 and 100),
 request_hash text not null check (request_hash ~ '^[a-f0-9]{64}$'),
 request jsonb not null,
 state text not null check (state in ('running','ready','failed')),
 attempt integer not null default 0,
 lease_token uuid,
 lease_until timestamptz,
 result jsonb,
 error_code text,
 created_at timestamptz not null default now(),
 updated_at timestamptz not null default now(),
 primary key (owner_user_id, project_id, workspace_id, idempotency_key)
);
alter table public.mwcp_assemblies enable row level security;
revoke all on public.mwcp_assemblies from public, anon, authenticated;
grant all on public.mwcp_assemblies to service_role;

create function public.mwcp_assembly_gateway(p_owner text, p_action text, p jsonb)
returns jsonb language plpgsql security definer set search_path=pg_catalog as $$
declare r public.mwcp_assemblies; claimed boolean := false;
begin
 if p_owner is null or p_owner !~ '^user_[a-z0-9_]+$' then raise exception 'unauthorized' using errcode='28000'; end if;
 if not coalesce(public.mwcp_valid_id(p->>'project_id'),false)
 or not coalesce(public.mwcp_valid_id(p->>'workspace_id'),false)
 or coalesce(length(p->>'idempotency_key'),0) not between 8 and 100 then raise exception 'invalid_request'; end if;
 if p_action not in ('read','claim','complete','fail') then raise exception 'unknown_action'; end if;
 if p_action='claim' then
  if coalesce(p->>'request_hash','') !~ '^[a-f0-9]{64}$' or jsonb_typeof(p->'request') is distinct from 'object' then raise exception 'invalid_request'; end if;
  insert into public.mwcp_assemblies(owner_user_id,project_id,workspace_id,idempotency_key,request_hash,request,state)
   values(p_owner,p->>'project_id',p->>'workspace_id',p->>'idempotency_key',p->>'request_hash',p->'request','failed')
   on conflict do nothing;
 end if;
 select * into r from public.mwcp_assemblies
  where owner_user_id=p_owner and project_id=p->>'project_id' and workspace_id=p->>'workspace_id'
   and idempotency_key=p->>'idempotency_key' for update;
 if not found then return jsonb_build_object('state','not_found'); end if;
 if p_action='claim' then
  if r.request_hash<>p->>'request_hash' or r.request<>p->'request' then raise exception 'idempotency_conflict'; end if;
  if r.state='failed' or (r.state='running' and r.lease_until<=now()) then
   update public.mwcp_assemblies set state='running', attempt=attempt+1, lease_token=gen_random_uuid(),
    lease_until=now()+interval '5 minutes', error_code=null, updated_at=now()
    where owner_user_id=p_owner and project_id=r.project_id and workspace_id=r.workspace_id and idempotency_key=r.idempotency_key
    returning * into r;
   claimed:=true;
  end if;
 elsif p_action in ('complete','fail') then
  if r.state<>'running' or r.lease_token is distinct from (p->>'lease_token')::uuid or r.lease_until<=now() then raise exception 'assembly_lease_lost'; end if;
  if p_action='complete' and jsonb_typeof(p->'result') is distinct from 'object' then raise exception 'invalid_request'; end if;
  update public.mwcp_assemblies set state=case when p_action='complete' then 'ready' else 'failed' end,
   result=case when p_action='complete' then p->'result' else null end,
   error_code=case when p_action='fail' then left(coalesce(p->>'error_code','assembly_failed'),80) else null end,
   lease_token=null, lease_until=null, updated_at=now()
   where owner_user_id=p_owner and project_id=r.project_id and workspace_id=r.workspace_id and idempotency_key=r.idempotency_key
   returning * into r;
 end if;
 return to_jsonb(r) || jsonb_build_object('claimed',claimed,'interrupted',r.state='running' and r.lease_until<=now());
end $$;
revoke all on function public.mwcp_assembly_gateway(text,text,jsonb) from public,anon,authenticated;
grant execute on function public.mwcp_assembly_gateway(text,text,jsonb) to service_role;
commit;

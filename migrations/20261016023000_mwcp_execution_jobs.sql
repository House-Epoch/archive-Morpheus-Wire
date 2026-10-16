-- Additive execution substrate. Never marks a production stage or media asset complete.
-- A provider response can be an asynchronous task receipt, not a finished picture/video.
begin;
create table public.mwcp_execution_jobs (
 id uuid primary key default gen_random_uuid(),
 project_id uuid not null,
 owner_user_id uuid not null,
 idempotency_key text not null check (length(idempotency_key) between 8 and 100),
 spec jsonb not null check (jsonb_typeof(spec)='object'),
 manifest_hash text not null,
 source_basis jsonb not null,
 state text not null default 'prepared' check (state in ('prepared','approved','dispatching','response_received','needs_reconciliation','cancelled')),
 version integer not null default 1,
 approved_at timestamptz,
 approval_expires_at timestamptz,
 lease_id uuid,
 lease_expires_at timestamptz,
 response jsonb,
 error_code text,
 created_at timestamptz not null default now(),
 updated_at timestamptz not null default now(),
 unique(owner_user_id,idempotency_key),
 unique(id,project_id,owner_user_id),
 foreign key(project_id,owner_user_id) references public.mwcp_projects(id,owner_user_id) on delete cascade
);
create table public.mwcp_execution_events (
 seq bigint generated always as identity primary key,
 job_id uuid not null,
 project_id uuid not null,
 owner_user_id uuid not null,
 version integer not null,
 state text not null,
 at timestamptz not null default now(),
 unique(job_id,version),
 foreign key(job_id,project_id,owner_user_id) references public.mwcp_execution_jobs(id,project_id,owner_user_id) on delete cascade
);
create index mwcp_execution_events_project_seq on public.mwcp_execution_events(project_id,seq);
create index mwcp_execution_jobs_project_created on public.mwcp_execution_jobs(project_id,created_at);
alter table public.mwcp_execution_jobs enable row level security;
alter table public.mwcp_execution_events enable row level security;
revoke all on public.mwcp_execution_jobs,public.mwcp_execution_events from public,anon,authenticated;
grant all on public.mwcp_execution_jobs,public.mwcp_execution_events to service_role;
grant usage,select on sequence public.mwcp_execution_events_seq_seq to service_role;

create function public.mwcp_execution_basis(p_project uuid) returns jsonb language sql stable set search_path=pg_catalog as $$
 select jsonb_build_object('story_revision',p.story_revision,'manifest',p.manifest,
   'onboarding_revision',(select d.revision from public.mwcp_documents d where d.project_id=p.id and d.path='source_files/onboarding_config.json'),
   'cut_revision',(select d.revision from public.mwcp_documents d where d.project_id=p.id and d.path='story/cut.json'))
 from public.mwcp_projects p where p.id=p_project
$$;
create function public.mwcp_execution_event() returns trigger language plpgsql set search_path=pg_catalog as $$
begin
 insert into public.mwcp_execution_events(job_id,project_id,owner_user_id,version,state)
 values(new.id,new.project_id,new.owner_user_id,new.version,new.state);
 return new;
end $$;
create trigger mwcp_execution_event after insert or update on public.mwcp_execution_jobs
 for each row execute function public.mwcp_execution_event();

-- The token gateway owns preparation, claiming, receipts and recovery. It has NO approval action.
create function public.mwcp_execution(p_hash text,p_resource text,p_action text,p jsonb) returns jsonb
language plpgsql security invoker set search_path=pg_catalog as $$
declare u uuid; pr public.mwcp_projects; j public.mwcp_execution_jobs; basis jsonb; s jsonb;
 is_write boolean; out_events jsonb; head bigint; cursor bigint; lim integer;
begin
 is_write := p_action in ('prepare','claim','response','uncertain','cancel','recover');
 u := public.mwcp_owner(p_hash,case when is_write then 'projects:write' else 'projects:read' end,p_resource);
 perform public.mwcp_owner(p_hash,case when is_write then 'media:write' else 'media:read' end,p_resource);
 -- Same project lock order as mwcp_gateway; source cannot change while a claim is admitted.
 select * into pr from public.mwcp_projects where id=(p->>'project_id')::uuid and owner_user_id=u for update;
 if not found then raise exception 'not_found'; end if;
 if p_action='events' then
  cursor := coalesce((p->>'after_seq')::bigint,0); lim:=coalesce((p->>'limit')::integer,50);
  if cursor<0 or lim not between 1 and 100 then raise exception 'invalid_request'; end if;
  select coalesce(max(seq),0) into head from public.mwcp_execution_events where project_id=pr.id and owner_user_id=u;
  select coalesce(jsonb_agg(to_jsonb(e) - 'owner_user_id' order by seq),'[]') into out_events from
   (select * from public.mwcp_execution_events where project_id=pr.id and owner_user_id=u and seq>cursor order by seq limit lim) e;
  return jsonb_build_object('kind','morpheus.execution_updates/v1','project_id',pr.id,'events',out_events,'head_seq',head,
   'next_seq',coalesce((out_events->-1->>'seq')::bigint,cursor),'has_more',head>coalesce((out_events->-1->>'seq')::bigint,cursor));
 elsif p_action='prepare' then
  if coalesce(length(p->>'idempotency_key'),0) not between 8 and 100 then raise exception 'invalid_idempotency_key'; end if;
  s:=p->'spec';
  if jsonb_typeof(s) is distinct from 'object' or octet_length(s::text)>131072
   or coalesce(s->>'provider','') not in ('higgsfield','runway')
   or coalesce(s->>'stage','') not in ('moodboard','references','frames','video')
   or coalesce(s->>'tool','') !~ '^[A-Za-z0-9_.:/-]{1,128}$'
   or jsonb_typeof(s->'arguments') is distinct from 'object'
   or coalesce(s->>'schema_hash','') !~ '^[a-f0-9]{64}$'
   or coalesce(s->>'source_commit','') !~ '^[a-f0-9]{40}$' then raise exception 'invalid_request'; end if;
  -- Serialize the owner key, including attempts that name different projects.
  perform pg_advisory_xact_lock(hashtextextended('mwcp:execution:'||u::text||':'||(p->>'idempotency_key'),0));
  select * into j from public.mwcp_execution_jobs where owner_user_id=u and idempotency_key=p->>'idempotency_key';
  if found then
   if j.project_id<>pr.id or j.spec<>s then raise exception 'idempotency_conflict'; end if;
   return to_jsonb(j)-'owner_user_id'-'lease_id';
  end if;
  if (s->>'story_revision')::integer is distinct from pr.story_revision or (s->>'project_revision')::integer is distinct from pr.revision then raise exception 'REVISION_CONFLICT'; end if;
  perform public.mwcp_stage_require(pr.id,s->>'stage','prepare_provider_job');
  basis:=public.mwcp_execution_basis(pr.id);
  insert into public.mwcp_execution_jobs(project_id,owner_user_id,idempotency_key,spec,source_basis,manifest_hash)
   values(pr.id,u,p->>'idempotency_key',s,basis,encode(sha256(convert_to(jsonb_build_object('spec',s,'basis',basis)::text,'UTF8')),'hex')) returning * into j;
  return to_jsonb(j)-'owner_user_id'-'lease_id';
 end if;
 select * into j from public.mwcp_execution_jobs where id=(p->>'job_id')::uuid and project_id=pr.id and owner_user_id=u for update;
 if not found then raise exception 'not_found'; end if;
 if p_action='read' then
  return (to_jsonb(j)-'owner_user_id'-'lease_id')||jsonb_build_object('source_current',j.source_basis=public.mwcp_execution_basis(pr.id),
   'reconciliation_due',j.state='dispatching' and j.lease_expires_at<=now());
 elsif p_action='claim' then
  if j.state<>'approved' then raise exception 'APPROVAL_REQUIRED'; end if;
  if (p->>'expected_version')::integer is distinct from j.version then raise exception 'REVISION_CONFLICT'; end if;
  if j.approval_expires_at<=now() then raise exception 'APPROVAL_REQUIRED'; end if;
  if j.source_basis<>public.mwcp_execution_basis(pr.id) then raise exception 'REVISION_CONFLICT'; end if;
  perform public.mwcp_stage_require(pr.id,j.spec->>'stage','execute_provider_job');
  update public.mwcp_execution_jobs set state='dispatching',version=version+1,lease_id=gen_random_uuid(),
   lease_expires_at=now()+interval '60 seconds',updated_at=now() where id=j.id returning * into j;
  return to_jsonb(j)-'owner_user_id'; -- lease capability is server-only, never a tool result.
 elsif p_action in ('response','uncertain') then
  if j.state<>'dispatching' or j.lease_id is distinct from (p->>'lease_id')::uuid then raise exception 'invalid_state'; end if;
  if p_action='response' and (jsonb_typeof(p->'response') is distinct from 'object' or octet_length((p->'response')::text)>524288) then raise exception 'invalid_request'; end if;
  update public.mwcp_execution_jobs set state=case when p_action='response' then 'response_received' else 'needs_reconciliation' end,
   response=case when p_action='response' then p->'response' end,
   error_code=case when p_action='uncertain' then 'dispatch_outcome_unknown' end,version=version+1,updated_at=now()
   where id=j.id returning * into j;
 elsif p_action='cancel' then
  if j.state='cancelled' then return to_jsonb(j)-'owner_user_id'-'lease_id'; end if;
  if j.state not in ('prepared','approved') then raise exception 'invalid_state'; end if;
  if (p->>'expected_version')::integer is distinct from j.version then raise exception 'REVISION_CONFLICT'; end if;
  update public.mwcp_execution_jobs set state='cancelled',version=version+1,updated_at=now() where id=j.id returning * into j;
 elsif p_action='recover' then
  if j.state='needs_reconciliation' then return to_jsonb(j)-'owner_user_id'-'lease_id'; end if;
  if j.state<>'dispatching' or j.lease_expires_at>now() then raise exception 'invalid_state'; end if;
  update public.mwcp_execution_jobs set state='needs_reconciliation',error_code='dispatch_outcome_unknown',version=version+1,updated_at=now()
   where id=j.id returning * into j;
 else raise exception 'unknown_action'; end if;
 return to_jsonb(j)-'owner_user_id'-'lease_id';
end $$;

-- Only the confirmed browser-session route calls this. An MCP bearer cannot approve spending.
create function public.mwcp_execution_approve(p_owner uuid,p_job uuid,p_manifest_hash text,p_expected_version integer)
returns jsonb language plpgsql security invoker set search_path=pg_catalog as $$
declare j public.mwcp_execution_jobs; pid uuid;
begin
 select project_id into pid from public.mwcp_execution_jobs where id=p_job and owner_user_id=p_owner;
 if pid is null then raise exception 'not_found'; end if;
 perform 1 from public.mwcp_projects where id=pid and owner_user_id=p_owner for update;
 select * into j from public.mwcp_execution_jobs where id=p_job and owner_user_id=p_owner for update;
 if j.manifest_hash is distinct from p_manifest_hash then raise exception 'REVISION_CONFLICT'; end if;
 if j.source_basis<>public.mwcp_execution_basis(pid) then raise exception 'REVISION_CONFLICT'; end if;
 if j.state='approved' and j.approval_expires_at>now() then return to_jsonb(j)-'owner_user_id'-'lease_id'; end if;
 if j.state<>'prepared' or j.version is distinct from p_expected_version then raise exception 'REVISION_CONFLICT'; end if;
 update public.mwcp_execution_jobs set state='approved',approved_at=now(),approval_expires_at=now()+interval '15 minutes',
  version=version+1,updated_at=now() where id=j.id returning * into j;
 return to_jsonb(j)-'owner_user_id'-'lease_id';
end $$;
-- The delivery frontend reviews the exact frozen request using its confirmed session.
create function public.mwcp_execution_review(p_owner uuid,p_job uuid) returns jsonb
language plpgsql security invoker set search_path=pg_catalog as $$
declare j public.mwcp_execution_jobs;
begin
 select * into j from public.mwcp_execution_jobs where id=p_job and owner_user_id=p_owner;
 if not found then raise exception 'not_found'; end if;
 return (to_jsonb(j)-'owner_user_id'-'lease_id'-'response')||jsonb_build_object('source_current',j.source_basis=public.mwcp_execution_basis(j.project_id));
end $$;
revoke all on function public.mwcp_execution_review(uuid,uuid) from public,anon,authenticated;
grant execute on function public.mwcp_execution_review(uuid,uuid) to service_role;
revoke all on function public.mwcp_execution_basis(uuid),public.mwcp_execution_event(),public.mwcp_execution(text,text,text,jsonb),public.mwcp_execution_approve(uuid,uuid,text,integer) from public,anon,authenticated;
grant execute on function public.mwcp_execution_basis(uuid),public.mwcp_execution_event(),public.mwcp_execution(text,text,text,jsonb),public.mwcp_execution_approve(uuid,uuid,text,integer) to service_role;
commit;

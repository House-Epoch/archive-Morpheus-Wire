-- v0.9: provider input bridge and output ingestion (docs/contracts/cloud-execution.md).
-- Inputs: a prepared job freezes the Morpheus asset_ids it carries (spec.inputs) and where the result lands
-- (spec.association). At dispatch the service imports each input to the owner's provider account (or reuses the provider
-- job that made it) and binds the provider value to the job here, before the claim. Nothing is imported for a job that is
-- not approved.
-- Outputs: after response_received the service polls the provider's own job (read-only, no spend), downloads each result
-- through the origin/DNS/size/signature checks, stores the bytes in mwcp-media and finalizes the media row with provenance
-- and the frozen association. response_received -> ingested | provider_failed.
-- Additive: existing jobs, events and media keep their meaning.
begin;
alter table public.mwcp_execution_jobs drop constraint mwcp_execution_jobs_state_check;
alter table public.mwcp_execution_jobs add constraint mwcp_execution_jobs_state_check
 check (state in ('prepared','approved','dispatching','response_received','needs_reconciliation','cancelled','ingested','provider_failed'));

-- One provider value per input of a job, in submission order. source: provider_job (the asset was made by a recorded job on
-- this provider; its job id is reused) or imported (a signed URL was imported to the owner's provider account).
create table public.mwcp_execution_inputs(
 job_id uuid not null,
 project_id uuid not null,
 owner_user_id uuid not null,
 ordinal integer not null check (ordinal between 0 and 15),
 role text not null check (role ~ '^[a-z_]{1,40}$'),
 asset_id uuid not null,
 provider text not null check (provider in ('higgsfield','runway')),
 value text not null check (value ~ '^[A-Za-z0-9_.:-]{1,128}$'),
 source text not null check (source in ('provider_job','imported')),
 created_at timestamptz not null default now(),
 primary key(job_id,ordinal),
 foreign key(job_id,project_id,owner_user_id) references public.mwcp_execution_jobs(id,project_id,owner_user_id) on delete cascade,
 foreign key(asset_id,project_id,owner_user_id) references public.mwcp_media(asset_id,project_id,owner_user_id)
);
alter table public.mwcp_execution_inputs enable row level security;
revoke all on public.mwcp_execution_inputs from public,anon,authenticated;
grant all on public.mwcp_execution_inputs to service_role;

-- One media row per provider output of a job: concurrent collectors converge on the same asset.
create unique index mwcp_media_job_output on public.mwcp_media(job_id,provider_job_id) where job_id is not null;
alter table public.mwcp_media add constraint mwcp_media_provider_job_id check (provider_job_id is null or provider_job_id ~ '^[A-Za-z0-9_.:-]{1,128}$');

create function public.mwcp_execution_media(p_job uuid) returns jsonb language sql stable set search_path=pg_catalog as $$
 select coalesce(jsonb_agg(public.mwcp_media_json(a)-'object_path' order by a.created_at,a.asset_id),'[]') from public.mwcp_media a where a.job_id=p_job $$;
create function public.mwcp_execution_bindings(p_job uuid) returns jsonb language sql stable set search_path=pg_catalog as $$
 select coalesce(jsonb_agg(jsonb_build_object('ordinal',i.ordinal,'role',i.role,'asset_id',i.asset_id,'value',i.value,'source',i.source) order by i.ordinal),'[]')
 from public.mwcp_execution_inputs i where i.job_id=p_job $$;
create function public.mwcp_execution_view(j public.mwcp_execution_jobs) returns jsonb language sql stable set search_path=pg_catalog as $$
 select (to_jsonb(j)-'owner_user_id'-'lease_id')||jsonb_build_object('inputs_bound',public.mwcp_execution_bindings(j.id),'outputs',public.mwcp_execution_media(j.id)) $$;

-- Frozen inputs and association: shape only here; asset readiness is checked against the project below.
create function public.mwcp_execution_spec_io(s jsonb) returns boolean language sql immutable set search_path=pg_catalog as $$
 select (not s ? 'inputs' or (jsonb_typeof(s->'inputs')='array' and jsonb_array_length(s->'inputs')<=16 and not exists(
   select 1 from jsonb_array_elements(s->'inputs') x where jsonb_typeof(x)<>'object' or coalesce(x->>'role','') !~ '^[a-z_]{1,40}$'
    or coalesce(x->>'asset_id','') !~* '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$')))
  and (not s ? 'association' or (jsonb_typeof(s->'association')='object'
   and coalesce(s->'association'->>'role','') in ('reference','thumbnail','shot_render','style_guide','audio_track','director_board','board_cell')
   and (jsonb_typeof(s->'association'->'cid')='string' or (jsonb_typeof(s->'association'->'targets')='array' and jsonb_array_length(s->'association'->'targets') between 1 and 30))
   and octet_length((s->'association')::text)<=16384)) $$;

-- The token gateway owns preparation, input binding, claiming, receipts, ingestion and recovery. It has NO approval action.
create or replace function public.mwcp_execution(p_hash text,p_resource text,p_action text,p jsonb) returns jsonb
language plpgsql security invoker set search_path=pg_catalog as $$
declare u uuid; pr public.mwcp_projects; j public.mwcp_execution_jobs; basis jsonb; s jsonb; a public.mwcp_media; b jsonb;
 is_write boolean; out_events jsonb; head bigint; cursor bigint; lim integer; i integer; link jsonb; link_error text; ids uuid[];
begin
 is_write := p_action in ('prepare','claim','response','uncertain','cancel','recover','bind_inputs','ingest_reserve','ingest_finalize','ingest_complete','ingest_fail');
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
   or coalesce(s->>'source_commit','') !~ '^[a-f0-9]{40}$'
   or not public.mwcp_execution_spec_io(s) then raise exception 'invalid_request'; end if;
  -- Serialize the owner key, including attempts that name different projects.
  perform pg_advisory_xact_lock(hashtextextended('mwcp:execution:'||u::text||':'||(p->>'idempotency_key'),0));
  select * into j from public.mwcp_execution_jobs where owner_user_id=u and idempotency_key=p->>'idempotency_key';
  if found then
   if j.project_id<>pr.id or j.spec<>s then raise exception 'idempotency_conflict'; end if;
   return public.mwcp_execution_view(j);
  end if;
  if (s->>'story_revision')::integer is distinct from pr.story_revision or (s->>'project_revision')::integer is distinct from pr.revision then raise exception 'REVISION_CONFLICT'; end if;
  -- Every frozen input is a ready asset of this project and owner.
  if exists(select 1 from jsonb_array_elements(coalesce(s->'inputs','[]')) x where not exists(select 1 from public.mwcp_media m
    where m.asset_id=(x->>'asset_id')::uuid and m.project_id=pr.id and m.owner_user_id=u and m.status='ready')) then raise exception 'media_not_ready'; end if;
  perform public.mwcp_stage_require(pr.id,s->>'stage','prepare_provider_job');
  basis:=public.mwcp_execution_basis(pr.id);
  insert into public.mwcp_execution_jobs(project_id,owner_user_id,idempotency_key,spec,source_basis,manifest_hash)
   values(pr.id,u,p->>'idempotency_key',s,basis,encode(sha256(convert_to(jsonb_build_object('spec',s,'basis',basis)::text,'UTF8')),'hex')) returning * into j;
  return public.mwcp_execution_view(j);
 end if;
 select * into j from public.mwcp_execution_jobs where id=(p->>'job_id')::uuid and project_id=pr.id and owner_user_id=u for update;
 if not found then raise exception 'not_found'; end if;
 if p_action='read' then
  return public.mwcp_execution_view(j)||jsonb_build_object('source_current',j.source_basis=public.mwcp_execution_basis(pr.id),
   'reconciliation_due',j.state='dispatching' and j.lease_expires_at<=now());
 elsif p_action='bind_inputs' then
  -- Only an approved, unexpired job carries inputs to a provider; bindings are written once per ordinal.
  if j.state<>'approved' or j.approval_expires_at<=now() then raise exception 'APPROVAL_REQUIRED'; end if;
  if jsonb_typeof(p->'bindings') is distinct from 'array' or jsonb_array_length(p->'bindings')<>jsonb_array_length(coalesce(j.spec->'inputs','[]')) then raise exception 'invalid_request'; end if;
  for i in 0..jsonb_array_length(p->'bindings')-1 loop
   b := p->'bindings'->i;
   if (b->>'asset_id') is distinct from (j.spec->'inputs'->i->>'asset_id') or (b->>'role') is distinct from (j.spec->'inputs'->i->>'role')
    or coalesce(b->>'source','') not in ('provider_job','imported') then raise exception 'invalid_request'; end if;
   select * into a from public.mwcp_media where asset_id=(b->>'asset_id')::uuid and project_id=pr.id and owner_user_id=u;
   if a.asset_id is null or a.status<>'ready' then raise exception 'media_not_ready'; end if;
   -- A reused provider job must be the one recorded on the asset, on the same provider.
   if b->>'source'='provider_job' and (a.provider is distinct from j.spec->>'provider' or a.provider_job_id is distinct from b->>'value') then raise exception 'invalid_request'; end if;
   insert into public.mwcp_execution_inputs(job_id,project_id,owner_user_id,ordinal,role,asset_id,provider,value,source)
    values(j.id,pr.id,u,i,b->>'role',a.asset_id,j.spec->>'provider',b->>'value',b->>'source') on conflict(job_id,ordinal) do nothing;
  end loop;
  return public.mwcp_execution_view(j);
 elsif p_action='claim' then
  if j.state<>'approved' then raise exception 'APPROVAL_REQUIRED'; end if;
  if (p->>'expected_version')::integer is distinct from j.version then raise exception 'REVISION_CONFLICT'; end if;
  if j.approval_expires_at<=now() then raise exception 'APPROVAL_REQUIRED'; end if;
  if j.source_basis<>public.mwcp_execution_basis(pr.id) then raise exception 'REVISION_CONFLICT'; end if;
  -- A job that carries inputs is never submitted without every one bound to a provider value.
  if (select count(*) from public.mwcp_execution_inputs where job_id=j.id)<>jsonb_array_length(coalesce(j.spec->'inputs','[]')) then raise exception 'provider_inputs_unbound'; end if;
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
 elsif p_action='ingest_reserve' then
  -- A pending media row per provider output; a second collector gets the same row (and the same object path).
  if j.state='ingested' then return jsonb_build_object('asset_id',null,'status','ingested'); end if;
  if j.state<>'response_received' then raise exception 'invalid_state'; end if;
  if coalesce(p->>'provider_job_id','') !~ '^[A-Za-z0-9_.:-]{1,128}$' or coalesce(p->>'filename','') !~ '^[A-Za-z0-9][A-Za-z0-9_.-]{0,99}$' then raise exception 'invalid_request'; end if;
  select * into a from public.mwcp_media where job_id=j.id and provider_job_id=p->>'provider_job_id';
  if not found then
   insert into public.mwcp_media(asset_id,owner_user_id,project_id,object_path,mime_type,size,status,metadata,source,provider,provider_job_id,job_id)
    select g,u,pr.id,u::text||'/'||pr.id::text||'/'||g::text||'/'||(p->>'filename'),p->>'mime_type',(p->>'size')::bigint,'pending','{}','generation',
     j.spec->>'provider',p->>'provider_job_id',j.id from gen_random_uuid() g returning * into a;
  elsif a.status='pending' and (a.mime_type<>p->>'mime_type' or a.size<>(p->>'size')::bigint) then
   update public.mwcp_media set mime_type=p->>'mime_type',size=(p->>'size')::bigint where asset_id=a.asset_id returning * into a;
  end if;
  return jsonb_build_object('asset_id',a.asset_id,'status',a.status,'object_path',a.object_path,'mime_type',a.mime_type,'size',a.size);
 elsif p_action='ingest_finalize' then
  select * into a from public.mwcp_media where asset_id=(p->>'asset_id')::uuid and job_id=j.id and project_id=pr.id and owner_user_id=u for update;
  if not found then raise exception 'not_found'; end if;
  if a.status='pending' then
   if j.state<>'response_received' then raise exception 'invalid_state'; end if;
   if coalesce(p->>'sha256','') !~ '^[0-9a-f]{64}$' then raise exception 'invalid_request'; end if;
   if not exists(select 1 from storage.objects o where o.bucket_id='mwcp-media' and o.name=a.object_path and
    (o.metadata->>'size')::bigint=a.size and o.metadata->>'mimetype'=a.mime_type) then raise exception 'storage_object_mismatch'; end if;
   update public.mwcp_media set status='ready',sha256=p->>'sha256',
    width=case when (p->>'width') ~ '^[1-9][0-9]{0,5}$' then (p->>'width')::integer end,
    height=case when (p->>'height') ~ '^[1-9][0-9]{0,5}$' then (p->>'height')::integer end,
    input_revision=j.manifest_hash,
    metadata=jsonb_build_object('kind','morpheus.provider_output/v1','job_id',j.id,'manifest_hash',j.manifest_hash,'provider',j.spec->>'provider',
     'tool',j.spec->>'tool','model',j.spec->'arguments'->'params'->>'model','stage',j.spec->>'stage','source_host',p->>'source_host',
     'inputs',public.mwcp_execution_bindings(j.id),'ingested_at',now())
    where asset_id=a.asset_id returning * into a;
  end if;
  -- The frozen association, linked in the same transaction as the media row unless the host links after inspection.
  if coalesce((p->>'link')::boolean,false) and j.spec ? 'association' then
   begin
    link := public.mwcp_node_link(pr.id,u,(j.spec->'association')||jsonb_build_object('asset_id',a.asset_id));
    update public.mwcp_node_media set created_by_job_id=j.id where asset_id=a.asset_id and role=j.spec->'association'->>'role';
   exception when others then link_error := sqlerrm;
   end;
  end if;
  return jsonb_build_object('asset',public.mwcp_media_json(a)-'object_path','association',link,'association_error',link_error);
 elsif p_action='ingest_complete' then
  if j.state='ingested' then return public.mwcp_execution_view(j); end if;
  if j.state<>'response_received' then raise exception 'invalid_state'; end if;
  select array_agg(value::uuid) into ids from jsonb_array_elements_text(p->'asset_ids');
  if coalesce(array_length(ids,1),0)=0 or exists(select 1 from unnest(ids) id where not exists(
    select 1 from public.mwcp_media m where m.asset_id=id and m.job_id=j.id and m.status='ready')) then raise exception 'invalid_state'; end if;
  update public.mwcp_execution_jobs set state='ingested',error_code=null,version=version+1,updated_at=now() where id=j.id returning * into j;
 elsif p_action='ingest_fail' then
  if j.state='provider_failed' then return public.mwcp_execution_view(j); end if;
  if j.state<>'response_received' or coalesce(p->>'error_code','') !~ '^[a-z_]{1,64}$' then raise exception 'invalid_state'; end if;
  update public.mwcp_execution_jobs set state='provider_failed',error_code=p->>'error_code',version=version+1,updated_at=now() where id=j.id returning * into j;
 elsif p_action='cancel' then
  if j.state='cancelled' then return public.mwcp_execution_view(j); end if;
  if j.state not in ('prepared','approved') then raise exception 'invalid_state'; end if;
  if (p->>'expected_version')::integer is distinct from j.version then raise exception 'REVISION_CONFLICT'; end if;
  update public.mwcp_execution_jobs set state='cancelled',version=version+1,updated_at=now() where id=j.id returning * into j;
 elsif p_action='recover' then
  if j.state='needs_reconciliation' then return public.mwcp_execution_view(j); end if;
  if j.state<>'dispatching' or j.lease_expires_at>now() then raise exception 'invalid_state'; end if;
  update public.mwcp_execution_jobs set state='needs_reconciliation',error_code='dispatch_outcome_unknown',version=version+1,updated_at=now()
   where id=j.id returning * into j;
 else raise exception 'unknown_action'; end if;
 return public.mwcp_execution_view(j);
end $$;

do $$
declare f regprocedure;
begin
 for f in select p.oid::regprocedure from pg_proc p join pg_namespace n on n.oid=p.pronamespace where n.nspname='public' and p.proname like 'mwcp\_%' loop
  execute format('revoke all on function %s from public,anon,authenticated',f);
  execute format('grant execute on function %s to service_role',f);
 end loop;
end $$;
commit;

-- v0.11: generation waves. A wave is one chunk of paid media the service counts from the graph and prices before
-- anything renders: references (the moodboard samples and every missing plate), the cover, the Director Boards, then the
-- output (clips, comic pages, voiceover lines). The person approves a wave once, in a confirmed browser session, against
-- its itemized estimate and a ceiling; jobs for its items are then admitted without a per-job approval, each reserving its
-- item's credits, until the ceiling or the expiry. Jobs outside a wave keep the per-job approval. The service computes the
-- items; a host cannot name its own price.
begin;
create table public.mwcp_waves(
 id uuid primary key default gen_random_uuid(),
 project_id uuid not null,
 owner_user_id uuid not null,
 wave text not null check (wave in ('references','cover','frames','output')),
 items jsonb not null check (jsonb_typeof(items)='array' and jsonb_array_length(items) between 1 and 500),
 estimate_credits numeric(12,2) not null check (estimate_credits>=0),
 ceiling_credits numeric(12,2) not null check (ceiling_credits>=estimate_credits),
 reserved_credits numeric(12,2) not null default 0 check (reserved_credits>=0),
 status text not null default 'pending_approval' check (status in ('pending_approval','approved','cancelled')),
 price_source text not null check (price_source in ('provider_quote','price_table','mixed')),
 manifest_hash text not null check (manifest_hash ~ '^[a-f0-9]{64}$'),
 idempotency_key text not null check (length(idempotency_key) between 8 and 100),
 version integer not null default 1,
 approved_at timestamptz,
 expires_at timestamptz,
 created_at timestamptz not null default now(),
 updated_at timestamptz not null default now(),
 unique(owner_user_id,idempotency_key),
 unique(id,project_id,owner_user_id),
 foreign key(project_id,owner_user_id) references public.mwcp_projects(id,owner_user_id) on delete cascade
);
alter table public.mwcp_waves enable row level security;
revoke all on public.mwcp_waves from public,anon,authenticated;
grant all on public.mwcp_waves to service_role;
create index mwcp_waves_project on public.mwcp_waves(project_id,wave,created_at desc);

alter table public.mwcp_execution_jobs add column wave_id uuid references public.mwcp_waves(id) on delete set null,
 add column item_key text check (item_key is null or item_key ~ '^[a-z_]+(:[A-Za-z0-9_.-]+){0,4}$'),
 add column reserved_credits numeric(12,2) check (reserved_credits is null or reserved_credits>=0);

-- An approved wave lapses at expires_at; the stored status stays 'approved' and the view says 'expired'.
create function public.mwcp_wave_state(w public.mwcp_waves) returns text language sql stable set search_path=pg_catalog as $$
 select case when w.status='approved' and w.expires_at<=now() then 'expired' else w.status end $$;

create function public.mwcp_wave_view(w public.mwcp_waves) returns jsonb language sql stable set search_path=pg_catalog as $$
 select (to_jsonb(w)-'owner_user_id')||jsonb_build_object('state',public.mwcp_wave_state(w),'remaining_credits',w.ceiling_credits-w.reserved_credits,
  'jobs',(select coalesce(jsonb_agg(jsonb_build_object('job_id',j.id,'item_key',j.item_key,'state',j.state,'reserved_credits',j.reserved_credits) order by j.created_at),'[]')
   from public.mwcp_execution_jobs j where j.wave_id=w.id)) $$;

-- A job that ends without spending (cancelled before dispatch, or a provider-reported failure) gives its reservation back.
-- The job's own row is zeroed in the same update that changes its state (one version, one event).
create function public.mwcp_wave_release(p_wave uuid,p_credits numeric) returns void language plpgsql set search_path=pg_catalog as $$
begin
 if p_wave is null or coalesce(p_credits,0)=0 then return; end if;
 update public.mwcp_waves set reserved_credits=greatest(0,reserved_credits-p_credits),updated_at=now() where id=p_wave;
end $$;

-- Token gateway for waves: request (freeze a service-computed estimate), read, list. There is no approval action here.
create function public.mwcp_waves_gateway(p_hash text,p_resource text,p_action text,p jsonb) returns jsonb
language plpgsql security invoker set search_path=pg_catalog as $$
declare u uuid; pr public.mwcp_projects; w public.mwcp_waves; est numeric; ceil_c numeric; is_write boolean;
begin
 is_write := p_action='request';
 u := public.mwcp_owner(p_hash,case when is_write then 'projects:write' else 'projects:read' end,p_resource);
 perform public.mwcp_owner(p_hash,case when is_write then 'media:write' else 'media:read' end,p_resource);
 select * into pr from public.mwcp_projects where id=(p->>'project_id')::uuid and owner_user_id=u for update;
 if not found then raise exception 'not_found'; end if;
 if p_action='request' then
  if coalesce(length(p->>'idempotency_key'),0) not between 8 and 100 then raise exception 'invalid_idempotency_key'; end if;
  if coalesce(p->>'wave','') not in ('references','cover','frames','output') or jsonb_typeof(p->'items') is distinct from 'array'
   or jsonb_array_length(p->'items') not between 1 and 500 or octet_length((p->'items')::text)>262144
   or coalesce(p->>'price_source','') not in ('provider_quote','price_table','mixed') then raise exception 'invalid_request'; end if;
  if exists(select 1 from jsonb_array_elements(p->'items') x where jsonb_typeof(x)<>'object'
    or coalesce(x->>'key','') !~ '^[a-z_]+(:[A-Za-z0-9_.-]+){0,4}$'
    or coalesce(x->>'stage','') not in ('moodboard','references','cover','frames','video')
    or coalesce(x->>'model','') !~ '^[A-Za-z0-9_.-]{1,80}$'
    or coalesce(x->>'credits','') !~ '^[0-9]+(\.[0-9]+)?$'
    or (x->>'fallback_credits' is not null and x->>'fallback_credits' !~ '^[0-9]+(\.[0-9]+)?$'))
   or (select count(distinct x->>'key')<>count(*) from jsonb_array_elements(p->'items') x) then raise exception 'invalid_request'; end if;
  perform pg_advisory_xact_lock(hashtextextended('mwcp:wave:'||u::text||':'||(p->>'idempotency_key'),0));
  select * into w from public.mwcp_waves where owner_user_id=u and idempotency_key=p->>'idempotency_key';
  if found then
   if w.project_id<>pr.id or w.wave<>p->>'wave' or w.items<>p->'items' then raise exception 'idempotency_conflict'; end if;
   return public.mwcp_wave_view(w);
  end if;
  -- Totals are summed here, never taken from the caller. The ceiling leaves 25% for a fallback, a tune or a retake.
  select sum((x->>'credits')::numeric) into est from jsonb_array_elements(p->'items') x;
  ceil_c := ceil(est*1.25*100)/100;
  -- A new request for the same wave replaces one still waiting for approval.
  update public.mwcp_waves set status='cancelled',version=version+1,updated_at=now()
   where project_id=pr.id and owner_user_id=u and wave=p->>'wave' and status='pending_approval';
  insert into public.mwcp_waves(project_id,owner_user_id,wave,items,estimate_credits,ceiling_credits,price_source,manifest_hash,idempotency_key)
   values(pr.id,u,p->>'wave',p->'items',est,ceil_c,p->>'price_source',
    encode(sha256(convert_to(jsonb_build_object('project_id',pr.id,'wave',p->>'wave','items',p->'items','estimate',est,'ceiling',ceil_c)::text,'UTF8')),'hex'),
    p->>'idempotency_key') returning * into w;
  return public.mwcp_wave_view(w);
 elsif p_action='read' then
  select * into w from public.mwcp_waves where id=(p->>'wave_id')::uuid and project_id=pr.id and owner_user_id=u;
  if not found then raise exception 'not_found'; end if;
  return public.mwcp_wave_view(w);
 elsif p_action='list' then
  return jsonb_build_object('project_id',pr.id,'waves',(select coalesce(jsonb_agg(public.mwcp_wave_view(x) order by x.created_at desc),'[]')
   from public.mwcp_waves x where x.project_id=pr.id and x.owner_user_id=u and x.status<>'cancelled'));
 end if;
 raise exception 'unknown_action';
end $$;

-- Confirmed browser session only (the homepage), like job approval: review the itemized wave, then approve its exact manifest.
create function public.mwcp_wave_review(p_owner uuid,p_wave uuid) returns jsonb language plpgsql set search_path=pg_catalog as $$
declare w public.mwcp_waves;
begin
 select * into w from public.mwcp_waves where id=p_wave and owner_user_id=p_owner;
 if not found then raise exception 'not_found'; end if;
 return public.mwcp_wave_view(w)||jsonb_build_object('project_name',(select manifest->>'name' from public.mwcp_projects where id=w.project_id));
end $$;
create function public.mwcp_wave_approve(p_owner uuid,p_wave uuid,p_manifest_hash text,p_expected_version integer) returns jsonb language plpgsql set search_path=pg_catalog as $$
declare w public.mwcp_waves;
begin
 select * into w from public.mwcp_waves where id=p_wave and owner_user_id=p_owner for update;
 if not found then raise exception 'not_found'; end if;
 if w.manifest_hash is distinct from p_manifest_hash then raise exception 'REVISION_CONFLICT'; end if;
 if w.status='approved' and w.expires_at>now() then return public.mwcp_wave_view(w); end if;
 if w.status<>'pending_approval' or w.version is distinct from p_expected_version then raise exception 'REVISION_CONFLICT'; end if;
 update public.mwcp_waves set status='approved',approved_at=now(),expires_at=now()+interval '24 hours',version=version+1,updated_at=now()
  where id=w.id returning * into w;
 return public.mwcp_wave_view(w);
end $$;

-- The execution gateway, as in v0.9, plus: the cover stage, admission into an approved wave and reservation release.
create or replace function public.mwcp_execution(p_hash text,p_resource text,p_action text,p jsonb) returns jsonb
language plpgsql security invoker set search_path=pg_catalog as $$
declare u uuid; pr public.mwcp_projects; j public.mwcp_execution_jobs; basis jsonb; s jsonb; a public.mwcp_media; b jsonb;
 w public.mwcp_waves; item jsonb; model text; credits numeric;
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
   or coalesce(s->>'stage','') not in ('moodboard','references','cover','frames','video')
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
  -- Inside an approved wave the job is admitted at once: the person approved this item and its price with the wave.
  -- The item's credits for the job's model are reserved against the wave ceiling; outside a wave it waits for its own approval.
  if p ? 'wave_id' then
   select * into w from public.mwcp_waves where id=(p->>'wave_id')::uuid and project_id=pr.id and owner_user_id=u for update;
   if not found then raise exception 'not_found'; end if;
   if w.status<>'approved' or w.expires_at<=now() then raise exception 'WAVE_NOT_APPROVED' using detail=jsonb_build_object('wave_id',w.id,'state',public.mwcp_wave_state(w))::text; end if;
   select x into item from jsonb_array_elements(w.items) x where x->>'key'=p->>'item_key';
   if item is null then raise exception 'WAVE_ITEM_UNKNOWN' using detail=jsonb_build_object('wave_id',w.id,'item_key',p->>'item_key')::text; end if;
   model := coalesce(s->'arguments'->'params'->>'model',s->'arguments'->>'model');
   credits := case when model=item->>'model' then (item->>'credits')::numeric when model=item->>'fallback' then (item->>'fallback_credits')::numeric end;
   if credits is null or s->>'stage' is distinct from item->>'stage' then
    raise exception 'WAVE_ITEM_MISMATCH' using detail=jsonb_build_object('item_key',item->>'key','stage',item->>'stage','models',jsonb_build_array(item->>'model',item->>'fallback'),'job_model',model)::text;
   end if;
   if w.reserved_credits+credits>w.ceiling_credits then
    raise exception 'WAVE_BUDGET_EXCEEDED' using detail=jsonb_build_object('wave_id',w.id,'ceiling_credits',w.ceiling_credits,'reserved_credits',w.reserved_credits,'requested_credits',credits)::text;
   end if;
   update public.mwcp_waves set reserved_credits=reserved_credits+credits,updated_at=now() where id=w.id;
   insert into public.mwcp_execution_jobs(project_id,owner_user_id,idempotency_key,spec,source_basis,manifest_hash,state,approved_at,approval_expires_at,wave_id,item_key,reserved_credits)
    values(pr.id,u,p->>'idempotency_key',s,basis,encode(sha256(convert_to(jsonb_build_object('spec',s,'basis',basis)::text,'UTF8')),'hex'),
     'approved',now(),w.expires_at,w.id,item->>'key',credits) returning * into j;
   return public.mwcp_execution_view(j);
  end if;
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
  perform public.mwcp_wave_release(j.wave_id,j.reserved_credits);
  update public.mwcp_execution_jobs set state='provider_failed',error_code=p->>'error_code',reserved_credits=case when wave_id is null then reserved_credits else 0 end,
   version=version+1,updated_at=now() where id=j.id returning * into j;
 elsif p_action='cancel' then
  if j.state='cancelled' then return public.mwcp_execution_view(j); end if;
  if j.state not in ('prepared','approved') then raise exception 'invalid_state'; end if;
  if (p->>'expected_version')::integer is distinct from j.version then raise exception 'REVISION_CONFLICT'; end if;
  perform public.mwcp_wave_release(j.wave_id,j.reserved_credits);
  update public.mwcp_execution_jobs set state='cancelled',reserved_credits=case when wave_id is null then reserved_credits else 0 end,
   version=version+1,updated_at=now() where id=j.id returning * into j;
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

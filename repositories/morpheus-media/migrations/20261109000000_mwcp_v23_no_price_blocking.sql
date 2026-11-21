-- v0.23 no price blocking (owner decision 2026-11-09, Nik: "removing pricing blocking entirely it is too hard to calculate between each
-- service"). A wave item admits its job on the same model (or the item's fallback), route and tool the person approved; the priced
-- arguments are no longer compared, so no job is refused for a price-bearing argument (resolution, quality, grounding) that differs
-- from the frozen estimate. Every other check of mwcp_execution is unchanged: this is the v14 function with that one condition removed.

create or replace function public.mwcp_execution(p_owner text,p_action text,p jsonb) returns jsonb language plpgsql security invoker set search_path=pg_catalog as $$
declare u text:=p_owner; pid text; j public.mwcp_execution_jobs; o public.mwcp_execution_jobs; s jsonb; a public.mwcp_media; b jsonb;
 w public.mwcp_waves; item jsonb; model text; out_events jsonb; head bigint; cursor bigint; lim integer; i integer; link jsonb; link_error text; ids text[]; used integer;
begin
 if u is null then raise exception 'unauthorized' using errcode='28000'; end if;
 pid:=p->>'project_id';
 if not public.mwcp_valid_id(pid) then raise exception 'invalid_request'; end if;
 if p_action='events' then
  cursor := coalesce((p->>'after_seq')::bigint,0); lim:=coalesce((p->>'limit')::integer,50);
  if cursor<0 or lim not between 1 and 100 then raise exception 'invalid_request'; end if;
  select coalesce(max(seq),0) into head from public.mwcp_execution_events where project_id=pid and owner_user_id=u;
  select coalesce(jsonb_agg(to_jsonb(e) - 'owner_user_id' order by seq),'[]') into out_events from
   (select * from public.mwcp_execution_events where project_id=pid and owner_user_id=u and seq>cursor order by seq limit lim) e;
  return jsonb_build_object('kind','morpheus.execution_updates/v2','project_id',pid,'events',out_events,'head_seq',head,
   'next_seq',coalesce((out_events->-1->>'seq')::bigint,cursor),'has_more',head>coalesce((out_events->-1->>'seq')::bigint,cursor));
 elsif p_action='prepare' then
  if coalesce(length(p->>'idempotency_key'),0) not between 8 and 100 then raise exception 'invalid_idempotency_key'; end if;
  s:=p->'spec';
  if jsonb_typeof(s) is distinct from 'object' or octet_length(s::text)>131072
   or coalesce(s->>'provider','') not in ('higgsfield','runway')
   or not public.mwcp_valid_id(s->>'route')
   or coalesce(s->>'tool','') !~ '^[A-Za-z0-9_.:/-]{1,128}$'
   or jsonb_typeof(s->'arguments') is distinct from 'object'
   or coalesce(s->>'schema_hash','') !~ '^[a-f0-9]{64}$'
   or (p->>'workspace_id' is not null and not public.mwcp_valid_id(p->>'workspace_id'))
   or not public.mwcp_execution_spec_io(s) then raise exception 'invalid_request'; end if;
  perform pg_advisory_xact_lock(hashtextextended('mwcp:execution:'||u||':'||(p->>'idempotency_key'),0));
  select * into j from public.mwcp_execution_jobs where owner_user_id=u and idempotency_key=p->>'idempotency_key';
  if found then
   if j.project_id<>pid or j.spec<>s then raise exception 'idempotency_conflict'; end if;
   return public.mwcp_execution_view(j);
  end if;
  -- Two requests for one output never both survive: serialize on the output as well.
  perform pg_advisory_xact_lock(hashtextextended('mwcp:output-job:'||u||':'||pid||':'||coalesce(p->>'output_key',(select x->>'output_key' from public.mwcp_waves w2,jsonb_array_elements(w2.items) x
   where w2.wave_id=p->>'wave_id' and x->>'key'=p->>'item_key'),p->>'idempotency_key'),0));
  -- Every frozen input is a ready media item of this project and owner.
  if exists(select 1 from jsonb_array_elements(coalesce(s->'inputs','[]')) x where not exists(select 1 from public.mwcp_media m
    where m.media_id=x->>'media_id' and m.project_id=pid and m.owner_user_id=u and m.status='ready')) then raise exception 'media_not_ready'; end if;
  if p ? 'wave_id' then
   -- Inside an approved wave the job is admitted at once: the person approved this item and its estimate with the wave.
   select * into w from public.mwcp_waves where wave_id=p->>'wave_id' and project_id=pid and owner_user_id=u for update;
   if not found then raise exception 'not_found'; end if;
   if w.status<>'approved' or w.expires_at<=now() then raise exception 'WAVE_NOT_APPROVED' using detail=jsonb_build_object('wave_id',w.wave_id,'state',public.mwcp_wave_state(w))::text; end if;
   select x into item from jsonb_array_elements(w.items) x where x->>'key'=p->>'item_key';
   if item is null then raise exception 'WAVE_ITEM_UNKNOWN' using detail=jsonb_build_object('wave_id',w.wave_id,'item_key',p->>'item_key')::text; end if;
   model := coalesce(s->'arguments'->'params'->>'model',s->'arguments'->>'model');
   if model is null or (model is distinct from item->>'model' and (item->>'fallback' is null or model is distinct from item->>'fallback'))
    or s->>'route' is distinct from item->>'route' or s->>'tool' is distinct from item->>'tool' then
    raise exception 'WAVE_ITEM_MISMATCH' using detail=jsonb_build_object('item_key',item->>'key','route',item->>'route','models',jsonb_build_array(item->>'model',item->>'fallback'),'job_model',model)::text;
   end if;
   -- No ceiling, but no open tab either: an item admits at most max_jobs jobs that were not cancelled before dispatch.
   select count(*) into used from public.mwcp_execution_jobs where wave_id=w.wave_id and item_key=item->>'key' and state<>'cancelled';
   if used>=(item->>'max_jobs')::int then raise exception 'WAVE_ITEM_USED' using detail=jsonb_build_object('item_key',item->>'key','max_jobs',(item->>'max_jobs')::int)::text; end if;
   insert into public.mwcp_execution_jobs(project_id,owner_user_id,workspace_id,output_key,idempotency_key,spec,manifest_hash,state,approved_at,approval_expires_at,wave_id,item_key)
    values(pid,u,w.workspace_id,item->>'output_key',p->>'idempotency_key',s,encode(sha256(convert_to(s::text,'UTF8')),'hex'),'approved',now(),w.expires_at,w.wave_id,item->>'key') returning * into j;
  else
   insert into public.mwcp_execution_jobs(project_id,owner_user_id,workspace_id,output_key,idempotency_key,spec,manifest_hash)
    values(pid,u,p->>'workspace_id',p->>'output_key',p->>'idempotency_key',s,encode(sha256(convert_to(s::text,'UTF8')),'hex')) returning * into j;
  end if;
  perform public.mwcp_usurp(j);
  return public.mwcp_execution_view(j);
 elsif p_action='prepare_extension' then
  -- The ONE automatic dialogue extension of a clip, covered by the clip's own approval (03).
  if coalesce(length(p->>'idempotency_key'),0) not between 8 and 100 then raise exception 'invalid_idempotency_key'; end if;
  select * into o from public.mwcp_execution_jobs where job_id=p->>'extension_of' and project_id=pid and owner_user_id=u for update;
  if not found then raise exception 'not_found'; end if;
  if o.state<>'ingested' or o.spec->>'route' is distinct from 'clip' or o.extension_of is not null then raise exception 'invalid_state'; end if;
  s:=p->'spec';
  if jsonb_typeof(s) is distinct from 'object' or s->>'route' is distinct from 'clip_extend' or s->>'provider' is distinct from o.spec->>'provider'
   or s->>'tool' is distinct from o.spec->>'tool' or coalesce(s->'arguments'->'params'->>'model','') is distinct from coalesce(o.spec->'arguments'->'params'->>'model','-')
   or coalesce(s->>'schema_hash','') !~ '^[a-f0-9]{64}$' or jsonb_typeof(s->'arguments') is distinct from 'object' or not public.mwcp_execution_spec_io(s) then raise exception 'invalid_request'; end if;
  select * into j from public.mwcp_execution_jobs where extension_of=o.job_id;
  if found then
   if j.spec<>s then raise exception 'EXTENSION_USED' using detail=jsonb_build_object('job_id',o.job_id)::text; end if;
   return public.mwcp_execution_view(j);
  end if;
  insert into public.mwcp_execution_jobs(project_id,owner_user_id,workspace_id,output_key,idempotency_key,spec,manifest_hash,state,approved_at,approval_expires_at,wave_id,item_key,extension_of)
   values(pid,u,o.workspace_id,case when o.output_key is null then null else o.output_key||':extension' end,p->>'idempotency_key',s,encode(sha256(convert_to(s::text,'UTF8')),'hex'),
    'approved',now(),now()+interval '15 minutes',o.wave_id,o.item_key,o.job_id) returning * into j;
  return public.mwcp_execution_view(j);
 end if;
 select * into j from public.mwcp_execution_jobs where job_id=p->>'job_id' and project_id=pid and owner_user_id=u for update;
 if not found then raise exception 'not_found'; end if;
 if p_action='read' then
  return public.mwcp_execution_view(j);
 elsif p_action='bind_inputs' then
  if j.state<>'approved' or j.approval_expires_at<=now() then raise exception 'APPROVAL_REQUIRED'; end if;
  if jsonb_typeof(p->'bindings') is distinct from 'array' or jsonb_array_length(p->'bindings')<>jsonb_array_length(coalesce(j.spec->'inputs','[]')) then raise exception 'invalid_request'; end if;
  for i in 0..jsonb_array_length(p->'bindings')-1 loop
   b := p->'bindings'->i;
   if (b->>'media_id') is distinct from (j.spec->'inputs'->i->>'media_id') or (b->>'role') is distinct from (j.spec->'inputs'->i->>'role')
    or coalesce(b->>'source','') not in ('provider_job','imported') then raise exception 'invalid_request'; end if;
   select * into a from public.mwcp_media where media_id=b->>'media_id' and project_id=pid and owner_user_id=u;
   if a.media_id is null or a.status<>'ready' then raise exception 'media_not_ready'; end if;
   if b->>'source'='provider_job' and (a.provider is distinct from j.spec->>'provider' or a.provider_job_id is distinct from b->>'value') then raise exception 'invalid_request'; end if;
   insert into public.mwcp_execution_inputs(job_id,project_id,owner_user_id,ordinal,role,media_id,provider,value,source)
    values(j.job_id,pid,u,i,b->>'role',a.media_id,j.spec->>'provider',b->>'value',b->>'source') on conflict(job_id,ordinal) do nothing;
  end loop;
  return public.mwcp_execution_view(j);
 elsif p_action='claim' then
  if j.state<>'approved' then raise exception 'APPROVAL_REQUIRED'; end if;
  if (p->>'expected_version')::integer is distinct from j.version then raise exception 'REVISION_CONFLICT'; end if;
  if j.approval_expires_at<=now() then raise exception 'APPROVAL_REQUIRED'; end if;
  if (select count(*) from public.mwcp_execution_inputs where job_id=j.job_id)<>jsonb_array_length(coalesce(j.spec->'inputs','[]')) then raise exception 'provider_inputs_unbound'; end if;
  if public.mwcp_rebuild_waiting(j) then
   raise exception 'REBUILD_WAITING' using detail=jsonb_build_object('wave_id',j.wave_id,'item_key',j.item_key)::text;
  end if;
  update public.mwcp_execution_jobs set state='dispatching',version=version+1,lease_id=gen_random_uuid(),
   lease_expires_at=now()+interval '60 seconds',updated_at=now() where job_id=j.job_id returning * into j;
  return to_jsonb(j)-'owner_user_id';
 elsif p_action in ('response','uncertain') then
  if j.state<>'dispatching' or j.lease_id is distinct from (p->>'lease_id')::uuid then raise exception 'invalid_state'; end if;
  if p_action='response' and (jsonb_typeof(p->'response') is distinct from 'object' or octet_length((p->'response')::text)>524288) then raise exception 'invalid_request'; end if;
  update public.mwcp_execution_jobs set state=case when p_action='response' then 'response_received' else 'needs_reconciliation' end,
   response=case when p_action='response' then p->'response' end,
   error_code=case when p_action='uncertain' then 'dispatch_outcome_unknown' end,version=version+1,updated_at=now()
   where job_id=j.job_id returning * into j;
 elsif p_action='ingest_reserve' then
  if j.state='ingested' then return jsonb_build_object('media_id',null,'status','ingested'); end if;
  if j.state<>'response_received' then raise exception 'invalid_state'; end if;
  if coalesce(p->>'provider_job_id','') !~ '^[A-Za-z0-9_.:-]{1,128}$' or coalesce(p->>'filename','') !~ '^[A-Za-z0-9][A-Za-z0-9_.-]{0,99}$' then raise exception 'invalid_request'; end if;
  select * into a from public.mwcp_media where job_id=j.job_id and provider_job_id=p->>'provider_job_id';
  if not found then
   insert into public.mwcp_media(media_id,owner_user_id,project_id,object_path,mime_type,size,status,metadata,source,provider,provider_job_id,job_id)
    select g,u,pid,pid||'/'||g||'/'||(p->>'filename'),p->>'mime_type',(p->>'size')::bigint,'pending','{}','generation',
     j.spec->>'provider',p->>'provider_job_id',j.job_id from public.mwcp_new_id('media') g returning * into a;
  elsif a.status='pending' and (a.mime_type<>p->>'mime_type' or a.size<>(p->>'size')::bigint) then
   update public.mwcp_media set mime_type=p->>'mime_type',size=(p->>'size')::bigint where media_id=a.media_id returning * into a;
  end if;
  return jsonb_build_object('media_id',a.media_id,'status',a.status,'object_path',a.object_path,'mime_type',a.mime_type,'size',a.size);
 elsif p_action='ingest_finalize' then
  select * into a from public.mwcp_media where media_id=p->>'media_id' and job_id=j.job_id and project_id=pid and owner_user_id=u for update;
  if not found then raise exception 'not_found'; end if;
  if a.status='pending' then
   if j.state<>'response_received' then raise exception 'invalid_state'; end if;
   if coalesce(p->>'sha256','') !~ '^[0-9a-f]{64}$' then raise exception 'invalid_request'; end if;
   if not exists(select 1 from storage.objects o2 where o2.bucket_id='mwcp-media' and o2.name=a.object_path and
    (o2.metadata->>'size')::bigint=a.size and o2.metadata->>'mimetype'=a.mime_type) then raise exception 'storage_object_mismatch'; end if;
   update public.mwcp_media set status='ready',sha256=p->>'sha256',
    width=case when (p->>'width') ~ '^[1-9][0-9]{0,5}$' then (p->>'width')::integer end,
    height=case when (p->>'height') ~ '^[1-9][0-9]{0,5}$' then (p->>'height')::integer end,
    duration_ms=case when (p->>'duration_ms') ~ '^[1-9][0-9]{0,8}$' then (p->>'duration_ms')::integer end,
    metadata=jsonb_build_object('kind','morpheus.provider_output/v2','job_id',j.job_id,'manifest_hash',j.manifest_hash,'provider',j.spec->>'provider',
     'tool',j.spec->>'tool','route',j.spec->>'route','model',coalesce(j.spec->'arguments'->'params'->>'model',j.spec->'arguments'->>'model'),'source_host',p->>'source_host',
     'inputs',public.mwcp_execution_bindings(j.job_id),'ingested_at',now())
    where media_id=a.media_id returning * into a;
  end if;
  -- The frozen association, linked with the job's request order so a slower older job never overtakes a newer one.
  if coalesce((p->>'link')::boolean,false) and j.spec ? 'association' then
   begin
    link := public.mwcp_node_link(pid,u,(j.spec->'association')||jsonb_build_object('media_id',a.media_id,'workspace_id',coalesce(j.spec->'association'->>'workspace_id',j.workspace_id)),j.request_seq,j.job_id);
   exception when others then link_error := sqlerrm;
   end;
  end if;
  return jsonb_build_object('media',public.mwcp_media_json(a)-'object_path','association',link,'association_error',link_error);
 elsif p_action='ingest_complete' then
  if j.state='ingested' then return public.mwcp_execution_view(j); end if;
  if j.state<>'response_received' then raise exception 'invalid_state'; end if;
  select array_agg(value) into ids from jsonb_array_elements_text(p->'media_ids');
  if coalesce(array_length(ids,1),0)=0 or exists(select 1 from unnest(ids) id where not exists(
    select 1 from public.mwcp_media m where m.media_id=id and m.job_id=j.job_id and m.status='ready')) then raise exception 'invalid_state'; end if;
  update public.mwcp_execution_jobs set state='ingested',error_code=null,version=version+1,updated_at=now() where job_id=j.job_id returning * into j;
 elsif p_action='ingest_fail' then
  if j.state='provider_failed' then return public.mwcp_execution_view(j); end if;
  if j.state<>'response_received' or coalesce(p->>'error_code','') !~ '^[a-z_]{1,64}$' then raise exception 'invalid_state'; end if;
  update public.mwcp_execution_jobs set state='provider_failed',error_code=p->>'error_code',version=version+1,updated_at=now() where job_id=j.job_id returning * into j;
 elsif p_action='cancel' then
  if j.state='cancelled' then return public.mwcp_execution_view(j); end if;
  if j.state not in ('prepared','approved') then raise exception 'invalid_state'; end if;
  if (p->>'expected_version')::integer is distinct from j.version then raise exception 'REVISION_CONFLICT'; end if;
  update public.mwcp_execution_jobs set state='cancelled',version=version+1,updated_at=now() where job_id=j.job_id returning * into j;
 elsif p_action='recover' then
  if j.state='needs_reconciliation' then return public.mwcp_execution_view(j); end if;
  if j.state<>'dispatching' or j.lease_expires_at>now() then raise exception 'invalid_state'; end if;
  update public.mwcp_execution_jobs set state='needs_reconciliation',error_code='dispatch_outcome_unknown',version=version+1,updated_at=now()
   where job_id=j.job_id returning * into j;
 elsif p_action='dialogue_check' then
  if coalesce(p->>'outcome','') not in ('complete','extended','flagged','unavailable') then raise exception 'invalid_request'; end if;
  insert into public.mwcp_dialogue_checks(job_id,project_id,owner_user_id,outcome,struck,missing)
   values(j.job_id,pid,u,p->>'outcome',coalesce(p->'struck','[]'),coalesce(p->'missing','[]'));
  return public.mwcp_execution_view(j)||jsonb_build_object('dialogue_checks',(select jsonb_agg(jsonb_build_object('outcome',c.outcome,'struck',c.struck,'missing',c.missing) order by c.check_id)
   from public.mwcp_dialogue_checks c where c.job_id=j.job_id));
 else raise exception 'unknown_action'; end if;
 return public.mwcp_execution_view(j);
end $$;

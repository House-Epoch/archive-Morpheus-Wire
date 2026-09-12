-- Paid semantic transport has its own durable lifecycle. No transition below
-- authorizes replacement of an ambiguous POST or a one-shot retrieval.
create table public.morpheuswire_semantic_submissions (
  id uuid primary key,
  project_id text not null references public.user_projects(id),
  owner_user_id uuid not null references auth.users(id),
  job_id uuid not null references public.morpheuswire_pipeline_jobs(id),
  transport_job_id uuid references public.morpheuswire_pipeline_jobs(id),
  identity jsonb not null,
  request_reference jsonb not null,
  checkpoint_reference jsonb not null,
  request_fingerprint text not null check(request_fingerprint ~ '^[a-f0-9]{64}$'),
  capability jsonb not null,
  provider text not null, model text not null, conversation_id text,
  state text not null check(state in ('prepared','submission_started','provider_acknowledged','retrieval_started','response_received','validated','accepted')),
  version bigint not null default 0,
  provider_request_id text, response_reference jsonb, provider_response_id text,
  created_at timestamptz not null default clock_timestamp(),
  updated_at timestamptz not null default clock_timestamp()
);
create unique index semantic_submission_sequence on public.morpheuswire_semantic_submissions(project_id,(identity->>'sequence'));
create table public.morpheuswire_semantic_submission_events (
  submission_id uuid not null references public.morpheuswire_semantic_submissions(id),
  version bigint not null, state text not null, evidence jsonb not null,
  created_at timestamptz not null default clock_timestamp(),
  primary key(submission_id,version)
);
alter table public.morpheuswire_semantic_submissions enable row level security;
alter table public.morpheuswire_semantic_submission_events enable row level security;
revoke all on public.morpheuswire_semantic_submissions,public.morpheuswire_semantic_submission_events from public,anon,authenticated;
grant select on public.morpheuswire_semantic_submissions,public.morpheuswire_semantic_submission_events to service_role;

create function public.morpheuswire_semantic_submission(
 p_project_id text,p_owner_user_id uuid,p_job_key text,p_fence_token uuid,p_fence_version bigint,
 p_id uuid,p_operation text,p_version bigint,p_data jsonb)
returns jsonb language plpgsql security definer set search_path=public,pg_temp as $$
declare s public.morpheuswire_semantic_submissions%rowtype;
 j public.morpheuswire_pipeline_jobs%rowtype;
 old public.morpheuswire_project_assets%rowtype;
 replacement public.morpheuswire_project_assets%rowtype;
 ref jsonb; reference_key text; next_state text;
begin
 perform pg_advisory_xact_lock(hashtextextended(p_project_id,0));
 perform 1 from public.user_projects where id=p_project_id and owner_user_id=p_owner_user_id;
 if not found then raise exception 'semantic_submission_forbidden'; end if;
 select * into j from public.morpheuswire_pipeline_jobs where project_id=p_project_id
   and owner_user_id=p_owner_user_id and job_key=p_job_key for update;
 if not found then raise exception 'semantic_submission_job_required'; end if;
 select * into s from public.morpheuswire_semantic_submissions where id=p_id for update;
 if found and (s.project_id<>p_project_id or s.owner_user_id<>p_owner_user_id)
   then raise exception 'semantic_submission_identity_conflict'; end if;
 -- Saving an already-paid response is permitted after Stop/lease expiry only
 -- from its original job. It never changes checkpoint/semantic authority.
 if p_operation in ('provider_acknowledged','response_received') and s.transport_job_id=j.id then
   null;
 else
   if j.status<>'running' or coalesce(j.cancel_requested,false)
     then raise exception 'semantic_submission_job_stopped'; end if;
   perform 1 from public.morpheuswire_project_execution_fences where project_id=p_project_id
     and status='held' and owner_job_id=j.id and lease_token=p_fence_token
     and fence_version=p_fence_version and expires_at>clock_timestamp() for update;
   if not found then raise exception 'semantic_submission_stale_fence'; end if;
 end if;
 if p_operation='prepare' then
   if s.id is not null then
     if s.identity is distinct from p_data->'identity'
       or s.request_fingerprint is distinct from p_data->>'request_fingerprint'
       or s.request_reference is distinct from p_data->'request_reference'
       or s.capability is distinct from p_data->'capability'
       or s.provider is distinct from p_data->>'provider' or s.model is distinct from p_data->>'model'
       or s.conversation_id is distinct from p_data->>'conversation_id'
       then raise exception 'semantic_submission_identity_conflict'; end if;
     return to_jsonb(s);
   end if;
   if p_data#>>'{identity,attempt_id}' is distinct from p_id::text
     or coalesce(p_data#>>'{identity,sequence}','') !~ '^[1-9][0-9]*$'
     then raise exception 'semantic_submission_intent_required'; end if;
   foreach reference_key in array array['request_reference','checkpoint_reference'] loop
     ref:=p_data->reference_key;
     perform 1 from public.morpheuswire_project_assets where id=(ref->>'artifact_id')::uuid
       and project_id=p_project_id and asset_kind='ms_artifact'
       and metadata->>'namespace'='semantic-submissions'
       and metadata->>'role'=case when reference_key='checkpoint_reference' then 'checkpoint' else 'manifest' end
       and checksum_sha256=ref->>'sha256' and content_type=ref->>'media_type' and byte_size>0
       and ref->>'durable_uri'='supabase://'||storage_bucket||'/'||storage_object_path;
     if not found then raise exception 'semantic_submission_artifact_unavailable'; end if;
   end loop;
   select * into old from public.morpheuswire_project_assets where id=(p_data#>>'{before,id}')::uuid
     and project_id=p_project_id and logical_path='story_atom/'||(p_data#>>'{identity,project}')||'/store.db' for update;
   if not found or old.checksum_sha256 is distinct from p_data#>>'{before,checksum_sha256}'
     or old.storage_bucket is distinct from p_data#>>'{before,storage_bucket}'
     or old.storage_object_path is distinct from p_data#>>'{before,storage_object_path}'
     then raise exception 'semantic_submission_checkpoint_conflict'; end if;
   select * into replacement from public.morpheuswire_project_assets
     where id=(p_data#>>'{checkpoint_reference,artifact_id}')::uuid;
   if replacement.content_type<>'application/vnd.sqlite3' then raise exception 'semantic_submission_checkpoint_required'; end if;
   insert into public.morpheuswire_semantic_submissions(id,project_id,owner_user_id,job_id,identity,request_reference,
     checkpoint_reference,request_fingerprint,capability,provider,model,conversation_id,state)
     values(p_id,p_project_id,p_owner_user_id,j.id,p_data->'identity',p_data->'request_reference',p_data->'checkpoint_reference',
       p_data->>'request_fingerprint',p_data->'capability',p_data->>'provider',p_data->>'model',p_data->>'conversation_id','prepared') returning * into s;
   update public.morpheuswire_project_assets set storage_bucket=replacement.storage_bucket,
     storage_object_path=replacement.storage_object_path,checksum_sha256=replacement.checksum_sha256,
     byte_size=replacement.byte_size,content_type=replacement.content_type,updated_at=clock_timestamp(),
     metadata=coalesce(metadata,'{}')||jsonb_build_object('immutable_artifact_id',replacement.id)
     where id=old.id;
   insert into public.morpheuswire_semantic_submission_events values(s.id,0,'prepared','{}',clock_timestamp());
   return to_jsonb(s);
 end if;
 if s.id is null or s.version is distinct from p_version then raise exception 'semantic_submission_cas_conflict'; end if;
 next_state:=p_operation;
 if not ((s.state='prepared' and next_state='submission_started')
   or (s.state='submission_started' and next_state='provider_acknowledged')
   or (s.state='provider_acknowledged' and next_state='retrieval_started' and s.capability->>'retrieval'='single_use'
      and s.created_at+make_interval(secs=>(s.capability->>'retention_seconds')::int)>clock_timestamp())
   or (s.state='retrieval_started' and next_state='provider_acknowledged' and p_data->'pending'='true'::jsonb)
   or (s.state in ('provider_acknowledged','retrieval_started') and next_state='response_received')
   or (s.state='response_received' and next_state='validated')
   or (s.state='validated' and next_state='accepted'))
   then raise exception 'semantic_submission_transition_forbidden'; end if;
 if next_state='provider_acknowledged' and s.state='submission_started'
   and s.capability->>'retrieval'='single_use' and coalesce(p_data->>'provider_request_id','') !~ '^[A-Za-z0-9_-]+$'
   then raise exception 'semantic_submission_retrieval_identity_required'; end if;
 if next_state='response_received' then
   ref:=p_data->'response_reference';
   perform 1 from public.morpheuswire_project_assets where id=(ref->>'artifact_id')::uuid
     and project_id=p_project_id and asset_kind='ms_artifact' and metadata->>'namespace'='semantic-submissions'
     and metadata->>'role'='manifest' and checksum_sha256=ref->>'sha256'
     and content_type='application/octet-stream' and ref->>'media_type'=content_type and byte_size>0
     and ref->>'durable_uri'='supabase://'||storage_bucket||'/'||storage_object_path;
   if not found then raise exception 'semantic_submission_response_unavailable'; end if;
 end if;
 update public.morpheuswire_semantic_submissions set state=next_state,version=version+1,updated_at=clock_timestamp(),
   transport_job_id=case when next_state in ('submission_started','retrieval_started') then j.id else transport_job_id end,
   provider_request_id=case when s.state='submission_started' then p_data->>'provider_request_id' else provider_request_id end,
   response_reference=case when next_state='response_received' then p_data->'response_reference' else response_reference end,
   provider_response_id=case when next_state='response_received' then p_data->>'provider_response_id' else provider_response_id end
   where id=p_id returning * into s;
 insert into public.morpheuswire_semantic_submission_events values(s.id,s.version,s.state,p_data,clock_timestamp());
 return to_jsonb(s);
end $$;
revoke all on function public.morpheuswire_semantic_submission(text,uuid,text,uuid,bigint,uuid,text,bigint,jsonb) from public,anon,authenticated;
grant execute on function public.morpheuswire_semantic_submission(text,uuid,text,uuid,bigint,uuid,text,bigint,jsonb) to service_role;

-- A started ledger row is not liveness. Terminal jobs must surface unresolved
-- transport automatically, including legacy attempts with no retrieval ID.
create function public.morpheuswire_semantic_terminal_warning()
returns trigger language plpgsql security definer set search_path=public,pg_temp as $$
declare missing jsonb;
begin
 if new.status not in ('error','failed','complete','completed','cancelled','canceled','interrupted') then return new; end if;
 select jsonb_agg(jsonb_build_object('attempt_id',s.id,'state',s.state,'identity',s.identity,
   'provider_request_id',s.provider_request_id,'capability',s.capability,
   'checkpoint_reference',s.checkpoint_reference,'response_reference',s.response_reference)) into missing
   from public.morpheuswire_semantic_submissions s where s.project_id=new.project_id
   and (s.job_id=new.id or s.transport_job_id=new.id)
   and s.state in ('submission_started','provider_acknowledged','retrieval_started') and s.response_reference is null;
 if missing is not null or new.payload->>'failure_cause'='storyatom_outcome_unknown' then
   insert into public.morpheuswire_workflow_anomalies(id,project_id,severity,code,title,message,evidence)
     values('semantic-outcome:'||new.id::text,new.project_id,'warning','semantic_outcome_unknown',
       'Story provider outcome needs reconciliation',
       'The story job stopped without a saved provider response. Another purchase is blocked.',
       jsonb_build_object('job_id',new.id,'job_status',new.status,'submissions',coalesce(missing,'[]'),
         'legacy_identity_missing',missing is null,'cost_status','unknown','retry_permitted',false))
     on conflict(id) do update set evidence=excluded.evidence,resolved_at=null;
 end if;
 return new;
end $$;
revoke all on function public.morpheuswire_semantic_terminal_warning() from public,anon,authenticated;
create trigger semantic_terminal_warning after insert or update of status,payload
 on public.morpheuswire_pipeline_jobs for each row execute function public.morpheuswire_semantic_terminal_warning();

-- Existing legacy incidents have no submission row to join. Preserve that
-- limitation explicitly; do not fabricate provider identity, usage or cost.
insert into public.morpheuswire_workflow_anomalies(id,project_id,severity,code,title,message,evidence)
 select 'semantic-outcome:'||j.id::text,j.project_id,'warning','semantic_outcome_unknown',
   'Story provider outcome needs reconciliation',
   'The story job stopped without a saved provider response. Another purchase is blocked.',
   jsonb_build_object('job_id',j.id,'job_status',j.status,'submissions','[]'::jsonb,
     'legacy_identity_missing',true,'cost_status','unknown','retry_permitted',false)
 from public.morpheuswire_pipeline_jobs j where j.status in ('error','failed','cancelled','canceled','interrupted')
   and j.payload->>'failure_cause'='storyatom_outcome_unknown'
 on conflict(id) do nothing;

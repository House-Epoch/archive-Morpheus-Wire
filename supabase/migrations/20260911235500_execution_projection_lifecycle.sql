begin;
create function public.morpheuswire_project_execution_lifecycle(p_run_id uuid,p_historical boolean default false)
returns void language plpgsql security definer set search_path=pg_catalog,public as $$
declare r jsonb; b jsonb; j jsonb; current_job jsonb; result jsonb; s text; reason text;
  owner uuid; project text; root uuid; child uuid; diagnostic jsonb; t timestamptz:=clock_timestamp();
  source_start timestamptz; source_end timestamptz;
begin
  select to_jsonb(x) into r from public.morpheuswire_production_runs x where run_id=p_run_id;
  if r is null then return; end if;
  project:=r->>'project_id'; owner:=(r->>'owner_user_id')::uuid;
  root:=extensions.uuid_generate_v5(p_run_id,'morpheus.execution.root/v1');
  insert into public.morpheuswire_execution_spans(id,span_id,trace_id,project_id,owner_user_id,production_run_id,
    operation,stage,actor_type,actor_name,status,reason_code,time_accuracy)
  values(root,root,p_run_id,project,owner,p_run_id,'production_run','execution','system','morpheus','pending','execution_observed','observed')
    on conflict(id) do nothing;
  for j in select to_jsonb(x) from public.morpheuswire_pipeline_jobs x
    where project_id=project and owner_user_id=owner and payload#>>'{ms_director,run_id}'=p_run_id::text
      and payload#>>'{ms_director,operation}' in ('prepare','frames','clips')
      and job_key in ('production_prepare','frame_generation','video_generation') loop
    child:=extensions.uuid_generate_v5((j->>'id')::uuid,'morpheus.execution.job/v1');
    result:=coalesce(j#>'{payload,ms_director_result}',j->'result','{}'::jsonb);
    s:=case j->>'status' when 'complete' then 'complete' when 'error' then 'blocked'
      when 'canceled' then 'canceled' when 'cancelled' then 'canceled' when 'running' then 'running'
      else case when result->>'status'='awaiting_provider' then 'waiting' else 'pending' end end;
    reason:=case s when 'blocked' then coalesce(result->>'reason','production_input_required')
      when 'waiting' then 'provider_wait' else 'pipeline_job_'||s end;
    if not exists(select 1 from public.morpheuswire_execution_spans where id=child) then
      perform public.morpheuswire_start_execution_span(owner,jsonb_build_object('span_id',child,'trace_id',p_run_id,
        'parent_span_id',root,'production_run_id',p_run_id,'project_id',project,'owner_user_id',owner,
        'pipeline_job_id',j->>'id','stage',j#>>'{payload,ms_director,operation}','operation',j->>'job_key',
        'actor_type','worker','actor_name','pipeline_worker','time_accuracy','observed'));
    end if;
    source_start:=(j->>'started_at')::timestamptz;
    source_end:=case when s in ('complete','blocked','failed','canceled') then (j->>'completed_at')::timestamptz end;
    update public.morpheuswire_execution_spans set status=s,reason_code=reason,
      started_at=coalesce(source_start,started_at),
      time_accuracy=case when not p_historical and source_start is not null
        and (s not in ('complete','blocked','failed','canceled') or source_end is not null) then 'exact' else 'observed' end,
      duration_ms=case when not p_historical and source_end>=source_start then (extract(epoch from source_end-source_start)*1000)::bigint end,
      output_reference=coalesce(result->'assembly_reference',result->'result_reference',result->'output_reference'),
      diagnostic_reference=case when s in ('blocked','waiting') then result->'diagnostic_reference' end,
      ended_at=case when s in ('complete','blocked','failed','canceled') then coalesce(source_end,ended_at,t) end,
      metadata=metadata||jsonb_build_object('observed_at',t,'source_updated_at',j->'updated_at',
        'source_started_at',source_start,'source_completed_at',source_end)
        ||case when p_historical then jsonb_build_object('historical_projection',true) else '{}'::jsonb end,
      wait_kind=case when s='waiting' then 'provider_response' when s='blocked' then 'owner_or_operator' when s='pending' then 'worker_claim' end,
      wait_target=case when s in ('waiting','pending','blocked') then j->>'id' end,
      next_action_at=case when s in ('waiting','pending') then (j->>'next_eligible_at')::timestamptz end,
      build_revision=j#>>'{payload,worker_build_revision}',worker_build_revision=j#>>'{payload,worker_build_revision}',
      dispatch_revision=j#>>'{payload,dispatch_revision}',web_build_revision=j#>>'{payload,web_build_revision}',
      source_revision=j->>'expected_authoring_revision',updated_at=t where id=child;
  end loop;
  diagnostic:=public.morpheuswire_refresh_run_diagnostic(project,owner,p_run_id);
  current_job:=public.morpheuswire_current_execution_job(project,owner,p_run_id);
  result:=coalesce(current_job#>'{payload,ms_director_result}',current_job->'result','{}'::jsonb);
  s:=diagnostic->>'status'; reason:=diagnostic->>'reason_code';
  if s='complete' and not (current_job#>>'{payload,ms_director,operation}'='clips' and result->>'assembly_reference' is not null) then
    s:='waiting'; reason:='awaiting_next_production_stage';
  end if;
  if r->>'status'='closed' then s:='canceled'; reason:='owner_stop'; end if;
  if s<>'canceled' and exists(select 1 from public.morpheuswire_provider_recovery rec
      where rec.trace_id=p_run_id and rec.status in ('waiting','response_unavailable','reconciliation_required')
        and not exists(select 1 from public.morpheuswire_reasoning_replacements rr where rr.original_attempt_id=rec.attempt_id)) then
    if exists(select 1 from public.morpheuswire_provider_recovery rec where rec.trace_id=p_run_id
      and rec.status in ('response_unavailable','reconciliation_required')
      and not exists(select 1 from public.morpheuswire_reasoning_replacements rr where rr.original_attempt_id=rec.attempt_id)) then
      s:='blocked'; reason:='provider_recovery_requires_action';
    else s:='waiting'; reason:='provider_recovery_window_active'; end if;
  end if;
  source_start:=(r->>'created_at')::timestamptz;
  source_end:=case when s='canceled' then (r->>'closed_at')::timestamptz
    when s in ('complete','blocked','failed') then (current_job->>'completed_at')::timestamptz end;
  update public.morpheuswire_execution_spans set status=s,reason_code=reason,
    started_at=coalesce(source_start,started_at),
    time_accuracy=case when not p_historical and source_start is not null
      and (s not in ('complete','blocked','failed','canceled') or source_end is not null) then 'exact' else 'observed' end,
    duration_ms=case when not p_historical and source_end>=source_start then (extract(epoch from source_end-source_start)*1000)::bigint end,
    ended_at=case when s in ('complete','blocked','failed','canceled') then coalesce(source_end,ended_at,t) end,
    metadata=metadata||jsonb_build_object('observed_at',t,'source_created_at',source_start,'source_ended_at',source_end)
      ||case when p_historical then jsonb_build_object('historical_projection',true) else '{}'::jsonb end,
    output_reference=case when s='complete' then result->'assembly_reference' end,
    diagnostic_reference=diagnostic->'diagnostic_reference',
    wait_kind=case when s='waiting' then case when reason='awaiting_next_production_stage' then 'stage_dispatch' else 'provider_response' end
      when s='blocked' then 'owner_or_operator' when s='pending' then 'worker_claim' end,
    wait_target=case when s in ('waiting','blocked','pending') then current_job->>'id' end,
    next_action_at=case when s='waiting' then (diagnostic#>>'{snapshot,recovery,window,next_check_at}')::timestamptz end,
    timeout_at=case when s='waiting' then (diagnostic#>>'{snapshot,recovery,window,expires_at}')::timestamptz end,
    dispatch_revision=current_job#>>'{payload,dispatch_revision}',worker_build_revision=current_job#>>'{payload,worker_build_revision}',
    web_build_revision=current_job#>>'{payload,web_build_revision}',build_revision=current_job#>>'{payload,worker_build_revision}',
    updated_at=t where id=root;
end $$;

create function public.morpheuswire_check_execution_invariants(p_run_id uuid)
returns integer language plpgsql security definer set search_path=pg_catalog,public as $$
declare b public.morpheuswire_production_budgets; violation record; count_found integer:=0;
begin
  select * into b from public.morpheuswire_production_budgets where id=p_run_id;
  if not found then return 0; end if;
  update public.morpheuswire_observability_anomalies set resolved_at=clock_timestamp()
    where trace_id=p_run_id and details->>'detector'='runtime_invariants' and resolved_at is null;
  for violation in
    select 'production_attempt' kind,a.id::text identity,'submitted_provider_request_id_missing' reason,'error' severity
      from public.morpheuswire_production_attempts a where run_id=p_run_id and status='submitted' and provider_request_id is null
    union all select 'provider_recovery',rec.attempt_id::text,'provider_recovery_attempt_state_mismatch','error'
      from public.morpheuswire_provider_recovery rec join public.morpheuswire_production_attempts a on a.id=rec.attempt_id
      where rec.trace_id=p_run_id and rec.status<>'recovered' and a.status not in ('submitted','submitting','reconcile_required')
    union all select 'reasoning_replacement',rr.original_attempt_id::text,'replacement_original_identity_mismatch','critical'
      from public.morpheuswire_reasoning_replacements rr join public.morpheuswire_production_attempts a on a.id=rr.original_attempt_id
      where rr.run_id=p_run_id and (rr.original_provider_request_id is distinct from a.provider_request_id
        or rr.original_request_digest is distinct from a.request_digest or rr.original_maximum_micro_usd is distinct from a.maximum_micro_usd)
    union all select 'reasoning_replacement',rr.original_attempt_id::text,'replacement_original_liability_overwritten','critical'
      from public.morpheuswire_reasoning_replacements rr join public.morpheuswire_production_attempts a on a.id=rr.original_attempt_id
      where rr.run_id=p_run_id and a.actual_micro_usd is null and (a.status='canceled' or b.held_micro_usd<a.maximum_micro_usd)
    union all select 'execution_span',s.id::text,'complete_span_missing_end_time','error'
      from public.morpheuswire_execution_spans s where production_run_id=p_run_id and status='complete' and ended_at is null
    union all select 'execution_span',s.id::text,'complete_root_has_active_children','error'
      from public.morpheuswire_execution_spans s where production_run_id=p_run_id and parent_span_id is null and status='complete'
      and exists(select 1 from public.morpheuswire_execution_spans child where child.trace_id=s.trace_id and child.parent_span_id is not null
        and child.status in ('running','waiting','pending'))
    union all select 'run_diagnostic',d.production_run_id::text,'complete_diagnostic_has_active_recovery','error'
      from public.morpheuswire_run_diagnostics d where production_run_id=p_run_id and status='complete'
      and exists(select 1 from public.morpheuswire_provider_recovery rec where rec.trace_id=p_run_id
        and rec.status in ('waiting','response_unavailable','reconciliation_required')
        and not exists(select 1 from public.morpheuswire_reasoning_replacements rr where rr.original_attempt_id=rec.attempt_id))
  loop
    count_found:=count_found+1;
    insert into public.morpheuswire_observability_anomalies(trace_id,project_id,owner_user_id,production_run_id,
      entity_type,entity_id,reason_code,severity,details)
    values(p_run_id,b.project_id,b.owner_user_id,p_run_id,violation.kind,violation.identity,violation.reason,violation.severity,
      jsonb_build_object('detector','runtime_invariants'))
    on conflict(trace_id,entity_type,entity_id,reason_code) do update set last_seen_at=clock_timestamp(),resolved_at=null;
  end loop;
  return count_found;
end $$;

create function public.morpheuswire_project_execution_outbox(p_limit integer default 25)
returns jsonb language plpgsql security definer set search_path=pg_catalog,public as $$
declare e public.morpheuswire_execution_outbox; related record; done integer:=0; failed integer:=0;
  old_projection text:=current_setting('morpheus.observability_projection',true); root uuid;
begin
  if p_limit not between 1 and 100 then raise exception 'execution_projection_batch_invalid'; end if;
  perform set_config('morpheus.observability_projection','true',true);
  for e in select * from public.morpheuswire_execution_outbox where projected_at is null and projection_attempts<5
    and next_attempt_at<=clock_timestamp() order by sequence limit p_limit for update skip locked loop
    begin
      if not pg_try_advisory_xact_lock(hashtextextended(e.production_run_id::text,9173)) then continue; end if;
      if e.entity_type in ('production_attempt','provider_recovery','reasoning_replacement') then
        for related in select id from public.morpheuswire_production_attempts where run_id=e.production_run_id and
          (id=e.entity_id::uuid or id in(select original_attempt_id from public.morpheuswire_reasoning_replacements
            where replacement_attempt_id=e.entity_id::uuid) or id in(select replacement_attempt_id
            from public.morpheuswire_reasoning_replacements where original_attempt_id=e.entity_id::uuid)) loop
          perform public.morpheuswire_project_attempt_trace(related.id,false);
        end loop;
      elsif e.entity_type='reconcile_run' then
        for related in select id from public.morpheuswire_production_attempts where run_id=e.production_run_id loop
          perform public.morpheuswire_project_attempt_trace(related.id,true);
        end loop;
      end if;
      perform public.morpheuswire_project_execution_lifecycle(e.production_run_id,e.entity_type='reconcile_run');
      root:=extensions.uuid_generate_v5(e.production_run_id,'morpheus.execution.root/v1');
      insert into public.morpheuswire_state_transitions(id,trace_id,project_id,owner_user_id,production_run_id,
        entity_type,entity_id,from_state,to_state,reason_code,reason_reference,span_id,created_at,source_sequence,occurred_at,observed_at)
      values(e.id,e.production_run_id,e.project_id,e.owner_user_id,e.production_run_id,e.entity_type,e.entity_id,
        e.from_state,e.to_state,e.reason_code,e.reason_reference,
        case when e.entity_type='pipeline_job' then extensions.uuid_generate_v5(e.entity_id::uuid,'morpheus.execution.job/v1')
          when e.entity_type in ('production_attempt','provider_recovery','reasoning_replacement') then e.entity_id::uuid else root end,e.created_at,e.sequence,e.occurred_at,clock_timestamp())
      on conflict(id) do nothing;
      if e.entity_type='provider_recovery' and e.to_state='response_unavailable' then
        insert into public.morpheuswire_state_transitions(id,trace_id,project_id,owner_user_id,production_run_id,
          entity_type,entity_id,from_state,to_state,reason_code,reason_reference,span_id,created_at,occurred_at,observed_at)
        values(extensions.uuid_generate_v5(e.id,'replacement_required'),e.production_run_id,e.project_id,e.owner_user_id,e.production_run_id,
          'provider_replacement',e.entity_id,'response_unavailable','replacement_required','provider_replacement_required',e.reason_reference,e.entity_id::uuid,e.created_at,e.occurred_at,clock_timestamp())
          on conflict(id) do nothing;
      end if;
      perform public.morpheuswire_check_execution_invariants(e.production_run_id);
      update public.morpheuswire_execution_outbox set projected_at=clock_timestamp(),projection_attempts=projection_attempts+1,error_code=null where id=e.id;
      update public.morpheuswire_observability_anomalies set resolved_at=clock_timestamp()
        where trace_id=e.production_run_id and entity_type='execution_outbox' and entity_id=e.id::text
          and reason_code='execution_projection_parked' and resolved_at is null;
      done:=done+1;
    exception when others then
      failed:=failed+1;
      update public.morpheuswire_execution_outbox set projection_attempts=projection_attempts+1,
        error_code=SQLSTATE,last_projection_error_at=clock_timestamp(),next_attempt_at=clock_timestamp()+interval '60 seconds' where id=e.id;
      if e.projection_attempts+1>=5 then
        begin
          insert into public.morpheuswire_observability_anomalies(trace_id,project_id,owner_user_id,production_run_id,
            entity_type,entity_id,reason_code,severity,details)
          values(e.production_run_id,e.project_id,e.owner_user_id,e.production_run_id,'execution_outbox',e.id::text,
            'execution_projection_parked',case when e.entity_type='reasoning_replacement'
              or e.reason_code in ('provider_response_unavailable','provider_recovery_window_exhausted','provider_replacement_authorized')
              or (e.entity_type='production_attempt' and e.to_state in ('submitted','reconcile_required'))
              then 'critical' else 'warning' end,
            jsonb_build_object('source_entity_type',e.entity_type,'source_entity_id',e.entity_id,
              'source_reason_code',e.reason_code,'projection_attempts',e.projection_attempts+1,'error_code',SQLSTATE))
          on conflict(trace_id,entity_type,entity_id,reason_code) do update set last_seen_at=clock_timestamp(),resolved_at=null;
        exception when others then
          -- Even the failure-reporting path is isolated from the batch.
          raise warning 'execution_projection_parked_anomaly_failed sqlstate=%',SQLSTATE;
        end;
      end if;
      -- This subtransaction has rolled back only read-model writes. The source
      -- transaction committed before this consumer started.
    end;
  end loop;
  perform set_config('morpheus.observability_projection',coalesce(old_projection,''),true);
  return jsonb_build_object('projected',done,'failed',failed);
end $$;
revoke all on function public.morpheuswire_project_execution_lifecycle(uuid,boolean) from public,anon,authenticated;
revoke all on function public.morpheuswire_check_execution_invariants(uuid) from public,anon,authenticated;
revoke all on function public.morpheuswire_project_execution_outbox(integer) from public,anon,authenticated;
grant execute on function public.morpheuswire_project_execution_lifecycle(uuid,boolean) to service_role;
grant execute on function public.morpheuswire_check_execution_invariants(uuid) to service_role;
grant execute on function public.morpheuswire_project_execution_outbox(integer) to service_role;

create function public.morpheuswire_reconcile_execution_projection(p_limit integer default 10)
returns integer language plpgsql security definer set search_path=pg_catalog,public as $$
declare r record; inserted integer:=0; changed integer;
begin
  if p_limit not between 1 and 50 then raise exception 'execution_projection_batch_invalid'; end if;
  for r in select pr.run_id,pr.project_id,pr.owner_user_id,
      greatest(pr.updated_at,coalesce((select max(a.updated_at) from public.morpheuswire_production_attempts a where a.run_id=pr.run_id),pr.updated_at),
        coalesce((select max(j.updated_at) from public.morpheuswire_pipeline_jobs j where j.payload#>>'{ms_director,run_id}'=pr.run_id::text),pr.updated_at),
        coalesce((select max(rec.updated_at) from public.morpheuswire_provider_recovery rec where rec.trace_id=pr.run_id),pr.updated_at),
        coalesce((select max(rr.created_at) from public.morpheuswire_reasoning_replacements rr where rr.run_id=pr.run_id),pr.updated_at)) source_updated_at
    from public.morpheuswire_production_runs pr
    left join public.morpheuswire_execution_spans root on root.id=extensions.uuid_generate_v5(pr.run_id,'morpheus.execution.root/v1')
    where not exists(select 1 from public.morpheuswire_execution_outbox e where e.production_run_id=pr.run_id and e.projected_at is null)
      and (root.id is null or pr.updated_at>root.updated_at
        or exists(select 1 from public.morpheuswire_production_attempts a left join public.morpheuswire_execution_spans s on s.id=a.id
          where a.run_id=pr.run_id and (s.id is null or a.updated_at>s.updated_at))
        or exists(select 1 from public.morpheuswire_pipeline_jobs j left join public.morpheuswire_execution_spans s
          on s.id=extensions.uuid_generate_v5(j.id,'morpheus.execution.job/v1')
          where j.payload#>>'{ms_director,run_id}'=pr.run_id::text and j.job_key in ('production_prepare','frame_generation','video_generation')
          and (s.id is null or j.updated_at>s.updated_at))
        or exists(select 1 from public.morpheuswire_provider_recovery rec left join public.morpheuswire_execution_spans s on s.id=rec.attempt_id
          where rec.trace_id=pr.run_id and (s.id is null or rec.updated_at>s.updated_at))
        or exists(select 1 from public.morpheuswire_reasoning_replacements rr left join public.morpheuswire_execution_spans s on s.id=rr.original_attempt_id
          where rr.run_id=pr.run_id and (s.id is null or rr.created_at>s.updated_at
            or s.metadata->>'replacement_attempt_id' is distinct from rr.replacement_attempt_id::text)))
    order by pr.updated_at desc,pr.run_id limit p_limit loop
    insert into public.morpheuswire_execution_outbox(id,production_run_id,project_id,owner_user_id,entity_type,entity_id,
      to_state,reason_code,facts)
    values(extensions.uuid_generate_v5(r.run_id,'reconcile:'||r.source_updated_at::text),r.run_id,r.project_id,r.owner_user_id,
      'reconcile_run',r.run_id::text,'observed','execution_projection_reconciled',
      jsonb_build_object('source_updated_at',r.source_updated_at,'historical_projection',true)) on conflict(id) do nothing;
    get diagnostics changed=row_count; inserted:=inserted+changed;
  end loop;
  return inserted;
end $$;
revoke all on function public.morpheuswire_reconcile_execution_projection(integer) from public,anon,authenticated;
grant execute on function public.morpheuswire_reconcile_execution_projection(integer) to service_role;
commit;

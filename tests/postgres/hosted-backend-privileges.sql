-- Run only against the authorized staging project after the privilege migration.
-- Actual composed schema and roles, synthetic users, no provider calls. All
-- fixture and financial writes roll back. A raised assertion means failure.
begin;
set local statement_timeout = '30s';
do $proof$
declare
  signature text;
  role_name text;
  args text;
  owner_id uuid := gen_random_uuid();
  foreign_id uuid := gen_random_uuid();
  authorization_id uuid := gen_random_uuid();
  meter_id uuid := gen_random_uuid();
  legacy_id uuid := gen_random_uuid();
  project_key text := 'wp1-role-proof-' || gen_random_uuid()::text;
  reserved jsonb;
  result jsonb;
  lease_id uuid;
  charge_id uuid;
  balance numeric;
  signatures text[] := array[
    'economy_reserve_media_item(uuid,uuid,text,text,text,text,text,text,numeric,numeric,text,numeric,uuid,jsonb)',
    'economy_settle_media_item(uuid,uuid,numeric,numeric,text,text,jsonb)',
    'economy_release_media_item(uuid,uuid,text,jsonb)',
    'economy_settle_postpaid_meter(uuid,numeric,numeric,boolean,text,jsonb)',
    'morpheuswire_prune_telemetry()', 'morpheuswire_publish_staff_outbox_event(uuid)'
  ];
begin
  foreach signature in array signatures loop
    if not has_function_privilege('service_role',signature,'execute') then
      raise exception 'service execution missing: %',signature;
    end if;
    foreach role_name in array array['anon','authenticated'] loop
      if has_function_privilege(role_name,signature,'execute') then
        raise exception 'client execution remains: % %',role_name,signature;
      end if;
      select string_agg('null::'||v,',') into args
        from unnest(string_to_array(split_part(split_part(signature,'(',2),')',1),',')) v;
      perform set_config('role',role_name,true);
      begin
        execute 'select public.'||split_part(signature,'(',1)||'('||coalesce(args,'')||')';
        raise exception 'client RPC unexpectedly succeeded: %',signature;
      exception when insufficient_privilege then null;
      end;
      perform set_config('role','none',true);
    end loop;
  end loop;
  foreach role_name in array array['anon','authenticated'] loop
    perform set_config('role',role_name,true);
    begin
      perform 1 from public.screenwire_pipeline_phase_renumber_backup limit 0;
      raise exception 'client backup read unexpectedly succeeded';
    exception when insufficient_privilege then null;
    end;
    perform set_config('role','none',true);
  end loop;
  if not (select relrowsecurity from pg_class where oid='public.screenwire_pipeline_phase_renumber_backup'::regclass) then
    raise exception 'backup RLS missing';
  end if;

  insert into auth.users(id) values(owner_id),(foreign_id);
  insert into public.morpheuswire_credit_wallets(user_id,balance_credits)
    values(owner_id,100),(foreign_id,100) on conflict(user_id) do update set balance_credits=100;
  insert into public.morpheuswire_media_execution_authorizations
    (id,project_id,stage,actor_id,authoring_revision,idempotency_key)
    values(authorization_id,project_key,'frames',owner_id,'proof-revision',project_key);
  insert into public.morpheuswire_credit_holds
    (id,user_id,pipeline_job_id,hold_credits,tier_id,api_markup_rate,billing_mode)
    values(meter_id,owner_id,project_key||':meter',1,'proof',0,'postpaid_meter'),
          (legacy_id,owner_id,project_key||':legacy',1,'proof',0,'legacy_prepaid');
  perform set_config('role','service_role',true);
  result := public.economy_reserve_media_item(authorization_id,foreign_id,project_key||':frames','frames',
    'frame-1',repeat('a',64),'synthetic','synthetic',1,5,'proof',0,null,'{"authoring_revision":"proof-revision"}');
  if result->>'reason' is distinct from 'authorization_scope_mismatch' then raise exception 'owner guard failed'; end if;
  reserved := public.economy_reserve_media_item(authorization_id,owner_id,project_key||':frames','frames',
    'frame-1',repeat('a',64),'synthetic','synthetic',1,5,'proof',0,null,'{"authoring_revision":"proof-revision"}');
  if reserved->>'transitioned' is distinct from 'true' then raise exception 'reserve failed: %',reserved; end if;
  charge_id := (reserved->>'item_charge_id')::uuid; lease_id := (reserved->>'lease_token')::uuid;
  result := public.economy_reserve_media_item(authorization_id,owner_id,project_key||':frames','frames',
    'frame-1',repeat('a',64),'synthetic','synthetic',1,5,'proof',0,null,'{"authoring_revision":"proof-revision"}');
  if result->>'reason' is distinct from 'already_reserved' then raise exception 'reserve replay failed'; end if;
  result := public.economy_settle_media_item(charge_id,gen_random_uuid(),1,3,'synthetic-request',repeat('b',64),'{}');
  if result->>'reason' is distinct from 'lease_mismatch' then raise exception 'settlement lease guard failed'; end if;
  result := public.economy_settle_media_item(charge_id,lease_id,1,3,'synthetic-request',repeat('b',64),'{}');
  if result->>'transitioned' is distinct from 'true' then raise exception 'settlement failed: %',result; end if;
  result := public.economy_settle_media_item(charge_id,lease_id,1,3,'synthetic-request',repeat('b',64),'{}');
  if result->>'reason' is distinct from 'already_settled' then raise exception 'settlement replay failed'; end if;
  reserved := public.economy_reserve_media_item(authorization_id,owner_id,project_key||':frames','frames',
    'frame-2',repeat('a',64),'synthetic','synthetic',1,5,'proof',0,null,'{"authoring_revision":"proof-revision"}');
  charge_id := (reserved->>'item_charge_id')::uuid; lease_id := (reserved->>'lease_token')::uuid;
  result := public.economy_release_media_item(charge_id,gen_random_uuid(),'unsubmitted','{}');
  if result->>'reason' is distinct from 'lease_mismatch' then raise exception 'release lease guard failed'; end if;
  result := public.economy_release_media_item(charge_id,lease_id,'unsubmitted','{}');
  if result->>'transitioned' is distinct from 'true' then raise exception 'release failed'; end if;
  result := public.economy_release_media_item(charge_id,lease_id,'unsubmitted','{}');
  if result->>'reason' is distinct from 'already_transitioned' then raise exception 'release replay failed'; end if;
  result := public.economy_settle_postpaid_meter(meter_id,1,2,false,'synthetic','{}');
  if result->>'transitioned' is distinct from 'true' then raise exception 'meter failed'; end if;
  result := public.economy_settle_postpaid_meter(meter_id,1,2,false,'synthetic','{}');
  if result->>'reason' is distinct from 'already_transitioned' then raise exception 'meter replay failed'; end if;
  begin
    perform public.economy_settle_postpaid_meter(legacy_id,0,0,true,'synthetic','{}');
    raise exception 'legacy meter reinterpretation allowed';
  exception when others then
    if sqlerrm not like 'wrong_billing_mode:%' then raise; end if;
  end;
  select balance_credits into balance from public.morpheuswire_credit_wallets where user_id=owner_id;
  if balance <> 95 then raise exception 'incorrect owner balance: %',balance; end if;
  select balance_credits into balance from public.morpheuswire_credit_wallets where user_id=foreign_id;
  if balance <> 100 then raise exception 'foreign wallet changed'; end if;
  if public.morpheuswire_publish_staff_outbox_event(gen_random_uuid()) then raise exception 'nonexistent outbox published'; end if;
  perform set_config('role','none',true);
end;
$proof$;
rollback;
select 'passed: hosted roles, owner/lease guards, billing replay; all synthetic writes rolled back' as evidence;

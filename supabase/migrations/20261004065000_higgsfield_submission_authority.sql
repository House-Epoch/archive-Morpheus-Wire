-- Provider extension of 61434. The existing attempt, budget, usage and wallet
-- remain the only liability owners. No common RPC is replaced.
begin;

create function public.morpheuswire_higgsfield_claim(
  p_job_id uuid,p_fence_token uuid,p_fence_version bigint
) returns jsonb language sql immutable set search_path=public,pg_temp as $$
  select jsonb_build_object('job_id',p_job_id,'fence_token',p_fence_token,
    'fence_version',p_fence_version);
$$;
revoke all on function public.morpheuswire_higgsfield_claim(uuid,uuid,bigint)
  from public,anon,authenticated,service_role;

-- Claims supply expiry metadata only. Signature/issuer authority comes from
-- the trusted server compiler's authenticated Storage SDK call, verified
-- original image bytes and canonical project Storage origin. This function
-- does not claim to cryptographically verify an unsigned decoded JWT.
create function public.morpheuswire_higgsfield_input_freshness(p_intent jsonb)
returns void language plpgsql security definer set search_path=public,pg_temp as $$
declare item jsonb; part text; token text; claims jsonb; object_path text;
begin
  for item in select value from jsonb_array_elements(p_intent->'ordered_inputs') loop
    token:=substring(item->>'url' from '[?]token=([A-Za-z0-9_.-]+)$');
    if token is null or array_length(string_to_array(token,'.'),1)<>3
      then raise exception 'higgsfield_storage_issuer_metadata_required'; end if;
    part:=split_part(token,'.',2);
    claims:=convert_from(decode(translate(part,'-_','+/')||
      repeat('=',(4-length(part)%4)%4),'base64'),'UTF8')::jsonb;
    select storage_bucket||'/'||storage_object_path into object_path
      from public.morpheuswire_project_assets where id::text=item->>'asset_id';
    if claims->>'url' is distinct from object_path
      or jsonb_typeof(claims->'iat') is distinct from 'number'
      or jsonb_typeof(claims->'exp') is distinct from 'number'
      or coalesce(claims->>'iat','') !~ '^[0-9]+$'
      or coalesce(claims->>'exp','') !~ '^[0-9]+$'
      or (claims->>'exp')::bigint-(claims->>'iat')::bigint<>86400
      or (claims->>'iat')::bigint>extract(epoch from clock_timestamp())+60
      or (claims->>'exp')::bigint-extract(epoch from clock_timestamp())<3900
      then raise exception 'higgsfield_original_input_url_expired_or_changed'; end if;
  end loop;
end; $$;
revoke all on function public.morpheuswire_higgsfield_input_freshness(jsonb)
  from public,anon,authenticated,service_role;

create function public.morpheuswire_validate_higgsfield_intent(
  p_attempt_id uuid,p_project_id text,p_intent jsonb,
  p_compiled_request_text text,p_request_body_text text
) returns jsonb language plpgsql security definer set search_path=public,pg_temp as $$
declare a public.morpheuswire_production_attempts%rowtype;
  compiled jsonb; body jsonb; ref jsonb; item jsonb;
  profile_id text; model_id text; operation_id text; n integer; i integer;
begin
  select * into a from public.morpheuswire_production_attempts where id=p_attempt_id;
  if not found or a.category<>'video' or a.tariff_snapshot->>'provider'<>'higgsfield'
    then raise exception 'higgsfield_original_attempt_required'; end if;
  compiled:=public.morpheuswire_exact_execution_document(
    p_project_id,a.input_manifest,p_compiled_request_text);
  if jsonb_typeof(p_intent) is distinct from 'object'
    or p_intent-array['schema','provider','model','operation','idempotency_key',
       'endpoint','body_sha256','request_body','compiled_request_sha256','ordered_inputs']<>'{}'::jsonb
    or p_intent->>'schema' is distinct from 'morpheus.higgsfield_submission_intent/v1'
    or p_intent->>'provider' is distinct from 'higgsfield'
    or p_intent->>'compiled_request_sha256' is distinct from a.input_manifest->>'sha256'
    or p_intent->>'idempotency_key' is distinct from compiled->>'idempotency_key'
    or coalesce(p_intent->>'idempotency_key','') !~
      '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
    or p_request_body_text is null or octet_length(p_request_body_text)>32000000
    or encode(sha256(convert_to(p_request_body_text,'UTF8')),'hex') is distinct from p_intent->>'body_sha256'
    then raise exception 'higgsfield_intent_invalid'; end if;
  body:=p_request_body_text::jsonb;
  profile_id:=compiled->>'request_profile_id';
  if profile_id='higgsfield_seedance25_i2v_480p_v1' then
    model_id:='bytedance/seedance-2.5/image-to-video'; operation_id:='image-to-video';
  elsif profile_id='higgsfield_seedance25_r2v_480p_v1' then
    model_id:='bytedance/seedance-2.5/reference-to-video'; operation_id:='reference-to-video';
  else raise exception 'higgsfield_profile_unavailable'; end if;
  if p_intent->>'model' is distinct from model_id
    or p_intent->>'operation' is distinct from operation_id
    or p_intent->>'endpoint' is distinct from 'https://api.higgsfield.ai/'||model_id
    or compiled->>'endpoint' is distinct from '/'||model_id
    or compiled#>>'{profile,provider}' is distinct from 'higgsfield'
    or compiled#>>'{profile,model}' is distinct from model_id
    or compiled#>>'{profile,operation}' is distinct from replace(operation_id,'-','_')
    or a.tariff_snapshot->>'model' is distinct from model_id
    or a.tariff_snapshot->>'operation' is distinct from replace(operation_id,'-','_')
    or compiled->>'request_digest' is distinct from a.request_digest
    or body is distinct from p_intent->'request_body'
    or body is distinct from compiled->'payload'
    or jsonb_typeof(body) is distinct from 'object'
    or body->>'resolution' is distinct from '480p'
    or body->'generate_audio' is distinct from 'true'::jsonb
    or body->>'output_format' is distinct from 'mp4'
    or coalesce(body->>'duration','') !~ '^[0-9]+$'
    or jsonb_typeof(body->'duration') is distinct from 'number'
    or (body->>'duration')::integer not between 4 and 30
    or coalesce(body->>'prompt','')='' or length(body->>'prompt')>2000
    or compiled#>>'{timing,target_duration_ms}' is distinct from
      ((body->>'duration')::integer*1000)::text
    or (operation_id='image-to-video' and body-array['prompt','resolution','duration','generate_audio','output_format',
      'image_url','end_image_url']<>'{}'::jsonb)
    or (operation_id='reference-to-video' and (body-array['prompt','resolution','duration','generate_audio','output_format',
      'image_urls','aspect_ratio']<>'{}'::jsonb or body->>'aspect_ratio' is distinct from '16:9'))
    or jsonb_typeof(p_intent->'ordered_inputs') is distinct from 'array'
    or jsonb_typeof(compiled->'references') is distinct from 'array'
    or jsonb_typeof(compiled->'selected_frame_ids') is distinct from 'array'
    then raise exception 'higgsfield_compiled_body_changed'; end if;
  n:=jsonb_array_length(p_intent->'ordered_inputs');
  if n not between 1 and 10 or n<>jsonb_array_length(compiled->'references')
    or n>jsonb_array_length(compiled->'selected_frame_ids')
    or (operation_id='image-to-video' and n>2)
    then raise exception 'higgsfield_input_count_invalid'; end if;
  for i in 0..n-1 loop
    item:=p_intent->'ordered_inputs'->i; ref:=compiled->'references'->i;
    if jsonb_typeof(item) is distinct from 'object'
      or item-array['role','entity_id','asset_id','checksum_sha256','url']<>'{}'::jsonb
      or item->>'role' is distinct from ref->>'role'
      or not (compiled->'selected_frame_ids' ? (item->>'entity_id'))
      or (ref ? 'entity_id' and item->>'entity_id' is distinct from ref->>'entity_id')
      or item->>'asset_id' is distinct from ref->>'artifact_id'
      or item->>'checksum_sha256' is distinct from ref->>'sha256'
      or item->>'url' is distinct from ref->>'uri'
      or coalesce(item->>'url','') !~ '^https://[^/@?#[:space:]]+/storage/v1/object/sign/'
      or (operation_id='image-to-video' and item->>'role' is distinct from
        case i when 0 then 'opening_anchor' else 'closing_anchor' end)
      or not exists(select 1 from public.morpheuswire_project_assets asset
        where asset.id::text=item->>'asset_id' and asset.project_id=p_project_id
          and asset.checksum_sha256=item->>'checksum_sha256'
          and asset.content_type=ref->>'media_type'
          and asset.content_type in ('image/png','image/jpeg','image/webp')
          and ref->>'durable_uri'='supabase://'||asset.storage_bucket||'/'||asset.storage_object_path
          and right(split_part(item->>'url','?',1),length('/storage/v1/object/sign/'||
            asset.storage_bucket||'/'||asset.storage_object_path))=
            '/storage/v1/object/sign/'||asset.storage_bucket||'/'||asset.storage_object_path)
      then raise exception 'higgsfield_original_input_changed'; end if;
    -- URL replacement is deliberately unsupported until a trusted private
    -- Storage signing validator is frozen. New compiler manifests already
    -- contain the exact authenticated Storage-issued URL and original bytes.
    if operation_id='image-to-video' then
      if body->>(case i when 0 then 'image_url' else 'end_image_url' end)
        is distinct from item->>'url' then raise exception 'higgsfield_body_order_changed'; end if;
    elsif body->'image_urls'->>i is distinct from item->>'url'
      then raise exception 'higgsfield_body_order_changed'; end if;
  end loop;
  if (operation_id='image-to-video' and n=1 and body ? 'end_image_url')
    or (operation_id='reference-to-video' and
      (jsonb_typeof(body->'image_urls') is distinct from 'array'
        or jsonb_array_length(body->'image_urls')<>n))
    then raise exception 'higgsfield_body_order_changed'; end if;
  return compiled;
end; $$;
revoke all on function public.morpheuswire_validate_higgsfield_intent(uuid,text,jsonb,text,text)
  from public,anon,authenticated,service_role;

-- Invoker mode deliberately observes the calling writer's role. Provider RPCs
-- run as the migration owner; generic/direct service writes cannot mint facts.
create function public.morpheuswire_guard_higgsfield_submission()
returns trigger language plpgsql security invoker set search_path=public,pg_temp as $$
declare rpc_owner name; key text;
begin
  if tg_op='INSERT' then
    if new.tariff_snapshot->>'provider'='higgsfield' and
      (new.category<>'video' or new.status<>'reserved'
        or new.provider_request_id is not null
        or coalesce(new.receipt,'{}'::jsonb)<>'{}'::jsonb)
      then raise exception 'higgsfield_provider_rpc_required'; end if;
    return new;
  end if;
  if old.tariff_snapshot->>'provider' is distinct from 'higgsfield'
    and new.tariff_snapshot->>'provider' is distinct from 'higgsfield' then return new; end if;
  if old.tariff_snapshot is distinct from new.tariff_snapshot
    then raise exception 'higgsfield_original_tariff_immutable'; end if;
  if old.receipt ? 'submission_intent' and
    (old.id is distinct from new.id or old.run_id is distinct from new.run_id
      or old.category is distinct from new.category or old.target_id is distinct from new.target_id
      or old.request_digest is distinct from new.request_digest
      or old.input_manifest is distinct from new.input_manifest
      or old.maximum_micro_usd is distinct from new.maximum_micro_usd
      or old.generated_ms is distinct from new.generated_ms
      or old.revision_stamp is distinct from new.revision_stamp
      or old.usage_job_id is distinct from new.usage_job_id
      or old.media_wallet is distinct from new.media_wallet)
    then raise exception 'higgsfield_original_attempt_immutable'; end if;
  select pg_get_userbyid(proowner) into rpc_owner from pg_proc where oid=
    'public.morpheuswire_register_higgsfield_submission_intent(uuid,uuid,uuid,bigint,jsonb,text,text)'::regprocedure;
  foreach key in array array['submission_intent','submission_body_text'] loop
    if old.receipt ? key and old.receipt->key is distinct from new.receipt->key
      then raise exception 'higgsfield_submission_intent_immutable'; end if;
  end loop;
  if (new.receipt is distinct from old.receipt or new.provider_request_id is distinct from old.provider_request_id)
    and current_user is distinct from rpc_owner
    then raise exception 'higgsfield_provider_rpc_required'; end if;
  if old.provider_request_id is not null and new.provider_request_id is distinct from old.provider_request_id
    then raise exception 'higgsfield_purchase_identity_immutable'; end if;
  return new;
end; $$;
revoke all on function public.morpheuswire_guard_higgsfield_submission()
  from public,anon,authenticated,service_role;

create function public.morpheuswire_register_higgsfield_submission_intent(
  p_attempt_id uuid,p_job_id uuid,p_fence_token uuid,p_fence_version bigint,
  p_intent jsonb,p_compiled_request_text text,p_request_body_text text
) returns jsonb language plpgsql security definer set search_path=public,pg_temp as $$
declare a public.morpheuswire_production_attempts%rowtype;
  b public.morpheuswire_production_budgets%rowtype; already boolean; proof jsonb;
begin
  select * into b from public.morpheuswire_production_budgets where id=
    (select run_id from public.morpheuswire_production_attempts where id=p_attempt_id) for update;
  select * into a from public.morpheuswire_production_attempts where id=p_attempt_id for update;
  if a.id is null or b.id is null or a.status<>'submitting' or a.provider_request_id is not null
    or a.job_id is distinct from p_job_id or a.fence_token is distinct from p_fence_token
    or a.fence_version is distinct from p_fence_version
    then raise exception 'higgsfield_original_submission_claim_required'; end if;
  perform public.morpheuswire_validate_higgsfield_intent(p_attempt_id,b.project_id,
    p_intent,p_compiled_request_text,p_request_body_text);
  perform public.morpheuswire_higgsfield_input_freshness(p_intent);
  already:=coalesce(a.receipt ? 'submission_intent',false);
  if already and (a.receipt->'submission_intent' is distinct from p_intent
    or a.receipt->>'submission_body_text' is distinct from p_request_body_text)
    then raise exception 'higgsfield_submission_intent_immutable'; end if;
  if not already then
    update public.morpheuswire_production_attempts set receipt=coalesce(receipt,'{}'::jsonb)||
      jsonb_build_object('submission_intent',p_intent,'submission_body_text',p_request_body_text,
        'higgsfield_submission_claims',jsonb_build_array(public.morpheuswire_higgsfield_claim(
          p_job_id,p_fence_token,p_fence_version)),'higgsfield_replay_used',false),updated_at=clock_timestamp()
      where id=p_attempt_id;
  end if;
  -- The helper sees the immutable intent inside this transaction. A failed
  -- source/claim/hold check rolls registration back before any POST permission.
  proof:=public.morpheuswire_assert_renderer_replay_authority(p_attempt_id,
    b.owner_user_id,b.project_id,p_job_id,p_fence_token,p_fence_version,p_intent);
  if proof->'valid' is distinct from 'true'::jsonb
    then raise exception 'higgsfield_submission_authority_required'; end if;
  return jsonb_build_object('intent',p_intent,'request_body_text',p_request_body_text,
    'may_submit',not already,'replayed',false);
end; $$;
revoke all on function public.morpheuswire_register_higgsfield_submission_intent(uuid,uuid,uuid,bigint,jsonb,text,text)
  from public,anon,authenticated,service_role;
grant execute on function public.morpheuswire_register_higgsfield_submission_intent(uuid,uuid,uuid,bigint,jsonb,text,text)
  to service_role;

create trigger higgsfield_submission_guard before insert or update on public.morpheuswire_production_attempts
  for each row execute function public.morpheuswire_guard_higgsfield_submission();

create function public.morpheuswire_authorize_higgsfield_submission_replay(
  p_attempt_id uuid,p_job_id uuid,p_fence_token uuid,p_fence_version bigint,p_intent jsonb
) returns jsonb language plpgsql security definer set search_path=public,pg_temp as $$
declare a public.morpheuswire_production_attempts%rowtype;
  b public.morpheuswire_production_budgets%rowtype; proof jsonb;
begin
  select * into b from public.morpheuswire_production_budgets where id=
    (select run_id from public.morpheuswire_production_attempts where id=p_attempt_id) for update;
  select * into a from public.morpheuswire_production_attempts where id=p_attempt_id for update;
  if a.id is null or a.receipt->'submission_intent' is distinct from p_intent
    or a.receipt->>'submission_body_text' is null
    then raise exception 'higgsfield_exact_registered_intent_required'; end if;
  perform public.morpheuswire_higgsfield_input_freshness(p_intent);
  proof:=public.morpheuswire_assert_renderer_replay_authority(p_attempt_id,
    b.owner_user_id,b.project_id,p_job_id,p_fence_token,p_fence_version,p_intent);
  if proof->'valid' is distinct from 'true'::jsonb
    then raise exception 'higgsfield_replay_authority_required'; end if;
  if a.receipt->'higgsfield_replay_used' is distinct from 'false'::jsonb then
    return jsonb_build_object('intent',p_intent,'request_body_text',a.receipt->>'submission_body_text',
      'may_submit',false,'replayed',true);
  end if;
  update public.morpheuswire_production_attempts set receipt=receipt||jsonb_build_object(
    'higgsfield_replay_used',true,'higgsfield_submission_claims',
      (receipt->'higgsfield_submission_claims')||jsonb_build_array(
        public.morpheuswire_higgsfield_claim(p_job_id,p_fence_token,p_fence_version))),
    updated_at=clock_timestamp() where id=p_attempt_id;
  return jsonb_build_object('intent',p_intent,'request_body_text',a.receipt->>'submission_body_text',
    'may_submit',true,'replayed',true);
end; $$;
revoke all on function public.morpheuswire_authorize_higgsfield_submission_replay(uuid,uuid,uuid,bigint,jsonb)
  from public,anon,authenticated,service_role;
grant execute on function public.morpheuswire_authorize_higgsfield_submission_replay(uuid,uuid,uuid,bigint,jsonb)
  to service_role;

create function public.morpheuswire_record_higgsfield_submission_receipt(
  p_attempt_id uuid,p_job_id uuid,p_fence_token uuid,p_fence_version bigint,p_provider_receipt jsonb
) returns jsonb language plpgsql security definer set search_path=public,pg_temp as $$
declare a public.morpheuswire_production_attempts%rowtype;
  b public.morpheuswire_production_budgets%rowtype; intent jsonb; identity text;
  already boolean; ready boolean; key text; expected text;
begin
  select * into b from public.morpheuswire_production_budgets where id=
    (select run_id from public.morpheuswire_production_attempts where id=p_attempt_id) for update;
  select * into a from public.morpheuswire_production_attempts where id=p_attempt_id for update;
  intent:=a.receipt->'submission_intent'; identity:=p_provider_receipt->>'request_id';
  if a.id is null or b.id is null or a.tariff_snapshot->>'provider'<>'higgsfield'
    or a.status not in ('submitting','reconcile_required','submitted')
    or jsonb_typeof(intent) is distinct from 'object'
    or not (a.receipt->'higgsfield_submission_claims' @> jsonb_build_array(
      public.morpheuswire_higgsfield_claim(p_job_id,p_fence_token,p_fence_version)))
    or jsonb_typeof(p_provider_receipt) is distinct from 'object'
    or p_provider_receipt-array['request_id','provider','model','operation','idempotency_key',
      'endpoint','body_sha256','status_url','cancel_url']<>'{}'::jsonb
    or coalesce(identity,'') !~ '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
    then raise exception 'higgsfield_purchase_receipt_invalid'; end if;
  foreach key in array array['provider','model','operation','idempotency_key','endpoint','body_sha256'] loop
    if p_provider_receipt->key is distinct from intent->key
      then raise exception 'higgsfield_purchase_intent_conflict'; end if;
  end loop;
  foreach key in array array['status_url','cancel_url'] loop
    if p_provider_receipt ? key then
      expected:='/requests/'||identity||'/'||
        case key when 'status_url' then 'status' else 'cancel' end;
      if lower(substring(p_provider_receipt->>key from '^https://([^/?#]+)'))
          not in ('api.higgsfield.ai','api.higgsfield.ai:443')
        or substring(p_provider_receipt->>key from '^https://[^/?#]+(/[^?#]*)') is distinct from expected
        or p_provider_receipt->>key ~ '[#[:space:]]'
        then raise exception 'higgsfield_lifecycle_url_invalid'; end if;
    end if;
    if a.receipt ? key and p_provider_receipt ? key
      and a.receipt->key is distinct from p_provider_receipt->key
      then raise exception 'higgsfield_purchase_url_conflict'; end if;
  end loop;
  already:=a.provider_request_id is not null;
  if already and a.provider_request_id is distinct from identity
    then raise exception 'higgsfield_purchase_identity_conflict'; end if;
  ready:=(a.receipt||p_provider_receipt) ? 'status_url';
  -- This is a late purchase fact, not authority to publish or spend. Its exact
  -- original registered claim remains recordable after the worker loses fence.
  update public.morpheuswire_production_attempts set provider_request_id=identity,
    receipt=receipt||p_provider_receipt,
    status=case when ready then 'submitted' else 'reconcile_required' end,
    updated_at=clock_timestamp() where id=p_attempt_id;
  return jsonb_build_object('recorded',true,'provider_request_id',identity,
    'recovery_ready',ready,'replayed',already);
end; $$;
revoke all on function public.morpheuswire_record_higgsfield_submission_receipt(uuid,uuid,uuid,bigint,jsonb)
  from public,anon,authenticated,service_role;
grant execute on function public.morpheuswire_record_higgsfield_submission_receipt(uuid,uuid,uuid,bigint,jsonb)
  to service_role;

commit;

-- Additive cloud orchestration state. Existing mwcp project/media ownership is unchanged.
begin;
create table public.mwco_records (
 id uuid primary key default gen_random_uuid(),
 owner_user_id uuid not null references auth.users(id),
 kind text not null check(kind in ('connector','run','operation')),
 project_id uuid,
 revision integer not null default 1 check(revision>0),
 idempotency_key text not null check(length(idempotency_key) between 8 and 128),
 request_hash text not null check(length(request_hash)=64),
 data jsonb not null check(jsonb_typeof(data)='object' and octet_length(data::text)<=2097152),
 created_at timestamptz not null default now(),
 updated_at timestamptz not null default now(),
 unique(owner_user_id,kind,idempotency_key),
 foreign key(project_id,owner_user_id) references public.mwcp_projects(id,owner_user_id)
);
create index mwco_records_owner_kind on public.mwco_records(owner_user_id,kind,created_at);
alter table public.mwco_records enable row level security;
revoke all on public.mwco_records from public,anon,authenticated;
grant all on public.mwco_records to service_role;
-- All browser and model access passes through authenticated server endpoints; no raw credential reads.
create function public.mwco_create(p_owner uuid,p_kind text,p_project uuid,p_key text,p_hash text,p_data jsonb)
returns jsonb language plpgsql security invoker set search_path=pg_catalog as $$
declare r public.mwco_records;
begin
 perform pg_advisory_xact_lock(hashtextextended('mwco:'||p_owner::text||':'||p_kind||':'||p_key,0));
 select * into r from public.mwco_records where owner_user_id=p_owner and kind=p_kind and idempotency_key=p_key;
 if found then
  if r.request_hash<>p_hash or r.project_id is distinct from p_project then raise exception 'idempotency_conflict'; end if;
  return to_jsonb(r);
 end if;
 insert into public.mwco_records(owner_user_id,kind,project_id,idempotency_key,request_hash,data)
 values(p_owner,p_kind,p_project,p_key,p_hash,p_data) returning * into r;
 return to_jsonb(r);
end $$;
create function public.mwco_cas(p_owner uuid,p_id uuid,p_revision integer,p_data jsonb)
returns jsonb language plpgsql security invoker set search_path=pg_catalog as $$
declare r public.mwco_records; old_state text; new_state text;
begin
 select * into r from public.mwco_records where id=p_id and owner_user_id=p_owner for update;
 if not found then raise exception 'not_found'; end if;
 if r.revision<>p_revision then raise exception 'record_revision_conflict'; end if;
 old_state:=r.data->>'status';new_state:=p_data->>'status';
 if r.kind='operation' and old_state is distinct from new_state then
  if not ((old_state='awaiting_approval' and new_state in ('approved','denied')) or
   (old_state='approved' and new_state in ('dispatching','invalidated')) or
   (old_state='dispatching' and new_state in ('succeeded','provider_error','reconciliation_required')) or
   (old_state='reconciliation_required' and new_state='reconciled')) then raise exception 'invalid_operation_transition'; end if;
 end if;
 if r.kind='run' and old_state is distinct from new_state then
  if not ((old_state='awaiting_reasoning' and new_state in ('awaiting_review','cancelled')) or
   (old_state='awaiting_review' and new_state in ('awaiting_reasoning','completed','cancelled'))) then raise exception 'invalid_run_transition'; end if;
 end if;
 update public.mwco_records set data=p_data,revision=revision+1,updated_at=now() where id=r.id returning * into r;
 return to_jsonb(r);
end $$;
revoke all on function public.mwco_create(uuid,text,uuid,text,text,jsonb),public.mwco_cas(uuid,uuid,integer,jsonb) from public,anon,authenticated;
grant execute on function public.mwco_create(uuid,text,uuid,text,text,jsonb),public.mwco_cas(uuid,uuid,integer,jsonb) to service_role;

-- Narrow Vault access: only the server role can call these wrappers; each checks the record owner.
create schema mwco_private;
revoke all on schema mwco_private from public,anon,authenticated;
grant usage on schema mwco_private to service_role;
create table mwco_private.connector_secrets (
 record_id uuid primary key references public.mwco_records(id),
 secret_id uuid not null,
 revision integer not null default 1
);
alter table mwco_private.connector_secrets enable row level security;
revoke all on mwco_private.connector_secrets from public,anon,authenticated,service_role;
create function mwco_private.credentials(p_owner uuid,p_record uuid,p_expected integer,p_value jsonb)
returns jsonb language plpgsql security definer set search_path=pg_catalog as $$
declare r public.mwco_records; s mwco_private.connector_secrets; value jsonb;
begin
 select * into r from public.mwco_records where id=p_record and owner_user_id=p_owner and kind='connector' for update;
 if not found or r.data->>'status'='revoked' then raise exception 'not_found'; end if;
 select * into s from mwco_private.connector_secrets where record_id=p_record for update;
 if p_value is null then
  if s.secret_id is null then return jsonb_build_object('revision',0,'value','{}'::jsonb); end if;
  select decrypted_secret::jsonb into value from vault.decrypted_secrets where id=s.secret_id;
  return jsonb_build_object('revision',s.revision,'value',value);
 end if;
 if coalesce(s.revision,0)<>p_expected then raise exception 'credential_revision_conflict'; end if;
 if s.secret_id is null then
  insert into mwco_private.connector_secrets(record_id,secret_id)
  values(p_record,vault.create_secret(p_value::text,'mwco-'||p_record::text,'Tenant connector OAuth credentials')) returning * into s;
 else
  perform vault.update_secret(s.secret_id,p_value::text);
  update mwco_private.connector_secrets set revision=revision+1 where record_id=p_record returning * into s;
 end if;
 return jsonb_build_object('revision',s.revision);
end $$;
revoke all on function mwco_private.credentials(uuid,uuid,integer,jsonb) from public,anon,authenticated;
grant execute on function mwco_private.credentials(uuid,uuid,integer,jsonb) to service_role;
create function public.mwco_credentials(p_owner uuid,p_record uuid,p_expected integer default null,p_value jsonb default null)
returns jsonb language sql security invoker set search_path=pg_catalog as $$
 select mwco_private.credentials(p_owner,p_record,p_expected,p_value)
$$;
revoke all on function public.mwco_credentials(uuid,uuid,integer,jsonb) from public,anon,authenticated;
grant execute on function public.mwco_credentials(uuid,uuid,integer,jsonb) to service_role;
commit;

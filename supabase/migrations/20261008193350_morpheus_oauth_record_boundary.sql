-- Additive security records only. No project/story/asset/financial mutation.
-- Issuer-owned records are never synchronized into downloaded projects.
create schema if not exists morpheus_oauth;
revoke all on schema morpheus_oauth from public, anon, authenticated;
grant usage on schema morpheus_oauth to service_role;

create table morpheus_oauth.records (
  kind text not null check (kind in ('client','request','grant','code','access','refresh')),
  record_key text not null check (record_key ~ '^[0-9a-f]{64}$'),
  revision bigint not null default 1 check (revision > 0),
  payload jsonb not null check (
    jsonb_typeof(payload) = 'object'
    and payload @> '{"schema_version":1}'::jsonb
    and payload->>'schema_version' = '1'
    and octet_length(payload::text) <= 32768
  ),
  created_at timestamptz not null default clock_timestamp(),
  updated_at timestamptz not null default clock_timestamp(),
  primary key (kind, record_key)
);
alter table morpheus_oauth.records enable row level security;
revoke all on table morpheus_oauth.records from public, anon, authenticated;
grant select, insert, update, delete on table morpheus_oauth.records to service_role;
create index morpheus_oauth_records_created on morpheus_oauth.records(kind, created_at);

create function public.morpheus_oauth_record_read(p_kind text, p_key text)
returns jsonb language sql stable security invoker
set search_path = pg_catalog, morpheus_oauth
as $$
  select jsonb_build_object('revision', revision, 'payload', payload)
  from morpheus_oauth.records where kind = p_kind and record_key = p_key
$$;
revoke all on function public.morpheus_oauth_record_read(text,text)
  from public, anon, authenticated;
grant execute on function public.morpheus_oauth_record_read(text,text) to service_role;

create function public.morpheus_oauth_record_commit(p_expected jsonb, p_writes jsonb,
  p_require_unexpired jsonb default '[]'::jsonb)
returns boolean language plpgsql security invoker
set search_path = pg_catalog, morpheus_oauth
as $$
declare
  v_item jsonb;
  v_current bigint;
  v_expected bigint;
  v_new_count integer;
begin
  if jsonb_typeof(p_expected) is distinct from 'array'
     or jsonb_typeof(p_writes) is distinct from 'array'
     or jsonb_typeof(p_require_unexpired) is distinct from 'array' then
    raise exception using errcode='22023', message='invalid_auth_transaction';
  end if;
  if jsonb_array_length(p_expected) not between 1 and 16
     or jsonb_array_length(p_writes) not between 1 and 16
     or jsonb_array_length(p_require_unexpired) > 16
     or octet_length(p_expected::text) + octet_length(p_writes::text)
        + octet_length(p_require_unexpired::text) > 131072 then
    raise exception using errcode='22023', message='invalid_auth_transaction';
  end if;
  for v_item in select value from jsonb_array_elements(p_expected) loop
    if jsonb_typeof(v_item) is distinct from 'object'
       or jsonb_typeof(v_item->'kind') is distinct from 'string'
       or jsonb_typeof(v_item->'key') is distinct from 'string'
       or v_item->>'kind' not in ('client','request','grant','code','access','refresh')
       or (v_item->>'key') !~ '^[0-9a-f]{64}$'
       or not (v_item ? 'revision')
       or jsonb_typeof(v_item->'revision') not in ('null','number')
       or (jsonb_typeof(v_item->'revision')='number'
           and ((v_item->>'revision') !~ '^[1-9][0-9]*$'
                or (v_item->>'revision')::numeric > 9223372036854775807)) then
      raise exception using errcode='22023', message='invalid_auth_record';
    end if;
  end loop;
  if (select count(*) <> count(distinct (value->>'kind') || ':' || (value->>'key'))
      from jsonb_array_elements(p_expected))
     or (select count(*) <> count(distinct (value->>'kind') || ':' || (value->>'key'))
         from jsonb_array_elements(p_writes)) then
    raise exception using errcode='22023', message='duplicate_auth_record';
  end if;
  -- Validate the complete write set before locking or changing anything.
  for v_item in select value from jsonb_array_elements(p_writes) loop
    if jsonb_typeof(v_item) is distinct from 'object'
       or jsonb_typeof(v_item->'kind') is distinct from 'string'
       or jsonb_typeof(v_item->'key') is distinct from 'string'
       or not exists (
         select 1 from jsonb_array_elements(p_expected) e
         where e->>'kind'=v_item->>'kind' and e->>'key'=v_item->>'key'
       ) then
      raise exception using errcode='22023', message='unobserved_auth_write';
    end if;
    if jsonb_typeof(v_item->'payload') is distinct from 'object'
       or not coalesce((v_item->'payload') @> '{"schema_version":1}'::jsonb, false)
       or v_item->'payload'->>'schema_version' is distinct from '1'
       or octet_length((v_item->'payload')::text) > 32768 then
      raise exception using errcode='22023', message='invalid_auth_payload';
    end if;
    if v_item->>'kind'='request' and (
      jsonb_typeof(v_item->'payload'->'client_id') is distinct from 'string'
      or length(btrim(v_item->'payload'->>'client_id')) not between 1 and 512
    ) then
      raise exception using errcode='22023', message='invalid_request_client';
    end if;
  end loop;
  for v_item in select value from jsonb_array_elements(p_require_unexpired) loop
    if jsonb_typeof(v_item) is distinct from 'object' or not exists (
      select 1 from jsonb_array_elements(p_expected) e
      where e->>'kind'=v_item->>'kind' and e->>'key'=v_item->>'key'
        and e->'revision' <> 'null'::jsonb
    ) then
      raise exception using errcode='22023', message='invalid_auth_expiry_predicate';
    end if;
  end loop;
  -- Lock absent as well as existing identities in a single deterministic order.
  for v_item in select value from jsonb_array_elements(p_expected)
                 order by value->>'kind', value->>'key' loop
    perform pg_advisory_xact_lock(
      hashtextextended('morpheus_oauth:' || (v_item->>'kind') || ':' || (v_item->>'key'), 0)
    );
    select revision into v_current from morpheus_oauth.records
      where kind=v_item->>'kind' and record_key=v_item->>'key';
    v_expected := (v_item->>'revision')::bigint;
    if v_current is distinct from v_expected then return false; end if;
  end loop;
  select count(*) into v_new_count
    from jsonb_array_elements(p_writes) w
    join jsonb_array_elements(p_expected) e
      on e->>'kind'=w->>'kind' and e->>'key'=w->>'key'
    where e->'revision'='null'::jsonb;
  if v_new_count > 0 then
    -- All capacity checks use one lock, always after the record locks.
    -- No later lock acquisition: multi-client batches cannot invert lock order.
    perform pg_advisory_xact_lock(hashtextextended('morpheus_oauth:capacity',0));
    if (select count(*) from morpheus_oauth.records) + v_new_count > 200000 then
      raise exception using errcode='53300', message='oauth_record_capacity';
    end if;
  end if;
  -- Evaluate against database time after potentially waiting on every lock.
  for v_item in select value from jsonb_array_elements(p_require_unexpired) loop
    if not exists (
      select 1 from morpheus_oauth.records
      where kind=v_item->>'kind' and record_key=v_item->>'key'
        and jsonb_typeof(payload->'expires_at')='number'
        and payload->>'expires_at' ~ '^[1-9][0-9]*$'
        and (payload->>'expires_at')::numeric > extract(epoch from clock_timestamp())
    ) then return false; end if;
  end loop;
  for v_item in select value from jsonb_array_elements(p_writes) loop
    if v_item->>'kind'='client' and not exists (
      select 1 from morpheus_oauth.records
      where kind='client' and record_key=v_item->>'key'
    ) then
      if (select count(*) from morpheus_oauth.records where kind='client') >= 5000
         or (select count(*) from morpheus_oauth.records
          where kind='client' and created_at > clock_timestamp()-interval '1 hour') >= 200 then
        raise exception using errcode='53300', message='oauth_registration_capacity';
      end if;
    end if;
    if v_item->>'kind'='request' and not exists (
      select 1 from morpheus_oauth.records
      where kind='request' and record_key=v_item->>'key'
    ) then
      if (select count(*) from morpheus_oauth.records where kind='request') >= 50000
         or (select count(*) from morpheus_oauth.records where kind='request'
          and payload->>'client_id'=v_item->'payload'->>'client_id'
          and created_at > clock_timestamp()-interval '10 minutes') >= 40 then
        raise exception using errcode='53300', message='oauth_request_capacity';
      end if;
    end if;
    insert into morpheus_oauth.records(kind,record_key,payload)
      values(v_item->>'kind',v_item->>'key',v_item->'payload')
    on conflict(kind,record_key) do update
      set payload=excluded.payload, revision=records.revision+1,
          updated_at=clock_timestamp();
  end loop;
  return true;
end
$$;
revoke all on function public.morpheus_oauth_record_commit(jsonb,jsonb,jsonb)
  from public, anon, authenticated;
grant execute on function public.morpheus_oauth_record_commit(jsonb,jsonb,jsonb) to service_role;
comment on schema morpheus_oauth is
  'Morpheus MCP OAuth authority. Private, service-only; excluded from project synchronization.';

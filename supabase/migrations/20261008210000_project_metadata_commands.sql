-- PROPOSAL: review and test in the existing isolated PostgreSQL harness.
-- Metadata only: no Story Atom, approval, execution, purchase, or source changes.
-- Stage 1: additive schema/functions only; no existing writer is fenced yet.
-- The RPC refuses every command until the separate activation migration installs
-- both correctly bound guards. Deploy revised website writers between stages.

begin;

alter table public.user_projects
  add column metadata_revision bigint not null default 0
  check (metadata_revision >= 0 and metadata_revision <= 9007199254740991);

create table public.morpheuswire_project_metadata_commands (
  schema_version smallint not null default 1 check (schema_version = 1),
  owner_user_id uuid not null,
  command_id uuid not null,
  project_id text not null,
  command_type text not null check (command_type = 'project.rename'),
  expected_metadata_revision bigint not null
    check (expected_metadata_revision >= 0 and expected_metadata_revision < 9007199254740991),
  applied_metadata_revision bigint not null
    check (applied_metadata_revision = expected_metadata_revision + 1),
  request_sha256 text not null check (request_sha256 collate "C" ~ '^[0-9a-f]{64}$'),
  previous_name text not null,
  name text not null,
  committed_at timestamptz not null default clock_timestamp(),
  primary key (owner_user_id, command_id),
  unique (project_id, applied_metadata_revision)
);

comment on table public.morpheuswire_project_metadata_commands is
  'Immutable accepted metadata commands. No story, execution, approval, purchase, '
  'or credential authority. Deliberately retained independently of project rows.';
comment on column public.user_projects.metadata_revision is
  'Accepted display-metadata revision only. Zero is the migration/creation baseline; '
  'not an authoring revision, approval revision, timestamp, or overall project revision.';

alter table public.morpheuswire_project_metadata_commands enable row level security;
revoke all on public.morpheuswire_project_metadata_commands
  from public, anon, authenticated, service_role;
grant select on public.morpheuswire_project_metadata_commands to service_role;
create policy project_metadata_commands_service_read
  on public.morpheuswire_project_metadata_commands
  for select to service_role using (true);

create function public.morpheuswire_rename_project(
  p_project_id text,
  p_owner_user_id uuid,
  p_command_id uuid,
  p_expected_metadata_revision bigint,
  p_name text
)
returns jsonb
language plpgsql
security definer
set search_path = pg_catalog, public, pg_temp
as $$
declare
  project public.user_projects%rowtype;
  mirror public.morpheuswire_projects%rowtype;
  receipt public.morpheuswire_project_metadata_commands%rowtype;
  head public.morpheuswire_project_metadata_commands%rowtype;
  request_hash text;
  canonical_request text;
  previous_marker text;
  replayed boolean := false;
begin
  if auth.role() is distinct from 'service_role' then
    raise exception 'project_metadata_service_required' using errcode = '42501';
  end if;

  -- No accepted revision may coexist with unfenced legacy writers. Creation of
  -- both triggers is atomic in the separate activation migration. Validate the
  -- actual binding and firing shape as well as the names; a disabled, narrowed,
  -- conditional, or wrongly bound trigger does not establish the write boundary.
  if not exists (
    select 1 from pg_catalog.pg_trigger t
    where t.tgrelid = 'public.user_projects'::regclass
      and t.tgname = 'project_metadata_guard'
      and t.tgfoid = 'public.morpheuswire_guard_project_metadata()'::regprocedure
      and not t.tgisinternal and t.tgtype = 23 and t.tgnargs = 0
      and t.tgattr = ''::int2vector and t.tgqual is null
      and (t.tgenabled = 'A' or (t.tgenabled = 'O'
        and current_setting('session_replication_role') <> 'replica'))
  ) or not exists (
    select 1 from pg_catalog.pg_trigger t
    where t.tgrelid = 'public.morpheuswire_projects'::regclass
      and t.tgname = 'project_metadata_mirror_guard'
      and t.tgfoid = 'public.morpheuswire_guard_project_metadata_mirror()'::regprocedure
      and not t.tgisinternal and t.tgtype = 23 and t.tgnargs = 0
      and t.tgattr = ''::int2vector and t.tgqual is null
      and (t.tgenabled = 'A' or (t.tgenabled = 'O'
        and current_setting('session_replication_role') <> 'replica'))
  ) then
    raise sqlstate 'PT503' using message = 'project_metadata_contract_unavailable';
  end if;

  if p_owner_user_id is null or p_command_id is null
    or p_project_id is null
    or p_project_id collate "C" !~ '^[A-Za-z0-9][A-Za-z0-9_.-]{0,199}$'
    or p_expected_metadata_revision is null
    or p_expected_metadata_revision < 0
    or p_expected_metadata_revision >= 9007199254740991
    or p_name is null or char_length(p_name) < 1 or char_length(p_name) > 256
    or p_name <> btrim(p_name)
    -- Explicit ASCII controls, matching Python ord(c)<32 or ord(c)==127.
    -- PostgreSQL text cannot contain U+0000; it rejects that at decoding.
    or p_name collate "C" ~ ('[' || chr(1) || '-' || chr(31) || chr(127) || ']')
  then
    raise sqlstate 'PT400' using message = 'project_metadata_command_invalid';
  end if;

  -- Same normalized fields and UTF-8 byte encoding as core/project_commands.py.
  -- Only U+0020 is trimmed by the shared service. No Unicode normalization.
  -- All fields prohibit the U+001F separator; none are null after validation.
  canonical_request := array_to_string(array[
    'morpheus.project.rename/v1', p_owner_user_id::text, p_command_id::text,
    p_project_id, p_expected_metadata_revision::text, p_name
  ], chr(31));
  request_hash := encode(sha256(convert_to(canonical_request, 'UTF8')), 'hex');

  -- One command per RPC/transaction. Consistent acquisition order:
  -- owner+command identity, canonical project, compatibility project.
  perform pg_advisory_xact_lock(hashtextextended(
    'morpheus.project.metadata.command:' || p_owner_user_id::text || ':' || p_command_id::text,
    0
  ));

  -- Metadata changes no referenced key. Do not conflict unnecessarily with
  -- foreign-key KEY SHARE locks held by asset/job/checkpoint insertions.
  select * into project from public.user_projects
    where id = p_project_id for no key update;
  if not found or project.owner_user_id is distinct from p_owner_user_id then
    raise sqlstate 'PT404' using message = 'project_not_found';
  end if;

  -- Prevent a deleted/recreated row or incomplete reconciliation from resetting
  -- the revision underneath retained receipts. The unique project/version index
  -- also makes accidental reuse of an accepted metadata revision impossible.
  select * into head from public.morpheuswire_project_metadata_commands
    where project_id = p_project_id
    order by applied_metadata_revision desc limit 1;
  if project.metadata_revision = 0 then
    if found then
      raise sqlstate 'PT409' using message = 'project_metadata_reconciliation_required';
    end if;
  elsif not found or head.applied_metadata_revision is distinct from project.metadata_revision
    or head.name is distinct from project.name then
    raise sqlstate 'PT409' using message = 'project_metadata_reconciliation_required';
  end if;

  select * into receipt from public.morpheuswire_project_metadata_commands
    where owner_user_id = p_owner_user_id and command_id = p_command_id;
  if found then
    if receipt.project_id is distinct from p_project_id
      or receipt.command_type is distinct from 'project.rename'
      or receipt.expected_metadata_revision is distinct from p_expected_metadata_revision
      or receipt.name is distinct from p_name
      or receipt.request_sha256 is distinct from request_hash
    then
      raise sqlstate 'PT409' using message = 'project_command_identity_conflict';
    end if;
    if project.metadata_revision < receipt.applied_metadata_revision
      or (project.metadata_revision = receipt.applied_metadata_revision
        and project.name is distinct from receipt.name) then
      raise sqlstate 'PT409' using message = 'project_metadata_reconciliation_required';
    end if;
    replayed := true;
  else
    -- Existing legacy rows without a creation contract remain renameable.
    -- A present contract must have an explicit, confirmed ready state.
    if project.manifest_summary ? 'creationContract'
      and (jsonb_typeof(project.manifest_summary->'creationContract') is distinct from 'object'
        or project.manifest_summary #>> '{creationContract,state}' is distinct from 'ready') then
      raise sqlstate 'PT409' using message = 'project_creation_not_ready';
    end if;
    if project.metadata_revision is distinct from p_expected_metadata_revision then
      raise sqlstate 'PT409' using
        message = 'project_metadata_conflict',
        detail = jsonb_build_object('metadata_revision', project.metadata_revision)::text;
    end if;

    select * into mirror from public.morpheuswire_projects
      where id = p_project_id for no key update;
    if not found or (mirror.owner_user_id is not null
      and mirror.owner_user_id is distinct from p_owner_user_id) then
      raise sqlstate 'PT409' using message = 'project_mirror_reconciliation_required';
    end if;

    previous_marker := current_setting('morpheuswire.project_metadata_command', true);
    perform set_config('morpheuswire.project_metadata_command', 'on', true);

    insert into public.morpheuswire_project_metadata_commands (
      owner_user_id, command_id, project_id, command_type,
      expected_metadata_revision, applied_metadata_revision,
      request_sha256, previous_name, name
    ) values (
      p_owner_user_id, p_command_id, p_project_id, 'project.rename',
      p_expected_metadata_revision, p_expected_metadata_revision + 1,
      request_hash, project.name, p_name
    ) returning * into receipt;

    update public.user_projects
      set name = p_name, metadata_revision = metadata_revision + 1
      where id = p_project_id and owner_user_id = p_owner_user_id
        and metadata_revision = p_expected_metadata_revision
      returning * into project;
    if not found then
      raise sqlstate 'PT409' using message = 'project_metadata_conflict';
    end if;
    update public.morpheuswire_projects set name = p_name where id = p_project_id
      returning * into mirror;
    if not found or mirror.name is distinct from p_name then
      raise exception 'project_metadata_mirror_write_unconfirmed' using errcode = '42501';
    end if;

    perform set_config('morpheuswire.project_metadata_command', coalesce(previous_marker, ''), true);
  end if;

  -- Receipt fields are frozen. Current metadata may be later than the receipt
  -- on replay. Timestamps are not revision/freshness comparators.
  return jsonb_build_object(
    'envelope_schema_version', 1, 'replayed', replayed,
    'receipt', jsonb_build_object(
      'schema_version', receipt.schema_version,
      'command_id', receipt.command_id, 'project_id', receipt.project_id,
      'command_type', receipt.command_type, 'request_sha256', receipt.request_sha256,
      'expected_metadata_revision', receipt.expected_metadata_revision,
      'applied_metadata_revision', receipt.applied_metadata_revision,
      'name', receipt.name, 'committed_at', receipt.committed_at
    ),
    'current', jsonb_build_object(
      'project_id', project.id, 'name', project.name,
      'metadata_revision', project.metadata_revision, 'updated_at', project.updated_at
    ),
    'current_matches_receipt',
      project.metadata_revision = receipt.applied_metadata_revision and project.name = receipt.name
  );
end;
$$;

revoke all on function public.morpheuswire_rename_project(text,uuid,uuid,bigint,text)
  from public, anon, authenticated;
grant execute on function public.morpheuswire_rename_project(text,uuid,uuid,bigint,text)
  to service_role;

create function public.morpheuswire_guard_project_metadata()
returns trigger language plpgsql security invoker
set search_path = pg_catalog, public, pg_temp
as $$
declare command_owner name;
begin
  if tg_op = 'INSERT' then
    if new.metadata_revision is distinct from 0 then
      raise exception 'project_metadata_initial_revision_invalid' using errcode = '42501';
    end if;
    return new;
  end if;
  if row(new.name,new.metadata_revision) is not distinct from row(old.name,old.metadata_revision) then
    return new;
  end if;

  select r.rolname into command_owner from pg_catalog.pg_proc p
    join pg_catalog.pg_roles r on r.oid = p.proowner
    where p.oid = 'public.morpheuswire_rename_project(text,uuid,uuid,bigint,text)'::regprocedure;
  if current_user is distinct from command_owner
    or current_setting('morpheuswire.project_metadata_command',true) is distinct from 'on'
    or new.metadata_revision is distinct from old.metadata_revision + 1 then
    raise exception 'project_metadata_command_required' using errcode = '42501';
  end if;

  -- Marker plus owner role is necessary but not sufficient: a matching accepted
  -- receipt must already be visible. The RPC inserts it in this transaction
  -- before updating either row; this guard does not claim to prove its xmin.
  if not exists (
    select 1 from public.morpheuswire_project_metadata_commands c
    where c.project_id = new.id and c.owner_user_id = new.owner_user_id
      and c.expected_metadata_revision = old.metadata_revision
      and c.applied_metadata_revision = new.metadata_revision
      and c.previous_name = old.name and c.name = new.name
  ) then
    raise exception 'project_metadata_receipt_required' using errcode = '42501';
  end if;
  return new;
end;
$$;

revoke all on function public.morpheuswire_guard_project_metadata()
  from public, anon, authenticated, service_role;

create function public.morpheuswire_guard_project_metadata_mirror()
returns trigger language plpgsql security invoker
set search_path = pg_catalog, public, pg_temp
as $$
declare
  canonical_name text;
  command_owner name;
  sees_all_canonical_rows boolean;
begin
  -- Unrelated updates do not consult, lock, or change canonical metadata.
  if tg_op = 'UPDATE' and new.name is not distinct from old.name then
    return new;
  end if;

  -- An invoker must not interpret a row hidden by RLS as a non-owned project.
  -- Existing compatibility INSERT/name writers are server-side service role;
  -- authenticated compatibility policies in the repository are read-only.
  select (r.rolsuper or r.rolbypassrls or (c.relowner = r.oid and not c.relforcerowsecurity))
    into sees_all_canonical_rows
    from pg_catalog.pg_roles r cross join pg_catalog.pg_class c
    where r.rolname = current_user and c.oid = 'public.user_projects'::regclass;
  if sees_all_canonical_rows is distinct from true then
    raise exception 'project_metadata_mirror_server_writer_required' using errcode = '42501';
  end if;

  -- This intentionally takes no canonical row lock: UPDATE already holds the
  -- mirror row lock. The command acquires canonical then mirror, never reversed.
  select name into canonical_name from public.user_projects where id = new.id;
  if not found then return new; end if;
  if tg_op = 'INSERT' then new.name := canonical_name; return new; end if;

  select r.rolname into command_owner from pg_catalog.pg_proc p
    join pg_catalog.pg_roles r on r.oid = p.proowner
    where p.oid = 'public.morpheuswire_rename_project(text,uuid,uuid,bigint,text)'::regprocedure;
  if current_user is distinct from command_owner
    or current_setting('morpheuswire.project_metadata_command',true) is distinct from 'on' then
    -- Preserve the locked row's accepted name, not a potentially stale SELECT.
    -- Every unrelated field from the old upsert/update remains unchanged.
    new.name := old.name;
  elsif new.name is distinct from canonical_name then
    raise exception 'project_metadata_mirror_name_mismatch' using errcode = '42501';
  end if;
  return new;
end;
$$;

revoke all on function public.morpheuswire_guard_project_metadata_mirror()
  from public, anon, authenticated, service_role;

commit;

-- Required isolated PostgreSQL checks before integration/deployment:
-- * Stage 1 refuses writes/replays with PT503 until both guards are activated;
--   partial/disabled/incorrectly bound or conditional guards also fail closed.
-- * Wrong/no role; owner A against B; fake marker without definer role/receipt.
-- * Concurrent same command returns one receipt; same expected revision with
--   distinct commands yields one winner; changed command payload is rejected.
-- * Unicode/emoji/decomposed text hash parity, explicit ASCII controls, bool/int
--   service validation, and safe-integer boundaries; no Unicode normalization.
-- * Replay after restart/later rename returns original receipt plus current head.
-- * Canonical/mirror update failure rolls back both rows and the receipt.
-- * Legacy status/progress/cover updates and valid incomplete creation upserts
--   work; UPDATE and ON CONFLICT mirror upserts cannot undo a committed rename.
-- * Mirror upsert racing rename, including stale snapshots and foreign-key
--   KEY SHARE holders; no reverse canonical row lock in mirror trigger.
-- * Missing/wrong-owner mirror and deleted/recreated metadata row fail closed.
-- * Actual application roles see all canonical rows when writing the mirror;
--   no production RLS-policy drift is assumed safe from repository text alone.
-- * No approval/source/job/purchase/wallet rows or bytes change.

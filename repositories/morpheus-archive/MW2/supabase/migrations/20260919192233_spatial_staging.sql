-- Production-owned spatial authoring. All writes pass the authorized operation boundary.
create table public.staging_scenes (
  id uuid primary key default gen_random_uuid(),
  account_id uuid not null,
  project_id uuid not null,
  production_id uuid not null unique,
  revision_id uuid not null default gen_random_uuid(),
  schema_version text not null default '1.0',
  state jsonb not null check (jsonb_typeof(state)='object'),
  updated_at timestamptz not null default now(),
  foreign key(account_id,project_id,production_id) references public.productions(account_id,project_id,id),
  unique(account_id,project_id,production_id,id)
);
create table public.storyboards (
  id uuid primary key default gen_random_uuid(),
  account_id uuid not null,
  project_id uuid not null,
  production_id uuid not null unique,
  revision_id uuid not null default gen_random_uuid(),
  state jsonb not null check (jsonb_typeof(state)='object'),
  updated_at timestamptz not null default now(),
  foreign key(account_id,project_id,production_id) references public.productions(account_id,project_id,id)
);
create table public.moments (
  revision_id uuid primary key,
  id uuid not null,
  account_id uuid not null,
  project_id uuid not null,
  production_id uuid not null,
  name text not null check(length(name) between 1 and 120),
  event_id uuid,
  scene_revision_id uuid not null,
  scene_state jsonb not null check(jsonb_typeof(scene_state)='object'),
  capture_storage_path text not null,
  capture_hash text not null check(capture_hash ~ '^[a-f0-9]{64}$'),
  capture_width integer not null check(capture_width>0),
  capture_height integer not null check(capture_height>0),
  lineage_moment_id uuid,
  created_at timestamptz not null default now(),
  foreign key(account_id,project_id,production_id) references public.productions(account_id,project_id,id),
  unique(account_id,production_id,id,revision_id)
);
create index moments_production on public.moments(account_id,production_id,created_at desc);
create table mw2_private.staging_revisions (
  revision_id uuid primary key,
  account_id uuid not null,
  project_id uuid not null,
  production_id uuid not null,
  record_type text not null check(record_type in ('Scene','Storyboard')),
  record_id uuid not null,
  content jsonb not null,
  created_at timestamptz not null default now(),
  foreign key(account_id,project_id,production_id) references public.productions(account_id,project_id,id)
);
create index staging_revisions_production on mw2_private.staging_revisions(account_id,production_id,created_at desc);
alter table mw2_private.staging_revisions enable row level security;
create trigger immutable_staging_revisions before update or delete on mw2_private.staging_revisions for each row execute function mw2_private.reject_mutation();
create trigger immutable_moments before update or delete on public.moments for each row execute function mw2_private.reject_mutation();
do $$ declare table_name text; begin
  foreach table_name in array array['staging_scenes','storyboards','moments'] loop
    execute format('alter table public.%I enable row level security',table_name);
    execute format('revoke all on public.%I from anon,authenticated',table_name);
    execute format('grant select on public.%I to authenticated',table_name);
    execute format('create policy account_read on public.%I for select to authenticated using (account_id in (select id from public.accounts where user_id=(select auth.uid()) and status=''active''))',table_name);
  end loop;
end $$;

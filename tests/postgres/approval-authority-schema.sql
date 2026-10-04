-- Minimal predecessor schema for isolated PostgreSQL contract tests. This is
-- deliberately not a replacement for the repository migration chain.
create table public.user_projects (
 id text primary key, owner_user_id uuid not null, concept jsonb not null default '{}'::jsonb,
 manifest_summary jsonb not null default '{}'::jsonb, current_gate text,
 skeleton_approved_at timestamptz, pre_assets_approved_at timestamptz,
 references_approved_at timestamptz, script_approved_at timestamptz,
 timeline_approved_at timestamptz, video_approved_at timestamptz
);
create table public.morpheuswire_project_assets (
 id uuid primary key, project_id text not null, logical_path text not null,
 asset_kind text not null, storage_bucket text not null, storage_object_path text not null,
 checksum_sha256 text, byte_size bigint not null,
 unique(project_id,logical_path)
);
create table public.morpheuswire_pipeline_jobs (
 id uuid primary key, project_id text not null, owner_user_id uuid,
 job_key text not null, target_phase integer, status text not null,
 payload jsonb not null default '{}'::jsonb, result jsonb not null default '{}'::jsonb,
 cancel_requested boolean not null default false, completed_at timestamptz,
 expected_authoring_revision text, project_fence_token uuid, project_fence_version bigint,
 project_fence_expires_at timestamptz, retry_scope_revision text,
 worker_name text, claimed_by text, started_at timestamptz,
 progress integer not null default 0, message text not null default '', active_phase integer,
 attempt_count integer not null default 0,next_eligible_at timestamptz,
 updated_at timestamptz not null default clock_timestamp()
);
create table public.morpheuswire_storyatom_launch_intents (
 id uuid primary key, project_id text not null, input_revision text not null,
 confirmed_assets jsonb not null,
 accepted_at timestamptz not null default clock_timestamp()
);
create table public.morpheuswire_production_attempts (
 id uuid primary key, run_id uuid, job_id uuid, status text not null
);
create table public.morpheuswire_media_item_charges (
 id uuid primary key,project_id text not null,user_id uuid not null,
 pipeline_job_id text not null,stage text not null,status text not null,
 metadata jsonb not null default '{}'::jsonb
);
create table public.morpheuswire_project_execution_fences (
 project_id text primary key, status text not null,
 owner_job_id uuid references public.morpheuswire_pipeline_jobs(id) on delete set null,
 owner_job_key text,owner_worker_name text,
 lease_token uuid, fence_version bigint not null, expires_at timestamptz,
 heartbeat_at timestamptz,updated_at timestamptz not null default clock_timestamp(),
 released_at timestamptz
);
create function public.economy_reserve_media_item(
 p_authorization_id uuid,p_user_id uuid,p_pipeline_job_id text,p_stage text,
 p_item_id text,p_input_hash text,p_provider text,p_model text,
 p_max_cost_usd numeric,p_reserved_credits numeric,p_tier_id text,
 p_api_markup_rate numeric,p_usage_job_id uuid default null,p_metadata jsonb default '{}'::jsonb
) returns jsonb language sql as $$ select '{"transitioned":true}'::jsonb $$;
grant select,insert,update,delete on public.user_projects,public.morpheuswire_project_assets,
 public.morpheuswire_pipeline_jobs,public.morpheuswire_storyatom_launch_intents,
 public.morpheuswire_production_attempts,public.morpheuswire_project_execution_fences,
 public.morpheuswire_media_item_charges to service_role;

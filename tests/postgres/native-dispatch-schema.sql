-- Test-only native predecessor extension for the isolated PG17 fixture.
-- Never deploy this schema; the real predecessors live in repository migrations.
create table public.morpheuswire_production_budgets (
 id uuid primary key,project_id text not null,owner_user_id uuid not null,state text not null,
 revision_stamp jsonb not null default '{}'::jsonb,held_micro_usd bigint not null default 0,
 updated_at timestamptz not null default clock_timestamp()
);
create table public.morpheuswire_production_runs (
 run_id uuid primary key,project_id text not null,owner_user_id uuid not null,
 context jsonb not null,context_reference jsonb not null,version bigint not null,status text not null,
 close_reason text,closed_at timestamptz,updated_at timestamptz not null default clock_timestamp()
);
create table public.morpheuswire_production_director_finish (run_id uuid primary key);
create table public.morpheuswire_production_director_moments (
 id uuid primary key,run_id uuid not null,generated_media_id uuid
);
create table public.morpheuswire_production_generated_media (
 id uuid primary key,run_id uuid not null,target_kind text not null
);
create table public.morpheuswire_production_frame_lanes(run_id uuid primary key);
create table public.morpheuswire_production_clip_lanes(run_id uuid primary key);
create table public.morpheuswire_production_frame_slots(run_id uuid,frame_id text,position bigint,generated_media_id uuid,accepted_take_id uuid);
create table public.morpheuswire_production_clip_slots(run_id uuid,clip_id text,position bigint,generated_media_id uuid,accepted_take_id uuid);
create table public.morpheuswire_media_execution_authorizations (
 id uuid primary key,project_id text,actor_id uuid,metadata jsonb not null default '{}',status text,
 updated_at timestamptz not null default clock_timestamp()
);
create table public.morpheuswire_usage_jobs(id uuid primary key,status text);
create table public.morpheuswire_credit_holds(id uuid primary key,user_id uuid,pipeline_job_id text,status text);
alter table public.morpheuswire_production_attempts add column usage_job_id uuid;
grant select,insert,update on public.morpheuswire_production_budgets,public.morpheuswire_production_runs,
 public.morpheuswire_production_director_finish,public.morpheuswire_production_director_moments,
 public.morpheuswire_production_generated_media,public.morpheuswire_media_execution_authorizations,
 public.morpheuswire_usage_jobs,public.morpheuswire_credit_holds to service_role;

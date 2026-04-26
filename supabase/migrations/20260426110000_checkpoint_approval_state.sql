-- Durable checkpoint approval state for the web checkpoint workflow.
--
-- The sidecar still keeps logs/ui_workspace_state.json as its local cache, but
-- approval gates must also live in public.user_projects so project listings and
-- cold replicas can derive the current gate without depending on one Railway
-- volume.

alter table public.user_projects
    add column if not exists skeleton_approved_at timestamptz,
    add column if not exists pre_assets_approved_at timestamptz,
    add column if not exists references_approved_at timestamptz,
    add column if not exists timeline_approved_at timestamptz,
    add column if not exists video_approved_at timestamptz,
    add column if not exists current_gate text;

comment on column public.user_projects.current_gate is
    'The active approval gate (skeleton, pre_assets, references, timeline, video) or NULL while the pipeline is running.';

create index if not exists user_projects_current_gate_idx
    on public.user_projects (owner_user_id, current_gate, updated_at desc)
    where current_gate is not null;

create index if not exists user_projects_skeleton_gate_idx
    on public.user_projects (owner_user_id, updated_at desc)
    where skeleton_approved_at is null and current_gate = 'skeleton';

create index if not exists user_projects_pre_assets_gate_idx
    on public.user_projects (owner_user_id, updated_at desc)
    where pre_assets_approved_at is null and current_gate = 'pre_assets';

create index if not exists user_projects_references_gate_idx
    on public.user_projects (owner_user_id, updated_at desc)
    where references_approved_at is null and current_gate = 'references';

create index if not exists user_projects_timeline_gate_idx
    on public.user_projects (owner_user_id, updated_at desc)
    where timeline_approved_at is null and current_gate = 'timeline';

do $$
declare
    existing_check text;
begin
    if to_regclass('public.screenwire_usage_alerts') is null then
        return;
    end if;

    select conname into existing_check
    from pg_constraint
    where conrelid = 'public.screenwire_usage_alerts'::regclass
      and contype = 'c'
      and pg_get_constraintdef(oid) ilike '%alert_kind%in%';

    if existing_check is not null then
        execute format('alter table public.screenwire_usage_alerts drop constraint %I', existing_check);
    end if;
end$$;

alter table public.screenwire_usage_alerts
    add constraint screenwire_usage_alerts_alert_kind_check
    check (alert_kind in (
        'quota_warning',
        'quota_exceeded',
        'cost_spike',
        'failed_jobs_spike',
        'continuity_halt',
        'continuity_score_below_threshold',
        'preflight_estimate',
        'pipeline_stall',
        'checkpoint_timeout',
        'review_gate_stalled'
    ));

create table if not exists public.screenwire_project_checkpoint_log (
    id uuid primary key default gen_random_uuid(),
    project_id text not null,
    gate text not null,
    action text not null check (action in (
        'checkpoint_reached',
        'accepted',
        'edit_requested',
        'new_seed',
        'reference_upload_prompt',
        'continue'
    )),
    feedback text,
    actor_user_id uuid references auth.users(id) on delete set null,
    actor_email citext,
    created_at timestamptz not null default timezone('utc', now())
);

create index if not exists screenwire_checkpoint_log_project_idx
    on public.screenwire_project_checkpoint_log (project_id, created_at desc);

alter table public.screenwire_project_checkpoint_log enable row level security;

drop policy if exists "project owners can read checkpoint log" on public.screenwire_project_checkpoint_log;
create policy "project owners can read checkpoint log"
    on public.screenwire_project_checkpoint_log
    for select
    to authenticated
    using (
        exists (
            select 1
            from public.user_projects up
            where up.id = screenwire_project_checkpoint_log.project_id
              and up.owner_user_id = auth.uid()
        )
    );

drop policy if exists "service role manages checkpoint log" on public.screenwire_project_checkpoint_log;
create policy "service role manages checkpoint log"
    on public.screenwire_project_checkpoint_log
    for all
    to service_role
    using (true)
    with check (true);

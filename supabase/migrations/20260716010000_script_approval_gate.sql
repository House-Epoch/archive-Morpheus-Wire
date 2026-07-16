-- Add the v0.2.1 Script approval rung between References and Timeline.

alter table public.user_projects
    add column if not exists script_approved_at timestamptz;

comment on column public.user_projects.script_approved_at is
    'Approval timestamp for the Beat-authored script and compiled spatial acts.';

comment on column public.user_projects.current_gate is
    'The active approval gate (skeleton, pre_assets, references, script, timeline, video) or NULL while the pipeline is running.';

create index if not exists user_projects_script_gate_idx
    on public.user_projects (owner_user_id, updated_at desc)
    where script_approved_at is null and current_gate = 'script';

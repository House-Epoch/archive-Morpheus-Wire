-- Admin Console: usage tracking, tiered quotas, token / cost accounting.
--
-- The web gateway and pipeline worker emit one row into
-- `screenwire_usage_jobs` per billable unit of work (a pipeline phase, a
-- Replicate generation, an xAI chat/responses call) and one row into
-- `screenwire_token_usage` per LLM call that returns a `usage` payload.
-- Daily aggregates are maintained by `trg_usage_daily_rollup` so the
-- Admin Console dashboard can render month-to-date cards without scanning
-- millions of detail rows. Model pricing is time-versioned so historical
-- cost figures don't drift when list prices change.
--
-- RLS follows the same pattern as the rest of the screenwire_* tables:
-- service role (workers + gateway) writes everything, authenticated users
-- read only rows they own via project membership or team membership.

create extension if not exists pgcrypto;

-- ---------------------------------------------------------------------------
-- Teams: the billing / quota container. Every project belongs to at most
-- one team. A user can belong to multiple teams.
-- ---------------------------------------------------------------------------

create table if not exists public.screenwire_teams (
    id            uuid primary key default gen_random_uuid(),
    slug          text not null unique,
    name          text not null,
    tier          text not null default 'free' check (tier in ('free', 'pro', 'team', 'enterprise')),
    owner_user_id uuid references auth.users(id) on delete set null,
    billing_email text,
    metadata      jsonb not null default '{}'::jsonb,
    created_at    timestamptz not null default timezone('utc', now()),
    updated_at    timestamptz not null default timezone('utc', now())
);

create index if not exists idx_screenwire_teams_owner on public.screenwire_teams(owner_user_id);
create index if not exists idx_screenwire_teams_tier on public.screenwire_teams(tier);

create table if not exists public.screenwire_team_members (
    team_id    uuid not null references public.screenwire_teams(id) on delete cascade,
    user_id    uuid not null references auth.users(id) on delete cascade,
    role       text not null default 'member' check (role in ('owner', 'admin', 'member', 'viewer')),
    created_at timestamptz not null default timezone('utc', now()),
    updated_at timestamptz not null default timezone('utc', now()),
    primary key (team_id, user_id)
);

create index if not exists idx_screenwire_team_members_user on public.screenwire_team_members(user_id);

-- Attach teams to projects. Nullable: existing projects without a team are
-- treated as the owner's personal (free-tier) account.
alter table public.screenwire_projects
    add column if not exists team_id uuid references public.screenwire_teams(id) on delete set null;
create index if not exists idx_screenwire_projects_team on public.screenwire_projects(team_id);

-- ---------------------------------------------------------------------------
-- Model pricing (time-versioned). Each row is the price list in effect
-- from effective_at onward, superseded by the next row with the same
-- (provider, model). Keep rates in USD per 1M tokens for consistency with
-- xAI / OpenAI public pricing so humans can cross-check.
-- per_call_usd covers flat-rate Replicate runs (per-image, per-video) where
-- token accounting doesn't apply.
-- ---------------------------------------------------------------------------

create table if not exists public.screenwire_model_pricing (
    id                      uuid primary key default gen_random_uuid(),
    provider                text not null,
    model                   text not null,
    input_per_1m_usd        numeric(12,6) not null default 0,
    output_per_1m_usd       numeric(12,6) not null default 0,
    reasoning_per_1m_usd    numeric(12,6) not null default 0,
    cached_input_per_1m_usd numeric(12,6) not null default 0,
    per_call_usd            numeric(12,6) not null default 0,
    unit                    text not null default 'token' check (unit in ('token', 'call', 'image', 'second', 'frame')),
    notes                   text,
    effective_at            timestamptz not null default timezone('utc', now()),
    created_at              timestamptz not null default timezone('utc', now())
);

create index if not exists idx_screenwire_model_pricing_lookup
    on public.screenwire_model_pricing(provider, model, effective_at desc);

-- Resolve the rate card in effect at `at_time` for a given (provider, model).
-- Returns an empty row if no pricing exists (caller treats as zero cost).
create or replace function public.resolve_screenwire_model_pricing(
    target_provider text,
    target_model    text,
    at_time         timestamptz default timezone('utc', now())
)
returns public.screenwire_model_pricing
language sql
stable
as $$
    select *
    from public.screenwire_model_pricing
    where provider = target_provider
      and model    = target_model
      and effective_at <= at_time
    order by effective_at desc
    limit 1;
$$;

-- ---------------------------------------------------------------------------
-- Usage jobs: one row per billable unit of work. A pipeline phase, a
-- generate_image call, a chat turn. This is the primary fact table for
-- the Admin Console. It overlaps intentionally with screenwire_pipeline_jobs
-- (the queue runtime table) but serves a different lifetime — pipeline_jobs
-- is pruned with the queue, usage_jobs is retained for billing history.
-- ---------------------------------------------------------------------------

create table if not exists public.screenwire_usage_jobs (
    id                  uuid primary key default gen_random_uuid(),
    project_id          text references public.screenwire_projects(id) on delete set null,
    team_id             uuid references public.screenwire_teams(id) on delete set null,
    user_id             uuid references auth.users(id) on delete set null,
    pipeline_job_id     uuid references public.screenwire_pipeline_jobs(id) on delete set null,
    parent_job_id       uuid references public.screenwire_usage_jobs(id) on delete set null,
    run_id              text,
    job_type            text not null,
    phase               text,
    frame_id            text,
    asset_id            text,
    handler             text,
    status              text not null default 'running' check (status in ('queued', 'running', 'succeeded', 'failed', 'canceled')),
    started_at          timestamptz not null default timezone('utc', now()),
    completed_at        timestamptz,
    duration_ms         integer,
    estimated_cost_usd  numeric(12,6) not null default 0,
    metadata            jsonb not null default '{}'::jsonb,
    created_at          timestamptz not null default timezone('utc', now()),
    updated_at          timestamptz not null default timezone('utc', now())
);

create index if not exists idx_screenwire_usage_jobs_team_created   on public.screenwire_usage_jobs(team_id, created_at desc);
create index if not exists idx_screenwire_usage_jobs_project_created on public.screenwire_usage_jobs(project_id, created_at desc);
create index if not exists idx_screenwire_usage_jobs_user_created    on public.screenwire_usage_jobs(user_id, created_at desc);
create index if not exists idx_screenwire_usage_jobs_status          on public.screenwire_usage_jobs(status, created_at desc);
create index if not exists idx_screenwire_usage_jobs_pipeline        on public.screenwire_usage_jobs(pipeline_job_id) where pipeline_job_id is not null;

-- ---------------------------------------------------------------------------
-- Token usage: one row per LLM call (chat/responses/generate). Always
-- linked to a parent usage_job so we can roll up "cost of phase_2_morpheus"
-- by summing children.
-- ---------------------------------------------------------------------------

create table if not exists public.screenwire_token_usage (
    id                     uuid primary key default gen_random_uuid(),
    usage_job_id           uuid references public.screenwire_usage_jobs(id) on delete set null,
    project_id             text references public.screenwire_projects(id) on delete set null,
    team_id                uuid references public.screenwire_teams(id) on delete set null,
    user_id                uuid references auth.users(id) on delete set null,
    provider               text not null,
    model                  text not null,
    request_kind           text not null default 'chat' check (request_kind in ('chat', 'responses', 'completion', 'image', 'video', 'embedding', 'audio', 'rerank', 'other')),
    input_tokens           integer not null default 0,
    output_tokens          integer not null default 0,
    reasoning_tokens       integer not null default 0,
    cached_input_tokens    integer not null default 0,
    total_tokens           integer generated always as (
        input_tokens + output_tokens + reasoning_tokens + cached_input_tokens
    ) stored,
    input_cost_usd         numeric(12,6) not null default 0,
    output_cost_usd        numeric(12,6) not null default 0,
    reasoning_cost_usd     numeric(12,6) not null default 0,
    cached_input_cost_usd  numeric(12,6) not null default 0,
    per_call_cost_usd      numeric(12,6) not null default 0,
    estimated_cost_usd     numeric(12,6) not null default 0,
    request_id             text,
    prompt_cache_key       text,
    metadata               jsonb not null default '{}'::jsonb,
    created_at             timestamptz not null default timezone('utc', now())
);

create index if not exists idx_screenwire_token_usage_team_created    on public.screenwire_token_usage(team_id, created_at desc);
create index if not exists idx_screenwire_token_usage_project_created on public.screenwire_token_usage(project_id, created_at desc);
create index if not exists idx_screenwire_token_usage_model_created   on public.screenwire_token_usage(provider, model, created_at desc);
create index if not exists idx_screenwire_token_usage_job             on public.screenwire_token_usage(usage_job_id) where usage_job_id is not null;

-- Compute estimated cost for a token_usage row from the current rate card.
-- Trigger-driven so writers don't have to duplicate the math, and so
-- historical rows keep the price that was in effect when they landed.
create or replace function public.compute_screenwire_token_cost()
returns trigger
language plpgsql
as $$
declare
    rate public.screenwire_model_pricing;
    input_cost         numeric(12,6);
    output_cost        numeric(12,6);
    reasoning_cost     numeric(12,6);
    cached_cost        numeric(12,6);
    per_call_cost      numeric(12,6);
begin
    rate := public.resolve_screenwire_model_pricing(new.provider, new.model, coalesce(new.created_at, timezone('utc', now())));

    input_cost     := coalesce(new.input_tokens, 0)        * coalesce(rate.input_per_1m_usd, 0)        / 1000000.0;
    output_cost    := coalesce(new.output_tokens, 0)       * coalesce(rate.output_per_1m_usd, 0)       / 1000000.0;
    reasoning_cost := coalesce(new.reasoning_tokens, 0)    * coalesce(rate.reasoning_per_1m_usd, 0)    / 1000000.0;
    cached_cost    := coalesce(new.cached_input_tokens, 0) * coalesce(rate.cached_input_per_1m_usd, 0) / 1000000.0;
    per_call_cost  := coalesce(rate.per_call_usd, 0);

    -- Writers may pre-compute the cost client-side (e.g. flat-rate
    -- Replicate models where no token usage applies). Only overwrite
    -- a zero estimate so explicit caller math is preserved.
    if coalesce(new.input_cost_usd, 0) = 0 then
        new.input_cost_usd := input_cost;
    end if;
    if coalesce(new.output_cost_usd, 0) = 0 then
        new.output_cost_usd := output_cost;
    end if;
    if coalesce(new.reasoning_cost_usd, 0) = 0 then
        new.reasoning_cost_usd := reasoning_cost;
    end if;
    if coalesce(new.cached_input_cost_usd, 0) = 0 then
        new.cached_input_cost_usd := cached_cost;
    end if;
    if coalesce(new.per_call_cost_usd, 0) = 0 then
        new.per_call_cost_usd := per_call_cost;
    end if;

    if coalesce(new.estimated_cost_usd, 0) = 0 then
        new.estimated_cost_usd :=
            new.input_cost_usd
            + new.output_cost_usd
            + new.reasoning_cost_usd
            + new.cached_input_cost_usd
            + new.per_call_cost_usd;
    end if;

    return new;
end;
$$;

drop trigger if exists trg_compute_screenwire_token_cost on public.screenwire_token_usage;
create trigger trg_compute_screenwire_token_cost
    before insert or update on public.screenwire_token_usage
    for each row execute function public.compute_screenwire_token_cost();

-- ---------------------------------------------------------------------------
-- Daily rollup. One row per (project, date) maintained by triggers on
-- usage_jobs + token_usage. Indexed so 30-day trend queries stay O(30).
-- ---------------------------------------------------------------------------

create table if not exists public.screenwire_project_usage_daily (
    project_id        text not null references public.screenwire_projects(id) on delete cascade,
    team_id           uuid references public.screenwire_teams(id) on delete set null,
    day               date not null,
    jobs_count        integer not null default 0,
    failed_jobs_count integer not null default 0,
    total_tokens      bigint  not null default 0,
    input_tokens      bigint  not null default 0,
    output_tokens     bigint  not null default 0,
    reasoning_tokens  bigint  not null default 0,
    cached_tokens     bigint  not null default 0,
    total_cost_usd    numeric(14,6) not null default 0,
    updated_at        timestamptz not null default timezone('utc', now()),
    primary key (project_id, day)
);

create index if not exists idx_screenwire_usage_daily_team_day on public.screenwire_project_usage_daily(team_id, day desc);

create or replace function public.apply_screenwire_usage_job_rollup()
returns trigger
language plpgsql
as $$
declare
    project_day date;
    resolved_team uuid;
begin
    if new.project_id is null then
        return new;
    end if;
    project_day := (coalesce(new.completed_at, new.started_at, new.created_at, timezone('utc', now())))::date;
    resolved_team := new.team_id;
    if resolved_team is null then
        select team_id into resolved_team
        from public.screenwire_projects
        where id = new.project_id;
    end if;

    insert into public.screenwire_project_usage_daily (
        project_id, team_id, day, jobs_count, failed_jobs_count, total_cost_usd, updated_at
    )
    values (
        new.project_id,
        resolved_team,
        project_day,
        1,
        case when new.status = 'failed' then 1 else 0 end,
        coalesce(new.estimated_cost_usd, 0),
        timezone('utc', now())
    )
    on conflict (project_id, day) do update set
        team_id           = coalesce(excluded.team_id, screenwire_project_usage_daily.team_id),
        jobs_count        = screenwire_project_usage_daily.jobs_count + 1,
        failed_jobs_count = screenwire_project_usage_daily.failed_jobs_count
                            + case when new.status = 'failed' then 1 else 0 end,
        total_cost_usd    = screenwire_project_usage_daily.total_cost_usd + coalesce(new.estimated_cost_usd, 0),
        updated_at        = timezone('utc', now());
    return new;
end;
$$;

drop trigger if exists trg_apply_screenwire_usage_job_rollup on public.screenwire_usage_jobs;
create trigger trg_apply_screenwire_usage_job_rollup
    after insert on public.screenwire_usage_jobs
    for each row execute function public.apply_screenwire_usage_job_rollup();

create or replace function public.apply_screenwire_token_usage_rollup()
returns trigger
language plpgsql
as $$
declare
    project_day date;
    resolved_team uuid;
begin
    if new.project_id is null then
        return new;
    end if;
    project_day := (coalesce(new.created_at, timezone('utc', now())))::date;
    resolved_team := new.team_id;
    if resolved_team is null then
        select team_id into resolved_team
        from public.screenwire_projects
        where id = new.project_id;
    end if;

    insert into public.screenwire_project_usage_daily (
        project_id, team_id, day,
        total_tokens, input_tokens, output_tokens, reasoning_tokens, cached_tokens,
        total_cost_usd, updated_at
    )
    values (
        new.project_id,
        resolved_team,
        project_day,
        coalesce(new.total_tokens, 0),
        coalesce(new.input_tokens, 0),
        coalesce(new.output_tokens, 0),
        coalesce(new.reasoning_tokens, 0),
        coalesce(new.cached_input_tokens, 0),
        coalesce(new.estimated_cost_usd, 0),
        timezone('utc', now())
    )
    on conflict (project_id, day) do update set
        team_id          = coalesce(excluded.team_id, screenwire_project_usage_daily.team_id),
        total_tokens     = screenwire_project_usage_daily.total_tokens     + coalesce(new.total_tokens, 0),
        input_tokens     = screenwire_project_usage_daily.input_tokens     + coalesce(new.input_tokens, 0),
        output_tokens    = screenwire_project_usage_daily.output_tokens    + coalesce(new.output_tokens, 0),
        reasoning_tokens = screenwire_project_usage_daily.reasoning_tokens + coalesce(new.reasoning_tokens, 0),
        cached_tokens    = screenwire_project_usage_daily.cached_tokens    + coalesce(new.cached_input_tokens, 0),
        total_cost_usd   = screenwire_project_usage_daily.total_cost_usd   + coalesce(new.estimated_cost_usd, 0),
        updated_at       = timezone('utc', now());
    return new;
end;
$$;

drop trigger if exists trg_apply_screenwire_token_usage_rollup on public.screenwire_token_usage;
create trigger trg_apply_screenwire_token_usage_rollup
    after insert on public.screenwire_token_usage
    for each row execute function public.apply_screenwire_token_usage_rollup();

-- ---------------------------------------------------------------------------
-- Quotas and tier defaults. Per-team quota overrides a tier default; if no
-- override exists, the tier defaults are looked up from a simple table.
-- ---------------------------------------------------------------------------

create table if not exists public.screenwire_tier_defaults (
    tier                     text primary key check (tier in ('free', 'pro', 'team', 'enterprise')),
    jobs_limit_monthly       integer,
    tokens_limit_monthly     bigint,
    cost_limit_monthly_usd   numeric(12,2),
    alert_threshold_percent  integer not null default 80,
    feature_flags            jsonb not null default '{}'::jsonb,
    updated_at               timestamptz not null default timezone('utc', now())
);

create table if not exists public.screenwire_usage_quotas (
    team_id                 uuid primary key references public.screenwire_teams(id) on delete cascade,
    jobs_limit_monthly      integer,
    tokens_limit_monthly    bigint,
    cost_limit_monthly_usd  numeric(12,2),
    alert_threshold_percent integer,
    feature_flags           jsonb not null default '{}'::jsonb,
    updated_at              timestamptz not null default timezone('utc', now())
);

create table if not exists public.screenwire_usage_alerts (
    id              uuid primary key default gen_random_uuid(),
    team_id         uuid references public.screenwire_teams(id) on delete cascade,
    project_id      text references public.screenwire_projects(id) on delete set null,
    alert_kind      text not null check (alert_kind in ('quota_warning', 'quota_exceeded', 'cost_spike', 'failed_jobs_spike')),
    severity        text not null default 'warning' check (severity in ('info', 'warning', 'critical')),
    percent_used    numeric(6,2),
    message         text not null,
    details         jsonb not null default '{}'::jsonb,
    acknowledged_at timestamptz,
    acknowledged_by uuid references auth.users(id) on delete set null,
    created_at      timestamptz not null default timezone('utc', now())
);

create index if not exists idx_screenwire_usage_alerts_team_created on public.screenwire_usage_alerts(team_id, created_at desc);
create index if not exists idx_screenwire_usage_alerts_open on public.screenwire_usage_alerts(team_id, created_at desc) where acknowledged_at is null;

-- Resolved effective quota for a team (override > tier default).
create or replace function public.resolve_screenwire_team_quota(target_team_id uuid)
returns table (
    tier                    text,
    jobs_limit_monthly      integer,
    tokens_limit_monthly    bigint,
    cost_limit_monthly_usd  numeric(12,2),
    alert_threshold_percent integer,
    feature_flags           jsonb
)
language sql
stable
as $$
    select
        t.tier,
        coalesce(q.jobs_limit_monthly,      d.jobs_limit_monthly)       as jobs_limit_monthly,
        coalesce(q.tokens_limit_monthly,    d.tokens_limit_monthly)     as tokens_limit_monthly,
        coalesce(q.cost_limit_monthly_usd,  d.cost_limit_monthly_usd)   as cost_limit_monthly_usd,
        coalesce(q.alert_threshold_percent, d.alert_threshold_percent, 80) as alert_threshold_percent,
        coalesce(q.feature_flags,           d.feature_flags, '{}'::jsonb)  as feature_flags
    from public.screenwire_teams t
    left join public.screenwire_usage_quotas   q on q.team_id = t.id
    left join public.screenwire_tier_defaults  d on d.tier    = t.tier
    where t.id = target_team_id;
$$;

-- Month-to-date usage snapshot for a team, honoring the team's timezone-less
-- UTC billing month. Called from the Admin Console overview and the quota
-- pre-flight check.
create or replace function public.screenwire_team_usage_mtd(target_team_id uuid)
returns table (
    team_id          uuid,
    month_start      date,
    jobs_count       bigint,
    failed_count     bigint,
    total_tokens     bigint,
    total_cost_usd   numeric(14,6),
    projects_active  bigint
)
language sql
stable
as $$
    with bounds as (
        select date_trunc('month', timezone('utc', now()))::date as start_day
    )
    select
        target_team_id                                  as team_id,
        (select start_day from bounds)                  as month_start,
        coalesce(sum(d.jobs_count), 0)::bigint          as jobs_count,
        coalesce(sum(d.failed_jobs_count), 0)::bigint   as failed_count,
        coalesce(sum(d.total_tokens), 0)::bigint        as total_tokens,
        coalesce(sum(d.total_cost_usd), 0)              as total_cost_usd,
        count(distinct d.project_id)::bigint            as projects_active
    from bounds
    left join public.screenwire_project_usage_daily d
      on d.team_id = target_team_id
     and d.day    >= bounds.start_day
     and d.day    <  (bounds.start_day + interval '1 month')::date;
$$;

-- ---------------------------------------------------------------------------
-- Row-Level Security
-- ---------------------------------------------------------------------------

alter table public.screenwire_teams                 enable row level security;
alter table public.screenwire_team_members          enable row level security;
alter table public.screenwire_model_pricing         enable row level security;
alter table public.screenwire_usage_jobs            enable row level security;
alter table public.screenwire_token_usage           enable row level security;
alter table public.screenwire_project_usage_daily   enable row level security;
alter table public.screenwire_tier_defaults         enable row level security;
alter table public.screenwire_usage_quotas          enable row level security;
alter table public.screenwire_usage_alerts          enable row level security;

create or replace function public.is_screenwire_team_member(target_team_id uuid, target_user_id uuid)
returns boolean
language sql
stable
as $$
    select exists (
        select 1 from public.screenwire_team_members
        where team_id = target_team_id and user_id = target_user_id
    )
    or exists (
        select 1 from public.screenwire_teams
        where id = target_team_id and owner_user_id = target_user_id
    );
$$;

create or replace function public.is_screenwire_team_admin(target_team_id uuid, target_user_id uuid)
returns boolean
language sql
stable
as $$
    select exists (
        select 1 from public.screenwire_team_members
        where team_id = target_team_id
          and user_id = target_user_id
          and role in ('owner', 'admin')
    )
    or exists (
        select 1 from public.screenwire_teams
        where id = target_team_id and owner_user_id = target_user_id
    );
$$;

-- Teams
drop policy if exists "team members can read teams" on public.screenwire_teams;
create policy "team members can read teams"
on public.screenwire_teams
for select
to authenticated
using (public.is_screenwire_team_member(id, auth.uid()));

drop policy if exists "team admins can update teams" on public.screenwire_teams;
create policy "team admins can update teams"
on public.screenwire_teams
for update
to authenticated
using (public.is_screenwire_team_admin(id, auth.uid()))
with check (public.is_screenwire_team_admin(id, auth.uid()));

drop policy if exists "service role manages teams" on public.screenwire_teams;
create policy "service role manages teams"
on public.screenwire_teams
for all
to service_role
using (true)
with check (true);

-- Team members
drop policy if exists "team members can read roster" on public.screenwire_team_members;
create policy "team members can read roster"
on public.screenwire_team_members
for select
to authenticated
using (public.is_screenwire_team_member(team_id, auth.uid()));

drop policy if exists "team admins can update roster" on public.screenwire_team_members;
create policy "team admins can update roster"
on public.screenwire_team_members
for all
to authenticated
using (public.is_screenwire_team_admin(team_id, auth.uid()))
with check (public.is_screenwire_team_admin(team_id, auth.uid()));

drop policy if exists "service role manages team members" on public.screenwire_team_members;
create policy "service role manages team members"
on public.screenwire_team_members
for all
to service_role
using (true)
with check (true);

-- Model pricing: readable by everyone authenticated (UI shows cost labels),
-- writable only by service role.
drop policy if exists "authenticated can read pricing" on public.screenwire_model_pricing;
create policy "authenticated can read pricing"
on public.screenwire_model_pricing
for select
to authenticated
using (true);

drop policy if exists "service role manages pricing" on public.screenwire_model_pricing;
create policy "service role manages pricing"
on public.screenwire_model_pricing
for all
to service_role
using (true)
with check (true);

-- Tier defaults: readable by authenticated, writable only by service role.
drop policy if exists "authenticated can read tier defaults" on public.screenwire_tier_defaults;
create policy "authenticated can read tier defaults"
on public.screenwire_tier_defaults
for select
to authenticated
using (true);

drop policy if exists "service role manages tier defaults" on public.screenwire_tier_defaults;
create policy "service role manages tier defaults"
on public.screenwire_tier_defaults
for all
to service_role
using (true)
with check (true);

-- Usage jobs
drop policy if exists "team members read usage jobs" on public.screenwire_usage_jobs;
create policy "team members read usage jobs"
on public.screenwire_usage_jobs
for select
to authenticated
using (
    (team_id is not null and public.is_screenwire_team_member(team_id, auth.uid()))
    or (project_id is not null and public.is_screenwire_project_member(project_id, auth.uid()))
);

drop policy if exists "service role manages usage jobs" on public.screenwire_usage_jobs;
create policy "service role manages usage jobs"
on public.screenwire_usage_jobs
for all
to service_role
using (true)
with check (true);

-- Token usage
drop policy if exists "team members read token usage" on public.screenwire_token_usage;
create policy "team members read token usage"
on public.screenwire_token_usage
for select
to authenticated
using (
    (team_id is not null and public.is_screenwire_team_member(team_id, auth.uid()))
    or (project_id is not null and public.is_screenwire_project_member(project_id, auth.uid()))
);

drop policy if exists "service role manages token usage" on public.screenwire_token_usage;
create policy "service role manages token usage"
on public.screenwire_token_usage
for all
to service_role
using (true)
with check (true);

-- Daily rollup
drop policy if exists "team members read daily rollup" on public.screenwire_project_usage_daily;
create policy "team members read daily rollup"
on public.screenwire_project_usage_daily
for select
to authenticated
using (
    (team_id is not null and public.is_screenwire_team_member(team_id, auth.uid()))
    or public.is_screenwire_project_member(project_id, auth.uid())
);

drop policy if exists "service role manages daily rollup" on public.screenwire_project_usage_daily;
create policy "service role manages daily rollup"
on public.screenwire_project_usage_daily
for all
to service_role
using (true)
with check (true);

-- Quotas
drop policy if exists "team members read quotas" on public.screenwire_usage_quotas;
create policy "team members read quotas"
on public.screenwire_usage_quotas
for select
to authenticated
using (public.is_screenwire_team_member(team_id, auth.uid()));

drop policy if exists "team admins manage quotas" on public.screenwire_usage_quotas;
create policy "team admins manage quotas"
on public.screenwire_usage_quotas
for all
to authenticated
using (public.is_screenwire_team_admin(team_id, auth.uid()))
with check (public.is_screenwire_team_admin(team_id, auth.uid()));

drop policy if exists "service role manages quotas" on public.screenwire_usage_quotas;
create policy "service role manages quotas"
on public.screenwire_usage_quotas
for all
to service_role
using (true)
with check (true);

-- Alerts
drop policy if exists "team members read alerts" on public.screenwire_usage_alerts;
create policy "team members read alerts"
on public.screenwire_usage_alerts
for select
to authenticated
using (public.is_screenwire_team_member(team_id, auth.uid()));

drop policy if exists "team admins ack alerts" on public.screenwire_usage_alerts;
create policy "team admins ack alerts"
on public.screenwire_usage_alerts
for update
to authenticated
using (public.is_screenwire_team_admin(team_id, auth.uid()))
with check (public.is_screenwire_team_admin(team_id, auth.uid()));

drop policy if exists "service role manages alerts" on public.screenwire_usage_alerts;
create policy "service role manages alerts"
on public.screenwire_usage_alerts
for all
to service_role
using (true)
with check (true);

-- ---------------------------------------------------------------------------
-- updated_at triggers
-- ---------------------------------------------------------------------------

drop trigger if exists set_screenwire_teams_updated_at on public.screenwire_teams;
create trigger set_screenwire_teams_updated_at
before update on public.screenwire_teams
for each row execute function public.set_updated_at();

drop trigger if exists set_screenwire_team_members_updated_at on public.screenwire_team_members;
create trigger set_screenwire_team_members_updated_at
before update on public.screenwire_team_members
for each row execute function public.set_updated_at();

drop trigger if exists set_screenwire_usage_jobs_updated_at on public.screenwire_usage_jobs;
create trigger set_screenwire_usage_jobs_updated_at
before update on public.screenwire_usage_jobs
for each row execute function public.set_updated_at();

drop trigger if exists set_screenwire_usage_quotas_updated_at on public.screenwire_usage_quotas;
create trigger set_screenwire_usage_quotas_updated_at
before update on public.screenwire_usage_quotas
for each row execute function public.set_updated_at();

-- ---------------------------------------------------------------------------
-- Seeds: tier defaults + current model pricing. These rows are the ones
-- the xAI public pricing page and Replicate model pages quote as of the
-- 2026-04-21 cut. Update in a new migration when list prices move.
-- ---------------------------------------------------------------------------

insert into public.screenwire_tier_defaults (tier, jobs_limit_monthly, tokens_limit_monthly, cost_limit_monthly_usd, alert_threshold_percent, feature_flags)
values
    ('free',       50,     100000,    5.00,   80, '{"can_export_csv": false, "can_forecast": false, "history_days": 7}'::jsonb),
    ('pro',        500,    2000000,   50.00,  80, '{"can_export_csv": false, "can_forecast": false, "history_days": 30}'::jsonb),
    ('team',       5000,   20000000, 500.00,  80, '{"can_export_csv": true,  "can_forecast": false, "history_days": 90}'::jsonb),
    ('enterprise', null,   null,     null,    90, '{"can_export_csv": true,  "can_forecast": true,  "history_days": 365}'::jsonb)
on conflict (tier) do update set
    jobs_limit_monthly      = excluded.jobs_limit_monthly,
    tokens_limit_monthly    = excluded.tokens_limit_monthly,
    cost_limit_monthly_usd  = excluded.cost_limit_monthly_usd,
    alert_threshold_percent = excluded.alert_threshold_percent,
    feature_flags           = excluded.feature_flags,
    updated_at              = timezone('utc', now());

-- Pricing sourced from:
--   * xAI docs (docs.x.ai) — current as of 2026-04-21
--   * docs/AGENT_READ_HERE_FIRST/ replicate_*.md fragment files
--   * docs/AGENT_READ_HERE_FIRST/API_bytedance_seedream.txt
--   * docs/AGENT_READ_HERE_FIRST/API_grok-4.20-spec-sheet.md
--
-- Reasoning tokens on xAI reasoning models are billed at the output rate.
-- Nano Banana Pro has a 2x step between 2K and 4K; the base row is the
-- 1K/2K rate — handlers/base.py multiplies by 2.0 when the request ran at
-- 4K (see _replicate_cost_shape). Grok Imagine Video is per-second;
-- handlers/base.py multiplies by the requested duration.
insert into public.screenwire_model_pricing (provider, model, input_per_1m_usd, output_per_1m_usd, reasoning_per_1m_usd, cached_input_per_1m_usd, per_call_usd, unit, notes, effective_at)
values
    -- xAI Grok text models (USD per 1M tokens)
    ('xai', 'grok-4.20-reasoning',            2.00, 6.00, 6.00, 0.20, 0, 'token', 'Grok 4.20 reasoning (alias of -0309)',               '2026-03-31'),
    ('xai', 'grok-4.20-0309-reasoning',       2.00, 6.00, 6.00, 0.20, 0, 'token', 'Grok 4.20 reasoning (full SKU)',                     '2026-03-31'),
    ('xai', 'grok-4.20-0309-non-reasoning',   2.00, 6.00, 6.00, 0.20, 0, 'token', 'Grok 4.20 non-reasoning',                             '2026-03-31'),
    ('xai', 'grok-4.20-multi-agent',          2.00, 6.00, 6.00, 0.20, 0, 'token', 'Grok 4.20 multi-agent responses API (alias)',        '2026-03-31'),
    ('xai', 'grok-4.20-multi-agent-0309',     2.00, 6.00, 6.00, 0.20, 0, 'token', 'Grok 4.20 multi-agent responses API (full SKU)',     '2026-03-31'),
    ('xai', 'grok-4-1-fast-reasoning',        0.20, 0.50, 0.50, 0.05, 0, 'token', 'Grok 4.1 Fast reasoning',                            '2026-03-31'),
    ('xai', 'grok-4-1-fast-non-reasoning',    0.20, 0.50, 0.50, 0.05, 0, 'token', 'Grok 4.1 Fast non-reasoning',                        '2026-03-31'),
    ('xai', 'grok-4-fast-reasoning',          0.20, 0.50, 0.50, 0.05, 0, 'token', 'Grok 4 Fast reasoning (legacy alias)',               '2026-03-31'),
    ('xai', 'grok-4',                         3.00, 15.00, 15.00, 0.75, 0, 'token', 'Grok 4 flagship (0709)',                            '2026-03-31'),
    ('xai', 'grok-code-fast-1',               0.20, 1.50, 1.50, 0.05, 0, 'token', 'Grok Code Fast 1',                                   '2026-03-31'),

    -- xAI native image / video generation (per image / per second)
    ('xai', 'grok-imagine-image',             0, 0, 0, 0, 0.02,  'image',  'Standard image generation',                                 '2026-03-31'),
    ('xai', 'grok-imagine-image-pro',         0, 0, 0, 0, 0.07,  'image',  'High-quality image generation',                             '2026-03-31'),

    -- Replicate models — flat-rate generation (token columns stay zero)
    ('replicate', 'prunaai/p-image',          0, 0, 0, 0, 0.005, 'image',  'PrunaAI P-Image (cast_image handler primary)',              '2026-03-31'),
    ('replicate', 'prunaai/p-image-upscale',  0, 0, 0, 0, 0.005, 'image',  'PrunaAI P-Image upscale 1-4MP; 5-8MP costs $0.01',          '2026-03-31'),
    ('replicate', 'google/nano-banana-2',     0, 0, 0, 0, 0.039, 'image',  'Gemini 3.1 Flash Image (frame/storyboard primary)',         '2026-03-31'),
    ('replicate', 'google/nano-banana-pro',   0, 0, 0, 0, 0.15,  'image',  '1K/2K base rate; 4K doubles to $0.30 via handler multiplier', '2026-03-31'),
    ('replicate', 'bytedance/seedream-4.5',   0, 0, 0, 0, 0.04,  'image',  'Seedream 4.5 fallback / rescue route',                      '2026-03-31'),
    ('replicate', 'xai/grok-imagine-video',   0, 0, 0, 0, 0.05,  'second', 'Per-second video generation (duration passed as multiplier)', '2026-03-31')
on conflict do nothing;

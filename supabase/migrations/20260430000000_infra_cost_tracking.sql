-- Infrastructure cost tracking — Railway compute, storage, and network costs.
--
-- The existing screenwire_usage_jobs / screenwire_token_usage tables cover
-- AI model costs (xAI, Replicate). This migration adds per-session compute
-- cost tracking for Railway runtime sidecars and worker processes so the
-- Admin Console can show a unified cost picture: AI + infra.
--
-- The web gateway and worker record one row per sidecar session (spawn →
-- teardown) into `screenwire_infra_costs`. A daily rollup trigger
-- feeds `screenwire_infra_cost_daily` so the dashboard can render 30-day
-- trends without scanning detail rows.

-- ---------------------------------------------------------------------------
-- Infra cost detail table — one row per runtime sidecar / worker session.
-- ---------------------------------------------------------------------------

create table if not exists public.screenwire_infra_costs (
    id                uuid primary key default gen_random_uuid(),
    project_id        text references public.screenwire_projects(id) on delete set null,
    team_id           uuid references public.screenwire_teams(id) on delete set null,
    user_id           uuid references auth.users(id) on delete set null,
    service_kind      text not null check (service_kind in (
        'runtime_sidecar', 'pipeline_worker', 'web_gateway', 'media_mirror', 'other'
    )),
    instance_id       text,
    region            text,
    started_at        timestamptz not null default timezone('utc', now()),
    ended_at          timestamptz,
    duration_ms       integer,
    vcpu_count        numeric(5,2) not null default 1,
    memory_gb         numeric(5,2) not null default 0.5,
    compute_cost_usd  numeric(12,6) not null default 0,
    network_egress_mb numeric(12,2) not null default 0,
    network_cost_usd  numeric(12,6) not null default 0,
    storage_gb        numeric(12,4) not null default 0,
    storage_cost_usd  numeric(12,6) not null default 0,
    total_cost_usd    numeric(12,6) not null default 0,
    metadata          jsonb not null default '{}'::jsonb,
    created_at        timestamptz not null default timezone('utc', now()),
    updated_at        timestamptz not null default timezone('utc', now())
);

create index if not exists idx_screenwire_infra_costs_project
    on public.screenwire_infra_costs(project_id, started_at desc);
create index if not exists idx_screenwire_infra_costs_team
    on public.screenwire_infra_costs(team_id, started_at desc);
create index if not exists idx_screenwire_infra_costs_service
    on public.screenwire_infra_costs(service_kind, started_at desc);
create index if not exists idx_screenwire_infra_costs_active
    on public.screenwire_infra_costs(ended_at) where ended_at is null;

-- ---------------------------------------------------------------------------
-- Pricing table for Railway compute resources. Time-versioned like
-- screenwire_model_pricing so historical costs stay accurate.
-- ---------------------------------------------------------------------------

create table if not exists public.screenwire_infra_pricing (
    id              uuid primary key default gen_random_uuid(),
    provider        text not null default 'railway',
    resource_kind   text not null check (resource_kind in (
        'vcpu_per_minute', 'memory_gb_per_minute', 'network_egress_per_gb', 'storage_per_gb_month'
    )),
    rate_usd        numeric(12,8) not null,
    region          text,
    notes           text,
    effective_at    timestamptz not null default timezone('utc', now()),
    created_at      timestamptz not null default timezone('utc', now())
);

create index if not exists idx_screenwire_infra_pricing_lookup
    on public.screenwire_infra_pricing(provider, resource_kind, effective_at desc);

-- Resolve the rate in effect at a given time for a (provider, resource_kind).
create or replace function public.resolve_screenwire_infra_pricing(
    target_provider      text,
    target_resource_kind text,
    at_time              timestamptz default timezone('utc', now())
)
returns public.screenwire_infra_pricing
language sql
stable
as $$
    select *
    from public.screenwire_infra_pricing
    where provider      = target_provider
      and resource_kind = target_resource_kind
      and effective_at <= at_time
    order by effective_at desc
    limit 1;
$$;

-- ---------------------------------------------------------------------------
-- Compute cost from pricing on insert/update. Replaces zero costs with
-- calculated values from the rate card.
-- ---------------------------------------------------------------------------

create or replace function public.compute_screenwire_infra_cost()
returns trigger
language plpgsql
as $$
declare
    vcpu_rate  public.screenwire_infra_pricing;
    mem_rate   public.screenwire_infra_pricing;
    net_rate   public.screenwire_infra_pricing;
    store_rate public.screenwire_infra_pricing;
    duration_minutes numeric;
begin
    if new.ended_at is null or new.started_at is null then
        return new;
    end if;

    duration_minutes := greatest(
        extract(epoch from (new.ended_at - new.started_at)) / 60.0,
        0
    );

    vcpu_rate  := public.resolve_screenwire_infra_pricing('railway', 'vcpu_per_minute', new.started_at);
    mem_rate   := public.resolve_screenwire_infra_pricing('railway', 'memory_gb_per_minute', new.started_at);
    net_rate   := public.resolve_screenwire_infra_pricing('railway', 'network_egress_per_gb', new.started_at);
    store_rate := public.resolve_screenwire_infra_pricing('railway', 'storage_per_gb_month', new.started_at);

    if coalesce(new.compute_cost_usd, 0) = 0 then
        new.compute_cost_usd :=
            coalesce(new.vcpu_count, 1) * duration_minutes * coalesce(vcpu_rate.rate_usd, 0)
            + coalesce(new.memory_gb, 0.5) * duration_minutes * coalesce(mem_rate.rate_usd, 0);
    end if;

    if coalesce(new.network_cost_usd, 0) = 0 then
        new.network_cost_usd :=
            coalesce(new.network_egress_mb, 0) / 1024.0 * coalesce(net_rate.rate_usd, 0);
    end if;

    if coalesce(new.storage_cost_usd, 0) = 0 then
        new.storage_cost_usd :=
            coalesce(new.storage_gb, 0) * coalesce(store_rate.rate_usd, 0);
    end if;

    if coalesce(new.total_cost_usd, 0) = 0 then
        new.total_cost_usd :=
            new.compute_cost_usd + new.network_cost_usd + new.storage_cost_usd;
    end if;

    return new;
end;
$$;

drop trigger if exists trg_compute_screenwire_infra_cost on public.screenwire_infra_costs;
create trigger trg_compute_screenwire_infra_cost
    before insert or update on public.screenwire_infra_costs
    for each row execute function public.compute_screenwire_infra_cost();

-- ---------------------------------------------------------------------------
-- Daily rollup for infra costs. One row per (team, service_kind, day).
-- ---------------------------------------------------------------------------

create table if not exists public.screenwire_infra_cost_daily (
    id                uuid primary key default gen_random_uuid(),
    team_id           uuid references public.screenwire_teams(id) on delete set null,
    service_kind      text not null,
    day               date not null,
    session_count     integer not null default 0,
    total_duration_ms bigint not null default 0,
    compute_cost_usd  numeric(14,6) not null default 0,
    network_cost_usd  numeric(14,6) not null default 0,
    storage_cost_usd  numeric(14,6) not null default 0,
    total_cost_usd    numeric(14,6) not null default 0,
    updated_at        timestamptz not null default timezone('utc', now()),
    unique (team_id, service_kind, day)
);

create index if not exists idx_screenwire_infra_cost_daily_team_day
    on public.screenwire_infra_cost_daily(team_id, day desc);

create or replace function public.apply_screenwire_infra_cost_rollup()
returns trigger
language plpgsql
as $$
declare
    cost_day date;
begin
    cost_day := coalesce(new.started_at, new.created_at, timezone('utc', now()))::date;

    insert into public.screenwire_infra_cost_daily (
        team_id, service_kind, day,
        session_count, total_duration_ms,
        compute_cost_usd, network_cost_usd, storage_cost_usd, total_cost_usd,
        updated_at
    )
    values (
        new.team_id,
        new.service_kind,
        cost_day,
        1,
        coalesce(new.duration_ms, 0),
        coalesce(new.compute_cost_usd, 0),
        coalesce(new.network_cost_usd, 0),
        coalesce(new.storage_cost_usd, 0),
        coalesce(new.total_cost_usd, 0),
        timezone('utc', now())
    )
    on conflict (team_id, service_kind, day)
    do update set
        session_count     = screenwire_infra_cost_daily.session_count + 1,
        total_duration_ms = screenwire_infra_cost_daily.total_duration_ms + coalesce(new.duration_ms, 0),
        compute_cost_usd  = screenwire_infra_cost_daily.compute_cost_usd + coalesce(new.compute_cost_usd, 0),
        network_cost_usd  = screenwire_infra_cost_daily.network_cost_usd + coalesce(new.network_cost_usd, 0),
        storage_cost_usd  = screenwire_infra_cost_daily.storage_cost_usd + coalesce(new.storage_cost_usd, 0),
        total_cost_usd    = screenwire_infra_cost_daily.total_cost_usd + coalesce(new.total_cost_usd, 0),
        updated_at        = timezone('utc', now());

    return new;
end;
$$;

drop trigger if exists trg_apply_screenwire_infra_cost_rollup on public.screenwire_infra_costs;
create trigger trg_apply_screenwire_infra_cost_rollup
    after insert or update on public.screenwire_infra_costs
    for each row
    when (new.ended_at is not null)
    execute function public.apply_screenwire_infra_cost_rollup();

-- ---------------------------------------------------------------------------
-- Month-to-date infra cost for a team.
-- ---------------------------------------------------------------------------

create or replace function public.screenwire_team_infra_cost_mtd(target_team_id uuid)
returns table (
    team_id          uuid,
    month_start      date,
    session_count    bigint,
    total_duration_ms bigint,
    compute_cost_usd numeric(14,6),
    network_cost_usd numeric(14,6),
    storage_cost_usd numeric(14,6),
    total_cost_usd   numeric(14,6)
)
language sql
stable
as $$
    with bounds as (
        select date_trunc('month', timezone('utc', now()))::date as start_day
    )
    select
        target_team_id                                        as team_id,
        (select start_day from bounds)                        as month_start,
        coalesce(sum(d.session_count), 0)::bigint             as session_count,
        coalesce(sum(d.total_duration_ms), 0)::bigint         as total_duration_ms,
        coalesce(sum(d.compute_cost_usd), 0)                  as compute_cost_usd,
        coalesce(sum(d.network_cost_usd), 0)                  as network_cost_usd,
        coalesce(sum(d.storage_cost_usd), 0)                  as storage_cost_usd,
        coalesce(sum(d.total_cost_usd), 0)                    as total_cost_usd
    from bounds
    left join public.screenwire_infra_cost_daily d
      on d.team_id = target_team_id
     and d.day    >= bounds.start_day
     and d.day    <  (bounds.start_day + interval '1 month')::date;
$$;

-- ---------------------------------------------------------------------------
-- Row-Level Security
-- ---------------------------------------------------------------------------

alter table public.screenwire_infra_costs       enable row level security;
alter table public.screenwire_infra_pricing     enable row level security;
alter table public.screenwire_infra_cost_daily  enable row level security;

-- Infra costs: team members can read, service role manages.
drop policy if exists "team members read infra costs" on public.screenwire_infra_costs;
create policy "team members read infra costs"
on public.screenwire_infra_costs
for select
to authenticated
using (
    (team_id is not null and public.is_screenwire_team_member(team_id, auth.uid()))
    or (project_id is not null and public.is_screenwire_project_member(project_id, auth.uid()))
);

drop policy if exists "service role manages infra costs" on public.screenwire_infra_costs;
create policy "service role manages infra costs"
on public.screenwire_infra_costs
for all
to service_role
using (true)
with check (true);

-- Infra pricing: readable by all authenticated, writable by service role.
drop policy if exists "authenticated can read infra pricing" on public.screenwire_infra_pricing;
create policy "authenticated can read infra pricing"
on public.screenwire_infra_pricing
for select
to authenticated
using (true);

drop policy if exists "service role manages infra pricing" on public.screenwire_infra_pricing;
create policy "service role manages infra pricing"
on public.screenwire_infra_pricing
for all
to service_role
using (true)
with check (true);

-- Daily rollup: team members can read, service role manages.
drop policy if exists "team members read infra daily" on public.screenwire_infra_cost_daily;
create policy "team members read infra daily"
on public.screenwire_infra_cost_daily
for select
to authenticated
using (
    team_id is not null and public.is_screenwire_team_member(team_id, auth.uid())
);

drop policy if exists "service role manages infra daily" on public.screenwire_infra_cost_daily;
create policy "service role manages infra daily"
on public.screenwire_infra_cost_daily
for all
to service_role
using (true)
with check (true);

-- ---------------------------------------------------------------------------
-- updated_at triggers
-- ---------------------------------------------------------------------------

drop trigger if exists set_screenwire_infra_costs_updated_at on public.screenwire_infra_costs;
create trigger set_screenwire_infra_costs_updated_at
before update on public.screenwire_infra_costs
for each row execute function public.set_updated_at();

-- ---------------------------------------------------------------------------
-- Seed: Railway pricing as of 2026-04-30.
-- Source: https://railway.app/pricing
--   Hobby: $5/mo, Pro: $20/mo. vCPU $0.000231/min, Memory $0.000231/GB/min
--   Egress $0.10/GB, Volume Storage $0.25/GB/month.
-- ---------------------------------------------------------------------------

insert into public.screenwire_infra_pricing (provider, resource_kind, rate_usd, notes, effective_at)
values
    ('railway', 'vcpu_per_minute',         0.000231, 'Railway Pro — per vCPU minute', '2026-04-01'),
    ('railway', 'memory_gb_per_minute',    0.000231, 'Railway Pro — per GB RAM minute', '2026-04-01'),
    ('railway', 'network_egress_per_gb',   0.10,     'Railway — per GB outbound transfer', '2026-04-01'),
    ('railway', 'storage_per_gb_month',    0.25,     'Railway Volume Storage — per GB/month', '2026-04-01')
on conflict do nothing;

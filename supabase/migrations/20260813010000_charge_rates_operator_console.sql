-- Ratified charge-rate table for the Admin Console (super_admin only).
--
-- Replaces the unused empty stub from 20260811120000_post_paid_economics.sql
-- (scope/key/value, never read by Python, seeded empty).
--
-- Decision: knobs + per-slot overrides · per-tier overdraft, trial = 0 ·
-- rates never apply retroactively on operator activate.
-- Seed rows are backdated to 2026-07-30 so they match the constants that
-- have been billing since financial_tuning. Operator activations must use
-- effective_at >= now() (enforced in the activate path, not on the seed).

begin;

-- ---------------------------------------------------------------------------
-- 1. Replace the unused stub
-- ---------------------------------------------------------------------------

alter table if exists public.morpheuswire_charge_rates
    rename to morpheuswire_charge_rates_v0_stub;

drop index if exists ux_charge_rates_live;
drop index if exists ix_charge_rates_lookup;

drop function if exists public.morpheuswire_charge_rate_at(text, text, text, timestamptz);

create table if not exists public.morpheuswire_charge_rates (
    id                  uuid primary key default gen_random_uuid(),
    slot                text not null,
    tier_id             text,
    rate_kind           text not null check (rate_kind in (
                            'derived_markup',
                            'fixed_credits_per_unit',
                            'zero_rated'
                        )),
    unit                text not null default 'job'
                        check (unit in ('token','call','image','second','frame','job','project')),
    usd_per_credit      numeric(10,6),
    markup              numeric(12,9),
    credits_per_unit    numeric(12,6),
    min_credits         numeric(12,4) not null default 1,
    rounding            text not null default 'ceil'
                        check (rounding in ('ceil','round','floor','none')),
    below_cost_ack      boolean not null default false,
    status              text not null default 'draft'
                        check (status in ('draft','active','superseded')),
    effective_at        timestamptz not null,
    reason              text not null,
    created_by_email    text not null,
    created_at          timestamptz not null default timezone('utc', now()),
    constraint charge_rates_reason_present check (length(btrim(reason)) > 0)
);

create index if not exists ix_charge_rates_resolve
    on public.morpheuswire_charge_rates(slot, coalesce(tier_id, ''), effective_at desc)
    where status = 'active';

create index if not exists ix_charge_rates_history
    on public.morpheuswire_charge_rates(slot, created_at desc);

comment on table public.morpheuswire_charge_rates is
    'What a user is charged. Provider cost lives in morpheuswire_model_pricing. '
    'Append-only: an edit inserts a new row. Super-admin activates; drafts bill nobody.';

create table if not exists public.morpheuswire_charge_rate_audit (
    id            uuid primary key default gen_random_uuid(),
    rate_id       uuid not null references public.morpheuswire_charge_rates(id),
    action        text not null check (action in ('create','activate','supersede','reject')),
    actor_email   text not null,
    actor_role    text not null,
    before_json   jsonb,
    after_json    jsonb not null,
    reason        text not null,
    created_at    timestamptz not null default timezone('utc', now()),
    constraint charge_rate_audit_reason_present check (length(btrim(reason)) > 0)
);

comment on table public.morpheuswire_charge_rate_audit is
    'Every charge-rate write. Role is stored because grants change.';

create table if not exists public.morpheuswire_overdraft_floors (
    id                  uuid primary key default gen_random_uuid(),
    tier_id             text not null,
    floor_credits       numeric(12,4) not null check (floor_credits >= 0),
    status              text not null default 'active'
                        check (status in ('draft','active','superseded')),
    effective_at        timestamptz not null,
    reason              text not null,
    created_by_email    text not null,
    created_at          timestamptz not null default timezone('utc', now()),
    constraint overdraft_floors_reason_present check (length(btrim(reason)) > 0)
);

create index if not exists ix_overdraft_floors_resolve
    on public.morpheuswire_overdraft_floors(tier_id, effective_at desc)
    where status = 'active';

comment on table public.morpheuswire_overdraft_floors is
    'How far a wallet may go negative, per tier. Trial is 0. Append-only.';

-- ---------------------------------------------------------------------------
-- 2. RLS — service role only. Charge policy is not world-readable.
-- ---------------------------------------------------------------------------

alter table public.morpheuswire_charge_rates enable row level security;
alter table public.morpheuswire_charge_rate_audit enable row level security;
alter table public.morpheuswire_overdraft_floors enable row level security;

drop policy if exists "service role manages charge rates" on public.morpheuswire_charge_rates;
create policy "service role manages charge rates"
    on public.morpheuswire_charge_rates
    for all
    using (auth.role() = 'service_role')
    with check (auth.role() = 'service_role');

drop policy if exists "service role manages charge rate audit" on public.morpheuswire_charge_rate_audit;
create policy "service role manages charge rate audit"
    on public.morpheuswire_charge_rate_audit
    for all
    using (auth.role() = 'service_role')
    with check (auth.role() = 'service_role');

drop policy if exists "service role manages overdraft floors" on public.morpheuswire_overdraft_floors;
create policy "service role manages overdraft floors"
    on public.morpheuswire_overdraft_floors
    for all
    using (auth.role() = 'service_role')
    with check (auth.role() = 'service_role');

-- ---------------------------------------------------------------------------
-- 3. Resolve: slot+tier → slot → _default
-- ---------------------------------------------------------------------------

create or replace function public.resolve_charge_rate(
    p_slot text,
    p_tier_id text default null,
    p_at timestamptz default timezone('utc', now())
) returns public.morpheuswire_charge_rates
language sql
stable
as $$
    select r.*
    from public.morpheuswire_charge_rates r
    where r.status = 'active'
      and r.effective_at <= p_at
      and (
            (r.slot = p_slot and coalesce(r.tier_id, '') = coalesce(p_tier_id, ''))
         or (r.slot = p_slot and r.tier_id is null)
         or (r.slot = '_default' and r.tier_id is null)
      )
    order by
        case
            when r.slot = p_slot and coalesce(r.tier_id, '') = coalesce(p_tier_id, '') then 0
            when r.slot = p_slot and r.tier_id is null then 1
            else 2
        end,
        r.effective_at desc
    limit 1
$$;

alter function public.resolve_charge_rate(text, text, timestamptz)
    set search_path = public;

create or replace function public.resolve_overdraft_floor(
    p_tier_id text,
    p_at timestamptz default timezone('utc', now())
) returns numeric
language sql
stable
as $$
    select f.floor_credits
    from public.morpheuswire_overdraft_floors f
    where f.status = 'active'
      and f.tier_id = p_tier_id
      and f.effective_at <= p_at
    order by f.effective_at desc
    limit 1
$$;

alter function public.resolve_overdraft_floor(text, timestamptz)
    set search_path = public;

-- ---------------------------------------------------------------------------
-- 4. Seed today's constants. Nobody's bill changes.
-- ---------------------------------------------------------------------------

insert into public.morpheuswire_charge_rates (
    slot, tier_id, rate_kind, unit,
    usd_per_credit, markup, credits_per_unit, min_credits, rounding,
    below_cost_ack, status, effective_at, reason, created_by_email
) values
    (
        '_default', null, 'derived_markup', 'job',
        0.10, 1.857142857, null, 1, 'ceil',
        false, 'active', timestamptz '2026-07-30 00:00:00+00',
        'Seed matching core.financials USD_PER_CREDIT_PAYG and BASE_MARKUP.',
        'migration:20260813010000'
    ),
    (
        'restyle_image', null, 'fixed_credits_per_unit', 'image',
        null, null, 0.05, 1, 'ceil',
        true, 'active', timestamptz '2026-07-30 00:00:00+00',
        'Seed matching RESTYLE_CREDITS_PER_IMAGE (loss-leader, signed).',
        'migration:20260813010000'
    ),
    (
        'export', null, 'zero_rated', 'job',
        null, null, 0, 0, 'none',
        false, 'active', timestamptz '2026-07-30 00:00:00+00',
        'Export is a credit stop, not a charge. Reserved slot, explicitly free.',
        'migration:20260813010000'
    ),
    (
        'llm_text', null, 'derived_markup', 'token',
        null, null, null, 1, 'ceil',
        false, 'active', timestamptz '2026-07-30 00:00:00+00',
        'Inherits _default knobs.',
        'migration:20260813010000'
    ),
    (
        'image_cast', null, 'derived_markup', 'image',
        null, null, null, 1, 'ceil',
        false, 'active', timestamptz '2026-07-30 00:00:00+00',
        'Inherits _default knobs.',
        'migration:20260813010000'
    ),
    (
        'image_cast_state', null, 'derived_markup', 'image',
        null, null, null, 1, 'ceil',
        false, 'active', timestamptz '2026-07-30 00:00:00+00',
        'Inherits _default knobs.',
        'migration:20260813010000'
    ),
    (
        'image_crowd', null, 'derived_markup', 'image',
        null, null, null, 1, 'ceil',
        false, 'active', timestamptz '2026-07-30 00:00:00+00',
        'Inherits _default knobs.',
        'migration:20260813010000'
    ),
    (
        'image_location_grid', null, 'derived_markup', 'image',
        null, null, null, 1, 'ceil',
        false, 'active', timestamptz '2026-07-30 00:00:00+00',
        'Inherits _default knobs.',
        'migration:20260813010000'
    ),
    (
        'image_frame', null, 'derived_markup', 'image',
        null, null, null, 1, 'ceil',
        false, 'active', timestamptz '2026-07-30 00:00:00+00',
        'Inherits _default knobs.',
        'migration:20260813010000'
    ),
    (
        'image_comic_page', null, 'derived_markup', 'image',
        null, null, null, 1, 'ceil',
        false, 'active', timestamptz '2026-07-30 00:00:00+00',
        'Inherits _default knobs.',
        'migration:20260813010000'
    ),
    (
        'image_rescue', null, 'derived_markup', 'image',
        null, null, null, 1, 'ceil',
        false, 'active', timestamptz '2026-07-30 00:00:00+00',
        'Inherits _default knobs.',
        'migration:20260813010000'
    ),
    (
        'image_upscale', null, 'derived_markup', 'image',
        null, null, null, 1, 'ceil',
        false, 'active', timestamptz '2026-07-30 00:00:00+00',
        'Inherits _default knobs. Lane currently off.',
        'migration:20260813010000'
    ),
    (
        'video_clip', null, 'derived_markup', 'second',
        null, null, null, 1, 'ceil',
        false, 'active', timestamptz '2026-07-30 00:00:00+00',
        'Inherits _default knobs.',
        'migration:20260813010000'
    ),
    (
        'video_extension', null, 'derived_markup', 'second',
        null, null, null, 1, 'ceil',
        false, 'active', timestamptz '2026-07-30 00:00:00+00',
        'Inherits _default knobs.',
        'migration:20260813010000'
    ),
    (
        'video_transition', null, 'derived_markup', 'second',
        null, null, null, 1, 'ceil',
        false, 'active', timestamptz '2026-07-30 00:00:00+00',
        'Inherits _default knobs.',
        'migration:20260813010000'
    ),
    (
        'transcription', null, 'derived_markup', 'call',
        null, null, null, 1, 'ceil',
        false, 'active', timestamptz '2026-07-30 00:00:00+00',
        'Inherits _default knobs.',
        'migration:20260813010000'
    );

insert into public.morpheuswire_overdraft_floors (
    tier_id, floor_credits, status, effective_at, reason, created_by_email
) values
    ('trial',   0,  'active', timestamptz '2026-08-12 00:00:00+00',
     'Trial may not go negative. Decision: per-tier floor, trial = 0.',
     'migration:20260813010000'),
    ('payg',    20, 'active', timestamptz '2026-08-12 00:00:00+00',
     'Matches DEFAULT_OVERDRAFT_FLOOR_CREDITS for paying users.',
     'migration:20260813010000'),
    ('starter', 20, 'active', timestamptz '2026-08-12 00:00:00+00',
     'Matches DEFAULT_OVERDRAFT_FLOOR_CREDITS for paying users.',
     'migration:20260813010000'),
    ('creator', 20, 'active', timestamptz '2026-08-12 00:00:00+00',
     'Matches DEFAULT_OVERDRAFT_FLOOR_CREDITS for paying users.',
     'migration:20260813010000'),
    ('pro',     20, 'active', timestamptz '2026-08-12 00:00:00+00',
     'Matches DEFAULT_OVERDRAFT_FLOOR_CREDITS for paying users.',
     'migration:20260813010000');

commit;

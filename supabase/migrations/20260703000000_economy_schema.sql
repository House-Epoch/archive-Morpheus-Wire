-- Economy Install — credit-based economy schema.
-- Tables: subscription_tiers, credit_packs, user_subscriptions,
--         credit_wallets, credit_transactions, credit_holds.
-- RPCs:   economy_debit_credits(), economy_credit_credits().
-- Also updates morpheuswire_tier_defaults to include 'trial'.

-- ---------------------------------------------------------------------------
-- 1. Subscription tiers (reference / config)
-- ---------------------------------------------------------------------------

create table if not exists public.morpheuswire_subscription_tiers (
    id                  text primary key,
    name                text not null,
    monthly_price_usd   numeric(10,2) not null default 0,
    included_credits    numeric(10,2) not null default 0,
    api_markup_rate     numeric(5,4) not null default 0.7500,
    max_active_projects integer,
    features            jsonb not null default '{}'::jsonb,
    priority_queue      boolean not null default false,
    display_order       integer not null default 0,
    active              boolean not null default true,
    created_at          timestamptz not null default now(),
    updated_at          timestamptz not null default now()
);

-- ---------------------------------------------------------------------------
-- 2. Credit packs (reference / config)
-- ---------------------------------------------------------------------------

create table if not exists public.morpheuswire_credit_packs (
    id              text primary key,
    name            text not null,
    price_usd       numeric(10,2) not null,
    credits         numeric(10,2) not null,
    display_order   integer not null default 0,
    active          boolean not null default true,
    created_at      timestamptz not null default now()
);

-- ---------------------------------------------------------------------------
-- 3. User subscriptions (per-user state)
-- ---------------------------------------------------------------------------

create table if not exists public.morpheuswire_user_subscriptions (
    id                      uuid primary key default gen_random_uuid(),
    user_id                 uuid not null references auth.users(id) on delete cascade,
    tier_id                 text not null references public.morpheuswire_subscription_tiers(id),
    status                  text not null default 'active'
                            check (status in ('active','cancelled','past_due','trialing')),
    current_period_start    timestamptz not null default now(),
    current_period_end      timestamptz not null,
    stripe_subscription_id  text,
    stripe_customer_id      text,
    metadata                jsonb not null default '{}'::jsonb,
    created_at              timestamptz not null default now(),
    updated_at              timestamptz not null default now()
);

-- Unique constraint covers all "current" subscription states to prevent
-- multiple concurrent subscriptions per user.
create unique index if not exists ux_user_subscriptions_current
    on public.morpheuswire_user_subscriptions(user_id)
    where status in ('active','trialing','past_due');

-- ---------------------------------------------------------------------------
-- 4. Credit wallets (per-user balance)
-- ---------------------------------------------------------------------------

create table if not exists public.morpheuswire_credit_wallets (
    user_id             uuid primary key references auth.users(id) on delete cascade,
    balance_credits     numeric(12,4) not null default 0
                        check (balance_credits >= 0),
    lifetime_purchased  numeric(12,4) not null default 0,
    lifetime_spent      numeric(12,4) not null default 0,
    lifetime_granted    numeric(12,4) not null default 0,
    updated_at          timestamptz not null default now()
);

-- ---------------------------------------------------------------------------
-- 5. Credit transactions (immutable ledger)
-- ---------------------------------------------------------------------------

create table if not exists public.morpheuswire_credit_transactions (
    id                  uuid primary key default gen_random_uuid(),
    user_id             uuid not null references auth.users(id) on delete cascade,
    kind                text not null check (kind in (
        'subscription_grant',
        'pack_purchase',
        'job_hold',
        'job_settle',
        'hold_release',
        'admin_grant',
        'admin_debit',
        'refund',
        'expiry',
        'trial_grant'
    )),
    credits             numeric(12,4) not null,
    balance_after       numeric(12,4) not null,
    reference_id        text,
    reference_kind      text,
    tier_id             text,
    api_markup_rate     numeric(5,4),
    description         text,
    metadata            jsonb not null default '{}'::jsonb,
    created_at          timestamptz not null default now()
);

create index if not exists ix_credit_txn_user
    on public.morpheuswire_credit_transactions(user_id, created_at desc);
create index if not exists ix_credit_txn_ref
    on public.morpheuswire_credit_transactions(reference_id)
    where reference_id is not null;
create index if not exists ix_credit_txn_kind
    on public.morpheuswire_credit_transactions(kind, created_at desc);

-- ---------------------------------------------------------------------------
-- 6. Credit holds (in-flight job reservations)
-- ---------------------------------------------------------------------------

create table if not exists public.morpheuswire_credit_holds (
    id                  uuid primary key default gen_random_uuid(),
    user_id             uuid not null references auth.users(id) on delete cascade,
    pipeline_job_id     text not null,
    hold_credits        numeric(12,4) not null check (hold_credits > 0),
    status              text not null default 'held'
                        check (status in ('held','settled','released')),
    estimated_cost_usd  numeric(12,4),
    actual_cost_usd     numeric(12,4),
    settled_credits     numeric(12,4),
    tier_id             text not null,
    api_markup_rate     numeric(5,4) not null,
    created_at          timestamptz not null default now(),
    settled_at          timestamptz
);

create index if not exists ix_credit_holds_user_active
    on public.morpheuswire_credit_holds(user_id) where status = 'held';
create index if not exists ix_credit_holds_job
    on public.morpheuswire_credit_holds(pipeline_job_id);

-- ---------------------------------------------------------------------------
-- 7. RLS policies
-- ---------------------------------------------------------------------------

alter table public.morpheuswire_subscription_tiers  enable row level security;
alter table public.morpheuswire_credit_packs         enable row level security;
alter table public.morpheuswire_user_subscriptions   enable row level security;
alter table public.morpheuswire_credit_wallets       enable row level security;
alter table public.morpheuswire_credit_transactions  enable row level security;
alter table public.morpheuswire_credit_holds         enable row level security;

-- Tiers + packs: public read, service role writes.
drop policy if exists "anyone can read subscription tiers" on public.morpheuswire_subscription_tiers;
create policy "anyone can read subscription tiers"
    on public.morpheuswire_subscription_tiers for select using (true);

drop policy if exists "service role manages subscription tiers" on public.morpheuswire_subscription_tiers;
create policy "service role manages subscription tiers"
    on public.morpheuswire_subscription_tiers for all
    using (auth.role() = 'service_role');

drop policy if exists "anyone can read credit packs" on public.morpheuswire_credit_packs;
create policy "anyone can read credit packs"
    on public.morpheuswire_credit_packs for select using (true);

drop policy if exists "service role manages credit packs" on public.morpheuswire_credit_packs;
create policy "service role manages credit packs"
    on public.morpheuswire_credit_packs for all
    using (auth.role() = 'service_role');

-- User subscriptions: own-row read, service role writes.
drop policy if exists "users read own subscriptions" on public.morpheuswire_user_subscriptions;
create policy "users read own subscriptions"
    on public.morpheuswire_user_subscriptions for select
    using (auth.uid() = user_id);

drop policy if exists "service role manages user subscriptions" on public.morpheuswire_user_subscriptions;
create policy "service role manages user subscriptions"
    on public.morpheuswire_user_subscriptions for all
    using (auth.role() = 'service_role');

-- Wallets: own-row read, service role writes.
drop policy if exists "users read own wallet" on public.morpheuswire_credit_wallets;
create policy "users read own wallet"
    on public.morpheuswire_credit_wallets for select
    using (auth.uid() = user_id);

drop policy if exists "service role manages wallets" on public.morpheuswire_credit_wallets;
create policy "service role manages wallets"
    on public.morpheuswire_credit_wallets for all
    using (auth.role() = 'service_role');

-- Transactions: own-row read, service role writes.
drop policy if exists "users read own transactions" on public.morpheuswire_credit_transactions;
create policy "users read own transactions"
    on public.morpheuswire_credit_transactions for select
    using (auth.uid() = user_id);

drop policy if exists "service role manages transactions" on public.morpheuswire_credit_transactions;
create policy "service role manages transactions"
    on public.morpheuswire_credit_transactions for all
    using (auth.role() = 'service_role');

-- Holds: own-row read, service role writes.
drop policy if exists "users read own holds" on public.morpheuswire_credit_holds;
create policy "users read own holds"
    on public.morpheuswire_credit_holds for select
    using (auth.uid() = user_id);

drop policy if exists "service role manages holds" on public.morpheuswire_credit_holds;
create policy "service role manages holds"
    on public.morpheuswire_credit_holds for all
    using (auth.role() = 'service_role');

-- ---------------------------------------------------------------------------
-- 8. Atomic RPCs
-- ---------------------------------------------------------------------------

-- Debit credits and write ledger row in one transaction.
create or replace function public.economy_debit_credits(
    p_user_id uuid,
    p_credits numeric,
    p_kind text,
    p_reference_id text default null,
    p_reference_kind text default null,
    p_tier_id text default null,
    p_markup_rate numeric default null,
    p_description text default null,
    p_metadata jsonb default '{}'::jsonb
) returns public.morpheuswire_credit_transactions
language plpgsql as $$
declare
    v_wallet public.morpheuswire_credit_wallets;
    v_txn public.morpheuswire_credit_transactions;
begin
    if p_credits <= 0 then
        raise exception 'invalid_amount: p_credits must be positive, got %', p_credits;
    end if;

    select * into v_wallet from public.morpheuswire_credit_wallets
    where user_id = p_user_id for update;

    if not found then
        raise exception 'wallet_not_found: %', p_user_id;
    end if;

    if v_wallet.balance_credits < p_credits then
        raise exception 'insufficient_credits: balance=%, required=%',
            v_wallet.balance_credits, p_credits;
    end if;

    update public.morpheuswire_credit_wallets
    set balance_credits = balance_credits - p_credits,
        lifetime_spent = lifetime_spent + p_credits,
        updated_at = now()
    where user_id = p_user_id;

    insert into public.morpheuswire_credit_transactions
        (user_id, kind, credits, balance_after, reference_id, reference_kind,
         tier_id, api_markup_rate, description, metadata)
    values
        (p_user_id, p_kind, -p_credits,
         v_wallet.balance_credits - p_credits,
         p_reference_id, p_reference_kind,
         p_tier_id, p_markup_rate, p_description, p_metadata)
    returning * into v_txn;

    return v_txn;
end;
$$;

-- Credit (deposit) credits and write ledger row.
create or replace function public.economy_credit_credits(
    p_user_id uuid,
    p_credits numeric,
    p_kind text,
    p_reference_id text default null,
    p_reference_kind text default null,
    p_tier_id text default null,
    p_description text default null,
    p_metadata jsonb default '{}'::jsonb
) returns public.morpheuswire_credit_transactions
language plpgsql as $$
declare
    v_balance numeric;
    v_txn public.morpheuswire_credit_transactions;
begin
    insert into public.morpheuswire_credit_wallets (user_id, balance_credits, lifetime_granted, lifetime_purchased)
    values (
        p_user_id,
        p_credits,
        case when p_kind in ('subscription_grant','admin_grant','trial_grant') then p_credits else 0 end,
        case when p_kind = 'pack_purchase' then p_credits else 0 end
    )
    on conflict (user_id) do update
    set balance_credits = morpheuswire_credit_wallets.balance_credits + p_credits,
        lifetime_granted = morpheuswire_credit_wallets.lifetime_granted +
            case when p_kind in ('subscription_grant','admin_grant','trial_grant') then p_credits else 0 end,
        lifetime_purchased = morpheuswire_credit_wallets.lifetime_purchased +
            case when p_kind = 'pack_purchase' then p_credits else 0 end,
        updated_at = now()
    returning balance_credits into v_balance;

    insert into public.morpheuswire_credit_transactions
        (user_id, kind, credits, balance_after, reference_id, reference_kind,
         tier_id, description, metadata)
    values
        (p_user_id, p_kind, p_credits, v_balance,
         p_reference_id, p_reference_kind, p_tier_id, p_description, p_metadata)
    returning * into v_txn;

    return v_txn;
end;
$$;

-- ---------------------------------------------------------------------------
-- 9. Update existing morpheuswire_tier_defaults to include 'trial'
-- ---------------------------------------------------------------------------

alter table public.morpheuswire_tier_defaults
    drop constraint if exists screenwire_tier_defaults_tier_check;
alter table public.morpheuswire_tier_defaults
    drop constraint if exists morpheuswire_tier_defaults_tier_check;
alter table public.morpheuswire_tier_defaults
    add constraint morpheuswire_tier_defaults_tier_check
    check (tier in ('free', 'trial', 'pro', 'team', 'enterprise'));

insert into public.morpheuswire_tier_defaults
    (tier, jobs_limit_monthly, tokens_limit_monthly, cost_limit_monthly_usd, alert_threshold_percent, feature_flags)
values
    ('trial', 10, 50000, 5.00, 80, '{"can_export_csv": false, "can_forecast": false, "history_days": 7, "max_frame_budget": 30}'::jsonb)
on conflict (tier) do update set
    jobs_limit_monthly      = excluded.jobs_limit_monthly,
    tokens_limit_monthly    = excluded.tokens_limit_monthly,
    cost_limit_monthly_usd  = excluded.cost_limit_monthly_usd,
    alert_threshold_percent = excluded.alert_threshold_percent,
    feature_flags           = excluded.feature_flags,
    updated_at              = timezone('utc', now());

-- ---------------------------------------------------------------------------
-- 10. Seed data — subscription tiers and credit packs
-- ---------------------------------------------------------------------------

insert into public.morpheuswire_subscription_tiers (id, name, monthly_price_usd, included_credits, api_markup_rate, max_active_projects, features, priority_queue, display_order)
values
    ('payg',    'Pay As You Go', 0,     0,      0.7500, null, '{"open_fees": {"micro": 3.99, "light": 7.99, "standard": 14.99, "heavy": 29.99}}'::jsonb, false, 0),
    ('trial',   'Trial',         0,     5.00,   0.7500, 1,    '{"max_frame_budget": 30, "invite_only": true}'::jsonb,                                     false, 1),
    ('starter', 'Starter',       24.99, 35.00,  0.5000, 5,    '{}'::jsonb,                                                                                 false, 2),
    ('creator', 'Creator',       44.99, 65.00,  0.3500, 15,   '{}'::jsonb,                                                                                 true,  3),
    ('pro',     'Pro',           69.99, 100.00, 0.2500, null, '{"priority_queue": true}'::jsonb,                                                           true,  4)
on conflict (id) do update set
    name                = excluded.name,
    monthly_price_usd   = excluded.monthly_price_usd,
    included_credits    = excluded.included_credits,
    api_markup_rate     = excluded.api_markup_rate,
    max_active_projects = excluded.max_active_projects,
    features            = excluded.features,
    priority_queue      = excluded.priority_queue,
    display_order       = excluded.display_order,
    updated_at          = now();

insert into public.morpheuswire_credit_packs (id, name, price_usd, credits, display_order)
values
    ('spark',     'Spark',     4.99,   5.00,  0),
    ('flame',     'Flame',     9.99,   12.00, 1),
    ('blaze',     'Blaze',     24.99,  35.00, 2),
    ('inferno',   'Inferno',   49.99,  75.00, 3),
    ('supernova', 'Supernova', 99.99,  175.00, 4)
on conflict (id) do update set
    name          = excluded.name,
    price_usd     = excluded.price_usd,
    credits       = excluded.credits,
    display_order = excluded.display_order;

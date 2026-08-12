-- Post-paid economics: a bounded overdraft, and rates an operator can change.
--
-- Two changes, both required by the move off pre-charge/holds:
--
-- 1. A WALLET MAY GO BOUNDED-NEGATIVE.
--    Billing is now post-paid: work runs, the provider bills, the cost router
--    converts that bill to credits, and the wallet is debited for what actually
--    happened. Nothing is reserved up front, so the wallet can only be found
--    empty *after* a piece of work has already been paid for. With
--    `balance_credits >= 0` the settling debit is rejected and the artifact the
--    user just paid for is abandoned mid-render — which is the precise failure
--    the design exists to prevent. The floor replaces the zero: a run may finish
--    the image, clip or wave in flight and stop at the next clean checkpoint.
--
--    Division of responsibility: `core/credit_stops.py` decides WHERE a run
--    stops (the seams). This floor decides HOW FAR it may ever go. The floor is
--    the backstop, not the policy.
--
-- 2. RATES BECOME DATA.
--    Today one single slot has a price of its own — RESTYLE_CREDITS_PER_IMAGE —
--    and it had to be hardcoded because there was nowhere to put a per-item
--    decision. Everything else collapses into `financials.job_credits_billed()`.
--    So there is no rate table to expose; this creates one. Global knobs tune
--    the whole ladder; a per-slot row pins one item. A slot with no row keeps
--    deriving from the formula, so applying this migration changes nobody's
--    bill on day one.

begin;

-- ---------------------------------------------------------------------------
-- 1. Bounded overdraft
-- ---------------------------------------------------------------------------

-- Floor lives in one place so the constraint and the RPC cannot disagree.
create or replace function public.morpheuswire_overdraft_floor()
returns numeric
language sql
immutable
as $$ select -100.0::numeric $$;

alter table public.morpheuswire_credit_wallets
    drop constraint if exists morpheuswire_credit_wallets_balance_credits_check;

alter table public.morpheuswire_credit_wallets
    add constraint morpheuswire_credit_wallets_balance_credits_check
    check (balance_credits >= -100.0);

comment on constraint morpheuswire_credit_wallets_balance_credits_check
    on public.morpheuswire_credit_wallets is
    'Post-paid billing: a wallet may land bounded-negative so a run can finish '
    'the artifact in flight and stop at the next checkpoint. core/credit_stops.py '
    'chooses the stopping seam; this is the hard backstop.';

-- Permit a debit that lands within the floor. Anything that would breach it is
-- still refused, and the message keeps the `insufficient_credits:` prefix that
-- core/economy.py already matches on.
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
    v_floor numeric := public.morpheuswire_overdraft_floor();
    v_after numeric;
begin
    if p_credits <= 0 then
        raise exception 'invalid_amount: p_credits must be positive, got %', p_credits;
    end if;

    select * into v_wallet from public.morpheuswire_credit_wallets
    where user_id = p_user_id for update;

    if not found then
        raise exception 'wallet_not_found: %', p_user_id;
    end if;

    v_after := v_wallet.balance_credits - p_credits;

    -- The test is against the floor, not zero. A debit that settles work
    -- already performed is allowed to land the wallet negative; one that would
    -- breach the floor is not, and that is what stops an unbounded meter.
    if v_after < v_floor then
        raise exception 'insufficient_credits: balance=%, required=%, floor=%',
            v_wallet.balance_credits, p_credits, v_floor;
    end if;

    update public.morpheuswire_credit_wallets
    set balance_credits = v_after,
        lifetime_spent = lifetime_spent + p_credits,
        updated_at = now()
    where user_id = p_user_id;

    insert into public.morpheuswire_credit_transactions
        (user_id, kind, credits, balance_after, reference_id, reference_kind,
         tier_id, api_markup_rate, description, metadata)
    values
        (p_user_id, p_kind, -p_credits, v_after,
         p_reference_id, p_reference_kind,
         p_tier_id, p_markup_rate, p_description, p_metadata)
    returning * into v_txn;

    return v_txn;
end;
$$;

alter function public.economy_debit_credits(uuid, numeric, text, text, text, text, numeric, text, jsonb)
    set search_path = public;

-- ---------------------------------------------------------------------------
-- 2. Operator-editable charge rates
-- ---------------------------------------------------------------------------
--
-- Effective-dated by design. A rate is never updated in place, because doing so
-- would silently reprice work already billed under the old number; a change is
-- a new row with a later `effective_from`, and the invoice for any past period
-- can still be recomputed against the rate that was live at the time.

create table if not exists public.morpheuswire_charge_rates (
    id                  uuid primary key default gen_random_uuid(),

    -- 'global' tunes the whole ladder; 'slot' pins one chargeable item.
    scope               text not null check (scope in ('global', 'slot')),

    -- For scope='global': one of usd_per_credit | base_markup | tier_markup.
    -- For scope='slot':   the chargeable item, e.g. 'restyle_image',
    --                     'frame_image', 'clip_second', 'text_call'.
    key                 text not null,

    -- Optional qualifier: the tier for a tier_markup, or the provider/model a
    -- slot rate is scoped to. Null means "applies to all".
    qualifier           text,

    -- A slot row prices in credits per unit; a global row carries a ratio or a
    -- USD anchor. `unit` says which, so a number is never read as the wrong
    -- kind of thing.
    value               numeric(14,6) not null,
    unit                text not null check (unit in (
        'credits_per_unit',
        'usd_per_credit',
        'ratio'
    )),

    effective_from      timestamptz not null default now(),
    -- Null = still in force. Set when superseded.
    effective_to        timestamptz,

    -- Every edit answers for itself.
    created_by          uuid references auth.users(id) on delete set null,
    reason              text not null default '',
    note                text,
    created_at          timestamptz not null default now()
);

-- One live row per (scope, key, qualifier). Partial so superseded rows stay.
create unique index if not exists ux_charge_rates_live
    on public.morpheuswire_charge_rates(scope, key, coalesce(qualifier, ''))
    where effective_to is null;

create index if not exists ix_charge_rates_lookup
    on public.morpheuswire_charge_rates(scope, key, effective_from desc);

comment on table public.morpheuswire_charge_rates is
    'Operator-editable credit rates. Global knobs tune the ladder; a slot row '
    'pins one item. A slot with no row derives from financials.job_credits_billed, '
    'so an empty table reproduces today''s pricing exactly.';

alter table public.morpheuswire_charge_rates enable row level security;

-- Staff-only. No customer-facing policy: a user reads prices through the
-- product, never off this table.
drop policy if exists "service role manages charge rates" on public.morpheuswire_charge_rates;
create policy "service role manages charge rates"
    on public.morpheuswire_charge_rates
    for all
    using (auth.role() = 'service_role')
    with check (auth.role() = 'service_role');

-- The rate live at a moment in time. Used by the cost router and by any
-- recomputation of a past invoice.
create or replace function public.morpheuswire_charge_rate_at(
    p_scope text,
    p_key text,
    p_qualifier text default null,
    p_at timestamptz default now()
) returns numeric
language sql
stable
as $$
    select r.value
    from public.morpheuswire_charge_rates r
    where r.scope = p_scope
      and r.key = p_key
      and coalesce(r.qualifier, '') = coalesce(p_qualifier, '')
      and r.effective_from <= p_at
      and (r.effective_to is null or r.effective_to > p_at)
    order by r.effective_from desc
    limit 1
$$;

alter function public.morpheuswire_charge_rate_at(text, text, text, timestamptz)
    set search_path = public;

-- Deliberately seeded EMPTY. Applying this migration must not move a single
-- user's bill; the formula in core/financials.py stays authoritative until an
-- operator writes a row on purpose.

commit;

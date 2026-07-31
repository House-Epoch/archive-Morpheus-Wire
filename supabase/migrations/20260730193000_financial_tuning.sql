-- Financial tuning: canonical provider cost, invoice reconciliation, and
-- sustainable public pricing. Estimates remain immutable audit evidence;
-- canonical_cost_usd promotes stronger truth when it arrives:
-- invoice reconciliation > provider-reported exact cost > versioned rate card.

create table if not exists public.morpheuswire_provider_billing_documents (
    id                    uuid primary key default gen_random_uuid(),
    provider              text not null,
    external_document_id  text not null,
    document_kind         text not null
                          check (document_kind in ('invoice', 'invoice_preview', 'usage_export', 'manual_invoice')),
    status                text,
    currency              text not null default 'USD',
    period_start          timestamptz,
    period_end            timestamptz,
    subtotal_usd          numeric(16,6),
    tax_usd               numeric(16,6),
    total_usd             numeric(16,6) not null,
    source_sha256         text not null,
    raw_payload           jsonb not null default '{}'::jsonb,
    metadata              jsonb not null default '{}'::jsonb,
    imported_at           timestamptz not null default timezone('utc', now()),
    reconciled_at         timestamptz,
    unique (provider, external_document_id),
    unique (source_sha256)
);

create table if not exists public.morpheuswire_provider_billing_lines (
    id                    uuid primary key default gen_random_uuid(),
    document_id           uuid not null references public.morpheuswire_provider_billing_documents(id) on delete cascade,
    external_line_id      text not null,
    provider_request_id   text,
    model                 text,
    occurred_at           timestamptz,
    quantity              numeric(20,6),
    unit                  text,
    amount_usd            numeric(16,10) not null,
    match_status          text not null default 'unmatched'
                          check (match_status in ('unmatched', 'matched', 'aggregate_control', 'ignored')),
    matched_token_usage_id uuid,
    metadata              jsonb not null default '{}'::jsonb,
    created_at            timestamptz not null default timezone('utc', now()),
    unique (document_id, external_line_id)
);

create table if not exists public.morpheuswire_provider_reconciliation_runs (
    id                       uuid primary key default gen_random_uuid(),
    started_at               timestamptz not null default timezone('utc', now()),
    completed_at             timestamptz,
    status                   text not null default 'running'
                             check (status in ('running', 'succeeded', 'partial', 'failed')),
    providers                text[] not null default '{}',
    documents_imported       integer not null default 0,
    lines_imported           integer not null default 0,
    usage_rows_reconciled    integer not null default 0,
    payment_orders_reconciled integer not null default 0,
    estimated_total_usd      numeric(16,6) not null default 0,
    provider_reported_total_usd numeric(16,6) not null default 0,
    invoice_total_usd        numeric(16,6) not null default 0,
    variance_usd             numeric(16,6) not null default 0,
    error_summary            text,
    metadata                 jsonb not null default '{}'::jsonb
);

alter table public.morpheuswire_token_usage
    add column if not exists rate_card_estimate_usd numeric(16,10),
    add column if not exists provider_reported_cost_usd numeric(16,10),
    add column if not exists provider_cost_ticks bigint,
    add column if not exists invoice_reconciled_cost_usd numeric(16,10),
    add column if not exists pricing_id uuid references public.morpheuswire_model_pricing(id) on delete set null,
    add column if not exists billing_line_id uuid references public.morpheuswire_provider_billing_lines(id) on delete set null,
    add column if not exists reconciled_at timestamptz;

update public.morpheuswire_token_usage
set rate_card_estimate_usd = estimated_cost_usd
where rate_card_estimate_usd is null;

alter table public.morpheuswire_token_usage
    alter column rate_card_estimate_usd set default 0,
    alter column rate_card_estimate_usd set not null;

update public.morpheuswire_token_usage as usage
set pricing_id = (
    select pricing.id
    from public.morpheuswire_model_pricing as pricing
    where pricing.provider = usage.provider
      and pricing.model = usage.model
      and pricing.effective_at <= usage.created_at
    order by pricing.effective_at desc
    limit 1
)
where usage.pricing_id is null;

create or replace function public.stamp_morpheuswire_cost_provenance()
returns trigger
language plpgsql
as $$
begin
    if new.pricing_id is null then
        select pricing.id
        into new.pricing_id
        from public.morpheuswire_model_pricing as pricing
        where pricing.provider = new.provider
          and pricing.model = new.model
          and pricing.effective_at <= coalesce(new.created_at, timezone('utc', now()))
        order by pricing.effective_at desc
        limit 1;
    end if;
    if coalesce(new.rate_card_estimate_usd, 0) = 0
       and coalesce(new.estimated_cost_usd, 0) > 0 then
        new.rate_card_estimate_usd := new.estimated_cost_usd;
    end if;
    return new;
end;
$$;

drop trigger if exists trg_zz_stamp_morpheuswire_cost_provenance
    on public.morpheuswire_token_usage;
create trigger trg_zz_stamp_morpheuswire_cost_provenance
before insert or update of provider, model, created_at, estimated_cost_usd,
    rate_card_estimate_usd, pricing_id
on public.morpheuswire_token_usage
for each row execute function public.stamp_morpheuswire_cost_provenance();

alter table public.morpheuswire_token_usage
    add column if not exists canonical_cost_usd numeric(16,10)
    generated always as (
        coalesce(
            invoice_reconciled_cost_usd,
            provider_reported_cost_usd,
            rate_card_estimate_usd,
            estimated_cost_usd
        )
    ) stored;

alter table public.morpheuswire_token_usage
    add column if not exists canonical_cost_source text
    generated always as (
        case
            when invoice_reconciled_cost_usd is not null then 'invoice_reconciled'
            when provider_reported_cost_usd is not null then 'provider_reported'
            else 'rate_card_estimate'
        end
    ) stored;

alter table public.morpheuswire_provider_billing_lines
    add constraint morpheuswire_provider_billing_lines_usage_fk
    foreign key (matched_token_usage_id)
    references public.morpheuswire_token_usage(id)
    on delete set null;

create index if not exists ix_mw_token_usage_provider_request
    on public.morpheuswire_token_usage(provider, request_id)
    where request_id is not null;
create index if not exists ix_mw_token_usage_cost_source_created
    on public.morpheuswire_token_usage(canonical_cost_source, created_at desc);
create index if not exists ix_mw_billing_documents_provider_period
    on public.morpheuswire_provider_billing_documents(provider, period_start desc);
create index if not exists ix_mw_billing_lines_request
    on public.morpheuswire_provider_billing_lines(provider_request_id)
    where provider_request_id is not null;

-- Actual Stripe settlement fees are revenue-side truth. These fields allow
-- contribution margin to use Stripe's balance transaction instead of 2.9% +
-- $0.30 assumptions.
alter table public.morpheuswire_payment_orders
    add column if not exists provider_fee_usd numeric(12,6),
    add column if not exists net_revenue_usd numeric(12,6),
    add column if not exists provider_balance_transaction_id text,
    add column if not exists provider_invoice_id text,
    add column if not exists fee_reconciled_at timestamptz;

alter table public.morpheuswire_provider_billing_documents enable row level security;
alter table public.morpheuswire_provider_billing_lines enable row level security;
alter table public.morpheuswire_provider_reconciliation_runs enable row level security;

drop policy if exists "service role manages provider billing documents"
    on public.morpheuswire_provider_billing_documents;
create policy "service role manages provider billing documents"
    on public.morpheuswire_provider_billing_documents for all
    using (auth.role() = 'service_role')
    with check (auth.role() = 'service_role');

drop policy if exists "service role manages provider billing lines"
    on public.morpheuswire_provider_billing_lines;
create policy "service role manages provider billing lines"
    on public.morpheuswire_provider_billing_lines for all
    using (auth.role() = 'service_role')
    with check (auth.role() = 'service_role');

drop policy if exists "service role manages reconciliation runs"
    on public.morpheuswire_provider_reconciliation_runs;
create policy "service role manages reconciliation runs"
    on public.morpheuswire_provider_reconciliation_runs for all
    using (auth.role() = 'service_role')
    with check (auth.role() = 'service_role');

-- Versioned rate-card changes do not rewrite historical rows.
insert into public.morpheuswire_model_pricing (
    provider, model,
    input_per_1m_usd, output_per_1m_usd, reasoning_per_1m_usd, cached_input_per_1m_usd,
    per_call_usd, unit, notes, effective_at
)
values
    ('replicate', 'google/nano-banana-2-lite',
        0, 0, 0, 0, 0.034, 'image',
        'Nano Banana 2 Lite published Replicate price; invoice/export reconciliation supersedes this estimate.',
        '2026-07-30'),
    ('xai', 'grok-4.5',
        2.00, 6.00, 6.00, 0.30, 0, 'token',
        'Published Grok 4.5 rate; per-response cost_in_usd_ticks is canonical when present.',
        '2026-07-30');

-- Tiers use cost markup, not gross-margin percentage:
-- 65% -> 1.8571, 62% -> 1.6316, 60% -> 1.5000, 59% -> 1.4390.
update public.morpheuswire_subscription_tiers as t
set monthly_price_usd = v.monthly_price_usd,
    included_credits = v.included_credits,
    api_markup_rate = v.api_markup_rate,
    updated_at = timezone('utc', now())
from (values
    ('payg',     0.00::numeric,    0.0::numeric, 1.8571::numeric),
    ('trial',    0.00::numeric,   75.0::numeric, 1.5000::numeric),
    ('starter', 29.00::numeric,  315.0::numeric, 1.6316::numeric),
    ('creator', 59.00::numeric,  674.0::numeric, 1.5000::numeric),
    ('pro',     99.00::numeric, 1160.0::numeric, 1.4390::numeric)
) as v(id, monthly_price_usd, included_credits, api_markup_rate)
where t.id = v.id;

update public.morpheuswire_credit_packs
set active = false
where id = 'spark';

update public.morpheuswire_credit_packs as p
set price_usd = v.price_usd,
    credits = v.credits,
    active = true
from (values
    ('flame',      9.99::numeric,  100.0::numeric),
    ('blaze',     24.99::numeric,  250.0::numeric),
    ('inferno',   49.99::numeric,  500.0::numeric),
    ('supernova', 99.99::numeric, 1000.0::numeric)
) as v(id, price_usd, credits)
where p.id = v.id;

-- Hold transition, wallet delta, and immutable ledger row must commit as one
-- transaction. A wallet failure leaves the hold in 'held' so retry is safe.
create or replace function public.economy_settle_credit_hold(
    p_hold_id uuid,
    p_actual_cost_usd numeric,
    p_settled_credits numeric,
    p_release boolean default false,
    p_description text default null
) returns jsonb
language plpgsql
as $$
declare
    v_hold public.morpheuswire_credit_holds;
    v_wallet public.morpheuswire_credit_wallets;
    v_delta numeric;
    v_txn_id uuid;
    v_final_status text;
begin
    if p_settled_credits < 0 then
        raise exception 'invalid_amount: settled credits must be nonnegative';
    end if;

    select * into v_hold
    from public.morpheuswire_credit_holds
    where id = p_hold_id
    for update;

    if not found then
        raise exception 'hold_not_found: %', p_hold_id;
    end if;
    if v_hold.status <> 'held' then
        return jsonb_build_object(
            'transitioned', false,
            'status', v_hold.status,
            'hold_id', v_hold.id
        );
    end if;

    select * into v_wallet
    from public.morpheuswire_credit_wallets
    where user_id = v_hold.user_id
    for update;
    if not found then
        raise exception 'wallet_not_found: %', v_hold.user_id;
    end if;

    v_delta := v_hold.hold_credits - p_settled_credits;
    if v_delta > 0 then
        update public.morpheuswire_credit_wallets
        set balance_credits = balance_credits + v_delta,
            lifetime_spent = greatest(0, lifetime_spent - v_delta),
            updated_at = timezone('utc', now())
        where user_id = v_hold.user_id;

        insert into public.morpheuswire_credit_transactions (
            user_id, kind, credits, balance_after, reference_id,
            reference_kind, tier_id, api_markup_rate, description, metadata
        ) values (
            v_hold.user_id, 'hold_release', v_delta,
            v_wallet.balance_credits + v_delta, v_hold.pipeline_job_id,
            'pipeline_job', v_hold.tier_id, v_hold.api_markup_rate,
            p_description, jsonb_build_object('hold_id', v_hold.id)
        ) returning id into v_txn_id;
    elsif v_delta < 0 then
        if v_wallet.balance_credits < abs(v_delta) then
            raise exception 'insufficient_credits: balance=%, overage=%',
                v_wallet.balance_credits, abs(v_delta);
        end if;
        update public.morpheuswire_credit_wallets
        set balance_credits = balance_credits - abs(v_delta),
            lifetime_spent = lifetime_spent + abs(v_delta),
            updated_at = timezone('utc', now())
        where user_id = v_hold.user_id;

        insert into public.morpheuswire_credit_transactions (
            user_id, kind, credits, balance_after, reference_id,
            reference_kind, tier_id, api_markup_rate, description, metadata
        ) values (
            v_hold.user_id, 'job_settle', v_delta,
            v_wallet.balance_credits + v_delta, v_hold.pipeline_job_id,
            'pipeline_job', v_hold.tier_id, v_hold.api_markup_rate,
            p_description, jsonb_build_object('hold_id', v_hold.id)
        ) returning id into v_txn_id;
    end if;

    v_final_status := case when p_release then 'released' else 'settled' end;
    update public.morpheuswire_credit_holds
    set status = v_final_status,
        actual_cost_usd = case when p_release then 0 else p_actual_cost_usd end,
        settled_credits = case when p_release then 0 else p_settled_credits end,
        settled_at = timezone('utc', now())
    where id = v_hold.id;

    return jsonb_build_object(
        'transitioned', true,
        'status', v_final_status,
        'hold_id', v_hold.id,
        'wallet_delta_credits', v_delta,
        'transaction_id', v_txn_id
    );
end;
$$;

revoke execute on function public.economy_settle_credit_hold(
    uuid, numeric, numeric, boolean, text
) from public, anon, authenticated;
grant execute on function public.economy_settle_credit_hold(
    uuid, numeric, numeric, boolean, text
) to service_role;

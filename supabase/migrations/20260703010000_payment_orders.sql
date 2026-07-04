-- Payment orders — purchase lifecycle ledger that wraps the credit economy.
--
-- A payment order is created BEFORE money moves (status='pending'), carries the
-- Stripe Checkout Session through to completion, and is fulfilled exactly once
-- (credit grant for packs, subscription start for tiers). This is the seam the
-- payment provider plugs into: the provider only ever touches this table, the
-- credit wallet/ledger stays provider-agnostic.
--
-- Uses the morpheus_* naming for new artifacts (screenwire_* is the retired
-- brand and is intentionally left untouched). The order FK-references the
-- existing screenwire_credit_wallets owner (auth.users) directly.

create table if not exists public.morpheuswire_payment_orders (
    id                      uuid primary key default gen_random_uuid(),
    user_id                 uuid not null references auth.users(id) on delete cascade,
    order_type              text not null check (order_type in ('pack','subscription')),
    target_id               text not null,            -- credit pack id or subscription tier id
    provider                text not null default 'stripe',
    provider_session_id     text,                     -- Stripe Checkout Session id
    provider_payment_id     text,                     -- PaymentIntent (pack) or Subscription (tier) id
    provider_customer_id    text,                     -- Stripe Customer id
    idempotency_key         text,
    amount_usd              numeric(10,2) not null default 0,
    currency                text not null default 'usd',
    credits                 numeric(12,4) not null default 0,   -- credits owed on success
    status                  text not null default 'pending'
                            check (status in ('pending','processing','succeeded','failed','cancelled')),
    failure_reason          text,
    credits_granted         numeric(12,4),
    fulfillment_txn_id      text,                     -- credit ledger txn id once fulfilled
    metadata                jsonb not null default '{}'::jsonb,
    created_at              timestamptz not null default now(),
    updated_at              timestamptz not null default now(),
    completed_at            timestamptz
);

create index if not exists ix_morpheuswire_payment_orders_user
    on public.morpheuswire_payment_orders(user_id, created_at desc);

create unique index if not exists ux_morpheuswire_payment_orders_idem
    on public.morpheuswire_payment_orders(idempotency_key)
    where idempotency_key is not null;

create unique index if not exists ux_morpheuswire_payment_orders_session
    on public.morpheuswire_payment_orders(provider_session_id)
    where provider_session_id is not null;

-- ---------------------------------------------------------------------------
-- RLS — own-row read, service role writes (mirrors the economy tables).
-- ---------------------------------------------------------------------------

alter table public.morpheuswire_payment_orders enable row level security;

drop policy if exists "users read own payment orders" on public.morpheuswire_payment_orders;
create policy "users read own payment orders"
    on public.morpheuswire_payment_orders for select
    using (auth.uid() = user_id);

drop policy if exists "service role manages payment orders" on public.morpheuswire_payment_orders;
create policy "service role manages payment orders"
    on public.morpheuswire_payment_orders for all
    using (auth.role() = 'service_role');

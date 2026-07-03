# Economy Install — Implementation Plan

> **Branch:** `Economy-Install` off `dev`
> **Goal:** Implement a full credit-based economy with PAYG rates, subscription tiers, credit packs, per-API-call cost tracking, and pre-transaction balance gates on job launches.
>
> **Trial model:** No permanent free tier. Trial access is invite-code-gated, granting **$5 in credits** and a hard **30-frame cap** per project. Users must subscribe or purchase credit packs after the trial.

---

## 1. Architecture Overview

The economy sits between the existing **access / quota** layer and the **pipeline execution** layer. Today the system has:

- `access/tiers.py` — role-based permissions (`locked → trial → member → basic → premium → admin`)
- `core/quotas.py` — `check_team_quota()` enforces monthly job/token/cost ceilings per team
- `core/usage_tracking.py` — `UsageTracker` writes `morpheuswire_usage_jobs` + `morpheuswire_token_usage` rows asynchronously
- `persistence/usage.py` — Supabase CRUD for usage tables, quotas, alerts, model pricing
- `web/sidecar_app.py` — calls `check_team_quota()` before spawning pipeline jobs (HTTP 402 on exceeded)
- `pipeline/handlers/base.py` — calls `estimate_per_call_cost()` and records usage after each API call

The economy adds a **credit wallet** and **transaction ledger** that wraps this infrastructure:

```
┌──────────────────────────────────────────────────────────┐
│                     FRONTEND (React)                      │
│  Pricing Page → Checkout → Credit Balance → Usage Dashboard│
└────────────────┬─────────────────────────────────────────┘
                 │ REST API
┌────────────────▼─────────────────────────────────────────┐
│                     GATEWAY (FastAPI)                      │
│  /api/economy/subscribe                                    │
│  /api/economy/purchase-pack                                │
│  /api/economy/balance                                      │
│  /api/economy/transactions                                 │
│  /api/economy/estimate?profile=standard                    │
└────────┬───────────────────────────┬─────────────────────┘
         │                           │
┌────────▼─────────┐    ┌───────────▼──────────────────────┐
│  ECONOMY ENGINE   │    │   EXISTING PIPELINE              │
│  (core/economy.py)│    │   check_team_quota() → spawn_job │
│                   │    │   UsageTracker → token_usage rows │
│  • Credit wallet  │    └───────────────────────────────────┘
│  • Balance check  │              │
│  • Tier resolver  │    ┌─────────▼──────────────────────┐
│  • Markup calc    │    │   POST-JOB SETTLEMENT           │
│  • Pack purchase  │    │   (core/economy_settlement.py)   │
│  • Sub lifecycle  │    │   Reads actual usage_jobs cost,  │
│  • Ledger writes  │    │   applies tier markup, debits    │
└──────────────────┘    │   wallet, writes ledger row.     │
                        └──────────────────────────────────┘
```

---

## 2. Data Model — New Supabase Tables

All new tables use the `morpheuswire_` prefix for consistency with existing schema.

### 2.1 `morpheuswire_subscription_tiers` (reference / config)

Defines the available subscription plans. Seed data, rarely mutated.

```sql
create table if not exists public.morpheuswire_subscription_tiers (
    id                  text primary key,           -- 'payg','starter','creator','pro','trial'
    name                text not null,
    monthly_price_usd   numeric(10,2) not null default 0,
    included_credits    numeric(10,2) not null default 0,
    api_markup_rate     numeric(5,4) not null default 0.75,  -- 0.75 = 75% PAYG, 0.25 = 25% Pro
    max_active_projects integer,                     -- null = unlimited
    features            jsonb not null default '{}'::jsonb,
    priority_queue      boolean not null default false,
    display_order       integer not null default 0,
    active              boolean not null default true,
    created_at          timestamptz not null default now(),
    updated_at          timestamptz not null default now()
);
```

Seed rows:

| id | monthly_price_usd | included_credits | api_markup_rate |
|----|-------------------|------------------|-----------------|
| payg | 0 | 0 | 0.75 |
| trial | 0 | 5.00 | 0.75 |
| starter | 24.99 | 35.00 | 0.50 |
| creator | 44.99 | 65.00 | 0.35 |
| pro | 69.99 | 100.00 | 0.25 |

### 2.2 `morpheuswire_credit_packs` (reference / config)

Available credit pack products.

```sql
create table if not exists public.morpheuswire_credit_packs (
    id              text primary key,               -- 'spark','flame','blaze','inferno','supernova'
    name            text not null,
    price_usd       numeric(10,2) not null,
    credits         numeric(10,2) not null,
    display_order   integer not null default 0,
    active          boolean not null default true,
    created_at      timestamptz not null default now()
);
```

### 2.3 `morpheuswire_user_subscriptions` (per-user state)

Tracks the active subscription for each user. One active row per user.

```sql
create table if not exists public.morpheuswire_user_subscriptions (
    id                  uuid primary key default gen_random_uuid(),
    user_id             uuid not null references auth.users(id) on delete cascade,
    tier_id             text not null references public.morpheuswire_subscription_tiers(id),
    status              text not null default 'active'
                        check (status in ('active','cancelled','past_due','trialing')),
    current_period_start timestamptz not null default now(),
    current_period_end   timestamptz not null,
    stripe_subscription_id text,                    -- future: Stripe integration
    stripe_customer_id     text,                    -- future: Stripe integration
    metadata            jsonb not null default '{}'::jsonb,
    created_at          timestamptz not null default now(),
    updated_at          timestamptz not null default now()
);

create unique index if not exists ux_user_subscriptions_active
    on public.morpheuswire_user_subscriptions(user_id) where status in ('active','trialing','past_due');
```

### 2.4 `morpheuswire_credit_wallets` (per-user balance)

Single balance row per user. Updated atomically via RPC.

```sql
create table if not exists public.morpheuswire_credit_wallets (
    user_id             uuid primary key references auth.users(id) on delete cascade,
    balance_credits     numeric(12,4) not null default 0
                        check (balance_credits >= 0),
    lifetime_purchased  numeric(12,4) not null default 0,
    lifetime_spent      numeric(12,4) not null default 0,
    lifetime_granted    numeric(12,4) not null default 0,  -- from sub included credits
    updated_at          timestamptz not null default now()
);
```

### 2.5 `morpheuswire_credit_transactions` (immutable ledger)

Every credit movement is a ledger row. This is the audit trail.

```sql
create table if not exists public.morpheuswire_credit_transactions (
    id                  uuid primary key default gen_random_uuid(),
    user_id             uuid not null references auth.users(id) on delete cascade,
    kind                text not null check (kind in (
        'subscription_grant',      -- monthly included credits deposited
        'pack_purchase',           -- credit pack bought
        'job_hold',                -- pre-flight hold before job launch
        'job_settle',              -- actual cost settled after job completes
        'hold_release',            -- unused hold returned on job failure/cancel
        'admin_grant',             -- manual admin credit grant
        'admin_debit',             -- manual admin debit
        'refund',                  -- refund for failed generation
        'expiry',                  -- unused subscription credits expired at period end
        'trial_grant'              -- credits granted on trial invite redemption
    )),
    credits             numeric(12,4) not null,  -- positive = deposit, negative = debit
    balance_after       numeric(12,4) not null,
    reference_id        text,                    -- pipeline_job_id, pack_id, sub_id, etc.
    reference_kind      text,                    -- 'pipeline_job','credit_pack','subscription'
    tier_id             text,                    -- tier at time of transaction
    api_markup_rate     numeric(5,4),            -- markup applied at time of transaction
    description         text,
    metadata            jsonb not null default '{}'::jsonb,
    created_at          timestamptz not null default now()
);

create index if not exists ix_credit_txn_user on public.morpheuswire_credit_transactions(user_id, created_at desc);
create index if not exists ix_credit_txn_ref on public.morpheuswire_credit_transactions(reference_id) where reference_id is not null;
create index if not exists ix_credit_txn_kind on public.morpheuswire_credit_transactions(kind, created_at desc);
```

### 2.6 `morpheuswire_credit_holds` (in-flight job reservations)

Holds reserve credits before a job runs. Released or settled on completion.

```sql
create table if not exists public.morpheuswire_credit_holds (
    id                  uuid primary key default gen_random_uuid(),
    user_id             uuid not null references auth.users(id) on delete cascade,
    pipeline_job_id     text not null,
    hold_credits        numeric(12,4) not null check (hold_credits > 0),
    status              text not null default 'held'
                        check (status in ('held','settled','released')),
    estimated_cost_usd  numeric(12,4),
    actual_cost_usd     numeric(12,4),
    settled_credits     numeric(12,4),              -- actual credits debited on settle
    tier_id             text not null,
    api_markup_rate     numeric(5,4) not null,
    created_at          timestamptz not null default now(),
    settled_at          timestamptz
);

create index if not exists ix_credit_holds_user_active
    on public.morpheuswire_credit_holds(user_id) where status = 'held';
create index if not exists ix_credit_holds_job
    on public.morpheuswire_credit_holds(pipeline_job_id);
```

### 2.7 RPCs (Atomic Operations)

These Postgres functions ensure wallet operations are atomic and race-free.

```sql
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
    -- Validate input
    if p_credits <= 0 then
        raise exception 'invalid_amount: p_credits must be positive, got %', p_credits;
    end if;

    -- Lock wallet row
    select * into v_wallet from public.morpheuswire_credit_wallets
    where user_id = p_user_id for update;

    if not found then
        raise exception 'wallet_not_found: %', p_user_id;
    end if;

    if v_wallet.balance_credits < p_credits then
        raise exception 'insufficient_credits: balance=%, required=%',
            v_wallet.balance_credits, p_credits;
    end if;

    -- Debit
    update public.morpheuswire_credit_wallets
    set balance_credits = balance_credits - p_credits,
        lifetime_spent = lifetime_spent + p_credits,
        updated_at = now()
    where user_id = p_user_id;

    -- Ledger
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
    -- Upsert wallet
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

    -- Ledger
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
```

---

## 3. Implementation Phases

### Phase 1 — Schema & Config (Backend Foundation)

**New files:**
| File | Purpose |
|------|---------|
| `supabase/migrations/YYYYMMDD_economy_schema.sql` | All tables, RPCs, RLS policies, seed data |
| `core/economy.py` | Economy engine: tier resolution, markup calc, balance check, hold/settle |
| `core/economy_settlement.py` | Post-job settlement: reads actual cost, applies markup, debits wallet |
| `persistence/economy.py` | Supabase CRUD for economy tables (wallets, transactions, holds, subs) |

**Modified files:**
| File | Change |
|------|--------|
| `persistence/__init__.py` | Register `get_economy_persistence()` factory |
| `access/tiers.py` | Expand `ROLE_PRIORITY` to include economy tier names, add `resolve_subscription_tier()` |
| `core/usage_tracking.py` | Add `FALLBACK_MARKUP_RATES` dict matching tier → markup rate |

**Migration seed data:**
- 5 subscription tiers (payg/trial/starter/creator/pro)
- 5 credit packs (spark/flame/blaze/inferno/supernova)
- PAYG project open fees per profile size
- RLS policies: users read own wallet/transactions, service role writes all

### Phase 2 — Pre-Transaction Gate (Job Launch Guard)

The critical change: **before any pipeline job launches, the economy engine estimates the cost, places a credit hold, and blocks if insufficient balance.**

**Flow:**
```
User clicks "Generate" in Studio
  → POST /api/projects/{id}/pipeline/start
    → gateway_app.py forwards to sidecar
      → sidecar_app.py spawn_pipeline_phase()
        → [EXISTING] check_team_quota()           ← team-level ceiling
        → [NEW]      economy_preflight_gate()      ← user credit balance
          1. Resolve user's active subscription tier
          2. Look up API markup rate for that tier
          3. Estimate project cost: base_api_cost × (1 + markup)
          4. Add project open fee (PAYG only)
          5. Check wallet balance ≥ estimated cost
          6. Place credit hold (morpheuswire_credit_holds)
          7. Debit hold amount from wallet
          8. Return hold_id for settlement reference
        → [EXISTING] queue pipeline job (with hold_id in payload metadata)
```

**Modified files:**
| File | Change |
|------|--------|
| `web/sidecar_app.py` | Add `economy_preflight_gate()` call after `check_team_quota()`, pass `hold_id` into job payload |
| `core/economy.py` | Implement `economy_preflight_gate(user_id, project_profile, tier)` |
| `workers/supabase_pipeline_worker.py` | On job complete/fail, call `economy_settle_job()` with hold_id |

**Error responses:**
- `402 insufficient_credits` — wallet balance too low for estimated job cost
- `402 subscription_required` — action requires a subscription (e.g., project count exceeded)

### Phase 3 — Post-Job Settlement

After a pipeline job completes, the worker settles the hold against actual costs.

**Flow:**
```
Worker completes pipeline job
  → economy_settle_job(hold_id, pipeline_job_id)
    1. Sum actual API costs from morpheuswire_token_usage for this job
    2. Apply tier markup: actual_cost × (1 + markup_rate)
    3. Compare to hold amount
    4. If actual < hold: release excess credits back to wallet
    5. If actual > hold: debit additional credits (or flag overage)
    6. Mark hold as 'settled', write ledger rows
    7. Log settlement to morpheuswire_credit_transactions
```

**On job failure/cancellation:**
- Release full hold back to wallet
- Write `hold_release` ledger row
- No credits consumed

**Modified files:**
| File | Change |
|------|--------|
| `core/economy_settlement.py` | `settle_job()`, `release_hold()` |
| `workers/supabase_pipeline_worker.py` | Call settlement in `_mark_job_terminal()` |

### Phase 4 — Subscription Lifecycle & Credit Grants

**Monthly credit grant flow:**
```
Subscription period starts (or renews)
  → economy_grant_subscription_credits(user_id, tier_id)
    1. Credit included_credits to wallet
    2. Write 'subscription_grant' ledger row
    3. If prior period had unused sub credits, write 'expiry' ledger row
```

**Subscription state changes:**
- `subscribe(user_id, tier_id)` — create subscription row, grant initial credits
- `upgrade(user_id, new_tier_id)` — prorate remaining period, apply new tier
- `cancel(user_id)` — mark status='cancelled', tier downgrades to free at period end
- `renew(user_id)` — called by cron/webhook, grants next month's credits

**New files:**
| File | Purpose |
|------|---------|
| `core/economy_subscriptions.py` | Subscription lifecycle: subscribe, upgrade, cancel, renew |

**Modified files:**
| File | Change |
|------|--------|
| `web/team_console_api.py` | Add subscription management endpoints |

### Phase 5 — Credit Pack Purchasing

**Flow:**
```
User selects pack in Studio
  → POST /api/economy/purchase-pack {pack_id: "blaze"}
    1. Validate pack exists and is active
    2. [Future: charge via Stripe]
    3. Credit pack credits to wallet via economy_credit_credits()
    4. Write 'pack_purchase' ledger row
    5. Return updated balance
```

**API endpoints (all on gateway):**
| Method | Path | Purpose |
|--------|------|---------|
| GET | `/api/economy/tiers` | List subscription tiers with features |
| GET | `/api/economy/packs` | List credit packs with prices |
| GET | `/api/economy/balance` | Current wallet balance + tier |
| GET | `/api/economy/transactions` | Paginated ledger history |
| GET | `/api/economy/estimate?profile=standard` | Cost estimate for a project at user's tier |
| POST | `/api/economy/subscribe` | Start/change subscription |
| POST | `/api/economy/cancel-subscription` | Cancel subscription |
| POST | `/api/economy/purchase-pack` | Buy a credit pack |

**New files:**
| File | Purpose |
|------|---------|
| `web/economy_api.py` | FastAPI router for all economy endpoints |

**Modified files:**
| File | Change |
|------|--------|
| `web/gateway_app.py` | Mount economy router |

### Phase 6 — Frontend Integration

**New React components:**
| Component | Purpose |
|-----------|---------|
| `src/components/economy/CreditBalance.tsx` | Header badge showing current credit balance |
| `src/components/economy/SubscriptionManager.tsx` | Tier comparison + subscribe/upgrade/cancel |
| `src/components/economy/CreditPackStore.tsx` | Pack purchase cards |
| `src/components/economy/TransactionHistory.tsx` | Ledger table with filters |
| `src/components/economy/CostEstimator.tsx` | Pre-launch cost preview before "Generate" |
| `src/components/economy/InsufficientCreditsModal.tsx` | Shown on 402, links to pack store |

**Modified React files:**
| File | Change |
|------|--------|
| `src/config.ts` | Replace placeholder `pricingConfig` with real tier/pack data |
| `src/sections/Pricing.tsx` | Render actual subscription tiers + credit packs |
| `src/store/` | Add `economyStore.ts` (Zustand) for balance, tier, transactions |
| `src/services/` | Add `economyService.ts` for API calls |
| Project workspace header | Show credit balance badge |
| Generate button | Pre-flight cost estimate + confirmation |

### Phase 7 — API Cost Tracking Enhancement

The existing `UsageTracker` already records per-call costs. The economy layer needs:

1. **Markup-aware cost display**: Every `morpheuswire_token_usage` row gets a new column `user_cost_usd` = `estimated_cost_usd × (1 + markup_rate)` so the ledger can show what the user was charged vs. what the platform paid.

2. **Per-phase cost rollups**: The settlement engine sums costs per pipeline job, not per API call. This uses the existing `usage_job_id` foreign key chain.

**Modified files:**
| File | Change |
|------|--------|
| `core/usage_tracking.py` | Add `user_cost_usd` calculation using tier markup |
| `persistence/usage.py` | Add `sum_job_cost(pipeline_job_id)` method |

---

## 4. PAYG Project Open Fees

PAYG users (no subscription) pay a flat fee per project launch, tiered by project profile:

| Profile | Open Fee |
|---------|----------|
| Micro (1 scene) | $3.99 |
| Light (3 scenes) | $7.99 |
| Standard (10 scenes) | $14.99 |
| Heavy (25 scenes) | $29.99 |

These are stored in `morpheuswire_subscription_tiers.features` JSONB for the `free` tier, or in a dedicated `morpheuswire_project_open_fees` config table. The pre-flight gate adds this to the hold amount for PAYG users.

Subscribers pay **no** project open fees — this is a key incentive to subscribe.

---

## 5. API Markup Rate Ladder

The markup rate determines how much credits each API call costs relative to the platform's actual cost:

| Tier | Markup | $1 of API costs user... | Platform margin |
|------|--------|------------------------|-----------------|
| PAYG (free) | 75% | $1.75 in credits | 43% |
| Starter | 50% | $1.50 in credits | 33% |
| Creator | 35% | $1.35 in credits | 26% |
| Pro | 25% | $1.25 in credits | 20% |

The markup is applied during settlement: `user_cost = actual_api_cost × (1 + markup_rate)`.

---

## 6. Integration Points Summary

### Existing code that needs modification:

```
web/sidecar_app.py           — Add economy_preflight_gate() in spawn_pipeline_phase()
web/gateway_app.py           — Mount economy_api router
workers/supabase_pipeline_worker.py — Call economy_settle_job() on terminal status
core/usage_tracking.py       — Add user_cost_usd with markup
persistence/__init__.py      — Register economy persistence
access/tiers.py              — Map subscription tiers to role capabilities
apps/morpheus-studio/src/config.ts — Real pricing data
apps/morpheus-studio/src/sections/Pricing.tsx — Live tier cards
```

### New code:

```
supabase/migrations/YYYYMMDD_economy_schema.sql
core/economy.py
core/economy_settlement.py
core/economy_subscriptions.py
persistence/economy.py
web/economy_api.py
apps/morpheus-studio/src/components/economy/    (6 components)
apps/morpheus-studio/src/store/economyStore.ts
apps/morpheus-studio/src/services/economyService.ts
```

---

## 7. Rollout Strategy

1. **Migration first** — Deploy schema migration. All new tables are additive; no existing tables are altered destructively. The `economy_preflight_gate()` auto-creates a wallet for trial users on first encounter (via `economy_credit_credits()` upsert) and defaults to allowing all requests when the economy is disabled via env var (graceful degradation).

2. **Backend second** — Deploy `core/economy.py`, settlement, persistence, and API routes. The gate is initially in **audit mode**: logs what it would block but doesn't actually block. This lets us verify cost estimates match reality.

3. **Enable gate** — Flip `MORPHEUSWIRE_ECONOMY_ENABLED=true` env var to activate hard blocking. Before this, all users run as-if PAYG with unlimited credits.

4. **Frontend third** — Deploy pricing page, credit balance, pack store, and the pre-launch cost estimator. Users can now see and manage their economy.

5. **Stripe integration** — Phase 2 follow-up. Initially, subscriptions and pack purchases are admin-granted (internal testing). Stripe Checkout + webhooks added as a separate PR.

---

## 8. Environment Variables

| Variable | Default | Purpose |
|----------|---------|---------|
| `MORPHEUSWIRE_ECONOMY_ENABLED` | `false` | Master switch for credit gate enforcement |
| `MORPHEUSWIRE_ECONOMY_AUDIT_MODE` | `true` | Log blocks but don't enforce (for testing) |
| `MORPHEUSWIRE_DEFAULT_TRIAL_CREDITS` | `5.00` | Credits granted on trial invite redemption |
| `MORPHEUSWIRE_TRIAL_FRAME_CAP` | `30` | Max frame budget for trial-role users |
| `MORPHEUSWIRE_HOLD_BUFFER_PERCENT` | `0.20` | Hold 20% more than estimate to absorb variance |
| `MORPHEUSWIRE_STRIPE_SECRET_KEY` | — | Stripe API key (Phase 2) |
| `MORPHEUSWIRE_STRIPE_WEBHOOK_SECRET` | — | Stripe webhook signing secret (Phase 2) |

---

## 9. Testing Plan

| Test | Type | Coverage |
|------|------|----------|
| Wallet debit/credit RPCs | Unit (SQL) | Atomic balance updates, insufficient balance rejection |
| `economy_preflight_gate()` | Unit (Python) | Tier resolution, cost estimation, hold creation, 402 on low balance |
| `economy_settle_job()` | Unit (Python) | Hold settlement, excess release, overage handling |
| Subscription lifecycle | Integration | Subscribe → grant → usage → renew → cancel → expiry |
| Pack purchase flow | Integration | Purchase → credit → balance update → ledger row |
| End-to-end pipeline with gate | E2E | Generate project → hold → execute → settle → ledger |
| Concurrent wallet operations | Stress | Multiple simultaneous holds on same wallet (row locking) |

---

## 10. File Manifest

Files planned for creation or modification during implementation:

### New Files
- `docs/ECONOMY_INSTALL_PLAN.md` — This document
- `supabase/migrations/YYYYMMDD_economy_schema.sql` — Database schema
- `core/economy.py` — Economy engine
- `core/economy_settlement.py` — Post-job settlement
- `core/economy_subscriptions.py` — Subscription lifecycle
- `persistence/economy.py` — Economy persistence layer
- `web/economy_api.py` — Economy REST API router
- `apps/morpheus-studio/src/components/economy/` — React components (6 files)
- `apps/morpheus-studio/src/store/economyStore.ts` — Zustand store
- `apps/morpheus-studio/src/services/economyService.ts` — API service
- `tests/test_economy.py` — Economy unit tests
- `tests/test_economy_settlement.py` — Settlement unit tests

### Modified Files
- `web/sidecar_app.py` — Add `economy_preflight_gate()` call
- `web/gateway_app.py` — Mount economy router
- `workers/supabase_pipeline_worker.py` — Call settlement on job terminal
- `core/usage_tracking.py` — Add `user_cost_usd` with markup
- `persistence/__init__.py` — Register economy persistence
- `access/tiers.py` — Map subscription tiers
- `apps/morpheus-studio/src/config.ts` — Real pricing config
- `apps/morpheus-studio/src/sections/Pricing.tsx` — Live tier rendering
- `.env.example` — Add economy env vars

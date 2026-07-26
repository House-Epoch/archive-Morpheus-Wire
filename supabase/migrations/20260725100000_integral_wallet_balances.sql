-- Whole-credit wallets — one-time reconciliation.
--
-- Credits are the billing unit (integral, 1-credit floor), but balances
-- accumulated fractional residue from two sources: pre-reconciliation holds
-- charged in the old 1-credit-per-marked-up-dollar units, and fractional
-- preflight holds (exact estimate * buffer). The runtime now moves wallets
-- in whole credits only (holds ceil, fees integral, settlements integral).
--
-- This migration rounds every fractional balance UP to the next whole credit
-- (goodwill direction — the platform absorbs < 1 credit = < $0.06 per
-- wallet) and writes an admin_grant ledger row per wallet so the audit trail
-- explains the adjustment.

with fractional as (
    select user_id,
           balance_credits,
           ceil(balance_credits) - balance_credits as topup
    from public.morpheuswire_credit_wallets
    where balance_credits <> floor(balance_credits)
),
updated as (
    update public.morpheuswire_credit_wallets w
    set balance_credits  = ceil(w.balance_credits),
        lifetime_granted = w.lifetime_granted + f.topup,
        updated_at       = now()
    from fractional f
    where w.user_id = f.user_id
    returning w.user_id, f.topup, w.balance_credits as balance_after
)
insert into public.morpheuswire_credit_transactions
    (user_id, kind, credits, balance_after, reference_kind, description)
select user_id,
       'admin_grant',
       topup,
       balance_after,
       'unit_reconciliation',
       'Round balance up to whole credits (unit reconciliation, 2026-07-25)'
from updated
where topup > 0;

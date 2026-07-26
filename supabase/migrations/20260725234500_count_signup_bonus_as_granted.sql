-- Count signup_bonus toward lifetime_granted.
--
-- economy_credit_credits buckets each movement into lifetime_granted or
-- lifetime_purchased by kind. signup_bonus, added in 20260725220000, matched
-- neither, so the 500 credits landed in balance_credits while lifetime_granted
-- stayed 0. The admin console's Wallets & grants tab and the finance rollups
-- both read lifetime_granted, so every backfilled account showed "granted 0"
-- next to a 500 balance that had plainly been granted.
--
-- The function body is otherwise unchanged from the deployed definition.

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
        case when p_kind in ('subscription_grant','admin_grant','trial_grant','signup_bonus') then p_credits else 0 end,
        case when p_kind = 'pack_purchase' then p_credits else 0 end
    )
    on conflict (user_id) do update
    set balance_credits = morpheuswire_credit_wallets.balance_credits + p_credits,
        lifetime_granted = morpheuswire_credit_wallets.lifetime_granted +
            case when p_kind in ('subscription_grant','admin_grant','trial_grant','signup_bonus') then p_credits else 0 end,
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

-- Repair the wallets already credited under the old bucketing. The ledger is
-- the source of truth, so add exactly the signup_bonus total each wallet has
-- on record and nothing else.
update public.morpheuswire_credit_wallets w
set lifetime_granted = w.lifetime_granted + b.bonus_total,
    updated_at = now()
from (
    select user_id, sum(credits) as bonus_total
    from public.morpheuswire_credit_transactions
    where kind = 'signup_bonus'
    group by user_id
) b
where b.user_id = w.user_id;

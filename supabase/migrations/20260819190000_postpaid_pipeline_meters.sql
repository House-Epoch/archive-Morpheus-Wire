-- Complete the post-paid pipeline economy introduced by 20260811120000.
-- Legacy rows remain prepaid and keep their existing refund semantics. New
-- rows are meters only: they move no wallet credits until completed provider
-- work is settled.

begin;

alter table public.morpheuswire_credit_holds
    add column if not exists billing_mode text not null default 'legacy_prepaid'
    check (billing_mode in ('legacy_prepaid', 'postpaid_meter'));

comment on column public.morpheuswire_credit_holds.billing_mode is
    'legacy_prepaid rows were debited at creation; postpaid_meter rows are '
    'non-financial execution meters and debit only when completed work settles.';

create or replace function public.economy_settle_postpaid_meter(
    p_hold_id uuid,
    p_actual_cost_usd numeric,
    p_settled_credits numeric,
    p_release boolean default false,
    p_description text default null,
    p_metadata jsonb default '{}'::jsonb
) returns jsonb
language plpgsql
security definer
set search_path = public
as $$
declare
    v_hold public.morpheuswire_credit_holds;
    v_wallet public.morpheuswire_credit_wallets;
    v_txn public.morpheuswire_credit_transactions;
    v_after numeric;
    v_floor numeric := public.morpheuswire_overdraft_floor();
    v_credits numeric := greatest(0, ceil(coalesce(p_settled_credits, 0)));
begin
    select * into v_hold
      from public.morpheuswire_credit_holds
     where id = p_hold_id
     for update;

    if not found then
        return jsonb_build_object('transitioned', false, 'reason', 'meter_not_found');
    end if;
    if v_hold.status <> 'held' then
        return jsonb_build_object('transitioned', false, 'reason', 'already_transitioned', 'status', v_hold.status);
    end if;
    if v_hold.billing_mode <> 'postpaid_meter' then
        raise exception 'wrong_billing_mode: hold % is %', p_hold_id, v_hold.billing_mode;
    end if;

    if p_release or v_credits = 0 then
        update public.morpheuswire_credit_holds
           set status = case when p_release then 'released' else 'settled' end,
               actual_cost_usd = greatest(0, coalesce(p_actual_cost_usd, 0)),
               settled_credits = 0,
               settled_at = now()
         where id = p_hold_id;
        return jsonb_build_object('transitioned', true, 'charged_credits', 0,
                                  'status', case when p_release then 'released' else 'settled' end);
    end if;

    select * into v_wallet
      from public.morpheuswire_credit_wallets
     where user_id = v_hold.user_id
     for update;
    if not found then
        raise exception 'wallet_not_found: %', v_hold.user_id;
    end if;

    v_after := v_wallet.balance_credits - v_credits;
    if v_after < v_floor then
        raise exception 'insufficient_credits: balance=%, required=%, floor=%',
            v_wallet.balance_credits, v_credits, v_floor;
    end if;

    update public.morpheuswire_credit_wallets
       set balance_credits = v_after,
           lifetime_spent = lifetime_spent + v_credits,
           updated_at = now()
     where user_id = v_hold.user_id;

    insert into public.morpheuswire_credit_transactions
        (user_id, kind, credits, balance_after, reference_id, reference_kind,
         tier_id, api_markup_rate, description, metadata)
    values
        (v_hold.user_id, 'job_settle', -v_credits, v_after,
         v_hold.pipeline_job_id, 'pipeline_job', v_hold.tier_id,
         v_hold.api_markup_rate, p_description,
         coalesce(p_metadata, '{}'::jsonb) || jsonb_build_object(
             'billing_mode', 'postpaid_meter',
             'hold_id', v_hold.id,
             'authoring_revision', v_hold.authoring_revision
         ))
    returning * into v_txn;

    update public.morpheuswire_credit_holds
       set status = 'settled',
           actual_cost_usd = greatest(0, coalesce(p_actual_cost_usd, 0)),
           settled_credits = v_credits,
           settled_at = now()
     where id = p_hold_id;

    return jsonb_build_object('transitioned', true, 'charged_credits', v_credits,
                              'status', 'settled', 'transaction_id', v_txn.id,
                              'balance_after', v_after);
end;
$$;

revoke all on function public.economy_settle_postpaid_meter(uuid, numeric, numeric, boolean, text, jsonb) from public;
grant execute on function public.economy_settle_postpaid_meter(uuid, numeric, numeric, boolean, text, jsonb) to service_role;

commit;

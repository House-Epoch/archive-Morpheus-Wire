-- Make credit reservation idempotent and transactional per pipeline job.
--
-- Historical retries could debit a wallet and insert several open holds for
-- one pipeline_job_id. Reconcile every redundant debit before enforcing the
-- invariant; leaving those credits debited would make the ledger and wallet
-- permanently overstate spend.

do $$
begin
    lock table public.morpheuswire_credit_holds in share row exclusive mode;
    lock table public.morpheuswire_credit_wallets in share row exclusive mode;
    lock table public.morpheuswire_credit_transactions in share row exclusive mode;

    if exists (
        select 1
        from (
            select
                h.user_id,
                row_number() over (
                    partition by h.pipeline_job_id
                    order by h.created_at desc nulls last, h.id desc
                ) as rn
            from public.morpheuswire_credit_holds h
            where h.status = 'held'
        ) ranked
        left join public.morpheuswire_credit_wallets w on w.user_id = ranked.user_id
        where ranked.rn > 1 and w.user_id is null
    ) then
        raise exception 'duplicate_hold_reconciliation_failed: wallet missing';
    end if;

    create temporary table redundant_credit_holds on commit drop as
    with ranked as (
        select
            h.*,
            row_number() over (
                partition by h.pipeline_job_id
                order by h.created_at desc nulls last, h.id desc
            ) as rn
        from public.morpheuswire_credit_holds h
        where h.status = 'held'
    )
    select
        ranked.id,
        ranked.user_id,
        ranked.pipeline_job_id,
        ranked.hold_credits,
        ranked.tier_id,
        ranked.api_markup_rate,
        w.balance_credits as starting_balance,
        sum(ranked.hold_credits) over (
            partition by ranked.user_id
            order by ranked.created_at nulls first, ranked.id
            rows between unbounded preceding and current row
        ) as running_refund
    from ranked
    join public.morpheuswire_credit_wallets w on w.user_id = ranked.user_id
    where ranked.rn > 1;

    insert into public.morpheuswire_credit_transactions (
        user_id,
        kind,
        credits,
        balance_after,
        reference_id,
        reference_kind,
        tier_id,
        api_markup_rate,
        description,
        metadata
    )
    select
        user_id,
        'hold_release',
        hold_credits,
        starting_balance + running_refund,
        pipeline_job_id,
        'pipeline_job',
        tier_id,
        api_markup_rate,
        'Reconciled redundant job hold',
        jsonb_build_object('hold_id', id, 'reconciliation', 'duplicate_held_job')
    from redundant_credit_holds;

    update public.morpheuswire_credit_wallets w
    set
        balance_credits = w.balance_credits + refunds.total_credits,
        lifetime_spent = greatest(0, w.lifetime_spent - refunds.total_credits),
        updated_at = timezone('utc', now())
    from (
        select user_id, sum(hold_credits) as total_credits
        from redundant_credit_holds
        group by user_id
    ) refunds
    where w.user_id = refunds.user_id;

    update public.morpheuswire_credit_holds h
    set
        status = 'released',
        settled_at = timezone('utc', now()),
        settled_credits = 0,
        actual_cost_usd = 0
    from redundant_credit_holds redundant
    where h.id = redundant.id and h.status = 'held';
end;
$$;

create unique index if not exists morpheuswire_credit_holds_one_held_per_job
    on public.morpheuswire_credit_holds (pipeline_job_id)
    where status = 'held';

create index if not exists ix_credit_holds_user_status
    on public.morpheuswire_credit_holds (user_id, status);

-- Reserve, reuse, or increase a hold with its wallet and ledger mutation in a
-- single transaction. The advisory lock covers the no-row-yet race; the
-- partial unique index is a second invariant at the storage boundary.
create or replace function public.economy_reserve_credit_hold(
    p_user_id uuid,
    p_pipeline_job_id text,
    p_hold_credits numeric,
    p_estimated_cost_usd numeric,
    p_tier_id text,
    p_api_markup_rate numeric,
    p_description text default null
) returns jsonb
language plpgsql
as $$
declare
    v_hold public.morpheuswire_credit_holds;
    v_wallet public.morpheuswire_credit_wallets;
    v_delta numeric;
    v_transaction_id uuid;
begin
    if p_user_id is null then
        raise exception 'invalid_user: user id is required';
    end if;
    if coalesce(trim(p_pipeline_job_id), '') = '' then
        raise exception 'invalid_job: pipeline job id is required';
    end if;
    if p_hold_credits is null or p_hold_credits <= 0 then
        raise exception 'invalid_amount: hold credits must be positive';
    end if;
    if coalesce(trim(p_tier_id), '') = '' or p_api_markup_rate is null then
        raise exception 'invalid_pricing: tier and markup rate are required';
    end if;

    perform pg_advisory_xact_lock(hashtextextended(p_pipeline_job_id, 0));

    select * into v_hold
    from public.morpheuswire_credit_holds
    where pipeline_job_id = p_pipeline_job_id and status = 'held'
    for update;

    if found and v_hold.user_id <> p_user_id then
        raise exception 'hold_owner_mismatch: job=%', p_pipeline_job_id;
    end if;

    select * into v_wallet
    from public.morpheuswire_credit_wallets
    where user_id = p_user_id
    for update;
    if not found then
        raise exception 'wallet_not_found: %', p_user_id;
    end if;

    if v_hold.id is not null and v_hold.hold_credits >= p_hold_credits then
        return jsonb_build_object(
            'allowed', true,
            'reason', 'hold_reused',
            'hold_id', v_hold.id,
            'hold_credits', v_hold.hold_credits,
            'balance_credits', v_wallet.balance_credits
        );
    end if;

    v_delta := p_hold_credits - coalesce(v_hold.hold_credits, 0);
    if v_wallet.balance_credits < v_delta then
        return jsonb_build_object(
            'allowed', false,
            'reason', 'insufficient_credits',
            'hold_id', v_hold.id,
            'hold_credits', coalesce(v_hold.hold_credits, 0),
            'balance_credits', v_wallet.balance_credits,
            'required_additional_credits', v_delta
        );
    end if;

    update public.morpheuswire_credit_wallets
    set
        balance_credits = balance_credits - v_delta,
        lifetime_spent = lifetime_spent + v_delta,
        updated_at = timezone('utc', now())
    where user_id = p_user_id;

    if v_hold.id is null then
        insert into public.morpheuswire_credit_holds (
            user_id,
            pipeline_job_id,
            hold_credits,
            estimated_cost_usd,
            tier_id,
            api_markup_rate,
            status
        ) values (
            p_user_id,
            p_pipeline_job_id,
            p_hold_credits,
            p_estimated_cost_usd,
            p_tier_id,
            p_api_markup_rate,
            'held'
        ) returning * into v_hold;
    else
        update public.morpheuswire_credit_holds
        set
            hold_credits = p_hold_credits,
            estimated_cost_usd = p_estimated_cost_usd,
            tier_id = p_tier_id,
            api_markup_rate = p_api_markup_rate
        where id = v_hold.id
        returning * into v_hold;
    end if;

    insert into public.morpheuswire_credit_transactions (
        user_id,
        kind,
        credits,
        balance_after,
        reference_id,
        reference_kind,
        tier_id,
        api_markup_rate,
        description,
        metadata
    ) values (
        p_user_id,
        'job_hold',
        -v_delta,
        v_wallet.balance_credits - v_delta,
        p_pipeline_job_id,
        'pipeline_job',
        p_tier_id,
        p_api_markup_rate,
        p_description,
        jsonb_build_object(
            'hold_id', v_hold.id,
            'reservation', case when v_delta = p_hold_credits then 'placed' else 'increased' end
        )
    ) returning id into v_transaction_id;

    return jsonb_build_object(
        'allowed', true,
        'reason', case when v_delta = p_hold_credits then 'hold_placed' else 'hold_increased' end,
        'hold_id', v_hold.id,
        'hold_credits', v_hold.hold_credits,
        'balance_credits', v_wallet.balance_credits - v_delta,
        'transaction_id', v_transaction_id
    );
end;
$$;

revoke execute on function public.economy_reserve_credit_hold(
    uuid, text, numeric, numeric, text, numeric, text
) from public, anon, authenticated;
grant execute on function public.economy_reserve_credit_hold(
    uuid, text, numeric, numeric, text, numeric, text
) to service_role;

-- Billing needs settled usage, not the wallet's provisional hold debits.
create or replace function public.economy_wallet_spend_summary(
    p_user_id uuid
) returns jsonb
language sql
stable
as $$
    select jsonb_build_object(
        'held_credits', coalesce(sum(hold_credits) filter (where status = 'held'), 0),
        'settled_spent_credits', coalesce(sum(settled_credits) filter (where status = 'settled'), 0)
    )
    from public.morpheuswire_credit_holds
    where user_id = p_user_id;
$$;

revoke execute on function public.economy_wallet_spend_summary(uuid)
    from public, anon, authenticated;
grant execute on function public.economy_wallet_spend_summary(uuid)
    to service_role;

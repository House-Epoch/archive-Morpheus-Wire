create or replace function public.economy_apply_incremental_charge(
    p_user_id uuid,
    p_usage_job_id text,
    p_project_id text,
    p_total_credits_now numeric,
    p_description text default null,
    p_metadata jsonb default '{}'::jsonb,
    p_tier_id text default null,
    p_markup_rate numeric default null
) returns jsonb
language plpgsql
security definer
set search_path = public
as $$
declare
    v_wallet public.morpheuswire_credit_wallets;
    v_txn public.morpheuswire_credit_transactions;
    v_floor numeric := public.morpheuswire_overdraft_floor();
    v_total numeric := greatest(0, ceil(coalesce(p_total_credits_now, 0) - 1e-9));
    v_already numeric := 0;
    v_delta numeric := 0;
    v_after numeric;
    v_job_id text := nullif(trim(coalesce(p_usage_job_id, '')), '');
    v_project text := nullif(trim(coalesce(p_project_id, '')), '');
    v_meta jsonb := coalesce(p_metadata, '{}'::jsonb);
begin
    if v_job_id is null then
        raise exception 'invalid_usage_job: usage_job_id is required';
    end if;

    select * into v_wallet
      from public.morpheuswire_credit_wallets
     where user_id = p_user_id
     for update;

    if not found then
        raise exception 'wallet_not_found: %', p_user_id;
    end if;

    select coalesce(sum(-credits), 0)
      into v_already
      from public.morpheuswire_credit_transactions
     where user_id = p_user_id
       and kind = 'job_settle'
       and credits < 0
       and (
           reference_id = v_job_id
           or coalesce(metadata ->> 'usage_job_id', '') = v_job_id
       );

    v_delta := greatest(0, v_total - v_already);
    if v_delta = 0 then
        return jsonb_build_object(
            'transitioned', false,
            'reason', 'no_delta',
            'charged_credits', 0,
            'already_charged', v_already,
            'total_credits', v_total,
            'balance_after', v_wallet.balance_credits
        );
    end if;

    v_after := v_wallet.balance_credits - v_delta;
    if v_after < v_floor then
        raise exception 'insufficient_credits: balance=%, required=%, floor=%',
            v_wallet.balance_credits, v_delta, v_floor;
    end if;

    update public.morpheuswire_credit_wallets
       set balance_credits = v_after,
           lifetime_spent = lifetime_spent + v_delta,
           updated_at = now()
     where user_id = p_user_id;

    if v_project is not null then
        v_meta := v_meta || jsonb_build_object('project_id', v_project);
    end if;
    v_meta := v_meta || jsonb_build_object(
        'usage_job_id', v_job_id,
        'billing_mode', 'incremental'
    );

    insert into public.morpheuswire_credit_transactions
        (user_id, kind, credits, balance_after, reference_id, reference_kind,
         tier_id, api_markup_rate, description, metadata)
    values
        (p_user_id, 'job_settle', -v_delta, v_after,
         v_job_id, 'usage_job',
         p_tier_id, p_markup_rate, p_description, v_meta)
    returning * into v_txn;

    return jsonb_build_object(
        'transitioned', true,
        'reason', 'charged',
        'charged_credits', v_delta,
        'already_charged', v_already,
        'total_credits', v_total,
        'balance_after', v_after,
        'transaction_id', v_txn.id
    );
end;
$$;

revoke all on function public.economy_apply_incremental_charge(
    uuid, text, text, numeric, text, jsonb, text, numeric
) from public, anon, authenticated;
grant execute on function public.economy_apply_incremental_charge(
    uuid, text, text, numeric, text, jsonb, text, numeric
) to service_role;

create or replace function public.economy_usage_job_settled_credits(
    p_user_id uuid,
    p_usage_job_ids text[]
) returns jsonb
language sql
stable
security definer
set search_path = public
as $$
    select coalesce(
        jsonb_object_agg(job_id, credits),
        '{}'::jsonb
    )
    from (
        select
            coalesce(
                nullif(metadata ->> 'usage_job_id', ''),
                reference_id
            ) as job_id,
            coalesce(sum(-credits), 0) as credits
        from public.morpheuswire_credit_transactions
        where user_id = p_user_id
          and kind = 'job_settle'
          and credits < 0
          and (
              reference_id = any(p_usage_job_ids)
              or coalesce(metadata ->> 'usage_job_id', '') = any(p_usage_job_ids)
          )
        group by 1
    ) charged
    where job_id = any(p_usage_job_ids);
$$;

revoke all on function public.economy_usage_job_settled_credits(uuid, text[])
    from public, anon, authenticated;
grant execute on function public.economy_usage_job_settled_credits(uuid, text[])
    to service_role;;

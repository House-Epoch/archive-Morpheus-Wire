-- Fulfill one paid checkout and its wallet/subscription effects in a single
-- database transaction. The order row lock serializes webhook and polling
-- callers; the partial unique index is a second ledger-level idempotency fence.

create unique index if not exists ux_credit_txn_payment_order
    on public.morpheuswire_credit_transactions(reference_id)
    where reference_kind = 'payment_order' and reference_id is not null;

create or replace function public.economy_fulfill_payment_order(
    p_order_id uuid,
    p_subscription_period_end timestamptz default null
) returns jsonb
language plpgsql
as $$
declare
    v_order public.morpheuswire_payment_orders;
    v_txn public.morpheuswire_credit_transactions;
    v_subscription public.morpheuswire_user_subscriptions;
    v_tier public.morpheuswire_subscription_tiers;
    v_tier_id text;
    v_description text;
begin
    select * into v_order
    from public.morpheuswire_payment_orders
    where id = p_order_id
    for update;

    if not found then
        raise exception 'payment_order_not_found: %', p_order_id;
    end if;

    if v_order.status = 'succeeded' then
        return jsonb_build_object('fulfilled', false, 'order', to_jsonb(v_order));
    end if;

    if v_order.status in ('failed', 'cancelled') then
        raise exception 'payment_order_terminal: % status=%', p_order_id, v_order.status;
    end if;

    if v_order.credits <= 0 then
        raise exception 'payment_order_invalid_credits: % credits=%', p_order_id, v_order.credits;
    end if;

    if v_order.order_type = 'pack' then
        v_tier_id := coalesce(nullif(v_order.metadata ->> 'pricing_tier_id', ''), 'payg');
        v_description := coalesce(
            nullif(v_order.metadata ->> 'description', ''),
            'Credit pack purchase'
        );

        select * into v_txn
        from public.economy_credit_credits(
            v_order.user_id,
            v_order.credits,
            'pack_purchase',
            v_order.id::text,
            'payment_order',
            v_tier_id,
            v_description,
            jsonb_build_object(
                'pricing_tier_id', v_tier_id,
                'base_credits', v_order.metadata -> 'base_credits',
                'awarded_credits', v_order.credits,
                'subscriber_discount_pct', v_order.metadata -> 'subscriber_discount_pct'
            )
        );
    elsif v_order.order_type = 'subscription' then
        select * into v_tier
        from public.morpheuswire_subscription_tiers
        where id = v_order.target_id and active = true;

        if not found then
            raise exception 'subscription_tier_not_found: %', v_order.target_id;
        end if;

        insert into public.morpheuswire_user_subscriptions (
            user_id,
            tier_id,
            status,
            current_period_start,
            current_period_end,
            stripe_subscription_id,
            stripe_customer_id,
            metadata
        ) values (
            v_order.user_id,
            v_order.target_id,
            'active',
            now(),
            coalesce(p_subscription_period_end, now() + interval '30 days'),
            v_order.provider_payment_id,
            v_order.provider_customer_id,
            jsonb_build_object('payment_order_id', v_order.id)
        )
        returning * into v_subscription;

        select * into v_txn
        from public.economy_credit_credits(
            v_order.user_id,
            v_order.credits,
            'subscription_grant',
            v_order.id::text,
            'payment_order',
            v_order.target_id,
            format('Monthly credit grant for %s', v_tier.name),
            jsonb_build_object('subscription_id', v_subscription.id)
        );
    else
        raise exception 'payment_order_unknown_type: %', v_order.order_type;
    end if;

    update public.morpheuswire_payment_orders
    set status = 'succeeded',
        credits_granted = v_order.credits,
        fulfillment_txn_id = v_txn.id::text,
        failure_reason = null,
        completed_at = now(),
        updated_at = now()
    where id = v_order.id
    returning * into v_order;

    return jsonb_build_object('fulfilled', true, 'order', to_jsonb(v_order));
end;
$$;

revoke all on function public.economy_fulfill_payment_order(uuid, timestamptz)
    from public, anon, authenticated;
grant execute on function public.economy_fulfill_payment_order(uuid, timestamptz)
    to service_role;

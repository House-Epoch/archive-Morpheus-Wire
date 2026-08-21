-- Per-provider-call media billing.
--
-- Gates authorize one authored revision, but wallet movement happens at the
-- provider-call boundary. One semantic item can be attempted repeatedly after
-- platform failures while settling at most once for the authorized run.

begin;

create table if not exists public.morpheuswire_media_execution_authorizations (
    id uuid primary key default gen_random_uuid(),
    project_id text not null,
    stage text not null check (
        stage in ('references', 'frames', 'pages', 'clips', 'restyle')
    ),
    authoring_revision text not null default '',
    actor_id uuid not null references auth.users(id) on delete restrict,
    estimated_max_usd numeric(12, 6) not null default 0
        check (estimated_max_usd >= 0),
    defer_authoring_binding boolean not null default false,
    idempotency_key text not null check (
        length(btrim(idempotency_key)) between 1 and 240
        and idempotency_key = btrim(idempotency_key)
    ),
    status text not null default 'authorized'
        check (status in ('authorized', 'consumed', 'revoked')),
    metadata jsonb not null default '{}'::jsonb,
    authorized_at timestamptz not null default timezone('utc', now()),
    updated_at timestamptz not null default timezone('utc', now()),
    unique (project_id, stage, idempotency_key)
);

create index if not exists idx_mw_media_execution_auth_revision
    on public.morpheuswire_media_execution_authorizations
    (project_id, stage, authoring_revision, authorized_at desc)
    where status = 'authorized';

create table if not exists public.morpheuswire_media_item_charges (
    id uuid primary key default gen_random_uuid(),
    authorization_id uuid not null
        references public.morpheuswire_media_execution_authorizations(id)
        on delete restrict,
    user_id uuid not null references auth.users(id) on delete restrict,
    project_id text not null,
    pipeline_job_id text not null,
    stage text not null check (
        stage in ('references', 'frames', 'pages', 'clips', 'restyle')
    ),
    item_id text not null,
    input_hash text not null check (input_hash ~ '^[a-f0-9]{64}$'),
    status text not null default 'pending'
        check (status in ('pending', 'reserved', 'settled', 'cancelled')),
    provider text not null default '',
    model text not null default '',
    max_cost_usd numeric(12, 6) not null default 0 check (max_cost_usd >= 0),
    actual_cost_usd numeric(12, 6),
    reserved_credits numeric(12, 4) not null default 0
        check (reserved_credits >= 0),
    settled_credits numeric(12, 4) not null default 0
        check (settled_credits >= 0),
    tier_id text,
    api_markup_rate numeric(5, 4),
    usage_job_id uuid references public.morpheuswire_usage_jobs(id)
        on delete set null,
    provider_request_id text,
    artifact_content_hash text,
    lease_token uuid,
    attempt_count integer not null default 0 check (attempt_count >= 0),
    last_failure text,
    metadata jsonb not null default '{}'::jsonb,
    reserved_at timestamptz,
    settled_at timestamptz,
    created_at timestamptz not null default timezone('utc', now()),
    updated_at timestamptz not null default timezone('utc', now()),
    unique (authorization_id, stage, item_id, input_hash)
);

create index if not exists idx_mw_media_item_charges_job
    on public.morpheuswire_media_item_charges
    (pipeline_job_id, stage, created_at);

create index if not exists idx_mw_media_item_charges_open
    on public.morpheuswire_media_item_charges
    (project_id, stage, status, updated_at)
    where status in ('pending', 'reserved');

alter table public.morpheuswire_token_usage
    add column if not exists billing_item_id uuid
        references public.morpheuswire_media_item_charges(id)
        on delete set null;

create index if not exists idx_mw_token_usage_billing_item
    on public.morpheuswire_token_usage(billing_item_id)
    where billing_item_id is not null;

alter table public.morpheuswire_media_execution_authorizations
    enable row level security;
alter table public.morpheuswire_media_item_charges
    enable row level security;

drop policy if exists mw_media_execution_auth_service_role_all
    on public.morpheuswire_media_execution_authorizations;
create policy mw_media_execution_auth_service_role_all
    on public.morpheuswire_media_execution_authorizations
    for all to service_role using (true) with check (true);

drop policy if exists mw_media_item_charges_service_role_all
    on public.morpheuswire_media_item_charges;
create policy mw_media_item_charges_service_role_all
    on public.morpheuswire_media_item_charges
    for all to service_role using (true) with check (true);

revoke all on public.morpheuswire_media_execution_authorizations
    from anon, authenticated;
revoke all on public.morpheuswire_media_item_charges
    from anon, authenticated;
grant select, insert, update on public.morpheuswire_media_execution_authorizations
    to service_role;
grant select, insert, update on public.morpheuswire_media_item_charges
    to service_role;

create or replace function public.economy_reserve_media_item(
    p_authorization_id uuid,
    p_user_id uuid,
    p_pipeline_job_id text,
    p_stage text,
    p_item_id text,
    p_input_hash text,
    p_provider text,
    p_model text,
    p_max_cost_usd numeric,
    p_reserved_credits numeric,
    p_tier_id text,
    p_api_markup_rate numeric,
    p_usage_job_id uuid default null,
    p_metadata jsonb default '{}'::jsonb
) returns jsonb
language plpgsql
security definer
set search_path = public
as $$
declare
    v_auth public.morpheuswire_media_execution_authorizations;
    v_item public.morpheuswire_media_item_charges;
    v_wallet public.morpheuswire_credit_wallets;
    v_txn public.morpheuswire_credit_transactions;
    v_credits numeric := greatest(0, ceil(coalesce(p_reserved_credits, 0)));
    v_after numeric;
    v_floor numeric := public.morpheuswire_overdraft_floor();
    v_lease uuid := gen_random_uuid();
    v_revision text := btrim(coalesce(p_metadata->>'authoring_revision', ''));
begin
    select * into v_auth
      from public.morpheuswire_media_execution_authorizations
     where id = p_authorization_id
     for update;

    if not found or v_auth.status <> 'authorized' then
        return jsonb_build_object(
            'transitioned', false,
            'reason', 'authorization_unavailable'
        );
    end if;
    if v_auth.actor_id <> p_user_id
       or v_auth.project_id <> split_part(p_pipeline_job_id, ':', 1)
       or v_auth.stage <> p_stage then
        return jsonb_build_object(
            'transitioned', false,
            'reason', 'authorization_scope_mismatch'
        );
    end if;
    if v_auth.defer_authoring_binding then
        if v_revision = '' then
            return jsonb_build_object(
                'transitioned', false,
                'reason', 'authoring_revision_missing'
            );
        end if;
        update public.morpheuswire_media_execution_authorizations
           set authoring_revision = v_revision,
               defer_authoring_binding = false,
               updated_at = now()
         where id = v_auth.id;
        v_auth.authoring_revision := v_revision;
        v_auth.defer_authoring_binding := false;
    elsif v_auth.authoring_revision <> v_revision then
        return jsonb_build_object(
            'transitioned', false,
            'reason', 'authoring_revision_mismatch',
            'authorized_revision', v_auth.authoring_revision,
            'current_revision', v_revision
        );
    end if;

    insert into public.morpheuswire_media_item_charges (
        authorization_id, user_id, project_id, pipeline_job_id, stage,
        item_id, input_hash, provider, model, max_cost_usd, tier_id,
        api_markup_rate, usage_job_id, metadata
    ) values (
        p_authorization_id, p_user_id, v_auth.project_id, p_pipeline_job_id,
        p_stage, p_item_id, p_input_hash, coalesce(p_provider, ''),
        coalesce(p_model, ''), greatest(0, coalesce(p_max_cost_usd, 0)),
        p_tier_id, p_api_markup_rate, p_usage_job_id,
        coalesce(p_metadata, '{}'::jsonb)
    )
    on conflict (authorization_id, stage, item_id, input_hash) do nothing;

    select * into v_item
      from public.morpheuswire_media_item_charges
     where authorization_id = p_authorization_id
       and stage = p_stage
       and item_id = p_item_id
       and input_hash = p_input_hash
     for update;

    if v_item.status = 'settled' then
        return jsonb_build_object(
            'transitioned', false,
            'reason', 'already_settled',
            'status', v_item.status,
            'item_charge_id', v_item.id,
            'settled_credits', v_item.settled_credits
        );
    end if;
    if v_item.status = 'reserved' then
        return jsonb_build_object(
            'transitioned', false,
            'reason', 'already_reserved',
            'status', v_item.status,
            'item_charge_id', v_item.id,
            'lease_token', v_item.lease_token,
            'reserved_at', v_item.reserved_at,
            'reserved_credits', v_item.reserved_credits,
            'metadata', v_item.metadata
        );
    end if;
    if v_item.status = 'cancelled' then
        return jsonb_build_object(
            'transitioned', false,
            'reason', 'item_cancelled',
            'status', v_item.status,
            'item_charge_id', v_item.id
        );
    end if;

    select * into v_wallet
      from public.morpheuswire_credit_wallets
     where user_id = p_user_id
     for update;
    if not found then
        return jsonb_build_object(
            'transitioned', false,
            'reason', 'wallet_not_found'
        );
    end if;

    v_after := v_wallet.balance_credits - v_credits;
    if v_after < v_floor then
        return jsonb_build_object(
            'transitioned', false,
            'reason', 'insufficient_credits',
            'balance_credits', v_wallet.balance_credits,
            'required_credits', v_credits,
            'shortfall_credits',
                greatest(0, v_credits - (v_wallet.balance_credits - v_floor)),
            'item_charge_id', v_item.id
        );
    end if;

    if v_credits > 0 then
        update public.morpheuswire_credit_wallets
           set balance_credits = v_after,
               lifetime_spent = lifetime_spent + v_credits,
               updated_at = now()
         where user_id = p_user_id;

        insert into public.morpheuswire_credit_transactions (
            user_id, kind, credits, balance_after, reference_id,
            reference_kind, tier_id, api_markup_rate, description, metadata
        ) values (
            p_user_id, 'job_hold', -v_credits, v_after, v_item.id::text,
            'media_item', p_tier_id, p_api_markup_rate,
            'Reserve for one media generation item',
            coalesce(p_metadata, '{}'::jsonb) || jsonb_build_object(
                'billing_mode', 'per_item',
                'authorization_id', p_authorization_id,
                'pipeline_job_id', p_pipeline_job_id,
                'stage', p_stage,
                'item_id', p_item_id,
                'input_hash', p_input_hash
            )
        ) returning * into v_txn;
    end if;

    update public.morpheuswire_media_item_charges
       set status = 'reserved',
           pipeline_job_id = p_pipeline_job_id,
           provider = coalesce(p_provider, ''),
           model = coalesce(p_model, ''),
           max_cost_usd = greatest(0, coalesce(p_max_cost_usd, 0)),
           reserved_credits = v_credits,
           settled_credits = 0,
           tier_id = p_tier_id,
           api_markup_rate = p_api_markup_rate,
           usage_job_id = coalesce(p_usage_job_id, usage_job_id),
           lease_token = v_lease,
           attempt_count = attempt_count + 1,
           last_failure = null,
           metadata = metadata || coalesce(p_metadata, '{}'::jsonb),
           reserved_at = now(),
           settled_at = null,
           updated_at = now()
     where id = v_item.id;

    return jsonb_build_object(
        'transitioned', true,
        'reason', 'reserved',
        'status', 'reserved',
        'item_charge_id', v_item.id,
        'lease_token', v_lease,
        'reserved_credits', v_credits,
        'balance_after', v_after,
        'transaction_id', v_txn.id
    );
end;
$$;

create or replace function public.economy_settle_media_item(
    p_item_charge_id uuid,
    p_lease_token uuid,
    p_actual_cost_usd numeric,
    p_settled_credits numeric,
    p_provider_request_id text default null,
    p_artifact_content_hash text default null,
    p_metadata jsonb default '{}'::jsonb
) returns jsonb
language plpgsql
security definer
set search_path = public
as $$
declare
    v_item public.morpheuswire_media_item_charges;
    v_wallet public.morpheuswire_credit_wallets;
    v_txn public.morpheuswire_credit_transactions;
    v_credits numeric := greatest(0, ceil(coalesce(p_settled_credits, 0)));
    v_refund numeric;
    v_after numeric;
begin
    select * into v_item
      from public.morpheuswire_media_item_charges
     where id = p_item_charge_id
     for update;

    if not found then
        return jsonb_build_object('transitioned', false, 'reason', 'item_not_found');
    end if;
    if v_item.status = 'settled' then
        return jsonb_build_object(
            'transitioned', false,
            'reason', 'already_settled',
            'status', v_item.status,
            'charged_credits', v_item.settled_credits
        );
    end if;
    if v_item.status <> 'reserved' or v_item.lease_token <> p_lease_token then
        return jsonb_build_object(
            'transitioned', false,
            'reason', 'lease_mismatch',
            'status', v_item.status
        );
    end if;
    if v_credits > v_item.reserved_credits then
        return jsonb_build_object(
            'transitioned', false,
            'reason', 'cost_exceeds_reservation',
            'reserved_credits', v_item.reserved_credits,
            'required_credits', v_credits
        );
    end if;

    v_refund := v_item.reserved_credits - v_credits;
    if v_refund > 0 then
        select * into v_wallet
          from public.morpheuswire_credit_wallets
         where user_id = v_item.user_id
         for update;
        if not found then
            return jsonb_build_object(
                'transitioned', false,
                'reason', 'wallet_not_found'
            );
        end if;
        v_after := v_wallet.balance_credits + v_refund;
        update public.morpheuswire_credit_wallets
           set balance_credits = v_after,
               lifetime_spent = greatest(0, lifetime_spent - v_refund),
               updated_at = now()
         where user_id = v_item.user_id;
        insert into public.morpheuswire_credit_transactions (
            user_id, kind, credits, balance_after, reference_id,
            reference_kind, tier_id, api_markup_rate, description, metadata
        ) values (
            v_item.user_id, 'hold_release', v_refund, v_after,
            v_item.id::text, 'media_item', v_item.tier_id,
            v_item.api_markup_rate,
            'Refund unused media item reservation',
            coalesce(p_metadata, '{}'::jsonb) || jsonb_build_object(
                'billing_mode', 'per_item',
                'pipeline_job_id', v_item.pipeline_job_id,
                'stage', v_item.stage,
                'item_id', v_item.item_id
            )
        ) returning * into v_txn;
    end if;

    update public.morpheuswire_media_item_charges
       set status = 'settled',
           actual_cost_usd = greatest(0, coalesce(p_actual_cost_usd, 0)),
           settled_credits = v_credits,
           provider_request_id = nullif(btrim(coalesce(p_provider_request_id, '')), ''),
           artifact_content_hash = nullif(
               btrim(coalesce(p_artifact_content_hash, '')), ''
           ),
           metadata = metadata || coalesce(p_metadata, '{}'::jsonb),
           lease_token = null,
           settled_at = now(),
           updated_at = now()
     where id = v_item.id;

    return jsonb_build_object(
        'transitioned', true,
        'reason', 'settled',
        'status', 'settled',
        'charged_credits', v_credits,
        'refunded_credits', v_refund,
        'transaction_id', v_txn.id
    );
end;
$$;

create or replace function public.economy_release_media_item(
    p_item_charge_id uuid,
    p_lease_token uuid,
    p_reason text default null,
    p_metadata jsonb default '{}'::jsonb
) returns jsonb
language plpgsql
security definer
set search_path = public
as $$
declare
    v_item public.morpheuswire_media_item_charges;
    v_wallet public.morpheuswire_credit_wallets;
    v_txn public.morpheuswire_credit_transactions;
    v_after numeric;
begin
    select * into v_item
      from public.morpheuswire_media_item_charges
     where id = p_item_charge_id
     for update;

    if not found then
        return jsonb_build_object('transitioned', false, 'reason', 'item_not_found');
    end if;
    if v_item.status <> 'reserved' then
        return jsonb_build_object(
            'transitioned', false,
            'reason', 'already_transitioned',
            'status', v_item.status
        );
    end if;
    if v_item.lease_token <> p_lease_token then
        return jsonb_build_object(
            'transitioned', false,
            'reason', 'lease_mismatch',
            'status', v_item.status
        );
    end if;

    if v_item.reserved_credits > 0 then
        select * into v_wallet
          from public.morpheuswire_credit_wallets
         where user_id = v_item.user_id
         for update;
        if not found then
            return jsonb_build_object(
                'transitioned', false,
                'reason', 'wallet_not_found'
            );
        end if;
        v_after := v_wallet.balance_credits + v_item.reserved_credits;
        update public.morpheuswire_credit_wallets
           set balance_credits = v_after,
               lifetime_spent = greatest(
                   0, lifetime_spent - v_item.reserved_credits
               ),
               updated_at = now()
         where user_id = v_item.user_id;
        insert into public.morpheuswire_credit_transactions (
            user_id, kind, credits, balance_after, reference_id,
            reference_kind, tier_id, api_markup_rate, description, metadata
        ) values (
            v_item.user_id, 'hold_release', v_item.reserved_credits,
            v_after, v_item.id::text, 'media_item', v_item.tier_id,
            v_item.api_markup_rate,
            'Release failed media item reservation',
            coalesce(p_metadata, '{}'::jsonb) || jsonb_build_object(
                'billing_mode', 'per_item',
                'pipeline_job_id', v_item.pipeline_job_id,
                'stage', v_item.stage,
                'item_id', v_item.item_id,
                'reason', coalesce(p_reason, 'provider_failed')
            )
        ) returning * into v_txn;
    end if;

    update public.morpheuswire_media_item_charges
       set status = 'pending',
           reserved_credits = 0,
           settled_credits = 0,
           lease_token = null,
           last_failure = nullif(btrim(coalesce(p_reason, '')), ''),
           metadata = metadata || coalesce(p_metadata, '{}'::jsonb),
           reserved_at = null,
           updated_at = now()
     where id = v_item.id;

    return jsonb_build_object(
        'transitioned', true,
        'reason', 'released',
        'status', 'pending',
        'refunded_credits', v_item.reserved_credits,
        'transaction_id', v_txn.id
    );
end;
$$;

revoke all on function public.economy_reserve_media_item(
    uuid, uuid, text, text, text, text, text, text, numeric, numeric,
    text, numeric, uuid, jsonb
) from public;
grant execute on function public.economy_reserve_media_item(
    uuid, uuid, text, text, text, text, text, text, numeric, numeric,
    text, numeric, uuid, jsonb
) to service_role;

revoke all on function public.economy_settle_media_item(
    uuid, uuid, numeric, numeric, text, text, jsonb
) from public;
grant execute on function public.economy_settle_media_item(
    uuid, uuid, numeric, numeric, text, text, jsonb
) to service_role;

revoke all on function public.economy_release_media_item(
    uuid, uuid, text, jsonb
) from public;
grant execute on function public.economy_release_media_item(
    uuid, uuid, text, jsonb
) to service_role;

commit;

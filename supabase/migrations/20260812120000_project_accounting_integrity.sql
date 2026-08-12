-- Project-accounting integrity.
--
-- The wallet ledger is the source of truth for what a project has consumed.
-- Usage jobs and provider-call rows explain a charge, but retries and paging
-- make them unsafe as the total shown to a user. Stamp every project-related
-- ledger row with a deterministic project_id and aggregate the immutable
-- transactions in Postgres without a browser/API page limit.

begin;

alter table public.morpheuswire_credit_transactions
    add column if not exists project_id text
    generated always as (
        case
            when nullif(metadata ->> 'project_id', '') is not null
                then metadata ->> 'project_id'
            when reference_kind = 'pipeline_job'
                 and position(':' in coalesce(reference_id, '')) > 1
                then split_part(reference_id, ':', 1)
            when reference_kind = 'project'
                then nullif(reference_id, '')
            else null
        end
    ) stored;

create index if not exists ix_credit_txn_user_project
    on public.morpheuswire_credit_transactions(user_id, project_id, created_at desc)
    where project_id is not null;

comment on column public.morpheuswire_credit_transactions.project_id is
    'Generated project attribution for the immutable wallet ledger. Derived '
    'from metadata.project_id or the canonical project/pipeline reference.';

create or replace function public.morpheuswire_project_credit_spend(
    p_user_id uuid,
    p_project_id text
) returns jsonb
language sql
stable
security definer
set search_path = public
as $$
    with project_ledger as (
        select credits
        from public.morpheuswire_credit_transactions
        where user_id = p_user_id
          and project_id = nullif(trim(p_project_id), '')
    )
    select jsonb_build_object(
        'project_id', p_project_id,
        -- Holds are real wallet movements. Their later release is a positive
        -- ledger row, so the net is accurate for running and terminal jobs.
        'net_credits', greatest(0, -coalesce(sum(credits), 0)),
        'debited_credits', coalesce(sum(-credits) filter (where credits < 0), 0),
        'credited_credits', coalesce(sum(credits) filter (where credits > 0), 0),
        'transaction_count', count(*)
    )
    from project_ledger
$$;

revoke all on function public.morpheuswire_project_credit_spend(uuid, text)
    from public, anon, authenticated;
grant execute on function public.morpheuswire_project_credit_spend(uuid, text)
    to service_role;

-- pgcrypto is installed in Supabase's extensions schema. The stage-commit
-- SECURITY DEFINER function pinned search_path to public, so its unqualified
-- digest() call failed both db lint and runtime resolution.
alter function public.morpheuswire_commit_stage(
    uuid, text, uuid, bigint, text, text, text, jsonb, jsonb
) set search_path to public, extensions;

commit;

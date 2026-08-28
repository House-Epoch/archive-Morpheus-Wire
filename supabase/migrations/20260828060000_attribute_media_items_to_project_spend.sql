-- Include per-item media reservations and settlements in project spend.
-- These rows reference the media item directly and carry the canonical
-- project-prefixed job id in metadata.pipeline_job_id.

begin;

drop function if exists public.morpheuswire_project_credit_spend(uuid, text);
drop index if exists public.ix_credit_txn_user_project;

alter table public.morpheuswire_credit_transactions
    drop column if exists project_id;

alter table public.morpheuswire_credit_transactions
    add column project_id text
    generated always as (
        case
            when nullif(metadata ->> 'project_id', '') is not null
                then metadata ->> 'project_id'
            when position(':' in coalesce(metadata ->> 'pipeline_job_id', '')) > 1
                then split_part(metadata ->> 'pipeline_job_id', ':', 1)
            when reference_kind = 'pipeline_job'
                 and position(':' in coalesce(reference_id, '')) > 1
                then split_part(reference_id, ':', 1)
            when reference_kind = 'project'
                then nullif(reference_id, '')
            else null
        end
    ) stored;

create index ix_credit_txn_user_project
    on public.morpheuswire_credit_transactions(user_id, project_id, created_at desc)
    where project_id is not null;

comment on column public.morpheuswire_credit_transactions.project_id is
    'Generated project attribution for wallet rows, including per-item media '
    'transactions whose canonical job id is metadata.pipeline_job_id.';

create function public.morpheuswire_project_credit_spend(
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

commit;

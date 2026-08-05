-- One open credit hold per pipeline job.
--
-- Live audit (2026-07-25): duplicate held rows for the same pipeline_job_id
-- (e.g. 25 identical reference_build holds) after retries/double-submit.
-- Application preflight now reuses an active hold; this index makes a second
-- insert fail closed so the wallet and holds table cannot diverge again.
--
-- Older duplicates: keep the newest held row per job, mark the rest released
-- without a wallet move (those debits already hit the ledger; settling them
-- again would double-refund). Operators can reconcile residual balance
-- separately via admin grant/debit.

with ranked as (
    select
        id,
        row_number() over (
            partition by pipeline_job_id
            order by created_at desc nulls last, id desc
        ) as rn
    from public.morpheuswire_credit_holds
    where status = 'held'
)
update public.morpheuswire_credit_holds h
set
    status = 'released',
    settled_at = timezone('utc', now()),
    settled_credits = 0,
    actual_cost_usd = 0
from ranked r
where h.id = r.id
  and r.rn > 1
  and h.status = 'held';

create unique index if not exists morpheuswire_credit_holds_one_held_per_job
    on public.morpheuswire_credit_holds (pipeline_job_id)
    where status = 'held';

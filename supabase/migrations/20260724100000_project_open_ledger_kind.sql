-- Allow the 'project_open' ledger kind: the flat project-open fee (~$3 = 50
-- credits at the PAYG rate) debited when a project is created
-- (core/economy.charge_project_open_fee). The original kind check predates
-- this fee.

alter table public.morpheuswire_credit_transactions
  drop constraint if exists morpheuswire_credit_transactions_kind_check;

alter table public.morpheuswire_credit_transactions
  add constraint morpheuswire_credit_transactions_kind_check
  check (kind in (
    'subscription_grant',
    'pack_purchase',
    'job_hold',
    'job_settle',
    'hold_release',
    'admin_grant',
    'admin_debit',
    'refund',
    'expiry',
    'trial_grant',
    'project_open'
  ));

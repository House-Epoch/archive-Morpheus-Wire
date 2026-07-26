-- Signup bonus credits.
--
-- Every account gets a wallet with a starting balance the moment it first
-- authenticates. Before this, a wallet row was only created as a side effect
-- of a credit movement, and the only movement that ran automatically was the
-- trial grant in /auth/bootstrap -- gated on `role == "trial"`. Every other
-- role (member, premium, basic, beta_user, admin, super_admin) therefore had
-- no wallet at all: 21 members, 9 of whom had signed in, and exactly 1 wallet
-- in the table. The admin console's Wallets & grants tab reads that table, so
-- 20 members were invisible and ungrantable.
--
-- Two changes here:
--   1. `signup_bonus` joins the ledger's kind vocabulary.
--   2. A partial unique index makes the bonus once-per-user at the database
--      level. The application checks the ledger first, but that check races
--      against concurrent bootstraps (a fresh sign-in easily fires two).
--      economy_credit_credits ADDS to the balance -- it is not idempotent
--      despite the "idempotent via upsert" comment it grew -- so without this
--      index a double bootstrap silently doubles the bonus.

-- A CHECK constraint cannot be extended in place, so the whole vocabulary is
-- restated. The list below is the LIVE constraint plus 'signup_bonus' -- not
-- the one in 20260703000000_economy_schema.sql, which is stale. Copying the
-- original list here dropped 'project_open' (added later) and the ADD failed
-- against existing project_open rows: "check constraint ... is violated by
-- some row". Restate from the deployed constraint, never from the first
-- migration that declared it.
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
        'project_open',
        'signup_bonus'
    ));

-- One signup bonus per user, enforced by the database rather than by whoever
-- remembers to check the ledger first.
create unique index if not exists ux_credit_txn_signup_bonus_once
    on public.morpheuswire_credit_transactions(user_id)
    where kind = 'signup_bonus';

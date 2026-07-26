-- Backfill the signup bonus for accounts that predate it.
--
-- 20260725220000 grants 500 credits on first authenticated bootstrap. Accounts
-- created before that would only receive it on their next sign-in, so anyone
-- not currently active would sit with no wallet row at all and stay invisible
-- in the admin console's Wallets & grants tab.
--
-- This grants through economy_credit_credits rather than inserting rows
-- directly, so the wallet upsert, balance_after, and ledger entry all follow
-- the same path a live grant takes. ux_credit_txn_signup_bonus_once makes it
-- idempotent: a user who already has a bonus raises unique_violation and is
-- skipped, so re-running this is safe and it cannot double-grant against a
-- concurrent bootstrap.
--
-- Scope is auth.users, i.e. real accounts. Invited members who have never
-- signed in have no auth row and are correctly untouched -- there is no
-- account to credit yet, and bootstrap will grant them theirs when they join.

do $$
declare
    v_user   record;
    v_amount numeric := 500;
    v_granted integer := 0;
    v_skipped integer := 0;
begin
    for v_user in select id from auth.users loop
        begin
            perform public.economy_credit_credits(
                v_user.id,
                v_amount,
                'signup_bonus',
                null,
                null,
                null,
                'Welcome bonus (500 credits)',
                '{"source":"backfill_20260725230000"}'::jsonb
            );
            v_granted := v_granted + 1;
        exception
            when unique_violation then
                v_skipped := v_skipped + 1;
        end;
    end loop;

    raise notice 'signup bonus backfill: % granted, % already had one', v_granted, v_skipped;
end $$;

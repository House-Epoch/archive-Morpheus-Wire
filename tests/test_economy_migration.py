from pathlib import Path


MIGRATION = Path("supabase/migrations/20260703000000_economy_schema.sql")
ATOMIC_HOLD_MIGRATION = Path(
    "supabase/migrations/20260805120000_one_held_credit_hold_per_job.sql"
)


def test_trial_tier_replaces_legacy_and_current_check_constraints() -> None:
    sql = MIGRATION.read_text(encoding="utf-8").lower()

    legacy_drop = "drop constraint if exists screenwire_tier_defaults_tier_check"
    current_drop = "drop constraint if exists morpheuswire_tier_defaults_tier_check"
    replacement = "check (tier in ('free', 'trial', 'pro', 'team', 'enterprise'))"

    assert legacy_drop in sql
    assert current_drop in sql
    assert replacement in sql
    assert sql.index(legacy_drop) < sql.index("('trial', 10, 50000")
    assert sql.index(current_drop) < sql.index("('trial', 10, 50000")


def test_hold_migration_refunds_duplicates_before_enforcing_unique_hold() -> None:
    sql = ATOMIC_HOLD_MIGRATION.read_text(encoding="utf-8").lower()

    ledger_insert = sql.index("insert into public.morpheuswire_credit_transactions")
    wallet_refund = sql.index("balance_credits = w.balance_credits + refunds.total_credits")
    release = sql.index("status = 'released'")
    unique_index = sql.index("create unique index if not exists")

    assert ledger_insert < wallet_refund < release < unique_index
    assert "'reconciliation', 'duplicate_held_job'" in sql


def test_hold_reservation_serializes_job_and_mutates_wallet_in_rpc() -> None:
    sql = ATOMIC_HOLD_MIGRATION.read_text(encoding="utf-8").lower()

    assert "create or replace function public.economy_reserve_credit_hold" in sql
    assert "pg_advisory_xact_lock" in sql
    assert "for update" in sql
    assert "'reason', 'hold_reused'" in sql
    assert "morpheuswire_credit_holds_one_held_per_job" in sql
    assert "ix_credit_holds_user_status" in sql

from pathlib import Path


MIGRATION = Path("supabase/migrations/20260703000000_economy_schema.sql")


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

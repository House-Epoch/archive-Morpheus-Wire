from pathlib import Path


MIGRATION = Path("supabase/migrations/20260717123000_staff_private_pipeline_broadcast.sql")


def test_staff_stream_uses_private_broadcast_and_staff_rls_only() -> None:
    sql = MIGRATION.read_text(encoding="utf-8").lower()
    assert "realtime.send" in sql
    assert "'staff:pipeline'" in sql
    assert "true\n  );" in sql
    assert "realtime.topic() = 'staff:pipeline'" in sql
    assert "super_admin" in sql and "admin" in sql and "promoter" in sql
    assert "postgres_changes" not in sql


def test_staff_stream_payload_excludes_raw_rows_and_secrets() -> None:
    sql = MIGRATION.read_text(encoding="utf-8").lower()
    assert "row_to_json" not in sql
    assert "to_jsonb(new)" not in sql
    for forbidden in ("payload', new.payload", "result', new.result", "owner_email", "api_key"):
        assert forbidden not in sql

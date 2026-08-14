from pathlib import Path


MIGRATION = Path(
    "supabase/migrations/20260812170000_storyatom_store_capacity.sql"
)


def test_project_asset_bucket_accepts_large_storyatom_checkpoints() -> None:
    sql = MIGRATION.read_text(encoding="utf-8").lower()

    assert "insert into storage.buckets" in sql
    assert "'project-assets'" in sql
    assert "file_size_limit" in sql
    assert "536870912" in sql
    assert "greatest(" in sql

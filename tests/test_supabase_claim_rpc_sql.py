from pathlib import Path


MIGRATION = (
    Path(__file__).resolve().parents[1]
    / "supabase"
    / "migrations"
    / "20260524020515_claim_rpc_rescue_stale_queued_revision.sql"
)


def test_claim_rpc_rescues_stale_queued_revision_pins() -> None:
    sql = MIGRATION.read_text()

    assert "stale_queued_revision" in sql
    assert "interval '10 minutes'" in sql
    assert "normalized_worker_revision <> 'dev'" in sql
    assert "- 'dispatch_revision'" in sql
    assert "- 'requiredWorkerRevision'" in sql
    assert "queued_revision_rescue_prior_dispatch_revision" in sql
    assert "queued_revision_rescue_worker_revision" in sql


def test_claim_rpc_legacy_overloads_stay_revision_guarded() -> None:
    sql = MIGRATION.read_text()

    assert "claim_screenwire_pipeline_job(target_worker, p_worker_origin, 'dev')" in sql
    assert "claim_screenwire_pipeline_job(target_worker, null, 'dev')" in sql
    assert (
        "coalesce(nullif(left(coalesce(payload->>'dispatch_revision', "
        "payload->>'dispatchRevision', ''), 12), ''), 'dev') = 'dev'"
    ) in sql

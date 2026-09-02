from pathlib import Path


RESCUE_MIGRATION = (
    Path(__file__).resolve().parents[1]
    / "supabase"
    / "migrations"
    / "20260524020515_claim_rpc_rescue_stale_queued_revision.sql"
)
RENAME_MIGRATION = (
    Path(__file__).resolve().parents[1]
    / "supabase"
    / "migrations"
    / "20260527100000_morpheuswire_queue_graph_renames.sql"
)


def test_claim_rpc_rescues_stale_queued_revision_pins() -> None:
    sql = RESCUE_MIGRATION.read_text()

    assert "stale_queued_revision" in sql
    assert "interval '10 minutes'" in sql
    assert "normalized_worker_revision <> 'dev'" in sql
    assert "- 'dispatch_revision'" in sql
    assert "- 'requiredWorkerRevision'" in sql
    assert "queued_revision_rescue_prior_dispatch_revision" in sql
    assert "queued_revision_rescue_worker_revision" in sql


def test_claim_rpc_legacy_overloads_stay_revision_guarded() -> None:
    sql = RENAME_MIGRATION.read_text()

    assert "claim_morpheuswire_pipeline_job(target_worker, p_worker_origin, 'dev')" in sql
    assert "claim_morpheuswire_pipeline_job(target_worker, NULL, 'dev')" in sql
    assert (
        "coalesce(nullif(left(coalesce(payload->>'dispatch_revision', "
        "payload->>'dispatchRevision', ''), 12), ''), 'dev') = 'dev'"
    ) in sql


DEPLOY_GONE_MIGRATION = (
    Path(__file__).resolve().parents[1]
    / "supabase"
    / "migrations"
    / "20260902010000_claim_rpc_rescue_when_dispatching_deploy_is_gone.sql"
)


def test_claim_rpc_rescues_queued_rows_as_soon_as_the_dispatching_deploy_is_gone() -> None:
    """Live 2026-09-02 00:44Z: a row enqueued by the outgoing web pod eighty
    seconds after the new worker came up sat unclaimed for ten minutes."""
    sql = DEPLOY_GONE_MIGRATION.read_text()

    assert "CREATE OR REPLACE FUNCTION public.claim_morpheuswire_pipeline_job(" in sql
    assert "stale_queued_revision" in sql
    # both the CASE label and the WHERE branch carry the same relaxed condition
    assert sql.count("FROM public.worker_health_signals live_worker") == 2
    assert "live_worker.service_name = 'worker'" in sql
    assert "interval '3 minutes'" in sql
    # the old window stays as the fallback when the health table is silent
    assert "interval '10 minutes'" in sql
    # nothing else moved: the fence, the sibling guard and the rescue audit stay
    assert "morpheuswire_project_execution_fences" in sql
    assert "queued_revision_rescue_prior_dispatch_revision" in sql
    assert "SET search_path = public, pg_temp" in sql

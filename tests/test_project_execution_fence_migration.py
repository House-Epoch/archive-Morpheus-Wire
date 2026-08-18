from __future__ import annotations

from pathlib import Path


MIGRATION = (
    Path(__file__).resolve().parents[1]
    / "supabase"
    / "migrations"
    / "20260817123000_storyatom_project_execution_fence.sql"
)


def _sql() -> str:
    return MIGRATION.read_text(encoding="utf-8")


def _function(sql: str, name: str, next_name: str | None = None) -> str:
    start = sql.index(f"CREATE OR REPLACE FUNCTION public.{name}")
    if next_name is None:
        return sql[start:]
    end = sql.index(f"CREATE OR REPLACE FUNCTION public.{next_name}", start)
    return sql[start:end]


def test_migration_has_no_duplicate_fence_merge_artifacts() -> None:
    sql = _sql()
    acquire = _function(
        sql,
        "acquire_morpheuswire_project_prelaunch_fence",
        "release_morpheuswire_project_prelaunch_fence",
    )
    stale = _function(
        sql,
        "recover_morpheuswire_stale_pipeline_claim",
        "claim_morpheuswire_pipeline_job",
    )
    heartbeat = _function(
        sql,
        "heartbeat_morpheuswire_pipeline_job",
        "transition_morpheuswire_pipeline_job",
    )

    assert acquire.count("token uuid := gen_random_uuid();") == 1
    assert stale.count("AND job_key = p_job_key") == 1
    assert heartbeat.count("AND owner_job_key = p_job_key") == 1
    assert sql.count("AS $$") == sql.count("$$;")


def test_claim_and_every_owned_write_fail_closed_after_lease_expiry() -> None:
    sql = _sql()
    guard = _function(
        sql,
        "guard_morpheuswire_project_execution_fence",
        "acquire_morpheuswire_project_prelaunch_fence",
    )
    heartbeat = _function(
        sql,
        "heartbeat_morpheuswire_pipeline_job",
        "transition_morpheuswire_pipeline_job",
    )
    transition = _function(
        sql,
        "transition_morpheuswire_pipeline_job",
        "replan_morpheuswire_pipeline_job_revision",
    )
    replan = _function(sql, "replan_morpheuswire_pipeline_job_revision")

    assert "held.expires_at <= timezone('utc', now())" in guard
    assert "project_fence_ownership_lost: expired" in guard
    assert "expires_at > timezone('utc', now())" in heartbeat
    assert "fence.expires_at > timezone('utc', now())" in transition
    assert "fence.expires_at > timezone('utc', now())" in replan


def test_prelaunch_is_heartbeat_fenced_and_never_claimed_while_pending() -> None:
    sql = _sql()
    claim = _function(
        sql,
        "claim_morpheuswire_pipeline_job",
        "heartbeat_morpheuswire_pipeline_job",
    )
    prelaunch_heartbeat = _function(
        sql,
        "heartbeat_morpheuswire_project_prelaunch_fence",
        "transition_morpheuswire_project_prelaunch",
    )
    prelaunch_transition = _function(
        sql,
        "transition_morpheuswire_project_prelaunch",
        "recover_morpheuswire_orphaned_prelaunch",
    )

    assert "payload->>'prelaunch_pending'" in claim
    assert "payload->>'prelaunchPending'" in claim
    assert "expires_at > timezone('utc', now())" in prelaunch_heartbeat
    assert "fence.lease_token = p_lease_token" in prelaunch_transition
    assert "fence.fence_version = p_fence_version" in prelaunch_transition
    assert "fence.expires_at > timezone('utc', now())" in prelaunch_transition
    assert "status = 'released'" in prelaunch_transition
    assert "recover_morpheuswire_orphaned_prelaunch" in sql


def test_revision_handoff_binds_only_unbound_normal_hold_or_exact_a_retry() -> None:
    sql = _sql()
    replan = _function(sql, "replan_morpheuswire_pipeline_job_revision")

    assert "job.expected_authoring_revision = p_old_authoring_revision" in replan
    assert "binding_mode = 'deferred' AND authoring_revision IS NULL" in replan
    assert "binding_mode = 'bound'" in replan
    assert "p_old_authoring_revision = p_new_authoring_revision" in replan
    assert "p_hold_id IS NOT NULL" in replan
    assert "actual_cost_usd" in replan
    assert "settled_credits IS NULL" in replan
    assert "transition_morpheuswire_pipeline_job" in replan
    assert "p_new_authoring_revision,\n    p_new_authoring_revision" in replan

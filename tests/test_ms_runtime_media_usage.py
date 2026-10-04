"""Actual item reservation from a verified synthetic cloud claim; no providers."""

import json
from dataclasses import asdict
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

import core.economy
import core.usage_tracking as usage
from pipeline.directing import runtime
from pipeline.media import billing
from tests.test_media_item_billing import _Persistence
from tests.test_ms_production_runs import setup


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "operation,job_key", [("frames", "frame_generation"), ("clips", "video_generation")]
)
@pytest.mark.parametrize("fail_after_reservation", [False, True])
async def test_verified_claim_supplies_one_original_usage_row_to_real_item_reservation(
    monkeypatch, tmp_path, operation, job_key, fail_after_reservation
):
    db, runs, row = await setup()
    binding = await runs.validate_dispatch(
        project_id="test-project",
        user_id=db.user,
        job_key="production_prepare",
        authoring_revision="authoring-v1",
    )
    # Synthetic claim exercises attribution, not media readiness/quality.
    db.run["status"] = "ready"
    binding.update(
        operation=operation,
        authoring_revision="authoring-v1",
        job_id=str(uuid4()),
        fence_token=str(uuid4()),
        fence_version=1,
        usage_job_id=str(uuid4()),
    )
    monkeypatch.setenv("MORPHEUSWIRE_MS_DIRECTOR_CONTEXT", json.dumps(binding))
    monkeypatch.setenv("MORPHEUSWIRE_CURRENT_USER_ID", db.user)
    monkeypatch.setenv("MORPHEUSWIRE_CURRENT_USAGE_JOB_ID", str(uuid4()))
    monkeypatch.setenv("MORPHEUSWIRE_CURRENT_RUN_ID", "untrusted-ambient-job")
    original_select = db.select_rows
    verified_usage = []

    async def select(table, *, filters, columns=None):
        if table == "morpheuswire_usage_jobs":
            assert filters == {
                "id": "eq." + binding["usage_job_id"],
                "project_id": "eq.test-project",
                "user_id": "eq." + db.user,
                "pipeline_job_id": "eq." + binding["job_id"],
                "limit": "1",
            }
            verified_usage.append(binding["usage_job_id"])
            return [{"id": binding["usage_job_id"], "status": "running"}]
        return await original_select(table, filters=filters, columns=columns)

    monkeypatch.setattr(db, "select_rows", select)
    wallet = _Persistence(
        [
            {
                "reason": "reserved",
                "item_charge_id": "one-charge",
                "lease_token": "one-lease",
            }
        ]
    )
    monkeypatch.setenv(billing.MEDIA_BILLING_MODE_ENV, billing.PER_ITEM_BILLING_MODE)
    monkeypatch.setattr(billing, "get_persistence_client", lambda: wallet)
    monkeypatch.setattr(billing, "_current_revision", lambda _root: "authoring-v1")
    monkeypatch.setattr(
        core.economy, "resolve_user_tier", AsyncMock(return_value=("payg", 0.5))
    )
    tracker = AsyncMock(
        side_effect=AssertionError("Context binding must not emit duplicate usage")
    )
    monkeypatch.setattr(usage, "get_usage_tracker", tracker)
    prior = usage.UsageContext(
        project_id="previous-project",
        user_id=str(uuid4()),
        run_id="previous-job",
        team_id="previous-team",
        usage_job_id=str(uuid4()),
        billing_item_id="previous-charge",
    )
    token = usage.CURRENT_CONTEXT.set(prior)

    async def recover(_persistence, *, project_dir):
        assert usage.get_current_context() is prior
        assert usage.get_current_context().usage_job_id != binding["usage_job_id"]
        return (
            {"format": "ms.paid_recovery/v1", "results": []},
            binding,
            {"project_id": "test-project", "user_id": db.user, "run_id": row["run_id"]},
        )

    async def execute(_persistence, *, context, project_dir):
        assert verified_usage == [binding["usage_job_id"]]
        current = usage.get_current_context()
        assert (
            current.usage_job_id == binding["usage_job_id"] == context["usage_job_id"]
        )
        assert current.project_id == "test-project" and current.user_id == db.user
        assert (
            current.run_id == job_key
            and current.team_id is None
            and current.billing_item_id is None
        )
        lease = await billing.reserve_media_item(
            project_dir=project_dir,
            stage=operation,
            item_id="target-one",
            input_hash="exact-request",
            provider="replicate",
            model="test-model",
            max_cost_usd=0.034,
        )
        with lease.usage_context():
            assert usage.get_current_context().usage_job_id == binding["usage_job_id"]
            assert usage.get_current_context().billing_item_id == "one-charge"
        if fail_after_reservation:
            raise RuntimeError("synthetic failure after reservation")
        return {"status": "complete"}

    monkeypatch.setattr(runtime, "_recover_before_authoring", recover)
    monkeypatch.setattr(runtime, "_execute_with_usage", execute)
    try:
        result = await runtime.run_claimed(db, project_dir=tmp_path / "test-project")
        assert result["status"] == (
            "needs_input" if fail_after_reservation else "complete"
        )
        assert usage.get_current_context() is prior
        assert len(wallet.reservations) == 1
        assert wallet.reservations[0]["usage_job_id"] == binding["usage_job_id"]
        assert wallet.reservations[0]["pipeline_job_id"] == "test-project:" + job_key
        assert wallet.reservations[0]["user_id"] == db.user
        assert wallet.settlements == wallet.releases == []
        tracker.assert_not_called()
    finally:
        usage.CURRENT_CONTEXT.reset(token)


@pytest.mark.asyncio
async def test_foreign_usage_claim_never_activates_or_reserves(monkeypatch, tmp_path):
    db, runs, row = await setup()
    binding = await runs.validate_dispatch(
        project_id="test-project",
        user_id=db.user,
        job_key="production_prepare",
        authoring_revision="authoring-v1",
    )
    binding.update(
        authoring_revision="authoring-v1",
        job_id=str(uuid4()),
        fence_token=str(uuid4()),
        fence_version=1,
        usage_job_id=str(uuid4()),
    )
    monkeypatch.setenv("MORPHEUSWIRE_MS_DIRECTOR_CONTEXT", json.dumps(binding))
    monkeypatch.setenv("MORPHEUSWIRE_CURRENT_USER_ID", db.user)
    original_select = db.select_rows

    async def select(table, *, filters, columns=None):
        if table == "morpheuswire_usage_jobs":
            return []
        return await original_select(table, filters=filters, columns=columns)

    monkeypatch.setattr(db, "select_rows", select)
    monkeypatch.setattr(
        runtime,
        "_recover_before_authoring",
        AsyncMock(
            return_value=(
                {"format": "ms.paid_recovery/v1", "results": []},
                binding,
                {
                    "project_id": "test-project",
                    "user_id": db.user,
                    "run_id": row["run_id"],
                },
            )
        ),
    )
    execute = AsyncMock(
        side_effect=AssertionError("Foreign usage may not enter execution")
    )
    monkeypatch.setattr(runtime, "_execute_with_usage", execute)
    before = asdict(usage.get_current_context())
    result = await runtime.run_claimed(db, project_dir=tmp_path / "test-project")
    assert result["status"] == "needs_input"
    assert asdict(usage.get_current_context()) == before
    execute.assert_not_awaited()

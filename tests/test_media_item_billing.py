from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

import core.economy
import core.media_item_billing as billing
from core.usage_tracking import get_current_context, set_current_context


class _Persistence:
    def __init__(self, reserve_results: list[dict]) -> None:
        self.reserve_results = list(reserve_results)
        self.reservations: list[dict] = []
        self.settlements: list[dict] = []
        self.releases: list[dict] = []
        self.usage_rows: list[dict] = []

    async def get_media_execution_authorization(self, *_args, **_kwargs):
        return {"id": "authorization-1"}

    async def reserve_media_item(self, **kwargs):
        self.reservations.append(kwargs)
        return self.reserve_results.pop(0)

    async def settle_media_item(self, **kwargs):
        self.settlements.append(kwargs)
        return {"reason": "settled"}

    async def release_media_item(self, **kwargs):
        self.releases.append(kwargs)
        return {"reason": "released"}

    async def list_media_item_usage_costs(self, _item_charge_id: str):
        return list(self.usage_rows)


def _enable(
    monkeypatch: pytest.MonkeyPatch,
    persistence: _Persistence,
) -> None:
    monkeypatch.setenv(billing.MEDIA_BILLING_MODE_ENV, billing.PER_ITEM_BILLING_MODE)
    monkeypatch.setattr(billing, "get_persistence_client", lambda: persistence)
    monkeypatch.setattr(billing, "_current_revision", lambda _root: "revision-1")

    async def tier(_user_id: str):
        return "payg", 0.5

    monkeypatch.setattr(core.economy, "resolve_user_tier", tier)
    set_current_context(
        user_id="00000000-0000-0000-0000-000000000001",
        run_id="reference_build",
        usage_job_id="00000000-0000-0000-0000-000000000002",
    )


def test_settlement_uses_usage_rows_attributed_to_the_item(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    persistence = _Persistence(
        [{"reason": "reserved", "item_charge_id": "charge-1", "lease_token": "lease-1"}]
    )
    persistence.usage_rows = [
        {
            "provider": "replicate",
            "model": "google/nano-banana-2-lite",
            "request_kind": "image",
            "provider_reported_cost_usd": 0.04,
            "estimated_cost_usd": 0.039,
            "request_id": "prediction-1",
        }
    ]
    _enable(monkeypatch, persistence)

    async def run() -> None:
        lease = await billing.reserve_media_item(
            project_dir=tmp_path,
            stage="references",
            item_id="prop:prop_1:grid",
            input_hash="package-1",
            provider="replicate",
            model="google/nano-banana-2-lite",
            max_cost_usd=0.15,
        )
        with lease.usage_context():
            assert get_current_context().billing_item_id == "charge-1"
        await lease.settle(artifact_content_hash="a" * 64)

    asyncio.run(run())

    assert persistence.settlements[0]["actual_cost_usd"] == pytest.approx(0.04)
    assert persistence.settlements[0]["provider_request_id"] == "prediction-1"
    assert persistence.settlements[0]["settled_credits"] > 0
    assert persistence.settlements[0]["metadata"]["usage_row_count"] == 1


def test_already_settled_item_skips_provider_execution(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    persistence = _Persistence(
        [
            {
                "reason": "already_settled",
                "item_charge_id": "charge-1",
                "settled_credits": 2,
            }
        ]
    )
    _enable(monkeypatch, persistence)

    lease = asyncio.run(
        billing.reserve_media_item(
            project_dir=tmp_path,
            stage="frames",
            item_id="frame:frame_1",
            input_hash="package-1",
            provider="replicate",
            model="google/nano-banana-2-lite",
            max_cost_usd=0.15,
        )
    )

    assert lease.enabled is True
    assert lease.should_execute is False
    assert persistence.settlements == []


def test_reserved_item_with_durable_artifact_settles_without_provider_retry(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    artifact = tmp_path / "frames" / "frame_1.png"
    artifact.parent.mkdir(parents=True)
    artifact.write_bytes(b"durable-image")
    persistence = _Persistence(
        [
            {
                "reason": "already_reserved",
                "item_charge_id": "charge-1",
                "lease_token": "lease-1",
                "reserved_credits": 4,
                "reserved_at": datetime.now(timezone.utc).isoformat(),
            }
        ]
    )
    persistence.usage_rows = [
        {
            "provider": "replicate",
            "model": "google/nano-banana-2-lite",
            "request_kind": "image",
            "estimated_cost_usd": 0.039,
            "request_id": "prediction-1",
        }
    ]
    _enable(monkeypatch, persistence)

    async def run():
        lease = await billing.reserve_media_item(
            project_dir=tmp_path,
            stage="frames",
            item_id="frame:frame_1",
            input_hash="package-1",
            provider="replicate",
            model="google/nano-banana-2-lite",
            max_cost_usd=0.15,
            durable_artifact_path="frames/frame_1.png",
        )
        assert lease.should_execute is False
        await lease.settle(
            artifact_content_hash=lease.reconciled_artifact_hash,
        )
        return lease

    lease = asyncio.run(run())
    assert persistence.settlements[0]["metadata"]["crash_reconciled"] is True
    assert persistence.settlements[0]["artifact_content_hash"]


def test_stale_reservation_without_artifact_is_released_and_retried(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    persistence = _Persistence(
        [
            {
                "reason": "already_reserved",
                "item_charge_id": "charge-1",
                "lease_token": "lease-1",
                "reserved_at": (
                    datetime.now(timezone.utc) - timedelta(hours=1)
                ).isoformat(),
            },
            {
                "reason": "reserved",
                "item_charge_id": "charge-1",
                "lease_token": "lease-2",
                "reserved_credits": 3,
            },
        ]
    )
    _enable(monkeypatch, persistence)

    lease = asyncio.run(
        billing.reserve_media_item(
            project_dir=tmp_path,
            stage="clips",
            item_id="clip:clip_1",
            input_hash="package-1",
            provider="xai",
            model="grok-imagine-video",
            max_cost_usd=0.8,
            durable_artifact_path="clips/clip_1.mp4",
        )
    )

    assert lease.lease_token == "lease-2"
    assert len(persistence.reservations) == 2
    assert persistence.releases[0]["reason"] == "stale_reservation_recovered"


def test_per_item_gate_approval_still_publishes_the_durable_voucher(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """The worker's A-to-B binder has no other authority to re-finance with.

    Live 2026-08-22: per-item billing wrote only the authorization row, so
    frame_generation authored a new revision mid-job, auto-replan was rejected
    ("frames awaits an approved gate voucher"), and the job dead-ended on
    "Authored Story Atom revision changed during execution".
    """
    import web.sidecar_app as server
    from pipeline.ensemble.spend import (
        MediaSpendPlan,
        gate_approval_rel_path,
        load_gate_spend_approval,
    )

    monkeypatch.setenv(billing.MEDIA_BILLING_MODE_ENV, billing.PER_ITEM_BILLING_MODE)
    monkeypatch.setenv("MORPHEUSWIRE_REQUIRE_MEDIA_SPEND_AUTHORIZATION", "1")
    plan = MediaSpendPlan(
        schema_version=1,
        project_id=tmp_path.name,
        stage="frames",
        authoring_hash="a" * 64,
        expected_items=("frame:frame_1",),
        provider="replicate",
        model="google/nano-banana-2-lite",
        unit_max_usd=0.04,
        estimated_max_usd=0.04,
        plan_hash="b" * 64,
        authoring_revision="sha256:" + "c" * 64,
    )
    published: list[str] = []
    authorizations: list[dict] = []

    async def _sync(_project_dir, rel):
        published.append(rel)
        return {"logical_path": rel}

    async def _create_authorization(**kwargs):
        authorizations.append(kwargs)

    monkeypatch.setattr(server, "_sync_project_asset_if_needed", _sync)
    monkeypatch.setattr(
        server,
        "current_request_user_ctx",
        lambda: {"id": "00000000-0000-0000-0000-000000000001"},
    )
    monkeypatch.setattr(
        billing, "create_media_execution_authorization", _create_authorization
    )
    monkeypatch.setattr(server, "get_persistence_bundle", lambda _client: None)

    asyncio.run(
        server._authorize_paid_stage_spend(
            tmp_path,
            "frames",
            gate_name="script",
            spend_plan=plan,
            defer_authoring_binding=True,
        )
    )

    assert authorizations, "per-item authorization must still be created"
    assert published == [gate_approval_rel_path("frames")]
    voucher = load_gate_spend_approval(tmp_path, "frames")
    assert voucher is not None
    assert voucher["gate"] == "script"
    # Deferred binding leaves the revision open so the worker can bind the
    # revision authoring actually produces, exactly once, before spending.
    assert voucher["authoringRevisionAtApproval"] is None
    assert voucher["authorizedMaxUsd"] >= plan.estimated_max_usd


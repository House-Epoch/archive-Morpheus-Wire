from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

import core.economy
import pipeline.media.billing as billing
from core.usage_tracking import get_current_context, set_current_context
from persistence.economy import select_media_execution_authorization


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


def test_already_settled_item_with_missing_durable_artifact_recovers_without_recharge(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    persistence = _Persistence(
        [
            {
                "reason": "already_settled",
                "item_charge_id": "charge-1",
                "settled_credits": 8,
            }
        ]
    )
    _enable(monkeypatch, persistence)

    async def run() -> billing.MediaItemLease:
        lease = await billing.reserve_media_item(
            project_dir=tmp_path,
            stage="clips",
            item_id="clip:clip_1",
            input_hash="package-1",
            provider="xai",
            model="grok-imagine-video",
            max_cost_usd=0.8,
            durable_artifact_path="clips/clip_1.mp4",
        )
        await lease.settle(artifact_content_hash="a" * 64)
        return lease

    lease = asyncio.run(run())

    assert lease.should_execute is True
    assert lease.metadata["settled_artifact_recovery"] is True
    assert len(persistence.reservations) == 1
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


def test_director_grant_is_not_hidden_by_a_newer_legacy_retry_consent() -> None:
    revision = "sha256:story"
    run_id = "3e3a9396-590f-425e-9d83-2d23936376d2"
    legacy = {
        "status": "authorized",
        "authoring_revision": revision,
        "defer_authoring_binding": False,
        "metadata": {"gate": "retry", "billing_mode": "per_item"},
    }
    director = {
        "status": "authorized",
        "authoring_revision": revision,
        "defer_authoring_binding": False,
        "metadata": {
            "mode": "ms.director",
            "production_run_id": run_id,
            "budget_revision": "financial-3e3a9396",
        },
    }
    rows = [legacy, director]
    assert select_media_execution_authorization(rows, authoring_revision=revision) is legacy
    assert select_media_execution_authorization(
        rows, authoring_revision=revision, production_run_id=run_id,
    ) is director
    assert select_media_execution_authorization(
        rows, authoring_revision=revision, production_run_id="other-run",
    ) is None


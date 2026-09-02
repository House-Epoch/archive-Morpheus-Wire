"""A lease held by a dead attempt of the same job is recovered, not fatal.

Live 2026-09-02 01:05Z: a redeploy interrupted frame_generation at 14/18. The
resumed attempt found frame_scene_0001_0005 still reserved by the killed
attempt, raised MediaItemReservationBusy, the worker filed it as ``unknown``
and the project stopped. The project execution fence guarantees one attempt
per project, so a lease stamped with another fence token cannot belong to a
live run: reclaim it immediately instead of waiting out the 15-minute clock.
"""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from core import media_item_billing as billing


class _Persistence:
    def __init__(self, *, stored_token: str | None, reserved_at: str = "2099-01-01T00:00:00+00:00") -> None:
        self.stored_token = stored_token
        self.reserved_at = reserved_at
        self.reserve_calls = 0
        self.releases: list[str] = []

    async def get_media_execution_authorization(self, *_args, **_kwargs):
        return {"id": "auth-1"}

    async def reserve_media_item(self, **kwargs):
        self.reserve_calls += 1
        if self.reserve_calls == 1:
            return {
                "reason": "already_reserved",
                "item_charge_id": "charge-1",
                "lease_token": "lease-old",
                "reserved_at": self.reserved_at,
                "metadata": {"fence_token": self.stored_token} if self.stored_token else {},
            }
        return {
            "reason": "reserved",
            "item_charge_id": "charge-1",
            "lease_token": "lease-new",
            "reserved_credits": 0,
        }

    async def release_media_item(self, *, item_charge_id, lease_token, reason, metadata):
        self.releases.append(reason)
        return {"reason": "released"}


@pytest.fixture
def billing_env(monkeypatch):
    monkeypatch.setenv("MORPHEUSWIRE_CURRENT_USER_ID", "user-1")
    monkeypatch.setattr(billing, "per_item_media_billing_enabled", lambda: True)
    monkeypatch.setattr(billing, "_current_revision", lambda _root: "sha256:rev")

    async def tier(_user_id: str):
        return "payg", 0.75

    import core.economy as economy

    monkeypatch.setattr(economy, "resolve_user_tier", tier)
    return monkeypatch


def _reserve(tmp_path: Path):
    return asyncio.run(
        billing.reserve_media_item(
            project_dir=tmp_path,
            stage="frames",
            item_id="frame:frame_scene_0001_0005",
            input_hash="abc",
            provider="xai",
            model="grok-imagine-image",
            max_cost_usd=0.05,
        )
    )


def test_a_lease_from_a_dead_attempt_is_reclaimed_by_the_next_fence_holder(billing_env, tmp_path) -> None:
    billing_env.setenv("MORPHEUSWIRE_PROJECT_FENCE_TOKEN", "fence-attempt-2")
    persistence = _Persistence(stored_token="fence-attempt-1")
    billing_env.setattr(billing, "get_persistence_client", lambda: persistence)

    lease = _reserve(tmp_path)

    assert persistence.releases == ["dead_attempt_reservation_recovered"]
    assert persistence.reserve_calls == 2
    assert lease.lease_token == "lease-new"
    assert lease.metadata["fence_token"] == "fence-attempt-2"


def test_a_lease_from_the_same_attempt_is_still_busy(billing_env, tmp_path) -> None:
    # Two units of one run reserving the same item is a real conflict.
    billing_env.setenv("MORPHEUSWIRE_PROJECT_FENCE_TOKEN", "fence-attempt-2")
    persistence = _Persistence(stored_token="fence-attempt-2")
    billing_env.setattr(billing, "get_persistence_client", lambda: persistence)

    with pytest.raises(billing.MediaItemReservationBusy):
        _reserve(tmp_path)
    assert persistence.releases == []


def test_a_lease_without_a_token_waits_for_the_stale_clock(billing_env, tmp_path) -> None:
    billing_env.setenv("MORPHEUSWIRE_PROJECT_FENCE_TOKEN", "fence-attempt-2")
    persistence = _Persistence(stored_token=None)
    billing_env.setattr(billing, "get_persistence_client", lambda: persistence)

    with pytest.raises(billing.MediaItemReservationBusy):
        _reserve(tmp_path)

    persistence_stale = _Persistence(stored_token=None, reserved_at="2020-01-01T00:00:00+00:00")
    billing_env.setattr(billing, "get_persistence_client", lambda: persistence_stale)
    lease = _reserve(tmp_path)
    assert persistence_stale.releases == ["stale_reservation_recovered"]
    assert lease.lease_token == "lease-new"


def test_worker_classifies_a_busy_lease_as_a_bounded_transient() -> None:
    from workers import supabase_pipeline_worker as worker

    stderr = [
        "frame_scene_0001_0005 (frame): MediaItemReservationBusy: "
        "media item already reserved: frame:frame_scene_0001_0005"
    ]
    assert worker._classify_failure_cause(stderr, 1, []) == "media_reservation_busy"
    policy = worker._automatic_checkpoint_retry_policy("media_reservation_busy", {})
    assert policy is not None
    counter_key, next_attempt, limit = policy
    assert (next_attempt, limit) == (1, 2)
    assert worker._automatic_checkpoint_retry_policy("media_reservation_busy", {counter_key: 2}) is None

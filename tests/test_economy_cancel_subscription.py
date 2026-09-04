"""Cancelling a subscription is a filtered PATCH, never an upsert.

``morpheuswire_user_subscriptions.user_id``, ``tier_id`` and
``current_period_end`` are NOT NULL with no default. A PostgREST upsert is an
INSERT with a conflict clause and the INSERT half must satisfy every NOT NULL
column first, so the old ``upsert_rows({"id", "status", "updated_at"})``
failed with 23502 on every cancel and renewals kept charging
(2026-09-04 Production Audit, D-5). Same class as the settle_hold bug.
"""
from __future__ import annotations

from typing import Any

import pytest

from persistence import economy as economy_persistence


class _Recorder(economy_persistence.Economy):
    def __init__(self) -> None:  # noqa: D401 - bypass the network client
        self.updates: list[tuple[str, dict[str, Any], dict[str, str]]] = []
        self.upserts: list[Any] = []
        self.rows_to_return: list[dict[str, Any]] = []

    async def update_rows(  # type: ignore[override]
        self,
        table: str,
        *args: Any,
        payload: dict[str, Any] | None = None,
        filters: dict[str, str] | None = None,
    ) -> list[dict[str, Any]]:
        self.updates.append((table, dict(payload or {}), dict(filters or {})))
        return list(self.rows_to_return)

    async def upsert_rows(self, *args: Any, **kwargs: Any) -> list[dict[str, Any]]:  # type: ignore[override]
        self.upserts.append((args, kwargs))
        raise AssertionError("cancel_subscription must not upsert")


async def test_cancel_subscription_is_a_filtered_patch() -> None:
    store = _Recorder()
    store.rows_to_return = [{"id": "sub-1", "status": "cancelled"}]

    rows = await store.cancel_subscription("sub-1")

    assert rows == [{"id": "sub-1", "status": "cancelled"}]
    assert store.upserts == []
    assert len(store.updates) == 1
    table, payload, filters = store.updates[0]
    assert table == economy_persistence.USER_SUBSCRIPTIONS_TABLE
    assert payload["status"] == "cancelled"
    assert "updated_at" in payload
    assert set(payload) == {"status", "updated_at"}
    assert filters["id"] == "eq.sub-1"
    assert filters["status"] == "in.(active,trialing,past_due)"


async def test_cancel_subscription_returns_empty_when_nothing_matched() -> None:
    store = _Recorder()
    store.rows_to_return = []

    rows = await store.cancel_subscription("sub-gone")

    assert rows == []


@pytest.mark.parametrize("subscription_id", ["", "   "])
async def test_cancel_subscription_rejects_blank_ids(subscription_id: str) -> None:
    store = _Recorder()

    with pytest.raises(ValueError):
        await store.cancel_subscription(subscription_id)

    assert store.updates == []

"""The owned httpx client must rebind across event loops.

CLI pipeline phases each run in their own ``asyncio.run()`` loop while the
SupabaseClient singleton persists across phases. httpx pools connections on
the loop that first used the client, so reusing one owned client across loops
died later with ``RuntimeError: Event loop is closed`` — the
``graph_snapshot_sync_failed`` / ``manifest_sync_failed`` spam on every local
run. The ``client`` property now keeps one owned client per LIVE loop.
"""
from __future__ import annotations

import asyncio

import httpx

from persistence.client import SupabaseClient, SupabaseSettings


def _settings() -> SupabaseSettings:
    return SupabaseSettings(
        url="https://example.test",
        service_role_key="k",
        asset_bucket="assets",
        export_bucket="exports",
        signed_url_ttl_seconds=60,
    )


def test_owned_client_rebinds_after_loop_closes() -> None:
    sc = SupabaseClient(_settings())

    async def _grab():
        return sc.client

    first = asyncio.run(_grab())
    second = asyncio.run(_grab())  # first loop is now CLOSED

    assert isinstance(first, httpx.AsyncClient)
    assert isinstance(second, httpx.AsyncClient)
    # A fresh client must be created for the new loop — reusing `first` is the
    # exact object whose pooled connections explode on the dead loop.
    assert second is not first
    # Stable within one loop: no per-request churn.
    async def _grab_twice():
        return sc.client, sc.client

    a, b = asyncio.run(_grab_twice())
    assert a is b


def test_injected_client_is_never_swapped() -> None:
    injected = httpx.AsyncClient()
    sc = SupabaseClient(_settings(), http_client=injected)

    async def _grab():
        return sc.client

    assert asyncio.run(_grab()) is injected
    assert asyncio.run(_grab()) is injected

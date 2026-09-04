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


def test_injected_client_serves_its_home_loop_and_no_other() -> None:
    # The runtime injects its lifespan client into the process-wide
    # singleton. Tool threads and the API-call logger then used it under
    # their own asyncio.run loops, and when those loops closed the injected
    # pool held dead connections: "TCPTransport closed ... the handler is
    # closed" on the MAIN loop (live 2026-09-04). A foreign loop must get
    # its own pool and never touch the injected one.
    injected = httpx.AsyncClient()
    sc = SupabaseClient(_settings(), http_client=injected)

    async def _grab():
        return sc.client

    async def _grab_twice():
        return sc.client, sc.client

    home = asyncio.new_event_loop()
    try:
        first = home.run_until_complete(_grab())
        assert first is injected
        a, b = home.run_until_complete(_grab_twice())
        assert a is injected and b is injected

        foreign = asyncio.run(_grab())  # a different, now-closed loop
        assert foreign is not injected
        assert isinstance(foreign, httpx.AsyncClient)

        # Back on the home loop the injected client is still the one in use.
        assert home.run_until_complete(_grab()) is injected
    finally:
        home.close()

    # Outside any loop the injected client is returned as before.
    assert sc.client is injected


def test_a_dead_pooled_connection_rebuilds_the_pool_and_retries(monkeypatch) -> None:
    class _Response:
        status_code = 200
        text = ""

        def raise_for_status(self) -> None:
            return None

    class _DeadClient:
        calls = 0

        async def request(self, *args, **kwargs):
            _DeadClient.calls += 1
            raise RuntimeError(
                "unable to perform operation on <TCPTransport closed=True reading=False 0x1>; the handler is closed"
            )

    class _LiveClient:
        calls = 0

        async def request(self, *args, **kwargs):
            _LiveClient.calls += 1
            return _Response()

    import persistence.client as module

    monkeypatch.setattr(module.httpx, "AsyncClient", lambda *a, **k: _LiveClient())
    sc = SupabaseClient(_settings(), http_client=_DeadClient())  # type: ignore[arg-type]

    async def _go():
        return await sc._request("GET", "/rest/v1/thing")

    response = asyncio.run(_go())

    assert response.status_code == 200
    assert _DeadClient.calls == 1
    assert _LiveClient.calls == 1
    # The poisoned injected pool has been abandoned for an owned one.
    assert sc._owns_client is True

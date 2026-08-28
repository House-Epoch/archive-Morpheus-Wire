from __future__ import annotations

import asyncio

import pytest

from web.ws import relay_until_either_side_closes


async def test_relay_cancels_upstream_sender_when_client_disconnects():
    upstream_cancelled = asyncio.Event()

    async def client_to_upstream():
        return None

    async def upstream_to_client():
        try:
            await asyncio.Future()
        except asyncio.CancelledError:
            upstream_cancelled.set()
            raise

    await relay_until_either_side_closes(client_to_upstream, upstream_to_client)

    assert upstream_cancelled.is_set()


async def test_relay_propagates_real_direction_failure():
    async def broken_sender():
        raise RuntimeError("upstream failed")

    async def waiting_peer():
        await asyncio.Future()

    with pytest.raises(RuntimeError, match="upstream failed"):
        await relay_until_either_side_closes(broken_sender, waiting_peer)

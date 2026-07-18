from __future__ import annotations

import asyncio

from persistence.outbox_publisher import OUTBOX_TABLE, publish_outbox_once


class _Client:
    def __init__(self) -> None:
        self.select_call = None
        self.rpc_calls = []

    async def select_rows(self, table, *, filters, columns):
        self.select_call = (table, filters, columns)
        return [{"id": "11111111-1111-1111-1111-111111111111"}, {"id": ""}]

    async def rpc(self, name, payload):
        self.rpc_calls.append((name, payload))
        return True


def test_outbox_publisher_uses_atomic_rpc_and_bounded_pending_scan() -> None:
    client = _Client()
    published, attempted = asyncio.run(publish_outbox_once(client, limit=25))
    assert (published, attempted) == (1, 2)
    table, filters, columns = client.select_call
    assert table == OUTBOX_TABLE
    assert filters == {"published_at": "is.null", "order": "created_at.asc", "limit": "25"}
    assert columns == "id"
    assert client.rpc_calls == [
        (
            "morpheuswire_publish_staff_outbox_event",
            {"p_event_id": "11111111-1111-1111-1111-111111111111"},
        )
    ]

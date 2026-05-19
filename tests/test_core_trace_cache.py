from __future__ import annotations

import asyncio

from core import trace_cache


def test_trace_cache_stub_public_api_warns_once(caplog) -> None:
    trace_cache._warned_once = False

    async def _exercise() -> None:
        await trace_cache.record_session_trace("session-a", "trace-a", "traceparent-a")
        assert await trace_cache.lookup_session_trace("session-a") is None
        await trace_cache.expire_session_trace("session-a")

    asyncio.run(_exercise())

    warnings = [
        record
        for record in caplog.records
        if record.name == "core.trace_cache"
        and "trace_cache is a documented stub" in record.getMessage()
    ]
    assert len(warnings) == 1

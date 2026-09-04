"""Per-request counters survive `asyncio.to_thread` and are no-ops outside a request."""
from __future__ import annotations

import asyncio

from core import request_metrics


def test_no_op_outside_a_request() -> None:
    assert request_metrics.current_request_metrics() is None
    request_metrics.note_story_atom_open(12.0)  # must not raise
    assert request_metrics.current_request_metrics() is None


async def test_counts_opens_inside_a_request_including_worker_threads() -> None:
    token = request_metrics.begin_request_metrics()
    try:
        request_metrics.note_story_atom_open(10.0)
        await asyncio.to_thread(request_metrics.note_story_atom_open, 5.5)
        metrics = request_metrics.current_request_metrics()
        assert metrics is not None
        assert metrics["story_atom_opens"] == 2
        assert metrics["story_atom_open_ms"] == 15.5
    finally:
        request_metrics.end_request_metrics(token)
    assert request_metrics.current_request_metrics() is None


async def test_spans_accumulate_per_phase_and_survive_threads() -> None:
    token = request_metrics.begin_request_metrics()
    try:
        with request_metrics.time_span("read_model"):
            pass
        request_metrics.note_span("read_model", 40.0)
        request_metrics.note_span("durable_reads", 12.0)
        await asyncio.to_thread(request_metrics.note_span, "durable_reads", 1.0)
        metrics = request_metrics.current_request_metrics()
        assert metrics is not None
        spans = metrics["spans"]
        assert spans["read_model"] >= 40.0
        assert spans["durable_reads"] == 13.0
    finally:
        request_metrics.end_request_metrics(token)
    request_metrics.note_span("outside", 5.0)  # no request: no-op, no error


async def test_requests_do_not_share_counters() -> None:
    async def one_request(opens: int) -> int:
        token = request_metrics.begin_request_metrics()
        try:
            for _ in range(opens):
                request_metrics.note_story_atom_open(1.0)
            await asyncio.sleep(0)
            metrics = request_metrics.current_request_metrics()
            assert metrics is not None
            return int(metrics["story_atom_opens"])
        finally:
            request_metrics.end_request_metrics(token)

    results = await asyncio.gather(one_request(1), one_request(3), one_request(2))
    assert results == [1, 3, 2]

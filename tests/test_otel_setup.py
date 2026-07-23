from __future__ import annotations

from observability.otel_setup import current_trace_and_span_ids, current_traceparent


def test_current_trace_helpers_are_safe_without_active_span() -> None:
    assert current_trace_and_span_ids() == ("", "")
    assert current_traceparent() == ""

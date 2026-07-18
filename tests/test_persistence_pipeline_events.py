import asyncio

from pipeline.graph.api import bind_correlation_id, reset_correlation_id, trace_fields
from persistence.pipeline_events import PipelineEvents, MORPHEUSWIRE_PIPELINE_EVENTS_TABLE
from persistence import SupabasePersistence, SupabaseSettings


def _client() -> SupabasePersistence:
    client = SupabasePersistence(
        SupabaseSettings(
            url="https://example.supabase.co",
            service_role_key="service-role",
            asset_bucket="assets",
            export_bucket="exports",
            signed_url_ttl_seconds=3600,
        )
    )
    PipelineEvents._EVENT_BUFFER = []
    PipelineEvents._EVENT_BUFFER_MAX = 1
    PipelineEvents._EVENT_FLUSH_TASK = None
    return client


def test_append_pipeline_event_flushes_buffered_event():
    client = _client()
    calls = []

    async def fake_request(method, path, **kwargs):
        calls.append((method, path, kwargs))

    client._request = fake_request

    asyncio.run(
        client.append_pipeline_event(
            project_id="project_123",
            event="frame_failed",
            level="ERROR",
            message="boom",
            details={"frame_id": "f_001"},
            repeat_count=2,
        )
    )

    assert isinstance(client, PipelineEvents)
    method, path, kwargs = calls[0]
    assert method == "POST"
    assert path == f"/rest/v1/{MORPHEUSWIRE_PIPELINE_EVENTS_TABLE}"
    row = kwargs["json"][0]
    assert row["level"] == "error"
    assert row["details"] == {"frame_id": "f_001"}
    assert row["repeat_count"] == 2


def test_append_pipeline_event_enriches_details_with_bound_trace():
    client = _client()
    calls = []

    async def fake_request(method, path, **kwargs):
        calls.append((method, path, kwargs))

    client._request = fake_request
    tokens = bind_correlation_id("corr-123", "worker", trusted=True)
    try:
        asyncio.run(
            client.append_pipeline_event(
                project_id="project_123",
                event="frame_failed",
                details={"frame_id": "f_001"},
            )
        )
    finally:
        reset_correlation_id(tokens)

    details = calls[0][2]["json"][0]["details"]
    assert details["frame_id"] == "f_001"
    assert details["correlation_id"] == "corr-123"
    assert details["service_origin"] == "worker"
    assert details["timestamp_utc"]
    assert trace_fields()["client_cid_claim"] == ""


def test_append_pipeline_event_defaults_repeat_count_to_one():
    client = _client()
    calls = []

    async def fake_request(method, path, **kwargs):
        calls.append((method, path, kwargs))

    client._request = fake_request

    asyncio.run(
        client.append_pipeline_event(
            project_id="project_123",
            event="frame_started",
            level="info",
        )
    )

    row = calls[0][2]["json"][0]
    assert row["repeat_count"] == 1


def test_append_pipeline_event_redacts_before_database_write():
    client = _client()
    calls = []

    async def fake_request(method, path, **kwargs):
        calls.append((method, path, kwargs))

    client._request = fake_request
    asyncio.run(
        client.append_pipeline_event(
            project_id="project_123",
            event="provider_failed",
            message="contact person@example.com with Bearer " + "x" * 30,
            details={"email": "person@example.com", "token": "secret-value"},
        )
    )
    row = calls[0][2]["json"][0]
    assert row["message"] == "contact [EMAIL] with Bearer [TOKEN]"
    assert row["details"] == {"email": "[EMAIL]", "token": "[REDACTED]"}


def test_list_pipeline_events_builds_filters():
    client = _client()
    captured = []

    async def fake_select(table, *, filters, columns="*"):
        captured.append((table, filters, columns))
        return [{"event": "frame_failed"}]

    client.select_rows = fake_select

    rows = asyncio.run(
        client.list_pipeline_events(
            "project_123",
            level="error",
            event="frame_failed",
            since="2026-01-02T03:04:05Z",
            limit=5,
        )
    )

    table, filters, columns = captured[0]
    assert rows == [{"event": "frame_failed"}]
    assert table == MORPHEUSWIRE_PIPELINE_EVENTS_TABLE
    assert columns == "*"
    assert filters["project_id"] == "eq.project_123"
    assert filters["level"] == "eq.error"
    assert filters["event"] == "eq.frame_failed"
    assert filters["created_at"] == "gte.2026-01-02T03:04:05Z"
    assert filters["limit"] == "5"

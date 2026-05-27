import asyncio

from persistence.usage import (
    MODEL_PRICING_COLUMNS,
    MORPHEUSWIRE_MODEL_PRICING_TABLE,
    MORPHEUSWIRE_RESOLVE_TEAM_QUOTA_RPC,
    MORPHEUSWIRE_TOKEN_USAGE_TABLE,
    MORPHEUSWIRE_USAGE_ALERTS_TABLE,
    MORPHEUSWIRE_USAGE_JOBS_TABLE,
    TOKEN_USAGE_COLUMNS,
    USAGE_JOB_COLUMNS,
    Usage,
    normalize_token_request_kind,
    normalize_usage_alert_severity,
    normalize_usage_job_status,
)
from persistence import SupabasePersistence, SupabaseSettings


def _client() -> SupabasePersistence:
    return SupabasePersistence(
        SupabaseSettings(
            url="https://example.supabase.co",
            service_role_key="service-role",
            asset_bucket="assets",
            export_bucket="exports",
            signed_url_ttl_seconds=3600,
        )
    )


def test_usage_normalizers_fall_back_to_valid_values():
    assert normalize_usage_job_status("Failed") == "failed"
    assert normalize_usage_job_status("done") == "running"
    assert normalize_token_request_kind("Responses") == "responses"
    assert normalize_token_request_kind("unknown") == "other"
    assert normalize_usage_alert_severity("CRITICAL") == "critical"
    assert normalize_usage_alert_severity("urgent") == "warning"


def test_upsert_usage_job_normalizes_status_and_metadata():
    client = _client()
    captured = []

    async def fake_upsert(table, payload, *, on_conflict):
        captured.append((table, payload, on_conflict))
        return [{**payload, "id": "usage_1"}]

    client.upsert_rows = fake_upsert

    result = asyncio.run(
        client.upsert_usage_job(
            {
                "project_id": "project_1",
                "team_id": "team_1",
                "job_type": "phase_2",
                "status": "DONE",
                "metadata": "not-json",
            }
        )
    )

    assert isinstance(client, Usage)
    table, payload, on_conflict = captured[0]
    assert result["id"] == "usage_1"
    assert table == MORPHEUSWIRE_USAGE_JOBS_TABLE
    assert on_conflict == "id"
    assert payload["status"] == "running"
    assert payload["metadata"] == {}


def test_list_usage_jobs_builds_admin_console_filters():
    client = _client()
    captured = []

    async def fake_select(table, *, filters, columns="*"):
        captured.append((table, filters, columns))
        return [{"id": "usage_1"}]

    client.select_rows = fake_select

    rows = asyncio.run(
        client.list_usage_jobs(
            "team_1",
            limit=5,
            offset=2,
            status="failed",
            project_id="project_1",
            job_type="phase_2",
        )
    )

    table, filters, columns = captured[0]
    assert rows == [{"id": "usage_1"}]
    assert table == MORPHEUSWIRE_USAGE_JOBS_TABLE
    assert columns == USAGE_JOB_COLUMNS
    assert filters["team_id"] == "eq.team_1"
    assert filters["status"] == "eq.failed"
    assert filters["project_id"] == "eq.project_1"
    assert filters["job_type"] == "eq.phase_2"
    assert filters["limit"] == "5"
    assert filters["offset"] == "2"


def test_complete_usage_job_patches_finished_state():
    client = _client()
    calls = []

    class FakeResponse:
        def json(self):
            return [{"id": "usage_1", "status": "succeeded"}]

    async def fake_request(method, path, **kwargs):
        calls.append((method, path, kwargs))
        return FakeResponse()

    client._request = fake_request

    result = asyncio.run(
        client.complete_usage_job(
            "usage_1",
            status="succeeded",
            completed_at="2026-01-02T03:04:05Z",
            duration_ms=-1,
            estimated_cost_usd=0.1234567,
        )
    )

    method, path, kwargs = calls[0]
    assert result == {"id": "usage_1", "status": "succeeded"}
    assert method == "PATCH"
    assert path == f"/rest/v1/{MORPHEUSWIRE_USAGE_JOBS_TABLE}"
    assert kwargs["params"] == {"id": "eq.usage_1"}
    assert kwargs["json"]["duration_ms"] == 0
    assert kwargs["json"]["estimated_cost_usd"] == 0.123457


def test_record_token_usage_row_clamps_counts_and_request_kind():
    client = _client()
    captured = []

    async def fake_upsert(table, payload, *, on_conflict):
        captured.append((table, payload, on_conflict))
        return [payload]

    client.upsert_rows = fake_upsert

    result = asyncio.run(
        client.record_token_usage_row(
            provider="xai",
            model="grok-4",
            request_kind="invalid",
            team_id="team_1",
            input_tokens=-4,
            output_tokens=12,
            tier="execute",
            metadata={"source": "test"},
        )
    )

    table, payload, on_conflict = captured[0]
    assert result == payload
    assert table == MORPHEUSWIRE_TOKEN_USAGE_TABLE
    assert on_conflict == "id"
    assert payload["request_kind"] == "other"
    assert payload["input_tokens"] == 0
    assert payload["output_tokens"] == 12
    assert payload["metadata"] == {"source": "test", "tier": "execute"}


def test_list_token_usage_builds_filters():
    client = _client()
    captured = []

    async def fake_select(table, *, filters, columns="*"):
        captured.append((table, filters, columns))
        return [{"model": "grok-4"}]

    client.select_rows = fake_select

    rows = asyncio.run(
        client.list_token_usage(
            "team_1",
            limit=10,
            project_id="project_1",
            provider="xai",
            model="grok-4",
        )
    )

    table, filters, columns = captured[0]
    assert rows == [{"model": "grok-4"}]
    assert table == MORPHEUSWIRE_TOKEN_USAGE_TABLE
    assert columns == TOKEN_USAGE_COLUMNS
    assert filters["team_id"] == "eq.team_1"
    assert filters["project_id"] == "eq.project_1"
    assert filters["provider"] == "eq.xai"
    assert filters["model"] == "eq.grok-4"


def test_emit_and_ack_usage_alert_use_expected_tables():
    client = _client()
    upserts = []
    patches = []

    class FakeResponse:
        def json(self):
            return [{"id": "alert_1", "acknowledged_by": "user_1"}]

    async def fake_upsert(table, payload, *, on_conflict):
        upserts.append((table, payload, on_conflict))
        return [{**payload, "id": "alert_1"}]

    async def fake_request(method, path, **kwargs):
        patches.append((method, path, kwargs))
        return FakeResponse()

    client.upsert_rows = fake_upsert
    client._request = fake_request

    alert = asyncio.run(
        client.emit_usage_alert(
            team_id="team_1",
            alert_kind="quota_warning",
            severity="urgent",
            percent_used=82.345,
            message="quota crossed",
            project_id="project_1",
        )
    )
    ack = asyncio.run(
        client.acknowledge_usage_alert(
            team_id="team_1",
            alert_id="alert_1",
            acknowledged_by="user_1",
            acknowledged_at="2026-01-02T03:04:05Z",
        )
    )

    table, payload, on_conflict = upserts[0]
    method, path, kwargs = patches[0]
    assert alert["id"] == "alert_1"
    assert ack == {"id": "alert_1", "acknowledged_by": "user_1"}
    assert table == MORPHEUSWIRE_USAGE_ALERTS_TABLE
    assert on_conflict == "id"
    assert payload["severity"] == "warning"
    assert payload["percent_used"] == 82.34
    assert method == "PATCH"
    assert path == f"/rest/v1/{MORPHEUSWIRE_USAGE_ALERTS_TABLE}"
    assert kwargs["params"] == {"id": "eq.alert_1", "team_id": "eq.team_1"}


def test_resolve_team_quota_uses_rpc():
    client = _client()
    captured = []

    async def fake_rpc(function_name, payload=None):
        captured.append((function_name, payload))
        return [{"tier": "team"}]

    client.rpc = fake_rpc

    result = asyncio.run(client.resolve_team_quota("team_1"))

    assert result == {"tier": "team"}
    assert captured == [(MORPHEUSWIRE_RESOLVE_TEAM_QUOTA_RPC, {"target_team_id": "team_1"})]


def test_list_model_pricing_dedupes_latest_rate_per_model():
    client = _client()
    captured = []

    async def fake_select(table, *, filters, columns="*"):
        captured.append((table, filters, columns))
        return [
            {"provider": "xai", "model": "grok-4", "effective_at": "2026-02-01"},
            {"provider": "xai", "model": "grok-4", "effective_at": "2026-01-01"},
            {"provider": "xai", "model": "grok-code-fast-1", "effective_at": "2026-01-01"},
        ]

    client.select_rows = fake_select

    rows = asyncio.run(client.list_model_pricing())

    table, filters, columns = captured[0]
    assert table == MORPHEUSWIRE_MODEL_PRICING_TABLE
    assert columns == MODEL_PRICING_COLUMNS
    assert filters == {"order": "provider.asc,model.asc,effective_at.desc"}
    assert rows == [
        {"provider": "xai", "model": "grok-4", "effective_at": "2026-02-01"},
        {"provider": "xai", "model": "grok-code-fast-1", "effective_at": "2026-01-01"},
    ]

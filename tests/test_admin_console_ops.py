from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from web.admin_console import ops


def test_summarize_workers_marks_stale_and_breaker_states() -> None:
    now = datetime(2026, 5, 27, 12, 0, tzinfo=timezone.utc)
    summary = ops.summarize_workers([
        {
            "worker_name": "worker-a",
            "service_name": "pipeline",
            "breaker_state": "closed",
            "error_rate_60s": 0.0,
            "p99_latency_ms": 120,
            "concurrency_level": 4,
            "slots_active": 1,
            "slots_free": 3,
            "queue_depth": 5,
            "updated_at": (now - timedelta(seconds=10)).isoformat(),
        },
        {
            "worker_name": "worker-b",
            "service_name": "pipeline",
            "breaker_state": "open",
            "error_rate_60s": 0.0,
            "p99_latency_ms": 450,
            "concurrency_level": 2,
            "updated_at": (now - timedelta(seconds=20)).isoformat(),
        },
        {
            "worker_name": "worker-c",
            "service_name": "pipeline",
            "breaker_state": "closed",
            "error_rate_60s": 0.0,
            "p99_latency_ms": 10,
            "updated_at": (now - timedelta(seconds=200)).isoformat(),
        },
    ], now=now)

    assert summary["status"] == "degraded"
    assert summary["counts"] == {
        "healthy": 1,
        "warning": 0,
        "critical": 1,
        "stale": 1,
    }
    assert summary["max_p99_latency_ms"] == 450
    assert summary["slots_active"] == 1
    assert summary["slots_free"] == 3
    assert summary["queue_depth"] == 5
    assert summary["active_worker_count"] == 2


def test_summarize_workers_does_not_degrade_fleet_for_retired_stale_rows() -> None:
    now = datetime(2026, 5, 27, 12, 0, tzinfo=timezone.utc)
    summary = ops.summarize_workers([
        {
            "worker_name": "worker-live",
            "service_name": "pipeline",
            "breaker_state": "closed",
            "error_rate_60s": 0.0,
            "p99_latency_ms": 60,
            "slots_active": 1,
            "slots_free": 3,
            "queue_depth": 2,
            "updated_at": (now - timedelta(seconds=20)).isoformat(),
        },
        {
            "worker_name": "worker-retired",
            "service_name": "pipeline",
            "breaker_state": "closed",
            "error_rate_60s": 0.0,
            "p99_latency_ms": 20,
            "slots_active": 9,
            "slots_free": 0,
            "queue_depth": 99,
            "updated_at": (now - timedelta(hours=2)).isoformat(),
        },
    ], now=now)

    assert summary["status"] == "healthy"
    assert summary["counts"]["stale"] == 1
    assert summary["active_worker_count"] == 1
    assert summary["slots_active"] == 1
    assert summary["slots_free"] == 3
    assert summary["queue_depth"] == 2


def test_summarize_queue_counts_running_queued_and_stale_jobs() -> None:
    now = datetime(2026, 5, 27, 12, 0, tzinfo=timezone.utc)
    summary = ops.summarize_queue([
        {
            "status": "running",
            "project_id": "project-a",
            "job_key": "job-a",
            "active_phase": 5,
            "progress": 45,
            "worker_name": "worker-a",
            "updated_at": (now - timedelta(minutes=12)).isoformat(),
        },
        {
            "status": "queued",
            "project_id": "project-b",
            "updated_at": now.isoformat(),
        },
    ], now=now)

    assert summary["status"] == "degraded"
    assert summary["running"] == 1
    assert summary["queued"] == 1
    assert summary["stale_running"] == 1
    assert summary["running_jobs"][0]["project_id"] == "project-a"


def test_summarize_error_tickets_groups_by_signature() -> None:
    summary = ops.summarize_error_tickets([
        {
            "project_id": "project-a",
            "event": "render",
            "phase": "phase_5",
            "error_type": "TimeoutError",
            "message": "Timed out",
            "repeat_count": 2,
            "created_at": "2026-05-27T12:00:00Z",
        },
        {
            "project_id": "project-b",
            "event": "render",
            "phase": "phase_5",
            "error_type": "TimeoutError",
            "message": "Timed out again",
            "repeat_count": 1,
            "created_at": "2026-05-27T12:10:00Z",
        },
    ])

    assert summary["status"] == "warning"
    assert summary["open_ticket_count"] == 1
    assert summary["total_occurrences"] == 3
    assert summary["top_tickets"][0]["affected_project_count"] == 2


def test_summarize_agent_budget_tracks_only_attributed_agent_spend() -> None:
    summary = ops.summarize_agent_budget([
        {
            "provider": "xai",
            "model": "grok",
            "estimated_cost_usd": 2.5,
            "metadata": {"agent_identity": "diagnostic-agent"},
        },
        {
            "provider": "xai",
            "model": "grok",
            "estimated_cost_usd": 1.5,
            "metadata": {"handler": "diagnostic-agent"},
        },
        {
            "provider": "replicate",
            "model": "video",
            "estimated_cost_usd": 9,
            "metadata": {},
        },
    ], monthly_cap_usd=5)

    assert summary["status"] == "warning"
    assert summary["estimated_spend_usd"] == 4.0
    assert summary["percent_used"] == 80.0
    assert summary["unattributed_cost_usd"] == 9.0
    assert summary["agents"] == [{
        "agent_identity": "diagnostic-agent",
        "estimated_cost_usd": 4.0,
        "calls": 2,
        "models": {"xai/grok": 2},
    }]


def test_summarize_trace_coverage_counts_events_and_usage_context() -> None:
    summary = ops.summarize_trace_coverage(
        [
            {
                "id": "evt-1",
                "run_id": "run-1",
                "details": {"correlation_id": "corr-1", "trace_id": "trace-1"},
            },
            {"id": "evt-2", "details": {}},
        ],
        [
            {
                "id": "usage-1",
                "request_id": "req-1",
                "metadata": {"run_id": "run-1", "correlation_id": "corr-1"},
            },
            {"id": "usage-2", "metadata": {}},
        ],
    )

    assert summary["status"] == "warning"
    assert summary["events"]["with_correlation_id"] == 1
    assert summary["events"]["with_otel_trace"] == 1
    assert summary["events"]["with_trace_context"] == 1
    assert summary["token_usage"]["with_run_id"] == 1
    assert summary["token_usage"]["with_request_id"] == 1
    assert summary["token_usage"]["with_trace_context"] == 1


def test_summarize_trace_coverage_counts_provider_request_ids() -> None:
    summary = ops.summarize_trace_coverage(
        [{"id": "evt-1", "run_id": "run-1", "details": {}}],
        [
            {"id": "usage-1", "request_id": "req-1", "metadata": {}},
            {"id": "usage-2", "usage_job_id": "job-1", "metadata": {}},
        ],
    )

    assert summary["status"] == "healthy"
    assert summary["events"]["with_trace_context"] == 1
    assert summary["token_usage"]["with_request_id"] == 1
    assert summary["token_usage"]["with_usage_job_id"] == 1
    assert summary["token_usage"]["with_trace_context"] == 2


def test_service_health_cards_contract() -> None:
    cards = ops.service_health_cards(
        gateway={"commit": "abc123"},
        supabase_status="ok",
        workers={"status": "healthy", "counts": {"healthy": 1}},
        queue={"status": "healthy", "running": 0, "queued": 1, "stale_running": 0},
        error_tickets={"status": "healthy", "open_ticket_count": 0, "total_occurrences": 0},
        agent_budget={
            "status": "healthy",
            "estimated_spend_usd": 0.0,
            "monthly_cap_usd": None,
            "percent_used": None,
            "agent_count": 0,
        },
        trace_coverage={
            "status": "healthy",
            "events": {"sampled_rows": 1, "with_correlation_id": 1},
            "token_usage": {"sampled_rows": 1, "with_correlation_id": 0, "with_run_id": 1},
        },
    )

    assert [card["id"] for card in cards] == [
        "gateway",
        "supabase",
        "worker_fleet",
        "pipeline_queue",
        "global_error_tickets",
        "ai_agent_shared_budget",
        "trace_coverage",
        "mapcog_spatial",
    ]


@pytest.mark.asyncio
async def test_build_ops_overview_contract(monkeypatch) -> None:
    async def fake_ensure_team_member(team_id, token):
        assert team_id == "team-a"
        assert token == "viewer-token"
        return {"id": team_id}

    async def fake_gateway_health_snapshot():
        return {"commit": "abc123"}, "ok"

    async def fake_pgrest_service_get(path, *, params=None):
        if path == "worker_health_signals":
            return [{
                "worker_name": "worker-a",
                "service_name": "pipeline",
                "breaker_state": "closed",
                "error_rate_60s": 0,
                "p99_latency_ms": 50,
                "concurrency_level": 4,
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }]
        if path == "morpheuswire_pipeline_jobs":
            return [{"status": "queued", "project_id": "project-a"}]
        if path == "morpheuswire_pipeline_events":
            return [{
                "project_id": "project-a",
                "event": "render",
                "phase": "phase_5",
                "run_id": "run-a",
                "error_type": "TimeoutError",
                "message": "Timed out",
                "details": {"correlation_id": "corr-a"},
                "repeat_count": 1,
                "created_at": datetime.now(timezone.utc).isoformat(),
            }]
        if path == "morpheuswire_token_usage":
            return [{
                "provider": "xai",
                "model": "grok",
                "estimated_cost_usd": 1.25,
                "metadata": {"agent_identity": "diagnostic-agent", "run_id": "run-a"},
            }]
        return []

    monkeypatch.setattr(ops, "_ensure_team_member", fake_ensure_team_member)
    monkeypatch.setattr(ops, "_gateway_health_snapshot", fake_gateway_health_snapshot)
    monkeypatch.setattr(ops, "_pgrest_service_get", fake_pgrest_service_get)

    payload = await ops.build_ops_overview("team-a", {"token": "viewer-token"})

    assert payload["enabled"] is True
    assert payload["scope"] == {"team_id": "team-a", "mode": "global_admin_ops"}
    assert payload["feature_flags"]["admin_ops_panel"] is True
    assert [card["id"] for card in payload["service_health_cards"]] == [
        "gateway",
        "supabase",
        "worker_fleet",
        "pipeline_queue",
        "global_error_tickets",
        "ai_agent_shared_budget",
        "trace_coverage",
        "mapcog_spatial",
    ]
    assert payload["queue"]["queued"] == 1
    assert payload["global_error_tickets"]["open_ticket_count"] == 1
    assert payload["ai_agent_shared_budget"]["estimated_spend_usd"] == 1.25
    assert payload["trace_coverage"]["events"]["with_correlation_id"] == 1
    assert payload["errors"] == []

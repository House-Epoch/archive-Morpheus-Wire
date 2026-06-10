"""Media cost rows must carry the pipeline run's usage_job_id.

Live evidence (2026-06-09): media generations (provider=replicate/xai,
request_kind=image/video) write morpheuswire_token_usage rows with
project/team/user attribution, but usage_job_id stayed NULL — so the Admin
Console per-job cost overlay (web/admin_console_api.py
_token_cost_rows_for_jobs/_cost_by_job, which join token_usage → usage_jobs
on usage_job_id) could not attach media spend to the `pipeline_run`
usage_job the worker opens.

There is no join key to recover this server-side: usage_jobs.run_id holds
the worker job_key ("frame_generation", ...), not the orchestrator run UUID
that travels in request bodies. The id itself must cross the
worker → orchestrator-subprocess → sidecar (HTTP) boundary:

1. The worker plants MORPHEUSWIRE_CURRENT_USAGE_JOB_ID=usage_handle.id on
   the orchestrator subprocess env (workers/supabase_pipeline_worker.py).
2. Internal-API clients forward it as the X-MorpheusWire-Usage-Job-Id
   header (core.usage_tracking.usage_job_forward_headers).
3. The sidecar binds it into UsageContext per request
   (web/sidecar_internal_generation.usage_job_binding_middleware).
4. UsageTracker.record_token_usage / record_flat_rate_call stamp it on the
   row when no explicit usage_job handle is passed.
"""
from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any

import pytest

from core.usage_tracking import (
    TOKEN_USAGE_TABLE,
    USAGE_JOB_ID_ENV,
    USAGE_JOB_ID_HEADER,
    UsageJobHandle,
    UsageTracker,
    activate_usage_context,
    get_current_context,
    usage_job_forward_headers,
)
from web import sidecar_internal_generation


class _NoLookupPersistence:
    """Fake Supabase client for tests that don't exercise attribution."""

    async def select_rows(self, table: str, *, filters: dict | None = None, columns: str | None = None):
        return []


def _capture_tracker() -> tuple[UsageTracker, list[tuple[str, dict[str, Any]]]]:
    tracker = UsageTracker(_NoLookupPersistence())
    captured: list[tuple[str, dict[str, Any]]] = []

    async def fake_enqueue(table: str, row: dict[str, Any]) -> None:
        captured.append((table, row))

    tracker._enqueue = fake_enqueue  # type: ignore[method-assign]
    return tracker, captured


# ---------------------------------------------------------------------------
# UsageContext carries usage_job_id
# ---------------------------------------------------------------------------


def test_activate_usage_context_binds_usage_job_id_and_restores() -> None:
    before = get_current_context().usage_job_id

    with activate_usage_context(usage_job_id="job-1"):
        assert get_current_context().usage_job_id == "job-1"
        # Nested binding of unrelated fields must not drop the job id.
        with activate_usage_context(project_id="proj-1"):
            assert get_current_context().usage_job_id == "job-1"

    assert get_current_context().usage_job_id == before


# ---------------------------------------------------------------------------
# Tracker writes stamp usage_job_id from context / env
# ---------------------------------------------------------------------------


def test_record_flat_rate_call_stamps_usage_job_id_from_context() -> None:
    tracker, captured = _capture_tracker()

    async def run() -> None:
        with activate_usage_context(usage_job_id="job-ctx", project_id="proj-1"):
            await tracker.record_flat_rate_call(
                provider="replicate",
                model="google/nano-banana-2",
                request_kind="image",
            )

    asyncio.run(run())

    table, row = captured[0]
    assert table == TOKEN_USAGE_TABLE
    assert row["usage_job_id"] == "job-ctx"


def test_record_flat_rate_call_falls_back_to_worker_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(USAGE_JOB_ID_ENV, "job-env")
    tracker, captured = _capture_tracker()

    asyncio.run(
        tracker.record_flat_rate_call(
            provider="replicate",
            model="google/nano-banana-2",
            project_id="proj-1",
            request_kind="image",
        )
    )

    _table, row = captured[0]
    assert row["usage_job_id"] == "job-env"


def test_explicit_usage_job_handle_wins_over_context() -> None:
    tracker, captured = _capture_tracker()
    handle = UsageJobHandle(
        id="job-handle",
        project_id="proj-1",
        team_id=None,
        user_id=None,
        job_type="pipeline_run",
    )

    async def run() -> None:
        with activate_usage_context(usage_job_id="job-ctx"):
            await tracker.record_flat_rate_call(
                provider="replicate",
                model="google/nano-banana-2",
                usage_job=handle,
            )

    asyncio.run(run())

    _table, row = captured[0]
    assert row["usage_job_id"] == "job-handle"


def test_record_token_usage_stamps_usage_job_id_from_context() -> None:
    tracker, captured = _capture_tracker()

    async def run() -> None:
        with activate_usage_context(usage_job_id="job-ctx"):
            await tracker.record_token_usage(
                provider="xai",
                model="grok-latest",
                request_kind="chat",
                project_id="proj-1",
                input_tokens=10,
            )

    asyncio.run(run())

    _table, row = captured[0]
    assert row["usage_job_id"] == "job-ctx"


def test_usage_job_id_defaults_to_null_outside_pipeline_runs() -> None:
    tracker, captured = _capture_tracker()

    asyncio.run(
        tracker.record_flat_rate_call(
            provider="replicate",
            model="google/nano-banana-2",
            project_id="proj-1",
        )
    )

    _table, row = captured[0]
    assert row["usage_job_id"] is None


# ---------------------------------------------------------------------------
# Client-side header forwarding
# ---------------------------------------------------------------------------


def test_usage_job_forward_headers_from_context_env_and_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(USAGE_JOB_ID_ENV, raising=False)
    assert usage_job_forward_headers() == {}

    with activate_usage_context(usage_job_id="job-ctx"):
        assert usage_job_forward_headers() == {USAGE_JOB_ID_HEADER: "job-ctx"}

    monkeypatch.setenv(USAGE_JOB_ID_ENV, "job-env")
    assert usage_job_forward_headers() == {USAGE_JOB_ID_HEADER: "job-env"}


# ---------------------------------------------------------------------------
# Sidecar middleware binds the forwarded header per request
# ---------------------------------------------------------------------------


def test_header_constant_matches_core() -> None:
    assert sidecar_internal_generation.USAGE_JOB_ID_HEADER == USAGE_JOB_ID_HEADER


def test_middleware_binds_header_value_and_restores() -> None:
    seen: list[str | None] = []

    async def call_next(_request: Any) -> str:
        seen.append(get_current_context().usage_job_id)
        return "response"

    request = SimpleNamespace(headers={USAGE_JOB_ID_HEADER: "job-77"})
    result = asyncio.run(
        sidecar_internal_generation.usage_job_binding_middleware(request, call_next)
    )

    assert result == "response"
    assert seen == ["job-77"]
    assert get_current_context().usage_job_id is None


def test_middleware_without_header_leaves_context_untouched() -> None:
    seen: list[str | None] = []

    async def call_next(_request: Any) -> str:
        seen.append(get_current_context().usage_job_id)
        return "response"

    request = SimpleNamespace(headers={})
    result = asyncio.run(
        sidecar_internal_generation.usage_job_binding_middleware(request, call_next)
    )

    assert result == "response"
    assert seen == [None]

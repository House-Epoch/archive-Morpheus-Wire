"""Job-row writers never replace the payload blind, and never overwrite a row
they no longer own.

2026-09-04 Production Audit, D-3 and D-8: the 2-second heartbeat replaced
the JSONB wholesale after a failed read of the stored payload, stripping the
hold id, breaker and retry budget; and the legacy (unfenced) transition was an
unconditional upsert that reported success over rows another actor had
already completed or cancelled.
"""
from __future__ import annotations

from typing import Any

from persistence import pipeline_jobs as pj


class _Store(pj.PipelineJobs):
    def __init__(self, *, select_raises: bool = False, stored_payload: dict[str, Any] | None = None) -> None:  # noqa: D401
        self.select_raises = select_raises
        self.stored_payload = stored_payload
        self.rpc_calls: list[tuple[str, dict[str, Any]]] = []
        self.update_calls: list[tuple[str, dict[str, Any], dict[str, str]]] = []
        self.upsert_calls: list[Any] = []
        self.update_rows_result: list[dict[str, Any]] = []

    async def select_rows(self, table: str, *, filters: dict[str, str], columns: str = "*") -> list[dict[str, Any]]:  # type: ignore[override]
        if self.select_raises:
            raise RuntimeError("Supabase request transport failed: GET /rest/v1/x")
        if self.stored_payload is None:
            return []
        return [{"payload": dict(self.stored_payload), "status": "running", "cancel_requested": False}]

    async def rpc(self, name: str, payload: dict[str, Any] | None = None, **kwargs: Any) -> Any:  # type: ignore[override]
        self.rpc_calls.append((name, dict(payload or {})))
        return [{"ok": True}]

    async def update_rows(self, table: str, *args: Any, payload: dict[str, Any] | None = None, filters: dict[str, str] | None = None) -> list[dict[str, Any]]:  # type: ignore[override]
        self.update_calls.append((table, dict(payload or {}), dict(filters or {})))
        return list(self.update_rows_result)

    async def upsert_rows(self, *args: Any, **kwargs: Any) -> list[dict[str, Any]]:  # type: ignore[override]
        self.upsert_calls.append((args, kwargs))
        raise AssertionError("must not upsert")

    async def _project_owner_fallback(self, project_id: str) -> dict[str, Any] | None:
        return None


async def test_heartbeat_omits_payload_when_the_stored_payload_cannot_be_read() -> None:
    store = _Store(select_raises=True)

    owned = await store.update_pipeline_job_if_owned(
        project_id="p1",
        job_key="j1",
        worker_name="w1",
        progress=42,
        message="rendering",
        payload={"progress_snapshot": {"frames": 3}},
        project_fence_token="tok",
        project_fence_version=7,
    )

    assert owned is True
    assert len(store.rpc_calls) == 1
    name, args = store.rpc_calls[0]
    assert name == pj.MORPHEUSWIRE_HEARTBEAT_PIPELINE_JOB_RPC
    # The RPC keeps the stored payload when p_payload is null; the lease still
    # refreshes through progress/message.
    assert args["p_payload"] is None
    assert args["p_progress"] == 42


async def test_heartbeat_merges_stored_metadata_when_the_read_succeeds() -> None:
    store = _Store(stored_payload={"economy_hold_id": "hold-1", "attempt_count": 2})

    await store.update_pipeline_job_if_owned(
        project_id="p1",
        job_key="j1",
        worker_name="w1",
        progress=50,
        message="rendering",
        payload={"progress_snapshot": {"frames": 4}},
        project_fence_token="tok",
        project_fence_version=7,
    )

    _name, args = store.rpc_calls[0]
    assert args["p_payload"]["economy_hold_id"] == "hold-1"
    assert args["p_payload"]["progress_snapshot"] == {"frames": 4}


async def test_unfenced_transition_is_an_ownership_filtered_patch() -> None:
    store = _Store(stored_payload={"economy_hold_id": "hold-1"})
    store.update_rows_result = [{"project_id": "p1", "job_key": "j1", "status": "error"}]

    ok = await store.transition_pipeline_job_if_owned(
        project_id="p1",
        job_key="j1",
        worker_name="w1",
        project_fence_token=None,
        project_fence_version=None,
        status="error",
        progress=100,
        message="failed",
        payload={"failure_cause": "pipeline_fail"},
    )

    assert ok is True
    assert store.upsert_calls == []
    table, row, filters = store.update_calls[0]
    assert table == pj.MORPHEUSWIRE_PIPELINE_JOBS_TABLE
    assert row["status"] == "error"
    assert row["payload"]["failure_cause"] == "pipeline_fail"
    assert row["payload"]["economy_hold_id"] == "hold-1"
    assert filters["project_id"] == "eq.p1"
    assert filters["job_key"] == "eq.j1"
    assert filters["worker_name"] == "eq.w1"
    assert filters["status"] == "eq.running"


async def test_unfenced_transition_reports_lost_ownership() -> None:
    store = _Store(stored_payload={})
    store.update_rows_result = []

    ok = await store.transition_pipeline_job_if_owned(
        project_id="p1",
        job_key="j1",
        worker_name="w1",
        project_fence_token="",
        project_fence_version=None,
        status="complete",
        progress=100,
        message="done",
    )

    assert ok is False
    assert store.upsert_calls == []

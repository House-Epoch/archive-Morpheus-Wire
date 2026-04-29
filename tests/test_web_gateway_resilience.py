from __future__ import annotations

import asyncio
import importlib
import json
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from starlette.requests import Request


def _load_gateway(monkeypatch):
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("VITE_SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_ANON_KEY", raising=False)
    monkeypatch.delenv("VITE_SUPABASE_ANON_KEY", raising=False)
    monkeypatch.delenv("SUPABASE_SERVICE_ROLE_KEY", raising=False)
    sys.modules.pop("web_gateway", None)
    import web_gateway

    return importlib.reload(web_gateway)


def _request(path: str) -> Request:
    return Request(
        {
            "type": "http",
            "method": "GET",
            "path": path,
            "headers": [],
            "query_string": b"",
            "client": ("testclient", 1234),
            "server": ("testserver", 80),
            "scheme": "http",
        }
    )


def test_resolve_authorized_project_dir_does_not_fallback_to_local_owner_project(
    monkeypatch,
    tmp_path: Path,
) -> None:
    gateway = _load_gateway(monkeypatch)
    owner_user_id = "user_123"
    project_id = "proj_123"
    project_dir = tmp_path / owner_user_id / project_id
    project_dir.mkdir(parents=True)

    async def _boom(*_args, **_kwargs):
        raise HTTPException(status_code=502, detail="supabase temporarily unavailable")

    monkeypatch.setattr(gateway, "PROJECTS_ROOT", tmp_path)
    monkeypatch.setattr(gateway, "SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setattr(gateway, "SUPABASE_ANON_KEY", "anon")
    monkeypatch.setattr(gateway, "SUPABASE_SERVICE_ROLE_KEY", "service")
    monkeypatch.setattr(gateway, "fetch_user_project_row", _boom)

    with pytest.raises(HTTPException) as exc_info:
        asyncio.run(gateway.resolve_authorized_project_dir(owner_user_id, project_id))

    assert exc_info.value.status_code == 502


def test_resolve_authorized_project_dir_requires_cloud_ownership_row_even_if_local_exists(
    monkeypatch,
    tmp_path: Path,
) -> None:
    gateway = _load_gateway(monkeypatch)
    owner_user_id = "user_123"
    project_id = "proj_123"
    project_dir = tmp_path / owner_user_id / project_id
    project_dir.mkdir(parents=True)

    async def _missing(*_args, **_kwargs):
        return None

    monkeypatch.setattr(gateway, "PROJECTS_ROOT", tmp_path)
    monkeypatch.setattr(gateway, "SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setattr(gateway, "SUPABASE_ANON_KEY", "anon")
    monkeypatch.setattr(gateway, "SUPABASE_SERVICE_ROLE_KEY", "service")
    monkeypatch.setattr(gateway, "fetch_user_project_row", _missing)

    with pytest.raises(HTTPException) as exc_info:
        asyncio.run(gateway.resolve_authorized_project_dir(owner_user_id, project_id))

    assert exc_info.value.status_code == 404


def test_resolve_project_dir_blocks_flat_legacy_local_layout_by_default(
    monkeypatch,
    tmp_path: Path,
) -> None:
    gateway = _load_gateway(monkeypatch)
    project_id = "legacy_flat_project"
    project_dir = tmp_path / project_id
    project_dir.mkdir()

    monkeypatch.setattr(gateway, "PROJECTS_ROOT", tmp_path)
    monkeypatch.delenv("MORPHEUSWIRE_ALLOW_LEGACY_LOCAL_PROJECTS", raising=False)

    with pytest.raises(HTTPException) as exc_info:
        gateway.resolve_project_dir(project_id)

    assert exc_info.value.status_code == 404

    monkeypatch.setenv("MORPHEUSWIRE_ALLOW_LEGACY_LOCAL_PROJECTS", "1")
    assert gateway.resolve_project_dir(project_id) == project_dir.resolve()


def test_bridge_project_endpoints_do_not_fallback_to_local_state_on_cloud_failure(
    monkeypatch,
) -> None:
    gateway = _load_gateway(monkeypatch)

    async def _fake_user(_request: Request) -> dict[str, str]:
        return {"id": "user_123", "email": "user@example.com"}

    async def _boom(_owner_user_id: str):
        raise HTTPException(status_code=502, detail="supabase unavailable")

    monkeypatch.setattr(gateway, "require_authenticated_user", _fake_user)
    monkeypatch.setattr(gateway, "fetch_user_projects_rows", _boom)

    for call in (
        lambda: gateway.bridge_list_projects(_request("/bridge/projects")),
        lambda: gateway.bridge_backend_state(_request("/bridge/backend-state")),
        lambda: gateway.bridge_return_to_projects(_request("/bridge/return-to-projects")),
    ):
        with pytest.raises(HTTPException) as exc_info:
            asyncio.run(call())
        assert exc_info.value.status_code == 502


def test_wait_until_ready_reports_early_backend_exit(monkeypatch) -> None:
    gateway = _load_gateway(monkeypatch)
    manager = gateway.RuntimeManager()
    process = subprocess.Popen([sys.executable, "-c", "import sys; sys.exit(3)"])
    handle = gateway.RuntimeHandle(
        project_id="proj_exit",
        port=65530,
        project_dir=Path.cwd(),
        process=process,
    )
    manager.backends["proj_exit"] = handle

    with pytest.raises(RuntimeError, match="Backend exited early with code 3"):
        asyncio.run(manager.wait_until_ready("proj_exit", 65530, timeout_seconds=1.0))


def test_derive_workflow_status_reports_skeleton_review_after_cc_completion(monkeypatch, tmp_path: Path) -> None:
    gateway = _load_gateway(monkeypatch)
    project_dir = tmp_path / "user_123" / "proj_123"
    project_dir.mkdir(parents=True)
    (project_dir / "creative_output").mkdir(parents=True, exist_ok=True)
    (project_dir / "creative_output" / "outline_skeleton.md").write_text("# Outline\n", encoding="utf-8")
    (project_dir / "creative_output" / "creative_output.md").write_text("# Creative Output\n", encoding="utf-8")
    (project_dir / "source_files").mkdir(parents=True, exist_ok=True)
    (project_dir / "source_files" / "onboarding_config.json").write_text(
        '{"projectName":"Project One","extraDetails":"Courier story."}\n',
        encoding="utf-8",
    )

    status = gateway.derive_workflow_status(
        project_dir,
        {"projectName": "Project One", "phases": {"phase_0": {"status": "complete"}}},
        {},
        {"approvals": {}},
    )

    assert status["status"] == "skeleton_review"


def test_build_project_summary_uses_db_checkpoint_approvals(monkeypatch, tmp_path: Path) -> None:
    gateway = _load_gateway(monkeypatch)
    owner_user_id = "user_123"
    project_id = "proj_123"
    project_dir = tmp_path / owner_user_id / project_id
    (project_dir / "creative_output").mkdir(parents=True)
    (project_dir / "graph").mkdir(parents=True)
    (project_dir / "source_files").mkdir(parents=True)
    (project_dir / "creative_output" / "outline_skeleton.md").write_text("# Outline\n", encoding="utf-8")
    (project_dir / "project_manifest.json").write_text(
        json.dumps(
            {
                "projectName": "Project One",
                "phases": {
                        "phase_0": {"status": "complete"},
                        "phase_1": {"status": "complete"},
                        "phase_2": {"status": "complete"},
                        "phase_3": {"status": "complete"},
                        "phase_4": {"status": "ready"},
                },
            }
        ),
        encoding="utf-8",
    )
    (project_dir / "graph" / "narrative_graph.json").write_text("{}\n", encoding="utf-8")
    (project_dir / "source_files" / "onboarding_config.json").write_text(
        '{"projectName":"Project One","conceptSubmittedAt":"2026-04-26T10:00:00Z"}\n',
        encoding="utf-8",
    )
    monkeypatch.setattr(gateway, "PROJECTS_ROOT", tmp_path)

    summary = gateway.build_project_summary_scoped(
        owner_user_id,
        project_id,
        user_project_row={"skeleton_approved_at": "2026-04-26T10:05:00Z"},
    )

    assert summary["status"] == "entity_review"
    assert summary["currentGate"] == "pre_assets"


def test_build_project_summary_reports_reference_generation_from_db_gate(monkeypatch, tmp_path: Path) -> None:
    gateway = _load_gateway(monkeypatch)
    owner_user_id = "user_123"
    project_id = "proj_123"
    project_dir = tmp_path / owner_user_id / project_id
    (project_dir / "creative_output").mkdir(parents=True)
    (project_dir / "graph").mkdir(parents=True)
    (project_dir / "source_files").mkdir(parents=True)
    (project_dir / "creative_output" / "outline_skeleton.md").write_text("# Outline\n", encoding="utf-8")
    (project_dir / "project_manifest.json").write_text(
        json.dumps(
            {
                "projectName": "Project One",
                "phases": {
                        "phase_0": {"status": "complete"},
                        "phase_1": {"status": "complete"},
                        "phase_2": {"status": "complete"},
                        "phase_3": {"status": "complete"},
                        "phase_4": {"status": "ready"},
                },
                "cast": [{"castId": "cast_001"}],
            }
        ),
        encoding="utf-8",
    )
    (project_dir / "graph" / "narrative_graph.json").write_text("{}\n", encoding="utf-8")
    (project_dir / "source_files" / "onboarding_config.json").write_text(
        '{"projectName":"Project One","conceptSubmittedAt":"2026-04-26T10:00:00Z"}\n',
        encoding="utf-8",
    )
    monkeypatch.setattr(gateway, "PROJECTS_ROOT", tmp_path)

    summary = gateway.build_project_summary_scoped(
        owner_user_id,
        project_id,
        user_project_row={
            "skeleton_approved_at": "2026-04-26T10:05:00Z",
            "pre_assets_approved_at": "2026-04-26T10:06:00Z",
        },
    )

    assert summary["status"] == "generating_references"
    assert summary["currentGate"] is None
    assert summary["progress"] == 42


def test_health_is_fast_liveness_without_supabase(monkeypatch) -> None:
    gateway = _load_gateway(monkeypatch)

    response = asyncio.run(gateway.health())
    payload = json.loads(response.body)

    assert response.status_code == 200
    assert payload["ok"] is True
    assert payload["mode"] == "screenwire-web-gateway"


def test_api_health_route_returns_json_not_frontend(monkeypatch) -> None:
    gateway = _load_gateway(monkeypatch)
    client = TestClient(gateway.app)

    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/json")
    assert response.json()["mode"] == "screenwire-web-gateway"


def test_write_lease_blocks_second_session_until_forced_claim(monkeypatch) -> None:
    gateway = _load_gateway(monkeypatch)
    gateway._write_leases.clear()

    initial = gateway._upsert_write_lease(
        "proj_live",
        "user_a",
        "a@example.com",
        "session_a",
        claim_if_missing=True,
    )
    assert initial is not None
    assert initial.owner_user_id == "user_a"

    held = gateway._upsert_write_lease(
        "proj_live",
        "user_b",
        "b@example.com",
        "session_b",
        claim_if_missing=True,
        renew=True,
    )
    assert held is not None
    assert held.owner_user_id == "user_a"

    conflict = gateway._writer_lease_conflict_response("proj_live", "user_b", "session_b", held)
    payload = json.loads(conflict.body)
    assert conflict.status_code == 409
    assert payload["error"] == "write_lease_held"
    assert payload["lease"]["mine"] is False

    forced = gateway._upsert_write_lease(
        "proj_live",
        "user_b",
        "b@example.com",
        "session_b",
        force=True,
        claim_if_missing=True,
        renew=True,
    )
    assert forced is not None
    assert forced.owner_user_id == "user_b"


# ---------------------------------------------------------------------------
# Stalled-project sweep — regression guard for the schema mismatch discovered
# on 2026-04-29. The sweep SELECT referenced three columns that do not exist
# on ``screenwire_pipeline_jobs`` (``correlation_id``, ``failure_cause``,
# ``worker_id``), so PostgREST returned 42703 every pass and the alert loop
# never fired. These tests pin the column set to the real schema and verify
# the worker identity is read from the correct column (``worker_name``).
# ---------------------------------------------------------------------------


def test_fetch_stalled_running_jobs_selects_only_real_columns(monkeypatch) -> None:
    """The SELECT must not reference ``correlation_id``, ``failure_cause``,
    or ``worker_id`` — none of those columns exist on
    ``screenwire_pipeline_jobs``. If any future edit re-introduces one of
    them, this test fires before the change ships to prod."""
    gateway = _load_gateway(monkeypatch)

    captured: dict[str, object] = {}

    class _FakePersistence:
        async def select_rows(self, table, *, filters, columns):
            captured["table"] = table
            captured["filters"] = filters
            captured["columns"] = columns
            return []

    monkeypatch.setattr(
        gateway, "get_supabase_persistence", lambda _arg: _FakePersistence()
    )

    rows = asyncio.run(gateway._fetch_stalled_running_jobs(10))
    assert rows == []

    cols = str(captured.get("columns") or "")
    assert "correlation_id" not in cols, (
        "SELECT requested ``correlation_id`` but that column is not in the "
        "screenwire_pipeline_jobs schema (see migration "
        "20260415180000_screenwire_persistence.sql). PostgREST returns 42703."
    )
    assert "failure_cause" not in cols, (
        "SELECT requested ``failure_cause`` but that column is not in the "
        "screenwire_pipeline_jobs schema. update_pipeline_job never writes it."
    )
    assert "worker_id" not in cols, (
        "SELECT requested ``worker_id`` but the worker identity column on "
        "screenwire_pipeline_jobs is ``worker_name``."
    )
    # Sanity-check the columns we DO need are still present.
    for required in ("id", "project_id", "job_key", "status", "updated_at", "worker_name"):
        assert required in cols, f"SELECT missing required column ``{required}``: {cols}"


def test_run_stalled_project_sweep_once_reads_worker_from_worker_name(monkeypatch) -> None:
    """The sweep hands ``worker_id`` to ``dispatch_alert`` for operator
    attribution. It has to read from ``worker_name`` (the real column)
    rather than ``worker_id`` (the non-existent column) so the alert
    payload isn't silently always-``None``."""
    gateway = _load_gateway(monkeypatch)

    job_row = {
        "id": "00000000-0000-0000-0000-000000000001",
        "project_id": "proj_stalled",
        "job_key": "phase_2_graph_generation",
        "status": "running",
        "updated_at": "2020-01-01T00:00:00Z",
        "created_at": "2020-01-01T00:00:00Z",
        "worker_name": "worker-cognition-007",
    }

    async def _fake_fetch(_threshold):
        return [job_row]

    async def _fake_latest_event(_project_id):
        return {
            "level": "error",
            "event": "phase_2_failed_hard",
            "message": "schema rep gave up",
            "created_at": "2020-01-01T00:00:00Z",
        }

    captured: dict[str, object] = {}

    async def _fake_dispatch(*_args, **kwargs):
        captured.update(kwargs)
        return True

    monkeypatch.setattr(gateway, "_fetch_stalled_running_jobs", _fake_fetch)
    monkeypatch.setattr(
        gateway, "_latest_error_event_for_project", _fake_latest_event
    )
    monkeypatch.setattr(gateway, "dispatch_alert", _fake_dispatch)

    fired = asyncio.run(gateway._run_stalled_project_sweep_once())

    assert fired == 1
    assert captured.get("worker_id") == "worker-cognition-007", (
        "dispatch_alert received worker_id="
        f"{captured.get('worker_id')!r}, but the stalled job row has "
        "worker_name='worker-cognition-007'. The sweep is reading the "
        "wrong field on the row dict."
    )
    # ``failure_cause`` falls back to the latest event's ``event`` string
    # (since the column doesn't exist and ``job.get('failure_cause')`` is
    # always None/''). Lock that behaviour in.
    assert captured.get("failure_cause") == "phase_2_failed_hard"

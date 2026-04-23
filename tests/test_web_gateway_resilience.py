from __future__ import annotations

import asyncio
import importlib
import json
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi import HTTPException


def _load_gateway(monkeypatch):
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("VITE_SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_ANON_KEY", raising=False)
    monkeypatch.delenv("VITE_SUPABASE_ANON_KEY", raising=False)
    monkeypatch.delenv("SUPABASE_SERVICE_ROLE_KEY", raising=False)
    sys.modules.pop("web_gateway", None)
    import web_gateway

    return importlib.reload(web_gateway)


def test_resolve_authorized_project_dir_falls_back_to_local_owner_project(monkeypatch, tmp_path: Path) -> None:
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

    resolved = asyncio.run(gateway.resolve_authorized_project_dir(owner_user_id, project_id))

    assert resolved == project_dir.resolve()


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


def test_health_is_fast_liveness_without_supabase(monkeypatch) -> None:
    gateway = _load_gateway(monkeypatch)

    response = asyncio.run(gateway.health())
    payload = json.loads(response.body)

    assert response.status_code == 200
    assert payload["ok"] is True
    assert payload["mode"] == "screenwire-web-gateway"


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
